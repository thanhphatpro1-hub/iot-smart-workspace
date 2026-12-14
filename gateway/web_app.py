"""Local Streamlit Web Application (T10 & N06) for Smart Workspace IoT Monitor.

Anti-COM-conflict guarantee (PROJECT_SPEC.md):
- NEVER opens USB Serial or CoreIOT MQTT.
- Communicates solely via gateway/data/iot_local.db (SQLite WAL) using gateway/db.py.
"""

from __future__ import annotations

import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from gateway.ai_engine import detect_ai_engine_mode
from gateway.db import (
    enqueue_command,
    get_latest_telemetry,
    get_recent_commands,
    get_recent_events,
    get_recent_telemetry,
    init_db,
    resolve_db_path,
)

load_dotenv(ROOT_DIR / ".env")

DB_PATH = resolve_db_path(os.getenv("DB_PATH", "gateway/data/iot_local.db"))
CHILD_DEVICE_NAME = os.getenv("CHILD_DEVICE_NAME", "YoloUNO-Node-01").strip()
ONLINE_STALE_SEC = 10.0


def format_ts(ts_ms: int | float | None) -> str:
    """Format Unix epoch milliseconds to human-readable YYYY-MM-DD HH:MM:SS."""
    if ts_ms is None:
        return "-"
    return datetime.fromtimestamp(float(ts_ms) / 1000.0).strftime("%Y-%m-%d %H:%M:%S")


def compute_gateway_status(latest_row: dict[str, Any] | None) -> tuple[str, str]:
    """Return (status_label, detail_text) based on latest telemetry timestamp."""
    if latest_row is None:
        return "Waiting for Data", "No telemetry rows in SQLite yet"
    age_sec = max(0.0, time.time() - float(latest_row["ts_ms"]) / 1000.0)
    if age_sec <= ONLINE_STALE_SEC:
        return "Online", f"Last sample {age_sec:.1f}s ago"
    return "Stale", f"Last sample {age_sec:.1f}s ago (> {ONLINE_STALE_SEC:.0f}s)"


def render_dashboard_body(sample_window: int, event_filter: str) -> None:
    """Render live telemetry KPIs, LED controls, charts, and event history."""
    ai_mode = detect_ai_engine_mode()
    latest = get_latest_telemetry(DB_PATH)
    recent_telemetry = get_recent_telemetry(DB_PATH, limit=sample_window)
    recent_commands = get_recent_commands(DB_PATH, limit=5)
    recent_events = get_recent_events(
        DB_PATH,
        limit=200,
        ai_label=None if event_filter == "All" else event_filter,
    )

    gw_status, gw_detail = compute_gateway_status(latest)

    # --- Header Status Bar ---
    h1, h2, h3 = st.columns([3, 1.4, 1.4])
    with h1:
        st.title("Smart Workspace Microclimate & Anomaly Monitor")
        st.caption(f"Child Node: `{CHILD_DEVICE_NAME}` | Storage: SQLite WAL (`{DB_PATH.name}`)")
    with h2:
        if gw_status == "Online":
            st.success(f"Gateway: **{gw_status}**\n\n{gw_detail}")
        elif gw_status == "Stale":
            st.warning(f"Gateway: **{gw_status}**\n\n{gw_detail}")
        else:
            st.info(f"Gateway: **{gw_status}**\n\n{gw_detail}")
    with h3:
        mode_label = "RandomForest (`rf_model`)" if ai_mode == "rf_model" else "Rule Fallback (`fallback_rule`)"
        st.info(f"AI Engine (`T09`):\n\n**{mode_label}**")

    st.divider()

    # --- KPI Metrics Row ---
    prev_row = recent_telemetry[1] if len(recent_telemetry) > 1 else None
    k1, k2, k3, k4, k5 = st.columns(5)

    if latest is not None:
        temp_val = float(latest["temperature"])
        hum_val = float(latest["humidity"])
        temp_delta = (
            f"{temp_val - float(prev_row['temperature']):+.2f} °C"
            if prev_row is not None
            else None
        )
        hum_delta = (
            f"{hum_val - float(prev_row['humidity']):+.2f} %"
            if prev_row is not None
            else None
        )
        led_text = "ON (1)" if int(latest["led_state"]) == 1 else "OFF (0)"
        ai_label = str(latest["ai_label"])
        ai_conf_pct = float(latest["ai_confidence"]) * 100.0
        device_ip = str(latest["device_ip"])

        k1.metric("Temperature (°C)", f"{temp_val:.2f} °C", delta=temp_delta)
        k2.metric("Humidity (%)", f"{hum_val:.2f} %", delta=hum_delta)
        k3.metric("LED State", led_text)
        k4.metric("AI Classification", ai_label, delta=f"{ai_conf_pct:.1f}% conf")
        k5.metric("Device Local IP (T07)", device_ip)
    else:
        k1.metric("Temperature (°C)", "--")
        k2.metric("Humidity (%)", "--")
        k3.metric("LED State", "--")
        k4.metric("AI Classification", "--")
        k5.metric("Device Local IP (T07)", "--")

    st.divider()

    # --- Local Control Panel (T10) ---
    st.subheader("Local Actuator Control (`T10`)")
    ctrl_col, cmd_table_col = st.columns([1.2, 2.8])

    with ctrl_col:
        st.write("Send LED command via `command_queue` (processed by Gateway Service):")
        b1, b2 = st.columns(2)
        with b1:
            if st.button("Turn LED ON", type="primary", width="stretch", key="btn_led_on"):
                cmd_id = enqueue_command(
                    db_path=DB_PATH,
                    ts_ms=int(time.time() * 1000),
                    source="local_web",
                    method="setLed",
                    value=1,
                    status="PENDING",
                )
                st.toast(f"Queued setLed=1 (cmd #{cmd_id})")
        with b2:
            if st.button("Turn LED OFF", type="secondary", width="stretch", key="btn_led_off"):
                cmd_id = enqueue_command(
                    db_path=DB_PATH,
                    ts_ms=int(time.time() * 1000),
                    source="local_web",
                    method="setLed",
                    value=0,
                    status="PENDING",
                )
                st.toast(f"Queued setLed=0 (cmd #{cmd_id})")

    with cmd_table_col:
        st.caption("5 Most Recent Commands (`command_queue`)")
        if recent_commands:
            cmd_df = pd.DataFrame(recent_commands)
            cmd_df["Time"] = cmd_df["ts_ms"].apply(format_ts)
            cmd_df["Latency (ms)"] = cmd_df["latency_ms"].apply(
                lambda x: f"{float(x):.2f}" if pd.notna(x) else "-"
            )
            display_cmd = cmd_df[
                ["id", "Time", "source", "method", "value", "status", "Latency (ms)"]
            ].rename(
                columns={
                    "id": "ID",
                    "source": "Source",
                    "method": "Method",
                    "value": "Value",
                    "status": "Status",
                }
            )
            st.dataframe(display_cmd, width="stretch", hide_index=True)
        else:
            st.info("No commands recorded yet.")

    st.divider()

    # --- Real-Time Charts (T10) ---
    st.subheader(f"Real-Time Microclimate Trends (Last {sample_window} Samples)")
    if recent_telemetry:
        chart_df = pd.DataFrame(list(reversed(recent_telemetry)))
        chart_df["Time"] = chart_df["ts_ms"].apply(format_ts)

        c1, c2 = st.columns(2)
        with c1:
            st.caption("Temperature (°C)")
            st.line_chart(
                chart_df,
                x="Time",
                y="temperature",
                x_label="Timestamp",
                y_label="Temperature (°C)",
                width="stretch",
            )
        with c2:
            st.caption("Humidity (%)")
            st.line_chart(
                chart_df,
                x="Time",
                y="humidity",
                x_label="Timestamp",
                y_label="Humidity (%)",
                width="stretch",
            )
    else:
        st.info("Start `gateway/gateway_service.py` to populate live telemetry charts.")

    st.divider()

    # --- Anomaly & Event History (N06) ---
    st.subheader("Anomaly Detection & Event History (`N06`)")
    if recent_events:
        ev_df = pd.DataFrame(recent_events)
        ev_df["Timestamp"] = ev_df["ts_ms"].apply(format_ts)
        display_ev = ev_df[
            [
                "Timestamp",
                "ai_label",
                "severity",
                "event_type",
                "temperature",
                "humidity",
                "message",
            ]
        ].rename(
            columns={
                "ai_label": "AI Label",
                "severity": "Severity",
                "event_type": "Event Type",
                "temperature": "Temp (°C)",
                "humidity": "Humidity (%)",
                "message": "Message",
            }
        )
        st.dataframe(display_ev, width="stretch", hide_index=True)

        csv_bytes = display_ev.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="Export Events CSV",
            data=csv_bytes,
            file_name=f"workspace_events_{event_filter.lower()}.csv",
            mime="text/csv",
            key="btn_export_events_csv",
        )
    else:
        st.info(f"No events found for filter `{event_filter}`.")


def main() -> None:
    st.set_page_config(
        page_title="Smart Workspace IoT Monitor",
        page_icon="🌡️",
        layout="wide",
    )
    init_db(DB_PATH)

    with st.sidebar:
        st.header("Dashboard Controls")
        auto_refresh = st.toggle("Auto-refresh (2s)", value=True)
        if st.button("Refresh Now", width="stretch"):
            st.rerun()

        sample_window = st.slider(
            "Chart Window (samples)",
            min_value=20,
            max_value=100,
            value=60,
            step=10,
        )
        event_filter = st.selectbox(
            "Filter Events by AI Label (`N06`)",
            options=["All", "Warning", "Anomaly"],
            index=0,
        )
        st.divider()
        st.caption(f"**DB Path:** `{DB_PATH}`")
        st.caption(f"**Device:** `{CHILD_DEVICE_NAME}`")
        st.caption(f"**AI Mode:** `{detect_ai_engine_mode()}`")

    if auto_refresh and hasattr(st, "fragment"):
        @st.fragment(run_every=2)
        def _live_fragment() -> None:
            render_dashboard_body(sample_window=sample_window, event_filter=event_filter)

        _live_fragment()
    else:
        render_dashboard_body(sample_window=sample_window, event_filter=event_filter)


if __name__ == "__main__":
    main()
