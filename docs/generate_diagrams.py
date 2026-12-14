"""Publication-grade 300 DPI technical diagram generator for Report Chapters 2 & 3.

Generates 4 clean, white-background vector-crisp engineering diagrams in docs/diagrams/:
  1. fig2_1_overall_architecture.png   — Figure 2.1. Overall system architecture
  2. fig2_2_functional_decomposition.png — Figure 2.2. Functional decomposition diagram
  3. fig3_1_wiring_diagram.png         — Figure 3.1a. Hardware wiring schematic of YoloUNO-Node-01
  4. fig3_2_firmware_flowchart.png     — Figure 3.2. Non-blocking firmware execution flowchart
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle

ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT_DIR / "docs" / "diagrams"

# Light Engineering Color Palette (consistent with Streamlit UI & IEEE print clarity)
NAVY = "#0F4C81"
NAVY_BG = "#EFF6FF"
TEAL = "#0E7490"
TEAL_BG = "#ECFEFF"
GREEN = "#15803D"
GREEN_BG = "#F0FDF4"
AMBER = "#B45309"
AMBER_BG = "#FFFBEB"
RED = "#B91C1C"
RED_BG = "#FEF2F2"
SLATE_DARK = "#1F2937"
SLATE_MID = "#4B5563"
SLATE_BORDER = "#CBD5E1"
SLATE_BG = "#F8FAFC"
WHITE = "#FFFFFF"


def _setup_canvas(width: float, height: float, xlim: tuple[float, float], ylim: tuple[float, float]):
    plt.rcParams["font.family"] = "DejaVu Sans"
    fig, ax = plt.subplots(figsize=(width, height), dpi=300)
    fig.patch.set_facecolor(WHITE)
    ax.set_facecolor(WHITE)
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.axis("off")
    return fig, ax


def _box(
    ax,
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    subtitle: str = "",
    *,
    facecolor: str = WHITE,
    edgecolor: str = NAVY,
    title_color: str = SLATE_DARK,
    sub_color: str = SLATE_MID,
    title_size: float = 9.0,
    sub_size: float = 7.6,
    lw: float = 1.4,
    radius: float = 0.25,
    bold_title: bool = True,
    zorder: int = 3,
):
    patch = FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle=f"round,pad=0.05,rounding_size={radius}",
        facecolor=facecolor,
        edgecolor=edgecolor,
        linewidth=lw,
        zorder=zorder,
    )
    ax.add_patch(patch)
    cx = x + w / 2.0
    if subtitle:
        ax.text(
            cx,
            y + h * 0.65,
            title,
            ha="center",
            va="center",
            fontsize=title_size,
            fontweight="bold" if bold_title else "normal",
            color=title_color,
            zorder=zorder + 1,
        )
        ax.text(
            cx,
            y + h * 0.29,
            subtitle,
            ha="center",
            va="center",
            fontsize=sub_size,
            color=sub_color,
            linespacing=1.25,
            zorder=zorder + 1,
        )
    else:
        ax.text(
            cx,
            y + h / 2.0,
            title,
            ha="center",
            va="center",
            fontsize=title_size,
            fontweight="bold" if bold_title else "normal",
            color=title_color,
            linespacing=1.25,
            zorder=zorder + 1,
        )


def _group_box(
    ax,
    x: float,
    y: float,
    w: float,
    h: float,
    header: str,
    *,
    facecolor: str = SLATE_BG,
    edgecolor: str = SLATE_BORDER,
    header_bg: str = NAVY,
    header_h: float = 0.65,
    header_size: float = 9.2,
    zorder: int = 1,
):
    outer = FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle="round,pad=0.02,rounding_size=0.28",
        facecolor=facecolor,
        edgecolor=edgecolor,
        linewidth=1.5,
        zorder=zorder,
    )
    ax.add_patch(outer)
    band = FancyBboxPatch(
        (x, y + h - header_h),
        w,
        header_h,
        boxstyle="round,pad=0.02,rounding_size=0.22",
        facecolor=header_bg,
        edgecolor=header_bg,
        linewidth=1.0,
        zorder=zorder + 1,
    )
    ax.add_patch(band)
    ax.text(
        x + w / 2.0,
        y + h - header_h / 2.0,
        header,
        ha="center",
        va="center",
        fontsize=header_size,
        fontweight="bold",
        color=WHITE,
        zorder=zorder + 2,
    )


def _arrow(
    ax,
    p1: tuple[float, float],
    p2: tuple[float, float],
    *,
    bidirectional: bool = False,
    color: str = SLATE_DARK,
    lw: float = 1.4,
    ls: str = "-",
    rad: float = 0.0,
    zorder: int = 5,
):
    style = "<|-|>" if bidirectional else "-|>"
    arr = FancyArrowPatch(
        p1,
        p2,
        arrowstyle=style,
        mutation_scale=12,
        linewidth=lw,
        linestyle=ls,
        color=color,
        connectionstyle=f"arc3,rad={rad}",
        zorder=zorder,
    )
    ax.add_patch(arr)


def _label_pill(
    ax,
    x: float,
    y: float,
    text: str,
    *,
    fontsize: float = 7.4,
    color: str = SLATE_DARK,
    facecolor: str = WHITE,
    edgecolor: str = SLATE_BORDER,
    zorder: int = 6,
):
    ax.text(
        x,
        y,
        text,
        ha="center",
        va="center",
        fontsize=fontsize,
        fontweight="bold",
        color=color,
        linespacing=1.2,
        bbox=dict(
            boxstyle="round,pad=0.26",
            facecolor=facecolor,
            edgecolor=edgecolor,
            linewidth=0.9,
        ),
        zorder=zorder,
    )


# ============================================================================
# Figure 2.1: Overall System Architecture (4-Layer End-to-End View)
# ============================================================================
def generate_fig2_1(out_path: Path) -> None:
    fig, ax = _setup_canvas(13.5, 6.8, (0, 22), (0, 11.2))

    # Title banner
    ax.text(
        11.0,
        10.75,
        "Overall System Architecture — Smart Workspace Microclimate & Anomaly Monitoring System",
        ha="center",
        va="center",
        fontsize=12.0,
        fontweight="bold",
        color=SLATE_DARK,
    )

    # Layer 1: Edge / Sensor Node (left)
    _group_box(
        ax, 0.4, 0.7, 5.2, 9.4, "1. SENSOR & EDGE LAYER",
        facecolor=GREEN_BG, edgecolor=GREEN, header_bg=GREEN,
    )
    _box(
        ax, 0.85, 7.65, 4.3, 1.45,
        "DHT20 Sensor (0x38)",
        "Temperature & Humidity\nGrove I2C (SDA=GPIO11, SCL=GPIO12)",
        facecolor=WHITE, edgecolor=GREEN, title_color=GREEN,
    )
    _box(
        ax, 0.85, 4.55, 4.3, 2.05,
        "Yolo:UNO (ESP32-S3)",
        "Device: YoloUNO-Node-01\nArduino/PlatformIO (espressif32@6.9.0)\nNon-blocking 2s Telemetry + ACK",
        facecolor=WHITE, edgecolor=NAVY, title_color=NAVY,
    )
    _box(
        ax, 0.85, 2.75, 4.3, 1.15,
        "Onboard LED Actuators",
        "D13 Single LED (GPIO48) +\nRGB NeoPixel (GPIO45)",
        facecolor=WHITE, edgecolor=AMBER, title_color=AMBER,
    )
    _box(
        ax, 0.85, 1.0, 4.3, 1.15,
        "On-Device Web Server (T07)",
        "HTTP Port 80 (Wi-Fi 2.4GHz LAN)\n/, /api/status, /api/led",
        facecolor=TEAL_BG, edgecolor=TEAL, title_color=TEAL,
    )
    _arrow(ax, (3.0, 7.62), (3.0, 6.65), bidirectional=False, color=GREEN)
    _label_pill(ax, 3.0, 7.13, "I2C 0x38", fontsize=7.0, edgecolor=GREEN, color=GREEN)
    _arrow(ax, (3.0, 4.52), (3.0, 3.95), bidirectional=False, color=AMBER)
    _arrow(ax, (3.0, 2.72), (3.0, 2.20), bidirectional=True, color=TEAL)

    # Layer 2: PC Local IoT Gateway (center)
    _group_box(
        ax, 7.55, 0.7, 6.8, 9.4, "2. PC LOCAL IoT GATEWAY (ANTI-COM-CONFLICT)",
        facecolor=NAVY_BG, edgecolor=NAVY, header_bg=NAVY,
    )
    _box(
        ax, 7.95, 6.55, 6.0, 2.55,
        "Process 1: gateway_service.py (T08, T15)",
        "Exclusive USB Serial Owner (115200 bps)\n"
        "AI Inference Engine (T09): RandomForestClassifier\n"
        "4 Features (T, H, dT, dH) -> Normal / Warning / Anomaly\n"
        "CoreIOT MQTT Gateway Client + Event Logger (N06)",
        facecolor=WHITE, edgecolor=NAVY, title_color=NAVY, sub_size=7.2,
    )
    _box(
        ax, 8.35, 4.05, 5.2, 1.65,
        "Shared SQLite WAL Database",
        "gateway/data/iot_local.db (PRAGMA journal_mode=WAL)\n"
        "Tables: telemetry  |  events  |  command_queue",
        facecolor=AMBER_BG, edgecolor=AMBER, title_color=AMBER, sub_size=7.4,
    )
    _box(
        ax, 7.95, 1.05, 6.0, 2.1,
        "Process 2: web_app.py — Streamlit UI (T10, N06)",
        "HTTP Port 8501 (Light Engineering Dashboard)\n"
        "SQLite-Only Access (Zero Serial / MQTT Lock)\n"
        "Real-Time KPIs, LED Control Queue, Event Filter & CSV Export",
        facecolor=WHITE, edgecolor=TEAL, title_color=TEAL, sub_size=7.4,
    )
    _arrow(ax, (10.95, 6.52), (10.95, 5.75), bidirectional=True, color=NAVY)
    _label_pill(ax, 10.95, 6.13, "Write telemetry/events · Read/Ack commands", fontsize=6.9, edgecolor=NAVY)
    _arrow(ax, (10.95, 4.02), (10.95, 3.20), bidirectional=True, color=TEAL)
    _label_pill(ax, 10.95, 3.61, "Read telemetry/events · Enqueue local_web cmds", fontsize=6.9, edgecolor=TEAL)

    # Link 1 <-> 2: USB Serial (clean orthogonal elbow)
    ax.plot([5.20, 6.58, 6.58], [5.58, 5.58, 7.82], color=SLATE_DARK, lw=1.7, zorder=4)
    _arrow(ax, (5.70, 5.58), (5.20, 5.58), color=SLATE_DARK, lw=1.7)
    _arrow(ax, (6.58, 7.82), (7.90, 7.82), color=SLATE_DARK, lw=1.7)
    _label_pill(
        ax, 6.58, 6.65,
        "USB Serial\n115200 bps\nPure JSON\nRX / TX / ACK",
        fontsize=6.8, facecolor=WHITE, edgecolor=SLATE_DARK,
    )

    # Layer 3: CoreIOT Cloud Platform (right)
    _group_box(
        ax, 16.3, 0.7, 5.3, 9.4, "3. COREIOT CLOUD PLATFORM",
        facecolor=SLATE_BG, edgecolor=SLATE_MID, header_bg=TEAL,
    )
    _box(
        ax, 16.7, 7.55, 4.5, 1.55,
        "MQTT Broker (app.coreiot.io:1883)",
        "Gateway: Workspace-PC-Gateway\nChild: YoloUNO-Node-01 (T15)",
        facecolor=WHITE, edgecolor=TEAL, title_color=TEAL,
    )
    _box(
        ax, 16.7, 5.45, 4.5, 1.45,
        "Device Profile & RuleChain (T11, T12)",
        "Workspace-Sensor-Profile\nWorkspace Anomaly RuleChain (TBEL)\nRaise & Auto-Clear Alarm",
        facecolor=WHITE, edgecolor=NAVY, title_color=NAVY, sub_size=7.3,
    )
    _box(
        ax, 16.7, 3.25, 4.5, 1.45,
        "Alarms & Notifications (T13)",
        "Alarm: Workspace Anomaly Alert\nNotification Center (CRITICAL)",
        facecolor=RED_BG, edgecolor=RED, title_color=RED,
    )
    _box(
        ax, 16.7, 1.05, 4.5, 1.5,
        "Cloud Dashboard & RPC (T11, T15)",
        "Time-Series, Entities & Alarms Tables\nSwitch Control (setLed / getValue)",
        facecolor=WHITE, edgecolor=NAVY, title_color=NAVY, sub_size=7.3,
    )
    _arrow(ax, (18.95, 7.52), (18.95, 6.95), bidirectional=True, color=TEAL)
    _arrow(ax, (18.95, 5.42), (18.95, 4.75), bidirectional=False, color=RED)
    _arrow(ax, (18.95, 3.22), (18.95, 2.60), bidirectional=True, color=NAVY)

    # Link 2 <-> 3: MQTT Gateway API
    _arrow(ax, (14.00, 8.20), (16.65, 8.20), bidirectional=True, color=TEAL, lw=1.7)
    _label_pill(
        ax, 15.32, 8.20,
        "MQTT QoS 1\nv1/gateway/\nconnect\ntelemetry\nrpc",
        fontsize=6.7, facecolor=TEAL_BG, edgecolor=TEAL, color=TEAL,
    )

    # Footer note
    ax.text(
        11.0,
        0.25,
        "Two-process SQLite WAL isolation prevents COM port contention between gateway_service.py and Streamlit web_app.py.",
        ha="center",
        va="center",
        fontsize=8.0,
        style="italic",
        color=SLATE_MID,
    )

    fig.tight_layout(pad=0.25)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


# ============================================================================
# Figure 2.2: Functional Decomposition Diagram (F01 - F06)
# ============================================================================
def generate_fig2_2(out_path: Path) -> None:
    fig, ax = _setup_canvas(13.8, 7.2, (0, 24), (0, 12.2))

    # Root system box
    _box(
        ax, 6.0, 10.65, 12.0, 1.15,
        "Smart Workspace Microclimate & Anomaly Monitoring System",
        "End-to-End Acquisition, Processing, Transmission, Storage, Visualization & Bidirectional Control",
        facecolor=NAVY, edgecolor=NAVY, title_color=WHITE, sub_color="#DBEAFE",
        title_size=10.5, sub_size=8.0,
    )

    features = [
        (
            "F01",
            "Sensing & Serial\nTelemetry",
            "YoloUNO-Node-01",
            GREEN,
            GREEN_BG,
            [
                "DHT20 I2C Read (2s)",
                "Round & Seq Stamp",
                "JSON Serial TX (115200)",
                "Serial RX setLed + ACK",
            ],
        ),
        (
            "F02",
            "On-Device Web\nServer (T07)",
            "ESP32-S3 HTTP:80",
            TEAL,
            TEAL_BG,
            [
                "2.4GHz Wi-Fi STA",
                "Non-blocking Reconnect",
                "GET / & /api/status",
                "POST /api/led Control",
            ],
        ),
        (
            "F03",
            "PC Gateway &\nMQTT Sync (T08, T15)",
            "gateway_service.py",
            NAVY,
            NAVY_BG,
            [
                "Exclusive COM Reader",
                "SQLite WAL Storage",
                "v1/gateway/connect",
                "Telemetry & RPC Bridge",
            ],
        ),
        (
            "F04",
            "Edge AI Anomaly\nDetection (T09)",
            "ai_engine.py + RF",
            AMBER,
            AMBER_BG,
            [
                "Delta Feature Compute",
                "RandomForest (100 trees)",
                "3-Class + Confidence",
                "Safe Rule Fallback",
            ],
        ),
        (
            "F05",
            "Local Web UI &\nEvent Log (T10, N06)",
            "web_app.py (8501)",
            TEAL,
            TEAL_BG,
            [
                "Live KPIs & Charts",
                "SQLite Command Queue",
                "10s Cooldown Events",
                "Severity Filter & CSV",
            ],
        ),
        (
            "F06",
            "Cloud Dashboard &\nAlerting (T11-T13)",
            "CoreIOT Platform",
            RED,
            RED_BG,
            [
                "Custom Device Profile",
                "TBEL Threshold Filter",
                "Raise & Auto-Clear Alarm",
                "Dashboard & Switch RPC",
            ],
        ),
    ]

    # Bus line from root down to 6 columns
    bus_y = 9.95
    ax.plot([12.0, 12.0], [10.62, bus_y], color=SLATE_DARK, lw=1.6, zorder=2)
    col_w = 3.55
    gap = 0.35
    start_x = 0.45
    centers = [start_x + i * (col_w + gap) + col_w / 2.0 for i in range(6)]
    ax.plot([centers[0], centers[-1]], [bus_y, bus_y], color=SLATE_DARK, lw=1.6, zorder=2)

    for idx, (code, name, owner, col_c, bg_c, subtasks) in enumerate(features):
        x = start_x + idx * (col_w + gap)
        cx = centers[idx]
        _arrow(ax, (cx, bus_y), (cx, 9.22), color=SLATE_DARK, lw=1.3)

        # Feature header block
        _box(
            ax, x, 7.25, col_w, 1.9,
            f"{code}: {name}",
            owner,
            facecolor=bg_c, edgecolor=col_c, title_color=col_c,
            sub_color=SLATE_MID, title_size=8.3, sub_size=7.3,
        )

        # Vertical spine to subtasks
        sub_h = 1.02
        sub_gap = 0.34
        top_sub_y = 5.65
        ax.plot([cx, cx], [7.22, top_sub_y - 3 * (sub_h + sub_gap) + sub_h / 2.0], color=col_c, lw=1.2, ls="--", zorder=2)

        for s_idx, task_text in enumerate(subtasks):
            sy = top_sub_y - s_idx * (sub_h + sub_gap)
            _box(
                ax, x + 0.12, sy, col_w - 0.24, sub_h,
                task_text,
                facecolor=WHITE, edgecolor=col_c, title_color=SLATE_DARK,
                title_size=7.6, bold_title=False, lw=1.1, radius=0.18,
            )

    ax.text(
        12.0,
        0.55,
        "Functional stages covered across F01-F06: Acquisition (F01) -> Processing & AI (F03, F04) -> Transmission (F01-F03) -> Storage (F03, F05) -> Visualization & Alerting (F02, F05, F06).",
        ha="center",
        va="center",
        fontsize=7.9,
        style="italic",
        color=SLATE_MID,
    )

    fig.tight_layout(pad=0.25)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


# ============================================================================
# Figure 3.1a: Hardware Wiring Schematic of YoloUNO-Node-01
# ============================================================================
def generate_fig3_1(out_path: Path) -> None:
    fig, ax = _setup_canvas(12.5, 6.2, (0, 21), (0, 10.4))

    ax.text(
        10.5,
        9.9,
        "Hardware Wiring Schematic — YoloUNO-Node-01 (ESP32-S3 + DHT20 Grove I2C + USB-C Gateway Link)",
        ha="center",
        va="center",
        fontsize=11.3,
        fontweight="bold",
        color=SLATE_DARK,
    )

    # Left: Host PC Gateway
    _group_box(
        ax, 0.5, 2.2, 4.4, 6.4, "HOST PC GATEWAY",
        facecolor=NAVY_BG, edgecolor=NAVY, header_bg=NAVY, header_h=0.65,
    )
    _box(
        ax, 0.85, 5.5, 3.7, 2.1,
        "USB-A / USB-C Port",
        "Virtual COM Port (USB CDC)\n115200 bps, 8N1\n5V Power + Pure JSON Serial",
        facecolor=WHITE, edgecolor=NAVY, title_color=NAVY, sub_size=7.4,
    )
    _box(
        ax, 0.85, 2.75, 3.7, 2.0,
        "gateway_service.py",
        "Exclusive Serial Process\nSQLite WAL + RandomForest\nCoreIOT MQTT Uplink",
        facecolor=WHITE, edgecolor=TEAL, title_color=TEAL, sub_size=7.4,
    )
    _arrow(ax, (2.7, 5.45), (2.7, 4.8), bidirectional=True, color=NAVY)

    # Center: Yolo:UNO ESP32-S3 Board
    _group_box(
        ax, 7.3, 1.3, 6.8, 7.9, "YOLO:UNO (ESP32-S3-DEVKITC-1)",
        facecolor=SLATE_BG, edgecolor=SLATE_DARK, header_bg=SLATE_DARK, header_h=0.68,
    )
    _box(
        ax, 7.65, 6.6, 2.7, 1.6,
        "USB Type-C",
        "Native USB CDC\n-DARDUINO_USB_MODE=1\n5V Power + Data",
        facecolor=NAVY_BG, edgecolor=NAVY, title_color=NAVY, sub_size=6.9,
    )
    _box(
        ax, 10.65, 6.6, 3.1, 1.6,
        "Wi-Fi 2.4GHz Radio",
        "802.11 b/g/n STA Mode\nOn-Device HTTP:80 (T07)",
        facecolor=TEAL_BG, edgecolor=TEAL, title_color=TEAL, sub_size=7.0,
    )
    _box(
        ax, 7.65, 4.4, 6.1, 1.65,
        "ESP32-S3 Dual-Core MCU (240 MHz)",
        "320 KB SRAM  |  8 MB Flash  |  Hardware I2C0 Master\n"
        "Firmware: firmware/yolouno_node (ArduinoJson 7.4.3 + DHT20 0.3.3)",
        facecolor=WHITE, edgecolor=SLATE_DARK, title_color=SLATE_DARK, sub_size=7.2,
    )
    # Onboard LEDs box inside Yolo:UNO
    _box(
        ax, 7.65, 1.75, 3.05, 2.1,
        "Onboard Actuators",
        "Single LED D13: GPIO48\nRGB NeoPixel: GPIO45\n(Synchronized on setLed)",
        facecolor=AMBER_BG, edgecolor=AMBER, title_color=AMBER, sub_size=7.1,
    )
    # Grove I2C Port pins inside Yolo:UNO
    _box(
        ax, 11.0, 1.75, 2.75, 2.1,
        "Grove I2C Port",
        "VCC -> 3.3V\nGND -> GND\nSDA -> GPIO11\nSCL -> GPIO12",
        facecolor=GREEN_BG, edgecolor=GREEN, title_color=GREEN, sub_size=7.1,
    )

    # USB-C Cable connection PC <-> Yolo:UNO
    _arrow(ax, (4.95, 7.20), (7.60, 7.20), bidirectional=True, color=NAVY, lw=2.2)
    _label_pill(
        ax, 6.10, 8.05,
        "USB-C Data Cable\n(5V + 115200 bps)",
        fontsize=6.9, facecolor=NAVY_BG, edgecolor=NAVY, color=NAVY,
    )

    # Right: DHT20 Grove I2C Sensor
    _group_box(
        ax, 16.5, 2.0, 4.0, 5.5, "DHT20 SENSOR MODULE",
        facecolor=GREEN_BG, edgecolor=GREEN, header_bg=GREEN, header_h=0.65,
    )
    _box(
        ax, 16.85, 4.5, 3.3, 2.1,
        "ASAIR DHT20 (I2C 0x38)",
        "Temp: -40 to +80 °C (±0.5 °C)\nHum: 0 to 100% RH (±3%)\nSupply: 2.2V - 5.5V (3.3V)",
        facecolor=WHITE, edgecolor=GREEN, title_color=GREEN, sub_size=7.0,
    )
    _box(
        ax, 16.85, 2.35, 3.3, 1.7,
        "Grove 4-Pin Connector",
        "Pin 1: SCL  |  Pin 2: SDA\nPin 3: VCC  |  Pin 4: GND",
        facecolor=WHITE, edgecolor=SLATE_MID, title_color=SLATE_DARK, sub_size=7.1,
    )

    # 4 color-coded Grove I2C wires between Yolo:UNO Grove I2C Port and DHT20
    wires = [
        (3.45, "VCC (3.3V)", RED, False),
        (3.02, "GND", SLATE_DARK, False),
        (2.58, "SDA (GPIO11)", GREEN, True),
        (2.15, "SCL (GPIO12)", AMBER, False),
    ]
    for wy, wlbl, wcol, bidir in wires:
        _arrow(ax, (13.80, wy), (16.80, wy), bidirectional=bidir, color=wcol, lw=1.7)
        ax.text(
            15.30,
            wy + 0.16,
            wlbl,
            ha="center",
            va="bottom",
            fontsize=7.1,
            fontweight="bold",
            color=wcol,
            bbox=dict(boxstyle="round,pad=0.12", facecolor=WHITE, edgecolor="none", alpha=0.9),
            zorder=7,
        )

    ax.text(
        10.5,
        0.55,
        "Pin assignments match PROJECT_SPEC.md (verified via firmware/test_hardware before flashing production firmware).",
        ha="center",
        va="center",
        fontsize=8.0,
        style="italic",
        color=SLATE_MID,
    )

    fig.tight_layout(pad=0.25)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


# ============================================================================
# Figure 3.2: Non-Blocking Firmware Execution Flowchart (YoloUNO-Node-01)
# ============================================================================
def _diamond(ax, cx: float, cy: float, w: float, h: float, text: str, edgecolor: str = AMBER, facecolor: str = AMBER_BG):
    pts = [(cx, cy + h / 2.0), (cx + w / 2.0, cy), (cx, cy - h / 2.0), (cx - w / 2.0, cy)]
    poly = Polygon(pts, closed=True, facecolor=facecolor, edgecolor=edgecolor, linewidth=1.4, zorder=3)
    ax.add_patch(poly)
    ax.text(
        cx,
        cy,
        text,
        ha="center",
        va="center",
        fontsize=7.7,
        fontweight="bold",
        color=SLATE_DARK,
        linespacing=1.15,
        zorder=4,
    )


def generate_fig3_2(out_path: Path) -> None:
    fig, ax = _setup_canvas(12.2, 8.2, (0, 20), (0, 14.0))

    ax.text(
        10.0,
        13.55,
        "Non-Blocking Firmware Execution Flowchart — YoloUNO-Node-01 (firmware/yolouno_node/src/main.cpp)",
        ha="center",
        va="center",
        fontsize=11.0,
        fontweight="bold",
        color=SLATE_DARK,
    )

    # Left column: setup()
    _group_box(
        ax, 0.5, 1.0, 6.2, 11.9, "setup() — INITIALIZATION",
        facecolor=NAVY_BG, edgecolor=NAVY, header_bg=NAVY, header_h=0.65,
    )
    setup_steps = [
        (10.8, "Power On / Boot ESP32-S3", "USB CDC Serial.begin(115200) (max 1.5s wait)", WHITE, NAVY),
        (9.1, "Init Onboard LEDs", "GPIO48 (D13) + GPIO45 (NeoPixel) -> OFF", WHITE, AMBER),
        (7.4, "Init I2C & DHT20 Sensor", "Wire.begin(11, 12) + dht.begin() (0x38)", WHITE, GREEN),
        (5.7, "Start Non-Blocking Wi-Fi STA", "WiFi.begin(WIFI_SSID, WIFI_PASSWORD)\n(No blocking wait; IP='0.0.0.0' until linked)", WHITE, TEAL),
        (3.8, "Register HTTP WebServer :80", "GET / , /api/status , /led/on , /led/off\nPOST /api/led -> server.begin()", WHITE, TEAL),
        (1.85, "Enter Non-Blocking loop()", "Record lastTelemetryMs = millis()", GREEN_BG, GREEN),
    ]
    for i, (sy, t, s, fc, ec) in enumerate(setup_steps):
        h = 1.28 if "\n" in s else 1.15
        _box(ax, 0.9, sy, 5.4, h, t, s, facecolor=fc, edgecolor=ec, title_size=8.4, sub_size=7.2)
        if i < len(setup_steps) - 1:
            next_y = setup_steps[i + 1][0]
            next_h = 1.28 if "\n" in setup_steps[i + 1][2] else 1.15
            _arrow(ax, (3.6, sy - 0.04), (3.6, next_y + next_h + 0.04), color=NAVY)

    # Right side: loop()
    _group_box(
        ax, 7.6, 1.0, 11.9, 11.9, "loop() — CONTINUOUS NON-BLOCKING CYCLE (ZERO LONG DELAY)",
        facecolor=SLATE_BG, edgecolor=TEAL, header_bg=TEAL, header_h=0.65,
    )

    # Connect setup -> loop via clean orthogonal route through center gap
    ax.plot([6.35, 7.12, 7.12], [2.42, 2.42, 11.32], color=GREEN, lw=1.7, zorder=4)
    _arrow(ax, (7.12, 11.32), (8.16, 11.32), color=GREEN, lw=1.7)

    # Step L1: server.handleClient()
    _box(
        ax, 8.2, 10.75, 5.2, 1.15,
        "1. server.handleClient()  (T07)",
        "Serve GET /, /api/status & POST /api/led immediately",
        facecolor=TEAL_BG, edgecolor=TEAL, title_color=TEAL, title_size=8.3, sub_size=7.1,
    )

    # Step L2: Decision Serial RX line ready?
    _arrow(ax, (10.8, 10.70), (10.8, 9.95), color=SLATE_DARK)
    _diamond(ax, 10.8, 9.10, 4.6, 1.55, "Serial '\\n' line\nreceived?")
    # Yes branch -> parse setLed & send ACK
    _arrow(ax, (13.15, 9.10), (14.25, 9.10), color=GREEN)
    ax.text(13.68, 9.32, "Yes", fontsize=7.5, fontweight="bold", color=GREEN, ha="center")
    _box(
        ax, 14.3, 8.35, 4.75, 1.5,
        "Handle setLed & Send ACK",
        "Parse {cmd,value,req_id}\nApply GPIO48+45 LED\nEmit {ack_id, led}\\n",
        facecolor=GREEN_BG, edgecolor=GREEN, title_color=GREEN, title_size=8.0, sub_size=7.0,
    )

    # Step L3: Decision Wi-Fi disconnected >= 15s?
    _arrow(ax, (10.8, 8.28), (10.8, 7.45), color=SLATE_DARK)
    ax.text(10.45, 7.88, "No", fontsize=7.5, fontweight="bold", color=SLATE_MID, ha="center")
    # Clean orthogonal merge into vertical spine at y=7.85 (above Wi-Fi diamond & Yes label)
    ax.plot([16.65, 16.65], [8.30, 7.85], color=GREEN, lw=1.2, ls="--", zorder=4)
    _arrow(ax, (16.65, 7.85), (10.86, 7.85), color=GREEN, lw=1.2, ls="--")

    _diamond(ax, 10.8, 6.60, 4.6, 1.55, "Wi-Fi lost AND\n>= 15s elapsed?")
    _arrow(ax, (13.15, 6.60), (14.25, 6.60), color=TEAL)
    ax.text(13.68, 6.82, "Yes", fontsize=7.5, fontweight="bold", color=TEAL, ha="center")
    _box(
        ax, 14.3, 5.95, 4.75, 1.3,
        "Non-Blocking Reconnect",
        "WiFi.begin(SSID, PASS)\nKeep Serial JSON running",
        facecolor=TEAL_BG, edgecolor=TEAL, title_color=TEAL, title_size=8.0, sub_size=7.0,
    )

    # Step L4: Decision millis() - lastTelemetryMs >= 2000ms?
    _arrow(ax, (10.8, 5.78), (10.8, 4.95), color=SLATE_DARK)
    ax.text(10.45, 5.38, "No", fontsize=7.5, fontweight="bold", color=SLATE_MID, ha="center")
    # Clean orthogonal merge into vertical spine at y=5.38 (above millis() diamond & Yes label)
    ax.plot([16.65, 16.65], [5.90, 5.38], color=TEAL, lw=1.2, ls="--", zorder=4)
    _arrow(ax, (16.65, 5.38), (10.86, 5.38), color=TEAL, lw=1.2, ls="--")

    _diamond(ax, 10.8, 4.10, 4.8, 1.55, "millis() - lastTx\n>= 2000 ms?")
    _arrow(ax, (13.25, 4.10), (14.25, 4.10), color=NAVY)
    ax.text(13.72, 4.32, "Yes", fontsize=7.5, fontweight="bold", color=NAVY, ha="center")
    _box(
        ax, 14.3, 3.15, 4.75, 1.85,
        "Read DHT20 & Emit JSON",
        "dht.read() (fault-tolerant)\n++seqCounter; round 2 dec.\nEmit {seq,temp,hum,led,ip,ts_ms}\\n",
        facecolor=NAVY_BG, edgecolor=NAVY, title_color=NAVY, title_size=8.0, sub_size=6.9,
    )

    # Step L5: delay(2) yield & repeat loop
    _arrow(ax, (10.8, 3.28), (10.8, 2.38), color=SLATE_DARK)
    ax.text(10.45, 2.85, "No", fontsize=7.5, fontweight="bold", color=SLATE_MID, ha="center")
    ax.plot([16.65, 16.65], [3.10, 1.84], color=NAVY, lw=1.2, ls="--", zorder=4)
    _arrow(ax, (16.65, 1.84), (13.45, 1.84), color=NAVY, lw=1.2, ls="--")

    _box(
        ax, 8.2, 1.35, 5.2, 0.98,
        "Yield CPU (delay(2)) & Repeat loop()",
        "Pure JSON Serial output only — zero debug log pollution",
        facecolor=WHITE, edgecolor=SLATE_DARK, title_color=SLATE_DARK, title_size=8.0, sub_size=7.0,
    )

    # Return loop arrow along left inner edge of loop box (meets bottom of Step L1 cleanly)
    ax.plot([8.15, 7.9, 7.9, 8.15], [1.84, 1.84, 11.02, 11.02], color=TEAL, lw=1.4, zorder=4)
    _arrow(ax, (7.95, 11.02), (8.20, 11.02), color=TEAL, lw=1.4)

    fig.tight_layout(pad=0.25)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    outputs = [
        ("Figure 2.1", OUT_DIR / "fig2_1_overall_architecture.png", generate_fig2_1),
        ("Figure 2.2", OUT_DIR / "fig2_2_functional_decomposition.png", generate_fig2_2),
        ("Figure 3.1a", OUT_DIR / "fig3_1_wiring_diagram.png", generate_fig3_1),
        ("Figure 3.2", OUT_DIR / "fig3_2_firmware_flowchart.png", generate_fig3_2),
    ]
    for label, path, fn in outputs:
        fn(path)
        size_kb = path.stat().st_size / 1024.0
        print(f"[OK] {label}: {path} ({size_kb:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
