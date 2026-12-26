# ARCHITECTURE — Bản Đồ Kỹ Thuật Hệ Thống (Cho AI Agent)

> **Cập nhật lần cuối:** 2026-12-26  
> **Quy tắc file này:** Mô tả chính xác kiến trúc, schema, API và lệnh chạy **hiện đang tồn tại trong code**. Luôn cập nhật in-place khi thêm/đổi bảng, endpoint hoặc file lõi; giữ **≤ 220 dòng**.

---

## 1. Tổng Quan 4 Thành Phần & Mô Hình Triển Khai

```text
[Web Admin: FaceID-Administration]  ──(Supabase JS + RLS + RPC)──►  [Supabase Cloud: PostgreSQL + pgvector + Auth]
   (React 19 + TS + Vite 8, Vercel)                                            ▲
         │                                                                     │ (Session Pooler / SSL)
         └──(HTTPS qua Cloudflare Tunnel, JWT Bearer)──► [FaceID-Backend: FastAPI :8000] ◄──(HTTP)── [FaceID-Client: PyQt6]
                                                                │                                    (Máy quét / Demo)
                                                                └──(HTTP :8001)──► [ai_service: InsightFace buffalo_l]
```

| Thư mục | Vai trò | Công nghệ chính | Ghi chú quan trọng |
| :--- | :--- | :--- | :--- |
| `FaceID-Database/` | Schema, migration, Docker Compose local | PostgreSQL + `pgvector`, Supabase RLS/RPC | Docker Compose map host port `5434 -> 5432` (`attendance_db`) |
| `FaceID-Backend/` | API nghiệp vụ, mã hóa Fernet, adapter AI | Python 3.12+, FastAPI, `psycopg2`, `cryptography` | Process chính `:8000`; `ai_service/insightface_run.py` chạy process riêng `:8001` |
| `FaceID-Client/` | Ứng dụng máy điểm danh desktop | PyQt6 (`QStackedWidget`, `QThread`, `pyqtSignal`), OpenCV, SQLite | Hỗ trợ 2 chế độ **Mã sinh viên** (Pha 1, không cần AI Core) và **Camera** (Pha 2); đã tách đăng ký khuôn mặt sang Web Admin; `local_attendance_core.py` chưa nối vào GUI |
| `FaceID-Administration/` | Web quản trị & cổng sinh viên *(repo Git riêng)* | React 19, TypeScript, Vite 8, Tailwind v4, `@supabase/supabase-js` | Có chế độ **Sandbox Demo** (khi thiếu `.env`) và **Supabase Live**; hỗ trợ đổi Backend URL runtime (`localStorage`) riêng cho `dev_admin` |

---

## 2. Cơ Sở Dữ Liệu (`FaceID-Database/schema_postgres.sql` & `migration_2026_11_25_phase1_sync.sql`)

> PostgreSQL tạo bảng không ngoặc kép nên tên thực tế trong catalog là chữ thường (`lophoc`, `sinhvien`, ...). **Giữ nguyên đặt tên tiếng Việt, không đổi sang tiếng Anh.**

### Nhóm bảng nghiệp vụ cốt lõi (9 bảng)
1. **`LopHoc`**: `id`, `ten_lop`, `created_at`.
2. **`SinhVien`**: `id`, `ma_sv` (UNIQUE), `ho_ten`, **`vector_tho VECTOR(512)`** (truy vấn cosine pgvector), **`vector_khuon_mat BYTEA`** (template mã hóa Fernet, cấm lưu ảnh thô), `vector_version`, `vector_updated_at`, `lop_id` (lớp hành chính mặc định), `khoa`, `user_id` (UUID UNIQUE nối `auth.users`), `create_at`.
3. **`LopHoc_SinhVien`**: Bảng trung gian n-n (`lop_id`, `sinh_vien_id`, `ngay_dang_ky`, `UNIQUE(lop_id, sinh_vien_id)`); có trigger giữ đồng bộ từ `SinhVien.lop_id`.
4. **`CaHoc`**: `id`, `lop_id`, `ngay`, `gio_bat_dau`, `gio_ket_thuc`, `phong_hoc`, `hinh_thuc` (`tai_lop`/`truc_tuyen`), `loai_ca` (`lich_goc`/`hoc_bu`), `ca_goc_id`. Constraints: `uq_ca_hoc(lop_id, ngay, gio_bat_dau)`, `check_time`.
5. **`LichSuDiemDanh`**: `id`, `sinh_vien_id`, `ca_hoc_id`, `thoi_gian`, `trang_thai` (`co_mat`/`tre`/`vang`), `dau_gio`, `dau_gio_luc`, `cuoi_gio`, `cuoi_gio_luc`, `is_synced`. Constraint: `UQ_diemdanh(ca_hoc_id, sinh_vien_id)`.
6. **`DotDiemDanh`**: Quản lý mở/đóng lượt `dau_gio`/`cuoi_gio` của từng `ca_hoc_id` (`trang_thai`: `mo`/`dong`, `mo_luc`, `dong_luc`, `giang_vien_id`, `UNIQUE(ca_hoc_id, loai)`).
7. **`HangChoDiemDanh`**: Sinh viên đã nhận diện hợp lệ chờ giảng viên xác nhận (`dot_diem_danh_id`, `sinh_vien_id`, `request_id` UNIQUE, `trang_thai`: `cho_xac_nhan`/`chap_nhan`/`tu_choi`, `UNIQUE(dot_diem_danh_id, sinh_vien_id)`).
8. **`YeuCauDangKyKhuonMat`**: Hàng chờ duyệt mẫu khuôn mặt do SV tự nộp (`sinh_vien_id`, `vector_tho_tam`, `vector_khuon_mat_tam`, `vector_version`, `so_anh`, `confidence_trung_binh`, `anh_xem_truoc_base64` tạm — xóa ngay khi duyệt/từ chối, `trang_thai`: `cho_duyet`/`da_duyet`/`tu_choi`, `nguoi_duyet`, `ly_do_duyet`; unique index chỉ 1 yêu cầu `cho_duyet` mỗi SV).
9. **`NhatKyXacThuc`**: Audit log **chỉ đọc** (append-only) lưu mọi lần xác thực AI (`ket_qua`: `chap_nhan`/`tu_choi`/`khong_xac_dinh`, `diem_khuon_mat`, `diem_song`, `model_version`, `device_id`, `request_id` UNIQUE).

### Nhóm quản trị, bảo mật RLS & RPC trên Supabase
- **4 bảng quản trị:** `NguoiDungHeThong` (4 role: `dev_admin`, `giang_vien`, `sinh_vien`, `guest`), `PhanCongGiangVien`, `CauHinhQuyenGiangVien` (`id = 1`, công tắc quyền GV mặc định `FALSE`), `NhatKyQuanTri`.
- **Bảo vệ sinh trắc học:** `REVOKE ALL` quyền bảng thừa (`TRUNCATE`, `TRIGGER`...) và chỉ `GRANT SELECT` các cột an toàn trên `SinhVien` và `YeuCauDangKyKhuonMat` (khóa cứng `vector_tho`, `vector_khuon_mat`, `vector_tho_tam`, `vector_khuon_mat_tam`). Trình duyệt chỉ đọc qua view `v_sinh_vien_an_toan` và `v_yeu_cau_khuon_mat_an_toan` (`security_invoker = true` + hàm `SECURITY DEFINER`).
- **RPC bắt buộc (kèm lý do & ghi `NhatKyQuanTri`):** `rpc_dieu_chinh_diem_danh`, `rpc_doi_ca_hoc`, `rpc_duyet_yeu_cau_khuon_mat`.
- **Trigger:** `trg_prevent_role_escalation` trên `NguoiDungHeThong` (**không** tạo trigger lên `auth.users`).

---

## 3. Danh Sách Endpoints Hiện Hành

### `FaceID-Backend/main.py` (mặc định `127.0.0.1:8000`)
- `POST /api/v1/dang-ky-sinh-vien` — Đăng ký SV + tạo template khuôn mặt từ 1–5 ảnh (trung bình hóa + chuẩn hóa L2 + mã hóa Fernet).
- `POST /api/v1/yeu-cau-khuon-mat` — Sinh viên nộp 1–5 ảnh vào hàng chờ duyệt `YeuCauDangKyKhuonMat` kèm ảnh xem trước thu nhỏ tạm.
- `GET /api/v1/sinh-vien/tra-cuu/{ma_sv}` — Tra cứu danh sách lớp học phần và ca học theo mã SV.
- `PUT /api/v1/sinh-vien/{sinh_vien_id}/khuon-mat` — Cập nhật template khuôn mặt mới (1–5 ảnh) + `vector_version`, `vector_updated_at`.
- `DELETE /api/v1/sinh-vien/{sinh_vien_id}` — Xóa vật lý có điều kiện (trả `409` nếu đã có lịch sử điểm danh hoặc nhật ký xác thực).
- `POST /api/v1/diem-danh/ma-sv` — Điểm danh Pha 1 bằng nhập `ma_sv` (không cần AI Core): khóa `FOR SHARE OF d` trên `DotDiemDanh`, kiểm tra SV thuộc lớp (`SinhVien.lop_id` / `LopHoc_SinhVien`), đẩy vào `HangChoDiemDanh` với `ON CONFLICT ... DO NOTHING RETURNING id` và trả `da_co_trong_hang_cho`.
- `POST /api/v1/diem-danh` — Nhận frame webcam, gọi AI Core, so khớp vector trong danh sách SV thuộc lớp (`LopHoc_SinhVien`), đẩy vào `HangChoDiemDanh` và ghi `NhatKyXacThuc`.
- `POST /api/v1/ca-hoc/{ca_hoc_id}/dot-diem-danh/{loai}/mo` — Mở đợt điểm danh (`dau_gio` | `cuoi_gio`).
- `GET /api/v1/ca-hoc/{ca_hoc_id}/dot-diem-danh/{loai}/hang-cho` — Lấy danh sách sinh viên trong hàng chờ.
- `POST /api/v1/ca-hoc/{ca_hoc_id}/dot-diem-danh/{loai}/xac-nhan` — Giảng viên xác nhận & đóng lượt, chốt vào `LichSuDiemDanh`.
- `GET /api/v1/lop-hoc`, `GET /api/v1/ca-hoc?lop_id=...`, `GET /api/v1/diem-danh/{ca_hoc_id}` — Truy vấn danh sách lớp, ca học và kết quả tổng kết.

### `FaceID-Backend/ai_service/insightface_run.py` (mặc định `127.0.0.1:8001`)
- `POST /api/v1/register-face` — Trích xuất 1 khuôn mặt duy nhất cho đăng ký (trả `face_count`, từ chối nếu != 1 mặt).
- `POST /api/v1/process-frame` — Phát hiện và trích xuất toàn bộ khuôn mặt trong frame webcam thời gian thực.
- **Lớp chuyển đổi bắt buộc:** `FaceID-Backend/ai_core_client.py` chuyển đổi format trả về của AI Core (`faces: [{embedding: ...}]`) sang format nội bộ của `main.py`.

---

## 4. Bản Đồ File Lõi

- **Backend:** `FaceID-Backend/main.py`, `db.py`, `crypto_utils.py`, `ai_core_client.py`, `ai_service/insightface_run.py`.
- **Client:** `FaceID-Client/main_window.py`, `api_client.py`, `camera_worker.py`, `local_attendance_core.py`, `mock_api_client.py` *(tạm cho demo)*.
- **Database:** `FaceID-Database/schema_postgres.sql`, `migration_2026_11_25_phase1_sync.sql` *(đầy đủ 13 bảng + RLS/RPC)*, `migration_attendance_by_code.sql` *(tối thiểu cho DB chưa có bảng Web Admin)*, `inspect_supabase_schema.sql`, `schema_supabase_snapshot.json`, `docker-compose.yml`.
- **Web Admin:** `FaceID-Administration/AI_CONTEXT_LOG.md` (xem chi tiết toàn bộ màn hình, service & SQL scripts tại đây), `src/lib/sqlScripts.ts`, `src/lib/supabaseService.ts`, `src/lib/apiBackend.ts`, `src/lib/permissions.ts`.
- **Tests:** `tests/test_local_attendance_core.py` (Python pytest); `FaceID-Administration/src/lib/*.test.ts` (Node `tsx --test`).

---

## 5. Lệnh Chạy & Kiểm Thử Nhanh (Windows PowerShell)

```powershell
# 1. Unit tests Python (lõi điểm danh local)
.\.venv\Scripts\python.exe -m pytest tests/

# 2. PostgreSQL local (khi không dùng Supabase)
docker compose -f .\FaceID-Database\docker-compose.yml up -d   # host port 5434, db attendance_db

# 3. Chạy dịch vụ (mỗi lệnh 1 terminal)
.\.venv\Scripts\python.exe .\FaceID-Backend\ai_service\insightface_run.py   # :8001
.\.venv\Scripts\python.exe .\FaceID-Backend\main.py                         # :8000
.\.venv\Scripts\python.exe .\FaceID-Client\main_window.py                   # thêm --mock để chạy demo UI

# 4. Kiểm thử & build Web Admin (chạy trong thư mục FaceID-Administration/)
npx tsx --test src/lib/*.test.ts; npm run lint; npm run build
```
