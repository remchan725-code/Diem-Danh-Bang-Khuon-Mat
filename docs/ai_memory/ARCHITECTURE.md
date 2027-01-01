# ARCHITECTURE — Bản Đồ Kỹ Thuật Hệ Thống (Cho AI Agent)

> **Cập nhật lần cuối:** 2027-01-01 (20:15, nối chế độ ngoại tuyến SQLite vào `FaceID-Client/`)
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
  (Mã SV Pha 1 / Camera bất đồng bộ + device_id + Liveness Pha 2)                      │ (psycopg2 / optional pool)
         │                                                                             │
         └──(Bearer JWT, HTTP :8000 / HTTPS ngoài local)──► [FaceID-Backend: FastAPI :8000 + liveness.py + biometrics.py]
                                                                    │ (HTTP :8001)
                                                                    ▼
                                                            [ai_service: SCRFD + ArcFace + quality + anti-spoof-mn3]
```

| Thư mục | Vai trò | Công nghệ chính | Ghi chú quan trọng |
| :--- | :--- | :--- | :--- |
| `FaceID-Database/` | Schema, migration, RPC quản trị, kiểm tra hợp đồng, Docker Compose | PostgreSQL 16 + `pgvector`, Supabase RLS/RPC | Cloud đang ở **Mục 10** (`20261229102514` + `face_submit.sql`); thêm `check_web_contract.sql` kiểm tra chữ ký RPC chỉ đọc; nhóm chờ Mục 10.1 (`biometric_privacy.sql`, `biometric_schedule.sql`, `link_auth_email.sql`) chưa chạy Cloud |
| `FaceID-Backend/` | API điểm danh/quản trị (14/14 route auth), giải mã so khớp RAM (Mục 10.1), pool kết nối, chống giả mạo online, AI service | Python 3.12+, FastAPI, `psycopg2`, `cryptography`, `insightface`, `onnxruntime` | `:8000` (`teacher_auth.py`, `liveness.py`, `biometrics.py`, `db.py` có `DB_SSLMODE` + `FACE_SCAN_POOL_SIZE` mặc định `0`, ghi `diem_song`, tách `device_id`, chặn `khong_ro_danh_tinh`); `:8001` (`ai_service/{insightface_run,passive,runtime_providers}.py` chỉ nạp SCRFD+ArcFace, CUDA/ROCm/DirectML/CoreML → CPU) |
| `FaceID-Client/` | Ứng dụng máy điểm danh desktop (Online + Offline SQLite) | PyQt6 (`ApiTaskWorker`, `GuiMaWorker`, `camera_worker.py` luồng AI bất đồng bộ), OpenCV, SQLite + Fernet (`LOCAL_FERNET_KEY`) | Hỗ trợ **Mã sinh viên** & **Webcam/USB/DroidCam**, `api_client.py` phát UUID `device_id` + `tai_cache_offline`, chế độ **Ngoại tuyến SQLite** 2 lượt (`dau_gio`/`cuoi_gio`), đồng bộ vào `HangChoDiemDanh` qua `/diem-danh/ma-sv` và nút xóa cache khuôn mặt; `mock_api_client.py` giữ đủ `--mock` online + demo offline |
| `FaceID-Administration/` | 1 web chung 3 vai trò *(trong monorepo)* | Vanilla JS (ESM), Vite `8.4.6`, `@supabase/supabase-js`, `write-excel-file`, Playwright, Vercel Python API | Production `https://diem-danh-bang-khuon-mat.vercel.app/` đang ghim **`260cef2`** (`Ignored Build Step` chặn auto-deploy từ `main`); 10 màn hình + `/api/v1/yeu-cau-khuon-mat.py` + `biometric_keys.py`; giữ phiên trong tab (`sessionStorage`) + tùy chọn ghi nhớ máy cá nhân |
| `tools/` | Thu mẫu, benchmark AI/PAD & công cụ sao lưu/chuyển đổi sinh trắc học | Python, PyQt6, `insightface`, `onnxruntime`, `cryptography` | Nhóm thực nghiệm (`pad_calibration`, `liveness_lab`, `benchmark_ai_core`, `face_benchmark`, `face_trials`, `capture_faces`) + nhóm vận hành Mục 10.1/10.2 (`backup_window`, `recovery_drill`, `migrate_biometrics`, `fernet_probe`); dữ liệu nằm trong `/face-lab/` (gitignored) |

---

## 2. Cơ Sở Dữ Liệu (`FaceID-Database/`)

> PostgreSQL tạo bảng không ngoặc kép nên tên thực tế trong catalog là chữ thường (`lophoc`, `sinhvien`, ...). **Giữ nguyên đặt tên tiếng Việt.**

### 9 bảng nghiệp vụ cốt lõi (`schema_postgres.sql` + `migration_2026_11_25_phase1_sync.sql`)
1. **`LopHoc`**: `id`, `ten_lop` (`VARCHAR(25)`), `created_at`.
2. **`SinhVien`**: `id`, `ma_sv` (UNIQUE), `ho_ten`, **`vector_tho VECTOR(512)`** *(sẽ đưa về NULL và chặn ghi ở Mục 10.1)*, **`vector_khuon_mat BYTEA`** (Fernet), `vector_version`, `vector_updated_at`, `lop_id`, `khoa`, `user_id` (UUID UNIQUE nối `auth.users`), `create_at`.
3. **`LopHoc_SinhVien`**: Trung gian n-n (`lop_id`, `sinh_vien_id`, `ngay_dang_ky`, `UNIQUE(lop_id, sinh_vien_id)`); trigger đồng bộ từ `SinhVien.lop_id`.
4. **`CaHoc`**: `id`, `lop_id`, `ngay`, `gio_bat_dau`, `gio_ket_thuc`, `phong_hoc`, `hinh_thuc` (`tai_lop`/`truc_tuyen`), `loai_ca` (`lich_goc`/`hoc_bu`), `ca_goc_id`. Constraints: `uq_ca_hoc`, `check_time`, trigger chống trùng giờ/phòng/GV (`session_admin.sql`).
5. **`LichSuDiemDanh`**: `id`, `sinh_vien_id`, `ca_hoc_id`, `thoi_gian`, `trang_thai` (`co_mat`/`tre`/`vang`), `dau_gio`, `dau_gio_luc`, `cuoi_gio`, `cuoi_gio_luc`, `is_synced`. Constraint: `UQ_diemdanh(ca_hoc_id, sinh_vien_id)`.
6. **`DotDiemDanh`**: Lượt `dau_gio`/`cuoi_gio` của `ca_hoc_id` (`trang_thai`: `mo`/`dong`, `mo_luc`, `dong_luc`, `giang_vien_id`, `UNIQUE(ca_hoc_id, loai)`).
7. **`HangChoDiemDanh`**: Hàng chờ xác nhận giảng viên (`dot_diem_danh_id`, `sinh_vien_id`, `request_id` UNIQUE, `trang_thai`: `cho_xac_nhan`/`chap_nhan`/`tu_choi`, `UNIQUE(dot_diem_danh_id, sinh_vien_id)`).
8. **`YeuCauDangKyKhuonMat`**: Hàng chờ duyệt mẫu khuôn mặt SV tự nộp (`vector_tho_tam`, `vector_khuon_mat_tam`, `anh_xem_truoc_base64` — ở Mục 10.1 mã hóa AES-256-GCM tiền tố `v1:` và hết hạn sau 14 ngày).
9. **`NhatKyXacThuc`**: Audit log **chỉ đọc** lưu mọi sự kiện xác thực AI (`ket_qua`, `ly_do_tu_choi`, `diem_khuon_mat`, `diem_song`, `model_version`, `device_id`, `request_id` UNIQUE).

### 4 bảng quản trị, schema nội bộ, bảo mật RLS & RPC
- **4 bảng quản trị (`public`):** `NguoiDungHeThong` (`dev_admin`/`giang_vien`/`sinh_vien`, `is_active`), `PhanCongGiangVien`, `CauHinhQuyenGiangVien` (`id = 1`, 2 công tắc mặc định `FALSE`), `NhatKyQuanTri` (`REVOKE INSERT` từ `authenticated`, chỉ ghi qua RPC và bổ sung giải trình/đính chính bất biến).
- **Schema nội bộ (ngoài Data API):** `faceid_private` (trợ giúp lịch/audit/liên kết), `face_private.gateway` (chỉ lưu SHA-256 của `FACE_SUBMIT_SECRET`).
- **Views an toàn (`security_invoker = true`):** `v_sinh_vien_an_toan`, `v_yeu_cau_khuon_mat_an_toan`.
- **Module SQL & RPC:**
  - *Đã chạy Cloud (Mục 1–10):* `admin_functions`, `student_admin`, `teacher_admin`, `class_admin`, `session_admin`, `teacher_permissions`, `account_admin`, `admin_audit`, `audit_scope`, `face_submit` (`face_submission_profile`, `face_submission_create` bản 7 tham số), `rpc_duyet_yeu_cau_khuon_mat`.
  - *Chờ Mục 10.2 mới chạy Cloud:* `biometric_privacy.sql` (`face_submission_create` bản 6 tham số không còn `p_vector`, `face_review_data`, `face_revoke_self`, ghi `XEM_ANH_DOI_CHIEU`/`DOI_CHIEU_MAU`/`THU_HOI_MAU`), `biometric_schedule.sql` (cron 5 phút), `link_auth_email.sql` (`rpc_lien_ket_email`), `auth_logs.sql` (`rpc_nhat_ky_xac_thuc` chỉ đọc phân phạm vi lớp). Kiểm tra tương thích chỉ đọc bằng `check_web_contract.sql`.

---

## 3. Danh Sách Endpoints & AI Inference

### `FaceID-Backend/main.py` (`127.0.0.1:8000`) — 14/14 route có xác thực server-side (`teacher_auth.py`)
- **10 route `TeacherDep`:** `GET /lop-hoc`, `GET /ca-hoc?lop_id=...`, `GET /sinh-vien/tra-cuu/{ma_sv}`, `POST /diem-danh/ma-sv`, `POST /diem-danh` (`FACE_LIVENESS` = `off` | `head_turn` | `passive` | `hybrid`, `FACE_PAD_THRESHOLD=0.5`, ghi `diem_song`, tách thử thách quay đầu theo `device_id`, chặn đồng hạng `khong_ro_danh_tinh`, hỗ trợ `FACE_SCAN_POOL_SIZE` 1–64 và giải mã so khớp cosine RAM theo `biometrics.py`), `POST /ca-hoc/{id}/dot-diem-danh/{loai}/mo` (409 nếu `da_chot_ca`), `GET .../hang-cho`, `POST .../xac-nhan`, `GET /diem-danh/{id}`, `GET /lop-hoc/{id}/chuyen-can`.
- **3 route `AdminDep` (ghi `NhatKyQuanTri`):** `POST /dang-ky-sinh-vien`, `PUT /sinh-vien/{id}/khuon-mat`, `DELETE /sinh-vien/{id}`.
- **1 route `StudentDep`:** `POST /yeu-cau-khuon-mat` (khớp `SinhVien.user_id`, lý do ≥ 5 ký tự khi thay mẫu).

### AI Services
- **Local AI Core (`FaceID-Backend/ai_service/`, `:8001`):** `POST /api/v1/register-face` & `POST /api/v1/process-frame` (`check_passive: bool`). `FaceAnalysis(buffalo_l)` chỉ nạp `allowed_modules=["detection", "recognition"]` (SCRFD + ArcFace); `runtime_providers.py` chọn `FACE_DEVICE=auto|gpu|cuda|dml|rocm|cpu`. Adapter `ai_core_client.py` đổi `embedding` ↔ `vector`.
- **Same-origin Serverless Registration (`FaceID-Administration/api/v1/yeu-cau-khuon-mat.py` + `face_engine.py` + `biometric_keys.py`):** ONNX Runtime CPU `buffalo_l` (SHA-256 trong RAM, retry cận mặt & khung ngang), xác thực JWT sinh viên + `x-face-submit`.

---

## 4. Bản Đồ File Lõi

- **Quản trị & tài liệu:** `PROTOCOL.md`, `nhật ký dự án.txt`, `docs/{phan_quyen_giang_vien,testing_instruction,face_benchmark,liveness,bao-mat-sinh-trac-hoc,hieu-nang-ai}.md`, `docs/kien-truc.html`, `docs/ai_memory/*`.
- **Backend & AI:** `FaceID-Backend/{main,teacher_auth,liveness,biometrics,db,crypto_utils,ai_core_client}.py`, `FaceID-Backend/ai_service/{insightface_run,passive,runtime_providers}.py`.
- **Client:** `FaceID-Client/{main_window,api_client,camera_worker,local_attendance_core,mock_api_client}.py`.
- **Database:** `FaceID-Database/{schema_postgres,migration_2026_11_25_phase1_sync,admin_functions,student_admin,teacher_admin,class_admin,session_admin,teacher_permissions,account_admin,admin_audit,audit_scope,auth_logs,face_submit,biometric_privacy,biometric_schedule,link_auth_email,check_web_contract,migration_attendance_by_code,inspect_supabase_schema}.sql`, `migration_admin_from_8.psql`, `docker-compose.yml`.
- **Web Admin:** `FaceID-Administration/{index.html,main,data,dashboard,classroom,sessions,students,teachers,accounts,audit,auth_logs,reports,faces,capture}.js`, `style.css`, `face_engine.py`, `biometric_keys.py`, `api/v1/yeu-cau-khuon-mat.py`, `smoke.js`, `qa-{auth,faces,load,preview}.js`, `README.md`, `package.json`.
- **Tools & Tests:** `tools/{capture_faces,face_trials,face_benchmark,liveness_lab,pad_calibration,benchmark_ai_core,backup_window,recovery_drill,migrate_biometrics,fernet_probe}.py`; 17 file `tests/test_*.py` (100 tests), `qa_biometrics.ps1`, `qa_attendance_load.py`, `face_stack.py`, `qa_certificate.py`, `admin_{migration,functions}.psql`.

---

## 5. Lệnh Chạy & Kiểm Thử Chuẩn (Windows PowerShell 5.1)

```powershell
# 1. Bộ kiểm thử Python chuẩn (100 tests: 96 local + 4 PG QA) & diff check
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
git diff --check

# 2. QA Docker sinh trắc học, hợp đồng SQL & tải điểm danh (cần Docker Desktop)
pwsh -NoProfile -File tests/qa_biometrics.ps1
pwsh -NoProfile -File tests/qa_biometrics.ps1 -AttendanceLoad
.\.venv\Scripts\python.exe tools/benchmark_ai_core.py --device cuda --iterations 100

# 3. Chạy dịch vụ Backend / AI Core / Client (mỗi lệnh 1 terminal)
.\.venv\Scripts\python.exe .\FaceID-Backend\ai_service\insightface_run.py   # :8001 (FACE_DEVICE=auto|gpu|cpu)
.\.venv\Scripts\python.exe .\FaceID-Backend\main.py                         # :8000 (uvicorn --workers 1 khi bật FACE_LIVENESS)
.\.venv\Scripts\python.exe .\FaceID-Client\main_window.py                   # thêm --mock để demo UI

# 4. Thực nghiệm PAD & sao lưu cô lập (xem docs/liveness.md & docs/bao-mat-sinh-trac-hoc.md)
.\.venv\Scripts\python.exe tools/pad_calibration.py --camera 0 --device auto
.\.venv\Scripts\python.exe tools/pad_calibration.py --report
.\.venv\Scripts\python.exe tools/recovery_drill.py rehearse

# 5. Web Admin (trong FaceID-Administration/, dùng npm.cmd)
npm.cmd ci; npm.cmd run build; npm.cmd test; npm.cmd run test:auth
```
