from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
import os

import pandas as pd
import requests
import xarray as xr
from wavespectra.input.ndbc import from_ndbc

OPENDAP_BASE = "https://dods.ndbc.noaa.gov/thredds/dodsC/data/swden"
HTTP_BASE = "https://dods.ndbc.noaa.gov/thredds/fileServer/data/swden"

REALTIME_TAG = "9999"
REALTIME_LOOKBACK_DAYS = 45
DEFAULT_DIRECTIONAL_RESOLUTION_DEG = 10.0
DEFAULT_TIME_TOLERANCE = "1h"
OPENDAP_ENGINES = ("netcdf4", "pydap")

HTTP_TIMEOUT = (20, 180)
CHUNK_SIZE = 1024 * 1024


class NDBCDownloadError(RuntimeError):
    """Raised when an NDBC spectral dataset cannot be opened or interpreted."""


@dataclass(frozen=True)
class SelectionInfo:
    requested_time_utc: pd.Timestamp
    used_time_utc: pd.Timestamp
    nearest_index: int | None
    delta_minutes: float


@dataclass(frozen=True)
class DatasetSourceInfo:
    station_id: str
    opendap_url: str
    http_url: str
    year_tag: str
    is_realtime: bool


def to_utc_timestamp(value: datetime | pd.Timestamp | str) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    if ts.tzinfo is None:
        return ts.tz_localize("UTC")
    return ts.tz_convert("UTC")


def _to_dataset_time_key(value: datetime | pd.Timestamp | str) -> pd.Timestamp:
    return to_utc_timestamp(value).tz_localize(None)


def choose_year_tag(
    requested_time_utc: datetime | pd.Timestamp | str,
    now_utc: datetime | pd.Timestamp | str | None = None,
) -> str:
    requested = to_utc_timestamp(requested_time_utc)
    now = pd.Timestamp.now(tz="UTC") if now_utc is None else to_utc_timestamp(now_utc)

    if requested >= now - pd.Timedelta(days=REALTIME_LOOKBACK_DAYS):
        return REALTIME_TAG
    return f"{requested.year}"


def describe_dataset_source(
    station_id: str,
    requested_time_utc: datetime | pd.Timestamp | str,
    now_utc: datetime | pd.Timestamp | str | None = None,
) -> DatasetSourceInfo:
    year_tag = choose_year_tag(requested_time_utc, now_utc=now_utc)
    filename = f"{station_id}w{year_tag}.nc"
    return DatasetSourceInfo(
        station_id=station_id,
        opendap_url=f"{OPENDAP_BASE}/{station_id}/{filename}",
        http_url=f"{HTTP_BASE}/{station_id}/{filename}",
        year_tag=year_tag,
        is_realtime=(year_tag == REALTIME_TAG),
    )


def _open_remote_subset_via_opendap(
    url: str,
    requested_key: pd.Timestamp,
    tolerance_td: pd.Timedelta,
    directional: bool,
    dd: float,
):
    errors = []

    for engine in OPENDAP_ENGINES:
        try:
            xr_ds = xr.open_dataset(url, engine=engine)
            if "time" not in xr_ds.coords and "time" not in xr_ds:
                raise NDBCDownloadError(f"No time coordinate found in dataset: {url}")

            ds_one = xr_ds.sel(time=[requested_key], method="nearest", tolerance=tolerance_td)
            spec = from_ndbc(ds_one, directional=directional, dd=dd)
            used_time = pd.to_datetime(ds_one.time.values[0], utc=True)
            return spec, used_time
        except Exception as exc:  # pragma: no cover - network/runtime dependent
            errors.append(f"engine='{engine}': {exc}")

    raise NDBCDownloadError("\n".join(errors))


def _download_file(http_url: str) -> str:
    suffix = Path(http_url).suffix or ".nc"

    with requests.get(http_url, stream=True, timeout=HTTP_TIMEOUT) as response:
        response.raise_for_status()
        with NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                if chunk:
                    tmp.write(chunk)
            return tmp.name


def _open_local_subset(
    local_path: str,
    requested_key: pd.Timestamp,
    tolerance_td: pd.Timedelta,
    directional: bool,
    dd: float,
):
    xr_ds = xr.open_dataset(local_path, engine="netcdf4")
    if "time" not in xr_ds.coords and "time" not in xr_ds:
        raise NDBCDownloadError(f"No time coordinate found in local dataset: {local_path}")

    ds_one = xr_ds.sel(time=[requested_key], method="nearest", tolerance=tolerance_td)
    spec = from_ndbc(ds_one, directional=directional, dd=dd)
    used_time = pd.to_datetime(ds_one.time.values[0], utc=True)
    return spec, used_time


def open_directional_dataset(
    opendap_url: str,
    http_url: str,
    requested_time_utc: datetime | pd.Timestamp | str,
    directional: bool = True,
    dd: float = DEFAULT_DIRECTIONAL_RESOLUTION_DEG,
    tolerance: str | pd.Timedelta = DEFAULT_TIME_TOLERANCE,
):
    """Open only the nearest requested time from an NDBC spectral dataset.

    First try the remote OPeNDAP endpoint. If the THREDDS connection times out or
    otherwise fails, fall back to downloading the same NetCDF file over HTTP and
    open the requested slice locally.
    """
    requested_utc = to_utc_timestamp(requested_time_utc)
    requested_key = _to_dataset_time_key(requested_utc)
    tolerance_td = pd.Timedelta(tolerance)

    try:
        spec, used_time = _open_remote_subset_via_opendap(
            opendap_url,
            requested_key,
            tolerance_td,
            directional,
            dd,
        )
    except Exception as opendap_exc:  # pragma: no cover - network/runtime dependent
        local_path = None
        try:
            local_path = _download_file(http_url)
            spec, used_time = _open_local_subset(
                local_path,
                requested_key,
                tolerance_td,
                directional,
                dd,
            )
        except Exception as http_exc:  # pragma: no cover - network/runtime dependent
            raise NDBCDownloadError(
                "Could not retrieve NDBC spectral dataset.\n\n"
                f"OPeNDAP attempt failed:\n{opendap_exc}\n\n"
                f"HTTP fallback failed:\n{http_exc}\n\n"
                f"OPeNDAP URL: {opendap_url}\n"
                f"HTTP URL: {http_url}"
            ) from http_exc
        finally:
            if local_path and os.path.exists(local_path):
                os.remove(local_path)

    delta_minutes = abs((used_time - requested_utc).total_seconds()) / 60.0
    info = SelectionInfo(
        requested_time_utc=requested_utc,
        used_time_utc=used_time,
        nearest_index=None,
        delta_minutes=delta_minutes,
    )
    return spec, info
