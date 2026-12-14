# Smart Workspace Microclimate & Anomaly Monitoring System

## Project Overview
An end-to-end IoT monitoring and control system developed for the **HCMUT IoT course (Semester 261, Instructor: Dr. Nguyen Hoa Hung, SOLO)**. The system monitors workspace temperature and humidity using a **Yolo:UNO (ESP32-S3)** node with a **DHT20 (I2C)** sensor, forwards data through a two-process **PC Gateway** backed by **SQLite WAL**, runs on-gateway **RandomForestClassifier** anomaly detection (`T09`), provides a local **Streamlit** dashboard (`T10`, `N06`), and synchronizes telemetry and bidirectional RPC control with **CoreIOT** via MQTT (`T08`, `T11`, `T15`).

## Directory Structure
```text
iot-smart-workspace/
├── PROJECT_SPEC.md                      # Single Source of Truth (locked architecture & schemas)
├── PROJECT_STATE.md                     # Living tracker of environment, hardware, and Gate progress
├── AG_WORKFLOW.md                       # Internal agent discipline and workflow rules
├── requirements.txt                     # Pinned Python dependencies for Desktop PC & Laptop portability
├── .gitignore                           # Protects secrets, local DBs, .venv, .pio, docs/reference|output|guides
├── .env.example                         # Environment variable template for PC Gateway
├── .streamlit/config.toml               # Light engineering theme & minimal toolbar config
├── run_gateway.bat                      # 1-click Windows launcher for PC Gateway Service
├── run_webapp.bat                       # 1-click Windows launcher for Streamlit Web App (port 8501)
├── flash_test_hardware.bat              # 1-click upload + optional 115200 monitor for test_hardware
├── flash_yolouno.bat                    # 1-click upload for yolouno_node (checks config.h SSID)
├── run_collect_data.bat                 # 1-click guided DHT20 dataset collection via SQLite WAL
├── run_train_ai.bat                     # 1-click RandomForest training & 300 DPI AI charts
├── run_benchmark.bat                    # 1-click Chapter 4 benchmark & Table 4.1 export
├── README.md                            # Project documentation (aligned with Report Chapter 6)
├── firmware/
│   ├── test_hardware/
│   │   ├── platformio.ini               # PlatformIO config for ESP32-S3 hardware verification
│   │   └── src/main.cpp                 # I2C scanner (0x38) + GPIO48/GPIO45 LED verification
│   └── yolouno_node/
│       ├── platformio.ini               # PlatformIO config (espressif32@6.9.0, ArduinoJson, DHT20, NeoPixel)
│       ├── include/config.example.h     # Wi-Fi 2.4GHz credential template (copy to config.h, gitignored)
│       └── src/main.cpp                 # Production firmware: DHT20 + Serial JSON + Web Server (T07)
├── gateway/
│   ├── __init__.py                      # Gateway package marker
│   ├── db.py                            # SQLite WAL storage layer (telemetry, events, command_queue)
│   ├── ai_engine.py                     # T09 AI engine (RandomForest plugin + rule fallback)
│   ├── gateway_service.py               # Exclusive Serial/Mock + AI + CoreIOT MQTT process (T08, T09, T15)
│   ├── web_app.py                       # Local Streamlit dashboard & event history (T10, N06)
│   ├── benchmark.py                     # Chapter 4 benchmark & Table 4.1 + 300 DPI chart generator
│   ├── test_gate1.py                    # Automated Gate 1 verification suite (6/6 tests)
│   └── data/                            # Local SQLite WAL database directory (DB files gitignored)
├── ai/
│   ├── __init__.py                      # AI package marker
│   ├── collect_data.py                  # Guided 3-phase DHT20 dataset collector (SQLite WAL)
│   ├── train_model.py                   # RandomForestClassifier trainer & 300 DPI evaluator (T09)
│   ├── test_gate3_pipeline.py           # Isolated dry-run test suite for AI & benchmark pipeline
│   ├── data/                            # Real DHT20 datasets collected at Gate 3B
│   └── models/                          # Trained RandomForest models (*.joblib tracked in Git)
├── coreiot/
│   ├── workspace_dashboard.json         # Exported CoreIOT Monitoring & RPC Control Dashboard (T11)
│   └── workspace_anomaly_rulechain.json # Exported CoreIOT Anomaly Alarm & Auto-Clear RuleChain (T11)
└── docs/
    ├── generate_diagrams.py             # Generates 4 publication-grade 300 DPI technical diagrams
    ├── build_report.py                  # Data-driven 6-chapter Word report generator from template
    ├── report_metadata.json             # Cover page, student info & demo video timestamp config
    ├── diagrams/                        # 4 architecture, decomposition, wiring & firmware flowchart PNGs
    ├── charts/                          # Experimental AI & Ch.4 benchmark charts (populated at Gate 3B)
    ├── output/                          # Generated local Word report drafts/finals (gitignored)
    ├── guides/                          # Local demo checklist & oral exam notes (gitignored)
    └── reference/                       # Local course templates (gitignored)
```

## Environment Requirements
- **Host OS:** Windows 10/11 (Desktop PC primary; Laptop backup supported via Git + `requirements.txt` + tracked `ai/models/*.joblib`)
- **Python Environment (Verified in Gate 1A):** Python `3.15.2` with virtual environment `.venv`
- **Core Python Packages (`requirements.txt`):**
  - `paho-mqtt==2.2.0` (CoreIOT MQTT v2 callback API)
  - `pyserial==3.5` (USB Serial communication with Yolo:UNO)
  - `python-dotenv==1.2.4` (`.env` configuration loader)
  - `streamlit==1.68.0` (Local Web Dashboard `T10` & `N06`)
  - `pandas==3.1.2` (Data processing & CSV export)
  - `scikit-learn==1.10.0` & `joblib==1.6.0` (AI model inference & training `T09`)
  - `matplotlib==3.11.2` & `python-docx==1.2.0` (Gate 4 experimental charts & report generation)
- **Firmware Toolchain (Verified in Gate 2A):** PlatformIO Core `6.2.0` (`espressif32@6.9.0`, Arduino framework `3.20017.241212`, `board = esp32-s3-devkitc-1`, `-DARDUINO_USB_MODE=1 -DARDUINO_USB_CDC_ON_BOOT=1`)
  - Libraries: `ArduinoJson@7.4.3`, `DHT20@0.3.3`, `Adafruit NeoPixel@1.16.0`
- **Hardware (Gate 2B):** Yolo:UNO (ESP32-S3), DHT20 Grove I2C sensor (`0x38` on `SDA=GPIO11, SCL=GPIO12`), USB-C data cable, 2.4GHz Wi-Fi hotspot

## Setup Instructions
1. **Create and populate the Python virtual environment (`.venv`):**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\pip.exe install -r requirements.txt
   ```
2. **Configure local Gateway environment variables (`.env`, gitignored):**
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env` and set `COREIOT_GATEWAY_TOKEN` to your real CoreIOT `Workspace-PC-Gateway` Access Token (leave `MOCK_MODE=true` for Gate 1, switch to `MOCK_MODE=false` with verified `SERIAL_PORT` at Gate 2).
3. **Import CoreIOT Cloud Artifacts (`T11` — CoreIOT / ThingsBoard `v4.3.1.9`):**
   - **RuleChain (`coreiot/workspace_anomaly_rulechain.json`):** Open **Rule Chains** → **Add rule chain (`+`)** → **Import rule chain** → select `coreiot/workspace_anomaly_rulechain.json` → **Save**. Verify `Check Anomaly Threshold` triggers `Raise Workspace Alarm` (`Workspace Anomaly Alert`, `CRITICAL`) and `Clear Workspace Alarm` (`Workspace Anomaly Alert`).
   - **Device Profile:** Create a dedicated Device Profile for `YoloUNO-Node-01` (do not rely solely on `default`), set its **Default rule chain** to `Workspace Anomaly RuleChain`, and assign `YoloUNO-Node-01` to this profile.
   - **Dashboard (`coreiot/workspace_dashboard.json`):** Open **Dashboards** → **Add dashboard (`+`)** → **Import dashboard** → select `coreiot/workspace_dashboard.json` → open **Entity aliases** (`WorkspaceNode`) and bind it to your `YoloUNO-Node-01` device entity. The `LED Control` switch uses RPC methods `setLed` (write) and `getValue` (read-only state sync).
4. **Configure Yolo:UNO Wi-Fi credentials (Gate 2):**
   Copy `firmware/yolouno_node/include/config.example.h` to `firmware/yolouno_node/include/config.h` (gitignored) and enter your 2.4GHz hotspot SSID/password.

## Run Instructions
- **1-Click Windows Launchers (Recommended for Lab & Demo — Portable across Desktop & Laptop):**
  - `flash_test_hardware.bat` — Flash `firmware/test_hardware` and optionally open `115200` baud Serial Monitor to verify `0x38` (DHT20) and LEDs (`GPIO48` / `GPIO45`).
  - `flash_yolouno.bat` — Validate `config.h` (warns if placeholder SSID remains) and flash `firmware/yolouno_node`.
  - `run_gateway.bat` — Start the PC Gateway Service (`gateway/gateway_service.py`).
  - `run_webapp.bat` — Start the Local Streamlit Web App on `http://localhost:8501`.
  - `run_collect_data.bat` — Run guided 3-phase DHT20 data collection from SQLite WAL (`ai/collect_data.py`, keep `run_gateway.bat` running).
  - `run_train_ai.bat` — Train `RandomForestClassifier`, save `ai/models/anomaly_rf.joblib` + `metrics_report.json`, and export 3 AI charts (`300 DPI`).
  - `run_benchmark.bat` — Generate Chapter 4 Table 4.1 (`benchmark_summary.md`/`json`) and 3 benchmark charts (`300 DPI`).
- **Run automated Gate 1 verification suite (`6/6` tests):**
  ```powershell
  .\.venv\Scripts\python.exe gateway/test_gate1.py
  ```
- **Run PC Gateway offline mock self-test (12 samples, no MQTT required):**
  ```powershell
  .\.venv\Scripts\python.exe gateway/gateway_service.py --offline-test 12
  ```
- **Run PC Gateway Service manually (Terminal 1 — exclusive Serial/Mock & CoreIOT MQTT):**
  ```powershell
  .\.venv\Scripts\python.exe gateway/gateway_service.py
  ```
- **Run Local Streamlit Web App manually (Terminal 2 — SQLite WAL only):**
  ```powershell
  .\.venv\Scripts\python.exe -m streamlit run gateway/web_app.py --server.port 8501
  ```
- **Build & Flash Yolo:UNO Firmware (PlatformIO — Gate 2):**
  *(If `pio` is not in system `PATH`, replace `pio` with `%USERPROFILE%\.platformio\penv\Scripts\pio.exe`.)*
  - Step 1 — Build & verify hardware pins (`firmware/test_hardware`):
    ```powershell
    & "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d firmware/test_hardware
    & "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d firmware/test_hardware -t upload
    & "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" device monitor -d firmware/test_hardware -b 115200
    ```
  - Step 2 — Build & flash production node (`firmware/yolouno_node`, after setting 2.4GHz credentials in `include/config.h`):
    ```powershell
    & "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d firmware/yolouno_node
    & "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d firmware/yolouno_node -t upload
    ```
- **AI Training (`T09`) & Chapter 4 Benchmark CLI Commands:**
  - Verify full AI + Benchmark pipeline in an isolated temporary directory (zero synthetic artifacts saved):
    ```powershell
    .\.venv\Scripts\python.exe ai/test_gate3_pipeline.py
    ```
  - Collect real DHT20 dataset (360 samples = 120/class, while `gateway_service.py` runs in `MOCK_MODE=false`):
    ```powershell
    .\.venv\Scripts\python.exe ai/collect_data.py --per-class 120
    ```
  - Train `RandomForestClassifier` and export 300 DPI AI evaluation charts:
    ```powershell
    .\.venv\Scripts\python.exe ai/train_model.py
    ```
  - Generate Chapter 4 benchmark summary (Table 4.1) and 300 DPI latency/time-series plots:
    ```powershell
    .\.venv\Scripts\python.exe gateway/benchmark.py
    ```
- **Technical Diagrams & Automated Report Generation (Gate 4):**
  ```powershell
  .\.venv\Scripts\python.exe docs/generate_diagrams.py
  .\.venv\Scripts\python.exe docs/build_report.py
  ```
