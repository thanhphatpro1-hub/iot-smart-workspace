# PROJECT_STATE.md — Living Project State Tracker

> **Cập nhật lần cuối:** `2026-12-13` (Pre-Flight & Gate 0)
> **Ghi chú:** Mọi thông số dưới đây được đo trực tiếp từ terminal thực tế trên máy phát triển.

---

## 1. Môi trường Phát triển Chính & Chế độ Dự phòng Laptop
- **Máy phát triển chính:** `Desktop PC — D:\AntiGravity\iot-smart-workspace`
- **Chế độ dự phòng Laptop:**
  - Giữ sạch `requirements.txt` bắt đầu từ Gate 1 (chưa tạo ở Gate 0).
  - Theo dõi `ai/models/*.joblib` trong Git (`!ai/models/*.joblib` đã khóa trong `.gitignore`).
  - Dùng Wi-Fi Hotspot 2.4GHz từ điện thoại cho `Yolo:UNO` (`T07`) để chuyển đổi liền mạch giữa Desktop PC và Laptop mà không phải đổi cấu hình mạng nhiều lần.

---

## 2. Kết quả Đo Công cụ Thực tế trên Máy (Gate 0 Pre-Flight)

| Công cụ / Môi trường | Đường dẫn / Nguồn thực tế | Phiên bản / Kết quả thực tế | Trạng thái |
|---|---|---|---|
| **OS** | Local Host (`Win32_OperatingSystem`) | `Microsoft Windows 10 Pro (Version 10.0.19045, Build 19045)` | PASS |
| **Workspace Path** | `Get-Location` | `D:\AntiGravity\iot-smart-workspace` | PASS |
| **Python (`python`)** | `C:\Python315\python.exe` | `Python 3.15.2` (`py -0p`: chỉ có duy nhất `-V:3.15 *`) | PASS *(lưu ý tương thích wheel khi cài package Gate 1)* |
| **Python Launcher (`py`)** | `C:\WINDOWS\py.exe` | `Python 3.15.2` | PASS |
| **Pip (`pip`)** | `C:\Python315\Scripts\pip.exe` | `pip 26.2.2 from C:\Python315\Lib\site-packages\pip (python 3.15)` | PASS |
| **Git (`git`)** | `C:\Program Files\Git\cmd\git.exe` | `git version 2.56.1.windows.1` | PASS |
| **Git User Config** | `git config user.name` / `user.email` | `thanhphatpro1-hub` / `thanhphatpro1@gmail.com` | PASS |
| **Git `.gitignore` Check** | `git check-ignore` (Gate 0 test) | Chặn đủ 5/5 (`.env`, `config.h`, `*.db`, `docs/reference/`, `~$temp.docx`); giữ `ai/models/*.joblib` (`-v` khớp `!ai/models/*.joblib`; không `-v` trả rỗng, exit `1`) | PASS |
| **VS Code (`code`)** | `C:\Users\GBC\AppData\Local\Programs\Microsoft VS Code\bin\code.cmd` | `1.149.0 (fd90a6deb021003d28f232fd2199a70348aa3d28, x64)` | PASS |
| **PlatformIO CLI (`pio`)** | PATH & `C:\Users\GBC\.platformio\penv\Scripts\pio.exe` | `NOT FOUND` | WARN *(cần cài trước Gate 2)* |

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
| **Gate 0** | Pre-Flight, khảo sát môi trường, khởi tạo repo, khóa `PROJECT_SPEC`, `PROJECT_STATE`, `AG_WORKFLOW` & template bảo mật | `COMPLETED` | `2026-12-13` | `HEAD (Gate 0 initial commit; backfill hash ở Gate 1)` |
| **Gate 1** | Xây dựng PC Gateway (`gateway_service.py`, `web_app.py`, SQLite WAL, `MOCK_MODE=true`, CoreIOT MQTT) & `requirements.txt` | `PENDING` | `-` | `-` |
| **Gate 2** | Xác thực phần cứng (`firmware/test_hardware`) & triển khai firmware chính thức (`firmware/yolouno_node`, DHT20, Wi-Fi 2.4GHz, USB Serial) | `PENDING` | `-` | `-` |
| **Gate 3** | Thu thập 300–500 mẫu DHT20 thật, huấn luyện & lưu `RandomForestClassifier` (`ai/models/*.joblib`), tích hợp CoreIOT `T11` (Device Profile, Dashboard/RuleChain JSON) | `PENDING` | `-` | `-` |
| **Gate 4** | Đo đạc thực nghiệm lặp lại (Mean/Min/Max), sinh biểu đồ (`docs/charts/`), hoàn thiện `README.md` và xuất báo cáo 6 chương PDF chuẩn mẫu | `PENDING` | `-` | `-` |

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
- `.gitignore` — Luật chặn bí mật, DB cục bộ, artifacts, `docs/reference/`, giữ `ai/models/*.joblib`
- `.env.example` — Template biến môi trường cho PC Gateway
- `README.md` — Khung tài liệu dự án (khớp Chương 6 báo cáo)
- `firmware/test_hardware/src/.gitkeep` — Thư mục giữ chỗ firmware kiểm thử phần cứng (Gate 2)
- `firmware/yolouno_node/include/config.example.h` — Template thông tin Wi-Fi 2.4GHz cho Yolo:UNO
- `firmware/yolouno_node/src/.gitkeep` — Thư mục giữ chỗ firmware chính thức (Gate 2)
- `gateway/data/.gitkeep` — Thư mục giữ chỗ dữ liệu SQLite cục bộ (`iot_local.db` gitignored)
- `ai/data/.gitkeep` — Thư mục giữ chỗ tập dữ liệu huấn luyện DHT20 (Gate 3)
- `ai/models/.gitkeep` — Thư mục lưu model AI (`*.joblib` được theo dõi Git)
- `coreiot/.gitkeep` — Thư mục lưu file export JSON Dashboard & RuleChain CoreIOT
- `docs/charts/.gitkeep` — Thư mục lưu biểu đồ đo đạc Chương 4 báo cáo
