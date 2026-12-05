"""Settings for the Form D tracker. Edit these to change what gets tagged and kept."""

# Tag a raise as "venture-size" when the amount sold (or the offering size, if
# nothing has been sold yet) falls in this range, in US dollars.
VENTURE_MIN = 2_000_000
VENTURE_MAX = 150_000_000

# How many days of companies the dashboard shows. Older companies stay in the
# raw data but are left off the page so it loads fast.
DASHBOARD_DAYS = 180

# Re-check open roles for a company when the last check is older than this.
ROLES_REFRESH_DAYS = 7

# Industry groups on Form D that count as healthtech.
HEALTH_INDUSTRIES = {
    "Biotechnology",
    "Health Insurance",
    "Hospitals and Physicians",
    "Pharmaceuticals",
    "Other Health Care",
}

# Words in a company name or website blurb that also mark it as healthtech.
HEALTH_KEYWORDS = [
    "health", "care", "clinic", "clinical", "medical", "medicine", "med", "bio",
    "therapeutic", "therapeutics", "pharma", "patient", "dental", "diagnostic",
    "diagnostics", "rx", "wellness", "mental", "behavioral", "surgical", "surgery",
    "hospital", "nurse", "nursing", "physician", "doctor", "telehealth", "fertility",
    "genomic", "genomics", "oncology", "cardio", "neuro", "pediatric", "senior care",
    "longevity", "biotech", "medtech", "life sciences",
]

# Industry groups that are funds or investment vehicles, not operating companies.
FUND_INDUSTRIES = {"Pooled Investment Fund", "Investing"}

# Industry groups that are real estate deals, not startups.
REAL_ESTATE_INDUSTRIES = {
    "Commercial", "Construction", "REITS and Finance", "Residential", "Other Real Estate",
}

# NYC: ZIP code prefixes for the five boroughs.
NYC_ZIP_PREFIXES = ("100", "101", "102", "103", "104", "111", "112", "113", "114", "116")
NYC_CITIES = {
    "new york", "new york city", "nyc", "brooklyn", "bronx", "the bronx", "queens",
    "staten island", "long island city", "astoria", "flushing", "jamaica",
}

# Default words the dashboard highlights in job titles. You can change them on the page.
ROLE_KEYWORDS = [
    "growth", "partnership", "operations", "community", "business development",
    "chief of staff", "strategy", "go-to-market", "gtm", "founding",
]
