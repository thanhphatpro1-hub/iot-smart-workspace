# Smart Workspace Microclimate & Anomaly Monitoring System

IoT workspace monitoring, anomaly classification, and bidirectional LED actuator control system developed for the **HCMUT Internet of Things Course Project** (Semester 261, Class `CC02`, Instructor: Dr. Nguyễn Hòa Hưng, Student: Nguyễn Thành Phát, ID `2352894`).

## Submission Links

| Deliverable | Link / Path |
|---|---|
| **Final Report (PDF, 35 pages)** | [docs/output/CC02_2352894_IoTReport.pdf](docs/output/CC02_2352894_IoTReport.pdf) |
| **GitHub Repository (`v1.0.1`)** | https://github.com/thanhphatpro1-hub/iot-smart-workspace |
| **Demo Video (Google Drive, 05:04, 1080p, English Subtitles)** | https://drive.google.com/drive/folders/1koB6-5TM6gyVvNgey_2fq35xOGw4VxoW?usp=sharing |
| **CoreIOT Public Dashboard** | https://app.coreiot.io/dashboard/545467f0-f778-11f1-b388-77df9057c5d1?publicId=2c5b6410-d374-11f1-9298-f795494fee72 |
| **Submission Date** | `16/12/2026` |

## Architecture & Implemented Technologies

The system connects three layers across a single workspace monitoring setup:

1. **Sensor & Edge Node (`YoloUNO-Node-01`: Yolo:UNO ESP32-S3 + DHT20 I2C):** Samples temperature and humidity every 2 s over Grove I2C (`0x38`, `SDA=GPIO11`, `SCL=GPIO12`), exchanges pure newline-delimited JSON and ACK frames over USB CDC Serial (`115200` bps), drives onboard visual actuators (`GPIO48` D13 LED and `GPIO45` RGB NeoPixel), and serves a PROGMEM On-device Web Server (`T07`) on port `80` over dual-mode Wi-Fi (`WIFI_AP_STA`, SoftAP fallback `192.168.4.1`).
2. **Two-Process PC Local IoT Gateway (`T08`, `T09`, `T10`, `T15`, `N06`):** Prevents Windows COM port contention by separating exclusive USB Serial + CoreIOT MQTT QoS 1 bridging (`gateway/gateway_service.py`) from the local Streamlit UI (`gateway/web_app.py`, port `8501`) via a shared SQLite WAL database (`gateway/data/iot_local.db`). Runs a 4-feature `RandomForestClassifier` (`T09`, `ai/models/anomaly_rf.joblib`) and logs RF-aligned incidents with severity filtering and UTF-8 CSV export (`N06`).
3. **CoreIOT Cloud Platform (`T11`, `T12`, `T13`, `T15`):** Bridges `Workspace-PC-Gateway` via the ThingsBoard Gateway MQTT API (`v1/gateway/connect`, `v1/gateway/telemetry`, `v1/gateway/rpc`), binds child device `YoloUNO-Node-01` to custom Device Profile `Workspace-Sensor-Profile`, evaluates telemetry with a 5-node TBEL RuleChain (`T12`) that raises and auto-clears `Workspace Anomaly Alert` (`T13`), and renders a 4-widget Cloud Dashboard (`T11`) with bidirectional `setLed`/`getValue` Switch RPC.

### Experimental Summary (Real Hardware)

| Metric | Measured Result | Target | Status |
|---|---|---|---|
| End-to-End Telemetry Latency (`Gateway -> CoreIOT`, `n = 1,142`) | **236.04 ms** mean (`P95 = 601.74 ms`, max `3,813.45 ms`) | `< 1,000 ms` | PASS |
| CoreIOT Cloud RPC Turnaround (`setLed`, `n = 6`) | **3.45 ms** mean (`2.01–4.90 ms`) | `< 2,000 ms` | PASS |
| Local Streamlit Web App Control Latency (`n = 6`) | **3.61 ms** mean (`1.99–4.83 ms`) | `< 500 ms` | PASS |
| USB CDC Serial Packet Loss (`1,142` packets across `5` sessions) | **0.00%** (`0` dropped frames) | `< 1.0%` | PASS |
| Random Forest Test Accuracy (`98` real DHT20 samples, `80/20` split) | **95.00%** (`Macro F1 = 0.9501`, `100%` Anomaly recall) | `>= 90.0%` | PASS |
| AI Single-Sample Inference Latency (`n = 1,000`) | **21.71 ms** mean (`18.04–60.64 ms`, `P95 = 32.52 ms`) | `< 50 ms` | PASS |
| ESP32-S3 Firmware Footprint (`espressif32@6.9.0`) | **13.9% RAM** (`45,552 B`), **22.9% Flash** (`766,621 B`) | Stable | PASS |

### Live Interface Screenshots

| On-device Web Server (`192.168.4.1`) | Local Streamlit Dashboard (`localhost:8501`) | CoreIOT Cloud Dashboard |
|---|---|---|
| ![On-device Web Server](docs/screenshots/t07_webserver.png) | ![Local Streamlit Dashboard](docs/screenshots/local_webapp_real.png) | ![CoreIOT Cloud Dashboard](docs/screenshots/coreiot_dashboard_real.png) |

---

## Directory Structure

Exact tracked repository layout (`64` files on `main`, aligned with Report Chapter 6.1):

```text
iot-smart-workspace/
├── requirements.txt                           # Pinned Python dependencies (50 packages)
├── .gitignore                                 # Excludes secrets, local DBs, .venv, .pio, video binaries
├── .env.example                               # Environment variable template (copy to .env, gitignored)
├── .streamlit/config.toml                     # Streamlit light theme and minimal toolbar config
├── README.md                                  # Project guide (synced with Report Chapter 6)
├── flash_test_hardware.bat                    # Build/upload test_hardware + optional 115200 monitor
├── flash_yolouno.bat                          # Validate config.h and upload yolouno_node firmware
├── run_gateway.bat                            # Launch PC Gateway service (Process 1)
├── run_webapp.bat                             # Launch local Streamlit dashboard on port 8501 (Process 2)
├── run_collect_data.bat                       # Guided 3-class DHT20 dataset capture from SQLite WAL
├── run_train_ai.bat                           # Train RandomForestClassifier and export AI charts
├── run_benchmark.bat                          # Generate Chapter 4 Table 4.1 metrics and latency plots
├── firmware/
│   ├── test_hardware/
│   │   ├── platformio.ini                     # PlatformIO config for ESP32-S3 hardware check
│   │   └── src/main.cpp                       # I2C scanner (0x38) and GPIO48/GPIO45 LED test
│   └── yolouno_node/
│       ├── platformio.ini                     # espressif32@6.9.0, ArduinoJson, DHT20, NeoPixel
│       ├── include/config.example.h           # 2.4GHz Wi-Fi template (copy to config.h, gitignored)
│       └── src/main.cpp                       # Production firmware: DHT20, Serial JSON, dual AP+STA HTTP server
├── gateway/
│   ├── __init__.py                            # Gateway package marker
│   ├── db.py                                  # SQLite WAL layer (telemetry, events, command_queue)
│   ├── ai_engine.py                           # RandomForest inference plugin with threshold fallback
│   ├── gateway_service.py                     # Exclusive Serial/Mock I/O, AI, MQTT/RPC, RF event recorder
│   ├── web_app.py                             # Local Streamlit monitor, synchronized LED control, CSV export
│   ├── benchmark.py                           # Chapter 4 benchmark statistics and 300 DPI chart generator
│   ├── test_gateway.py                        # Automated gateway, WAL concurrency, and RPC test suite (6/6)
│   └── data/                                  # SQLite WAL directory (.gitkeep tracked; *.db created at runtime, gitignored)
├── ai/
│   ├── __init__.py                            # AI package marker
│   ├── collect_data.py                        # Guided DHT20 dataset collector reading SQLite WAL
│   ├── train_model.py                         # RandomForestClassifier trainer and 300 DPI chart exporter
│   ├── test_ai_pipeline.py                    # Isolated dry-run verification suite for AI and benchmark pipeline
│   ├── data/dataset_real.csv                  # Real laboratory DHT20 dataset (98 labeled samples)
│   └── models/
│       ├── anomaly_rf.joblib                  # Trained RandomForestClassifier (232.27 KB)
│       └── metrics_report.json                # Test split metrics, feature importances, and latency stats
├── coreiot/
│   ├── workspace_dashboard.json               # CoreIOT 4-widget monitoring and Switch RPC dashboard export
│   └── workspace_anomaly_rulechain.json       # CoreIOT 5-node TBEL alarm raise and auto-clear RuleChain export
└── docs/
    ├── generate_diagrams.py                   # Generates 4 architecture, wiring, and flowchart PNGs (300 DPI)
    ├── build_report.py                        # Automated 6-chapter Word report builder from course template
    ├── build_demo_video.py                    # Reproducible 1080p subtitled demo video render script (FFmpeg)
    ├── demo_final_en.srt                      # English subtitle track (53 cues, synced to demo video)
    ├── report_metadata.json                   # Cover page metadata, links, and demo video timestamps
    ├── diagrams/                              # 4 technical diagrams (fig2_1, fig2_2, fig3_1, fig3_2)
    ├── charts/                                # 3 AI charts, 3 Ch.4 benchmark charts, benchmark_summary.json/md
    ├── screenshots/                           # 6 hardware, embedded web, local web, and CoreIOT screenshots
    └── output/
        └── CC02_2352894_IoTReport.pdf         # Final 35-page course project report (PDF)
```

---

## Environment Requirements

- **Operating System & Hardware:** Windows 10/11 host PC or laptop, Yolo:UNO (ESP32-S3), ASAIR DHT20 Grove I2C sensor (`0x38`, `SDA=GPIO11`, `SCL=GPIO12`), 4-pin Grove cable, USB Type-C data cable, Internet access for CoreIOT MQTT, and optional 2.4GHz Wi-Fi hotspot (SoftAP `192.168.4.1` works standalone).
- **Python Environment:** Python `3.12+` (validated on Python `3.12.0` in lab and Python `3.15.2` during development) with virtual environment `.venv`.
  - Key packages pinned in `requirements.txt` (`50` total): `paho-mqtt==2.2.0`, `pyserial==3.5`, `python-dotenv==1.2.4`, `streamlit==1.68.0`, `pandas==3.1.2`, `scikit-learn==1.10.0`, `joblib==1.6.0`, `matplotlib==3.11.2`, `python-docx==1.2.0`.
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
   Set `COREIOT_GATEWAY_TOKEN` to your CoreIOT `Workspace-PC-Gateway` Access Token (`<REDACTED_TOKEN>`). Set `MOCK_MODE=false` with your verified `SERIAL_PORT` (e.g., `COM4` or `COM3`) when Yolo:UNO hardware is connected, or `MOCK_MODE=true` for offline/cloud simulation. Keep `DB_PATH=gateway/data/iot_local.db`.
3. **Configure Yolo:UNO Wi-Fi credentials (gitignored):**
   ```powershell
   Copy-Item firmware/yolouno_node/include/config.example.h firmware/yolouno_node/include/config.h
   ```
   Enter your 2.4GHz hotspot `WIFI_SSID` and `WIFI_PASSWORD`. If STA association is unavailable, the node automatically serves the On-device Web Server over SoftAP `YoloUNO-T07` at `http://192.168.4.1`.
4. **Import CoreIOT Cloud Artifacts (CoreIOT / ThingsBoard `v4.3.1.9`):**
   - **RuleChain (`coreiot/workspace_anomaly_rulechain.json`):** Open **Rule Chains** -> **Add rule chain (`+`)** -> **Import rule chain** -> select `coreiot/workspace_anomaly_rulechain.json` -> **Save**. *(Note: the exported JSON keeps the default `temperature >= 35 °C` threshold for standard air-conditioned rooms; if your DHT20 sits close to the ESP32-S3 with an ambient baseline around `35.5–36.6 °C`, raise that temperature threshold to `>= 39 °C` as configured in the live demo so alarms raise and auto-clear cleanly on `humidity >= 80%` and `ai_label == 'Anomaly'`.)*
   - **Device Profile:** Create `Workspace-Sensor-Profile`, bind its **Default rule chain** to `Workspace Anomaly RuleChain`, and assign child device `YoloUNO-Node-01` to it.
   - **Dashboard (`coreiot/workspace_dashboard.json`):** Open **Dashboards** -> **Add dashboard (`+`)** -> **Import dashboard** -> select `coreiot/workspace_dashboard.json` -> bind entity alias `WorkspaceNode` to `YoloUNO-Node-01`. Switch Control uses RPC `setLed` (write) and `getValue` (read-only state sync).

---

## Build, Flash & Run Instructions

### Windows Batch Launchers
- `flash_test_hardware.bat`: Build/upload `firmware/test_hardware` and optionally open `115200` baud Serial Monitor (`0x38` DHT20 and `GPIO48`/`GPIO45` LEDs).
- `flash_yolouno.bat`: Validate `config.h` and upload `firmware/yolouno_node` via `%USERPROFILE%\.platformio\penv\Scripts\pio.exe`.
- `run_gateway.bat`: Start Process 1 (`gateway/gateway_service.py`, exclusive USB Serial + AI + CoreIOT MQTT).
- `run_webapp.bat`: Start Process 2 (`gateway/web_app.py`, local Streamlit dashboard on `http://localhost:8501`).
- `run_collect_data.bat` / `run_train_ai.bat` / `run_benchmark.bat`: Collect real DHT20 data, train the Random Forest model, and export Chapter 4 benchmarks.

### Command-Line Execution
```powershell
# 1. Verify hardware pins (I2C 0x38, GPIO48 LED, GPIO45 NeoPixel)
& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d firmware/test_hardware -t upload
& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" device monitor -d firmware/test_hardware -b 115200

# 2. Flash production firmware (DHT20 + Pure JSON Serial + Dual AP+STA Web Server)
& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d firmware/yolouno_node -t upload

# 3. Start two-process PC Gateway (two separate terminals)
.\.venv\Scripts\python.exe gateway/gateway_service.py
.\.venv\Scripts\python.exe -m streamlit run gateway/web_app.py --server.port 8501

# 4. Collect labeled DHT20 dataset, train Random Forest classifier, and run Chapter 4 benchmarks
.\.venv\Scripts\python.exe ai/collect_data.py --per-class 30
.\.venv\Scripts\python.exe ai/train_model.py
.\.venv\Scripts\python.exe gateway/benchmark.py

# 5. Run automated gateway verification and offline self-test (isolated temporary DBs)
.\.venv\Scripts\python.exe gateway/test_gateway.py
.\.venv\Scripts\python.exe gateway/gateway_service.py --offline-test 6

# 6. Regenerate technical diagrams and Word report (requires course template in docs/reference/)
.\.venv\Scripts\python.exe docs/generate_diagrams.py
.\.venv\Scripts\python.exe docs/build_report.py
```
