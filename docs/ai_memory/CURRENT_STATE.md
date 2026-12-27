# CURRENT_STATE — Trạng Thái Hiện Tại Dự Án (Hot Context Cho AI Agent)

> **Cập nhật lần cuối:** 2026-12-27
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

## 2. Mốc Vừa Hoàn Thành Gần Nhất (2026-12-26 → 2026-12-27)

1. **Supabase Cloud `vvholtqyeyvvgcjyfsqq` lên đủ 13 bảng + RLS + RPC:**
   - Triển khai `add_faceid_admin_from_eight_tables` (`migration_admin_from_8.psql` + `admin_functions.sql`) và `faceid_admin_student_management` (`student_admin.sql`): **13 bảng bật RLS, 32 policy, 2 view an toàn, 4 hàm quản trị + `rpc_quan_ly_sinh_vien`, thu hồi `DELETE` trực tiếp trên `SinhVien`**.
   - Tạo tài khoản `dev_admin` đầu tiên, đã xác thực email và đăng nhập thử; Cloud lúc 14:00 (27/12) có **1 lớp, 1 sinh viên, 0 giảng viên, 0 phân công** (không dùng làm dữ liệu thử QA).
2. **Xây mới hoàn toàn `FaceID-Administration/` trong monorepo (`222f6f0` → `ad3aa2e`):**
   - Bỏ repo con React/TS/Tailwind cũ; viết lại gọn (~400 dòng) bằng **Vanilla JS (ES Modules) + Vite `8.4.6` + `@supabase/supabase-js` `2.121.0` + `lucide` + Playwright**.
   - Đã hoàn thiện & triển khai bản tĩnh lên **`https://faceid-admin.vercel.app/`** (dự án `faceid-admin`, nhóm `to-doi-vibe-code`, chưa tự động theo Git; Edge kiểm tra HTTP 200 khớp byte với `dist`): Đăng nhập & đặt mật khẩu (`>=12` ký tự, phiên chỉ lưu RAM `persistSession: false`), đồng bộ email (`sync_auth_user_email`), **Sổ điểm danh** (`rpc_dieu_chinh_diem_danh`, `rpc_doi_ca_hoc`), tab **Sinh viên** cho `dev_admin` (`v_sinh_vien_an_toan`, `rpc_quan_ly_sinh_vien`, tạo lớp, tìm không dấu), kèm QA tự động (`smoke.js` 1366/375px + `qa-auth.js` Docker GoTrue/PostgREST/pgvector).
3. **Phân quyền Backend + nâng cấp PyQt Client & kiểm thử:**
   - `FaceID-Backend/teacher_auth.py`: xác thực Bearer token qua Supabase Auth + tra quyền `NguoiDungHeThong`/`PhanCongGiangVien` bảo vệ 10 API điểm danh/lớp/ca/báo cáo; thêm `GET /api/v1/lop-hoc/{lop_id}/chuyen-can`.
   - Sửa lỗi trùng hàng đợi nhánh camera (`FOR SHARE` + `ON CONFLICT ... DO NOTHING RETURNING id`); chốt quy tắc điểm danh 2 lượt (chỉ `1–1` = `co_mat`, còn lại = `vang`).
   - `FaceID-Client/`: tách `gui_ma()` sang `GuiMaWorker(QThread)`, hỗ trợ **DroidCam** qua Qt Multimedia, thêm màn chọn vai trò + đăng nhập/đăng xuất giảng viên và xuất CSV chuyên cần / tổng kết ca.
   - Đã kiểm chứng trên máy (27/12): `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` đạt **10/11 OK, 1 skipped** (`test_two_classes` cần Postgres QA local).

---

## 3. Bảng Trạng Thái Thực Tế Từng Module

| Module | Đã có trong mã nguồn | Trạng thái kiểm thử thực tế |
| :--- | :--- | :--- |
| **`FaceID-Database/`** | `schema_postgres.sql`, `migration_admin_from_8.psql`, `migration_2026_11_25_phase1_sync.sql`, `admin_functions.sql`, `student_admin.sql`, `inspect_supabase_schema.sql` | Cloud `vvholtqyeyvvgcjyfsqq` **ĐÃ CHẠY** đủ 13 bảng + `student_admin.sql` (1 lớp, 1 SV, 0 GV, 0 phân công). `tests/admin_migration.psql` + `admin_functions.psql` đạt trên Docker PG 16 QA. Chưa xuất snapshot JSON mới sau 27/12; còn cảnh báo Security Advisor cần rà. |
| **`FaceID-Backend/`** | FastAPI (`:8000`) + `teacher_auth.py` + `ai_service/insightface_run.py` (`:8001`), điểm danh `ma_sv` & camera, báo cáo chuyên cần, 4 API hồ sơ/khuôn mặt | `test_teacher_auth.py` unit pass (`test_two_classes` đạt trên PG QA local). **Phát hiện bug thật** ở nhánh camera gặp người lạ (`chk_ly_do_tu_choi` + 2 `except IntegrityError` trả 503); 4 API hồ sơ/khuôn mặt chưa có auth. |
| **`FaceID-Client/`** | PyQt6 (`ManHinhVaiTro`, `ManHinhBatDauCa`, `ManHinhDiemDanhLive` với `GuiMaWorker` + DroidCam, `ManHinhTongKet`, xuất CSV); `mock_api_client.py`; `local_attendance_core.py` | **8/8 unit tests đạt** (`test_local_attendance_core.py` 6/6 + `test_gui_ma.py` 2/2). Chưa chạy e2e đăng nhập thật Cloud + DroidCam → AI Core → Backend; `xuat_chuyen_can()` thiếu bắt `RuntimeError`. |
| **`FaceID-Administration/`** *(trong monorepo)* | Vanilla JS + Vite 8 + Supabase JS: Login/Reset pass, Sổ điểm danh, Tab Sinh viên (`dev_admin`), `smoke.js`, `qa-auth.js` | Đã deploy bản tĩnh `https://faceid-admin.vercel.app/` (HTTP 200); build, smoke 1366/375 và `qa-auth.js` đạt. Chưa test đăng nhập/đặt mật khẩu thật trên tên miền Vercel (cần kiểm tra `Redirect URLs`). Máy local hiện chưa cài `node_modules/` & `.env.local`. Còn thiếu các tab Pha 1–2 (xem checklist 27/12 trong `nhật ký dự án.txt`). |

---

## 4. Việc Cần Làm Tiếp Theo (Theo Thứ Tự Ưu Tiên)

1. **Sửa ngay các bug đã phát hiện ở Backend & Client (P0):**
   - Sửa `FaceID-Backend/main.py`: truyền `ly_do` cho `ghi_audit_log(..., "khong_du_giong", ...)` để không vi phạm `chk_ly_do_tu_choi`, xóa nhánh `except pg_errors.IntegrityError` trùng lặp, và thêm unit test case người lạ.
   - Sửa `FaceID-Client/main_window.py`: bắt thêm `RuntimeError` trong `xuat_chuyen_can()`.
2. **Hoàn thiện Web Admin mới (`FaceID-Administration/`) theo checklist 27/12 trong `nhật ký dự án.txt`:**
   - Pha 1: Quản lý `LopHoc` (sửa/xóa an toàn), đa lớp `LopHoc_SinhVien` + quyền xem SV cho GV, quản lý `CaHoc` (tạo/xóa + `phong_hoc`/`DotDiemDanh`), `PhanCongGiangVien`, công tắc `CauHinhQuyenGiangVien`, `NguoiDungHeThong`, `NhatKyQuanTri`, Dashboard + thống kê & xuất CSV/Excel, cổng `sinh_vien`.
   - Pha 2: Modal đăng ký mặt qua FastAPI + Runtime Backend URL (`dev_admin`), SV tự nộp mẫu chờ duyệt, màn duyệt `v_yeu_cau_khuon_mat_an_toan` (`rpc_duyet_yeu_cau_khuon_mat`), xem `NhatKyXacThuc`.
3. **Kiểm thử toàn tuyến Pha 1 & chuẩn bị Pha 2:**
   - Cài và chạy thử `FaceID-Administration` cục bộ (`npm.cmd ci`, `npm.cmd test`, `npm.cmd run test:auth`).
   - Tạo tài khoản `giang_vien` + phân công lớp (khi chủ dự án duyệt ghi Cloud) để test thật **PyQt → FastAPI → Supabase** và luồng **DroidCam → AI Core → Backend**.
   - Khóa xác thực 4 API hồ sơ/khuôn mặt ở Backend và rà soát cảnh báo Security Advisor trước khi nạp dữ liệu sinh trắc học thật.

---

## 5. Lưu Ý Đặc Biệt Về Môi Trường & Git

- **`FaceID-Administration/` nay thuộc thẳng monorepo**; thư mục `FaceID-Administration-Old/` (nếu tồn tại cục bộ trên máy Nam) chỉ là bản prototype cũ tham chiếu, **tuyệt đối không `git add`/commit**.
- **Cloud Supabase `vvholtqyeyvvgcjyfsqq` mặc định CHỈ ĐỌC** — mọi thao tác ghi dữ liệu, tạo tài khoản, đổi quyền hay migration cloud cần phê duyệt rõ từng lần theo `PROTOCOL.md` Mục 11.
- Máy phát triển chạy **Windows PowerShell 5.1** (dùng `;`, dùng `npm.cmd`/`npx.cmd` nếu chính sách chặn `.ps1`), Python venv tại `.\.venv\Scripts\python.exe`.
- Luôn giữ `FERNET_KEY` cố định; không đưa token/mật khẩu/vector/ảnh mặt vào log, Git hay tài liệu.
