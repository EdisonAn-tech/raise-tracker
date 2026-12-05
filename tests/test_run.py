"""End-to-end run against the fixtures, with SEC requests served from disk."""

import json
from pathlib import Path

from tracker import edgar, run

FIX = Path(__file__).parent / "fixtures"


class FakeResp:
    def __init__(self, text):
        self.text = text


def fake_get(session, url, missing_ok=False):
    if url.endswith("form.20261203.idx"):
        return FakeResp((FIX / "form.20261203.idx").read_text())
    if "/2099999/" in url:
        return FakeResp((FIX / "startup.xml").read_text())
    if "/2099998/" in url:
        return FakeResp((FIX / "fund.xml").read_text())
    if "/2099997/" in url:
        return FakeResp((FIX / "realestate.xml").read_text())
    return None


def test_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(edgar, "sec_get", fake_get)
    monkeypatch.setattr(run, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(run, "COMPANIES", tmp_path / "companies.json")
    monkeypatch.setattr(run, "OUT_DIR", tmp_path / "docs")
    monkeypatch.setenv("SEC_USER_AGENT", "Test Runner test@example.com")
    monkeypatch.setattr("sys.argv", ["run", "--days", "2", "--skip-enrich"])

    import datetime as dt

    class FixedDT(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return dt.datetime(2026, 12, 4, 12, 0, tzinfo=dt.timezone.utc)

    monkeypatch.setattr(run, "datetime", FixedDT)
    run.main()

    rows = json.loads((tmp_path / "docs" / "companies.json").read_text())
    assert [r["name"] for r in rows] == ["Example Care"]
    assert rows[0]["tags"] == ["healthtech", "nyc", "venture", "young"]
    meta = json.loads((tmp_path / "docs" / "meta.json").read_text())
    assert meta["counts_by_day"]["2026-12-03"] == {"operating": 1, "fund": 1, "real_estate": 1}

    # A second run must not fetch or count the same filings again.
    run.main()
    meta = json.loads((tmp_path / "docs" / "meta.json").read_text())
    assert meta["counts_by_day"]["2026-12-03"]["fund"] == 1
