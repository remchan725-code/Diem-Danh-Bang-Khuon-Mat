# ARCHITECTURE — Bản Đồ Kỹ Thuật Hệ Thống (Cho AI Agent)

> **Cập nhật lần cuối:** 2026-12-27
>
> **Quy tắc file này:** Mô tả chính xác kiến trúc, schema, API và lệnh chạy **hiện đang tồn tại trong code**. Luôn cập nhật in-place khi thêm/đổi bảng, endpoint hoặc file lõi; giữ **≤ 220 dòng**.

---

## 1. Tổng Quan 4 Thành Phần & Luồng Vận Hành

```text
[Web Admin: FaceID-Administration]  ──(Supabase JS + RLS + RPC)──►  [Supabase Cloud: vvholtqyeyvvgcjyfsqq]
  (Vanilla JS ESM + Vite 8, RAM-only)                                (PostgreSQL + pgvector + Auth + RLS)
                                                                                 ▲
[FaceID-Client: PyQt6 Desktop]  ──(Supabase Auth JWT)────────────────────────────┤
  (Mã SV Pha 1 / Camera + DroidCam Pha 2)                                        │ (psycopg2)
         │                                                                       │
         └──(Bearer JWT, HTTP :8000 / HTTPS ngoài local)──► [FaceID-Backend: FastAPI :8000]
                                                                    │ (HTTP :8001)
                                                                    ▼
                                                            [ai_service: InsightFace buffalo_l]
```

| Thư mục | Vai trò | Công nghệ chính | Ghi chú quan trọng |
| :--- | :--- | :--- | :--- |
| `FaceID-Database/` | Schema, migration, Docker Compose local | PostgreSQL 16 + `pgvector`, Supabase RLS/RPC | Cloud có 13 bảng + RLS + 4 hàm quản trị + `rpc_quan_ly_sinh_vien`; Docker Compose local map `5434 -> 5432` (`attendance_db`) |
| `FaceID-Backend/` | API nghiệp vụ, xác thực GV, mã hóa Fernet, adapter AI | Python 3.12+, FastAPI, `psycopg2`, `cryptography`, `requests` | Process chính `:8000` (`teacher_auth.py` bảo vệ 10 route); `ai_service/insightface_run.py` chạy riêng `:8001` |
| `FaceID-Client/` | Ứng dụng máy điểm danh desktop | PyQt6 (`QStackedWidget`, `QThread`, `QtMultimedia`), OpenCV, SQLite | Hỗ trợ **Mã sinh viên** (`GuiMaWorker`) & **Camera/DroidCam**; đăng nhập/đăng xuất GV; xuất CSV; `local_attendance_core.py` chưa nối GUI |
| `FaceID-Administration/` | Web quản trị *(nằm trong monorepo)* | Vanilla JS (ES Modules), Vite `8.4.6`, `@supabase/supabase-js`, `lucide`, Playwright | Deploy tĩnh tại `https://faceid-admin.vercel.app/` (`dist`); phiên chỉ lưu RAM (`persistSession: false`); fallback dữ liệu mẫu khi thiếu `.env.local`; có `smoke.js` + `qa-auth.js` |

---

## 2. Cơ Sở Dữ Liệu (`FaceID-Database/`)

> PostgreSQL tạo bảng không ngoặc kép nên tên thực tế trong catalog là chữ thường (`lophoc`, `sinhvien`, ...). **Giữ nguyên đặt tên tiếng Việt.**

### 9 bảng nghiệp vụ cốt lõi (`schema_postgres.sql` + `migration_2026_11_25_phase1_sync.sql`)
1. **`LopHoc`**: `id`, `ten_lop` (`VARCHAR(25)`), `created_at`.
2. **`SinhVien`**: `id`, `ma_sv` (UNIQUE), `ho_ten`, **`vector_tho VECTOR(512)`** (truy vấn cosine pgvector), **`vector_khuon_mat BYTEA`** (template mã hóa Fernet), `vector_version`, `vector_updated_at`, `lop_id` (lớp hành chính mặc định), `khoa`, `user_id` (UUID UNIQUE nối `auth.users`), `create_at`.
3. **`LopHoc_SinhVien`**: Trung gian n-n (`lop_id`, `sinh_vien_id`, `ngay_dang_ky`, `UNIQUE(lop_id, sinh_vien_id)`); trigger `trg_sync_sinhvien_primary_class` tự đồng bộ `SinhVien.lop_id`.
4. **`CaHoc`**: `id`, `lop_id`, `ngay`, `gio_bat_dau`, `gio_ket_thuc`, `phong_hoc`, `hinh_thuc` (`tai_lop`/`truc_tuyen`), `loai_ca` (`lich_goc`/`hoc_bu`), `ca_goc_id`. Constraints: `uq_ca_hoc(lop_id, ngay, gio_bat_dau)`, `check_time`.
5. **`LichSuDiemDanh`**: `id`, `sinh_vien_id`, `ca_hoc_id`, `thoi_gian`, `trang_thai` (`co_mat`/`tre`/`vang`), `dau_gio`, `dau_gio_luc`, `cuoi_gio`, `cuoi_gio_luc`, `is_synced`. Constraint: `UQ_diemdanh(ca_hoc_id, sinh_vien_id)`.
6. **`DotDiemDanh`**: Mở/đóng lượt `dau_gio`/`cuoi_gio` của `ca_hoc_id` (`trang_thai`: `mo`/`dong`, `mo_luc`, `dong_luc`, `giang_vien_id`, `UNIQUE(ca_hoc_id, loai)`).
7. **`HangChoDiemDanh`**: Hàng chờ xác nhận giảng viên (`dot_diem_danh_id`, `sinh_vien_id`, `request_id` UNIQUE, `trang_thai`: `cho_xac_nhan`/`chap_nhan`/`tu_choi`, `UNIQUE(dot_diem_danh_id, sinh_vien_id)`).
8. **`YeuCauDangKyKhuonMat`**: Hàng chờ duyệt mẫu khuôn mặt SV tự nộp (`vector_tho_tam`, `vector_khuon_mat_tam`, `anh_xem_truoc_base64` tạm — xóa ngay khi duyệt/từ chối, `trang_thai`: `cho_duyet`/`da_duyet`/`tu_choi`, unique index chỉ 1 yêu cầu `cho_duyet`/SV).
9. **`NhatKyXacThuc`**: Audit log **chỉ đọc** lưu mọi lần xác thực AI (`ket_qua`: `chap_nhan`/`tu_choi`/`khong_xac_dinh`, `ly_do_tu_choi` bắt buộc khi `tu_choi`, `diem_khuon_mat`, `diem_song`, `model_version`, `device_id`, `request_id` UNIQUE).

### 4 bảng quản trị, bảo mật RLS & RPC (`migration_admin_from_8.psql`, `admin_functions.sql`, `student_admin.sql`)
- **4 bảng quản trị:** `NguoiDungHeThong` (`vai_tro`: `dev_admin`/`giang_vien`/`sinh_vien`, `is_active`), `PhanCongGiangVien`, `CauHinhQuyenGiangVien` (`id = 1`, 2 công tắc mặc định `FALSE`), `NhatKyQuanTri` (`REVOKE INSERT` từ `authenticated` — chỉ RPC/server ghi).
- **Bảo vệ sinh trắc học:** `REVOKE ALL` quyền bảng thừa từ `anon`/`authenticated`/`PUBLIC`; `SinhVien` chỉ `GRANT SELECT` các cột an toàn và `REVOKE DELETE` từ `authenticated`. Trình duyệt chỉ đọc qua view `v_sinh_vien_an_toan` và `v_yeu_cau_khuon_mat_an_toan` (`security_invoker = true`).
- **Hàm & RPC:**
  - `prevent_role_escalation()` (trigger `BEFORE UPDATE` trên `NguoiDungHeThong`, không tạo trigger trên `auth.users`).
  - `sync_auth_user_email()` -> `boolean` (đồng bộ email đã xác nhận của chính user).
  - `rpc_doi_ca_hoc(...)` -> `jsonb {id, changed}` (chặn ca đã mở/có lịch sử, bắt buộc lý do, ghi `NhatKyQuanTri`).
  - `rpc_dieu_chinh_diem_danh(...)` -> `jsonb {id, changed}` (chỉ sửa sau khi chốt 2 lượt; thiếu mốc chỉ cho `vang`; đặt `is_synced = false`; ghi `NhatKyQuanTri`).
  - `rpc_quan_ly_sinh_vien(p_action, ...)` -> `int` (chỉ `dev_admin`: `THEM_LOP`/`THEM_SV`/`SUA_SV`/`XOA_SV` có điều kiện, giữ mã cố định, ghi `NhatKyQuanTri`).
  - `rpc_duyet_yeu_cau_khuon_mat(p_yeu_cau_id, p_quyet_dinh, p_ly_do)` -> `jsonb` (chốt vector sang `SinhVien` nếu duyệt, xóa ảnh/vector tạm, ghi `NhatKyQuanTri`).

---

## 3. Danh Sách Endpoints Hiện Hành

### `FaceID-Backend/main.py` (`127.0.0.1:8000`)
- **10 route đã bảo vệ bằng `TeacherDep` (`teacher_auth.py` — Bearer JWT Supabase Auth + `NguoiDungHeThong`/`PhanCongGiangVien`):**
  - `GET /api/v1/lop-hoc`, `GET /api/v1/ca-hoc?lop_id=...`, `GET /api/v1/sinh-vien/tra-cuu/{ma_sv}`
  - `POST /api/v1/diem-danh/ma-sv` (Pha 1, không cần AI Core)
  - `POST /api/v1/diem-danh` (Pha 2, gọi AI Core, lọc SV theo `LopHoc_SinhVien`, `FOR SHARE`, `ON CONFLICT ... DO NOTHING RETURNING id`)
  - `POST /api/v1/ca-hoc/{ca_hoc_id}/dot-diem-danh/{loai}/mo`
  - `GET /api/v1/ca-hoc/{ca_hoc_id}/dot-diem-danh/{loai}/hang-cho`
  - `POST /api/v1/ca-hoc/{ca_hoc_id}/dot-diem-danh/{loai}/xac-nhan` (khi đủ 2 lượt đóng: chỉ `1–1` = `co_mat`, còn lại + SV chưa gửi mã = `vang`)
  - `GET /api/v1/diem-danh/{ca_hoc_id}`, `GET /api/v1/lop-hoc/{lop_id}/chuyen-can`
- **4 route hồ sơ/khuôn mặt CHƯA gắn auth (chỉ dùng nội bộ, cần khóa trước khi public):**
  - `POST /api/v1/dang-ky-sinh-vien`, `POST /api/v1/yeu-cau-khuon-mat`, `PUT /api/v1/sinh-vien/{sinh_vien_id}/khuon-mat`, `DELETE /api/v1/sinh-vien/{sinh_vien_id}`

### `FaceID-Backend/ai_service/insightface_run.py` (`127.0.0.1:8001`)
- `POST /api/v1/register-face`, `POST /api/v1/process-frame`.
- **Adapter bắt buộc:** `FaceID-Backend/ai_core_client.py` chuyển đổi payload (`embedding` ↔ `vector`) giữa AI Core và `main.py`.

---

## 4. Bản Đồ File Lõi

- **Quản trị chung:** `PROTOCOL.md`, `nhật ký dự án.txt`, `docs/phan_quyen_giang_vien.md`, `docs/kien-truc.html`, `docs/ai_memory/*`.
- **Backend:** `FaceID-Backend/main.py`, `teacher_auth.py`, `db.py`, `crypto_utils.py`, `ai_core_client.py`, `ai_service/insightface_run.py`.
- **Client:** `FaceID-Client/main_window.py`, `api_client.py`, `camera_worker.py`, `local_attendance_core.py`, `mock_api_client.py` *(tạm demo)*.
- **Database:** `FaceID-Database/schema_postgres.sql`, `migration_admin_from_8.psql`, `migration_2026_11_25_phase1_sync.sql`, `admin_functions.sql`, `student_admin.sql`, `migration_attendance_by_code.sql`, `inspect_supabase_schema.sql`, `docker-compose.yml`.
- **Web Admin:** `FaceID-Administration/{index.html,main.js,data.js,students.js,style.css,smoke.js,qa-auth.js,README.md,package.json}`.
- **Tests:** `tests/{test_local_attendance_core.py,test_gui_ma.py,test_teacher_auth.py,admin_migration.psql,admin_functions.psql}`.

---

## 5. Lệnh Chạy & Kiểm Thử Chuẩn (Windows PowerShell 5.1)

```powershell
# 1. Bộ kiểm thử Python chuẩn (theo PROTOCOL.md Mục 09)
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
git diff --check

# 2. Chạy dịch vụ Backend / AI Core / Client (mỗi lệnh 1 terminal)
.\.venv\Scripts\python.exe .\FaceID-Backend\ai_service\insightface_run.py   # :8001
.\.venv\Scripts\python.exe .\FaceID-Backend\main.py                         # :8000
.\.venv\Scripts\python.exe .\FaceID-Client\main_window.py                   # thêm --mock để demo UI

# 3. Web Admin (chạy trong FaceID-Administration/, dùng npm.cmd nếu PS chặn npm.ps1)
npm.cmd ci
npm.cmd run dev        # giao diện mẫu nếu thiếu .env.local, hoặc nối Cloud nếu có .env.local
npm.cmd run build; npm.cmd test       # đóng gói + smoke Edge 1366/375px
npm.cmd run test:auth                 # QA Auth/RLS/RPC/Audit với Docker pgvector + GoTrue + PostgREST

# 4. Kiểm thử SQL migration & 4 hàm quản trị (trong container pgvector QA trống)
psql -X -h 127.0.0.1 -p 55439 -U postgres -d faceid_admin_qa -f tests/admin_migration.psql
```
