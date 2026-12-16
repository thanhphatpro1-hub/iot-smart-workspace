"""Local Streamlit Web Application for Workspace Microclimate Monitor.

Anti-COM-conflict architecture:
- NEVER opens USB Serial or CoreIOT MQTT.
- Communicates solely via gateway/data/iot_local.db (SQLite WAL) using gateway/db.py.
"""

from __future__ import annotations

import html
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

STATUS_STYLES: dict[str, tuple[str, str, str]] = {
    "Normal": ("#15803D", "#F0FDF4", "#BBF7D0"),
    "Warning": ("#B45309", "#FFFBEB", "#FDE68A"),
    "Anomaly": ("#B91C1C", "#FEF2F2", "#FECACA"),
}

CUSTOM_CSS = """
<style>
.block-container {
    padding-top: 1.4rem;
    padding-bottom: 1.8rem;
    max-width: 1360px;
}
.eng-header-title {
    font-size: 1.55rem;
    font-weight: 700;
    color: #111827;
    letter-spacing: -0.015em;
    margin: 0;
    line-height: 1.25;
}
.eng-header-sub {
    font-size: 0.85rem;
    color: #6B7280;
    margin-top: 0.2rem;
}
.eng-status-row {
    display: flex;
    justify-content: flex-end;
    align-items: center;
    gap: 0.55rem;
    flex-wrap: wrap;
    padding-top: 0.25rem;
}
.eng-pill {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    padding: 0.34rem 0.72rem;
    border-radius: 6px;
    border: 1px solid #E5E7EB;
    background-color: #F8FAFC;
    font-size: 0.8rem;
    color: #374151;
    font-weight: 500;
}
.eng-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    display: inline-block;
}
.eng-kpi-card {
    border: 1px solid #E5E7EB;
    background-color: #FFFFFF;
    border-radius: 8px;
    padding: 0.85rem 1rem;
    min-height: 102px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
}
.eng-kpi-label {
    font-size: 0.76rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: #6B7280;
    margin-bottom: 0.25rem;
}
.eng-kpi-value {
    font-size: 1.48rem;
    font-weight: 700;
    color: #111827;
    line-height: 1.2;
}
.eng-kpi-mono {
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 1.02rem;
    font-weight: 600;
    color: #0F4C81;
    word-break: break-all;
}
.eng-kpi-sub {
    font-size: 0.78rem;
    color: #6B7280;
    margin-top: 0.25rem;
}
.eng-section-title {
    font-size: 1.02rem;
    font-weight: 650;
    color: #111827;
    margin: 0 0 0.55rem 0;
}
.eng-divider {
    border: none;
    border-top: 1px solid #E5E7EB;
    margin: 0.9rem 0 1.05rem 0;
}
</style>
"""


def format_ts(ts_ms: int | float | None) -> str:
    """Format Unix epoch milliseconds as YYYY-MM-DD HH:MM:SS."""
    if ts_ms is None:
        return "-"
    return datetime.fromtimestamp(float(ts_ms) / 1000.0).strftime("%Y-%m-%d %H:%M:%S")


def format_time_short(ts_ms: int | float | None) -> str:
    """Format Unix epoch milliseconds as HH:MM:SS for compact tables and chart ticks."""
    if ts_ms is None:
        return "-"
    return datetime.fromtimestamp(float(ts_ms) / 1000.0).strftime("%H:%M:%S")


def compute_gateway_status(latest_row: dict[str, Any] | None) -> tuple[str, str, str]:
    """Return (status_label, detail_text, dot_hex) from the newest telemetry timestamp."""
    if latest_row is None:
        return "Waiting", "No telemetry yet", "#9CA3AF"
    age_sec = max(0.0, time.time() - float(latest_row["ts_ms"]) / 1000.0)
    if age_sec <= ONLINE_STALE_SEC:
        return "Online", f"{age_sec:.1f}s ago", "#15803D"
    return "Stale", f"{age_sec:.0f}s ago", "#B45309"


def format_inference_label(engine_mode: str) -> str:
    return "Random Forest" if engine_mode == "rf_model" else "Rule-Based"


def render_kpi_card(
    label: str,
    value: str,
    subtext: str = "",
    *,
    value_color: str = "#111827",
    bg_color: str = "#FFFFFF",
    border_color: str = "#E5E7EB",
    mono: bool = False,
) -> str:
    val_cls = "eng-kpi-mono" if mono else "eng-kpi-value"
    safe_label = html.escape(label)
    safe_value = html.escape(value)
    safe_sub = html.escape(subtext) if subtext else "&nbsp;"
    return (
        f'<div class="eng-kpi-card" style="background:{bg_color};border-color:{border_color};">'
        f'<div class="eng-kpi-label">{safe_label}</div>'
        f'<div class="{val_cls}" style="color:{value_color};">{safe_value}</div>'
        f'<div class="eng-kpi-sub">{safe_sub}</div>'
        f"</div>"
    )


def format_action(method: str, value: Any) -> str:
    if str(method) == "setLed":
        return "LED ON" if int(value) == 1 else "LED OFF"
    return f"{method}({value})"


def resolve_effective_led_state(
    latest_telemetry: dict[str, Any] | None,
    recent_commands: list[dict[str, Any]],
) -> tuple[bool | None, str]:
    """Return (led_on, subtext) reconciling latest telemetry with newer DONE setLed commands."""
    latest_done_led = next(
        (
            cmd
            for cmd in recent_commands
            if str(cmd.get("method")) == "setLed" and str(cmd.get("status")) == "DONE"
        ),
        None,
    )

    if latest_done_led is not None:
        cmd_val_on = int(latest_done_led["value"]) == 1
        if latest_telemetry is None:
            return cmd_val_on, "Active (state = 1)" if cmd_val_on else "Idle (state = 0)"
        cmd_ts = int(latest_done_led["ts_ms"])
        cmd_lat = int(float(latest_done_led.get("latency_ms") or 0.0))
        tel_ts = int(latest_telemetry["ts_ms"])
        # Allow a 300ms grace margin for a pre-command Serial packet arriving right before ACK.
        if (cmd_ts + max(300, cmd_lat)) >= tel_ts:
            return cmd_val_on, "Active (state = 1)" if cmd_val_on else "Idle (state = 0)"

    if latest_telemetry is None:
        return None, "No state reported"

    led_on = int(latest_telemetry["led_state"]) == 1
    return led_on, "Active (state = 1)" if led_on else "Idle (state = 0)"


def _handle_led_button_click(target_value: int) -> None:
    """Enqueue setLed before fragment render and wait briefly for local gateway ACK."""
    val = 1 if int(target_value) else 0
    cmd_id = enqueue_command(
        db_path=DB_PATH,
        ts_ms=int(time.time() * 1000),
        source="local_web",
        method="setLed",
        value=val,
        status="PENDING",
    )

    final_status = "PENDING"
    deadline = time.perf_counter() + 0.35
    while time.perf_counter() < deadline:
        recent = get_recent_commands(DB_PATH, limit=10)
        matched = next((c for c in recent if int(c["id"]) == cmd_id), None)
        if matched is not None and str(matched["status"]) != "PENDING":
            final_status = str(matched["status"])
            break
        time.sleep(0.05)

    action_label = "LED ON" if val == 1 else "LED OFF"
    if final_status == "DONE":
        st.session_state["_led_toast"] = f"{action_label} executed (#{cmd_id})"
    elif final_status == "FAILED":
        st.session_state["_led_toast"] = f"{action_label} failed (#{cmd_id})"
    else:
        st.session_state["_led_toast"] = f"Queued {action_label} (#{cmd_id})"


def render_dashboard_body(sample_window: int) -> None:
    """Render 3-tier engineering dashboard backed strictly by SQLite WAL."""
    toast_msg = st.session_state.pop("_led_toast", None)
    if toast_msg:
        st.toast(toast_msg)

    ai_mode = detect_ai_engine_mode()
    inference_text = format_inference_label(ai_mode)

    latest = get_latest_telemetry(DB_PATH)
    recent_telemetry = get_recent_telemetry(DB_PATH, limit=sample_window)
    recent_commands = get_recent_commands(DB_PATH, limit=5)

    gw_status, gw_detail, gw_dot = compute_gateway_status(latest)

    # --- Header Bar ---
    h_left, h_right = st.columns([1.8, 1.4])
    with h_left:
        st.markdown(
            f'<div class="eng-header-title">Workspace Microclimate Monitor</div>'
            f'<div class="eng-header-sub">Local Edge Gateway &middot; Node: {html.escape(CHILD_DEVICE_NAME)}</div>',
            unsafe_allow_html=True,
        )
    with h_right:
        st.markdown(
            f'<div class="eng-status-row">'
            f'<span class="eng-pill"><span class="eng-dot" style="background:{gw_dot};"></span>'
            f'Gateway: <strong>{html.escape(gw_status)}</strong> ({html.escape(gw_detail)})</span>'
            f'<span class="eng-pill"><span class="eng-dot" style="background:#0F4C81;"></span>'
            f'Inference: <strong>{html.escape(inference_text)}</strong></span>'
            f'</div>',
            unsafe_allow_html=True,
        )

    st.markdown('<hr class="eng-divider">', unsafe_allow_html=True)

    # --- Tier 1: KPI Cards (5 bordered cards) ---
    prev_row = recent_telemetry[1] if len(recent_telemetry) > 1 else None
    k1, k2, k3, k4, k5 = st.columns(5)

    if latest is not None:
        temp_val = float(latest["temperature"])
        hum_val = float(latest["humidity"])
        temp_sub = (
            f"{temp_val - float(prev_row['temperature']):+.2f} °C vs prev"
            if prev_row is not None
            else "Initial sample"
        )
        hum_sub = (
            f"{hum_val - float(prev_row['humidity']):+.2f} % vs prev"
            if prev_row is not None
            else "Initial sample"
        )

        led_on_resolved, led_sub = resolve_effective_led_state(latest, recent_commands)
        led_on = bool(led_on_resolved)
        led_text = "ON" if led_on else "OFF"
        led_color = "#0F4C81" if led_on else "#4B5563"

        ai_label = str(latest["ai_label"])
        ai_conf_pct = float(latest["ai_confidence"]) * 100.0
        fg, bg, bd = STATUS_STYLES.get(ai_label, ("#1F2937", "#F9FAFB", "#E5E7EB"))

        device_ip = str(latest["device_ip"])
        ip_sub = f"Updated {format_time_short(latest['ts_ms'])}"

        k1.markdown(
            render_kpi_card("Temperature", f"{temp_val:.2f} °C", temp_sub),
            unsafe_allow_html=True,
        )
        k2.markdown(
            render_kpi_card("Humidity", f"{hum_val:.2f} %", hum_sub),
            unsafe_allow_html=True,
        )
        k3.markdown(
            render_kpi_card("LED Actuator", led_text, led_sub, value_color=led_color),
            unsafe_allow_html=True,
        )
        k4.markdown(
            render_kpi_card(
                "Environment Status",
                ai_label,
                f"{ai_conf_pct:.1f}% confidence",
                value_color=fg,
                bg_color=bg,
                border_color=bd,
            ),
            unsafe_allow_html=True,
        )
        k5.markdown(
            render_kpi_card("Node Web UI", device_ip, ip_sub, value_color="#0F4C81", mono=True),
            unsafe_allow_html=True,
        )
    else:
        k1.markdown(render_kpi_card("Temperature", "--", "Waiting for telemetry"), unsafe_allow_html=True)
        k2.markdown(render_kpi_card("Humidity", "--", "Waiting for telemetry"), unsafe_allow_html=True)
        k3.markdown(render_kpi_card("LED Actuator", "--", "No state reported"), unsafe_allow_html=True)
        k4.markdown(render_kpi_card("Environment Status", "--", "No classification"), unsafe_allow_html=True)
        k5.markdown(render_kpi_card("Node Web UI", "--", "No IP reported", mono=True), unsafe_allow_html=True)

    st.markdown('<hr class="eng-divider">', unsafe_allow_html=True)

    # --- Tier 2: Real-Time Telemetry (~68%) + Actuator Control (~32%) ---
    col_telem, col_ctrl = st.columns([0.68, 0.32], gap="medium")

    with col_telem:
        with st.container(border=True):
            st.markdown(
                f'<div class="eng-section-title">Real-Time Telemetry (Last {sample_window} Samples)</div>',
                unsafe_allow_html=True,
            )
            if recent_telemetry:
                chart_df = pd.DataFrame(list(reversed(recent_telemetry)))
                chart_df["Time"] = chart_df["ts_ms"].apply(format_time_short)

                st.caption("Temperature (°C)")
                st.line_chart(
                    chart_df,
                    x="Time",
                    y="temperature",
                    x_label="Time",
                    y_label="°C",
                    color="#0F4C81",
                    height=185,
                    width="stretch",
                )

                st.caption("Humidity (%)")
                st.line_chart(
                    chart_df,
                    x="Time",
                    y="humidity",
                    x_label="Time",
                    y_label="%",
                    color="#0E7490",
                    height=185,
                    width="stretch",
                )
            else:
                st.info("Start the local gateway service to stream live telemetry.")

    with col_ctrl:
        with st.container(border=True):
            st.markdown('<div class="eng-section-title">Actuator Control</div>', unsafe_allow_html=True)
            st.caption("Dispatch LED commands through the local SQLite command queue.")

            b1, b2 = st.columns(2)
            with b1:
                st.button(
                    "Turn LED ON",
                    type="primary",
                    width="stretch",
                    key="btn_led_on",
                    on_click=_handle_led_button_click,
                    args=(1,),
                )
            with b2:
                st.button(
                    "Turn LED OFF",
                    type="secondary",
                    width="stretch",
                    key="btn_led_off",
                    on_click=_handle_led_button_click,
                    args=(0,),
                )

            st.caption("Recent Commands (Last 5)")
            if recent_commands:
                cmd_df = pd.DataFrame(recent_commands)
                cmd_df["Time"] = cmd_df["ts_ms"].apply(format_time_short)
                cmd_df["Action"] = cmd_df.apply(
                    lambda r: format_action(r["method"], r["value"]), axis=1
                )
                cmd_df["Latency"] = cmd_df["latency_ms"].apply(
                    lambda x: f"{float(x):.1f} ms" if pd.notna(x) else "-"
                )
                display_cmd = cmd_df[["Time", "source", "Action", "status", "Latency"]].rename(
                    columns={"source": "Source", "status": "Status"}
                )
                st.dataframe(display_cmd, width="stretch", hide_index=True, height=235)
            else:
                st.info("No commands recorded yet.")

    st.markdown('<hr class="eng-divider">', unsafe_allow_html=True)

    # --- Tier 3: Full-Width Anomaly & Event Log ---
    with st.container(border=True):
        ev_head, ev_filter_col, ev_export_col = st.columns([0.56, 0.24, 0.20], vertical_alignment="bottom")
        with ev_head:
            st.markdown('<div class="eng-section-title">Anomaly &amp; Event Log</div>', unsafe_allow_html=True)
        with ev_filter_col:
            event_filter = st.selectbox(
                "Severity Filter",
                options=["All", "Warning", "Anomaly"],
                index=0,
                key="event_level_filter",
                label_visibility="collapsed",
            )

        recent_events = get_recent_events(
            DB_PATH,
            limit=200,
            ai_label=None if event_filter == "All" else event_filter,
        )

        if recent_events:
            ev_df = pd.DataFrame(recent_events)
            ev_df["Timestamp"] = ev_df["ts_ms"].apply(format_ts)
            display_ev = ev_df[
                ["Timestamp", "ai_label", "severity", "temperature", "humidity", "message"]
            ].rename(
                columns={
                    "ai_label": "Status",
                    "severity": "Severity",
                    "temperature": "Temp (°C)",
                    "humidity": "Humidity (%)",
                    "message": "Message",
                }
            )
            csv_bytes = display_ev.to_csv(index=False).encode("utf-8")
        else:
            display_ev = None
            csv_bytes = b"Timestamp,Status,Severity,Temp (C),Humidity (%),Message\n"

        with ev_export_col:
            st.download_button(
                label="Export CSV",
                data=csv_bytes,
                file_name=f"workspace_events_{event_filter.lower()}.csv",
                mime="text/csv",
                width="stretch",
                key="btn_export_events_csv",
                disabled=(display_ev is None),
            )

        if display_ev is not None:
            st.dataframe(display_ev, width="stretch", hide_index=True, height=260)
        else:
            st.info(f"No events recorded for filter: {event_filter}.")


def main() -> None:
    st.set_page_config(
        page_title="Workspace Microclimate Monitor",
        layout="wide",
    )
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    init_db(DB_PATH)

    with st.sidebar:
        st.subheader("Controls")
        auto_refresh = st.toggle("Auto-refresh (2s)", value=True)
        if st.button("Refresh Now", width="stretch"):
            st.rerun()

        sample_window = st.slider(
            "Telemetry Window",
            min_value=20,
            max_value=100,
            value=60,
            step=10,
        )

        st.divider()
        st.caption(f"Node: `{CHILD_DEVICE_NAME}`")
        st.caption(f"Database: `{DB_PATH.name}`")
        st.caption(f"Inference: `{format_inference_label(detect_ai_engine_mode())}`")

    if auto_refresh and hasattr(st, "fragment"):
        @st.fragment(run_every=2)
        def _live_fragment() -> None:
            render_dashboard_body(sample_window=sample_window)

        _live_fragment()
    else:
        render_dashboard_body(sample_window=sample_window)


if __name__ == "__main__":
    main()
