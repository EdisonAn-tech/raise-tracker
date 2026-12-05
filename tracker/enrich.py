"""Find a company's website, its one-line blurb, and its open roles. All free sources.

Form D does not list a website, so the tracker guesses domains from the company
name and keeps a guess only when the page title matches the name. Open roles
come from the public Greenhouse, Lever, and Ashby job board APIs. Both steps
miss some companies; the dashboard links to a Google and LinkedIn search for those.
"""

import html
import re
from urllib.parse import urlparse

import requests

UA = "Mozilla/5.0 (compatible; FormDTracker/1.0; job-lead research)"
TIMEOUT = 7

_SUFFIXES = re.compile(
    r"[,.]?\s+(inc|incorporated|corp|corporation|co|company|llc|l\.l\.c|ltd|limited|pbc|"
    r"p\.b\.c|plc|lp|holdings|group|technologies|technology|labs|ai)\.?$",
    re.IGNORECASE,
)
_PARKED = re.compile(
    r"domain (is )?for sale|buy this domain|parked|godaddy|sedo|hugedomains|dan\.com|"
    r"afternic|this domain|coming soon|under construction|squarespace - claim",
    re.IGNORECASE,
)
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_META = re.compile(r"<meta\s+[^>]*>", re.IGNORECASE)
_ATTR = re.compile(r'(\w[\w:-]*)\s*=\s*("([^"]*)"|\'([^\']*)\')')

_ATS_LINKS = [
    ("greenhouse", re.compile(r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?([a-z0-9_-]+)", re.I)),
    ("greenhouse", re.compile(r"boards-api\.greenhouse\.io/v1/boards/([a-z0-9_-]+)", re.I)),
    ("lever", re.compile(r"jobs\.(?:eu\.)?lever\.co/([a-z0-9_.-]+)", re.I)),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([a-z0-9_.%-]+)", re.I)),
]
_ATS_SKIP = {"embed", "js", "static", "api", "jobs", "v1", "careers", "apply"}


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept": "text/html,application/json"})
    return s


def clean_name(name: str) -> str:
    n = html.unescape(name or "").strip()
    n = re.sub(r"\s*\(.*?\)\s*", " ", n)
    n = re.sub(r"\bd/?b/?a\b.*$", "", n, flags=re.I)
    prev = None
    while prev != n:
        prev = n
        n = _SUFFIXES.sub("", n).strip(" ,.")
    return n


def name_tokens(name: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", clean_name(name).lower()) if t not in ("the", "and", "of")]


def domain_candidates(name: str) -> list[str]:
    toks = name_tokens(name)
    if not toks:
        return []
    joined = "".join(toks)
    if len(joined) < 4:
        return []
    cands = [f"{joined}.com", f"{joined}.ai", f"{joined}.io", f"{joined}.health",
             f"get{joined}.com", f"try{joined}.com", f"{joined}.co", f"{joined}hq.com"]
    if len(toks) > 1:
        cands.append("-".join(toks) + ".com")
    seen, out = set(), []
    for c in cands:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def _meta_map(page: str) -> dict:
    out = {}
    for tag in _META.findall(page[:200_000]):
        attrs = {m.group(1).lower(): (m.group(3) if m.group(3) is not None else m.group(4)) for m in _ATTR.finditer(tag)}
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        if key and "content" in attrs:
            out.setdefault(key, html.unescape(attrs["content"]).strip())
    return out


def _page_matches(name: str, final_url: str, page: str) -> bool:
    toks = name_tokens(name)
    joined = "".join(toks)
    title = html.unescape((_TITLE.search(page[:200_000]) or [None, ""])[1] or "")
    meta = _meta_map(page)
    haystack = " ".join([title, meta.get("og:site_name", ""), meta.get("og:title", ""),
                         meta.get("application-name", "")]).lower()
    host = urlparse(final_url).hostname or ""
    if _PARKED.search(title + " " + meta.get("description", "")):
        return False
    squashed = re.sub(r"[^a-z0-9]", "", haystack)
    if joined and joined in squashed:
        return True
    # A distinctive token in both the title and the final domain is good enough.
    distinctive = [t for t in toks if len(t) >= 5]
    return any(t in squashed and t in host for t in distinctive)


def find_website(session, name: str):
    """Return (url, blurb, page_html) or (None, None, None)."""
    for domain in domain_candidates(name):
        try:
            r = session.get(f"https://{domain}", timeout=TIMEOUT, allow_redirects=True)
        except requests.RequestException:
            continue
        if r.status_code >= 400 or "html" not in r.headers.get("content-type", ""):
            continue
        page = r.text
        if _page_matches(name, r.url, page):
            meta = _meta_map(page)
            blurb = meta.get("description") or meta.get("og:description") or ""
            blurb = re.sub(r"\s+", " ", blurb).strip()[:240]
            host = urlparse(r.url).hostname or domain
            return f"https://{host}", blurb, page
    return None, None, None


def ats_from_page(page: str):
    for ats, rx in _ATS_LINKS:
        for m in rx.finditer(page or ""):
            slug = m.group(1).strip("/").lower()
            if slug and slug not in _ATS_SKIP:
                return ats, slug
    return None


def _careers_pages(session, website: str):
    for path in ("/careers", "/jobs", "/company/careers"):
        try:
            r = session.get(website.rstrip("/") + path, timeout=TIMEOUT, allow_redirects=True)
        except requests.RequestException:
            continue
        if r.ok:
            hit = ats_from_page(r.text) or ats_from_page(r.url)
            if hit:
                return hit
    return None


def fetch_jobs(session, ats: str, slug: str):
    """Return (board_url, jobs) or None if the board doesn't exist."""
    try:
        if ats == "greenhouse":
            r = session.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", timeout=TIMEOUT)
            if r.status_code != 200:
                return None
            jobs = [{"title": j.get("title", ""), "location": (j.get("location") or {}).get("name", ""),
                     "url": j.get("absolute_url", "")} for j in r.json().get("jobs", [])]
            return f"https://job-boards.greenhouse.io/{slug}", jobs
        if ats == "lever":
            for host in ("api.lever.co", "api.eu.lever.co"):
                r = session.get(f"https://{host}/v0/postings/{slug}?mode=json", timeout=TIMEOUT)
                if r.status_code == 200 and isinstance(r.json(), list):
                    jobs = [{"title": j.get("text", ""), "location": (j.get("categories") or {}).get("location", ""),
                             "url": j.get("hostedUrl", "")} for j in r.json()]
                    board = "https://jobs.eu.lever.co/" if "eu" in host else "https://jobs.lever.co/"
                    return board + slug, jobs
            return None
        if ats == "ashby":
            r = session.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", timeout=TIMEOUT)
            if r.status_code != 200:
                return None
            jobs = [{"title": j.get("title", ""), "location": j.get("location", ""), "url": j.get("jobUrl", "")}
                    for j in r.json().get("jobs", []) if j.get("isListed", True)]
            return f"https://jobs.ashbyhq.com/{slug}", jobs
    except (requests.RequestException, ValueError):
        return None
    return None


def find_roles(session, name: str, website: str | None, page: str | None):
    """Look for a job board: first via links on the company's own site, then by name."""
    hit = ats_from_page(page) if page else None
    if not hit and website:
        hit = _careers_pages(session, website)
    if hit:
        result = fetch_jobs(session, *hit)
        if result:
            board, jobs = result
            return {"ats": hit[0], "slug": hit[1], "board": board, "count": len(jobs), "jobs": jobs[:6], "match": "site"}

    # Guess the board name from the company name. Only try distinctive names,
    # since a short generic slug often belongs to a different company.
    toks = name_tokens(name)
    joined = "".join(toks)
    if len(joined) < 6:
        return None
    for slug in dict.fromkeys([joined, "-".join(toks)]):
        for ats in ("ashby", "greenhouse", "lever"):
            result = fetch_jobs(session, ats, slug)
            if result:
                board, jobs = result
                return {"ats": ats, "slug": slug, "board": board, "count": len(jobs), "jobs": jobs[:6], "match": "name"}
    return None


def enrich(name: str, known_website: str | None = None, session=None) -> dict:
    session = session or _session()
    website, blurb, page = None, None, None
    if known_website:
        website = known_website
        try:
            r = session.get(known_website, timeout=TIMEOUT)
            page = r.text if r.ok else None
            blurb = (_meta_map(page).get("description") or "")[:240] if page else None
        except requests.RequestException:
            pass
    else:
        website, blurb, page = find_website(session, name)
    roles = find_roles(session, name, website, page)
    return {"website": website, "blurb": blurb or "", "roles": roles}


def refresh_roles(roles: dict, session=None):
    """Re-read a job board found earlier. Returns updated roles, or None if it's gone."""
    session = session or _session()
    result = fetch_jobs(session, roles["ats"], roles["slug"])
    if not result:
        return None
    board, jobs = result
    return {**roles, "board": board, "count": len(jobs), "jobs": jobs[:6]}
