"""Job board parsing with canned API responses (shapes match the public Greenhouse, Lever and Ashby APIs)."""

from tracker import enrich


class R:
    def __init__(self, status, data):
        self.status_code, self._data = status, data

    def json(self):
        return self._data


class FakeSession:
    def __init__(self, routes):
        self.routes = routes

    def get(self, url, timeout=None, **kw):
        for key, resp in self.routes.items():
            if key in url:
                return resp
        return R(404, {})


def test_greenhouse():
    s = FakeSession({"boards-api.greenhouse.io/v1/boards/acme/jobs": R(200, {"jobs": [
        {"title": "Growth Lead", "location": {"name": "New York, NY"}, "absolute_url": "https://x/1"}]})})
    board, jobs = enrich.fetch_jobs(s, "greenhouse", "acme")
    assert board == "https://job-boards.greenhouse.io/acme"
    assert jobs == [{"title": "Growth Lead", "location": "New York, NY", "url": "https://x/1"}]


def test_lever_falls_back_to_eu():
    s = FakeSession({"api.eu.lever.co/v0/postings/acme": R(200, [
        {"text": "Ops Associate", "categories": {"location": "Remote"}, "hostedUrl": "https://y/1"}])})
    board, jobs = enrich.fetch_jobs(s, "lever", "acme")
    assert board == "https://jobs.eu.lever.co/acme" and jobs[0]["title"] == "Ops Associate"


def test_ashby_skips_unlisted():
    s = FakeSession({"api.ashbyhq.com/posting-api/job-board/acme": R(200, {"jobs": [
        {"title": "BD", "location": "NYC", "jobUrl": "https://z/1", "isListed": True},
        {"title": "Hidden", "location": "NYC", "jobUrl": "https://z/2", "isListed": False}]})})
    board, jobs = enrich.fetch_jobs(s, "ashby", "acme")
    assert [j["title"] for j in jobs] == ["BD"]


def test_name_guess_needs_distinctive_name():
    s = FakeSession({})
    assert enrich.find_roles(s, "Acme Inc", None, None) is None  # too short to guess safely
