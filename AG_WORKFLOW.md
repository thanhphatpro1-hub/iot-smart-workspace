# AG_WORKFLOW.md — Mandatory Internal Operating Discipline

> Tài liệu này khóa cứng **6 quy tắc vận hành bắt buộc** cho Antigravity (AG) ở mọi Gate (`Gate 0` → `Gate 4`). Không được vi phạm hoặc bỏ qua bất kỳ quy tắc nào.

---

## Rule 1 — Read-First
- Luôn đọc **`PROJECT_SPEC.md`** và **`PROJECT_STATE.md`** trước khi thực thi bất kỳ Gate hay tác vụ chỉnh sửa nào.
- Đối chiếu trạng thái hiện tại, thông số phần cứng đã xác thực và các ràng buộc kiến trúc trước khi viết mã hoặc chạy lệnh.

## Rule 2 — Schema Lock
- Tuyệt đối **không tự ý đổi tên**:
  - Key JSON (Serial & MQTT)
  - Topic MQTT (`v1/gateway/connect`, `v1/gateway/telemetry`, `v1/gateway/rpc`)
  - Lược đồ bảng và tên cột SQLite (`telemetry`, `events`, `command_queue`)
  - Tên thiết bị con (`YoloUNO-Node-01`) và Gateway (`Workspace-PC-Gateway`)
  - Chân GPIO (`SDA=GPIO11`, `SCL=GPIO12`, `NeoPixel=GPIO45`, `D13=GPIO48`)
- Mọi thay đổi schema/phần cứng **bắt buộc phải có lệnh từ PM cập nhật `PROJECT_SPEC.md` trước**, sau đó mới được sửa mã nguồn.

## Rule 3 — Zero-Hallucination
- Tuyệt đối **không đoán mò** hoặc tự bịa output terminal, phiên bản công cụ, nội dung file, đường dẫn hệ thống hay trạng thái bo mạch.
- Mọi kết quả, số liệu đo đạc, kiểm thử và commit hash ghi trong `PROJECT_STATE.md` và Sync Report phải đến trực tiếp từ lệnh chạy thực tế.

## Rule 4 — Security & Reference Protection
- Tuyệt đối **không ghi cứng (hardcode) hoặc commit**:
  - Mật khẩu Wi-Fi, Access Token thật (`.env`, `firmware/yolouno_node/include/config.h`, `firmware/test_hardware/include/config.h`)
  - Cơ sở dữ liệu SQLite cục bộ (`*.db`, `*.db-wal`, `*.db-shm`)
  - Các tài liệu gốc của giảng viên trong `docs/reference/`
- Tuyệt đối **không xóa, sửa hoặc di chuyển** bất kỳ file nào trong `docs/reference/`.

## Rule 5 — Laptop Backup Portability
- Duy trì đầy đủ file `requirements.txt` từ **Gate 1** trở đi để có thể tái lập môi trường Python nhanh chóng trên Laptop dự phòng.
- Luôn giữ các file model AI đã huấn luyện (`ai/models/*.joblib`) được Git theo dõi (được bảo vệ bởi rule `!ai/models/*.joblib` trong `.gitignore`, không được ignore).

## Rule 6 — Mandatory Closing Sync
- Cuối mọi Gate, **bắt buộc**:
  1. Cập nhật đầy đủ **`PROJECT_STATE.md`** với kết quả xác thực thực tế.
  2. In đúng định dạng bảng **`[AG SYNC REPORT - GATE X]`** kèm 100% số liệu thật từ terminal.
