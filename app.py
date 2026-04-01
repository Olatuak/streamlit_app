from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
from zoneinfo import ZoneInfo

import pandas as pd
import pydeck as pdk
import streamlit as st

from buoys import BUOYS, BUOYS_BY_ID
from ndbc_io import NDBCDownloadError, describe_dataset_source, open_directional_dataset
from plotting import plot_directional_spectrum

st.set_page_config(page_title="NDBC Directional Spectra App", layout="wide")


def build_buoy_dataframe() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "station_id": buoy.station_id,
                "name": buoy.name,
                "region": buoy.region,
                "latitude": buoy.latitude,
                "longitude": buoy.longitude,
                "label": f"{buoy.station_id} — {buoy.name}",
            }
            for buoy in BUOYS
        ]
    )


def build_map(df: pd.DataFrame):
    layer = pdk.Layer(
        "ScatterplotLayer",
        data=df,
        id="buoys",
        get_position="[longitude, latitude]",
        get_radius=70000,
        pickable=True,
        auto_highlight=True,
        stroked=True,
        filled=True,
        radius_min_pixels=8,
        radius_max_pixels=18,
        get_fill_color=[25, 118, 210, 180],
        get_line_color=[0, 0, 0, 255],
        line_width_min_pixels=1,
    )

    deck = pdk.Deck(
        map_style=None,
        initial_view_state=pdk.ViewState(
            latitude=31.5,
            longitude=-90.0,
            zoom=2.2,
            pitch=0,
        ),
        layers=[layer],
        tooltip={"text": "{label}\n{region}"},
    )

    return st.pydeck_chart(
        deck,
        on_select="rerun",
        selection_mode="single-object",
        key="buoy_map",
        height=500,
    )


def extract_selected_station_id(event: Any) -> Optional[str]:
    if event is None:
        return None

    selection = getattr(event, "selection", None)
    if selection is None and isinstance(event, dict):
        selection = event.get("selection", event)
    if selection is None:
        return None

    objects = getattr(selection, "objects", None)
    if objects is None and isinstance(selection, dict):
        objects = selection.get("objects")
    if not objects:
        return None

    buoy_objects = objects.get("buoys") if isinstance(objects, dict) else None
    if not buoy_objects:
        return None

    first = buoy_objects[0]
    if isinstance(first, dict):
        return first.get("station_id")
    return None


def combine_user_datetime(date_value, time_value, tz_name: str) -> pd.Timestamp:
    local_dt = datetime.combine(date_value, time_value)
    localized = pd.Timestamp(local_dt, tz=ZoneInfo(tz_name))
    return localized.tz_convert("UTC")


st.title("Directional wave spectra from selected NDBC buoys")
st.write(
    "Click a buoy on the map, choose a date and time, and the app will open the "
    "NDBC THREDDS NetCDF spectral dataset, pull only the nearest time record, and "
    "plot the directional wave spectrum."
)

st.info(
    "NDBC timestamps are UTC/GMT. The app converts your chosen date/time to UTC and "
    "uses the nearest available record from either the recent realtime file or the "
    "historical yearly file. If OPeNDAP times out, the app falls back to an HTTP "
    "download of the same NetCDF file."
)

df_buoys = build_buoy_dataframe()
map_event = build_map(df_buoys)
selected_station_from_map = extract_selected_station_id(map_event)

with st.sidebar:
    st.header("Controls")
    tz_name = st.selectbox("Time zone for your input", ["UTC", "America/New_York"], index=0)
    date_value = st.date_input("Date")
    time_value = st.time_input("Time")

    fallback_station = st.selectbox(
        "Fallback buoy selector",
        options=df_buoys["station_id"].tolist(),
        format_func=lambda sid: f"{sid} — {BUOYS_BY_ID[sid].name}",
    )

selected_station_id = selected_station_from_map or fallback_station
selected_buoy = BUOYS_BY_ID[selected_station_id]
requested_time_utc = combine_user_datetime(date_value, time_value, tz_name)
source_info = describe_dataset_source(selected_station_id, requested_time_utc)

col1, col2 = st.columns([1.1, 1.3])

with col1:
    st.subheader("Selected buoy")
    st.markdown(
        f"**{selected_buoy.station_id} — {selected_buoy.name}**  \n"
        f"Region: {selected_buoy.region}  \n"
        f"Lat/Lon: {selected_buoy.latitude:.3f}, {selected_buoy.longitude:.3f}"
    )
    if selected_station_from_map:
        st.success("Selection came from the map click.")
    else:
        st.caption("No map click detected yet, so the fallback selector is being used.")

    st.write(f"Requested time in UTC: `{requested_time_utc.strftime('%Y-%m-%d %H:%M:%S %Z')}`")

with st.spinner("Opening the nearest NDBC time record and building the spectrum..."):
    try:
        spec_slice, selection_info = open_directional_dataset(
            opendap_url=source_info.opendap_url,
            http_url=source_info.http_url,
            requested_time_utc=requested_time_utc,
            directional=True,
        )
        fig = plot_directional_spectrum(spec_slice, as_period=True)
    except NDBCDownloadError as exc:
        st.error(str(exc))
        st.stop()
    except Exception as exc:
        st.exception(exc)
        st.stop()

with col1:
    st.subheader("Nearest available observation")
    st.write(f"Used time: `{selection_info.used_time_utc.strftime('%Y-%m-%d %H:%M:%S %Z')}`")
    st.write(f"Time difference: `{selection_info.delta_minutes:.1f}` minutes")
    st.caption("Only this nearest time slice is opened and converted to a directional spectrum.")

    with st.expander("Show dataset source"):
        st.write(f"Station: `{source_info.station_id}`")
        st.write(f"Dataset tag: `{source_info.year_tag}`")
        st.write(f"Realtime dataset: `{source_info.is_realtime}`")
        st.write("OPeNDAP URL")
        st.code(source_info.opendap_url)
        st.write("HTTP fallback URL")
        st.code(source_info.http_url)

    with st.expander("Show spectrum dimensions"):
        st.write(getattr(spec_slice, "dims", "No dims attribute"))

with col2:
    st.subheader("Directional spectrum")
    st.pyplot(fig, clear_figure=True)

st.markdown("---")
st.markdown(
    "### Ideas for course extensions\n"
    "1. Add a time-series plot of significant wave height next to the polar spectrum.\n"
    "2. Let students inspect bulk parameters from the same THREDDS dataset.\n"
    "3. Add wind arrows or wave bulk parameters for the selected timestamp.\n"
    "4. Move the buoy metadata into a CSV or GeoJSON file."
)
