"""Daily run: pull new Form D filings, keep operating companies, enrich, write dashboard data.

    python -m tracker.run --days 3      # normal daily run (overlaps to catch late indexes)
    python -m tracker.run --days 90     # first-time backfill
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import classify, config, edgar, enrich

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "state.json"
COMPANIES = ROOT / "data" / "companies.json"
OUT_DIR = ROOT / "docs" / "data"


def load_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text())
    return default


def save_json(path: Path, data, compact=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if compact:
        path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
    else:
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False))


def business_days(days: int, today: date):
    d = today - timedelta(days=days)
    while d <= today:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def pull_filings(session, days: int, seen: dict, today: date) -> list[dict]:
    rows = []
    posted = {}
    fetched = 0
    for day in business_days(days, today):
        q = (day.year, (day.month - 1) // 3 + 1)
        if q not in posted:
            posted[q] = edgar.quarter_index_files(session, *q)
        if posted[q] is not None and f"form.{day:%Y%m%d}.idx" not in posted[q]:
            continue  # holiday, or today's index isn't posted yet
        r = edgar.sec_get(session, edgar.daily_index_url(day), missing_ok=True)
        if r is None:
            continue
        fetched += 1
        day_rows = [x for x in edgar.parse_daily_index(r.text) if x["accession"] not in seen]
        print(f"{day}: {len(day_rows)} new Form D filings", flush=True)
        rows.extend(day_rows)

    if fetched == 0 and days >= 4:
        sys.exit("SEC returned none of the daily index files. Check that SEC_USER_AGENT "
                 "is set to a name and email; the SEC refuses requests without one.")

    filings = []
    for i, row in enumerate(rows, 1):
        try:
            r = edgar.sec_get(session, row["xml_url"], missing_ok=True)
        except RuntimeError as e:
            print(f"  skipped for now, will retry next run: {e}", file=sys.stderr)
            continue
        if r is None:
            seen[row["accession"]] = row["filed"]
            continue
        try:
            parsed = edgar.parse_form_d(r.text)
        except Exception as e:  # a malformed filing shouldn't stop the run
            print(f"  could not parse {row['accession']}: {e}", file=sys.stderr)
            seen[row["accession"]] = row["filed"]
            continue
        parsed["name"] = parsed.get("name") or row["company"]
        filings.append({**row, **parsed, "category": classify.category(parsed)})
        seen[row["accession"]] = row["filed"]
        if i % 250 == 0:
            print(f"  parsed {i}/{len(rows)}", flush=True)
    return filings


def merge(companies: dict, filings: list[dict]) -> dict:
    """Fold operating-company filings into one record per company (by CIK)."""
    for f in sorted(filings, key=lambda x: x["filed"]):
        if f["category"] != "operating":
            continue
        c = companies.get(f["cik"], {"cik": f["cik"], "history": []})
        c["history"] = [h for h in c["history"] if h["accession"] != f["accession"]]
        c["history"].append({"accession": f["accession"], "filed": f["filed"], "form": f["form"],
                             "amount_sold": f["amount_sold"], "url": f["index_url"]})
        c["history"] = sorted(c["history"], key=lambda h: h["filed"])[-10:]
        keep = ("name", "entity_type", "jurisdiction", "inc_year", "young", "city", "state", "zip",
                "industry", "revenue_range", "exemptions", "is_amendment", "first_sale", "securities",
                "other_security", "offering_amount", "amount_sold", "remaining", "investors", "people",
                "filed", "form", "accession", "index_url", "xml_url")
        c.update({k: f.get(k) for k in keep})
        companies[f["cik"]] = c
    return companies


def needs_enrichment(c: dict, now: datetime) -> str | None:
    if "enriched_at" not in c:
        return "full"
    enriched = datetime.fromisoformat(c["enriched_at"])
    if not c.get("website") and now - enriched > timedelta(days=30):
        return "full"  # many startups launch a site after they raise; look again
    roles = c.get("roles")
    if roles and roles.get("slug"):
        checked = datetime.fromisoformat(c.get("roles_checked", c["enriched_at"]))
        if now - checked > timedelta(days=config.ROLES_REFRESH_DAYS):
            return "roles"
    return None


def enrich_all(companies: dict, now: datetime, cutoff: str, workers: int = 16):
    todo = []
    for c in companies.values():
        if c.get("filed", "") < cutoff:
            continue
        kind = needs_enrichment(c, now)
        if kind:
            todo.append((c, kind))
    print(f"Enriching {len(todo)} companies", flush=True)

    def work(item):
        c, kind = item
        session = enrich._session()
        if kind == "roles":
            return c, kind, enrich.refresh_roles(c["roles"], session)
        return c, kind, enrich.enrich(c["name"], c.get("website_override"), session)

    stamp = now.isoformat(timespec="seconds")
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(work, t) for t in todo]
        for fut in as_completed(futures):
            try:
                c, kind, result = fut.result()
            except Exception as e:
                print(f"  enrichment error: {e}", file=sys.stderr)
                continue
            if kind == "roles":
                c["roles"] = result
            else:
                c.update(result)
                c["enriched_at"] = stamp
            c["roles_checked"] = stamp
            done += 1
            if done % 200 == 0:
                print(f"  enriched {done}/{len(todo)}", flush=True)


def build_dashboard(companies: dict, filings: list[dict], state: dict, now: datetime):
    cutoff = (now.date() - timedelta(days=config.DASHBOARD_DAYS)).isoformat()
    rows = []
    for c in companies.values():
        if c.get("filed", "") < cutoff:
            continue
        rows.append({
            "cik": c["cik"], "name": enrich.clean_name(c["name"]) or c["name"], "legal_name": c["name"],
            "filed": c["filed"], "form": c["form"], "first_sale": c.get("first_sale"),
            "city": c.get("city"), "state": c.get("state"),
            "industry": c.get("industry"), "amount_sold": c.get("amount_sold"),
            "offering_amount": c.get("offering_amount"), "investors": c.get("investors"),
            "inc_year": c.get("inc_year"), "securities": c.get("securities"),
            "people": c.get("people") or [], "tags": classify.tags(c, c.get("blurb", "")),
            "website": c.get("website"), "blurb": c.get("blurb", ""), "roles": c.get("roles"),
            "sec_url": c.get("index_url"), "rounds": len(c.get("history") or []),
        })
    rows.sort(key=lambda r: r["filed"], reverse=True)

    # Running totals of what got filtered out, so the page can show the fund noise.
    counts = state.setdefault("counts_by_day", {})
    for f in filings:
        day = counts.setdefault(f["filed"], {"operating": 0, "fund": 0, "real_estate": 0})
        day[f["category"]] = day.get(f["category"], 0) + 1
    state["counts_by_day"] = {d: v for d, v in counts.items() if d >= cutoff}

    meta = {
        "updated": now.isoformat(timespec="minutes"),
        "window_days": config.DASHBOARD_DAYS,
        "venture_min": config.VENTURE_MIN, "venture_max": config.VENTURE_MAX,
        "role_keywords": config.ROLE_KEYWORDS,
        "counts_by_day": state["counts_by_day"],
    }
    save_json(OUT_DIR / "companies.json", rows, compact=True)
    save_json(OUT_DIR / "meta.json", meta)
    print(f"Dashboard: {len(rows)} companies", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=3, help="how many days back to read EDGAR's daily index")
    ap.add_argument("--skip-enrich", action="store_true")
    ap.add_argument("--workers", type=int, default=16)
    args = ap.parse_args()

    now = datetime.now(timezone.utc)
    state = load_json(STATE, {"seen": {}, "counts_by_day": {}})
    seen = state["seen"]
    companies = load_json(COMPANIES, {})

    session = edgar.sec_session()
    filings = pull_filings(session, args.days, seen, now.date())
    by_cat = {}
    for f in filings:
        by_cat[f["category"]] = by_cat.get(f["category"], 0) + 1
    print(f"Parsed {len(filings)} filings: {by_cat}", flush=True)

    companies = merge(companies, filings)
    if not args.skip_enrich:
        cutoff = (now.date() - timedelta(days=config.DASHBOARD_DAYS)).isoformat()
        enrich_all(companies, now, cutoff, args.workers)

    build_dashboard(companies, filings, state, now)
    # Remember accessions for a little over a year so nothing gets fetched twice.
    keep_after = (now.date() - timedelta(days=400)).isoformat()
    state["seen"] = {a: d for a, d in seen.items() if d >= keep_after}
    save_json(STATE, state, compact=True)
    save_json(COMPANIES, companies, compact=True)


if __name__ == "__main__":
    main()
