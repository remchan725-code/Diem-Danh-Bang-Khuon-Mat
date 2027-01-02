# ARCHITECTURE — Bản Đồ Kỹ Thuật Hệ Thống (Cho AI Agent)

> **Cập nhật lần cuối:** 2027-01-02 (22:40, đồng bộ tới `26b45d8` + `ae1fecd` — Mục `11.19–11.23`)
>
> **Quy tắc file này:** Mô tả chính xác kiến trúc, schema, API và lệnh chạy **hiện đang tồn tại trong code**. Luôn cập nhật in-place khi thêm/đổi bảng, endpoint hoặc file lõi; giữ **≤ 220 dòng**.

---

## 1. Tổng Quan 5 Thành Phần & Luồng Vận Hành

```text
[Web Chung 3 Vai Trò: FaceID-Administration]  ──(Supabase JS + RLS + RPC + pre-request guard)──► [Supabase: vvholtqyeyvvgcjyfsqq]
  (Vanilla JS ESM + Vite 8 + Vercel Python)                                                      (PostgreSQL + pgvector + Auth + RLS)
    └── /api/v1/yeu-cau-khuon-mat.py (same-origin CPU ONNX buffalo_l) ──► face_submission_create()          ▲
                                                                                                            │ (psycopg2 pool + SELECT 1 + deadlines)
[FaceID-Client: PyQt6 Desktop]  ──(Supabase Auth JWT)───────────────────────────────────────────────────────┤
  (Mã SV / Camera bất đồng bộ + read_retry 1–16s + 3s sync + Phiên + SQLite cô lập theo tài khoản/phục hồi/ngoại lệ)
         └──(Bearer JWT, HTTP :8000 / HTTPS ngoài local)──► [FaceID-Backend: FastAPI :8000 (21/21 route, max 32 req, 503 Retry-After: 2)]
                                                                    │ (HTTP :8001, 1 luồng suy luận, hàng đợi 16 → 503 Retry-After: 1)
                                                                    ▼
                                                            [ai_service: SCRFD + ArcFace + quality + anti-spoof-mn3]
```

| Thư mục | Vai trò | Công nghệ chính | Ghi chú quan trọng |
| :--- | :--- | :--- | :--- |
| `FaceID-Database/` | Schema, migration, RPC quản trị, bảo mật phiên, kiểm tra hợp đồng, Docker Compose | PostgreSQL 16 + `pgvector`, `pg_cron`, Supabase RLS/RPC | Cloud ở **Mục 10** (`20261229102514` + `face_submit.sql`); trên `main` có thêm 4 gói chờ phát hành (`10.1`, `link_auth_email`, `14`, `11.8–11.13`) và `check_web_contract.sql` |
| `FaceID-Backend/` | API điểm danh/quản trị/phiên/đối soát (**21/21 route** auth + session check), tự phục hồi pool DB, chặn quá tải, so khớp RAM, chống giả mạo, AI service | Python 3.12+, FastAPI, `psycopg2`, `cryptography`, `insightface`, `onnxruntime` | `:8000` (`teacher_auth.py`, `liveness.py`, `biometrics.py`, `db.py` có `SELECT 1`, `FACE_DB_STATEMENT_MS=5000`, `FACE_DB_IO_MS=8000`, `FACE_DB_MAX_REQUESTS=32`, nghỉ 2s khi DB treo, `FACE_SCAN_POOL_SIZE` mặc định `0`); `:8001` (`ai_service/{insightface_run,passive,runtime_providers}.py` SCRFD+ArcFace, `FACE_AI_CAPACITY=16`, CUDA/ROCm/DirectML/CoreML → CPU) |
| `FaceID-Client/` | Ứng dụng máy điểm danh desktop (Online đa thiết bị + Offline SQLite cô lập theo tài khoản) | PyQt6 (`ApiTaskWorker`, `GuiMaWorker`, `camera_worker.py`, `read_retry.py`, `offline_recovery.py`, `sync_exceptions.py`), OpenCV, SQLite + Fernet (`LOCAL_FERNET_KEY`) | Giãn nhịp đọc `1–16s` + jitter + `Retry-After`, không tự phát lại POST; đồng bộ ca 3s + `mo_luc` + `409`; quản lý phiên & hạn `60s`; kho SQLite riêng `%LOCALAPPDATA%\DiemDanhBangKhuonMat\accounts\<sha256>\attendance.sqlite3` (demo riêng `demo`), đối soát tệp cũ (`recovery.sqlite3` + `recovery_rounds`) & quản lý ngoại lệ (`sync_events`); `mock_api_client.py` đủ `--mock` |
| `FaceID-Administration/` | 1 web chung 3 vai trò *(trong monorepo)* | Vanilla JS (ESM), Vite `8.4.6`, `@supabase/supabase-js`, `write-excel-file`, Playwright, Vercel Python API | Production `https://diem-danh-bang-khuon-mat.vercel.app/` ghim **`260cef2`** (`Ignored Build Step`); 11 màn hình/tab (gồm **`Bảo mật`** `security.js` & tab con **`Xác thực AI`** `auth_logs.js`) + `/api/v1/yeu-cau-khuon-mat.py` + `biometric_keys.py` |
| `tools/` | Thu mẫu, benchmark AI/PAD & sao lưu/chuyển đổi sinh trắc học | Python, PyQt6, `insightface`, `onnxruntime`, `cryptography` | Thực nghiệm (`pad_calibration`, `liveness_lab`, `benchmark_ai_core`, `face_benchmark`, `face_trials`, `capture_faces`) + vận hành Mục 10.1/10.2 (`backup_window`, `recovery_drill`, `migrate_biometrics`, `fernet_probe`); dữ liệu ở `/face-lab/` (gitignored) |

---

## 2. Cơ Sở Dữ Liệu (`FaceID-Database/`)

> PostgreSQL tạo bảng không ngoặc kép nên tên thực tế trong catalog là chữ thường (`lophoc`, `sinhvien`, `phiengiangvien`, ...). **Giữ nguyên đặt tên tiếng Việt.**

### 9 bảng nghiệp vụ cốt lõi (`schema_postgres.sql` + `migration_2026_11_25_phase1_sync.sql`)
1. **`LopHoc`**: `id`, `ten_lop` (`VARCHAR(25)`), `created_at`.
2. **`SinhVien`**: `id`, `ma_sv` (UNIQUE), `ho_ten`, **`vector_tho VECTOR(512)`** *(đưa về NULL & chặn ghi ở Mục 10.1)*, **`vector_khuon_mat BYTEA`** (Fernet), `vector_version`, `vector_updated_at`, `lop_id`, `khoa`, `user_id` (UUID UNIQUE nối `auth.users`), `create_at`.
3. **`LopHoc_SinhVien`**: Trung gian n-n (`lop_id`, `sinh_vien_id`, `ngay_dang_ky`, `UNIQUE(lop_id, sinh_vien_id)`); trigger đồng bộ từ `SinhVien.lop_id`.
4. **`CaHoc`**: `id`, `lop_id`, `ngay`, `gio_bat_dau`, `gio_ket_thuc`, `phong_hoc`, `hinh_thuc` (`tai_lop`/`truc_tuyen`), `loai_ca` (`lich_goc`/`hoc_bu`), `ca_goc_id`. Constraints: `uq_ca_hoc`, `check_time`, trigger chống trùng giờ/phòng/GV (`session_admin.sql`).
5. **`LichSuDiemDanh`**: `id`, `sinh_vien_id`, `ca_hoc_id`, `thoi_gian`, `trang_thai` (`co_mat`/`tre`/`vang`), `dau_gio`, `dau_gio_luc`, `cuoi_gio`, `cuoi_gio_luc`, `is_synced`. Constraint: `UQ_diemdanh(ca_hoc_id, sinh_vien_id)`.
6. **`DotDiemDanh`**: Lượt `dau_gio`/`cuoi_gio` của `ca_hoc_id` (`trang_thai`: `mo`/`dong`, `mo_luc`, `dong_luc`, `giang_vien_id`, `UNIQUE(ca_hoc_id, loai)`).
7. **`HangChoDiemDanh`**: Hàng chờ xác nhận giảng viên (`dot_diem_danh_id`, `sinh_vien_id`, `request_id` UNIQUE, `trang_thai`: `cho_xac_nhan`/`chap_nhan`/`tu_choi`, `UNIQUE(dot_diem_danh_id, sinh_vien_id)`).
8. **`YeuCauDangKyKhuonMat`**: Hàng chờ duyệt mẫu khuôn mặt SV tự nộp (`vector_tho_tam`, `vector_khuon_mat_tam`, `anh_xem_truoc_base64` — Mục 10.1 mã hóa AES-256-GCM tiền tố `v1:` hạn 14 ngày).
9. **`NhatKyXacThuc`**: Audit log **chỉ đọc** lưu mọi sự kiện xác thực AI (`ket_qua`, `ly_do_tu_choi`, `diem_khuon_mat`, `diem_song`, `model_version`, `device_id`, `request_id` UNIQUE; index `idx_nhatkyxacthuc_time_id`).

### 5 bảng quản trị & phiên, schema nội bộ, bảo mật RLS & RPC
- **5 bảng quản trị (`public`):** `NguoiDungHeThong` (`dev_admin`/`giang_vien`/`sinh_vien`, `is_active`), `PhanCongGiangVien`, `CauHinhQuyenGiangVien` (`id = 1`, 2 công tắc mặc định `FALSE`), `NhatKyQuanTri` (bất biến, chỉ ghi qua RPC + giải trình/đính chính), **`PhienGiangVien`** (`migration_teacher_sessions.sql`: sổ phiên chung 3 vai trò `auth_session`, `platform`, `started_at`, `last_seen`, `ended_at`, `ended_by`, `system_reason='auth_end'`, `concurrent_login`; `REVOKE ALL` từ `anon`/`authenticated`).
- **Schema nội bộ (ngoài Data API):**
  - `faceid_private`: trợ giúp lịch/audit/liên kết/`auth_log_report`.
  - `face_private.gateway`: chỉ lưu SHA-256 của `FACE_SUBMIT_SECRET`.
  - `faceid_security` (`web_security.sql`): `guard()` (gắn vào `pgrst.db_pre_request`), `manage()`, `reconcile(uuid)`, `retention_days()` (`90`), `maintain()` (`SECURITY DEFINER`, khóa `pg_try_advisory_xact_lock`, không xóa dữ liệu) và bảng đơn dòng `faceid_security.maintenance`. Vai trò bảo trì giới hạn quyền `faceid_maintenance` (`security_maintenance_role.sql`) + lịch `pg_cron` 5 phút tùy chọn (`security_schedule.sql`).
- **Views an toàn (`security_invoker = true`):** `v_sinh_vien_an_toan`, `v_yeu_cau_khuon_mat_an_toan`.
- **Module SQL & RPC:**
  - *Đã chạy Cloud (Mục 1–10):* `admin_functions`, `student_admin`, `teacher_admin`, `class_admin`, `session_admin`, `teacher_permissions`, `account_admin`, `admin_audit`, `audit_scope`, `face_submit` (`face_submission_profile`, `face_submission_create` 7 tham số), `rpc_duyet_yeu_cau_khuon_mat`.
  - *Chờ đồng bộ lên Cloud (sau Mục 10.2):* `biometric_privacy.sql` (`face_submission_create` 6 tham số, `face_review_data`, `face_revoke_self`), `biometric_schedule.sql`, `link_auth_email.sql` (`rpc_lien_ket_email`), `auth_logs.sql` (`rpc_nhat_ky_xac_thuc`), `migration_teacher_sessions.sql` + `web_security.sql` (`rpc_bao_mat`) + tùy chọn `security_maintenance_role.sql`/`security_schedule.sql`. Kiểm tra tương thích chỉ đọc bằng `check_web_contract.sql`.

---

## 3. Danh Sách Endpoints & AI Inference

### `FaceID-Backend/main.py` (`127.0.0.1:8000`) — 21/21 route có xác thực, kiểm tra sổ phiên & giới hạn tải (`FACE_DB_MAX_REQUESTS=32`)
- **16 route `TeacherDep`:** `GET /lop-hoc`, `GET /ca-hoc?lop_id=...` (gồm `luot_dang_mo`), `GET /sinh-vien/tra-cuu/{ma_sv}`, `POST /diem-danh/ma-sv`, `POST /diem-danh/phuc-hoi` (`chi_kiem_tra=true|false`, đối chiếu `request_id` & `mo_luc` chống gửi sang lượt mở lại), `POST /diem-danh` (`FACE_LIVENESS`, `FACE_PAD_THRESHOLD=0.5`, `diem_song`, `device_id`, chặn `khong_ro_danh_tinh`, kiểm tra lại phiên trước ghi sau AI, `FACE_SCAN_POOL_SIZE`), `GET /ca-hoc/{id}/dot-diem-danh`, `GET /ca-hoc/{id}/doi-soat` (đối chiếu chỉ đọc cho phục hồi tệp SQLite cũ), `POST /ca-hoc/{id}/dot-diem-danh/{loai}/mo` (`409` nếu `da_chot_ca`/xung đột), `GET .../hang-cho`, `POST .../xac-nhan`, `GET /diem-danh/{id}`, `GET /lop-hoc/{id}/chuyen-can`, `GET /phien`, `POST /phien/dang-xuat`, `POST /phien/{session_id}/thu-hoi`.
- **3 route `AdminDep` (ghi `NhatKyQuanTri`):** `POST /dang-ky-sinh-vien`, `PUT /sinh-vien/{id}/khuon-mat`, `DELETE /sinh-vien/{id}`.
- **1 route `Reviewer` (`dev_admin` / `giang_vien` phụ trách):** `GET /yeu-cau-khuon-mat?review=...` (giải mã ảnh đối chiếu AES-256-GCM, ghi `XEM_ANH_DOI_CHIEU`).
- **1 route `StudentDep`:** `POST /yeu-cau-khuon-mat` (khớp `SinhVien.user_id`, lý do ≥ 5 ký tự khi thay mẫu).

### AI Services
- **Local AI Core (`FaceID-Backend/ai_service/`, `:8001`):** `POST /api/v1/register-face` & `POST /api/v1/process-frame` (`check_passive: bool`). `FaceAnalysis(buffalo_l)` chỉ nạp `["detection", "recognition"]`; `runtime_providers.py` chọn `FACE_DEVICE=auto|gpu|cuda|dml|rocm|cpu`. Chạy 1 luồng suy luận với hàng đợi giới hạn `FACE_AI_CAPACITY=16` (`1–64`), đầy trả `503 + Retry-After: 1`. Adapter `ai_core_client.py` đổi `embedding` ↔ `vector`.
- **Same-origin Serverless Registration (`FaceID-Administration/api/v1/yeu-cau-khuon-mat.py` + `face_engine.py` + `biometric_keys.py`):** ONNX CPU `buffalo_l`, kiểm tra JWT sinh viên + `x-face-submit`, phân biệt `401`/`403`/`503` phụ thuộc `faceid_security.guard()`.

---

## 4. Bản Đồ File Lõi

- **Quản trị & tài liệu:** `PROTOCOL.md`, `nhật ký dự án.txt`, `docs/{phan_quyen_giang_vien,testing_instruction,face_benchmark,liveness,bao-mat-sinh-trac-hoc,hieu-nang-ai,thu-tai-gpu,bao-mat-phien}.md`, `docs/benchmarks/{gpu-*,bao-tri-phien.md,tai-hon-hop.md}`, `docs/kien-truc.html`, `docs/ai_memory/*`.
- **Backend & AI:** `FaceID-Backend/{main,teacher_auth,liveness,biometrics,db,crypto_utils,ai_core_client}.py`, `FaceID-Backend/ai_service/{insightface_run,passive,runtime_providers}.py`.
- **Client:** `FaceID-Client/{main_window,api_client,camera_worker,read_retry,local_attendance_core,offline_recovery,sync_exceptions,mock_api_client}.py`.
- **Database:** `FaceID-Database/{schema_postgres,migration_2026_11_25_phase1_sync,admin_functions,student_admin,teacher_admin,class_admin,session_admin,teacher_permissions,account_admin,admin_audit,audit_scope,auth_logs,face_submit,biometric_privacy,biometric_schedule,link_auth_email,migration_teacher_sessions,web_security,security_maintenance_role,security_schedule,check_web_contract,migration_attendance_by_code,inspect_supabase_schema}.sql`, `migration_admin_from_8.psql`, `docker-compose.yml`.
- **Web Admin:** `FaceID-Administration/{index.html,main,data,dashboard,classroom,sessions,students,teachers,accounts,audit,auth_logs,security,reports,faces,capture}.js`, `{style,security}.css`, `face_engine.py`, `biometric_keys.py`, `api/v1/yeu-cau-khuon-mat.py`, `smoke.js`, `qa-{auth,faces,load,preview,security,maintenance}.js`, `README.md`, `package.json`.
- **Tools & Tests:** `tools/{capture_faces,face_trials,face_benchmark,liveness_lab,pad_calibration,benchmark_ai_core,backup_window,recovery_drill,migrate_biometrics,fernet_probe}.py`; 22 file `tests/test_*.py` (168 tests), `qa_biometrics.ps1`, `qa_attendance_load.py`, `qa_network_sync.py`, `qa_mixed.py`, `face_stack.py`, `qa_certificate.py`, `admin_{migration,functions}.psql`.

---

## 5. Lệnh Chạy & Kiểm Thử Chuẩn (Windows PowerShell 5.1)

```powershell
# 1. Bộ kiểm thử Python chuẩn (168 tests: 158 local + 10 PG QA) & diff check
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
git diff --check

# 2. QA Docker sinh trắc học, đồng bộ đa thiết bị (test_flapping / -LongOutage) & tải (cần Docker Desktop)
pwsh -NoProfile -File tests/qa_biometrics.ps1
pwsh -NoProfile -File tests/qa_biometrics.ps1 -NetworkSync
pwsh -NoProfile -File tests/qa_biometrics.ps1 -LongOutage
pwsh -NoProfile -File tests/qa_biometrics.ps1 -AttendanceLoad
.\.venv\Scripts\python.exe tools/benchmark_ai_core.py --device cuda --iterations 100 --profile

# 3. Chạy dịch vụ Backend / AI Core / Client (mỗi lệnh 1 terminal)
.\.venv\Scripts\python.exe .\FaceID-Backend\ai_service\insightface_run.py   # :8001 (FACE_DEVICE=auto|gpu|cpu, FACE_AI_CAPACITY=16)
.\.venv\Scripts\python.exe .\FaceID-Backend\main.py                         # :8000 (bật lifespan cho FACE_DB_IO_MS; --workers 1 khi bật liveness)
.\.venv\Scripts\python.exe .\FaceID-Client\main_window.py                   # thêm --mock để demo UI online/offline

# 4. Thực nghiệm PAD & sao lưu cô lập (docs/liveness.md & docs/bao-mat-sinh-trac-hoc.md)
.\.venv\Scripts\python.exe tools/pad_calibration.py --camera 0 --device auto
.\.venv\Scripts\python.exe tools/pad_calibration.py --report
.\.venv\Scripts\python.exe tools/recovery_drill.py rehearse

# 5. Web Admin (trong FaceID-Administration/, dùng npm.cmd; test:auth/security/maintenance/reliability/mixed cần Docker)
npm.cmd ci; npm.cmd run build; npm.cmd test
npm.cmd run test:auth; npm.cmd run test:security; npm.cmd run test:maintenance; npm.cmd run test:reliability; npm.cmd run test:mixed
```
