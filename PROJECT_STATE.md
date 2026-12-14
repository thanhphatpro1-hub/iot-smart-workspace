# PROJECT_STATE.md — Living Project State Tracker

> **Cập nhật lần cuối:** `2026-12-14` (Gate 4A-2 Completed — READY FOR HARDWARE EXECUTION: Gate 2B → 3B → 4B)
> **Ghi chú:** Mọi thông số dưới đây được đo trực tiếp từ terminal thực tế trên máy phát triển.

---

## 1. Môi trường Phát triển Chính & Chế độ Dự phòng Laptop
- **Máy phát triển chính:** `Desktop PC — D:\AntiGravity\iot-smart-workspace`
- **GitHub Remote (`origin`):** `https://github.com/thanhphatpro1-hub/iot-smart-workspace.git` (nhánh `main`)
- **Chế độ dự phòng Laptop:**
  - Đã khóa `requirements.txt` (`50` dòng package từ `.venv` Python `3.15.2`) ở Gate 1A để tái lập nhanh trên Laptop dự phòng.
  - Theo dõi `ai/models/*.joblib` trong Git (`!ai/models/*.joblib` đã khóa trong `.gitignore`).
  - Dùng Wi-Fi Hotspot 2.4GHz từ điện thoại cho `Yolo:UNO` (`T07`) để chuyển đổi liền mạch giữa Desktop PC và Laptop mà không phải đổi cấu hình mạng nhiều lần.

---

## 2. Kết quả Đo Công cụ & Thư viện Thực tế trên Máy (Gate 0 → Gate 2A)

| Công cụ / Môi trường | Đường dẫn / Nguồn thực tế | Phiên bản / Kết quả thực tế | Trạng thái |
|---|---|---|---|
| **OS** | Local Host (`Win32_OperatingSystem`) | `Microsoft Windows 10 Pro (Version 10.0.19045, Build 19045)` | PASS |
| **Workspace Path** | `Get-Location` | `D:\AntiGravity\iot-smart-workspace` | PASS |
| **Python & `.venv`** | `D:\AntiGravity\iot-smart-workspace\.venv\Scripts\python.exe` | `Python 3.15.2` (toàn bộ 9 thư viện cốt lõi cài thành công bằng prebuilt wheel `cp315-win_amd64`, exit `0`) | PASS |
| **Pip (`.venv`)** | `.venv\Scripts\pip.exe` | `pip 26.2.2` (`requirements.txt` đã khóa `50` dòng package) | PASS |
| **Core Python Libraries (`.venv`)** | `importlib.metadata` | `paho-mqtt==2.2.0`, `pyserial==3.5`, `python-dotenv==1.2.4`, `streamlit==1.68.0`, `pandas==3.1.2`, `scikit-learn==1.10.0`, `joblib==1.6.0`, `matplotlib==3.11.2`, `python-docx==1.2.0` | PASS |
| **Git (`git`)** | `C:\Program Files\Git\cmd\git.exe` | `git version 2.56.1.windows.1` (`user.name=thanhphatpro1-hub`, `user.email=thanhphatpro1@gmail.com`) | PASS |
| **Git `.gitignore` Check** | `git check-ignore` | Chặn đủ `.env`, `config.h`, `*.db*`, `.venv/`, `docs/reference/`, `docs/output/`, `docs/guides/`, `~$*.docx`; giữ `ai/models/*.joblib` | PASS |
| **VS Code (`code`)** | `C:\Users\GBC\AppData\Local\Programs\Microsoft VS Code\bin\code.cmd` | `1.149.0 (fd90a6deb021003d28f232fd2199a70348aa3d28, x64)` | PASS |
| **PlatformIO CLI (`pio`)** | `C:\Users\GBC\.platformio\penv\Scripts\pio.exe` *(chưa nằm trong PATH hệ thống)* | `PlatformIO Core, version 6.2.0` (`espressif32@6.9.0`, `framework-arduinoespressif32@3.20017.241212`) | PASS |

### Kết quả Kiểm thử Tự động Gate 1A (`.venv`)
- `gateway/test_gate1.py`: **5/5 PASSED, 0 FAILED**
  1. SQLite WAL & Schema Lock: `journal_mode=wal`; 3/3 bảng (`telemetry`, `events`, `command_queue`) khớp 100% `PROJECT_SPEC.md`.
  2. JSON Contracts: 7/7 cấu trúc Serial RX/TX/ACK & MQTT Connect/Telemetry/RPC In & Out khớp từng key.
  3. SQLite WAL Concurrency: 2 threads đọc/ghi song song (60 writes + 60 read batches), `0` lỗi lock.
  4. Offline Mock 12 Loops + Command Queue: `telemetry=12`, `events(Warning=1, Anomaly=1)`, `cmd#1=DONE (latency=12.34ms)`.
  5. Syntax & Isolation: `py_compile` PASS cho 6/6 file trong `gateway/`; `web_app.py` xác nhận không import `serial`/`paho`.
- Streamlit Smoke Check (`gateway/web_app.py`):
  - `AppTest` với DB có dữ liệu thực + bấm `Turn LED ON`: **PASS** (`0` exceptions, `5` metrics, đẩy lệnh vào `command_queue` thành công).
  - Headless server (`streamlit run --server.headless true --server.port 8509`): **PASS** (`/_stcore/health` trả `HTTP 200 ok`, dừng sạch).

### Kết quả Kiểm chứng Live CoreIOT MQTT Gate 1B (`.venv`)
- Kiểm tra `.env` cục bộ (gitignored): `COREIOT_GATEWAY_TOKEN` ở trạng thái `CONFIGURED (length=20)` (che hoàn toàn nội dung).
- Kiểm thử hồi quy `gateway/test_gate1.py` sau khi thêm `--max-samples N`: **5/5 PASSED, 0 FAILED**.
- Chạy live `gateway/gateway_service.py --max-samples 12` tới `app.coreiot.io:1883` (`MOCK_MODE=true`):
  - Kết nối MQTT thành công (`rc=0, reason=Success`).
  - Publish `v1/gateway/connect` (`{"device": "YoloUNO-Node-01"}`) xác nhận QoS 1 `PUBACK`; subscribe `v1/gateway/rpc` (`rc=0`).
  - Gửi thành công **12/12** gói `v1/gateway/telemetry` (`mqtt=OK`, QoS 1 `PUBACK`, `e2e` ~181.7–288.7ms, thoát sạch với `exit 0`).
  - Trường `ts` đúng **13 chữ số** (`1797219756477`..`1797219782212`); phân bố `ai_label`: `Normal=8`, `Warning=2`, `Anomaly=2`.
- Đối chiếu SQLite `gateway/data/iot_local.db` (`journal_mode=wal`): `telemetry=12` dòng, `events=2` dòng (`Warning=1`, `Anomaly=1`).

### Kết quả Cập nhật Gate 1C-1 (`.venv`)
- Cập nhật `PROJECT_SPEC.md` (Mục 7.8, tuân thủ Rule 2 Anti-Desync trước khi sửa code): bổ sung nhánh RPC chỉ-đọc `getLed` / `getValue` trả `{"device": "YoloUNO-Node-01", "id": <id>, "data": <true|false>}` trên `v1/gateway/rpc`, giữ nguyên 100% hợp đồng `setLed`, Serial, Telemetry và SQLite.
- Cập nhật `gateway/gateway_service.py`: xử lý tức thời `getLed`/`getValue` từ trạng thái LED trong bộ nhớ (không đẩy vào `command_queue`, không gây deadlock Paho callback thread).
- Kiểm thử `gateway/test_gate1.py`: **6/6 PASSED, 0 FAILED** (bao gồm bài test #6 xác thực `getLed`/`getValue` trả đúng `bool` và không ghi `command_queue`).
- Tạo 2 script khởi chạy 1-click trên Windows: `run_gateway.bat` (843 bytes) và `run_webapp.bat` (696 bytes, `--server.port 8501`).

### Kết quả Kiểm toán CoreIOT & Nâng cấp UI Streamlit Gate 1C-2 (`IN_PROGRESS_COREIOT_RPC_FIX`)
- **Chuẩn hóa tên & Bảo mật `coreiot/*.json`:** Đổi tên `workspace_monitoring_dashboard.json` → `coreiot/workspace_dashboard.json` (giữ nguyên nội dung gốc); cả `workspace_dashboard.json` (29,901 ký tự) và `workspace_anomaly_rulechain.json` (5,203 ký tự) đều xác nhận `contains_gateway_token=False` (không chứa token/mật khẩu). Chưa commit 2 file JSON vào Git do phát hiện 2 lỗi cấu hình cần sửa trên CoreIOT.
- **Kiểm toán `coreiot/workspace_dashboard.json` (CoreIOT v4.3.1.9):**
  - Title: `'Workspace Monitoring Dashboard'`, Entity Alias: `'WorkspaceNode'` (`0feebb32-76da-8dbc-61d6-09280bb01cfe` → DEVICE `6692ca90-f770-11f1-b388-77df9057c5d1`), 4 widgets (`time_series_chart`, `entities_table`, `alarms_table`, `switch_control` `'LED Control'`).
  - **Root cause lỗi RPC Switch:** Tại `configuration.widgets.d86083ce-648e-62e7-25f1-1b79497e0810.config.settings`, trường `setValueMethod = 'setValue'` (mặc định của CoreIOT) thay vì `'setLed'`, khiến Gateway từ chối lệnh. `getValueMethod = 'getValue'` (đã tương thích với Gateway Gate 1C-1), `retrieveValueMethod = 'rpc'`, `requestTimeout = 5000`.
- **Kiểm toán `coreiot/workspace_anomaly_rulechain.json`:**
  - 5 nodes (`Forward to Root`, `Filter Telemetry`, `Check Anomaly Threshold`, `Raise Workspace Alarm`, `Clear Workspace Alarm`), 7 connections.
  - Script TBEL trong `Check Anomaly Threshold`: `return (msg.temperature != null && msg.temperature >= 35) || (msg.humidity != null && msg.humidity >= 80) || msg.ai_label == 'Anomaly';`.
  - **Root cause lỗi Alarm không tự Clear:** `Raise Workspace Alarm` đặt `alarmType = 'Workspace Anomaly Alert'` (`CRITICAL`), nhưng `Clear Workspace Alarm` để mặc định `alarmType = 'General Alarm'` (`exact_eq=False`), nên khi nhánh `False` chạy, alarm `'Workspace Anomaly Alert'` không bao giờ được clear.
- **Kiểm toán SQLite `gateway/data/iot_local.db` (read-only):**
  - `telemetry`: `346` dòng (`Normal=211`, `Warning=68`, `Anomaly=67`).
  - `events`: `68` dòng (`CRITICAL/Anomaly=34`, `WARNING/Warning=34`).
  - `command_queue`: `2` dòng (`source='local_web'`, `status='DONE'`, `count=2`, `min=5.806ms`, `mean=9.154ms`, `max=12.502ms`; `coreiot_rpc=0` do lỗi `setValue`).
- **Nâng cấp UI Streamlit (`.streamlit/config.toml` & `gateway/web_app.py`):**
  - Áp dụng Light Engineering Theme (`base="light"`, `primaryColor="#0F4C81"`, `toolbarMode="minimal"`), bố cục 3 tầng tinh gọn, không emoji/gradient/nhãn môn học, giữ nguyên tuyệt đối SQLite-only.
  - Kiểm thử: `gateway/test_gate1.py` **6/6 PASSED**, `AppTest` **PASS** (`0` exceptions, `2` bảng lệnh & sự kiện, `Export CSV=True`, click `Turn LED ON` ghi ngay `command_queue`), headless `/_stcore/health` **HTTP 200 ok** (`0` warnings về `config.toml`).

### Kết quả Xác thực Lần cuối & Chốt Gate 1 (Gate 1C-3 — `COMPLETED`)
- **Chuẩn hóa & Kiểm toán `coreiot/workspace_dashboard.json`:** Đã chuẩn hóa tên từ `workspace_monitoring_dashboard.json` → `coreiot/workspace_dashboard.json` (xóa bản trùng tên dài, `29,899` chars, `4` widgets); xác nhận **`setValueMethod = 'setLed'`**, `getValueMethod = 'getValue'`, `retrieveValueMethod = 'rpc'`, `requestTimeout = 5000`, `contains_gateway_token = False` (**PASS**).
- **Kiểm toán `coreiot/workspace_anomaly_rulechain.json`:** `5` nodes (`5,213` chars); xác nhận `Raise Workspace Alarm` (`CRITICAL`) và `Clear Workspace Alarm` khớp tuyệt đối **`alarmType = 'Workspace Anomaly Alert'`** (`len=23`, `exact_eq = True`), `contains_gateway_token = False` (**PASS**).
- **Kiểm toán SQLite `gateway/data/iot_local.db` (read-only, sau chạy live 2 chiều):**
  - `telemetry`: tổng **`407`** dòng (`Normal=248`, `Warning=80`, `Anomaly=79`).
  - `events`: tổng **`80`** dòng (`CRITICAL/Anomaly=40`, `WARNING/Warning=40`).
  - `command_queue`: tổng **`7`** dòng — cả 2 nguồn điều khiển đều đạt `DONE`:
    - `source='coreiot_rpc'`, `status='DONE'`: **`5`** lệnh (`min=6.850ms`, `mean=10.198ms`, `max=13.687ms`).
    - `source='local_web'`, `status='DONE'`: **`2`** lệnh (`min=5.806ms`, `mean=9.154ms`, `max=12.502ms`).
- **Hồi quy `gateway/test_gate1.py`:** **6/6 PASSED, 0 FAILED** (không sửa đổi mã nguồn `gateway/`).
- **Chốt mốc Gate 1:** Toàn bộ hạng mục Gate 1 (`Gate 1A` + `Gate 1B` + `Gate 1C-1/2/3`) đã đạt `COMPLETED`, sẵn sàng chuyển sang **Gate 2** (lưu ý cài đặt PlatformIO trước khi build/flash Yolo:UNO).

### Kết quả Xây dựng & Biên dịch Firmware Gate 2A (`IN_PROGRESS_AWAITING_HARDWARE`)
- **PlatformIO CLI (`pio`):** Xác nhận tồn tại tại `C:\Users\GBC\.platformio\penv\Scripts\pio.exe` — `PlatformIO Core, version 6.2.0`.
- **Build `firmware/test_hardware` (`pio run -d firmware/test_hardware`):** **SUCCESS** (`279.36s` lần đầu tải nền tảng `espressif32@6.9.0` + toolchain), `RAM: 5.8% (19,048 / 327,680 bytes)`, `Flash: 8.4% (281,213 / 3,342,336 bytes)`, thư viện: `Adafruit NeoPixel@1.16.0`, `Wire@2.0.0`.
- **Build `firmware/yolouno_node` (`pio run -d firmware/yolouno_node`):** **SUCCESS** (`34.21s`), `RAM: 13.9% (45,544 / 327,680 bytes)`, `Flash: 22.9% (764,161 / 3,342,336 bytes)`, thư viện: `ArduinoJson@7.4.3`, `DHT20@0.3.3`, `Adafruit NeoPixel@1.16.0`, `WebServer@2.0.0`, `WiFi@2.0.0`, `Wire@2.0.0`.
- **Đối chiếu hợp đồng JSON (C++ ↔ Python) & On-Device Web Server (`T07`):**
  - Khớp 11/11 key (`seq`, `temp`, `hum`, `led`, `ip`, `ts_ms`, `cmd`, `setLed`, `value`, `req_id`, `ack_id`), xác nhận `0` log rác không phải JSON trên `Serial` ở `yolouno_node`.
  - Đủ các route `/`, `/api/status`, `/api/led`, `/led/on`, `/led/off`; Wi-Fi 2.4GHz non-blocking (`0.0.0.0` khi chưa kết nối, không chặn luồng Serial).
- **Bảo mật & Hồi quy:** Đã tạo `firmware/yolouno_node/include/config.h` cục bộ (placeholder) và xác nhận `git check-ignore` chặn cả `config.h` lẫn `firmware/*/.pio/`; hồi quy `gateway/test_gate1.py` đạt **6/6 PASSED**.

### Kết quả Xây dựng & Kiểm thử Khô Pipeline AI + Benchmark Gate 3A (`COMPLETED`)
- **Đồng bộ Model `anomaly_rf.joblib` ↔ `gateway/ai_engine.py`:** `ai/train_model.py` xuất trực tiếp đối tượng `RandomForestClassifier(n_estimators=100, max_depth=8, random_state=42)` huấn luyện trên `pd.DataFrame` đúng thứ tự 4 cột `["temperature", "humidity", "delta_temp", "delta_hum"]` với 3 nhãn chuỗi `Normal`/`Warning`/`Anomaly` — nạp trực tiếp bởi `AIEngine` (`engine_mode="rf_model"`, không cần sửa `ai_engine.py`).
- **Bộ công cụ AI & Benchmark mới tạo:** `ai/__init__.py`, `ai/collect_data.py` (đọc SQLite WAL chống xung đột COM, chặn MOCK mặc định, reset `delta` đầu mỗi pha, hỗ trợ append/resume), `ai/train_model.py` (80/20 stratified, đo latency 1000 lần, xuất 3 biểu đồ 300 DPI), `gateway/benchmark.py` (Table 4.1 + packet loss tự tách phiên reset + 3 biểu đồ 300 DPI), `ai/test_gate3_pipeline.py`.
- **5 script 1-click `.bat` phòng lab:** `flash_test_hardware.bat`, `flash_yolouno.bat` (cảnh báo placeholder SSID trong `config.h`), `run_collect_data.bat`, `run_train_ai.bat`, `run_benchmark.bat` (tự dò `pio` trong PATH / `%USERPROFILE%\.platformio\penv\Scripts\pio.exe` và `.venv\Scripts\python.exe`).
- **Kết quả chạy khô `ai/test_gate3_pipeline.py` (trong `TemporaryDirectory`):** **6/6 PASSED, 0 FAILED** — thu 180 mẫu sạch (chặn 5 mẫu MOCK), train `acc=100.00%`, `model=123.75KB`, `inf_mean=16.8011ms (n=1000)`, tích hợp `AIEngine` ở chế độ `rf_model` dự đoán đúng 3/3 lớp (`Normal`, `Warning`, `Anomaly`), sinh đủ 6 file PNG 300 DPI + `benchmark_summary.md` (Table 4.1).
- **Data Integrity & Hồi quy:** Xác nhận `ai/data/`, `ai/models/`, `docs/charts/` chỉ chứa `.gitkeep` (0 file giả lập rò rỉ); hồi quy `gateway/test_gate1.py` đạt **6/6 PASSED**.

### Kết quả Sinh Sơ đồ Kỹ thuật & Công cụ Tạo Báo cáo Tự động Gate 4A-1 (`COMPLETED`)
- **Bảo toàn Template gốc (`docs/reference/IoTReport_Template.docx`):** Giữ nguyên vẹn `60,106` bytes, `LastWriteTime = 12/13/2026 9:26:38 PM`, `SHA-256 = 4c00d7fc6208060825a242ef5ca2e7f29cdcf52beedec9be28e460b3232fd112` (chỉ đọc để copy, không sửa đổi).
- **4 Sơ đồ kỹ thuật 300 DPI (`docs/generate_diagrams.py` → `docs/diagrams/*.png`, tracked trong Git):**
  - `fig2_1_overall_architecture.png`: `4089×2079 px`, `639,850` bytes (`624.9 KB`)
  - `fig2_2_functional_decomposition.png`: `4179×2199 px`, `470,272` bytes (`459.2 KB`)
  - `fig3_1_wiring_diagram.png`: `3789×1899 px`, `424,342` bytes (`414.4 KB`)
  - `fig3_2_firmware_flowchart.png`: `3699×2499 px`, `505,338` bytes (`493.5 KB`)
- **Công cụ sinh báo cáo tự động (`docs/build_report.py` + `docs/report_metadata.json`):**
  - Xuất bản thảo `docs/output/IoTReport_Draft_Gate4A.docx` (`1,930.4 KB`, `196` paragraphs, `13` tables, `doc.inline_shapes = 4`, tổng ảnh `<wp:inline>` / `word/media/` = `5` gồm logo HCMUT trang bìa dạng `mc:AlternateContent` + 4 sơ đồ kỹ thuật; giữ nguyên trường Word TOC).
  - Kiểm toán tự động `python-docx`: **PASS 100%** — đủ `8` mục đầu cấp (`CHAPTER 1`–`CHAPTER 6`, `REFERENCES`, `APPENDIX`), `0` đoạn hướng dẫn mẫu còn sót, `Sec 2.5 = 'Not used'`, `Sec 3.3 = 'Not implemented'`, `Sec 3.6.3 = 'Not implemented'`, đủ `7/7` trích dẫn IEEE `[1]`–`[7]` trong thân bài & `REFERENCES`, `Table A` đúng `8` mã `Yes` (`T07, T08, T09, T10, T11, T12, T13, T15`) & `T01 = No`, `Table B` đúng `1` mã `Yes` (`N06`).
  - **Trung thực dữ liệu (`38` mốc `[PENDING_...]` chờ Gate 2B/3B/4B):** Gate 2B (`5` ảnh mạch thật & giao diện thực tế), Gate 2B/3B (`2` trạng thái triển khai kết hợp), Gate 3B (`21` số liệu AI & Table 4.1 / biểu đồ thực nghiệm), Gate 4B (`10` link & timestamp Video Demo).
- **Bảo mật & Hồi quy:** Đã thêm `docs/output/` vào `.gitignore` (xác nhận `git check-ignore` chặn `IoTReport_Draft_Gate4A.docx`); hồi quy `gateway/test_gate1.py` đạt **6/6 PASSED** và `ai/test_gate3_pipeline.py` đạt **6/6 PASSED** (0 file giả trong `ai/data/`, `ai/models/`, `docs/charts/`).

### Kết quả Hoàn thiện Metadata, Thanh lọc AI-Slop & Kiểm toán Tiền-Phần-Cứng Gate 4A-2 (`COMPLETED — READY FOR HARDWARE EXECUTION`)
- **Metadata sinh viên thật (`docs/report_metadata.json`):** Điền `class_code="CC02"`, `group_code="2352894"`, `group_display="SOLO (2352894)"`, `student_name="NGUYỄN THÀNH PHÁT"`, `student_id="2352894"`, `student_email="phat.nguyenpro@hcmut.edu.vn"`; giữ nguyên các mốc `[PENDING_VIDEO_...]` khớp 6 clip demo.
- **Logic tên file thông minh (`docs/build_report.py`):** Tự động xuất `docs/output/CC02_2352894_IoTReport_Draft_Gate4A.docx` (`1,931.5 KB`, `200` paragraphs, `14` tables, `5/5` ảnh `word/media/image1..5.png`, giữ TOC, đã xóa bản cũ `IoTReport_Draft_Gate4A.docx`) khi còn mốc `[PENDING_...]`, và tự chuyển sang `CC02_2352894_IoTReport.docx` khi Gate 4B hoàn tất 0 mốc pending. Trang bìa hiển thị `Class: CC02 – Group: SOLO (2352894)`, bảng phân công `100%` SOLO.
- **Triệt tiêu "AI Slop":** Quét tự động phát hiện `4` từ blacklist trước sửa (`seamless` × 4 trong `docs/build_report.py`; `0` trong `README.md`) → sau sửa đạt **`0` từ AI-slop** trên toàn bộ `CC02_2352894_IoTReport_Draft_Gate4A.docx`, `docs/build_report.py` và `README.md`.
- **Đối chiếu 100% `Project_Annoucement_IoT.pdf`:** Bổ sung Mục `2.7. Reused Platforms/Libraries vs. Self-Developed Components` + `Table 2.3` (khớp Mục 2 đề bài); xác nhận `Table A` (`8` Yes: `T07–T13, T15`; `T01=No`), `Table B` (`N06=Yes`), `6` chương đủ tiểu mục, `7/7` trích dẫn IEEE `[1]`–`[7]`, `0` rác mẫu, `38` mốc `[PENDING_...]` trung thực (`Gate2B=5`, `Gate2B_3B=2`, `Gate3B=21`, `Gate4B_Video=10`), và **Appendix C** minh bạch.
- **Codebase Hygiene Audit (47 file tracked):** Kiểm tra `13` file Python, `3` file C++/header, `7` script `.bat`: phát hiện & xóa `1` unused import (`Rectangle` trong `docs/generate_diagrams.py`), `0` dead functions, `0` TODO/FIXME rác; đồng bộ 100% cây thư mục & lệnh chạy giữa `README.md` và Chương 6 báo cáo.
- **Tài liệu nội bộ quay Demo & Vấn đáp (gitignored):** Đã thêm `docs/guides/` vào `.gitignore` (`git check-ignore` PASS) và tạo cục bộ `docs/guides/DEMO_RECORDING_CHECKLIST.md` (6 clip + CapCut + bảng điền timestamp + 5 ảnh cần chụp) cùng `docs/guides/ORAL_EXAM_GUIDE.md` (tóm tắt 60s + giải mã luồng + 12 câu vấn đáp trọng tâm).
- **Hồi quy:** `gateway/test_gate1.py` **6/6 PASSED**, `ai/test_gate3_pipeline.py` **6/6 PASSED**.

---

## 3. Trạng thái Thư mục `docs/reference/`
- **Đường dẫn:** `D:\AntiGravity\iot-smart-workspace\docs\reference\`
- **Trạng thái Git:** Được bỏ qua bởi rule `docs/reference/` trong `.gitignore` (nguyên vẹn, không sửa/xóa/di chuyển).
- **Danh sách file thực tế tìm thấy (2 file):**
  1. `IoTReport_Template.docx` (`60,106` bytes)
  2. `Project_Annoucement_IoT.pdf` (`181,804` bytes)

---

## 4. Bảng Tiến độ Gate (`Gate 0` → `Gate 4`)

| Gate | Mô tả mục tiêu | Trạng thái | Ngày cập nhật | Commit Hash |
|---|---|---|---|---|
| **Gate 0** | Pre-Flight, khảo sát môi trường, khởi tạo repo, khóa `PROJECT_SPEC`, `PROJECT_STATE`, `AG_WORKFLOW` & template bảo mật | `COMPLETED` | `2026-12-13` | `465bdfa` |
| **Gate 1A** | Kiểm chứng Python 3.15.2 (`.venv`, `requirements.txt`), dựng PC Gateway (`db.py`, `ai_engine.py`, `gateway_service.py`, `web_app.py`), bộ test `test_gate1.py` | `COMPLETED` | `2026-12-14` | `e8e22ec` |
| **Gate 1B** | Gắn GitHub remote `origin`, thêm `--max-samples N`, kiểm chứng Live CoreIOT MQTT (`app.coreiot.io:1883`, `T08`, `T15`) & đồng bộ nhánh `main` | `COMPLETED` | `2026-12-14` | `7c90c70` |
| **Gate 1C-1** | Bổ sung RPC chỉ-đọc `getLed`/`getValue` tương thích CoreIOT Switch Control (`T11`) & tạo script 1-click `run_gateway.bat`, `run_webapp.bat` | `COMPLETED` | `2026-12-14` | `8ac6498` |
| **Gate 1C-2** | Kiểm toán JSON CoreIOT & SQLite, nâng cấp UI Streamlit sang Light Engineering Theme | `COMPLETED` | `2026-12-14` | `ecffe1d` |
| **Gate 1C-3 (Gate 1 Final)** | Xác thực `setValueMethod='setLed'`, `alarmType` Raise/Clear khớp 100%, bằng chứng `coreiot_rpc=DONE` & `local_web=DONE`, chốt **Gate 1 = COMPLETED** | `COMPLETED` | `2026-12-14` | `beb7693` |
| **Gate 2** | **Gate 2A:** Đã build thành công `test_hardware` & `yolouno_node` (`T07`); **Gate 2B:** Chờ cắm mạch Yolo:UNO + DHT20 thật để nạp & xác thực COM/I2C/LED/Wi-Fi | `IN_PROGRESS_AWAITING_HARDWARE` | `2026-12-14` | `331f356` |
| **Gate 3A** | Xây dựng & kiểm thử khô toàn tuyến AI (`collect_data.py`, `train_model.py`), Benchmark Chương 4 (`benchmark.py`), `test_gate3_pipeline.py` & 5 script lab `.bat` | `COMPLETED` | `2026-12-14` | `71fa305` |
| **Gate 3B** | Thu 360 mẫu thật từ cảm biến DHT20, huấn luyện & lưu `ai/models/anomaly_rf.joblib` thật, chạy benchmark thực nghiệm Chương 4 | `PENDING` | `-` | `-` |
| **Gate 4A-1** | Sinh 4 sơ đồ kỹ thuật 300 DPI (`docs/diagrams/*.png`), tạo `report_metadata.json` & công cụ tự động sinh báo cáo 6 chương (`docs/build_report.py`), kiểm toán bản thảo `.docx` | `COMPLETED` | `2026-12-14` | `fc43806` |
| **Gate 4A-2** | Điền metadata thật (`CC02_2352894`), triệt tiêu AI-slop (`4 -> 0`), bổ sung Mục `2.7` Reused vs. Self-Developed, hygiene audit codebase & tạo `docs/guides/` (gitignored) | `COMPLETED — READY FOR HARDWARE EXECUTION (Gate 2B -> 3B -> 4B)` | `2026-12-14` | `HEAD (Gate 4A-2 commit; backfill hash ở Gate 2B/4B)` |
| **Gate 4B** | Ghép ảnh mạch thật, kết quả AI & benchmark Chương 4 thật (`docs/charts/`), điền link & timestamp Video Demo, cập nhật TOC và xuất `CC02_2352894_IoTReport.pdf` nộp cuối cùng | `PENDING` | `-` | `-` |

---

## 5. Thông số Phần cứng Xác thực & Danh sách File Đang Hoạt động

### 5.1. Bảng Thông số Phần cứng Xác thực
| Tham số phần cứng | Giá trị xác thực thực tế | Trạng thái |
|---|---|---|
| **COM Port** | `PENDING_GATE_2` | PENDING |
| **DHT20 I2C Address** | `PENDING_GATE_2` *(dự kiến `0x38` trên `SDA=GPIO11, SCL=GPIO12`)* | PENDING |
| **LED Pin** | `PENDING_GATE_2` *(dự kiến NeoPixel `GPIO45` / D13 `GPIO48`)* | PENDING |
| **Wi-Fi Mode** | `PENDING_GATE_2` *(bắt buộc 2.4GHz, ưu tiên Hotspot điện thoại)* | PENDING |

### 5.2. Danh sách File Đang Hoạt động trong Repo (Tracked)
- `PROJECT_SPEC.md` — Đặc tả kiến trúc & schema khóa cứng (Single Source of Truth)
- `PROJECT_STATE.md` — Trạng thái sống của dự án
- `AG_WORKFLOW.md` — 6 quy tắc vận hành kỷ luật nội bộ của AG
- `requirements.txt` — 50 dòng thư viện Python đã khóa cho `.venv` (Desktop PC & Laptop dự phòng)
- `.gitignore` — Luật chặn bí mật, `.venv/`, DB cục bộ, artifacts, `docs/reference/`, `docs/output/`, `docs/guides/`, giữ `ai/models/*.joblib`
- `.env.example` — Template biến môi trường cho PC Gateway (file `.env` thật nằm cục bộ, gitignored)
- `.streamlit/config.toml` — Cấu hình Light Engineering Theme (`#0F4C81`, `toolbarMode="minimal"`) cho Streamlit Web App
- `run_gateway.bat` — Script 1-click Windows chạy PC Gateway Service (`.venv`, kiểm tra `.env`)
- `run_webapp.bat` — Script 1-click Windows chạy Local Streamlit Web App trên cổng `8501` (`.venv`)
- `flash_test_hardware.bat` — Script 1-click nạp `firmware/test_hardware` & tùy chọn mở Serial Monitor `115200`
- `flash_yolouno.bat` — Script 1-click nạp `firmware/yolouno_node` (kiểm tra & cảnh báo `config.h`)
- `run_collect_data.bat` — Script 1-click chạy `ai/collect_data.py` thu mẫu DHT20 qua SQLite WAL
- `run_train_ai.bat` — Script 1-click chạy `ai/train_model.py` huấn luyện RF & xuất 3 biểu đồ 300 DPI
- `run_benchmark.bat` — Script 1-click chạy `gateway/benchmark.py` xuất bảng Table 4.1 & 3 biểu đồ 300 DPI
- `README.md` — Tài liệu dự án chuẩn Chương 6 báo cáo (đã bổ sung hướng dẫn `.venv`, script 1-click, Gateway & Streamlit)
- `gateway/__init__.py` — Khai báo package `gateway`
- `gateway/db.py` — Lớp quản trị SQLite WAL (`telemetry`, `events`, `command_queue`)
- `gateway/ai_engine.py` — Mô-đun suy luận AI (`T09`: plugin `RandomForestClassifier` + `fallback_rule`)
- `gateway/gateway_service.py` — Tiến trình Gateway độc quyền Serial/Mock, AI, SQLite WAL & CoreIOT MQTT (`T08`, `T09`, `T15`)
- `gateway/web_app.py` — Giao diện Web App cục bộ Streamlit chỉ đọc/ghi SQLite (`T10`, `N06`)
- `gateway/benchmark.py` — Công cụ thống kê Chương 4 (Table 4.1) & sinh 3 biểu đồ thực nghiệm 300 DPI
- `gateway/test_gate1.py` — Bộ kiểm thử tự động Gate 1 (6/6)
- `gateway/data/.gitkeep` — Thư mục giữ chỗ dữ liệu SQLite cục bộ (`*.db*` gitignored)
- `firmware/test_hardware/platformio.ini` — Cấu hình PlatformIO (`espressif32@6.9.0`, USB CDC) kiểm thử phần cứng
- `firmware/test_hardware/src/main.cpp` — Firmware quét I2C (`0x38` trên GPIO11/12) và kiểm thử LED `GPIO48` & NeoPixel `GPIO45`
- `firmware/test_hardware/src/.gitkeep` — Thư mục giữ chỗ firmware kiểm thử phần cứng
- `firmware/yolouno_node/platformio.ini` — Cấu hình PlatformIO firmware chính thức (`ArduinoJson`, `DHT20`, `Adafruit NeoPixel`)
- `firmware/yolouno_node/include/config.example.h` — Template thông tin Wi-Fi 2.4GHz cho Yolo:UNO (`config.h` cục bộ bị gitignore)
- `firmware/yolouno_node/src/main.cpp` — Firmware chính thức Yolo:UNO: DHT20 + Serial JSON 2 chiều + On-device Web Server (`T07`)
- `firmware/yolouno_node/src/.gitkeep` — Thư mục giữ chỗ firmware chính thức
- `ai/__init__.py` — Khai báo package `ai`
- `ai/collect_data.py` — Công cụ thu mẫu DHT20 3 pha qua SQLite WAL (chống xung đột COM, chặn MOCK mặc định)
- `ai/train_model.py` — Huấn luyện `RandomForestClassifier`, đo inference latency 1000 lần & xuất 3 biểu đồ 300 DPI
- `ai/test_gate3_pipeline.py` — Bộ kiểm thử khô toàn tuyến Gate 3A chạy trong thư mục tạm
- `ai/data/.gitkeep` — Thư mục giữ chỗ tập dữ liệu huấn luyện DHT20 thật (Gate 3B)
- `ai/models/.gitkeep` — Thư mục lưu model AI thật (`*.joblib` được theo dõi Git)
- `coreiot/.gitkeep` — Thư mục lưu file export JSON Dashboard & RuleChain CoreIOT
- `coreiot/workspace_dashboard.json` — Export JSON Dashboard giám sát & điều khiển RPC (`setLed`/`getValue`) trên CoreIOT (`T11`)
- `coreiot/workspace_anomaly_rulechain.json` — Export JSON RuleChain tạo/tự động clear Alarm `'Workspace Anomaly Alert'` trên CoreIOT (`T11`)
- `docs/charts/.gitkeep` — Thư mục lưu biểu đồ đo đạc Chương 4 báo cáo
- `docs/generate_diagrams.py` — Script sinh 4 sơ đồ kỹ thuật chuẩn 300 DPI nền trắng vào `docs/diagrams/`
- `docs/build_report.py` — Công cụ tự động sinh báo cáo 6 chương chuẩn mẫu `IoTReport_Template.docx` (data-driven cho Gate 4A & Gate 4B)
- `docs/report_metadata.json` — Cấu hình thông tin trang bìa, liên kết nộp bài & mốc thời gian video demo
- `docs/diagrams/fig2_1_overall_architecture.png` — Sơ đồ kiến trúc tổng thể 4 lớp (300 DPI)
- `docs/diagrams/fig2_2_functional_decomposition.png` — Sơ đồ phân rã chức năng `F01–F06` (300 DPI)
- `docs/diagrams/fig3_1_wiring_diagram.png` — Sơ đồ đấu nối phần cứng Yolo:UNO + DHT20 Grove I2C (300 DPI)
- `docs/diagrams/fig3_2_firmware_flowchart.png` — Lưu đồ thực thi firmware không chặn của `YoloUNO-Node-01` (300 DPI)
