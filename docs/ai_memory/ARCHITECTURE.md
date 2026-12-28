# ARCHITECTURE — Bản Đồ Kỹ Thuật Hệ Thống (Cho AI Agent)

> **Cập nhật lần cuối:** 2026-12-29 (01:42)
>
> **Quy tắc file này:** Mô tả chính xác kiến trúc, schema, API và lệnh chạy **hiện đang tồn tại trong code**. Luôn cập nhật in-place khi thêm/đổi bảng, endpoint hoặc file lõi; giữ **≤ 220 dòng**.

---

## 1. Tổng Quan 5 Thành Phần & Luồng Vận Hành

```text
[Web Admin: FaceID-Administration]  ──(Supabase JS + RLS + RPC)──►  [Supabase Cloud: vvholtqyeyvvgcjyfsqq]
  (Vanilla JS ESM + Vite 8, RAM-only)                                (PostgreSQL + pgvector + Auth + RLS)
                                                                                 ▲
[FaceID-Client: PyQt6 Desktop]  ──(Supabase Auth JWT)────────────────────────────┤
  (Mã SV Pha 1 / Camera + DroidCam + Liveness Pha 2)                             │ (psycopg2)
         │                                                                       │
         └──(Bearer JWT, HTTP :8000 / HTTPS ngoài local)──► [FaceID-Backend: FastAPI :8000 + liveness.py]
                                                                    │ (HTTP :8001)
                                                                    ▼
                                                            [ai_service: buffalo_l + quality + anti-spoof-mn3]
```

| Thư mục | Vai trò | Công nghệ chính | Ghi chú quan trọng |
| :--- | :--- | :--- | :--- |
| `FaceID-Database/` | Schema, migration, Docker Compose local | PostgreSQL 16 + `pgvector`, Supabase RLS/RPC | Cloud có 13 bảng + RLS + 8 RPC quản trị; Docker Compose local map `5434 -> 5432` (`attendance_db`) |
| `FaceID-Backend/` | API nghiệp vụ (14/14 route có auth), xác thực 3 vai trò, chống giả mạo online, AI service | Python 3.12+, FastAPI, `psycopg2`, `cryptography`, `insightface`, `onnxruntime` | `:8000` (`teacher_auth.py`, `liveness.py`, `db.py` hỗ trợ `DB_SSLMODE`); `:8001` (`ai_service/insightface_run.py` lọc sáng/nét + `passive.py` `anti-spoof-mn3`) |
| `FaceID-Client/` | Ứng dụng máy điểm danh desktop | PyQt6 (`ApiTaskWorker`, `GuiMaWorker`, `QtMultimedia`), OpenCV, SQLite | Hỗ trợ **Mã sinh viên** & **Camera/DroidCam**, 3 trạng thái phản hồi + hướng dẫn `kiem_tra_song`/`khong_dat_pad`, xuất CSV; `mock_api_client.py` đủ hợp đồng 2 lượt; `local_attendance_core.py` chưa nối GUI |
| `FaceID-Administration/` | Web quản trị *(nằm trong monorepo)* | Vanilla JS (ES Modules), Vite `8.4.6`, `@supabase/supabase-js`, `lucide`, Playwright | Deploy tĩnh tại `https://faceid-admin.vercel.app/` (`dist`); 4 tab (`Sổ điểm danh`, `Lớp học`, `Sinh viên`, `Giảng viên`); phiên chỉ lưu RAM (`persistSession: false`); có `smoke.js` + `qa-auth.js` |
| `tools/` | Công cụ thu mẫu, benchmark nhận diện & hiệu chỉnh PAD cục bộ | Python, PyQt6, `insightface`, `onnxruntime` | Đọc/ghi số đo trong `/face-lab/` (gitignored, không lưu hình/vector vào log, không ghi Cloud) |

---

## 2. Cơ Sở Dữ Liệu (`FaceID-Database/`)

> PostgreSQL tạo bảng không ngoặc kép nên tên thực tế trong catalog là chữ thường (`lophoc`, `sinhvien`, ...). **Giữ nguyên đặt tên tiếng Việt.**

### 9 bảng nghiệp vụ cốt lõi (`schema_postgres.sql` + `migration_2026_11_25_phase1_sync.sql`)
1. **`LopHoc`**: `id`, `ten_lop` (`VARCHAR(25)`), `created_at`.
2. **`SinhVien`**: `id`, `ma_sv` (UNIQUE), `ho_ten`, **`vector_tho VECTOR(512)`**, **`vector_khuon_mat BYTEA`** (Fernet), `vector_version`, `vector_updated_at`, `lop_id`, `khoa`, `user_id` (UUID UNIQUE nối `auth.users`), `create_at`.
3. **`LopHoc_SinhVien`**: Trung gian n-n (`lop_id`, `sinh_vien_id`, `ngay_dang_ky`, `UNIQUE(lop_id, sinh_vien_id)`); trigger `trg_sync_sinhvien_primary_class` tự đồng bộ `SinhVien.lop_id`.
4. **`CaHoc`**: `id`, `lop_id`, `ngay`, `gio_bat_dau`, `gio_ket_thuc`, `phong_hoc`, `hinh_thuc` (`tai_lop`/`truc_tuyen`), `loai_ca` (`lich_goc`/`hoc_bu`), `ca_goc_id`. Constraints: `uq_ca_hoc(lop_id, ngay, gio_bat_dau)`, `check_time`.
5. **`LichSuDiemDanh`**: `id`, `sinh_vien_id`, `ca_hoc_id`, `thoi_gian`, `trang_thai` (`co_mat`/`tre`/`vang`), `dau_gio`, `dau_gio_luc`, `cuoi_gio`, `cuoi_gio_luc`, `is_synced`. Constraint: `UQ_diemdanh(ca_hoc_id, sinh_vien_id)`.
6. **`DotDiemDanh`**: Lượt `dau_gio`/`cuoi_gio` của `ca_hoc_id` (`trang_thai`: `mo`/`dong`, `mo_luc`, `dong_luc`, `giang_vien_id`, `UNIQUE(ca_hoc_id, loai)`).
7. **`HangChoDiemDanh`**: Hàng chờ xác nhận giảng viên (`dot_diem_danh_id`, `sinh_vien_id`, `request_id` UNIQUE, `trang_thai`: `cho_xac_nhan`/`chap_nhan`/`tu_choi`, `UNIQUE(dot_diem_danh_id, sinh_vien_id)`).
8. **`YeuCauDangKyKhuonMat`**: Hàng chờ duyệt mẫu khuôn mặt SV tự nộp (`vector_tho_tam`, `vector_khuon_mat_tam`, `anh_xem_truoc_base64` tạm — xóa ngay khi duyệt/từ chối, `trang_thai`: `cho_duyet`/`da_duyet`/`tu_choi`, unique index chỉ 1 yêu cầu `cho_duyet`/SV).
9. **`NhatKyXacThuc`**: Audit log **chỉ đọc** lưu mọi lần xác thực AI (`ket_qua`: `chap_nhan`/`tu_choi`/`khong_xac_dinh`, `ly_do_tu_choi` bắt buộc khi `tu_choi`, `diem_khuon_mat`, `diem_song`, `model_version`, `device_id`, `request_id` UNIQUE).

### 4 bảng quản trị, bảo mật RLS & RPC (`migration_admin_from_8.psql`, `admin_functions.sql`, `student_admin.sql`, `teacher_admin.sql`, `class_admin.sql`)
- **4 bảng quản trị:** `NguoiDungHeThong` (`dev_admin`/`giang_vien`/`sinh_vien`, `is_active`), `PhanCongGiangVien`, `CauHinhQuyenGiangVien` (`id = 1`, 2 công tắc mặc định `FALSE`), `NhatKyQuanTri` (`REVOKE INSERT` từ `authenticated`).
- **Siết quyền ghi trực tiếp:** `REVOKE ALL` quyền thừa từ `anon`/`authenticated`/`PUBLIC`; thu hồi `INSERT/UPDATE/DELETE` từ `authenticated` trên `nguoidunghethong`, `phanconggiangvien`, `lophoc`, `lophoc_sinhvien` và `DELETE` trên `sinhvien`; trình duyệt chỉ đọc SV/yêu cầu qua view `v_sinh_vien_an_toan` và `v_yeu_cau_khuon_mat_an_toan` (`security_invoker = true`).
- **Hàm & RPC:** `prevent_role_escalation()`, `sync_auth_user_email()`, `rpc_doi_ca_hoc(...)`, `rpc_dieu_chinh_diem_danh(...)`, `rpc_quan_ly_sinh_vien(...)`, `rpc_quan_ly_giang_vien(...)`, `rpc_danh_sach_lop()`, `rpc_quan_ly_lop(...)`, `rpc_duyet_yeu_cau_khuon_mat(...)`.

---

## 3. Danh Sách Endpoints & Chế Độ Chống Giả Mạo

### `FaceID-Backend/main.py` (`127.0.0.1:8000`) — 14/14 route có xác thực server-side (`teacher_auth.py`)
- **10 route `TeacherDep`:** `GET /lop-hoc`, `GET /ca-hoc?lop_id=...`, `GET /sinh-vien/tra-cuu/{ma_sv}`, `POST /diem-danh/ma-sv`, `POST /diem-danh` (hỗ trợ `FACE_LIVENESS` = `off` | `head_turn` | `passive` | `hybrid`, `FACE_PAD_THRESHOLD=0.5`, lọc chất lượng + chống giả mạo trước khi đưa vào hàng chờ), `POST /ca-hoc/{id}/dot-diem-danh/{loai}/mo` (chặn mở lại khi `da_chot_ca` → 409), `GET .../hang-cho`, `POST .../xac-nhan`, `GET /diem-danh/{id}`, `GET /lop-hoc/{id}/chuyen-can`.
- **3 route `AdminDep` (ghi `NhatKyQuanTri`):** `POST /dang-ky-sinh-vien`, `PUT /sinh-vien/{id}/khuon-mat`, `DELETE /sinh-vien/{id}` (khớp điều kiện xóa của `rpc_quan_ly_sinh_vien`).
- **1 route `StudentDep`:** `POST /yeu-cau-khuon-mat` (khớp `SinhVien.user_id`, chặn nộp hộ trước khi gọi AI Core).

### `FaceID-Backend/ai_service/` (`127.0.0.1:8001`)
- `POST /api/v1/register-face` & `POST /api/v1/process-frame` (nhận `check_passive: bool`): trả `embedding`, `bbox`, `confidence`, `nose_offset`, `pad_real`, `error_code` (`anh_mo`/`anh_loi`), `message`.
- `passive.py`: chạy `face-lab/anti-spoof-mn3.onnx` (kiểm tra `SHA-384`), điểm lớp người thật tại `output[0, 0]`; dùng chung `runtime_providers.py` để ưu tiên GPU (`CUDA`/`ROCm`/`DirectML`/`CoreML`) rồi fallback CPU theo `FACE_DEVICE` / `FACE_PAD_DEVICE`.
- **Adapter bắt buộc:** `FaceID-Backend/ai_core_client.py` chuyển đổi payload (`embedding` ↔ `vector`) giữa AI Core và `main.py`.

---

## 4. Bản Đồ File Lõi

- **Quản trị & tài liệu:** `PROTOCOL.md`, `nhật ký dự án.txt`, `docs/{phan_quyen_giang_vien,testing_instruction,face_benchmark,liveness}.md`, `docs/kien-truc.html`, `docs/ai_memory/*`.
- **Backend & AI:** `FaceID-Backend/{main,teacher_auth,liveness,db,crypto_utils,ai_core_client}.py`, `FaceID-Backend/ai_service/{insightface_run,passive,runtime_providers}.py`.
- **Client:** `FaceID-Client/{main_window,api_client,camera_worker,local_attendance_core,mock_api_client}.py` (`camera_worker.py` tách luồng gọi AI/API bất đồng bộ khỏi luồng vẽ preview webcam).
- **Database:** `FaceID-Database/{schema_postgres.sql,migration_admin_from_8.psql,migration_2026_11_25_phase1_sync.sql,admin_functions.sql,student_admin.sql,teacher_admin.sql,class_admin.sql,session_admin.sql,migration_attendance_by_code.sql,inspect_supabase_schema.sql,docker-compose.yml}`.
- **Web Admin:** `FaceID-Administration/{index.html,main.js,data.js,classroom.js,sessions.js,students.js,teachers.js,style.css,smoke.js,qa-auth.js,README.md,package.json}`.
- **Công cụ thực nghiệm (`tools/`):** `tools/{capture_faces,face_trials,face_benchmark,liveness_lab,pad_calibration}.py`.
- **Tests (`tests/`):** `test_ai_quality`, `test_attendance_edge_cases`, `test_backend_auth_and_locks`, `test_benchmark`, `test_camera_selection`, `test_client_ui_and_mock`, `test_face_trials`, `test_gui_ma`, `test_liveness`, `test_liveness_lab`, `test_local_attendance_core`, `test_pad_calibration`, `test_passive`, `test_runtime_providers_and_async_camera`, `test_teacher_auth`, `admin_migration.psql`, `admin_functions.psql`.

---

## 5. Lệnh Chạy & Kiểm Thử Chuẩn (Windows PowerShell 5.1)

```powershell
# 1. Bộ kiểm thử Python chuẩn (76 tests) & diff check
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
git diff --check

# 2. Chạy dịch vụ Backend / AI Core / Client (mỗi lệnh 1 terminal)
.\.venv\Scripts\python.exe .\FaceID-Backend\ai_service\insightface_run.py   # :8001
.\.venv\Scripts\python.exe .\FaceID-Backend\main.py                         # :8000 (hoặc uvicorn --workers 1 khi bật FACE_LIVENESS)
.\.venv\Scripts\python.exe .\FaceID-Client\main_window.py                   # thêm --mock để demo UI

# 3. Thực nghiệm benchmark & hiệu chỉnh PAD cục bộ (dữ liệu lưu trong /face-lab/, xem docs/liveness.md & docs/face_benchmark.md)
.\.venv\Scripts\python.exe tools/pad_calibration.py --camera 0 --kind print
.\.venv\Scripts\python.exe tools/pad_calibration.py --report

# 4. Web Admin (trong FaceID-Administration/, dùng npm.cmd)
npm.cmd ci; npm.cmd run build; npm.cmd test; npm.cmd run test:auth
```
