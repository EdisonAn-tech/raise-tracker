"""Pull Form D filings from SEC EDGAR and parse them into plain dicts."""

import os
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET
from datetime import date

import requests

SEC_ARCHIVES = "https://www.sec.gov/Archives/edgar"

# The SEC asks every automated client to identify itself with a name and a
# contact email in the User-Agent header, and to stay under 10 requests a second.
# Set SEC_USER_AGENT as a GitHub Actions secret, e.g. "Your Name you@example.com".
_SEC_RATE = 5  # requests per second, well under the SEC's limit


def sec_session() -> requests.Session:
    ua = os.environ.get("SEC_USER_AGENT", "").strip()
    if not ua or "@" not in ua:
        sys.exit(
            "SEC_USER_AGENT is not set. The SEC requires a name and contact email, "
            'for example: export SEC_USER_AGENT="Your Name you@example.com"'
        )
    s = requests.Session()
    s.headers.update({"User-Agent": ua, "Accept-Encoding": "gzip, deflate"})
    return s


class _RateLimiter:
    def __init__(self, per_second: float):
        self.interval = 1.0 / per_second
        self.lock = threading.Lock()
        self.next_time = 0.0

    def wait(self):
        with self.lock:
            now = time.monotonic()
            if now < self.next_time:
                time.sleep(self.next_time - now)
            self.next_time = max(now, self.next_time) + self.interval


_limiter = _RateLimiter(_SEC_RATE)


def sec_get(session: requests.Session, url: str, retries: int = 3, missing_ok: bool = False):
    """GET a sec.gov URL politely. Returns the Response, or None on 404.

    With missing_ok, a 403 also counts as "not there": sec.gov answers 403
    rather than 404 for some files that don't exist, such as a holiday's index.
    """
    for attempt in range(retries):
        _limiter.wait()
        try:
            r = session.get(url, timeout=30)
        except requests.RequestException:
            time.sleep(2 * (attempt + 1))
            continue
        if r.status_code == 404:
            return None
        if r.status_code == 403 and missing_ok and attempt >= 1:
            return None
        if r.status_code in (403, 429, 503):
            # 403/429 usually means the rate limit or a missing User-Agent.
            time.sleep(10 * (attempt + 1))
            continue
        r.raise_for_status()
        return r
    raise RuntimeError(f"SEC request kept failing: {url}")


# ---------------------------------------------------------------- daily index

_INDEX_LINE = re.compile(
    r"^(?P<form>\S+)\s+(?P<company>.+?)\s+(?P<cik>\d+)\s+(?P<date>\d{8})\s+(?P<path>edgar/\S+)\s*$"
)


def daily_index_url(day: date) -> str:
    quarter = (day.month - 1) // 3 + 1
    return f"{SEC_ARCHIVES}/daily-index/{day.year}/QTR{quarter}/form.{day:%Y%m%d}.idx"


def quarter_index_files(session, year: int, quarter: int) -> set | None:
    """Names of the daily index files EDGAR has posted for a quarter, or None if unknown."""
    r = sec_get(session, f"{SEC_ARCHIVES}/daily-index/{year}/QTR{quarter}/index.json", missing_ok=True)
    if r is None:
        return None
    try:
        return {item["name"] for item in r.json()["directory"]["item"]}
    except (ValueError, KeyError, TypeError):
        return None


def parse_daily_index(text: str, forms=("D", "D/A")) -> list[dict]:
    """Return the Form D rows from one form.YYYYMMDD.idx file."""
    rows = []
    for line in text.splitlines():
        m = _INDEX_LINE.match(line)
        if not m or m.group("form") not in forms:
            continue
        path = m.group("path")
        accession = path.rsplit("/", 1)[-1].removesuffix(".txt")
        cik = m.group("cik").lstrip("0") or "0"
        nodash = accession.replace("-", "")
        d = m.group("date")
        rows.append({
            "form": m.group("form"),
            "company": m.group("company").strip(),
            "cik": cik,
            "filed": f"{d[:4]}-{d[4:6]}-{d[6:]}",
            "accession": accession,
            "xml_url": f"{SEC_ARCHIVES}/data/{cik}/{nodash}/primary_doc.xml",
            "index_url": f"{SEC_ARCHIVES}/data/{cik}/{nodash}/{accession}-index.htm",
        })
    return rows


# ---------------------------------------------------------------- Form D XML

def _strip_ns(root: ET.Element) -> ET.Element:
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def _text(el, path: str):
    if el is None:
        return None
    found = el.find(path)
    if found is None or found.text is None:
        return None
    return found.text.strip() or None


def _money(value):
    """Form D amounts are numbers, 'Indefinite', or -1. Return float or None."""
    if value is None:
        return None
    try:
        n = float(value)
    except ValueError:
        return None
    return n if n >= 0 else None


def parse_form_d(xml_text: str) -> dict:
    root = _strip_ns(ET.fromstring(xml_text))
    issuer = root.find("primaryIssuer")
    od = root.find("offeringData")
    addr = issuer.find("issuerAddress") if issuer is not None else None

    year_el = issuer.find("yearOfInc") if issuer is not None else None
    inc_year = _text(year_el, "value")
    young = _text(year_el, "withinFiveYears") == "true" or (
        year_el is not None and year_el.find("yetToBeFormed") is not None
    )

    ig = od.find("industryGroup") if od is not None else None
    fund_info = ig.find("investmentFundInfo") if ig is not None else None

    types = od.find("typesOfSecuritiesOffered") if od is not None else None
    securities = []
    if types is not None:
        for child in types:
            if (child.text or "").strip() == "true" and child.tag.startswith("is"):
                securities.append(child.tag[2:].removesuffix("Type"))
    other_desc = _text(types, "descriptionOfOtherType")

    exemptions = []
    fee = od.find("federalExemptionsExclusions") if od is not None else None
    if fee is not None:
        exemptions = [i.text.strip() for i in fee.findall("item") if i.text]

    sales = od.find("offeringSalesAmounts") if od is not None else None
    first_sale_el = od.find("typeOfFiling/dateOfFirstSale") if od is not None else None

    people = []
    for p in root.findall("relatedPersonsList/relatedPersonInfo"):
        first = _text(p, "relatedPersonName/firstName") or ""
        last = _text(p, "relatedPersonName/lastName") or ""
        roles = [r.text.strip() for r in p.findall("relatedPersonRelationshipList/relationship") if r.text]
        name = f"{first} {last}".strip()
        if name and name.lower() not in ("n/a", "na", "none"):
            people.append({"name": name, "roles": roles})

    return {
        "name": _text(issuer, "entityName"),
        "entity_type": _text(issuer, "entityType"),
        "jurisdiction": _text(issuer, "jurisdictionOfInc"),
        "inc_year": inc_year,
        "young": bool(young),
        "street": _text(addr, "street1"),
        "city": _text(addr, "city"),
        "state": _text(addr, "stateOrCountry"),
        "zip": _text(addr, "zipCode"),
        "phone": _text(issuer, "issuerPhoneNumber"),
        "industry": _text(ig, "industryGroupType"),
        "fund_type": _text(fund_info, "investmentFundType"),
        "revenue_range": _text(od, "issuerSize/revenueRange"),
        "exemptions": exemptions,
        "is_amendment": _text(od, "typeOfFiling/newOrAmendment/isAmendment") == "true",
        "first_sale": _text(first_sale_el, "value"),
        "securities": securities,
        "other_security": other_desc,
        "business_combination": _text(od, "businessCombinationTransaction/isBusinessCombinationTransaction") == "true",
        "min_investment": _money(_text(od, "minimumInvestmentAccepted")),
        "offering_amount": _money(_text(sales, "totalOfferingAmount")),
        "amount_sold": _money(_text(sales, "totalAmountSold")),
        "remaining": _money(_text(sales, "totalRemaining")),
        "investors": int(_money(_text(od, "investors/totalNumberAlreadyInvested")) or 0),
        "people": people[:8],
        "signer_title": _text(root, ".//signatureBlock/signature/signatureTitle"),
    }
