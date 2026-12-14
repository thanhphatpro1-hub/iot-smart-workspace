# PROJECT_SPEC.md — Single Source of Truth (Architectural Lock)

> **LOCK STATUS:** LOCKED AT GATE 0 (`2026-12-13`)
> Mọi thay đổi đối với key JSON, topic MQTT, lược đồ SQLite, tên thiết bị con, chân GPIO hoặc phạm vi công nghệ **bắt buộc phải được PM phê duyệt và cập nhật tại file này trước khi chỉnh sửa mã nguồn**.

---

## 1. Thông tin Đề tài
- **Tên đề tài:** Smart Workspace Microclimate & Anomaly Monitoring System
- **Học phần / Trường:** HCMUT IoT — Học kỳ 261
- **Giảng viên hướng dẫn:** TS. Nguyễn Hòa Hưng
- **Hình thức thực hiện:** SOLO

---

## 2. Môi trường Phát triển & Chế độ Dự phòng Laptop
- **Đường dẫn phát triển chính (Desktop PC):** `D:\AntiGravity\iot-smart-workspace`
- **Chế độ dự phòng Laptop (Portability):**
  - Duy trì `requirements.txt` đầy đủ từ Gate 1 trở đi.
  - Giữ các model AI đã huấn luyện `ai/models/*.joblib` được Git theo dõi (không ignore).
  - Ưu tiên sử dụng Hotspot 2.4GHz của điện thoại cho hạng mục `T07` để chuyển đổi mượt giữa Desktop PC và Laptop.
- **Tài liệu gốc phục vụ sinh báo cáo Gate 4 (`python-docx`):**
  - Đặt tại thư mục `docs/reference/` (bị bỏ qua bởi `.gitignore`, tuyệt đối không sửa, xóa, di chuyển hoặc commit).

---

## 3. Bảng Chốt Điểm, Mã Công Nghệ & Quy Chuẩn Báo Cáo

### 3.1. Công thức tính điểm
- **Công thức:** `min(8.0; Σ Technology) + Report (≤2.0) + min(1.0; Σ Advanced)` (tối đa **10.0 điểm**).

### 3.2. Phân loại Mã Công Nghệ
| Trạng thái | Mã công nghệ | Điểm | Ghi chú kỹ thuật |
|---|---|---|---|
| **Yes** | `T07` | 1.0 | Wi-Fi 2.4GHz trên Yolo:UNO (ưu tiên Hotspot điện thoại) |
| **Yes** | `T08` | 1.0 | Kết nối CoreIOT MQTT từ PC Gateway |
| **Yes** | `T09` | 1.0 | AI (`scikit-learn` `RandomForestClassifier`) trên PC Gateway |
| **Yes** | `T10` | 1.0 | Web Dashboard cục bộ bằng Streamlit (`gateway/web_app.py`) |
| **Yes** | `T11` | 1.0 | CoreIOT Device Profile riêng + Dashboard + RuleChain export JSON |
| **Yes** | `T12` | 1.0 | Tích hợp theo chuẩn chốt đề tài |
| **Yes** | `T13` | 0.5 | Tích hợp theo chuẩn chốt đề tài |
| **Yes** | `T15` | 2.0 | Tích hợp CoreIOT MQTT Gateway & RPC điều khiển hai chiều |
| **Tổng Technology (`Yes`)** | `T07, T08, T09, T10, T11, T12, T13, T15` | **8.5 / 8.0** | Đạt trần 8.0đ phần Technology |
| **Yes (Advanced)** | `N06` | **1.0** | Tính năng nâng cao tích hợp trong Streamlit / hệ thống |
| **No** | `T01` | 0.0 | Đọc DHT20 bằng C++ trên Yolo:UNO, **không dùng Tasmota** |
| **No** | `T02–T06, T14, N01–N05, N07` | 0.0 | Không triển khai |

### 3.3. Chuẩn CoreIOT cho `T11`
- Tạo riêng **01 Device Profile** cho `YoloUNO-Node-01` (không chỉ dùng profile `default`).
- Thiết kế Dashboard giám sát và điều khiển trên CoreIOT.
- Export file JSON của **Dashboard** và **RuleChain**, lưu vào thư mục `coreiot/`.

### 3.4. Chuẩn Báo cáo 6 Chương (khớp `IoTReport_Template.docx`)
- **Tên file PDF đầu ra:** `[ClassCode]_[GroupCode]_IoTReport.pdf`
- **Mục `2.5`:** Ghi chính xác `"Not used"`.
- **Mục `3.3` và `3.6.3`:** Ghi chính xác `"Not implemented"`.
- **Chương 1:** Có tối thiểu **5 trích dẫn theo chuẩn IEEE** (`≥ 5`).
- **Chương 4:** Có số liệu đo lặp lại gồm **Mean, Min, Max** kèm biểu đồ lưu trong thư mục `docs/charts/`.
- **Phụ lục (Appendix):** Có phần khai báo rõ mức độ sử dụng AI.

---

## 4. Phần Cứng & Cấu Hình PlatformIO (`Yolo:UNO ESP32-S3`)
- **Combo phần cứng:**
  - 01 mạch **Yolo:UNO (ESP32-S3)**
  - 01 cảm biến **DHT20 Grove I2C** (cáp 4 chân)
  - 01 cáp **USB-C truyền dữ liệu**
- **Cấu hình PlatformIO:**
  - `platform = espressif32@6.9.0`
  - `framework = arduino`
  - `board = esp32-s3-devkitc-1`
- **Cờ build bắt buộc (`build_flags`):**
  - `-DARDUINO_USB_MODE=1`
  - `-DARDUINO_USB_CDC_ON_BOOT=1`
- **Serial Baudrate:** `115200`
- **Cảm biến DHT20 (I2C Address `0x38`):**
  - Mặc định: `SDA = GPIO11`, `SCL = GPIO12` (`Wire.begin(11, 12)`).
- **LED tích hợp trên mạch:**
  - RGB NeoPixel: `GPIO45`
  - LED đơn D13: `GPIO48`
  - **Bắt buộc** xác thực thực tế bằng firmware kiểm thử `firmware/test_hardware` ở Gate 2 trước khi nạp firmware chính thức (`firmware/yolouno_node`).
- **Wi-Fi cho `T07`:** Bắt buộc dùng băng tần **2.4GHz** (ưu tiên Hotspot điện thoại).

---

## 5. Kiến Trúc PC Gateway Chống Xung Đột Cổng COM
Hệ thống PC Gateway chạy theo mô hình **2 tiến trình Python độc lập**, giao tiếp qua cơ sở dữ liệu SQLite dùng chung tại `gateway/data/iot_local.db` với chế độ WAL bắt buộc (`PRAGMA journal_mode=WAL;`):

1. **`gateway/gateway_service.py`:**
   - Độc quyền quản lý cổng USB Serial (hỗ trợ `MOCK_MODE=true/false`).
   - Thực thi suy luận AI (`T09`).
   - Duy trì kết nối CoreIOT MQTT (`T08`, `T15`).
   - Ghi telemetry/events vào SQLite và đọc/xử lý hàng đợi lệnh `command_queue`.
2. **`gateway/web_app.py`:**
   - Giao diện web cục bộ Streamlit (`T10`, `N06`).
   - **Chỉ đọc/ghi SQLite** (tuyệt đối không mở trực tiếp cổng COM / USB Serial).

---

## 6. Cấu Hình CoreIOT MQTT & Định Danh Thiết Bị
- **Broker:** `app.coreiot.io`
- **Port:** `1883`
- **Gateway Device:** `Workspace-PC-Gateway`
  - Thuộc tính `Is gateway`: **checked**
  - MQTT Username: Gateway Access Token (lưu trong `.env`, không hardcode/commit)
  - MQTT Password: rỗng (`""`)
- **Tên thiết bị con cố định (Child Device Name):** `"YoloUNO-Node-01"`

---

## 7. Hợp Đồng JSON (SCHEMA LOCK — TUYỆT ĐỐI KHÔNG ĐỔI TÊN KEY)

### 7.1. Serial: Yolo:UNO → PC (1 dòng / 1 JSON object)
```json
{"seq": 1, "temp": 28.5, "hum": 65.2, "led": 0, "ip": "192.168.1.50", "ts_ms": 123456}
```

### 7.2. Serial: PC → Yolo:UNO (1 dòng / 1 JSON object)
```json
{"cmd": "setLed", "value": 1, "req_id": 101}
```

### 7.3. Serial ACK: Yolo:UNO → PC (1 dòng / 1 JSON object)
```json
{"ack_id": 101, "led": 1}
```

### 7.4. MQTT Connect — Topic `v1/gateway/connect`
```json
{"device": "YoloUNO-Node-01"}
```

### 7.5. MQTT Telemetry — Topic `v1/gateway/telemetry`
```json
{
  "YoloUNO-Node-01": [
    {
      "ts": 1734100000000,
      "values": {
        "temperature": 28.5,
        "humidity": 65.2,
        "led_state": 0,
        "ai_label": "Normal",
        "ai_confidence": 0.96,
        "device_ip": "192.168.1.50"
      }
    }
  ]
}
```

### 7.6. MQTT RPC nhận từ CoreIOT — Topic `v1/gateway/rpc`
```json
{"device": "YoloUNO-Node-01", "data": {"id": 1, "method": "setLed", "params": true}}
```

### 7.7. MQTT RPC phản hồi về CoreIOT — Topic `v1/gateway/rpc`
```json
{"device": "YoloUNO-Node-01", "id": 1, "data": {"success": true, "led_state": 1}}
```

### 7.8. Tương thích MQTT RPC chỉ-đọc cho CoreIOT Switch Control (`T11`) — Topic `v1/gateway/rpc`
> **Ghi chú (Bổ sung Gate 1C-1):** Giữ nguyên 100% hợp đồng `setLed`, Serial JSON, MQTT Telemetry và SQLite ở trên. Ngoài lệnh điều khiển chính `setLed` (`params: true|false|0|1`), Gateway hỗ trợ thêm lệnh truy vấn trạng thái chỉ-đọc `getLed` (và alias `getValue`) để widget Switch Control trên CoreIOT đồng bộ trạng thái LED ban đầu mà **không mở rộng giao thức Serial** và **không ghi vào `command_queue`**:

- **Request nhận từ CoreIOT (`v1/gateway/rpc`):**
```json
{"device": "YoloUNO-Node-01", "data": {"id": 1, "method": "getLed", "params": {}}}
```
*(cũng chấp nhận `"method": "getValue"`)*

- **Response phản hồi về CoreIOT (`v1/gateway/rpc`):**
```json
{"device": "YoloUNO-Node-01", "id": 1, "data": true}
```
*(trường `"data"` là kiểu boolean `true`/`false` phản ánh trạng thái LED hiện tại trong bộ nhớ Gateway)*

---

## 8. Lược Đồ SQLite (`gateway/data/iot_local.db`)

Bắt buộc kích hoạt chế độ đồng thời:
```sql
PRAGMA journal_mode=WAL;
```

### 8.1. Bảng `telemetry`
```sql
telemetry(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_ms INTEGER,
    seq INTEGER,
    temperature REAL,
    humidity REAL,
    led_state INTEGER,
    ai_label TEXT,
    ai_confidence REAL,
    device_ip TEXT,
    e2e_latency_ms REAL
)
```

### 8.2. Bảng `events`
```sql
events(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_ms INTEGER,
    event_type TEXT,
    severity TEXT,
    temperature REAL,
    humidity REAL,
    ai_label TEXT,
    message TEXT
)
```

### 8.3. Bảng `command_queue`
```sql
command_queue(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_ms INTEGER,
    source TEXT,
    method TEXT,
    value INTEGER,
    status TEXT,
    rpc_req_id INTEGER,
    latency_ms REAL
)
```

---

## 9. Đặc Tả Mô Hình AI (`T09`)
- **Thư viện & Thuật toán:** `scikit-learn` — `RandomForestClassifier`
- **4 đặc trưng đầu vào (Features):**
  1. `temperature`
  2. `humidity`
  3. `delta_temp`
  4. `delta_hum`
- **3 nhãn phân loại (Classes):**
  1. `Normal`
  2. `Warning`
  3. `Anomaly`
- **Dữ liệu huấn luyện:** Huấn luyện trên **300–500 mẫu thật** thu thập từ cảm biến DHT20 ở **Gate 3**.
- **Lưu trữ & Đồng bộ:** Xuất model dạng `ai/models/*.joblib` và giữ theo dõi bằng Git để đảm bảo khả năng chạy trên Laptop dự phòng.
