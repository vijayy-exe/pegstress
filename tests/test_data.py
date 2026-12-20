"""The published rate cache. No test here touches the network: the fetch is
exercised against a stub, and everything else reads a fixture."""

from __future__ import annotations

import json

import pytest

from pegstress import data

FIXTURE = {
    "retrieved_at": "2026-12-21",
    "dataset_id": data.DATASET_ID,
    "dataset_name": data.DATASET_NAME,
    "source_url": data.DATASET_PAGE,
    "licence": data.LICENCE,
    "licence_url": data.LICENCE_URL,
    "attribution": data.attribution("2026-12-21"),
    "records": [
        {
            "_id": 1,
            "DataSeries": "Government Securities - 2-Year Bond Yield",
            "1988Apr": "3.8",
            "2026Oct": "1.87",
            "2026Nov": "1.99",
        },
        {
            "_id": 2,
            "DataSeries": "Government Securities - 1-Year Treasury Bills Yield",
            "1988Apr": "3.21",
            "2026Oct": "1.9",
            "2026Nov": "1.86",
        },
        {
            "_id": 3,
            "DataSeries": "Singapore Overnight Rate Average",
            "1988Apr": "na",
            "2026Oct": "1.5526",
            "2026Nov": "1.4484",
        },
        {
            "_id": 4,
            "DataSeries": "Compounded Singapore Overnight Rate Average (SORA) - 3 Month",
            "1988Apr": "na",
            "2026Oct": "1.297",
            "2026Nov": "1.3916",
        },
    ],
}


@pytest.fixture
def cache(tmp_path):
    directory = tmp_path / "cache"
    directory.mkdir()
    # Keys sorted, as the real cache is written, which is what broke the first
    # version of latest_period.
    (directory / data.CACHE_NAME).write_text(json.dumps(FIXTURE, sort_keys=True))
    return directory


def test_the_latest_period_is_the_newest_month_not_the_first_column(cache):
    assert data.latest_period(data.load(cache)) == "2026Nov"


def test_rates_are_fractions_not_percentages(cache):
    rates = data.rates(data.load(cache))
    assert rates["Government Securities - 2-Year Bond Yield"] == pytest.approx(0.0199)


def test_unusable_values_are_skipped(cache):
    rates = data.rates(data.load(cache), "1988Apr")
    assert "Singapore Overnight Rate Average" not in rates
    assert rates["Government Securities - 1-Year Treasury Bills Yield"] == pytest.approx(0.0321)


def test_every_asset_class_gets_a_yield_or_says_why_not(cache):
    by_class = data.yields_by_class(data.load(cache))
    assert set(by_class) == set(data.SERIES_FOR_CLASS)
    assert by_class["cash"]["yield_pa"] == 0.0
    assert "assumed zero" in by_class["cash"]["note"]
    assert by_class["sgs"]["yield_pa"] == pytest.approx(0.0199)
    assert by_class["sgs"]["period"] == "2026Nov"


def test_a_missing_series_is_reported_rather_than_guessed(cache, monkeypatch):
    monkeypatch.setitem(data.SERIES_FOR_CLASS, "other", "A Series That Does Not Exist")
    info = data.yields_by_class(data.load(cache))["other"]
    assert info["yield_pa"] is None
    assert "not present" in info["note"]


def test_attribution_names_the_dataset_the_date_and_the_licence():
    notice = data.attribution("2026-12-21")
    assert data.DATASET_NAME in notice
    assert "2026-12-21" in notice
    assert data.LICENCE in notice
    assert "not endorsed" in notice


def test_a_missing_cache_says_how_to_fill_it(tmp_path):
    with pytest.raises(data.DataError, match="fetch-data"):
        data.load(tmp_path)


def test_fetch_writes_a_cache_with_the_retrieval_date(tmp_path, monkeypatch):
    calls = []

    def stub(url, timeout=30.0):
        calls.append(url)
        return {"success": True, "result": {"records": FIXTURE["records"]}}

    monkeypatch.setattr(data, "_get", stub)
    payload = data.fetch(tmp_path / "cache")
    assert payload["retrieved_at"]
    assert payload["records"] == FIXTURE["records"]
    assert (tmp_path / "cache" / data.CACHE_NAME).exists()
    assert data.DATASET_ID in calls[0]


def test_fetch_does_not_refetch_unless_forced(cache, monkeypatch):
    def explode(url, timeout=30.0):
        raise AssertionError("the network was touched when a cache existed")

    monkeypatch.setattr(data, "_get", explode)
    assert data.fetch(cache)["retrieved_at"] == "2026-12-21"


def test_fetch_reports_an_api_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "_get", lambda url, timeout=30.0: {"success": False})
    with pytest.raises(data.DataError, match="reported failure"):
        data.fetch(tmp_path / "cache")


def test_fetch_reports_an_empty_response(tmp_path, monkeypatch):
    monkeypatch.setattr(
        data, "_get", lambda url, timeout=30.0: {"success": True, "result": {"records": []}}
    )
    with pytest.raises(data.DataError, match="no records"):
        data.fetch(tmp_path / "cache")
