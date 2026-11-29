"""The latest hourly SwissMetNet measurements of one station, for the live view.

Same source and same parameters as the pipeline (ingestion/weather.py), but the "now" file instead of
the "recent" one: the recent file ends yesterday, the now file has the hours of today. Both are found
through the STAC API, never through a stored URL (D8). The rolling 12 h totals need the 11 hours before
the latest one, so the recent file is added when the now file is too short (e.g. just after midnight).

Timestamps are UTC and mark the END of the hour, as in the pipeline (D14).
"""
import io

import pandas as pd
import requests

from classify import PARAMETERS

STAC_ITEMS = "https://data.geo.admin.ch/api/stac/v1/collections/ch.meteoschweiz.ogd-smn/items/"
TIMEOUT = 30


class WeatherNotAvailable(Exception):
    """The current measurement could not be read (network, file missing or changed)."""


def _asset_link(station: str, marker: str) -> str:
    try:
        response = requests.get(STAC_ITEMS + station.lower(), timeout=TIMEOUT)
        response.raise_for_status()
        assets = response.json()["assets"]
    except (requests.RequestException, KeyError, ValueError) as problem:
        raise WeatherNotAvailable(f"STAC API not reachable for station {station}: {problem}") from problem
    links = [asset["href"] for key, asset in assets.items() if marker in key]
    if not links:
        raise WeatherNotAvailable(f"No file '{marker}' for station {station} in the STAC API.")
    return links[0]


def _read_file(station: str, marker: str) -> pd.DataFrame:
    url = _asset_link(station, marker)
    try:
        response = requests.get(url, timeout=TIMEOUT)
        response.raise_for_status()
    except requests.RequestException as problem:
        raise WeatherNotAvailable(f"Could not download {url}: {problem}") from problem
    file = pd.read_csv(io.BytesIO(response.content), sep=";", encoding="cp1252")
    missing = [name for name in ["station_abbr", "reference_timestamp", *PARAMETERS] if name not in file.columns]
    if missing:
        raise WeatherNotAvailable(f"{url}: columns missing {missing}; the file format may have changed.")
    rows = pd.DataFrame({
        "station": station,
        "observed_at": pd.to_datetime(file["reference_timestamp"], format="%d.%m.%Y %H:%M", utc=True),
    })
    for name in PARAMETERS:
        rows[name] = pd.to_numeric(file[name], errors="coerce")
    rows["source_file"] = url.rsplit("/", 1)[-1]
    return rows


def latest_hours(station: str, hours: int = 36, until: pd.Timestamp | None = None) -> pd.DataFrame:
    """The last `hours` hourly rows of one station, now file first, recent file only if needed.

    until (UTC): only hours measured by then, for the test mode of the live view (?test_hour=...).
    The recent file covers this year up to yesterday, so a test hour can go back to 1 January.
    """
    rows = _read_file(station, "_h_now")
    need_recent = rows.empty or rows["observed_at"].max() - rows["observed_at"].min() < pd.Timedelta(hours=12)
    if until is not None:
        need_recent = need_recent or rows["observed_at"].min() > until - pd.Timedelta(hours=12)
    if need_recent:
        recent = _read_file(station, "_h_recent")
        # The now file wins where both have the same hour (it is the newer version of that value).
        rows = pd.concat([recent, rows]).drop_duplicates(["station", "observed_at"], keep="last")
    if until is not None:
        rows = rows[rows["observed_at"] <= until]
    if rows.empty:
        raise WeatherNotAvailable(f"No hourly values for station {station}"
                                  + (f" up to {until:%d.%m.%Y %H:%M} UTC." if until is not None else "."))
    rows = rows.sort_values("observed_at")
    return rows[rows["observed_at"] > rows["observed_at"].max() - pd.Timedelta(hours=hours)].reset_index(drop=True)
