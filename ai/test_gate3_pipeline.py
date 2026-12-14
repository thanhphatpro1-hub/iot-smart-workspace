"""End-to-end dry-run verification suite for Gate 3A (AI + Benchmark pipeline).

Data Integrity Guarantee:
- Runs 100% inside tempfile.TemporaryDirectory().
- NEVER writes synthetic datasets, models, or charts into real repo directories
  (ai/data/, ai/models/, docs/charts/).
"""

from __future__ import annotations

import csv
import json
import py_compile
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ai.collect_data import (
    CSV_COLUMNS,
    collect_phase_live,
    compute_phase_records,
    load_existing_counts,
)
from gateway.ai_engine import AIEngine
from gateway.db import enqueue_command, init_db, insert_telemetry


def _seed_synthetic_db(db_path: Path) -> None:
    """Populate temporary SQLite WAL DB with realistic non-MOCK + MOCK telemetry and commands."""
    init_db(db_path)
    rng = random.Random(2026)
    base_ts = int(time.time() * 1000) - 400_000

    # Inject 5 MOCK rows first (to verify default rejection when --allow-mock is off)
    for i in range(1, 6):
        insert_telemetry(
            db_path=db_path,
            ts_ms=base_ts + i * 1000,
            seq=i,
            temperature=28.5,
            humidity=64.0,
            led_state=0,
            ai_label="Normal",
            ai_confidence=0.95,
            device_ip="127.0.0.1 (MOCK)",
            e2e_latency_ms=190.0,
        )

    # Phase data: 60 Normal, 60 Warning, 60 Anomaly from simulated real LAN node IP
    # Also simulate 1 MCU reset (seq restarts at 1) + 1 intentionally dropped packet (seq skips 100)
    real_ip = "192.168.43.101"
    ts_cursor = base_ts + 10_000
    seq = 0

    def _emit_phase(n: int, label: str, t_lo: float, t_hi: float, h_lo: float, h_hi: float, reset_at: int | None = None, skip_seq: int | None = None) -> None:
        nonlocal ts_cursor, seq
        t_cur = (t_lo + t_hi) / 2.0
        h_cur = (h_lo + h_hi) / 2.0
        for idx in range(n):
            if reset_at is not None and idx == reset_at:
                seq = 0  # Simulated MCU reboot
            seq += 1
            if skip_seq is not None and seq == skip_seq:
                seq += 1  # Simulated 1 dropped Serial packet
            ts_cursor += 2000
            t_cur = min(t_hi, max(t_lo, t_cur + rng.uniform(-0.18, 0.18)))
            h_cur = min(h_hi, max(h_lo, h_cur + rng.uniform(-0.45, 0.45)))
            insert_telemetry(
                db_path=db_path,
                ts_ms=ts_cursor,
                seq=seq,
                temperature=round(t_cur, 2),
                humidity=round(h_cur, 2),
                led_state=1 if label == "Anomaly" else 0,
                ai_label=label,
                ai_confidence=round(rng.uniform(0.88, 0.99), 4),
                device_ip=real_ip,
                e2e_latency_ms=round(rng.uniform(145.0, 240.0), 3),
            )

    _emit_phase(60, "Normal", 27.6, 29.4, 60.0, 66.5)
    _emit_phase(60, "Warning", 32.0, 33.8, 72.5, 76.5, reset_at=0)  # Session 2 starts at seq=1
    _emit_phase(60, "Anomaly", 35.6, 37.8, 82.0, 88.0, skip_seq=75)  # 1 lost packet in Session 2

    # Inject bidirectional command_queue DONE records during real session
    for i in range(6):
        enqueue_command(
            db_path=db_path,
            ts_ms=base_ts + 40_000 + i * 5000,
            source="coreiot_rpc",
            method="setLed",
            value=i % 2,
            status="DONE",
            rpc_req_id=100 + i,
            latency_ms=round(rng.uniform(12.0, 28.0), 3),
        )
    for i in range(4):
        enqueue_command(
            db_path=db_path,
            ts_ms=base_ts + 80_000 + i * 5000,
            source="local_web",
            method="setLed",
            value=i % 2,
            status="DONE",
            rpc_req_id=None,
            latency_ms=round(rng.uniform(6.0, 16.0), 3),
        )


def main() -> int:
    passed = 0
    failed = 0

    with tempfile.TemporaryDirectory(prefix="gate3a_dryrun_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        tmp_db = tmp_dir / "iot_dryrun.db"
        tmp_csv = tmp_dir / "dataset_dryrun.csv"
        tmp_model = tmp_dir / "anomaly_rf.joblib"
        tmp_metrics = tmp_dir / "metrics_report.json"
        tmp_charts = tmp_dir / "charts"

        # ------------------------------------------------------------------
        # Test 1: Syntax validation (py_compile) across new AI & benchmark files
        # ------------------------------------------------------------------
        try:
            targets = [
                ROOT_DIR / "ai" / "__init__.py",
                ROOT_DIR / "ai" / "collect_data.py",
                ROOT_DIR / "ai" / "train_model.py",
                ROOT_DIR / "ai" / "test_gate3_pipeline.py",
                ROOT_DIR / "gateway" / "benchmark.py",
            ]
            for fpath in targets:
                py_compile.compile(str(fpath), doraise=True)
            print(f"[PASS] 1. Syntax (py_compile): {len(targets)}/{len(targets)} files compiled cleanly")
            passed += 1
        except Exception as exc:
            print(f"[FAIL] 1. Syntax (py_compile): {exc}")
            failed += 1

        # ------------------------------------------------------------------
        # Test 2: Collector mock guard, phase delta reset, CSV write & resume
        # ------------------------------------------------------------------
        try:
            _seed_synthetic_db(tmp_db)

            # Verify MOCK rejection vs allow_mock
            sample_mix = [
                {"ts_ms": 1, "temperature": 28.0, "humidity": 63.0, "device_ip": "127.0.0.1 (MOCK)"},
                {"ts_ms": 2, "temperature": 28.4, "humidity": 64.0, "device_ip": "192.168.43.101"},
                {"ts_ms": 3, "temperature": 28.9, "humidity": 64.5, "device_ip": "192.168.43.101"},
            ]
            rec_real, rej_cnt = compute_phase_records(sample_mix, "Normal", allow_mock=False)
            assert rej_cnt == 1 and len(rec_real) == 2
            assert rec_real[0]["delta_temp"] == 0.0 and rec_real[0]["delta_hum"] == 0.0
            assert rec_real[1]["delta_temp"] == 0.5 and rec_real[1]["delta_hum"] == 0.5

            rec_all, rej_allow = compute_phase_records(sample_mix, "Normal", allow_mock=True)
            assert rej_allow == 0 and len(rec_all) == 3

            # Collect 3 phases (60 rows each) directly from temp SQLite WAL via collect_phase_live
            # IDs 1..5 are MOCK, 6..65 Normal, 66..125 Warning, 126..185 Anomaly
            s1, rej1 = collect_phase_live(
                db_path=tmp_db,
                output_csv=tmp_csv,
                label="Normal",
                target_total=60,
                already_collected=0,
                allow_mock=False,
                poll_interval=0.01,
                start_after_id=0,
                max_wait_sec=5.0,
            )
            assert s1 == 60 and rej1 == 5, f"Expected s1=60, rej1=5; got s1={s1}, rej1={rej1}"

            s2, rej2 = collect_phase_live(
                db_path=tmp_db,
                output_csv=tmp_csv,
                label="Warning",
                target_total=60,
                already_collected=0,
                allow_mock=False,
                poll_interval=0.01,
                start_after_id=65,
                max_wait_sec=5.0,
            )
            assert s2 == 60 and rej2 == 0

            s3, rej3 = collect_phase_live(
                db_path=tmp_db,
                output_csv=tmp_csv,
                label="Anomaly",
                target_total=60,
                already_collected=0,
                allow_mock=False,
                poll_interval=0.01,
                start_after_id=125,
                max_wait_sec=5.0,
            )
            assert s3 == 60 and rej3 == 0

            counts = load_existing_counts(tmp_csv)
            assert counts["Normal"] == 60 and counts["Warning"] == 60 and counts["Anomaly"] == 60

            # Verify header & delta reset at row 0, 60, 120
            with tmp_csv.open("r", encoding="utf-8", newline="") as fh:
                reader = csv.DictReader(fh)
                assert reader.fieldnames == CSV_COLUMNS
                all_rows = list(reader)
            assert len(all_rows) == 180
            for phase_start in (0, 60, 120):
                assert float(all_rows[phase_start]["delta_temp"]) == 0.0
                assert float(all_rows[phase_start]["delta_hum"]) == 0.0

            print(
                "[PASS] 2. Collector (ai/collect_data.py): 180 real rows collected (60/class), "
                "5 MOCK rows rejected, phase-start deltas=0.0, resume counts verified"
            )
            passed += 1
        except Exception as exc:
            print(f"[FAIL] 2. Collector (ai/collect_data.py): {exc}")
            failed += 1

        # ------------------------------------------------------------------
        # Test 3: Trainer (ai/train_model.py) -> model + metrics + 3 PNGs
        # ------------------------------------------------------------------
        try:
            proc_train = subprocess.run(
                [
                    sys.executable,
                    str(ROOT_DIR / "ai" / "train_model.py"),
                    "--input",
                    str(tmp_csv),
                    "--model-out",
                    str(tmp_model),
                    "--metrics-out",
                    str(tmp_metrics),
                    "--charts-dir",
                    str(tmp_charts),
                    "--latency-trials",
                    "1000",
                ],
                cwd=str(ROOT_DIR),
                capture_output=True,
                text=True,
                timeout=60,
            )
            assert proc_train.returncode == 0, (
                f"train_model.py failed (exit={proc_train.returncode}):\n"
                f"{proc_train.stdout}\n{proc_train.stderr}"
            )
            assert tmp_model.is_file() and tmp_model.stat().st_size > 0
            assert tmp_metrics.is_file()
            mdata = json.loads(tmp_metrics.read_text(encoding="utf-8"))
            assert mdata["metrics"]["accuracy_pct"] >= 90.0
            assert len(mdata["metrics"]["confusion_matrix"]) == 3
            assert set(mdata["feature_importances"].keys()) == {
                "temperature",
                "humidity",
                "delta_temp",
                "delta_hum",
            }
            assert mdata["inference_latency"]["trials"] == 1000
            assert mdata["inference_latency"]["mean_ms"] >= 0.0

            ai_pngs = [
                tmp_charts / "ai_confusion_matrix.png",
                tmp_charts / "ai_feature_importance.png",
                tmp_charts / "ai_dataset_distribution.png",
            ]
            for png in ai_pngs:
                assert png.is_file() and png.stat().st_size > 0, f"Missing/empty PNG: {png.name}"

            print(
                f"[PASS] 3. Trainer (ai/train_model.py): acc={mdata['metrics']['accuracy_pct']:.2f}%, "
                f"model={mdata['model_size_kb']}KB, inf_mean={mdata['inference_latency']['mean_ms']:.4f}ms "
                f"(n=1000), 3/3 PNG charts generated"
            )
            passed += 1
        except Exception as exc:
            print(f"[FAIL] 3. Trainer (ai/train_model.py): {exc}")
            failed += 1

        # ------------------------------------------------------------------
        # Test 4: Real AIEngine Integration (gateway/ai_engine.py)
        # ------------------------------------------------------------------
        try:
            engine = AIEngine(model_path=tmp_model)
            assert engine.engine_mode == "rf_model", f"Expected rf_model, got {engine.engine_mode}"

            test_cases = [
                ("Normal", 28.5, 63.5),
                ("Warning", 32.9, 74.5),
                ("Anomaly", 36.7, 85.0),
            ]
            preds_summary = []
            for expected_lbl, temp, hum in test_cases:
                engine.reset_state()
                res = engine.predict(temp, hum)
                assert res.engine_mode == "rf_model"
                assert res.label == expected_lbl, (
                    f"Expected {expected_lbl} for ({temp}, {hum}), got {res.label}"
                )
                assert 0.0 <= res.confidence <= 1.0
                assert res.inference_ms >= 0.0
                preds_summary.append(f"{res.label}({res.confidence:.2f}, {res.inference_ms:.2f}ms)")

            print(
                f"[PASS] 4. AIEngine Integration (rf_model): {', '.join(preds_summary)}"
            )
            passed += 1
        except Exception as exc:
            print(f"[FAIL] 4. AIEngine Integration (rf_model): {exc}")
            failed += 1

        # ------------------------------------------------------------------
        # Test 5: Benchmark (gateway/benchmark.py) -> summary + 3 PNGs
        # ------------------------------------------------------------------
        try:
            proc_bench = subprocess.run(
                [
                    sys.executable,
                    str(ROOT_DIR / "gateway" / "benchmark.py"),
                    "--db",
                    str(tmp_db),
                    "--metrics",
                    str(tmp_metrics),
                    "--out-dir",
                    str(tmp_charts),
                ],
                cwd=str(ROOT_DIR),
                capture_output=True,
                text=True,
                timeout=60,
            )
            assert proc_bench.returncode == 0, (
                f"benchmark.py failed (exit={proc_bench.returncode}):\n"
                f"{proc_bench.stdout}\n{proc_bench.stderr}"
            )

            sum_json = tmp_charts / "benchmark_summary.json"
            sum_md = tmp_charts / "benchmark_summary.md"
            assert sum_json.is_file() and sum_md.is_file()

            bdata = json.loads(sum_json.read_text(encoding="utf-8"))
            assert bdata["include_mock"] is False
            assert bdata["sample_counts"]["telemetry_total"] == 180
            assert bdata["coreiot_rpc_latency_ms"]["trials"] == 6
            assert bdata["local_web_control_latency_ms"]["trials"] == 4
            assert bdata["serial_packet_loss"]["sessions"] == 2
            assert bdata["serial_packet_loss"]["lost_packets"] == 1
            assert bdata["ai_model"]["metrics_loaded"] is True

            md_text = sum_md.read_text(encoding="utf-8")
            assert "| No. | Metric | No. of trials | Mean | Min / Max | Target |" in md_text

            bench_pngs = [
                tmp_charts / "bench_telemetry_latency.png",
                tmp_charts / "bench_control_latency.png",
                tmp_charts / "bench_microclimate_timeseries.png",
            ]
            for png in bench_pngs:
                assert png.is_file() and png.stat().st_size > 0, f"Missing/empty PNG: {png.name}"

            print(
                f"[PASS] 5. Benchmark (gateway/benchmark.py): telemetry={bdata['sample_counts']['telemetry_total']} "
                f"(MOCK excluded), rpc={bdata['coreiot_rpc_latency_ms']['trials']}, "
                f"local={bdata['local_web_control_latency_ms']['trials']}, "
                f"loss={bdata['serial_packet_loss']['lost_packets']}/{bdata['serial_packet_loss']['expected_packets']} "
                f"({bdata['serial_packet_loss']['sessions']} sessions), 3/3 PNGs + Table 4.1 MD generated"
            )
            passed += 1
        except Exception as exc:
            print(f"[FAIL] 5. Benchmark (gateway/benchmark.py): {exc}")
            failed += 1

    # ------------------------------------------------------------------
    # Test 6: Data Integrity Check — real repo folders must remain spotless
    # ------------------------------------------------------------------
    try:
        protected_dirs = [
            ROOT_DIR / "ai" / "data",
            ROOT_DIR / "ai" / "models",
            ROOT_DIR / "docs" / "charts",
        ]
        for d in protected_dirs:
            entries = sorted(p.name for p in d.iterdir())
            assert entries == [".gitkeep"], (
                f"Data Integrity violation in {d}: expected only ['.gitkeep'], found {entries}"
            )
        print(
            "[PASS] 6. Data Integrity Check: ai/data/, ai/models/, docs/charts/ "
            "contain ONLY .gitkeep (0 synthetic artifacts leaked)"
        )
        passed += 1
    except Exception as exc:
        print(f"[FAIL] 6. Data Integrity Check: {exc}")
        failed += 1

    total = passed + failed
    print(f"\nSUMMARY: {passed}/{total} PASSED, {failed} FAILED")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
