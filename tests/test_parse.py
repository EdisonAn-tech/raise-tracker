"""Run with: python -m pytest tests  (fixtures are made-up filings in the Form D XML format)"""

from pathlib import Path

from tracker import classify, edgar, enrich

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return edgar.parse_form_d((FIX / name).read_text())


def test_daily_index_keeps_only_form_d():
    rows = edgar.parse_daily_index((FIX / "form.20261203.idx").read_text())
    assert [r["form"] for r in rows] == ["D", "D", "D/A"]
    first = rows[0]
    assert first["cik"] == "2099999"
    assert first["filed"] == "2026-12-03"
    assert first["accession"] == "0002099999-26-000001"
    assert first["xml_url"].endswith("/data/2099999/000209999926000001/primary_doc.xml")


def test_parse_startup():
    f = load("startup.xml")
    assert f["name"] == "Example Care Labs, Inc."
    assert f["city"] == "NEW YORK" and f["zip"] == "10013"
    assert f["amount_sold"] == 12_500_000
    assert f["investors"] == 9
    assert f["young"] is True and f["inc_year"] == "2023"
    assert f["securities"] == ["Equity", "OptionToAcquire"]
    assert f["people"][0] == {"name": "Jane Sample", "roles": ["Executive Officer", "Director"]}
    assert f["first_sale"] == "2026-11-20"
    assert f["signer_title"] == "CEO"


def test_classify():
    startup, fund, re_deal = load("startup.xml"), load("fund.xml"), load("realestate.xml")
    assert classify.category(startup) == "operating"
    assert classify.category(fund) == "fund"
    assert fund["offering_amount"] is None  # "Indefinite"
    assert classify.category(re_deal) == "real_estate"
    assert classify.tags(startup) == ["healthtech", "nyc", "venture", "young"]


def test_fund_names():
    for name in ["Acme Ventures III, L.P.", "XYZ SPV LLC", "Foo Co-Invest Fund", "Bar Capital Partners IV",
                 "Rolling Fund 2026", "Series 12, a series of Baz LLC"]:
        assert classify.category({"name": name}) == "fund", name
    for name in ["Ramp Business Corporation", "Partnerly Inc.", "Fundamental Robotics, Inc."]:
        assert classify.category({"name": name}) == "operating", name


def test_health_words():
    assert classify.is_healthtech({"name": "HealthTap Inc"})
    assert classify.is_healthtech({"name": "Acme", }, "Virtual care for seniors")
    assert not classify.is_healthtech({"name": "Career Media Inc"})


def test_nyc():
    assert classify.is_nyc({"state": "NY", "zip": "11201", "city": "BROOKLYN"})
    assert not classify.is_nyc({"state": "NY", "zip": "14604", "city": "ROCHESTER"})


def test_names_and_domains():
    assert enrich.clean_name("Example Care Labs, Inc.") == "Example Care"
    assert enrich.domain_candidates("Acme Health, Inc.")[:2] == ["acmehealth.com", "acmehealth.ai"]
    assert enrich.ats_from_page('<a href="https://jobs.ashbyhq.com/acmehealth">Jobs</a>') == ("ashby", "acmehealth")
    assert enrich.ats_from_page('src="https://boards.greenhouse.io/embed/job_board?for=acme"') == ("greenhouse", "acme")


def test_page_match_rejects_parked():
    page = "<title>acmehealth.com is for sale | HugeDomains</title>"
    assert not enrich._page_matches("Acme Health Inc", "https://acmehealth.com", page)
    page = '<title>Acme Health | Primary care at home</title><meta name="description" content="x">'
    assert enrich._page_matches("Acme Health Inc", "https://acmehealth.com", page)
