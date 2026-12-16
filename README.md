# Smart Workspace Microclimate & Anomaly Monitoring System

End-to-end IoT workspace monitoring, anomaly classification, and bidirectional LED actuator control system developed for the **HCMUT Internet of Things Course Project (Semester 261, Class `CC02`, Instructor: Dr. Nguyễn Hòa Hưng, Student: Nguyễn Thành Phát — ID `2352894`)**.

## Submission Links

| Deliverable | Link / Reference |
|---|---|
| **GitHub Repository** | https://github.com/thanhphatpro1-hub/iot-smart-workspace |
| **Demo Video (Google Drive, 05:04, 1080p, English Subtitles)** | https://drive.google.com/drive/folders/1koB6-5TM6gyVvNgey_2fq35xOGw4VxoW?usp=sharing |
| **CoreIOT Public Dashboard** | https://app.coreiot.io/dashboard/545467f0-f778-11f1-b388-77df9057c5d1?publicId=2c5b6410-d374-11f1-9298-f795494fee72 |
| **Submission Date** | `16/12/2026` |

## System Overview & Claimed Technologies

The system integrates three tiers:
1. **Sensor & Edge Node (`YoloUNO-Node-01` — Yolo:UNO ESP32-S3 + DHT20 I2C):** Reads temperature and humidity every 2 s over Grove I2C (`0x38`, `SDA=GPIO11`, `SCL=GPIO12`), exchanges pure newline-delimited JSON and ACK frames over USB CDC Serial (`115200` bps), drives onboard visual actuators (`GPIO48` D13 LED and `GPIO45` RGB NeoPixel), and serves a self-contained **On-device Web Server (`T07`)** on port `80` over dual-mode Wi-Fi (`WIFI_AP_STA`, SoftAP fallback `192.168.4.1`).
2. **Two-Process PC Local IoT Gateway (`T08`, `T09`, `T10`, `T15`, `N06`):** Isolates Windows COM port access by separating exclusive USB Serial + MQTT QoS 1 bridging (`gateway/gateway_service.py`) from the local **Streamlit** monitoring UI (`gateway/web_app.py`, port `8501`) via a shared **SQLite WAL** database (`gateway/data/iot_local.db`). Runs a 4-feature **RandomForestClassifier (`T09`)** (`ai/models/anomaly_rf.joblib`) and persists RF-aligned incidents with severity filtering and UTF-8 CSV export (`N06`).
3. **CoreIOT Cloud Platform (`T11`, `T12`, `T13`, `T15`):** Connects `Workspace-PC-Gateway` via ThingsBoard Gateway MQTT API (`v1/gateway/connect`, `v1/gateway/telemetry`, `v1/gateway/rpc`), assigns `YoloUNO-Node-01` to custom Device Profile `Workspace-Sensor-Profile`, evaluates telemetry with a 5-node TBEL **RuleChain (`T12`)** that raises and auto-clears `Workspace Anomaly Alert` (`T13`), and provides a 4-widget **Cloud Dashboard (`T11`)** with bidirectional `setLed`/`getValue` Switch RPC.

### Verified Experimental Summary (Real Hardware)

| Metric | Measured Result | Target | Status |
|---|---|---|---|
| End-to-End Telemetry Latency (`Gateway -> CoreIOT`, `n = 1,142`) | **236.04 ms** mean (`P95 = 601.74 ms`) | `< 1,000 ms` | PASS |
| CoreIOT Cloud RPC Turnaround (`setLed`, `n = 6`) | **3.45 ms** mean (`2.01–4.90 ms`) | `< 2,000 ms` | PASS |
| Local Streamlit Web App Control Latency (`n = 6`) | **3.61 ms** mean (`1.99–4.83 ms`) | `< 500 ms` | PASS |
| USB CDC Serial Packet Loss (`1,142` packets / `5` sessions) | **0.00%** (`0` dropped frames) | `< 1.0%` | PASS |
| Random Forest Test Accuracy (`98` real DHT20 samples, `80/20` split) | **95.00%** (`Macro F1 = 0.9501`, `100%` Anomaly recall) | `>= 90.0%` | PASS |
| AI Single-Sample Inference Latency (`n = 1,000`) | **21.71 ms** mean (`18.04–60.64 ms`) | `< 50 ms` | PASS |
| ESP32-S3 Firmware Footprint (`espressif32@6.9.0`) | **13.9% RAM** (`45,552 B`), **22.9% Flash** (`766,621 B`) | Stable | PASS |

### Live Hardware & Interface Previews

| On-device Web Server (`T07`, `192.168.4.1`) | Local Streamlit Dashboard (`T10`, `N06`) | CoreIOT Cloud Dashboard (`T11`, `T12`, `T13`) |
|---|---|---|
| ![On-device Web Server](docs/screenshots/t07_webserver.png) | ![Local Streamlit Dashboard](docs/screenshots/local_webapp_real.png) | ![CoreIOT Cloud Dashboard](docs/screenshots/coreiot_dashboard_real.png) |

---

## Directory Structure

```text
iot-smart-workspace/
├── requirements.txt                     # Pinned Python dependencies (50 packages)
├── .gitignore                           # Excludes secrets, local DBs, .venv, .pio, video binaries
├── .env.example                         # Environment variable template (.env is gitignored)
├── .streamlit/config.toml               # Light engineering theme & minimal toolbar config
├── README.md                            # Project documentation (synced with Report Chapter 6)
├── run_gateway.bat                      # 1-click Windows launcher for PC Gateway Service
├── run_webapp.bat                       # 1-click Windows launcher for Streamlit Web App (port 8501)
├── flash_test_hardware.bat              # 1-click upload + optional 115200 monitor for test_hardware
├── flash_yolouno.bat                    # 1-click upload for yolouno_node (checks config.h SSID)
├── run_collect_data.bat                 # 1-click guided DHT20 dataset collection via SQLite WAL
├── run_train_ai.bat                     # 1-click RandomForest training & 300 DPI AI charts
├── run_benchmark.bat                    # 1-click Chapter 4 benchmark & Table 4.1 export
├── firmware/
│   ├── test_hardware/
│   │   ├── platformio.ini               # PlatformIO config for ESP32-S3 hardware verification
│   │   └── src/main.cpp                 # I2C scanner (0x38) + GPIO48/GPIO45 LED verification
│   └── yolouno_node/
│       ├── platformio.ini               # PlatformIO config (espressif32@6.9.0, ArduinoJson, DHT20, NeoPixel)
│       ├── include/config.example.h     # Wi-Fi 2.4GHz credential template (copy to config.h, gitignored)
│       └── src/main.cpp                 # Production firmware: DHT20 + Serial JSON + Dual AP+STA Web Server (T07)
├── gateway/
│   ├── __init__.py                      # Gateway package marker
│   ├── db.py                            # SQLite WAL storage layer (telemetry, events, command_queue)
│   ├── ai_engine.py                     # T09 AI engine (RandomForest plugin + threshold fallback)
│   ├── gateway_service.py               # Exclusive Serial/Mock + AI + CoreIOT MQTT/RPC process (T08, T09, T15)
│   ├── web_app.py                       # Local Streamlit dashboard, instant LED sync & CSV export (T10, N06)
│   ├── benchmark.py                     # Chapter 4 benchmark & Table 4.1 + 300 DPI chart generator
│   ├── test_gateway.py                  # Automated gateway, WAL & RPC verification suite (6/6 tests)
│   └── data/                            # Local SQLite WAL database directory (*.db gitignored)
├── ai/
│   ├── __init__.py                      # AI package marker
│   ├── collect_data.py                  # Guided 3-class DHT20 dataset collector (SQLite WAL)
│   ├── train_model.py                   # RandomForestClassifier trainer & 300 DPI evaluator (T09)
│   ├── test_ai_pipeline.py              # Isolated dry-run verification suite for AI & benchmark pipeline
│   ├── data/dataset_real.csv            # Real laboratory DHT20 dataset (98 labeled samples)
│   └── models/
│       ├── anomaly_rf.joblib            # Trained RandomForestClassifier (232.27 KB, tracked in Git)
│       └── metrics_report.json          # Test split metrics, feature importances & latency stats
├── coreiot/
│   ├── workspace_dashboard.json         # Exported CoreIOT Monitoring & RPC Control Dashboard (T11)
│   └── workspace_anomaly_rulechain.json # Exported CoreIOT 5-node TBEL Alarm & Auto-Clear RuleChain (T12)
└── docs/
    ├── generate_diagrams.py             # Generates 4 architecture, wiring & flowchart diagrams (300 DPI)
    ├── build_report.py                  # Data-driven 6-chapter Word report generator from template
    ├── build_demo_video.py              # Reproducible 1080p subtitled demo video render script (FFmpeg)
    ├── demo_final_en.srt                # English subtitle track (53 cues, synced to demo video)
    ├── report_metadata.json             # Cover page, student info & demo video timestamp config
    ├── diagrams/                        # 4 architecture, decomposition, wiring & flowchart PNGs
    ├── charts/                          # 3 AI charts, 3 Ch.4 benchmark charts & benchmark_summary.json/md
    └── screenshots/                     # 6 verified real hardware, web UI & CoreIOT screenshots
```

---

## Environment Requirements

- **Operating System & Hardware:** Windows 10/11 host PC or laptop, Yolo:UNO (ESP32-S3), ASAIR DHT20 Grove I2C sensor (`0x38`, `SDA=GPIO11`, `SCL=GPIO12`), 4-pin Grove cable, USB Type-C data cable, Internet access for CoreIOT MQTT, and optional 2.4GHz Wi-Fi hotspot (SoftAP `192.168.4.1` works standalone).
- **Python Environment:** Python `3.12+` (validated on Python `3.12.0` in lab and Python `3.15.2` during development) with virtual environment `.venv`.
  - Key packages pinned in `requirements.txt`: `paho-mqtt==2.2.0`, `pyserial==3.5`, `python-dotenv==1.2.4`, `streamlit==1.68.0`, `pandas==3.1.2`, `scikit-learn==1.10.0`, `joblib==1.6.0`, `matplotlib==3.11.2`, `python-docx==1.2.0`.
- **Firmware Toolchain:** PlatformIO Core `6.2.0`, platform `espressif32@6.9.0` (`framework-arduinoespressif32@3.20017.241212`, `board = esp32-s3-devkitc-1`, `-DARDUINO_USB_MODE=1 -DARDUINO_USB_CDC_ON_BOOT=1`).
  - Libraries: `ArduinoJson@7.4.3`, `DHT20@0.3.3`, `Adafruit NeoPixel@1.16.0`.

---

## Installation & Configuration

1. **Clone the repository and create `.venv`:**
   ```powershell
   git clone https://github.com/thanhphatpro1-hub/iot-smart-workspace.git
   cd iot-smart-workspace
   python -m venv .venv
   .\.venv\Scripts\pip.exe install -r requirements.txt
   ```
2. **Create `.env` (gitignored) from `.env.example`:**
   ```powershell
   Copy-Item .env.example .env
   ```
   Set `COREIOT_GATEWAY_TOKEN` to your CoreIOT `Workspace-PC-Gateway` Access Token (`<REDACTED_TOKEN>`). Use `MOCK_MODE=false` with your verified `SERIAL_PORT` (e.g., `COM4` or `COM3`) when Yolo:UNO hardware is connected, or `MOCK_MODE=true` for offline/cloud simulation. Keep `DB_PATH=gateway/data/iot_local.db`.
3. **Configure Yolo:UNO Wi-Fi credentials (`T07`, gitignored):**
   ```powershell
   Copy-Item firmware/yolouno_node/include/config.example.h firmware/yolouno_node/include/config.h
   ```
   Fill in `WIFI_SSID` and `WIFI_PASSWORD` for your 2.4GHz hotspot. If STA association is unavailable, the board automatically serves the On-device Web Server over SoftAP `YoloUNO-T07` at `http://192.168.4.1`.
4. **Import CoreIOT Cloud Artifacts (`T11`, `T12`, CoreIOT / ThingsBoard `v4.3.1.9`):**
   - **RuleChain (`coreiot/workspace_anomaly_rulechain.json`):** Open **Rule Chains** -> **Add rule chain (`+`)** -> **Import rule chain** -> select `coreiot/workspace_anomaly_rulechain.json` -> **Save**. *(Note: the exported JSON keeps the default `temperature >= 35 °C` threshold for standard air-conditioned rooms; if your DHT20 sits close to the ESP32-S3 with an ambient baseline around `35.5–36.6 °C`, raise that temperature threshold to `>= 39 °C` as configured in the live demo so alarms raise and auto-clear cleanly on `humidity >= 80%` and `ai_label == 'Anomaly'`.)*
   - **Device Profile:** Create `Workspace-Sensor-Profile`, bind its **Default rule chain** to `Workspace Anomaly RuleChain`, and assign child device `YoloUNO-Node-01` to it.
   - **Dashboard (`coreiot/workspace_dashboard.json`):** Open **Dashboards** -> **Add dashboard (`+`)** -> **Import dashboard** -> select `coreiot/workspace_dashboard.json` -> bind entity alias `WorkspaceNode` to `YoloUNO-Node-01`. Switch Control uses RPC `setLed` (write) and `getValue` (read-only state sync).

---

## Build, Flash & Run Instructions

### 1-Click Windows Launchers
- `flash_test_hardware.bat` — Build/upload `firmware/test_hardware` and optionally open `115200` baud Serial Monitor (`0x38` DHT20 + `GPIO48`/`GPIO45` LEDs).
- `flash_yolouno.bat` — Validate `config.h` and flash `firmware/yolouno_node` (uses `%USERPROFILE%\.platformio\penv\Scripts\pio.exe`).
- `run_gateway.bat` — Start Process 1 (`gateway/gateway_service.py`, exclusive USB Serial + AI + CoreIOT MQTT).
- `run_webapp.bat` — Start Process 2 (`gateway/web_app.py`, local Streamlit dashboard on `http://localhost:8501`).
- `run_collect_data.bat` / `run_train_ai.bat` / `run_benchmark.bat` — Collect real DHT20 data, train Random Forest, and compute Chapter 4 benchmarks.

### Command-Line Execution
```powershell
# 1. Verify hardware pins (I2C 0x38, GPIO48 LED, GPIO45 NeoPixel)
& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d firmware/test_hardware -t upload
& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" device monitor -d firmware/test_hardware -b 115200

# 2. Flash production firmware (DHT20 + Pure JSON Serial + Dual AP+STA Web Server)
& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d firmware/yolouno_node -t upload

# 3. Run two-process PC Gateway (open two separate terminals)
.\.venv\Scripts\python.exe gateway/gateway_service.py
.\.venv\Scripts\python.exe -m streamlit run gateway/web_app.py --server.port 8501

# 4. Collect labeled DHT20 dataset, train Random Forest classifier, and run Chapter 4 benchmarks
.\.venv\Scripts\python.exe ai/collect_data.py --per-class 30
.\.venv\Scripts\python.exe ai/train_model.py
.\.venv\Scripts\python.exe gateway/benchmark.py

# 5. Run automated verification suites (isolated temporary DBs — zero mutation of real data)
.\.venv\Scripts\python.exe gateway/test_gateway.py
.\.venv\Scripts\python.exe ai/test_ai_pipeline.py
.\.venv\Scripts\python.exe gateway/gateway_service.py --offline-test 6

# 6. Regenerate technical diagrams and Word report
.\.venv\Scripts\python.exe docs/generate_diagrams.py
.\.venv\Scripts\python.exe docs/build_report.py
```
