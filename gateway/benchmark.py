"""Chapter 4 System Benchmark & Chart Generator (aligned with Table 4.1).

Reads gateway/data/iot_local.db (SQLite WAL, read-only) and
ai/models/metrics_report.json to produce:
  - benchmark_summary.json
  - benchmark_summary.md (Table 4.1 format: No. | Metric | No. of trials | Mean | Min / Max | Target)
  - bench_telemetry_latency.png (300 DPI)
  - bench_control_latency.png (300 DPI)
  - bench_microclimate_timeseries.png (300 DPI)
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from gateway.db import resolve_db_path

DEFAULT_DB_PATH = ROOT_DIR / "gateway" / "data" / "iot_local.db"
DEFAULT_METRICS_PATH = ROOT_DIR / "ai" / "models" / "metrics_report.json"
DEFAULT_OUT_DIR = ROOT_DIR / "docs" / "charts"

TELEMETRY_TARGET_MS = 1000.0
RPC_TARGET_MS = 2000.0
LOCAL_WEB_TARGET_MS = 500.0
PACKET_LOSS_TARGET_PCT = 1.0
AI_ACC_TARGET_PCT = 90.0
AI_INF_TARGET_MS = 50.0


def resolve_repo_path(path_arg: str | Path) -> Path:
    p = Path(path_arg)
    return p if p.is_absolute() else ROOT_DIR / p


def to_repo_relative_str(path: Path) -> str:
    """Format a path relative to repository root (POSIX slashes) to avoid host-specific paths."""
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT_DIR).as_posix()
    except ValueError:
        return resolved.name


def configure_plot_style() -> None:
    plt.rcParams.update(
        {
            "figure.facecolor": "#FFFFFF",
            "axes.facecolor": "#FFFFFF",
            "axes.edgecolor": "#D1D5DB",
            "axes.labelcolor": "#1F2937",
            "xtick.color": "#374151",
            "ytick.color": "#374151",
            "text.color": "#1F2937",
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.titlesize": 12,
            "axes.titleweight": "bold",
            "grid.color": "#E5E7EB",
            "grid.linestyle": "--",
            "grid.linewidth": 0.7,
        }
    )


def compute_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {
            "trials": 0,
            "mean": None,
            "min": None,
            "max": None,
            "std": None,
            "p95": None,
        }
    arr = np.asarray(values, dtype=float)
    return {
        "trials": int(len(arr)),
        "mean": round(float(np.mean(arr)), 4),
        "min": round(float(np.min(arr)), 4),
        "max": round(float(np.max(arr)), 4),
        "std": round(float(np.std(arr)), 4),
        "p95": round(float(np.percentile(arr, 95)), 4),
    }


def compute_packet_loss(seq_list: list[int]) -> dict[str, Any]:
    """Compute Serial sequence packet loss rate, splitting sessions on MCU resets.

    A new session starts whenever seq <= prev_seq.
    """
    if not seq_list:
        return {
            "sessions": 0,
            "received_packets": 0,
            "expected_packets": 0,
            "lost_packets": 0,
            "loss_rate_pct": None,
            "session_loss_stats": compute_stats([]),
        }

    sessions: list[list[int]] = [[int(seq_list[0])]]
    for seq in seq_list[1:]:
        s_val = int(seq)
        if s_val <= sessions[-1][-1]:
            sessions.append([s_val])
        else:
            sessions[-1].append(s_val)

    total_expected = 0
    total_received = 0
    total_lost = 0
    session_rates: list[float] = []

    for sess in sessions:
        expected = max(1, sess[-1] - sess[0] + 1)
        received = len(sess)
        lost = max(0, expected - received)
        total_expected += expected
        total_received += received
        total_lost += lost
        session_rates.append((lost / expected) * 100.0)

    overall_pct = round((total_lost / total_expected) * 100.0, 4) if total_expected > 0 else 0.0
    return {
        "sessions": len(sessions),
        "received_packets": total_received,
        "expected_packets": total_expected,
        "lost_packets": total_lost,
        "loss_rate_pct": overall_pct,
        "session_loss_stats": compute_stats(session_rates),
    }


def load_benchmark_data(
    db_path: Path, include_mock: bool = False
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {db_path}")

    conn = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        if include_mock:
            telem_rows = conn.execute(
                """
                SELECT id, ts_ms, seq, temperature, humidity, led_state,
                       ai_label, ai_confidence, device_ip, e2e_latency_ms
                FROM telemetry
                ORDER BY id ASC;
                """
            ).fetchall()
            cmd_rows = conn.execute(
                """
                SELECT id, ts_ms, source, method, value, status, rpc_req_id, latency_ms
                FROM command_queue
                WHERE status = 'DONE' AND latency_ms IS NOT NULL
                ORDER BY id ASC;
                """
            ).fetchall()
        else:
            telem_rows = conn.execute(
                """
                SELECT id, ts_ms, seq, temperature, humidity, led_state,
                       ai_label, ai_confidence, device_ip, e2e_latency_ms
                FROM telemetry
                WHERE COALESCE(device_ip, '') NOT LIKE '%MOCK%'
                ORDER BY id ASC;
                """
            ).fetchall()

            if telem_rows:
                min_real_ts = int(telem_rows[0]["ts_ms"]) - 60_000
                cmd_rows = conn.execute(
                    """
                    SELECT id, ts_ms, source, method, value, status, rpc_req_id, latency_ms
                    FROM command_queue
                    WHERE status = 'DONE'
                      AND latency_ms IS NOT NULL
                      AND ts_ms >= ?
                    ORDER BY id ASC;
                    """,
                    (min_real_ts,),
                ).fetchall()
            else:
                cmd_rows = []
    finally:
        conn.close()

    return [dict(r) for r in telem_rows], [dict(r) for r in cmd_rows]


def plot_telemetry_latency(
    latencies: list[float], stats: dict[str, Any], out_path: Path
) -> None:
    configure_plot_style()
    fig, ax = plt.subplots(figsize=(7.6, 4.2), dpi=300)

    if latencies:
        xs = np.arange(1, len(latencies) + 1)
        ax.plot(xs, latencies, color="#0F4C81", linewidth=1.4, label="Observed E2E Latency")
        if stats["mean"] is not None:
            ax.axhline(
                stats["mean"],
                color="#0E7490",
                linestyle="--",
                linewidth=1.3,
                label=f"Mean ({stats['mean']:.2f} ms)",
            )
        ax.axhline(
            TELEMETRY_TARGET_MS,
            color="#B91C1C",
            linestyle=":",
            linewidth=1.3,
            label=f"Target (< {TELEMETRY_TARGET_MS:.0f} ms)",
        )
        ymax = max(max(latencies) * 1.25, TELEMETRY_TARGET_MS * 1.08)
        ax.set_ylim(0, ymax)
        ax.legend(frameon=True, facecolor="#FFFFFF", edgecolor="#D1D5DB")
    else:
        ax.text(
            0.5,
            0.5,
            "No telemetry latency samples available",
            ha="center",
            va="center",
            transform=ax.transAxes,
            color="#6B7280",
        )

    ax.set_xlabel("Sample Index")
    ax.set_ylabel("Latency (ms)")
    ax.set_title("End-to-End Telemetry Latency (Gateway -> CoreIOT MQTT)")
    ax.grid(True, alpha=0.8)
    ax.set_axisbelow(True)

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_control_latency(
    rpc_stats: dict[str, Any], local_stats: dict[str, Any], out_path: Path
) -> None:
    configure_plot_style()
    fig, ax = plt.subplots(figsize=(6.8, 4.4), dpi=300)

    labels = [
        f"CoreIOT RPC\n(n={rpc_stats['trials']})",
        f"Local Web App\n(n={local_stats['trials']})",
    ]
    means = [
        rpc_stats["mean"] if rpc_stats["mean"] is not None else 0.0,
        local_stats["mean"] if local_stats["mean"] is not None else 0.0,
    ]
    lows = [
        max(0.0, means[0] - rpc_stats["min"]) if rpc_stats["min"] is not None else 0.0,
        max(0.0, means[1] - local_stats["min"]) if local_stats["min"] is not None else 0.0,
    ]
    highs = [
        max(0.0, rpc_stats["max"] - means[0]) if rpc_stats["max"] is not None else 0.0,
        max(0.0, local_stats["max"] - means[1]) if local_stats["max"] is not None else 0.0,
    ]

    x = np.arange(len(labels))
    bars = ax.bar(
        x,
        means,
        width=0.45,
        color=["#0F4C81", "#0E7490"],
        edgecolor="#1F2937",
        linewidth=0.6,
        yerr=[lows, highs],
        capsize=6,
        error_kw={"ecolor": "#374151", "elinewidth": 1.2},
    )

    top_val = max(
        [
            rpc_stats["max"] or 0.0,
            local_stats["max"] or 0.0,
            10.0,
        ]
    )
    ax.set_ylim(0, top_val * 1.32)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Control Latency (ms)")
    ax.set_title("Actuator Control Latency Comparison (Mean with Min-Max Range)")
    ax.grid(axis="y", alpha=0.8)
    ax.set_axisbelow(True)

    for idx, (bar, st) in enumerate(zip(bars, (rpc_stats, local_stats))):
        if st["trials"] > 0 and st["mean"] is not None:
            y_pos = (st["max"] or st["mean"]) + top_val * 0.04
            ax.text(
                bar.get_x() + bar.get_width() / 2.0,
                y_pos,
                f"Mean: {st['mean']:.2f} ms\n[{st['min']:.2f} - {st['max']:.2f}]",
                ha="center",
                va="bottom",
                fontsize=9,
                fontweight="bold",
                color="#1F2937",
            )
        else:
            ax.text(
                bar.get_x() + bar.get_width() / 2.0,
                top_val * 0.08,
                "No trials",
                ha="center",
                va="bottom",
                fontsize=9,
                color="#6B7280",
            )

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_microclimate_timeseries(
    telem_rows: list[dict[str, Any]], out_path: Path
) -> None:
    configure_plot_style()
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8.2, 5.8), dpi=300, sharex=True)

    if telem_rows:
        times = [datetime.fromtimestamp(float(r["ts_ms"]) / 1000.0) for r in telem_rows]
        temps = [float(r["temperature"]) for r in telem_rows]
        hums = [float(r["humidity"]) for r in telem_rows]
        labels = [str(r["ai_label"]) for r in telem_rows]

        ax1.plot(times, temps, color="#0F4C81", linewidth=1.4, label="Temperature (°C)")
        ax2.plot(times, hums, color="#0E7490", linewidth=1.4, label="Humidity (%)")

        warn_idx = [i for i, lbl in enumerate(labels) if lbl == "Warning"]
        anom_idx = [i for i, lbl in enumerate(labels) if lbl == "Anomaly"]

        if warn_idx:
            ax1.scatter(
                [times[i] for i in warn_idx],
                [temps[i] for i in warn_idx],
                color="#B45309",
                s=28,
                zorder=5,
                label=f"Warning (n={len(warn_idx)})",
            )
            ax2.scatter(
                [times[i] for i in warn_idx],
                [hums[i] for i in warn_idx],
                color="#B45309",
                s=28,
                zorder=5,
                label=f"Warning (n={len(warn_idx)})",
            )

        if anom_idx:
            ax1.scatter(
                [times[i] for i in anom_idx],
                [temps[i] for i in anom_idx],
                color="#B91C1C",
                marker="D",
                s=34,
                zorder=6,
                label=f"Anomaly (n={len(anom_idx)})",
            )
            ax2.scatter(
                [times[i] for i in anom_idx],
                [hums[i] for i in anom_idx],
                color="#B91C1C",
                marker="D",
                s=34,
                zorder=6,
                label=f"Anomaly (n={len(anom_idx)})",
            )

        ax1.legend(loc="upper left", frameon=True, facecolor="#FFFFFF", edgecolor="#D1D5DB", fontsize=8.5)
        ax2.legend(loc="upper left", frameon=True, facecolor="#FFFFFF", edgecolor="#D1D5DB", fontsize=8.5)
        ax2.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M:%S"))
        fig.autofmt_xdate(rotation=25)
    else:
        ax1.text(0.5, 0.5, "No telemetry records", ha="center", va="center", transform=ax1.transAxes)
        ax2.text(0.5, 0.5, "No telemetry records", ha="center", va="center", transform=ax2.transAxes)

    ax1.set_title("Workspace Microclimate Time Series & Detected Anomalies")
    ax1.set_ylabel("Temperature (°C)")
    ax1.grid(True, alpha=0.8)
    ax1.set_axisbelow(True)

    ax2.set_ylabel("Humidity (%)")
    ax2.set_xlabel("Timestamp")
    ax2.grid(True, alpha=0.8)
    ax2.set_axisbelow(True)

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def _fmt_mean(val: float | None, unit: str = "") -> str:
    if val is None:
        return "N/A"
    return f"{val:.2f}{unit}"


def _fmt_minmax(mn: float | None, mx: float | None, unit: str = "") -> str:
    if mn is None or mx is None:
        return "N/A"
    return f"{mn:.2f} / {mx:.2f}{unit}"


def build_table_4_1_markdown(summary: dict[str, Any]) -> str:
    telem = summary["telemetry_e2e_latency_ms"]
    rpc = summary["coreiot_rpc_latency_ms"]
    local = summary["local_web_control_latency_ms"]
    pkt = summary["serial_packet_loss"]
    ai = summary["ai_model"]

    pkt_stats = pkt["session_loss_stats"]
    ai_inf = ai.get("inference_latency_ms") or {}

    lines = [
        "# Chapter 4 Benchmark Summary (Table 4.1)",
        "",
        f"- **Generated (UTC):** `{summary['generated_at_utc']}`",
        f"- **Database:** `{summary['db_path']}` (`include_mock={summary['include_mock']}`)",
        f"- **Telemetry Samples Analyzed:** `{summary['sample_counts']['telemetry_total']}` "
        f"(Normal={summary['sample_counts']['by_label'].get('Normal', 0)}, "
        f"Warning={summary['sample_counts']['by_label'].get('Warning', 0)}, "
        f"Anomaly={summary['sample_counts']['by_label'].get('Anomaly', 0)})",
        "",
        "| No. | Metric | No. of trials | Mean | Min / Max | Target |",
        "|---:|---|---:|---|---|---|",
        f"| 1 | End-to-End Telemetry Latency (ms) | {telem['trials']} | {_fmt_mean(telem['mean'], ' ms')} | {_fmt_minmax(telem['min'], telem['max'], ' ms')} | < {TELEMETRY_TARGET_MS:.0f} ms |",
        f"| 2 | CoreIOT Remote Control (RPC) Latency (ms) | {rpc['trials']} | {_fmt_mean(rpc['mean'], ' ms')} | {_fmt_minmax(rpc['min'], rpc['max'], ' ms')} | < {RPC_TARGET_MS:.0f} ms |",
        f"| 3 | Local Web App Control Latency (ms) | {local['trials']} | {_fmt_mean(local['mean'], ' ms')} | {_fmt_minmax(local['min'], local['max'], ' ms')} | < {LOCAL_WEB_TARGET_MS:.0f} ms |",
        f"| 4 | Serial Sequence Packet Loss Rate (%) | {pkt['expected_packets']} pkts ({pkt['sessions']} sess.) | {_fmt_mean(pkt['loss_rate_pct'], ' %')} | {_fmt_minmax(pkt_stats['min'], pkt_stats['max'], ' %')} | < {PACKET_LOSS_TARGET_PCT:.1f} % |",
        f"| 5 | AI Model Test Accuracy (%) | {ai.get('test_samples', 0)} | {_fmt_mean(ai.get('accuracy_pct'), ' %')} | N/A (single split) | >= {AI_ACC_TARGET_PCT:.1f} % |",
        f"| 6 | AI Single-Sample Inference Latency (ms) | {ai_inf.get('trials', 0)} | {_fmt_mean(ai_inf.get('mean_ms'), ' ms')} | {_fmt_minmax(ai_inf.get('min_ms'), ai_inf.get('max_ms'), ' ms')} | < {AI_INF_TARGET_MS:.0f} ms |",
        "",
    ]
    return "\n".join(lines)


def run_benchmark(
    db_path: Path,
    metrics_path: Path,
    out_dir: Path,
    include_mock: bool = False,
) -> dict[str, Any]:
    telem_rows, cmd_rows = load_benchmark_data(db_path, include_mock=include_mock)

    e2e_latencies = [
        float(r["e2e_latency_ms"])
        for r in telem_rows
        if r.get("e2e_latency_ms") is not None
    ]
    rpc_latencies = [
        float(r["latency_ms"])
        for r in cmd_rows
        if r.get("source") == "coreiot_rpc" and r.get("latency_ms") is not None
    ]
    local_latencies = [
        float(r["latency_ms"])
        for r in cmd_rows
        if r.get("source") == "local_web" and r.get("latency_ms") is not None
    ]
    seqs = [int(r["seq"]) for r in telem_rows if r.get("seq") is not None]

    telem_stats = compute_stats(e2e_latencies)
    rpc_stats = compute_stats(rpc_latencies)
    local_stats = compute_stats(local_latencies)
    pkt_loss = compute_packet_loss(seqs)

    by_label: dict[str, int] = {}
    for r in telem_rows:
        lbl = str(r.get("ai_label") or "Unknown")
        by_label[lbl] = by_label.get(lbl, 0) + 1

    ai_section: dict[str, Any] = {
        "metrics_loaded": False,
        "accuracy_pct": None,
        "f1_macro": None,
        "test_samples": 0,
        "model_size_kb": None,
        "inference_latency_ms": None,
    }
    if metrics_path.is_file():
        mdata = json.loads(metrics_path.read_text(encoding="utf-8"))
        ai_section = {
            "metrics_loaded": True,
            "accuracy_pct": mdata.get("metrics", {}).get("accuracy_pct"),
            "f1_macro": mdata.get("metrics", {}).get("f1_macro"),
            "test_samples": mdata.get("dataset_summary", {}).get("test_samples", 0),
            "model_size_kb": mdata.get("model_size_kb"),
            "inference_latency_ms": mdata.get("inference_latency"),
        }

    out_dir.mkdir(parents=True, exist_ok=True)
    chart_telem = out_dir / "bench_telemetry_latency.png"
    chart_ctrl = out_dir / "bench_control_latency.png"
    chart_ts = out_dir / "bench_microclimate_timeseries.png"

    plot_telemetry_latency(e2e_latencies, telem_stats, chart_telem)
    plot_control_latency(rpc_stats, local_stats, chart_ctrl)
    plot_microclimate_timeseries(telem_rows, chart_ts)

    summary: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "db_path": to_repo_relative_str(db_path),
        "metrics_path": to_repo_relative_str(metrics_path),
        "include_mock": bool(include_mock),
        "sample_counts": {
            "telemetry_total": len(telem_rows),
            "by_label": by_label,
            "commands_done_total": len(cmd_rows),
        },
        "telemetry_e2e_latency_ms": telem_stats,
        "coreiot_rpc_latency_ms": rpc_stats,
        "local_web_control_latency_ms": local_stats,
        "serial_packet_loss": pkt_loss,
        "ai_model": ai_section,
        "charts": [to_repo_relative_str(chart_telem), to_repo_relative_str(chart_ctrl), to_repo_relative_str(chart_ts)],
    }

    summary_json_path = out_dir / "benchmark_summary.json"
    summary_md_path = out_dir / "benchmark_summary.md"
    summary_json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    summary_md_path.write_text(build_table_4_1_markdown(summary), encoding="utf-8")
    return summary


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compute Chapter 4 benchmark statistics and export 300 DPI plots."
    )
    parser.add_argument(
        "--db",
        type=str,
        default=str(DEFAULT_DB_PATH),
        help="Path to SQLite WAL database (default: gateway/data/iot_local.db).",
    )
    parser.add_argument(
        "--metrics",
        type=str,
        default=str(DEFAULT_METRICS_PATH),
        help="Path to AI metrics_report.json (default: ai/models/metrics_report.json).",
    )
    parser.add_argument(
        "--out-dir",
        type=str,
        default=str(DEFAULT_OUT_DIR),
        help="Output directory for summaries and 300 DPI charts (default: docs/charts).",
    )
    parser.add_argument(
        "--include-mock",
        action="store_true",
        help="Include MOCK_MODE telemetry rows (for dry-run testing only).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    db_path = resolve_db_path(args.db)
    metrics_path = resolve_repo_path(args.metrics)
    out_dir = resolve_repo_path(args.out_dir)

    summary = run_benchmark(
        db_path=db_path,
        metrics_path=metrics_path,
        out_dir=out_dir,
        include_mock=args.include_mock,
    )

    print("=================================================================")
    print(" Chapter 4 Benchmark Summary Generated                           ")
    print("=================================================================")
    print(f"Telemetry rows : {summary['sample_counts']['telemetry_total']} "
          f"(include_mock={summary['include_mock']})")
    print(f"E2E Latency    : {summary['telemetry_e2e_latency_ms']}")
    print(f"CoreIOT RPC    : {summary['coreiot_rpc_latency_ms']}")
    print(f"Local Web Ctrl : {summary['local_web_control_latency_ms']}")
    print(f"Packet Loss    : {summary['serial_packet_loss']['loss_rate_pct']}% "
          f"(lost={summary['serial_packet_loss']['lost_packets']}/"
          f"{summary['serial_packet_loss']['expected_packets']})")
    print(f"Outputs        : {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
