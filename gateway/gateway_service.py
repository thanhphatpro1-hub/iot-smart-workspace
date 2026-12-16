"""PC Gateway service (T08, T09, T15) with exclusive Serial/Mock I/O, CoreIOT MQTT, and SQLite WAL.

Two-process anti-COM-conflict architecture:
- gateway/gateway_service.py exclusively owns USB Serial (or Mock) and CoreIOT MQTT.
- gateway/web_app.py communicates solely via gateway/data/iot_local.db (SQLite WAL).
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import paho.mqtt.client as mqtt
import serial
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from gateway.ai_engine import AIEngine
from gateway.db import (
    enqueue_command,
    fetch_pending_commands,
    init_db,
    insert_event,
    insert_telemetry,
    mark_command_done,
    resolve_db_path,
)

# ThingsBoard / CoreIOT Gateway MQTT Topics
TOPIC_CONNECT = "v1/gateway/connect"
TOPIC_TELEMETRY = "v1/gateway/telemetry"
TOPIC_RPC = "v1/gateway/rpc"

# Locked Serial & MQTT key sets
SERIAL_RX_KEYS = ("seq", "temp", "hum", "led", "ip", "ts_ms")
SERIAL_TX_KEYS = ("cmd", "value", "req_id")
SERIAL_ACK_KEYS = ("ack_id", "led")
TELEMETRY_VALUE_KEYS = (
    "temperature",
    "humidity",
    "led_state",
    "ai_label",
    "ai_confidence",
    "device_ip",
)

EVENT_COOLDOWN_SEC = 10.0


def log(level: str, message: str) -> None:
    """Print ASCII/UTF-8 safe timestamped log message to stdout."""
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] [{level}] {message}", flush=True)


def now_ms() -> int:
    """Return current Unix epoch timestamp in milliseconds."""
    return int(time.time() * 1000)


# ---------------------------------------------------------------------------
# Serial & MQTT JSON Protocol Builders and Parsers
# ---------------------------------------------------------------------------

def build_serial_tx_command(cmd: str, value: int, req_id: int) -> dict[str, Any]:
    """Serial PC -> Yolo:UNO JSON contract: {"cmd": "setLed", "value": 1, "req_id": 101}."""
    return {
        "cmd": str(cmd),
        "value": 1 if int(value) else 0,
        "req_id": int(req_id),
    }


def parse_serial_rx_line(raw_line: str) -> dict[str, Any] | None:
    """Parse Serial Yolo:UNO -> PC telemetry JSON line."""
    try:
        data = json.loads(raw_line)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    if not all(k in data for k in SERIAL_RX_KEYS):
        return None
    try:
        return {
            "seq": int(data["seq"]),
            "temp": float(data["temp"]),
            "hum": float(data["hum"]),
            "led": 1 if int(data["led"]) else 0,
            "ip": str(data["ip"]),
            "ts_ms": int(data["ts_ms"]),
        }
    except (ValueError, TypeError):
        return None


def parse_serial_ack_line(raw_line: str) -> dict[str, Any] | None:
    """Parse Serial Yolo:UNO -> PC ACK JSON line: {"ack_id": 101, "led": 1}."""
    try:
        data = json.loads(raw_line)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    if not all(k in data for k in SERIAL_ACK_KEYS):
        return None
    try:
        return {
            "ack_id": int(data["ack_id"]),
            "led": 1 if int(data["led"]) else 0,
        }
    except (ValueError, TypeError):
        return None


def build_mqtt_connect_payload(device_name: str) -> dict[str, str]:
    """MQTT Connect payload for topic v1/gateway/connect."""
    return {"device": str(device_name)}


def build_mqtt_telemetry_payload(
    device_name: str,
    ts_ms: int,
    temperature: float,
    humidity: float,
    led_state: int,
    ai_label: str,
    ai_confidence: float,
    device_ip: str,
) -> dict[str, list[dict[str, Any]]]:
    """MQTT Telemetry payload for topic v1/gateway/telemetry."""
    return {
        str(device_name): [
            {
                "ts": int(ts_ms),
                "values": {
                    "temperature": round(float(temperature), 2),
                    "humidity": round(float(humidity), 2),
                    "led_state": 1 if int(led_state) else 0,
                    "ai_label": str(ai_label),
                    "ai_confidence": round(float(ai_confidence), 4),
                    "device_ip": str(device_ip),
                },
            }
        ]
    }


def _coerce_led_value(params: Any) -> int | None:
    """Convert CoreIOT RPC params (bool/int/str/dict) into LED state 0 or 1."""
    if isinstance(params, bool):
        return 1 if params else 0
    if isinstance(params, (int, float)):
        return 1 if int(params) != 0 else 0
    if isinstance(params, str):
        cleaned = params.strip().lower()
        if cleaned in ("1", "true", "on"):
            return 1
        if cleaned in ("0", "false", "off"):
            return 0
    if isinstance(params, dict) and "value" in params:
        return _coerce_led_value(params["value"])
    return None


READONLY_RPC_METHODS = ("getLed", "getValue")


def parse_mqtt_rpc_request(
    payload: dict[str, Any], expected_device: str
) -> dict[str, Any] | None:
    """Parse CoreIOT RPC request from topic v1/gateway/rpc.

    Supported methods:
        - setLed: {"device": "YoloUNO-Node-01", "data": {"id": 1, "method": "setLed", "params": true}}
        - getLed / getValue (read-only): {"device": "YoloUNO-Node-01", "data": {"id": 1, "method": "getLed", "params": {}}}
    """
    if not isinstance(payload, dict):
        return None
    if payload.get("device") != expected_device:
        return None
    data = payload.get("data")
    if not isinstance(data, dict):
        return None
    if "id" not in data or "method" not in data:
        return None

    try:
        req_id = int(data["id"])
    except (ValueError, TypeError):
        return None

    method = str(data["method"])
    if method in READONLY_RPC_METHODS:
        return {
            "device": expected_device,
            "id": req_id,
            "method": method,
            "value": None,
        }

    if method != "setLed":
        return None

    value = _coerce_led_value(data.get("params"))
    if value is None:
        return None

    return {
        "device": expected_device,
        "id": req_id,
        "method": method,
        "value": value,
    }


def build_mqtt_rpc_response(
    device_name: str, req_id: int, success: bool, led_state: int
) -> dict[str, Any]:
    """Build CoreIOT setLed RPC response for topic v1/gateway/rpc.

    Exact schema:
        {"device": "YoloUNO-Node-01", "id": 1, "data": {"success": true, "led_state": 1}}
    """
    return {
        "device": str(device_name),
        "id": int(req_id),
        "data": {
            "success": bool(success),
            "led_state": 1 if int(led_state) else 0,
        },
    }


def build_mqtt_rpc_get_led_response(
    device_name: str, req_id: int, led_state: int | bool
) -> dict[str, Any]:
    """Build CoreIOT read-only getLed/getValue RPC response for topic v1/gateway/rpc.

    Exact schema:
        {"device": "YoloUNO-Node-01", "id": 1, "data": true}
    """
    return {
        "device": str(device_name),
        "id": int(req_id),
        "data": bool(led_state),
    }


# ---------------------------------------------------------------------------
# Transports: Deterministic Mock Generator & Real USB Serial
# ---------------------------------------------------------------------------

class MockNodeTransport:
    """Deterministic scientific simulator matching the Yolo:UNO JSON Serial contract.

    Each 10-sample cycle emits:
      - Samples 0..5 (6 samples): Normal  (28.0-29.5 C / 62.0-67.0 %)
      - Samples 6..7 (2 samples): Warning (32.5-33.5 C / 73.0-76.0 %)
      - Samples 8..9 (2 samples): Anomaly (36.0-37.5 C / 83.0-86.0 %)
    """

    def __init__(self, seed: int = 42) -> None:
        self._rng = random.Random(seed)
        self._seq: int = 0
        self._led_state: int = 0
        self._start_perf = time.perf_counter()
        self.device_ip: str = "127.0.0.1 (MOCK)"

    @property
    def led_state(self) -> int:
        return self._led_state

    def read_telemetry(self) -> dict[str, Any]:
        slot = self._seq % 10
        self._seq += 1

        if slot < 6:
            temp = round(self._rng.uniform(28.0, 29.5), 2)
            hum = round(self._rng.uniform(62.0, 67.0), 2)
        elif slot < 8:
            temp = round(self._rng.uniform(32.5, 33.5), 2)
            hum = round(self._rng.uniform(73.0, 76.0), 2)
        else:
            temp = round(self._rng.uniform(36.0, 37.5), 2)
            hum = round(self._rng.uniform(83.0, 86.0), 2)

        uptime_ms = int((time.perf_counter() - self._start_perf) * 1000)
        return {
            "seq": self._seq,
            "temp": temp,
            "hum": hum,
            "led": self._led_state,
            "ip": self.device_ip,
            "ts_ms": uptime_ms,
        }

    def send_command(self, cmd: str, value: int, req_id: int) -> tuple[bool, int, float]:
        t0 = time.perf_counter()
        # Validate outbound Serial TX contract even in mock mode.
        _tx_payload = build_serial_tx_command(cmd, value, req_id)
        # Simulate realistic micro-controller serial turnaround latency (5-15 ms).
        time.sleep(self._rng.uniform(0.005, 0.015))
        if _tx_payload["cmd"] == "setLed":
            self._led_state = _tx_payload["value"]
            ack_raw = json.dumps({"ack_id": _tx_payload["req_id"], "led": self._led_state})
            ack = parse_serial_ack_line(ack_raw)
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            if ack is not None and ack["ack_id"] == req_id:
                return True, ack["led"], latency_ms
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        return False, self._led_state, latency_ms

    def close(self) -> None:
        return None


class SerialNodeTransport:
    """Exclusive USB Serial transport for Yolo:UNO (ESP32-S3) at 115200 baud."""

    def __init__(self, port: str, baudrate: int = 115200, timeout: float = 0.25) -> None:
        self.port = port
        self.baudrate = int(baudrate)
        self.timeout = float(timeout)
        self._ser: serial.Serial | None = None
        self._led_state: int = 0
        self._buffered_telemetry: list[dict[str, Any]] = []

    @property
    def led_state(self) -> int:
        return self._led_state

    def _ensure_open(self) -> bool:
        if self._ser is not None and self._ser.is_open:
            return True
        try:
            self._ser = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                timeout=self.timeout,
            )
            log("INFO", f"Opened USB Serial port {self.port} @ {self.baudrate} baud")
            return True
        except serial.SerialException as exc:
            log("WARN", f"Unable to open Serial port {self.port}: {exc}")
            self._ser = None
            return False

    def read_telemetry(self) -> dict[str, Any] | None:
        if self._buffered_telemetry:
            return self._buffered_telemetry.pop(0)

        if not self._ensure_open() or self._ser is None:
            return None

        try:
            raw_bytes = self._ser.readline()
        except serial.SerialException as exc:
            log("WARN", f"Serial read error on {self.port}: {exc}")
            self.close()
            return None

        if not raw_bytes:
            return None

        line = raw_bytes.decode("utf-8", errors="ignore").strip()
        if not line:
            return None

        parsed = parse_serial_rx_line(line)
        if parsed is not None:
            self._led_state = parsed["led"]
            return parsed

        # Ignore standalone ACK or debug lines gracefully.
        if parse_serial_ack_line(line) is None:
            log("WARN", f"Ignored malformed or non-JSON Serial line: {line[:120]}")
        return None

    def send_command(
        self, cmd: str, value: int, req_id: int, ack_timeout: float = 2.0
    ) -> tuple[bool, int, float]:
        t0 = time.perf_counter()
        if not self._ensure_open() or self._ser is None:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            return False, self._led_state, latency_ms

        payload = build_serial_tx_command(cmd, value, req_id)
        wire_line = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")

        try:
            self._ser.write(wire_line)
            self._ser.flush()
        except serial.SerialException as exc:
            log("WARN", f"Serial write error on {self.port}: {exc}")
            self.close()
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            return False, self._led_state, latency_ms

        deadline = time.perf_counter() + ack_timeout
        while time.perf_counter() < deadline:
            try:
                raw_bytes = self._ser.readline()
            except serial.SerialException as exc:
                log("WARN", f"Serial ACK wait error on {self.port}: {exc}")
                self.close()
                break

            if not raw_bytes:
                continue

            line = raw_bytes.decode("utf-8", errors="ignore").strip()
            if not line:
                continue

            ack = parse_serial_ack_line(line)
            if ack is not None and ack["ack_id"] == req_id:
                self._led_state = ack["led"]
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
                return True, self._led_state, latency_ms

            # Preserve any telemetry line arriving while awaiting ACK with its original receive timestamp.
            telem = parse_serial_rx_line(line)
            if telem is not None:
                telem["_rx_ts_ms"] = now_ms()
                self._buffered_telemetry.append(telem)

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        return False, self._led_state, latency_ms

    def close(self) -> None:
        if self._ser is not None:
            try:
                if self._ser.is_open:
                    self._ser.close()
            except serial.SerialException:
                pass
            self._ser = None


# ---------------------------------------------------------------------------
# Main PC Gateway Coordinator
# ---------------------------------------------------------------------------

class GatewayService:
    """Coordinates Serial/Mock ingestion, AI inference, SQLite WAL, and CoreIOT MQTT."""

    def __init__(
        self,
        db_path: str | Path,
        offline_test: int | None = None,
        sample_interval: float | None = None,
        max_samples: int = 0,
    ) -> None:
        self.db_path = resolve_db_path(db_path)
        self.offline_test = offline_test
        self.max_samples = max(0, int(max_samples))

        self.coreiot_host = os.getenv("COREIOT_HOST", "app.coreiot.io")
        self.coreiot_port = int(os.getenv("COREIOT_PORT", "1883"))
        self.coreiot_token = os.getenv("COREIOT_GATEWAY_TOKEN", "").strip()
        self.child_device = os.getenv("CHILD_DEVICE_NAME", "YoloUNO-Node-01").strip()
        self.serial_port = os.getenv("SERIAL_PORT", "COM3").strip()
        self.serial_baud = int(os.getenv("SERIAL_BAUD", "115200"))

        env_mock = os.getenv("MOCK_MODE", "true").strip().lower() in ("1", "true", "yes")
        self.mock_mode = True if offline_test is not None else env_mock

        self.temp_warn_threshold = float(os.getenv("TEMP_WARN_THRESHOLD", "32.0"))
        self.temp_alert_threshold = float(os.getenv("TEMP_ALERT_THRESHOLD", "35.0"))
        self.hum_alert_threshold = float(os.getenv("HUM_ALERT_THRESHOLD", "80.0"))

        if sample_interval is not None:
            self.sample_interval = float(sample_interval)
        else:
            self.sample_interval = 0.05 if offline_test is not None else 2.0

        self.ai_engine = AIEngine(
            temp_warn_threshold=self.temp_warn_threshold,
            temp_alert_threshold=self.temp_alert_threshold,
            hum_alert_threshold=self.hum_alert_threshold,
        )

        self.transport: MockNodeTransport | SerialNodeTransport = (
            MockNodeTransport()
            if self.mock_mode
            else SerialNodeTransport(self.serial_port, self.serial_baud)
        )

        self._mqtt_client: mqtt.Client | None = None
        self._mqtt_connected = threading.Event()
        self._connect_msg_info: mqtt.MQTTMessageInfo | None = None
        self._mqtt_connect_rc: int | None = None
        self._mqtt_published_count: int = 0
        self._label_counts: dict[str, int] = {"Normal": 0, "Warning": 0, "Anomaly": 0}
        self._local_req_counter: int = 100
        self._last_telemetry_snapshot: dict[str, Any] | None = None

        # Anti-spam event tracking
        self._last_event_label: str = "Normal"
        self._last_event_time: float = 0.0

    # ---- MQTT Callbacks (paho-mqtt v2 API) ----

    def _on_mqtt_connect(
        self,
        client: mqtt.Client,
        userdata: Any,
        flags: Any,
        reason_code: Any,
        properties: Any = None,
    ) -> None:
        rc_val = int(getattr(reason_code, "value", reason_code))
        self._mqtt_connect_rc = rc_val
        if rc_val == 0:
            log(
                "INFO",
                f"Connected to CoreIOT MQTT broker {self.coreiot_host}:{self.coreiot_port} "
                f"(rc={rc_val}, reason={reason_code})",
            )
            connect_payload = build_mqtt_connect_payload(self.child_device)
            self._connect_msg_info = client.publish(
                TOPIC_CONNECT, json.dumps(connect_payload), qos=1
            )
            log("INFO", f"Published {TOPIC_CONNECT}: {json.dumps(connect_payload)}")
            sub_res, _ = client.subscribe(TOPIC_RPC, qos=1)
            log("INFO", f"Subscribed to {TOPIC_RPC} (rc={sub_res})")
            self._mqtt_connected.set()
        else:
            log(
                "ERROR",
                f"CoreIOT MQTT connection failed (rc={rc_val}, reason={reason_code})",
            )

    def _on_mqtt_disconnect(
        self,
        client: mqtt.Client,
        userdata: Any,
        disconnect_flags: Any,
        reason_code: Any,
        properties: Any = None,
    ) -> None:
        self._mqtt_connected.clear()
        log("WARN", f"Disconnected from CoreIOT MQTT (reason_code={reason_code})")

    def handle_rpc_payload(
        self, payload: dict[str, Any], wait_ack: bool = False
    ) -> dict[str, Any] | None:
        """Handle a decoded CoreIOT RPC request from v1/gateway/rpc.

        - getLed / getValue: respond immediately with in-memory bool LED state (no command_queue).
        - setLed: enqueue into SQLite command_queue for exclusive Serial/Mock execution.
        """
        parsed_rpc = parse_mqtt_rpc_request(payload, self.child_device)
        if parsed_rpc is None:
            log("WARN", f"Ignored unsupported or non-matching RPC payload: {str(payload)[:160]}")
            return None

        method = str(parsed_rpc["method"])
        req_id = int(parsed_rpc["id"])

        if method in READONLY_RPC_METHODS:
            current_led_bool = bool(self.transport.led_state)
            rpc_resp = build_mqtt_rpc_get_led_response(
                device_name=self.child_device,
                req_id=req_id,
                led_state=current_led_bool,
            )
            sent = self._publish_rpc_response_mqtt(rpc_resp, wait_ack=wait_ack)
            log(
                "INFO",
                f"Received CoreIOT RPC {method} rpc_id={req_id} -> "
                f"responded data={current_led_bool} (mqtt={'OK' if sent else 'LOCAL'})",
            )
            return rpc_resp

        cmd_id = enqueue_command(
            db_path=self.db_path,
            ts_ms=now_ms(),
            source="coreiot_rpc",
            method=method,
            value=int(parsed_rpc["value"]),
            status="PENDING",
            rpc_req_id=req_id,
        )
        log(
            "INFO",
            f"Received CoreIOT RPC {method} rpc_id={req_id} value={parsed_rpc['value']} -> "
            f"queued command id={cmd_id}",
        )
        return None

    def _on_mqtt_message(
        self, client: mqtt.Client, userdata: Any, msg: mqtt.MQTTMessage
    ) -> None:
        if msg.topic != TOPIC_RPC:
            return
        try:
            raw_text = msg.payload.decode("utf-8", errors="ignore")
            payload = json.loads(raw_text)
        except ValueError:
            log("WARN", "Received malformed JSON on v1/gateway/rpc")
            return

        # Never wait_for_publish inside the Paho network callback thread (avoids deadlock).
        self.handle_rpc_payload(payload, wait_ack=False)

    def _start_mqtt(self) -> None:
        if self.offline_test is not None:
            log("INFO", "Offline test mode enabled: skipping CoreIOT MQTT connection")
            return

        if not self.coreiot_token or self.coreiot_token == "YOUR_GATEWAY_ACCESS_TOKEN_HERE":
            log(
                "WARN",
                "COREIOT_GATEWAY_TOKEN is placeholder/empty in .env; "
                "CoreIOT broker will reject authentication until real token is configured.",
            )

        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"Workspace-PC-Gateway-{os.getpid()}",
        )
        client.username_pw_set(username=self.coreiot_token, password="")
        client.on_connect = self._on_mqtt_connect
        client.on_disconnect = self._on_mqtt_disconnect
        client.on_message = self._on_mqtt_message
        client.reconnect_delay_set(min_delay=2, max_delay=30)

        self._mqtt_client = client
        try:
            client.connect_async(self.coreiot_host, self.coreiot_port, keepalive=60)
            client.loop_start()
        except Exception as exc:
            log("ERROR", f"Failed to start CoreIOT MQTT loop: {exc}")
            return

        log("INFO", f"Waiting for CoreIOT MQTT on_connect ({self.coreiot_host}:{self.coreiot_port})...")
        if self._mqtt_connected.wait(timeout=15.0):
            if self._connect_msg_info is not None:
                try:
                    self._connect_msg_info.wait_for_publish(timeout=5.0)
                    log("INFO", f"Confirmed QoS 1 PUBACK for {TOPIC_CONNECT}")
                except Exception as exc:
                    log("WARN", f"Timed out waiting for {TOPIC_CONNECT} PUBACK: {exc}")
        else:
            log(
                "WARN",
                f"CoreIOT MQTT connection not ready within 15s (last_rc={self._mqtt_connect_rc})",
            )

    def _publish_telemetry_mqtt(self, payload: dict[str, Any]) -> bool:
        if self._mqtt_client is None or not self._mqtt_connected.is_set():
            return False
        info = self._mqtt_client.publish(TOPIC_TELEMETRY, json.dumps(payload), qos=1)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            return False
        try:
            info.wait_for_publish(timeout=5.0)
            return bool(info.is_published())
        except Exception as exc:
            log("WARN", f"Telemetry MQTT PUBACK wait failed: {exc}")
            return False

    def _publish_rpc_response_mqtt(
        self, payload: dict[str, Any], wait_ack: bool = True
    ) -> bool:
        if self._mqtt_client is None or not self._mqtt_connected.is_set():
            return False
        info = self._mqtt_client.publish(TOPIC_RPC, json.dumps(payload), qos=1)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            return False
        if not wait_ack:
            return True
        try:
            info.wait_for_publish(timeout=5.0)
            return bool(info.is_published())
        except Exception:
            return False

    # ---- Event Detection (N06 Backend) ----

    def _maybe_record_event(
        self,
        ts_ms_val: int,
        temperature: float,
        humidity: float,
        ai_label: str,
        ai_confidence: float,
    ) -> bool:
        if self.ai_engine.engine_mode == "rf_model":
            # In trained RandomForest mode, follow ai_label strictly so static .env
            # fallback thresholds never override Normal predictions into false CRITICAL alerts.
            is_alert = ai_label in ("Warning", "Anomaly")
            if not is_alert:
                self._last_event_label = "Normal"
                return False
            effective_label = ai_label
        else:
            threshold_breach = (
                temperature >= self.temp_warn_threshold
                or humidity >= self.hum_alert_threshold
            )
            is_alert = ai_label in ("Warning", "Anomaly") or threshold_breach

            if not is_alert:
                self._last_event_label = "Normal"
                return False

            effective_label = ai_label if ai_label in ("Warning", "Anomaly") else (
                "Anomaly"
                if (
                    temperature >= self.temp_alert_threshold
                    or humidity >= self.hum_alert_threshold
                )
                else "Warning"
            )
        now_mono = time.monotonic()
        state_changed = effective_label != self._last_event_label
        cooldown_elapsed = (now_mono - self._last_event_time) >= EVENT_COOLDOWN_SEC

        if not (state_changed or cooldown_elapsed):
            return False

        severity = "CRITICAL" if effective_label == "Anomaly" else "WARNING"
        event_type = (
            "AI_ANOMALY_ALERT" if effective_label == "Anomaly" else "AI_WARNING_ALERT"
        )
        message = (
            f"{effective_label} microclimate detected "
            f"(T={temperature:.2f}C, H={humidity:.2f}%, conf={ai_confidence * 100:.1f}%, "
            f"engine={self.ai_engine.engine_mode})"
        )
        insert_event(
            db_path=self.db_path,
            ts_ms=ts_ms_val,
            event_type=event_type,
            severity=severity,
            temperature=temperature,
            humidity=humidity,
            ai_label=effective_label,
            message=message,
        )
        self._last_event_label = effective_label
        self._last_event_time = now_mono
        log("EVENT", f"[{severity}] {message}")
        return True

    # ---- Command Queue Execution (CoreIOT RPC + Local Streamlit) ----

    def process_pending_commands(self) -> int:
        """Execute all PENDING commands sequentially and synchronize CoreIOT."""
        pending = fetch_pending_commands(self.db_path)
        processed = 0

        for cmd in pending:
            cmd_id = int(cmd["id"])
            source = str(cmd["source"])
            method = str(cmd["method"])
            value = 1 if int(cmd["value"]) else 0
            rpc_req_id = cmd["rpc_req_id"]

            if rpc_req_id is not None:
                req_id = int(rpc_req_id)
            else:
                self._local_req_counter += 1
                req_id = self._local_req_counter

            success, resulting_led, latency_ms = self.transport.send_command(
                cmd=method, value=value, req_id=req_id
            )
            final_status = "DONE" if success else "FAILED"
            mark_command_done(
                db_path=self.db_path,
                command_id=cmd_id,
                latency_ms=latency_ms,
                status=final_status,
            )
            processed += 1

            log(
                "CMD",
                f"id={cmd_id} source={source} method={method} value={value} "
                f"status={final_status} led={resulting_led} latency={latency_ms:.2f}ms",
            )

            # Respond to CoreIOT RPC if command originated from CoreIOT.
            if source == "coreiot_rpc" and rpc_req_id is not None:
                rpc_resp = build_mqtt_rpc_response(
                    device_name=self.child_device,
                    req_id=int(rpc_req_id),
                    success=success,
                    led_state=resulting_led,
                )
                if self._publish_rpc_response_mqtt(rpc_resp):
                    log("INFO", f"Published RPC response: {json.dumps(rpc_resp)}")

            # Push immediate telemetry LED update to CoreIOT so Cloud & Local UI stay in sync.
            if success and self._last_telemetry_snapshot is not None:
                self._last_telemetry_snapshot["led_state"] = resulting_led
                snap = dict(self._last_telemetry_snapshot)
                sync_payload = build_mqtt_telemetry_payload(
                    device_name=self.child_device,
                    ts_ms=now_ms(),
                    temperature=snap["temperature"],
                    humidity=snap["humidity"],
                    led_state=resulting_led,
                    ai_label=snap["ai_label"],
                    ai_confidence=snap["ai_confidence"],
                    device_ip=snap["device_ip"],
                )
                self._publish_telemetry_mqtt(sync_payload)

        return processed

    # ---- Telemetry Ingestion Cycle ----

    def handle_sample(self, sample: dict[str, Any]) -> None:
        t0 = time.perf_counter()
        ts_epoch_ms = int(sample.get("_rx_ts_ms") or now_ms())
        temperature = float(sample["temp"])
        humidity = float(sample["hum"])
        led_state = 1 if int(sample["led"]) else 0
        seq = int(sample["seq"])
        device_ip = str(sample["ip"])

        pred = self.ai_engine.predict(temperature=temperature, humidity=humidity)

        mqtt_payload = build_mqtt_telemetry_payload(
            device_name=self.child_device,
            ts_ms=ts_epoch_ms,
            temperature=temperature,
            humidity=humidity,
            led_state=led_state,
            ai_label=pred.label,
            ai_confidence=pred.confidence,
            device_ip=device_ip,
        )
        mqtt_sent = self._publish_telemetry_mqtt(mqtt_payload)
        if mqtt_sent:
            self._mqtt_published_count += 1
        if pred.label in self._label_counts:
            self._label_counts[pred.label] += 1

        e2e_latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        insert_telemetry(
            db_path=self.db_path,
            ts_ms=ts_epoch_ms,
            seq=seq,
            temperature=temperature,
            humidity=humidity,
            led_state=led_state,
            ai_label=pred.label,
            ai_confidence=pred.confidence,
            device_ip=device_ip,
            e2e_latency_ms=e2e_latency_ms,
        )

        self._last_telemetry_snapshot = {
            "temperature": temperature,
            "humidity": humidity,
            "led_state": led_state,
            "ai_label": pred.label,
            "ai_confidence": pred.confidence,
            "device_ip": device_ip,
        }

        self._maybe_record_event(
            ts_ms_val=ts_epoch_ms,
            temperature=temperature,
            humidity=humidity,
            ai_label=pred.label,
            ai_confidence=pred.confidence,
        )

        log(
            "DATA",
            f"seq={seq} ts={ts_epoch_ms} (digits={len(str(ts_epoch_ms))}) "
            f"T={temperature:.2f}C H={humidity:.2f}% LED={led_state} "
            f"AI={pred.label}({pred.confidence:.2f}) mode={pred.engine_mode} "
            f"mqtt={'OK' if mqtt_sent else 'LOCAL'} e2e={e2e_latency_ms:.2f}ms",
        )

    def _sleep_with_command_polling(self, duration_sec: float) -> None:
        deadline = time.perf_counter() + max(0.0, duration_sec)
        while time.perf_counter() < deadline:
            self.process_pending_commands()
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                break
            time.sleep(min(0.05, remaining))

    def run(self) -> int:
        journal_mode = init_db(self.db_path)
        log(
            "INFO",
            f"Gateway starting | db={self.db_path} (journal_mode={journal_mode}) | "
            f"child={self.child_device} | mock={self.mock_mode} | "
            f"ai_engine={self.ai_engine.engine_mode}",
        )
        self._start_mqtt()

        target_samples: int | None = None
        if self.offline_test is not None:
            target_samples = self.offline_test
        elif self.max_samples > 0:
            target_samples = self.max_samples

        exit_code = 0
        iterations = 0
        try:
            if self.offline_test is None and self.max_samples > 0 and not self._mqtt_connected.is_set():
                log(
                    "ERROR",
                    f"Aborting --max-samples {self.max_samples} run: CoreIOT MQTT not connected "
                    f"(rc={self._mqtt_connect_rc})",
                )
                return 1

            while True:
                # Always service queued commands before ingesting next reading.
                self.process_pending_commands()

                if self.mock_mode:
                    sample = self.transport.read_telemetry()
                    if sample is not None:
                        self.handle_sample(sample)
                        iterations += 1
                    if target_samples is not None and iterations >= target_samples:
                        self.process_pending_commands()
                        mode_tag = "Offline test" if self.offline_test is not None else "Live max-samples run"
                        log(
                            "INFO",
                            f"{mode_tag} completed cleanly ({iterations}/{target_samples} samples, "
                            f"mqtt_ok={self._mqtt_published_count}, labels={self._label_counts})",
                        )
                        if self.offline_test is None and self._mqtt_published_count < target_samples:
                            exit_code = 1
                        break
                    self._sleep_with_command_polling(self.sample_interval)
                else:
                    sample = self.transport.read_telemetry()
                    if sample is not None:
                        self.handle_sample(sample)
                        iterations += 1
                        if target_samples is not None and iterations >= target_samples:
                            self.process_pending_commands()
                            log(
                                "INFO",
                                f"Live max-samples run completed cleanly ({iterations}/{target_samples} samples, "
                                f"mqtt_ok={self._mqtt_published_count}, labels={self._label_counts})",
                            )
                            if self.offline_test is None and self._mqtt_published_count < target_samples:
                                exit_code = 1
                            break
                    else:
                        time.sleep(0.05)
        except KeyboardInterrupt:
            log("INFO", "KeyboardInterrupt received; shutting down gateway cleanly...")
        finally:
            self.shutdown()

        return exit_code

    def shutdown(self) -> None:
        if self._mqtt_client is not None:
            try:
                self._mqtt_client.disconnect()
                time.sleep(0.1)
                self._mqtt_client.loop_stop()
            except Exception:
                pass
            self._mqtt_client = None
        self.transport.close()
        log("INFO", "Gateway service stopped.")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Smart Workspace PC Gateway Service (Serial/Mock + AI + SQLite WAL + CoreIOT MQTT)"
    )
    parser.add_argument(
        "--offline-test",
        type=int,
        default=None,
        metavar="N",
        help="Run N simulated iterations without MQTT connection, then exit cleanly (code 0).",
    )
    parser.add_argument(
        "--max-samples",
        type=int,
        default=0,
        metavar="N",
        help="Stop cleanly after publishing N telemetry samples in live mode (0 = run indefinitely).",
    )
    parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help="Override SQLite DB path (defaults to DB_PATH in .env or gateway/data/iot_local.db).",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=None,
        help="Override sampling interval in seconds (default: 2.0s live, 0.05s offline-test).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    load_dotenv(ROOT_DIR / ".env")
    args = parse_args(argv)
    db_path = args.db_path or os.getenv("DB_PATH", "gateway/data/iot_local.db")
    service = GatewayService(
        db_path=db_path,
        offline_test=args.offline_test,
        sample_interval=args.interval,
        max_samples=args.max_samples,
    )
    return service.run()


if __name__ == "__main__":
    raise SystemExit(main())
