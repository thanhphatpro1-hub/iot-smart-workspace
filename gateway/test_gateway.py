"""Automated verification suite for the PC Gateway, SQLite WAL, and RPC handlers.

Uses an isolated temporary SQLite database (gateway/data/test_gateway.db)
and cleans it up automatically after execution.
"""

from __future__ import annotations

import ast
import gc
import json
import py_compile
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from gateway.db import (
    enqueue_command,
    fetch_pending_commands,
    get_recent_events,
    get_recent_telemetry,
    init_db,
    insert_event,
    insert_telemetry,
)
from gateway.gateway_service import (
    GatewayService,
    TOPIC_CONNECT,
    TOPIC_RPC,
    TOPIC_TELEMETRY,
    build_mqtt_connect_payload,
    build_mqtt_rpc_get_led_response,
    build_mqtt_rpc_response,
    build_mqtt_telemetry_payload,
    build_serial_tx_command,
    parse_mqtt_rpc_request,
    parse_serial_ack_line,
    parse_serial_rx_line,
)

TEST_DB_PATH = ROOT_DIR / "gateway" / "data" / "test_gateway.db"


def cleanup_test_db() -> None:
    """Remove temporary test SQLite DB and its WAL/SHM sidecar files."""
    gc.collect()
    for suffix in ("", "-wal", "-shm"):
        target = Path(f"{TEST_DB_PATH}{suffix}")
        if target.exists():
            for _ in range(5):
                try:
                    target.unlink()
                    break
                except PermissionError:
                    time.sleep(0.1)


def get_table_columns(db_path: Path, table_name: str) -> list[tuple[str, str]]:
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(f"PRAGMA table_info({table_name});").fetchall()
        return [(str(r[1]), str(r[2]).upper()) for r in rows]
    finally:
        conn.close()


def test_1_sqlite_wal_and_schema() -> str:
    cleanup_test_db()
    journal_mode = init_db(TEST_DB_PATH)
    assert journal_mode == "wal", f"Expected journal_mode='wal', got '{journal_mode}'"

    expected_schemas = {
        "telemetry": [
            ("id", "INTEGER"),
            ("ts_ms", "INTEGER"),
            ("seq", "INTEGER"),
            ("temperature", "REAL"),
            ("humidity", "REAL"),
            ("led_state", "INTEGER"),
            ("ai_label", "TEXT"),
            ("ai_confidence", "REAL"),
            ("device_ip", "TEXT"),
            ("e2e_latency_ms", "REAL"),
        ],
        "events": [
            ("id", "INTEGER"),
            ("ts_ms", "INTEGER"),
            ("event_type", "TEXT"),
            ("severity", "TEXT"),
            ("temperature", "REAL"),
            ("humidity", "REAL"),
            ("ai_label", "TEXT"),
            ("message", "TEXT"),
        ],
        "command_queue": [
            ("id", "INTEGER"),
            ("ts_ms", "INTEGER"),
            ("source", "TEXT"),
            ("method", "TEXT"),
            ("value", "INTEGER"),
            ("status", "TEXT"),
            ("rpc_req_id", "INTEGER"),
            ("latency_ms", "REAL"),
        ],
    }

    for table, expected_cols in expected_schemas.items():
        actual_cols = get_table_columns(TEST_DB_PATH, table)
        assert actual_cols == expected_cols, (
            f"Schema mismatch in '{table}': expected {expected_cols}, got {actual_cols}"
        )

    return "journal_mode=wal; 3/3 tables (telemetry, events, command_queue) match expected schema 100%"


def test_2_json_contracts() -> str:
    # 1. Serial RX
    rx_raw = json.dumps(
        {
            "seq": 1,
            "temp": 28.5,
            "hum": 65.2,
            "led": 0,
            "ip": "192.168.1.50",
            "ts_ms": 123456,
        }
    )
    rx = parse_serial_rx_line(rx_raw)
    assert rx is not None
    assert set(rx.keys()) == {"seq", "temp", "hum", "led", "ip", "ts_ms"}

    # 2. Serial TX
    tx = build_serial_tx_command("setLed", 1, 101)
    assert tx == {"cmd": "setLed", "value": 1, "req_id": 101}

    # 3. Serial ACK
    ack = parse_serial_ack_line('{"ack_id": 101, "led": 1}')
    assert ack == {"ack_id": 101, "led": 1}

    # 4. MQTT Connect
    assert TOPIC_CONNECT == "v1/gateway/connect"
    conn_payload = build_mqtt_connect_payload("YoloUNO-Node-01")
    assert conn_payload == {"device": "YoloUNO-Node-01"}

    # 5. MQTT Telemetry
    assert TOPIC_TELEMETRY == "v1/gateway/telemetry"
    telem_payload = build_mqtt_telemetry_payload(
        device_name="YoloUNO-Node-01",
        ts_ms=1734100000000,
        temperature=28.5,
        humidity=65.2,
        led_state=0,
        ai_label="Normal",
        ai_confidence=0.96,
        device_ip="192.168.1.50",
    )
    assert list(telem_payload.keys()) == ["YoloUNO-Node-01"]
    entry = telem_payload["YoloUNO-Node-01"][0]
    assert set(entry.keys()) == {"ts", "values"}
    assert set(entry["values"].keys()) == {
        "temperature",
        "humidity",
        "led_state",
        "ai_label",
        "ai_confidence",
        "device_ip",
    }

    # 6. MQTT RPC Request
    assert TOPIC_RPC == "v1/gateway/rpc"
    rpc_in = {
        "device": "YoloUNO-Node-01",
        "data": {"id": 1, "method": "setLed", "params": True},
    }
    parsed_rpc = parse_mqtt_rpc_request(rpc_in, "YoloUNO-Node-01")
    assert parsed_rpc == {
        "device": "YoloUNO-Node-01",
        "id": 1,
        "method": "setLed",
        "value": 1,
    }

    # 7. MQTT RPC Response
    rpc_out = build_mqtt_rpc_response("YoloUNO-Node-01", 1, True, 1)
    assert rpc_out == {
        "device": "YoloUNO-Node-01",
        "id": 1,
        "data": {"success": True, "led_state": 1},
    }

    return "7/7 JSON contracts (Serial RX/TX/ACK + MQTT Connect/Telemetry/RPC In & Out) verified"


def test_3_wal_multithreaded_concurrency() -> str:
    cleanup_test_db()
    init_db(TEST_DB_PATH)

    errors: list[str] = []
    write_count = 60

    def writer_worker() -> None:
        try:
            for idx in range(1, write_count + 1):
                ts = int(time.time() * 1000)
                insert_telemetry(
                    TEST_DB_PATH,
                    ts_ms=ts,
                    seq=idx,
                    temperature=28.5 + (idx % 5) * 0.1,
                    humidity=64.0 + (idx % 5) * 0.2,
                    led_state=idx % 2,
                    ai_label="Normal",
                    ai_confidence=0.95,
                    device_ip="127.0.0.1 (TEST)",
                    e2e_latency_ms=1.2,
                )
                if idx % 10 == 0:
                    insert_event(
                        TEST_DB_PATH,
                        ts_ms=ts,
                        event_type="TEST_EVENT",
                        severity="WARNING",
                        temperature=33.0,
                        humidity=75.0,
                        ai_label="Warning",
                        message=f"Concurrent event {idx}",
                    )
                    enqueue_command(
                        TEST_DB_PATH,
                        ts_ms=ts,
                        source="local_web",
                        method="setLed",
                        value=1,
                        status="PENDING",
                    )
        except Exception as exc:
            errors.append(f"writer error: {exc!r}")

    def reader_worker() -> None:
        try:
            for _ in range(write_count):
                _ = get_recent_telemetry(TEST_DB_PATH, limit=25)
                _ = get_recent_events(TEST_DB_PATH, limit=25)
                _ = fetch_pending_commands(TEST_DB_PATH, limit=10)
        except Exception as exc:
            errors.append(f"reader error: {exc!r}")

    t_writer = threading.Thread(target=writer_worker)
    t_reader = threading.Thread(target=reader_worker)
    t_writer.start()
    t_reader.start()
    t_writer.join()
    t_reader.join()

    assert not errors, f"Concurrency errors occurred: {errors}"
    rows = get_recent_telemetry(TEST_DB_PATH, limit=200)
    assert len(rows) == write_count, f"Expected {write_count} rows, got {len(rows)}"
    return f"2 concurrent threads (60 writes + 60 read batches) completed with 0 lock errors"


def test_4_offline_mock_12_loops() -> str:
    cleanup_test_db()
    init_db(TEST_DB_PATH)

    injected_cmd_id = enqueue_command(
        db_path=TEST_DB_PATH,
        ts_ms=int(time.time() * 1000),
        source="local_web",
        method="setLed",
        value=1,
        status="PENDING",
    )

    cmd = [
        sys.executable,
        str(ROOT_DIR / "gateway" / "gateway_service.py"),
        "--offline-test",
        "12",
        "--db-path",
        str(TEST_DB_PATH),
    ]
    proc = subprocess.run(
        cmd,
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, (
        f"gateway_service.py failed (exit={proc.returncode}):\n"
        f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    )

    telemetry_rows = get_recent_telemetry(TEST_DB_PATH, limit=100)
    assert len(telemetry_rows) == 12, f"Expected 12 telemetry rows, got {len(telemetry_rows)}"
    assert any(int(r["led_state"]) == 1 for r in telemetry_rows), (
        "Expected LED state to turn ON (1) after injected command execution"
    )

    events = get_recent_events(TEST_DB_PATH, limit=100)
    warn_events = [e for e in events if e["ai_label"] == "Warning"]
    anom_events = [e for e in events if e["ai_label"] == "Anomaly"]
    assert len(warn_events) >= 1, f"Expected >=1 Warning event, got {len(warn_events)}"
    assert len(anom_events) >= 1, f"Expected >=1 Anomaly event, got {len(anom_events)}"

    conn = sqlite3.connect(str(TEST_DB_PATH))
    conn.row_factory = sqlite3.Row
    try:
        cmd_row = conn.execute(
            "SELECT id, status, latency_ms FROM command_queue WHERE id = ?;",
            (injected_cmd_id,),
        ).fetchone()
    finally:
        conn.close()

    assert cmd_row is not None, "Injected command row missing"
    assert cmd_row["status"] == "DONE", f"Expected status='DONE', got '{cmd_row['status']}'"
    assert cmd_row["latency_ms"] is not None and float(cmd_row["latency_ms"]) >= 0.0, (
        f"Expected latency_ms >= 0, got {cmd_row['latency_ms']}"
    )

    return (
        f"telemetry={len(telemetry_rows)}, events(Warning={len(warn_events)}, "
        f"Anomaly={len(anom_events)}), cmd#{injected_cmd_id}=DONE "
        f"(latency={float(cmd_row['latency_ms']):.2f}ms)"
    )


def test_5_py_compile_and_webapp_isolation() -> str:
    gateway_dir = ROOT_DIR / "gateway"
    py_files = sorted(gateway_dir.glob("*.py"))
    assert py_files, "No Python files found in gateway/"

    for py_file in py_files:
        py_compile.compile(str(py_file), doraise=True)

    # Verify gateway/web_app.py never imports serial or paho (anti-COM-conflict lock)
    webapp_tree = ast.parse((gateway_dir / "web_app.py").read_text(encoding="utf-8"))
    imported_roots: set[str] = set()
    for node in ast.walk(webapp_tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_roots.add(node.module.split(".")[0])

    forbidden = {"serial", "paho"} & imported_roots
    assert not forbidden, f"web_app.py must not import Serial/MQTT modules, found: {forbidden}"

    return (
        f"py_compile PASS ({len(py_files)} files: "
        f"{', '.join(p.name for p in py_files)}); web_app.py Serial/MQTT isolation PASS"
    )


def test_6_rpc_get_led_readonly() -> str:
    cleanup_test_db()
    init_db(TEST_DB_PATH)

    # 1. Pure parser & builder verification for getLed and alias getValue
    req_get_led = {
        "device": "YoloUNO-Node-01",
        "data": {"id": 10, "method": "getLed", "params": {}},
    }
    parsed_1 = parse_mqtt_rpc_request(req_get_led, "YoloUNO-Node-01")
    assert parsed_1 == {
        "device": "YoloUNO-Node-01",
        "id": 10,
        "method": "getLed",
        "value": None,
    }

    req_get_val = {
        "device": "YoloUNO-Node-01",
        "data": {"id": 11, "method": "getValue"},
    }
    parsed_2 = parse_mqtt_rpc_request(req_get_val, "YoloUNO-Node-01")
    assert parsed_2 == {
        "device": "YoloUNO-Node-01",
        "id": 11,
        "method": "getValue",
        "value": None,
    }

    resp_false = build_mqtt_rpc_get_led_response("YoloUNO-Node-01", 10, 0)
    assert resp_false == {"device": "YoloUNO-Node-01", "id": 10, "data": False}
    assert type(resp_false["data"]) is bool

    resp_true = build_mqtt_rpc_get_led_response("YoloUNO-Node-01", 11, 1)
    assert resp_true == {"device": "YoloUNO-Node-01", "id": 11, "data": True}
    assert type(resp_true["data"]) is bool

    # 2. GatewayService in-memory handler + mock MQTT publish + zero command_queue writes
    service = GatewayService(db_path=TEST_DB_PATH, offline_test=1)
    published: list[tuple[str, dict]] = []

    class _DummyInfo:
        rc = 0
        def is_published(self) -> bool:
            return True
        def wait_for_publish(self, timeout: float = 5.0) -> None:
            return None

    class _DummyMqtt:
        def publish(self, topic: str, payload: str, qos: int = 1) -> _DummyInfo:
            published.append((topic, json.loads(payload)))
            return _DummyInfo()

    service._mqtt_client = _DummyMqtt()  # type: ignore[assignment]
    service._mqtt_connected.set()

    # Initial LED state = 0 -> getLed must return data=False
    r0 = service.handle_rpc_payload(req_get_led, wait_ack=False)
    assert r0 == {"device": "YoloUNO-Node-01", "id": 10, "data": False}
    assert type(r0["data"]) is bool

    # Turn LED ON in mock transport -> getValue must return data=True
    ok, led_now, _ = service.transport.send_command("setLed", 1, 99)
    assert ok and led_now == 1
    r1 = service.handle_rpc_payload(req_get_val, wait_ack=False)
    assert r1 == {"device": "YoloUNO-Node-01", "id": 11, "data": True}
    assert type(r1["data"]) is bool

    # Confirm published directly to v1/gateway/rpc and NEVER enqueued into command_queue
    assert len(published) == 2
    assert published[0] == (TOPIC_RPC, {"device": "YoloUNO-Node-01", "id": 10, "data": False})
    assert published[1] == (TOPIC_RPC, {"device": "YoloUNO-Node-01", "id": 11, "data": True})
    assert fetch_pending_commands(TEST_DB_PATH) == []

    return "getLed & getValue return bool data (False -> True) on v1/gateway/rpc without touching command_queue"


def main() -> int:
    tests = [
        ("1. SQLite WAL & Schema Lock", test_1_sqlite_wal_and_schema),
        ("2. JSON Contracts (Serial + MQTT)", test_2_json_contracts),
        ("3. SQLite WAL Multi-Thread Concurrency", test_3_wal_multithreaded_concurrency),
        ("4. Offline Mock 12 Loops + Command Queue", test_4_offline_mock_12_loops),
        ("5. Syntax (py_compile) & WebApp Isolation", test_5_py_compile_and_webapp_isolation),
        ("6. CoreIOT Switch Read-Only RPC (getLed/getValue)", test_6_rpc_get_led_readonly),
    ]

    passed = 0
    failed = 0
    try:
        for name, fn in tests:
            try:
                detail = fn()
                print(f"[PASS] {name}: {detail}")
                passed += 1
            except Exception as exc:
                print(f"[FAIL] {name}: {exc}")
                failed += 1
    finally:
        cleanup_test_db()

    print(f"\nSUMMARY: {passed}/{len(tests)} PASSED, {failed} FAILED")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
