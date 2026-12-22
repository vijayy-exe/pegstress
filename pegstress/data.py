"""Published Singapore interest rates, fetched once and cached.

Where the rates come from, and why not from MAS directly: the MAS API Gateway
served a maintenance page on every attempt on 20 and 21 Dec 2026, so the
fallback named in docs/history/PREBUILD_CHECKS.md is used instead. The dataset below is
published on data.gov.sg by the Singapore Department of Statistics, which
names the Monetary Authority of Singapore as its source and SingStat table
M700071 as the table it was adapted from.

Attribution is required by the licence and is written into the cache file, so
that anything printing these numbers can print where they came from. Nothing
here implies that MAS endorses this tool; the licence forbids that and so does
CLAUDE.md.

A note for anyone extending this: the API returns 403 to a request with no User
Agent header. The novelty research behind docs/history/PREBUILD_CHECKS.md recorded 403s on
every call, which is the same symptom.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any

DATASET_ID = "d_5fe5a4bb4a1ecc4d8a56a095832e2b24"
DATASET_NAME = "Current Banks Interest Rates (End Of Period), Monthly"
DATASTORE_URL = "https://data.gov.sg/api/action/datastore_search"
DATASET_PAGE = f"https://data.gov.sg/datasets/{DATASET_ID}/view"
LICENCE = "Singapore Open Data Licence version 1.0"
LICENCE_URL = "https://data.gov.sg/open-data-licence"
USER_AGENT = "pegstress/0.1 (unofficial stablecoin reserve simulator)"

CACHE_NAME = "sg_interest_rates.json"

# Which published series stands in for the yield on each asset class. Every one
# of these is an assumption made by this tool, not a statement by any issuer or
# by MAS, and each is printed with the report.
SERIES_FOR_CLASS = {
    "cash": None,  # physical cash and balances at par earn nothing here
    "bank_deposit": "Singapore Overnight Rate Average",
    "mas_bill": "Government Securities - 1-Year Treasury Bills Yield",
    "sgs": "Government Securities - 2-Year Bond Yield",
    "other": "Compounded Singapore Overnight Rate Average (SORA) - 3 Month",
}


class DataError(RuntimeError):
    """Raised when published data cannot be fetched or read."""


def attribution(retrieved: str) -> str:
    """The notice the licence asks for, naming the dataset, the access date and
    the source, with a link to the licence."""
    return (
        f"Contains information from {DATASET_NAME} accessed on {retrieved} from "
        f"data.gov.sg ({DATASET_PAGE}), published by the Singapore Department of "
        f"Statistics with the Monetary Authority of Singapore named as its source, "
        f"made available under the terms of the {LICENCE} ({LICENCE_URL}). "
        "This tool is not endorsed by, affiliated with or certified by either body."
    )


def _get(url: str, timeout: float = 30.0) -> dict:
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise DataError(f"{url}: HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise DataError(f"{url}: {exc}") from exc


def fetch(cache_dir: str | Path = "data/cache", force: bool = False) -> dict[str, Any]:
    """Fetch the rates and write them to the cache with today's date.

    Returns the cached payload. With force false an existing cache is returned
    untouched, so a report run never silently depends on the network.
    """
    directory = Path(cache_dir)
    path = directory / CACHE_NAME
    if path.exists() and not force:
        return load(cache_dir)

    payload_in = _get(f"{DATASTORE_URL}?resource_id={DATASET_ID}&limit=100")
    if not payload_in.get("success"):
        raise DataError(f"{DATASTORE_URL}: the API reported failure")
    records = payload_in.get("result", {}).get("records")
    if not records:
        raise DataError(f"{DATASTORE_URL}: no records returned")

    retrieved = date.today().isoformat()
    payload = {
        "retrieved_at": retrieved,
        "dataset_id": DATASET_ID,
        "dataset_name": DATASET_NAME,
        "source_url": DATASET_PAGE,
        "licence": LICENCE,
        "licence_url": LICENCE_URL,
        "attribution": attribution(retrieved),
        "records": records,
    }
    directory.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True))
    return payload


def load(cache_dir: str | Path = "data/cache") -> dict[str, Any]:
    path = Path(cache_dir) / CACHE_NAME
    if not path.exists():
        raise DataError(
            f"{path}: no cached rates. Run `pegstress fetch-data` to retrieve them."
        )
    return json.loads(path.read_text())


_MONTHS = {
    month: number
    for number, month in enumerate(
        ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
        start=1,
    )
}


def _period_order(column: str) -> tuple[int, int] | None:
    """Sort key for a column named like 2026Nov. Columns that are not months
    come back as None and are ignored."""
    if len(column) != 7 or not column[:4].isdigit():
        return None
    month = _MONTHS.get(column[4:])
    return (int(column[:4]), month) if month else None


def latest_period(payload: dict[str, Any]) -> str:
    """The most recent month in the cached records that has any value.

    The dataset is published one column per month, named like 2026Nov. The month
    is read out of the name rather than taken from the order of the columns: the
    cache is written with its keys sorted, which puts 1988Apr first.
    """
    records = payload["records"]
    if not records:
        raise DataError("cached payload holds no records")
    dated = [
        (order, column)
        for column in records[0]
        if column not in {"DataSeries", "_id"} and (order := _period_order(column))
    ]
    for _, column in sorted(dated, reverse=True):
        if any(record.get(column) not in (None, "", "na", "-") for record in records):
            return column
    raise DataError("no month in the cached payload has any value")


def rates(payload: dict[str, Any], period: str | None = None) -> dict[str, float]:
    """Every series in the cache for one month, as a fraction rather than a
    percentage. The published figures are percentages a year."""
    month = period or latest_period(payload)
    out: dict[str, float] = {}
    for record in payload["records"]:
        value = record.get(month)
        if value in (None, "", "na", "-"):
            continue
        try:
            out[record["DataSeries"].strip()] = float(value) / 100.0
        except (TypeError, ValueError):
            continue
    if not out:
        raise DataError(f"no usable values for {month}")
    return out


def yields_by_class(
    payload: dict[str, Any], period: str | None = None
) -> dict[str, dict[str, Any]]:
    """The yield this tool assigns to each asset class, with the series it came
    from and the month it is dated, so a report can print all three."""
    month = period or latest_period(payload)
    available = rates(payload, month)
    out: dict[str, dict[str, Any]] = {}
    for asset_class, series in SERIES_FOR_CLASS.items():
        if series is None:
            out[asset_class] = {
                "yield_pa": 0.0,
                "series": None,
                "period": month,
                "note": "assumed zero: cash at par earns nothing in this model",
            }
            continue
        if series not in available:
            out[asset_class] = {
                "yield_pa": None,
                "series": series,
                "period": month,
                "note": "series not present in the cached data",
            }
            continue
        out[asset_class] = {
            "yield_pa": available[series],
            "series": series,
            "period": month,
            "note": "published rate used as a stand in for this asset class",
        }
    return out
