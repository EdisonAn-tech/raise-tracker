"""Decide whether a Form D is an operating company, a fund, or real estate, and add tags."""

import re

from . import config

_FUND_NAME = re.compile(
    r"""(
        \bfund(s)?\b | \bl\.?\s?p\.?$ | \blp\b | \bspv\b | co-?invest | feeder | \bmaster\b
      | capital\s+partners | \bpartners\s+[ivxl]+\b | \bseries\s+[a-z0-9-]+\b.*\b(llc|lp)\b
      | \b(llc|lp)\b.*\bseries\b | \bopportunit(y|ies)\s+(fund|zone)\b | \bqof\b
      | \b(investors|ventures|holdings|capital)\s+[ivxl]+\b | \b20\d\d\s+(fund|vintage)\b
      | \breit\b | \bportfolio\b | \bsyndicate\b | \bacquisition\s+(corp|company)\b
    )""",
    re.IGNORECASE | re.VERBOSE,
)

# Short keywords ("care", "med", "rx") must match a whole word so "Career" or
# "Media" don't count; longer ones match as a prefix so "HealthTap" does.
_HEALTH_WORDS = re.compile(
    "|".join(
        rf"\b{re.escape(k)}\b" if len(k) <= 4 else rf"\b{re.escape(k)}"
        for k in config.HEALTH_KEYWORDS
    ),
    re.IGNORECASE,
)


def category(f: dict) -> str:
    """Return 'fund', 'real_estate', or 'operating'."""
    industry = f.get("industry") or ""
    if industry in config.FUND_INDUSTRIES or f.get("fund_type"):
        return "fund"
    if "PooledInvestmentFund" in (f.get("securities") or []):
        return "fund"
    if any(e.startswith("3C") for e in f.get("exemptions") or []):
        return "fund"
    if _FUND_NAME.search(f.get("name") or ""):
        return "fund"
    if industry in config.REAL_ESTATE_INDUSTRIES:
        return "real_estate"
    return "operating"


def is_nyc(f: dict) -> bool:
    zip_code = (f.get("zip") or "").strip()
    city = (f.get("city") or "").strip().lower()
    state = (f.get("state") or "").strip().upper()
    if state != "NY":
        return False
    return zip_code.startswith(config.NYC_ZIP_PREFIXES) or city in config.NYC_CITIES


def raise_amount(f: dict):
    sold = f.get("amount_sold")
    if sold:
        return sold
    return f.get("offering_amount")


def is_venture_size(f: dict) -> bool:
    amount = raise_amount(f)
    return amount is not None and config.VENTURE_MIN <= amount <= config.VENTURE_MAX


def is_healthtech(f: dict, blurb: str = "") -> bool:
    if (f.get("industry") or "") in config.HEALTH_INDUSTRIES:
        return True
    return bool(_HEALTH_WORDS.search(f"{f.get('name') or ''} {blurb or ''}"))


def tags(f: dict, blurb: str = "") -> list[str]:
    out = []
    if is_healthtech(f, blurb):
        out.append("healthtech")
    if is_nyc(f):
        out.append("nyc")
    if is_venture_size(f):
        out.append("venture")
    if f.get("young"):
        out.append("young")
    return out
