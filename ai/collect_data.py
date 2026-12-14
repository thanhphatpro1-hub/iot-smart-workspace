"""Guided real-sensor dataset collector (T09) — COM-conflict-free via SQLite WAL.

Reads fresh telemetry rows written by gateway/gateway_service.py into
gateway/data/iot_local.db while the gateway keeps exclusive ownership of the
USB Serial port.

CSV schema (UTF-8):
    ts_ms,temperature,humidity,delta_temp,delta_hum,label
"""

from __future__ import annotations

import argparse
import csv
import os
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from gateway.db import resolve_db_path

CSV_COLUMNS = ["ts_ms", "temperature", "humidity", "delta_temp", "delta_hum", "label"]
DEFAULT_OUTPUT_PATH = ROOT_DIR / "ai" / "data" / "dataset_real.csv"

PHASES: list[tuple[str, str]] = [
    (
        "Normal",
        "Phase 1/3 (Normal): Leave the DHT20 sensor undisturbed on your workspace desk.",
    ),
    (
        "Warning",
        "Phase 2/3 (Warning): Gently warm the DHT20 sensor (cup hand near sensor / mild heat).",
    ),
    (
        "Anomaly",
        "Phase 3/3 (Anomaly): Breathe warm, humid air directly onto the DHT20 sensor.",
    ),
]


def is_mock_device_ip(device_ip: str | None) -> bool:
    """Return True if a telemetry row originated from MOCK_MODE."""
    return "mock" in str(device_ip or "").lower()


def compute_phase_records(
    raw_rows: list[dict[str, Any]],
    label: str,
    allow_mock: bool = False,
) -> tuple[list[dict[str, Any]], int]:
    """Convert raw telemetry rows for one collection phase into labeled feature rows.

    Always resets delta_temp=0.0 and delta_hum=0.0 on the first accepted sample
    of the phase to avoid artificial inter-phase jumps.

    Returns (accepted_records, rejected_mock_count).
    """
    accepted: list[dict[str, Any]] = []
    rejected_mock = 0
    prev_temp: float | None = None
    prev_hum: float | None = None

    for row in raw_rows:
        if not allow_mock and is_mock_device_ip(row.get("device_ip")):
            rejected_mock += 1
            continue

        temp = round(float(row["temperature"]), 4)
        hum = round(float(row["humidity"]), 4)
        delta_temp = 0.0 if prev_temp is None else round(temp - prev_temp, 4)
        delta_hum = 0.0 if prev_hum is None else round(hum - prev_hum, 4)

        prev_temp = temp
        prev_hum = hum

        accepted.append(
            {
                "ts_ms": int(row["ts_ms"]),
                "temperature": temp,
                "humidity": hum,
                "delta_temp": delta_temp,
                "delta_hum": delta_hum,
                "label": str(label),
            }
        )

    return accepted, rejected_mock


def load_existing_counts(csv_path: Path) -> Counter[str]:
    """Count existing labeled rows in an output CSV to support resume/append."""
    counts: Counter[str] = Counter()
    if not csv_path.is_file():
        return counts
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            lbl = (row.get("label") or "").strip()
            if lbl:
                counts[lbl] += 1
    return counts


def ensure_csv_header(csv_path: Path) -> None:
    """Create parent directory and write UTF-8 CSV header if file does not exist or is empty."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    if not csv_path.is_file() or csv_path.stat().st_size == 0:
        with csv_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
            writer.writeheader()


def append_record(csv_path: Path, record: dict[str, Any]) -> None:
    """Append one labeled feature record to CSV immediately (crash/Ctrl+C safe)."""
    with csv_path.open("a", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        writer.writerow({k: record[k] for k in CSV_COLUMNS})


def _open_readonly_or_wal(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


def get_max_telemetry_id(db_path: Path) -> int:
    conn = _open_readonly_or_wal(db_path)
    try:
        row = conn.execute("SELECT COALESCE(MAX(id), 0) AS max_id FROM telemetry;").fetchone()
        return int(row["max_id"]) if row is not None else 0
    finally:
        conn.close()


def fetch_telemetry_after_id(db_path: Path, last_id: int) -> list[dict[str, Any]]:
    conn = _open_readonly_or_wal(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, ts_ms, temperature, humidity, device_ip
            FROM telemetry
            WHERE id > ?
            ORDER BY id ASC;
            """,
            (int(last_id),),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def collect_phase_live(
    db_path: Path,
    output_csv: Path,
    label: str,
    target_total: int,
    already_collected: int,
    allow_mock: bool = False,
    poll_interval: float = 0.4,
    start_after_id: int | None = None,
    max_wait_sec: float | None = None,
) -> tuple[int, int]:
    """Poll SQLite WAL for new telemetry rows until target_total is reached for this label.

    Returns (newly_saved_count, rejected_mock_count).
    """
    ensure_csv_header(output_csv)
    last_id = get_max_telemetry_id(db_path) if start_after_id is None else int(start_after_id)

    saved = 0
    rejected_mock = 0
    prev_temp: float | None = None
    prev_hum: float | None = None
    needed = max(0, int(target_total) - int(already_collected))
    warned_mock = False
    deadline = None if max_wait_sec is None else (time.monotonic() + float(max_wait_sec))

    while saved < needed:
        if deadline is not None and time.monotonic() >= deadline:
            break

        rows = fetch_telemetry_after_id(db_path, last_id)
        for row in rows:
            last_id = max(last_id, int(row["id"]))
            if not allow_mock and is_mock_device_ip(row.get("device_ip")):
                rejected_mock += 1
                if not warned_mock:
                    print(
                        f"[WARN] Rejected MOCK telemetry row (device_ip={row.get('device_ip')!r}). "
                        "Set MOCK_MODE=false in .env with real Yolo:UNO hardware, "
                        "or pass --allow-mock for dry-run testing.",
                        flush=True,
                    )
                    warned_mock = True
                continue

            temp = round(float(row["temperature"]), 4)
            hum = round(float(row["humidity"]), 4)
            delta_temp = 0.0 if prev_temp is None else round(temp - prev_temp, 4)
            delta_hum = 0.0 if prev_hum is None else round(hum - prev_hum, 4)

            prev_temp = temp
            prev_hum = hum

            rec = {
                "ts_ms": int(row["ts_ms"]),
                "temperature": temp,
                "humidity": hum,
                "delta_temp": delta_temp,
                "delta_hum": delta_hum,
                "label": label,
            }
            append_record(output_csv, rec)
            saved += 1
            current_total = already_collected + saved
            print(
                f"[{label} {current_total}/{target_total}] "
                f"T={temp:.2f}C H={hum:.2f}% dT={delta_temp:+.2f} dH={delta_hum:+.2f}",
                flush=True,
            )
            if saved >= needed:
                break

        if saved < needed:
            time.sleep(poll_interval)

    return saved, rejected_mock


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Guided DHT20 dataset collector reading SQLite WAL (no COM conflict)."
    )
    parser.add_argument(
        "--db",
        type=str,
        default=None,
        help="Path to SQLite WAL database (default: DB_PATH from .env or gateway/data/iot_local.db).",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=str(DEFAULT_OUTPUT_PATH),
        help="Output UTF-8 CSV file path (default: ai/data/dataset_real.csv).",
    )
    parser.add_argument(
        "--per-class",
        type=int,
        default=120,
        help="Target sample count per class (default: 120 -> 360 total samples).",
    )
    parser.add_argument(
        "--allow-mock",
        action="store_true",
        help="Allow collecting MOCK_MODE telemetry rows (for dry-run testing only).",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=0.4,
        help="SQLite polling interval in seconds (default: 0.4s).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    load_dotenv(ROOT_DIR / ".env")
    args = parse_args(argv)

    db_path = resolve_db_path(args.db or os.getenv("DB_PATH", "gateway/data/iot_local.db"))
    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = ROOT_DIR / output_path

    if not db_path.is_file():
        print(f"[ERROR] SQLite database not found: {db_path}")
        print("Please start run_gateway.bat (gateway/gateway_service.py) first.")
        return 1

    ensure_csv_header(output_path)
    counts = load_existing_counts(output_path)

    print("=================================================================")
    print(" Smart Workspace AI Dataset Collector (SQLite WAL - No COM Lock) ")
    print("=================================================================")
    print(f"Database      : {db_path}")
    print(f"Output CSV    : {output_path}")
    print(f"Per-class goal: {args.per_class} samples (Total target: {args.per_class * 3})")
    print(f"Allow MOCK    : {args.allow_mock}")
    print(
        f"Existing rows : Normal={counts['Normal']}, "
        f"Warning={counts['Warning']}, Anomaly={counts['Anomaly']}"
    )
    print("Keep run_gateway.bat running in another window while collecting.\n")

    try:
        for label, instruction in PHASES:
            existing = counts[label]
            if existing >= args.per_class:
                print(
                    f"[SKIP] {label}: already collected {existing}/{args.per_class} samples."
                )
                continue

            remaining = args.per_class - existing
            print("-" * 65)
            print(instruction)
            print(f"Samples needed for '{label}': {remaining} (resuming from {existing}).")
            input(f"Press ENTER when ready to start collecting '{label}'...")
            print(f"[INFO] Collecting '{label}' from new SQLite rows (Ctrl+C to pause safely)...")

            saved, rejected = collect_phase_live(
                db_path=db_path,
                output_csv=output_path,
                label=label,
                target_total=args.per_class,
                already_collected=existing,
                allow_mock=args.allow_mock,
                poll_interval=args.poll_interval,
            )
            counts[label] += saved
            print(
                f"[DONE] Phase '{label}' finished: +{saved} saved "
                f"(total={counts[label]}/{args.per_class}, rejected_mock={rejected}).\n"
            )
    except KeyboardInterrupt:
        print("\n[INFO] Collection paused by user. Progress has been flushed to CSV; re-run to resume.")

    final_counts = load_existing_counts(output_path)
    total_rows = sum(final_counts.values())
    print("=================================================================")
    print(
        f"Collection summary: Total={total_rows} | "
        f"Normal={final_counts['Normal']}, Warning={final_counts['Warning']}, "
        f"Anomaly={final_counts['Anomaly']}"
    )
    print(f"Saved dataset: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
