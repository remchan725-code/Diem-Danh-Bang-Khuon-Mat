# CURRENT_STATE — Trạng Thái Hiện Tại Dự Án (Hot Context Cho AI Agent)

> **Cập nhật lần cuối:** 2026-12-27 (23:15)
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

## 2. Mốc Vừa Hoàn Thành Gần Nhất (2026-12-27)

1. **Web Admin + Cloud — Quản lý Giảng viên, Lớp học & Ghi danh đa lớp (`ddeadcf`, `18a360e`, Đức):**
   - Triển khai `teacher_admin.sql` (`rpc_quan_ly_giang_vien`) và `class_admin.sql` (`rpc_danh_sach_lop`, `rpc_quan_ly_lop`) lên Supabase Cloud `vvholtqyeyvvgcjyfsqq`; thu hồi quyền ghi trực tiếp từ `authenticated` trên `nguoidunghethong`, `phanconggiangvien`, `lophoc`, `lophoc_sinhvien`. Cloud hiện có **2 lớp, 2 lượt ghi danh, 0 giảng viên** (không dùng làm dữ liệu QA).
   - `FaceID-Administration/` bổ sung tab **Giảng viên** (`teachers.js`, chỉ `dev_admin`: tìm không dấu, liên kết UUID Auth đã xác nhận email, sửa tên, khóa/mở khóa, phân công/thu hồi lớp), tab **Lớp học** (`classroom.js`: đếm SV/ca/GV, admin thêm/đổi tên/xóa lớp trống có FK bảo vệ) và nâng cấp tab **Sinh viên** (`students.js`: lọc mọi lớp học phần, ghi danh thêm/hủy lớp phụ, mở chỉ xem cho `giang_vien`).
   - Đã deploy bản tĩnh mới lên **`https://faceid-admin.vercel.app/`** (HTTP 200 khớp byte với `dist`), đạt `tests/admin_migration.psql`, `npm.cmd run test:auth` (Docker QA 2 giảng viên), `npm.cmd test` (1366/375px), `npm.cmd run build`.
2. **Sửa lỗi Backend & nâng cấp Desktop PyQt Client (`170fa82` → 23:15, Nam):**
   - `FaceID-Backend/main.py`: truyền `ly_do="khong_du_giong"` (kèm fallback trong `ghi_audit_log`) không còn vi phạm `chk_ly_do_tu_choi` khi gặp người lạ; xóa nhánh `except pg_errors.IntegrityError` trùng lặp trả nhầm 503.
   - `FaceID-Client/main_window.py`: thêm `ApiTaskWorker(QThread)` đưa toàn bộ thao tác mạng còn lại (`dang_nhap`, `tai_danh_sach_lop`, `doi_lop`, `mo_dot`, `xem_hang_cho`, `xac_nhan_dot`, `xuat_chuyen_can`, `ManHinhTongKet.vao_man_hinh`) ra khỏi luồng UI kèm chống stale response & hoãn đóng cửa sổ an toàn; chuẩn hóa phản hồi 3 trạng thái quét (`phan_loai_phan_hoi_quet`: thành công / không xác nhận được / ảnh mờ-lỗi) theo góp ý GVHD 19/11; cập nhật dòng text Web Admin cũ.
   - `FaceID-Client/mock_api_client.py`: bổ sung `gui_ma_sv`, `chuyen_can`, `da_chot`/`dau_gio`/`cuoi_gio` và chốt quy tắc `1–1` = `co_mat` (còn lại = `vang`), mở đủ 2 phương thức (`Mã sinh viên` & `Camera`) + xuất CSV khi demo `--mock`.
   - Kiểm thử (`tests/test_attendance_edge_cases.py`, `tests/test_client_ui_and_mock.py`): chạy `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` đạt **22/23 OK, 1 skipped** (`test_two_classes` cần Postgres QA local); smoke `--mock` đạt.

---

## 3. Bảng Trạng Thái Thực Tế Từng Module

| Module | Đã có trong mã nguồn | Trạng thái kiểm thử thực tế |
| :--- | :--- | :--- |
| **`FaceID-Database/`** | `schema_postgres.sql`, `migration_admin_from_8.psql`, `migration_2026_11_25_phase1_sync.sql`, `admin_functions.sql`, `student_admin.sql`, `teacher_admin.sql`, `class_admin.sql` | Cloud `vvholtqyeyvvgcjyfsqq` **ĐÃ CHẠY** đủ 13 bảng + 4 script RPC quản trị (2 lớp, 2 ghi danh, 0 GV). `tests/admin_migration.psql` + `admin_functions.psql` đạt trên Docker PG 16 QA. Chưa xuất snapshot JSON mới sau 27/12; còn cảnh báo Security Advisor. |
| **`FaceID-Backend/`** | FastAPI (`:8000`) + `teacher_auth.py` + `ai_service/insightface_run.py` (`:8001`), điểm danh `ma_sv` & camera, báo cáo chuyên cần, 4 API hồ sơ/khuôn mặt | **Đã sửa bug 503 người lạ** & xóa nhánh `IntegrityError` trùng (`test_attendance_edge_cases.py` + `test_teacher_auth.py` unit pass; `test_two_classes` cần PG QA local). 4 API hồ sơ/khuôn mặt vẫn chưa gắn auth. |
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
3. **Siết bảo mật trước Pha 2 & dữ liệu sinh trắc học thật:**
   - Khóa xác thực server-side cho 4 API hồ sơ/khuôn mặt trên FastAPI và rà cảnh báo Security Advisor trên Cloud.
   - Kiểm tra lại việc xóa `docs/Mẫu 5 - Thuyết minh đề tài NCKH SV.docx` ở commit `ddeadcf`.

---

## 5. Lưu Ý Đặc Biệt Về Môi Trường & Git

- **`FaceID-Administration/` thuộc thẳng monorepo**; nếu có thư mục tham chiếu cục bộ `FaceID-Administration-Old/` thì **tuyệt đối không `git add`/commit**.
- **Cloud Supabase `vvholtqyeyvvgcjyfsqq` mặc định CHỈ ĐỌC** — mọi thao tác ghi/tạo tài khoản/migration cloud cần phê duyệt rõ từng lần theo `PROTOCOL.md` Mục 11.
- Máy dev chạy **Windows PowerShell 5.1** (dùng `;`, dùng `npm.cmd`/`npx.cmd`), Python venv tại `.\.venv\Scripts\python.exe`.
- Luôn giữ `FERNET_KEY` cố định; không đưa secret/token/ảnh/vector vào log, Git hay tài liệu.
