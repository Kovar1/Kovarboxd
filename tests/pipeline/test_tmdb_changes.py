import logging
from datetime import date

from pipeline.tmdb import CHANGES_MAX_PAGES, TmdbClient


class FakeClient(TmdbClient):
    def __init__(self, handler):
        self._handler = handler
        self.requests = []

    def get(self, path, params=None):
        self.requests.append((path, dict(params or {})))
        return self._handler(path, params or {})


def test_changed_movie_ids_normal_pagination():
    pages = {1: {"results": [{"id": 1}, {"id": 2}], "total_pages": 2}, 2: {"results": [{"id": 2}, {"id": 3}], "total_pages": 2}}
    client = FakeClient(lambda path, params: pages[params["page"]])
    assert client.changed_movie_ids(date(2026, 12, 20), date(2026, 12, 21)) == {1, 2, 3}
    assert [params["page"] for _, params in client.requests] == [1, 2]


def test_changed_movie_ids_splits_multiday_window():
    def handler(path, params):
        start, end, page = params["start_date"], params["end_date"], params["page"]
        if (start, end) == ("2026-12-19", "2026-12-21"):
            return {"results": [{"id": 999}], "total_pages": CHANGES_MAX_PAGES + 1}
        if (start, end) == ("2026-12-19", "2026-12-20"):
            return {1: {"results": [{"id": 10}], "total_pages": 2}, 2: {"results": [{"id": 20}], "total_pages": 2}}[page]
        if (start, end) == ("2026-12-21", "2026-12-21"):
            return {"results": [{"id": 30}], "total_pages": 1}
        raise AssertionError(f"Unexpected window: {start}..{end}")
    client = FakeClient(handler)
    assert client.changed_movie_ids(date(2026, 12, 19), date(2026, 12, 21)) == {10, 20, 30}
    assert [p["page"] for _, p in client.requests] == [1, 1, 2, 1]


def test_changed_movie_ids_caps_single_day_and_warns(caplog):
    client = FakeClient(lambda path, params: {"results": [{"id": params["page"]}], "total_pages": CHANGES_MAX_PAGES + 100})
    day = date(2026, 12, 21)
    with caplog.at_level(logging.WARNING, logger="pipeline.tmdb"):
        ids = client.changed_movie_ids(day, day)
    assert len(client.requests) == CHANGES_MAX_PAGES
    assert max(p["page"] for _, p in client.requests) == CHANGES_MAX_PAGES
    assert ids == set(range(1, CHANGES_MAX_PAGES + 1))
    assert any("capping at 500" in r.message for r in caplog.records)
