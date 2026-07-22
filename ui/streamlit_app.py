"""Streamlit prototype dashboard for the Line Orchestrator Digital Twin.

Thin client only: all state lives behind the FastAPI orchestrator API.
This is the Milestone-era "initial prototype" frontend called out in
CLAUDE.md; React replaces it later. No business logic belongs here.
"""

from __future__ import annotations

import os

import pandas as pd
import requests
import streamlit as st

API_BASE = os.environ.get("ORCH_API_BASE", "http://127.0.0.1:8000")

st.set_page_config(page_title="Line Orchestrator Digital Twin", layout="wide")


def api_get(path: str) -> list[dict]:
    resp = requests.get(f"{API_BASE}{path}", timeout=5)
    resp.raise_for_status()
    return resp.json()


def api_post(path: str, payload: dict) -> tuple[bool, dict]:
    resp = requests.post(f"{API_BASE}{path}", json=payload, timeout=5)
    ok = resp.ok
    try:
        body = resp.json()
    except ValueError:
        body = {"detail": resp.text}
    return ok, body


st.title("Line Orchestrator — Digital Twin")
st.caption(f"MES ⇄ Orchestrator ⇄ AVM · API: {API_BASE}")

try:
    health = requests.get(f"{API_BASE}/health", timeout=3).json()
    st.success(f"API status: {health.get('status')}")
except requests.RequestException as exc:
    st.error(f"Cannot reach orchestrator API at {API_BASE}: {exc}")
    st.stop()

vehicles_tab, stations_tab, missions_tab, create_tab = st.tabs(
    ["Vehicles", "Stations", "Missions", "Create"]
)

with vehicles_tab:
    st.subheader("Vehicle twin")
    vehicles = api_get("/vehicles")
    if vehicles:
        df = pd.DataFrame(vehicles)
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.scatter_chart(df, x="x_coordinate", y="y_coordinate", size=None)
    else:
        st.info("No vehicles yet. Add one in the Create tab.")

with stations_tab:
    st.subheader("Stations")
    stations = api_get("/stations")
    if stations:
        st.dataframe(pd.DataFrame(stations), use_container_width=True, hide_index=True)
    else:
        st.info("No stations yet. Add one in the Create tab.")

with missions_tab:
    st.subheader("Missions")
    missions = api_get("/missions")
    if missions:
        st.dataframe(pd.DataFrame(missions), use_container_width=True, hide_index=True)
    else:
        st.info("No missions yet. Create one in the Create tab.")

with create_tab:
    st.subheader("Create station")
    with st.form("create_station"):
        s_name = st.text_input("Station name", placeholder="RIGS")
        col1, col2, col3 = st.columns(3)
        s_x = col1.number_input("x", value=0.0, key="s_x")
        s_y = col2.number_input("y", value=0.0, key="s_y")
        s_cap = col3.number_input("Capacity", value=1, min_value=1, step=1, key="s_cap")
        if st.form_submit_button("Create station"):
            ok, body = api_post(
                "/stations",
                {
                    "station_name": s_name,
                    "x_coordinate": s_x,
                    "y_coordinate": s_y,
                    "capacity": int(s_cap),
                },
            )
            (st.success if ok else st.error)(body)

    st.subheader("Create vehicle")
    with st.form("create_vehicle"):
        v_vin = st.text_input("VIN", placeholder="CAR001")
        v_loc = st.text_input("Current location", placeholder="RIGS")
        col1, col2 = st.columns(2)
        v_x = col1.number_input("x", value=0.0, key="v_x")
        v_y = col2.number_input("y", value=0.0, key="v_y")
        if st.form_submit_button("Create vehicle"):
            ok, body = api_post(
                "/vehicles",
                {
                    "vin": v_vin,
                    "current_location": v_loc,
                    "x_coordinate": v_x,
                    "y_coordinate": v_y,
                },
            )
            (st.success if ok else st.error)(body)

    st.subheader("Create mission")
    with st.form("create_mission"):
        m_vin = st.text_input("Vehicle VIN", placeholder="CAR001")
        m_src = st.text_input("Source", placeholder="RIGS")
        m_dst = st.text_input("Destination", placeholder="VAL")
        if st.form_submit_button("Create mission"):
            ok, body = api_post(
                "/missions",
                {"vehicle_vin": m_vin, "source": m_src, "destination": m_dst},
            )
            (st.success if ok else st.error)(body)

st.button("Refresh")
