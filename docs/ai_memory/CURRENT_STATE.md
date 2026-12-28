# CURRENT_STATE — Trạng Thái Hiện Tại Dự Án (Hot Context Cho AI Agent)

> **Cập nhật lần cuối:** 2026-12-28 (03:00)
>
> **Giao thức gốc:** Đọc kèm `PROTOCOL.md` (v1.0, 26/12/2026 — thay thế `AGENTS.md`, `CLAUDE.md`, `CODEX.md`).
>
> **Quy tắc file này:** File "RAM nóng" bắt buộc đọc đầu mỗi phiên. Luôn **ghi đè theo hiện trạng mới nhất** (không cộng dồn thành nhật ký dài), giữ **≤ 150 dòng**. Lịch sử chi tiết cho con người nằm ở `nhật ký dự án.txt`.

---

## 1. Mục Tiêu Giai Đoạn Hiện Tại (Sau Buổi Báo Cáo 19/11/2026)

Theo góp ý GVHD ngày 19/11/2026 (`docs/ke_hoach/sau_buoi_bao_cao_tien_do_2026_11_19.md`), dự án chia làm **2 pha độc lập**:

- **Pha 1 (ĐANG ƯU TIÊN):** Hoàn thiện và chạy thông suốt **Hệ thống điểm danh cốt lõi không phụ thuộc nhận dạng khuôn mặt** — dùng **nhập `ma_sv`**, nhiều lớp / nhiều ca / phòng học / giảng viên xác nhận 2 lượt (`dau_gio` + `cuoi_gio`, chỉ `1–1` mới tính `co_mat`, còn lại tính `vang`) / sửa điểm danh có lý do + log / **thống kê & xuất CSV hoặc Excel** / quản trị đầy đủ & cổng sinh viên trên Web Admin.
- **Pha 2 (SAU PHA 1):** Nối module **Nhận dạng khuôn mặt (`InsightFace buffalo_l`)** thay bước nhập `ma_sv`, ưu tiên **nhận đúng người + từ chối người lạ + phản hồi ảnh mờ/lỗi**, dữ liệu sinh viên Học viện gắn nhãn (`ma_sv`, `ho_ten`, `lop`, `khoa`), luồng duyệt mẫu khuôn mặt, rồi Liveness Detection và đồng bộ Offline SQLite.

---

## 2. Mốc Vừa Hoàn Thành Gần Nhất (2026-12-27 → 2026-12-28)

1. **Web Admin + Cloud — Quản lý Giảng viên, Lớp học & Ghi danh đa lớp (`ddeadcf`, `18a360e`, Đức):**
   - Triển khai `teacher_admin.sql` (`rpc_quan_ly_giang_vien`) và `class_admin.sql` (`rpc_danh_sach_lop`, `rpc_quan_ly_lop`) lên Supabase Cloud `vvholtqyeyvvgcjyfsqq`; thu hồi quyền ghi trực tiếp từ `authenticated` trên `nguoidunghethong`, `phanconggiangvien`, `lophoc`, `lophoc_sinhvien`. Cloud hiện có **2 lớp, 2 lượt ghi danh, 0 giảng viên** (không dùng làm dữ liệu QA).
   - `FaceID-Administration/` bổ sung tab **Giảng viên** (`teachers.js`), tab **Lớp học** (`classroom.js`) và nâng cấp tab **Sinh viên** (`students.js`: đa lớp + `giang_vien` chỉ xem), deploy tĩnh mới tại **`https://faceid-admin.vercel.app/`** (HTTP 200), đạt `admin_migration.psql`, `npm.cmd run test:auth`, `npm.cmd test`, `npm.cmd run build`.
2. **Nâng cấp Desktop PyQt Client & khóa bảo mật toàn bộ Backend (`170fa82` → `4949dcd` → 28/12, Nam):**
   - `FaceID-Backend/teacher_auth.py` & `main.py`: gắn `AdminDep` (`dev_admin` đang hoạt động, `FOR SHARE`) cho 3 API hồ sơ/khuôn mặt (`POST /dang-ky-sinh-vien`, `PUT /sinh-vien/{id}/khuon-mat`, `DELETE /sinh-vien/{id}`), siết điều kiện xóa khớp `rpc_quan_ly_sinh_vien` và ghi `NhatKyQuanTri`; gắn `StudentDep` (`sinh_vien` khớp `SinhVien.user_id`) cho `POST /yeu-cau-khuon-mat` (chặn nộp hộ trước khi gọi AI Core); chặn mở lại lượt khi ca đã chốt đủ 2 lượt ở `mo_dot_diem_danh` (HTTP 409). Toàn bộ **14/14 route FastAPI** nay đã có xác thực server-side.
   - `FaceID-Backend/db.py`: đọc env động trong `get_connection()` và hỗ trợ thêm `DB_SSLMODE` (giữ nguyên default port `5433` và tương thích `PGSSLMODE`).
   - `FaceID-Client/main_window.py` & `mock_api_client.py`: đưa toàn bộ thao tác mạng sang `ApiTaskWorker(QThread)` + chống stale response + hoãn `closeEvent`; chuẩn hóa phản hồi 3 trạng thái quét; đồng bộ `mock_api_client.py` theo hợp đồng 2 lượt (`1–1` = `co_mat`).
   - Kiểm thử (`tests/test_attendance_edge_cases.py`, `test_client_ui_and_mock.py`, `test_backend_auth_and_locks.py`): chạy `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` đạt **31/32 OK, 1 skipped** (`test_two_classes` cần Postgres QA local); smoke `--mock` đạt.

---

## 3. Bảng Trạng Thái Thực Tế Từng Module

| Module | Đã có trong mã nguồn | Trạng thái kiểm thử thực tế |
| :--- | :--- | :--- |
| **`FaceID-Database/`** | `schema_postgres.sql`, `migration_admin_from_8.psql`, `migration_2026_11_25_phase1_sync.sql`, `admin_functions.sql`, `student_admin.sql`, `teacher_admin.sql`, `class_admin.sql` | Cloud `vvholtqyeyvvgcjyfsqq` **ĐÃ CHẠY** đủ 13 bảng + 4 script RPC quản trị (2 lớp, 2 ghi danh, 0 GV). `tests/admin_migration.psql` + `admin_functions.psql` đạt trên Docker PG 16 QA. Chưa xuất snapshot JSON mới sau 27/12; còn cảnh báo Security Advisor. |
| **`FaceID-Backend/`** | FastAPI (`:8000`) + `teacher_auth.py` (`TeacherDep`/`AdminDep`/`StudentDep`) + `db.py` (`DB_SSLMODE`) + `ai_service/insightface_run.py` (`:8001`), đủ **14/14 route đã khóa xác thực** | **14/15 unit tests Backend đạt, 1 skipped** (`test_teacher_auth` 2+1 skip, `test_attendance_edge_cases` 3, `test_backend_auth_and_locks` 9). Đã khóa toàn bộ 4 API hồ sơ/khuôn mặt + ghi `NhatKyQuanTri` + chặn mở lại ca đã chốt. Chưa test e2e với AI Core + Postgres thật. |
| **`FaceID-Client/`** | PyQt6 (`ManHinhVaiTro`, `ManHinhBatDauCa`, `ManHinhDiemDanhLive` với `ApiTaskWorker`/`GuiMaWorker`/DroidCam + 3 trạng thái quét, `ManHinhTongKet`, xuất CSV); `mock_api_client.py` (đủ hợp đồng 2 lượt); `local_attendance_core.py` | **17/17 unit tests Client & Mock đạt** (`local_attendance_core` 6, `gui_ma` 2, `ClientExportError` 1, `test_client_ui_and_mock` 8) + smoke `--mock` đạt. Chưa chạy e2e đăng nhập thật Cloud + DroidCam → AI Core → Backend. |
| **`FaceID-Administration/`** *(trong monorepo)* | Vanilla JS + Vite 8 + Supabase JS: Login/Reset pass, Sổ điểm danh, **Lớp học**, **Sinh viên** (đa lớp + GV chỉ xem), **Giảng viên** (`dev_admin`), `smoke.js`, `qa-auth.js` | Bản tĩnh live tại `https://faceid-admin.vercel.app/` (HTTP 200); build, smoke 1366/375 và `qa-auth.js` (2 GV) đạt. Chưa thử email khôi phục thật trên Vercel (`Redirect URLs`). Máy local chưa cài `node_modules/` & `.env.local`. |

---

## 4. Việc Cần Làm Tiếp Theo (Theo Thứ Tự Ưu Tiên)

1. **Web Admin Pha 1 — Các mục còn lại (theo checklist 27/12 trong `nhật ký dự án.txt`):**
   - **Mục 3 (ưu tiên kế tiếp của Đức):** Tab **Ca học** (tạo/xóa/hiển thị `phong_hoc`, `hinh_thuc`, `loai_ca`, `DotDiemDanh`) — cần chủ dự án chốt quy tắc tạo/dời ca quá khứ & trùng giờ một phần.
   - **Mục 5, 6 (phần còn lại), 7, 8, 9:** Công tắc `CauHinhQuyenGiangVien`, quản lý tài khoản `sinh_vien`/admin (`SinhVien.user_id`), xem `NhatKyQuanTri`, Dashboard + thống kê 3 góc nhìn & xuất CSV/Excel trên Web, cổng `sinh_vien`.
2. **Xác minh Auth Cloud & Kiểm thử toàn tuyến:**
   - Đối chiếu `Redirect URLs` trong Supabase Dashboard (`https://faceid-admin.vercel.app/` + localhost) và test luồng đặt lại mật khẩu thật bằng tài khoản QA được phép.
   - Kiểm thử e2e **PyQt → FastAPI → Supabase** và **DroidCam → AI Core → Backend** (cần tài khoản `giang_vien` + phân công lớp).
3. **Chuẩn bị AI Core Pha 2 & rà soát Cloud trước dữ liệu sinh trắc học thật:**
   - Rà cảnh báo Security Advisor trên Cloud `vvholtqyeyvvgcjyfsqq`. Đã bổ sung lọc độ nét/ánh sáng theo từng khuôn mặt và `tools/face_benchmark.py`. Cần hiệu chỉnh trên dữ liệu được phép, kiểm tra thực tế 1:N và đo chống giả mạo riêng theo `PROTOCOL.md` Mục 16.
   - Kiểm tra lại việc xóa `docs/Mẫu 5 - Thuyết minh đề tài NCKH SV.docx` ở commit `ddeadcf`.

---

## 5. Lưu Ý Đặc Biệt Về Môi Trường & Git

- **`FaceID-Administration/` thuộc thẳng monorepo**; nếu có thư mục tham chiếu cục bộ `FaceID-Administration-Old/` thì **tuyệt đối không `git add`/commit**.
- **Cloud Supabase `vvholtqyeyvvgcjyfsqq` mặc định CHỈ ĐỌC** — mọi thao tác ghi/tạo tài khoản/migration cloud cần phê duyệt rõ từng lần theo `PROTOCOL.md` Mục 11.
- Máy dev chạy **Windows PowerShell 5.1** (dùng `;`, dùng `npm.cmd`/`npx.cmd`), Python venv tại `.\.venv\Scripts\python.exe`.
- Luôn giữ `FERNET_KEY` cố định; không đưa secret/token/ảnh/vector vào log, Git hay tài liệu.
