# Smart Workspace Microclimate & Anomaly Monitoring System

## Project Overview
An end-to-end IoT monitoring and control system developed for the **HCMUT IoT course (Semester 261, Instructor: Dr. Nguyen Hoa Hung, SOLO)**. The system monitors workspace temperature and humidity using a **Yolo:UNO (ESP32-S3)** node with a **DHT20 (I2C)** sensor, forwards data through a two-process **PC Gateway** backed by **SQLite WAL**, runs on-gateway **RandomForestClassifier** anomaly detection (`T09`), provides a local **Streamlit** dashboard (`T10`, `N06`), and synchronizes telemetry and bidirectional RPC control with **CoreIOT** via MQTT (`T08`, `T11`, `T15`).

## Directory Structure
```text
iot-smart-workspace/
├── PROJECT_SPEC.md                      # Single Source of Truth (locked architecture & schemas)
├── PROJECT_STATE.md                     # Living tracker of environment, hardware, and Gate progress
├── AG_WORKFLOW.md                       # Internal agent discipline and workflow rules
├── .gitignore                           # Protects secrets, local DBs, build artifacts, and docs/reference/
├── .env.example                         # Environment variable template for PC Gateway
├── README.md                            # Project documentation (aligned with Report Chapter 6)
├── firmware/
│   ├── test_hardware/src/               # Hardware verification firmware (Gate 2)
│   └── yolouno_node/
│       ├── include/config.example.h     # Wi-Fi 2.4GHz credential template
│       └── src/                         # Production Yolo:UNO ESP32-S3 firmware (Gate 2)
├── gateway/
│   └── data/                            # Local SQLite WAL database directory (DB files gitignored)
├── ai/
│   ├── data/                            # Real DHT20 datasets collected at Gate 3
│   └── models/                          # Trained RandomForest models (*.joblib tracked in Git)
├── coreiot/                             # Exported CoreIOT Dashboard & RuleChain JSON files (T11)
└── docs/
    ├── charts/                          # Experimental measurement charts for Report Chapter 4
    └── reference/                       # Local course templates (gitignored)
```

## Environment Requirements
> _Placeholder — to be finalized across Gate 1 (Python Gateway & `requirements.txt`) and Gate 2 (PlatformIO / ESP32-S3 toolchain)._

- **Host OS:** Windows 10/11 (Desktop PC primary; Laptop backup supported via Git + `requirements.txt` + tracked `ai/models/*.joblib`)
- **Python:** Python 3.x + `pip`
- **Firmware Toolchain:** PlatformIO (`espressif32@6.9.0`, Arduino framework, `esp32-s3-devkitc-1`)
- **Hardware:** Yolo:UNO (ESP32-S3), DHT20 Grove I2C sensor (`0x38`), USB-C data cable, 2.4GHz Wi-Fi hotspot

## Setup Instructions
> _Placeholder — detailed setup commands for `.env`, `requirements.txt`, `config.h`, and CoreIOT provisioning will be documented in Gates 1–3._

1. Copy `.env.example` to `.env` and fill in your CoreIOT Gateway Access Token and serial parameters.
2. Copy `firmware/yolouno_node/include/config.example.h` to `firmware/yolouno_node/include/config.h` and configure your 2.4GHz Wi-Fi credentials.
3. Install Python dependencies (Gate 1) and flash verified firmware via PlatformIO (Gate 2).

## Run Instructions
> _Placeholder — exact commands to launch `gateway/gateway_service.py`, `gateway/web_app.py`, AI training scripts, and verification routines will be added in Gates 1–3._
