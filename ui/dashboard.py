"""Streamlit operator dashboard (initial prototype UI).

Read/act layer over the FastAPI service. Contains no business logic —
the API is the only writer to the twin, so every rule (state machines,
twin-consistency guards) applies identically from here.
"""

import os
import time
from typing import Any, Dict, List, Optional, Tuple

import altair as alt
import httpx
import pandas as pd
import streamlit as st

API_URL = os.environ.get("ORCH_API_URL", "http://127.0.0.1:8000")

st.set_page_config(page_title="Line Orchestrator", page_icon="🏭", layout="wide")

# Vehicle status -> color (categorical, FAULTED uses the reserved critical
# status color) + shape as a secondary, colorblind-safe encoding.
STATUS_COLORS = {
    "WAITING": "#2a78d6",
    "READY": "#eb6834",
    "MOVING": "#1baf7a",
    "PROCESSING": "#008300",
    "COMPLETE": "#898781",
    "FAULTED": "#d03b3b",
}
STATUS_SHAPES = {
    "WAITING": "circle",
    "READY": "square",
    "MOVING": "triangle-up",
    "PROCESSING": "diamond",
    "COMPLETE": "circle",
    "FAULTED": "cross",
}


def _client() -> httpx.Client:
    return httpx.Client(base_url=API_URL, timeout=5.0)


def fetch(path: str, params: Optional[Dict[str, Any]] = None) -> Any:
    with _client() as client:
        resp = client.get(path, params=params)
        resp.raise_for_status()
        return resp.json()


def post(path: str, payload: Dict[str, Any]) -> Tuple[bool, Any]:
    """POST to the API; returns (ok, body). 4xx detail is surfaced, not raised."""
    with _client() as client:
        resp = client.post(path, json=payload)
        body = resp.json()
        return resp.is_success, body


def flash(ok: bool, body: Any, success_msg: str) -> None:
    if ok:
        st.success(success_msg)
    else:
        st.error(body.get("detail", body))


def factory_floor_chart(
    stations: List[Dict[str, Any]], vehicles: List[Dict[str, Any]]
) -> alt.LayerChart:
    """Live scatter of station layout + vehicle positions — this is what
    lets you *see* the SimPy movement simulation: refresh (or turn on
    auto-refresh) and watch vehicle dots move between stations."""
    station_df = pd.DataFrame(stations)
    vehicle_df = pd.DataFrame(vehicles)

    layers = []
    if not station_df.empty:
        stations_layer = (
            alt.Chart(station_df)
            .mark_square(size=280, color="#c3c2b7", opacity=0.55)
            .encode(
                x=alt.X("x_coordinate:Q", title="X"),
                y=alt.Y("y_coordinate:Q", title="Y"),
                tooltip=["station_name:N", "status:N", "capacity:Q"],
            )
        )
        station_labels = (
            alt.Chart(station_df)
            .mark_text(dy=-18, color="#52514e", fontSize=11)
            .encode(x="x_coordinate:Q", y="y_coordinate:Q", text="station_name:N")
        )
        layers += [stations_layer, station_labels]

    if not vehicle_df.empty:
        vehicles_layer = (
            alt.Chart(vehicle_df)
            .mark_point(size=200, filled=True, strokeWidth=1.5)
            .encode(
                x="x_coordinate:Q",
                y="y_coordinate:Q",
                color=alt.Color(
                    "status:N",
                    scale=alt.Scale(
                        domain=list(STATUS_COLORS), range=list(STATUS_COLORS.values())
                    ),
                    legend=alt.Legend(title="Vehicle status"),
                ),
                shape=alt.Shape(
                    "status:N",
                    scale=alt.Scale(
                        domain=list(STATUS_SHAPES), range=list(STATUS_SHAPES.values())
                    ),
                    legend=None,
                ),
                tooltip=[
                    "vin:N",
                    "status:N",
                    "current_location:N",
                    "destination:N",
                    "speed:Q",
                ],
            )
        )
        layers.append(vehicles_layer)

    return alt.layer(*layers).properties(height=420).interactive()


try:
    fetch("/health")
except httpx.HTTPError:
    st.error(f"API not reachable at {API_URL} — start it with: uvicorn app.main:app")
    st.stop()

vehicles = fetch("/vehicles")
stations = fetch("/stations")
bays = fetch("/bays")
queues = fetch("/queues")
missions = fetch("/missions")
events = fetch("/events", params={"limit": 50})
station_names = [s["station_name"] for s in stations]

# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("Live view")
    auto_refresh = st.checkbox(
        "Auto-refresh (2s)",
        help="Polls the API every 2s so you can watch the simulator "
        "move vehicles on the factory floor plot without clicking Refresh.",
    )

    st.header("Actions")

    with st.form("register_station", clear_on_submit=True):
        st.subheader("Register station")
        new_station = st.text_input("Station name", placeholder="VAL")
        capacity = st.number_input("Capacity", min_value=1, value=1)
        if st.form_submit_button("Add station") and new_station:
            ok, body = post(
                "/stations",
                {"station_name": new_station.strip(), "capacity": int(capacity)},
            )
            flash(ok, body, f"Station {new_station} registered")
            if ok:
                st.rerun()

    with st.form("register_vehicle", clear_on_submit=True):
        st.subheader("Register vehicle")
        vin = st.text_input("VIN", placeholder="CAR001")
        location = st.selectbox("Current location", station_names or ["—"])
        if st.form_submit_button("Add vehicle") and vin:
            ok, body = post(
                "/vehicles",
                {"vin": vin.strip(), "current_location": location},
            )
            flash(ok, body, f"Vehicle {vin} registered")
            if ok:
                st.rerun()

    with st.form("register_bay", clear_on_submit=True):
        st.subheader("Register bay")
        new_bay = st.text_input("Bay name", placeholder="VAL_01")
        bay_station = st.selectbox("Station", station_names or ["—"], key="bay_station")
        if st.form_submit_button("Add bay") and new_bay:
            ok, body = post(
                "/bays", {"bay_name": new_bay.strip(), "station_name": bay_station}
            )
            flash(ok, body, f"Bay {new_bay} registered")
            if ok:
                st.rerun()

    with st.form("register_queue", clear_on_submit=True):
        st.subheader("Register queue")
        new_queue = st.text_input("Queue name", placeholder="Q1")
        queue_station = st.selectbox(
            "Station", station_names or ["—"], key="queue_station"
        )
        queue_capacity = st.number_input("Capacity", min_value=1, value=1)
        if st.form_submit_button("Add queue") and new_queue:
            ok, body = post(
                "/queues",
                {
                    "queue_name": new_queue.strip(),
                    "station_name": queue_station,
                    "capacity": int(queue_capacity),
                },
            )
            flash(ok, body, f"Queue {new_queue} registered")
            if ok:
                st.rerun()

    with st.form("process_complete"):
        st.subheader("Process complete")
        pc_vin = st.selectbox("Vehicle", [v["vin"] for v in vehicles] or ["—"])
        pc_station = st.selectbox("Station", station_names or ["—"])
        if st.form_submit_button("Report completion") and vehicles:
            ok, body = post("/process-complete", {"vin": pc_vin, "station": pc_station})
            if ok and body["mission_created"]:
                target = (
                    body.get("allocated_bay")
                    or body.get("allocated_queue")
                    or body["next_station"]
                )
                msg = f"Mission {body['mission_id']} -> {target}"
                if body.get("allocated_queue"):
                    msg += " (queued — bay full)"
            elif ok:
                msg = f"{pc_vin} finished the flow"
            else:
                msg = ""
            flash(ok, body, msg)
            if ok:
                st.rerun()

# ------------------------------------------------------------------ main
st.title("🏭 Line Orchestrator — Digital Twin")

st.subheader("Factory floor — live simulation")
if stations or vehicles:
    st.altair_chart(factory_floor_chart(stations, vehicles), use_container_width=True)
    st.caption(
        "Dots are vehicles positioned by the SimPy movement simulator's live "
        "x/y; squares are stations. Turn on **Auto-refresh** in the sidebar "
        "(or click 🔄 Refresh below) to watch them move between stations."
    )
else:
    st.info("Register a station and a vehicle to see the factory floor.")

active = [v for v in vehicles if v["status"] != "COMPLETE"]
open_missions = [m for m in missions if m["status"] not in ("COMPLETED", "FAILED")]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Vehicles (WIP)", len(active))
c2.metric("Completed vehicles", len(vehicles) - len(active))
c3.metric("Open missions", len(open_missions))
c4.metric("Stations", len(stations))

left, right = st.columns([3, 2])

with left:
    st.subheader("Vehicles")
    if vehicles:
        st.dataframe(
            [
                {
                    "VIN": v["vin"],
                    "Location": v["current_location"],
                    "Destination": v["destination"],
                    "Status": v["status"],
                    "Mission": v["mission_id"],
                }
                for v in vehicles
            ],
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("No vehicles registered yet — add one from the sidebar.")

    st.subheader("Missions")
    if missions:
        st.dataframe(
            [
                {
                    "Mission": m["mission_id"],
                    "VIN": m["vehicle_vin"],
                    "Route": f"{m['source']} → {m['destination']}",
                    "Status": m["status"],
                    "Created": m["created_at"],
                }
                for m in missions
            ],
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("No missions yet.")

with right:
    st.subheader("Stations")
    if stations:
        st.dataframe(
            [
                {
                    "Station": s["station_name"],
                    "Status": s["status"],
                    "Capacity": s["capacity"],
                }
                for s in stations
            ],
            width="stretch",
            hide_index=True,
        )

    st.subheader("Bays (Milestone 3)")
    if bays:
        st.dataframe(
            [
                {
                    "Bay": b["bay_name"],
                    "Station": b["station_name"],
                    "Status": b["status"],
                    "Occupied by": b["occupied_vehicle_vin"] or "—",
                }
                for b in bays
            ],
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("No bays registered yet.")

    st.subheader("Queues (Milestone 4)")
    if queues:
        st.dataframe(
            [
                {
                    "Queue": q["queue_name"],
                    "Station": q["station_name"],
                    "Occupancy": f"{q['current_count']}/{q['capacity']}",
                }
                for q in queues
            ],
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("No queues registered yet.")

    st.subheader("Twin event log")
    if events:
        st.dataframe(
            [
                {
                    "At": e["occurred_at"],
                    "Entity": e["entity_id"],
                    "Event": e["event_type"],
                    "Detail": str(e["detail"]),
                }
                for e in events
            ],
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("No events yet.")

if st.button("🔄 Refresh"):
    st.rerun()

if auto_refresh:
    time.sleep(2)
    st.rerun()
