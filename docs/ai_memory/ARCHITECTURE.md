# ARCHITECTURE — Bản Đồ Kỹ Thuật Hệ Thống (Cho AI Agent)

> **Cập nhật lần cuối:** 2026-12-30 (20:55, đồng bộ tới commit `260cef2`)
>
> **Quy tắc file này:** Mô tả chính xác kiến trúc, schema, API và lệnh chạy **hiện đang tồn tại trong code**. Luôn cập nhật in-place khi thêm/đổi bảng, endpoint hoặc file lõi; giữ **≤ 220 dòng**.

---

## 1. Tổng Quan 5 Thành Phần & Luồng Vận Hành

```text
[Web Chung 3 Vai Trò: FaceID-Administration]  ──(Supabase JS + RLS + RPC)──►  [Supabase Cloud: vvholtqyeyvvgcjyfsqq]
  (Vanilla JS ESM + Vite 8 + Vercel Python)                                    (PostgreSQL + pgvector + Auth + RLS)
    └── /api/v1/yeu-cau-khuon-mat.py (same-origin CPU ONNX buffalo_l) ──► face_submission_create()
                                                                                       ▲
[FaceID-Client: PyQt6 Desktop]  ──(Supabase Auth JWT)──────────────────────────────────┤
  (Mã SV Pha 1 / Camera bất đồng bộ + DroidCam + Liveness Pha 2)                       │ (psycopg2)
         │                                                                             │
         └──(Bearer JWT, HTTP :8000 / HTTPS ngoài local)──► [FaceID-Backend: FastAPI :8000 + liveness.py]
                                                                    │ (HTTP :8001)
                                                                    ▼
                                                            [ai_service: buffalo_l + quality + anti-spoof-mn3]
```

| Thư mục | Vai trò | Công nghệ chính | Ghi chú quan trọng |
| :--- | :--- | :--- | :--- |
| `FaceID-Database/` | Schema, migration, RPC quản trị, Docker Compose local | PostgreSQL 16 + `pgvector`, Supabase RLS/RPC | Cloud có 13 bảng + RLS + migration tới `audit_scope.sql` (`20261229102514`); thêm `face_submit.sql` (`face_private.gateway`) cho đăng ký mặt serverless; Docker Compose local map `5434 -> 5432` |
| `FaceID-Backend/` | API điểm danh/quản trị (14/14 route có auth), xác thực 3 vai trò, chống giả mạo online, AI service | Python 3.12+, FastAPI, `psycopg2`, `cryptography`, `insightface`, `onnxruntime` | `:8000` (`teacher_auth.py`, `liveness.py`, `db.py` hỗ trợ `DB_SSLMODE`, ghi `NhatKyXacThuc.diem_song`); `:8001` (`ai_service/{insightface_run,passive,runtime_providers}.py` hỗ trợ CUDA/ROCm/DirectML/CoreML → fallback CPU) |
| `FaceID-Client/` | Ứng dụng máy điểm danh desktop | PyQt6 (`ApiTaskWorker`, `GuiMaWorker`, `camera_worker.py` luồng AI bất đồng bộ), OpenCV, SQLite | Hỗ trợ **Mã sinh viên** & **Webcam/USB/DroidCam**, 3 trạng thái phản hồi + `kiem_tra_song`/`khong_dat_pad`, xuất CSV; `mock_api_client.py` đủ hợp đồng 2 lượt; `local_attendance_core.py` chưa nối GUI |
| `FaceID-Administration/` | 1 web chung 3 vai trò *(trong monorepo)* | Vanilla JS (ESM), Vite `8.4.6`, `@supabase/supabase-js`, `write-excel-file`, Playwright, Vercel Python API | Production `https://diem-danh-bang-khuon-mat.vercel.app/`; 10 màn hình (Tổng quan, Sổ điểm danh, Lớp, Ca, SV, GV+Quyền chung, Tài khoản, Nhật ký, Thống kê CSV/XLSX, Khuôn mặt) + serverless `/api/v1/yeu-cau-khuon-mat.py`; mặc định giữ phiên trong tab (`sessionStorage`), tùy chọn ghi nhớ trên máy cá nhân (`260cef2`) |
| `tools/` | Thu mẫu, benchmark nhận diện & hiệu chỉnh PAD cục bộ | Python, PyQt6, `insightface`, `onnxruntime` | Chọn camera dùng chung + chọn CPU/GPU + kết luận/báo cáo tiếng Việt (`pad_calibration.py`); dữ liệu trong `/face-lab/` (gitignored, không ghi Cloud) |

---

## 2. Cơ Sở Dữ Liệu (`FaceID-Database/`)

> PostgreSQL tạo bảng không ngoặc kép nên tên thực tế trong catalog là chữ thường (`lophoc`, `sinhvien`, ...). **Giữ nguyên đặt tên tiếng Việt.**

### 9 bảng nghiệp vụ cốt lõi (`schema_postgres.sql` + `migration_2026_11_25_phase1_sync.sql`)
1. **`LopHoc`**: `id`, `ten_lop` (`VARCHAR(25)`), `created_at`.
2. **`SinhVien`**: `id`, `ma_sv` (UNIQUE), `ho_ten`, **`vector_tho VECTOR(512)`**, **`vector_khuon_mat BYTEA`** (Fernet), `vector_version`, `vector_updated_at`, `lop_id`, `khoa`, `user_id` (UUID UNIQUE nối `auth.users`), `create_at`.
3. **`LopHoc_SinhVien`**: Trung gian n-n (`lop_id`, `sinh_vien_id`, `ngay_dang_ky`, `UNIQUE(lop_id, sinh_vien_id)`); trigger đồng bộ từ `SinhVien.lop_id`.
4. **`CaHoc`**: `id`, `lop_id`, `ngay`, `gio_bat_dau`, `gio_ket_thuc`, `phong_hoc`, `hinh_thuc` (`tai_lop`/`truc_tuyen`), `loai_ca` (`lich_goc`/`hoc_bu`), `ca_goc_id`. Constraints: `uq_ca_hoc`, `check_time`, trigger chống trùng giờ/phòng/GV (`session_admin.sql`).
5. **`LichSuDiemDanh`**: `id`, `sinh_vien_id`, `ca_hoc_id`, `thoi_gian`, `trang_thai` (`co_mat`/`tre`/`vang`), `dau_gio`, `dau_gio_luc`, `cuoi_gio`, `cuoi_gio_luc`, `is_synced`. Constraint: `UQ_diemdanh(ca_hoc_id, sinh_vien_id)`.
6. **`DotDiemDanh`**: Lượt `dau_gio`/`cuoi_gio` của `ca_hoc_id` (`trang_thai`: `mo`/`dong`, `mo_luc`, `dong_luc`, `giang_vien_id`, `UNIQUE(ca_hoc_id, loai)`).
7. **`HangChoDiemDanh`**: Hàng chờ xác nhận giảng viên (`dot_diem_danh_id`, `sinh_vien_id`, `request_id` UNIQUE, `trang_thai`: `cho_xac_nhan`/`chap_nhan`/`tu_choi`, `UNIQUE(dot_diem_danh_id, sinh_vien_id)`).
8. **`YeuCauDangKyKhuonMat`**: Hàng chờ duyệt mẫu khuôn mặt SV tự nộp (`vector_tho_tam`, `vector_khuon_mat_tam`, `anh_xem_truoc_base64` tạm — xóa ngay khi duyệt/từ chối, `trang_thai`: `cho_duyet`/`da_duyet`/`tu_choi`).
9. **`NhatKyXacThuc`**: Audit log **chỉ đọc** lưu mọi sự kiện xác thực AI (`ket_qua`, `ly_do_tu_choi`, `diem_khuon_mat`, `diem_song`, `model_version`, `device_id`, `request_id` UNIQUE).

### 4 bảng quản trị, schema nội bộ, bảo mật RLS & RPC
- **4 bảng quản trị (`public`):** `NguoiDungHeThong` (`dev_admin`/`giang_vien`/`sinh_vien`, `is_active`), `PhanCongGiangVien`, `CauHinhQuyenGiangVien` (`id = 1`, 2 công tắc mặc định `FALSE`), `NhatKyQuanTri` (`REVOKE INSERT` từ `authenticated`, chỉ ghi qua RPC và bổ sung giải trình/đính chính bất biến).
- **Schema nội bộ (ngoài Data API):** `faceid_private` (trợ giúp lịch/audit), `face_private.gateway` (chỉ lưu SHA-256 của `FACE_SUBMIT_SECRET` cho serverless `face_submit.sql`).
- **Views an toàn (`security_invoker = true`):** `v_sinh_vien_an_toan`, `v_yeu_cau_khuon_mat_an_toan` (ẩn toàn bộ cột vector thô & mã hóa khỏi trình duyệt).
- **Module SQL & RPC chính:** `admin_functions.sql` (`rpc_doi_ca_hoc`, `rpc_dieu_chinh_diem_danh`), `student_admin.sql` (`rpc_quan_ly_sinh_vien`), `teacher_admin.sql` (`rpc_quan_ly_giang_vien`), `class_admin.sql` (`rpc_danh_sach_lop`, `rpc_quan_ly_lop`), `session_admin.sql` (tạo/xóa/chống trùng ca tương lai), `teacher_permissions.sql` (đổi quyền chung + khóa `updated_at`), `account_admin.sql` (quản lý & liên kết `SinhVien.user_id`), `admin_audit.sql` + `audit_scope.sql` (`rpc_nhat_ky_quan_tri`, `rpc_bao_cao_nhat_ky`, `rpc_bo_sung_nhat_ky`), `face_submit.sql` (`face_submission_profile`, `face_submission_create`), `rpc_duyet_yeu_cau_khuon_mat`.

---

## 3. Danh Sách Endpoints & AI Inference

### `FaceID-Backend/main.py` (`127.0.0.1:8000`) — 14/14 route có xác thực server-side (`teacher_auth.py`)
- **10 route `TeacherDep`:** `GET /lop-hoc`, `GET /ca-hoc?lop_id=...`, `GET /sinh-vien/tra-cuu/{ma_sv}`, `POST /diem-danh/ma-sv`, `POST /diem-danh` (`FACE_LIVENESS` = `off` | `head_turn` | `passive` | `hybrid`, `FACE_PAD_THRESHOLD=0.5`, ghi `NhatKyXacThuc.diem_song`), `POST /ca-hoc/{id}/dot-diem-danh/{loai}/mo` (chặn mở lại khi `da_chot_ca` → 409), `GET .../hang-cho`, `POST .../xac-nhan`, `GET /diem-danh/{id}`, `GET /lop-hoc/{id}/chuyen-can`.
- **3 route `AdminDep` (ghi `NhatKyQuanTri`):** `POST /dang-ky-sinh-vien`, `PUT /sinh-vien/{id}/khuon-mat`, `DELETE /sinh-vien/{id}`.
- **1 route `StudentDep`:** `POST /yeu-cau-khuon-mat` (khớp `SinhVien.user_id`, yêu cầu lý do ≥ 5 ký tự khi thay mẫu).

### AI Services
- **Local AI Core (`FaceID-Backend/ai_service/`, `:8001`):** `POST /api/v1/register-face` & `POST /api/v1/process-frame` (`check_passive: bool`) trả `embedding`, `bbox`, `confidence`, `nose_offset`, `pad_real`, `error_code`. `runtime_providers.py` chọn `FACE_DEVICE=auto|gpu|cuda|dml|rocm|cpu` (ưu tiên CUDA/ROCm/DirectML/CoreML rồi fallback CPU). Adapter `ai_core_client.py` đổi `embedding` ↔ `vector`.
- **Same-origin Serverless Registration (`FaceID-Administration/api/v1/yeu-cau-khuon-mat.py` + `face_engine.py`):** chạy ONNX Runtime CPU `buffalo_l` (kiểm tra SHA-256 trong RAM, retry ảnh cận mặt ở tỉ lệ chuẩn hóa), xác thực JWT sinh viên + header bí mật `x-face-submit` rồi gọi `face_submission_create()`.

---

## 4. Bản Đồ File Lõi

- **Quản trị & tài liệu:** `PROTOCOL.md`, `nhật ký dự án.txt`, `docs/{phan_quyen_giang_vien,testing_instruction,face_benchmark,liveness}.md`, `docs/kien-truc.html`, `docs/ai_memory/*`.
- **Backend & AI:** `FaceID-Backend/{main,teacher_auth,liveness,db,crypto_utils,ai_core_client}.py`, `FaceID-Backend/ai_service/{insightface_run,passive,runtime_providers}.py`.
- **Client:** `FaceID-Client/{main_window,api_client,camera_worker,local_attendance_core,mock_api_client}.py`.
- **Database:** `FaceID-Database/{schema_postgres,migration_2026_11_25_phase1_sync,admin_functions,student_admin,teacher_admin,class_admin,session_admin,teacher_permissions,account_admin,admin_audit,audit_scope,face_submit,migration_attendance_by_code,inspect_supabase_schema}.sql`, `migration_admin_from_8.psql`, `docker-compose.yml`.
- **Web Admin:** `FaceID-Administration/{index.html,main,data,dashboard,classroom,sessions,students,teachers,accounts,audit,reports,faces,capture}.js`, `style.css`, `face_engine.py`, `api/v1/yeu-cau-khuon-mat.py`, `smoke.js`, `qa-{auth,faces,load,preview}.js`, `README.md`, `package.json`.
- **Công cụ thực nghiệm (`tools/`) & Tests (`tests/`):** `tools/{capture_faces,face_trials,face_benchmark,liveness_lab,pad_calibration}.py`; 15 file `tests/test_*.py` (80 tests), `face_stack.py`, `qa_certificate.py`, `admin_{migration,functions}.psql`.

---

## 5. Lệnh Chạy & Kiểm Thử Chuẩn (Windows PowerShell 5.1)

```powershell
# 1. Bộ kiểm thử Python chuẩn (80 tests) & diff check
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
git diff --check

# 2. Chạy dịch vụ Backend / AI Core / Client (mỗi lệnh 1 terminal)
.\.venv\Scripts\python.exe .\FaceID-Backend\ai_service\insightface_run.py   # :8001 (FACE_DEVICE=auto|gpu|cpu)
.\.venv\Scripts\python.exe .\FaceID-Backend\main.py                         # :8000 (uvicorn --workers 1 khi bật FACE_LIVENESS)
.\.venv\Scripts\python.exe .\FaceID-Client\main_window.py                   # thêm --mock để demo UI

# 3. Thực nghiệm hiệu chỉnh PAD cục bộ (xem docs/liveness.md)
.\.venv\Scripts\python.exe tools/pad_calibration.py --camera 0 --device auto
.\.venv\Scripts\python.exe tools/pad_calibration.py --report

# 4. Web Admin (trong FaceID-Administration/, dùng npm.cmd)
npm.cmd ci; npm.cmd run build; npm.cmd test; npm.cmd run test:auth
# QA mở rộng (cần Docker + Edge): npm.cmd run test:load | test:faces | test:faces:ai | test:faces:serverless
```
