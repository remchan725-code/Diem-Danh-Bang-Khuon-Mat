# CURRENT_STATE — Trạng Thái Hiện Tại Dự Án (Hot Context Cho AI Agent)

> **Cập nhật lần cuối:** 2026-12-26  
> **Quy tắc file này:** File "RAM nóng" bắt buộc đọc đầu mỗi phiên. Luôn **ghi đè theo hiện trạng mới nhất** (không cộng dồn thành nhật ký dài), giữ **≤ 150 dòng**. Lịch sử chi tiết cho con người nằm ở `nhật ký dự án.txt`.

---

## 1. Mục Tiêu Giai Đoạn Hiện Tại (Sau Buổi Báo Cáo 19/11/2026)

Theo góp ý của giảng viên hướng dẫn ngày 19/11/2026 (chi tiết tại `docs/ke_hoach/sau_buoi_bao_cao_tien_do_2026_11_19.md`), dự án chia làm **2 pha độc lập**:

- **Pha 1 (ĐANG ƯU TIÊN):** Hoàn thiện và chạy thông suốt **Hệ thống điểm danh cốt lõi không phụ thuộc nhận dạng khuôn mặt** — dùng **nhập `ma_sv`** làm đầu vào, chạy đủ luồng nhiều lớp / nhiều ca học / phòng học / xác nhận giảng viên / sửa điểm danh có lý do + log / **thống kê & xuất CSV hoặc Excel** / cổng sinh viên tự kiểm tra. Demo trên 1 máy với 2–3 lớp mẫu.
- **Pha 2 (SAU PHA 1):** Gắn module **Nhận dạng khuôn mặt (`InsightFace buffalo_l`)** thay thế đúng bước nhập `ma_sv`, ưu tiên **nhận đúng người + từ chối người lạ + phản hồi ảnh mờ/lỗi** trước độ trễ, thu thập dữ liệu sinh viên Học viện (ảnh thẻ 3×4 / 4×6 hoặc 2–5 ảnh chụp trực tiếp, gắn nhãn đủ `ma_sv`, `ho_ten`, `lop`, `khoa`), rồi mới nghiên cứu Liveness Detection và đồng bộ Offline SQLite.

---

## 2. Mốc Vừa Hoàn Thành Gần Nhất (2026-11-25 → 2026-12-24)

1. **Pha 1 — Điểm danh bằng mã sinh viên (`a16e186`, 2026-12-24, `onlycode-code`):**
   - **Backend (`FaceID-Backend/main.py`):** Thêm `POST /api/v1/diem-danh/ma-sv` chạy độc lập khi AI Core tắt; dùng `FOR SHARE OF d` chống race đóng lượt, lọc SV qua `SinhVien.lop_id` + `LopHoc_SinhVien` (không phân biệt hoa/thường), và `ON CONFLICT ... DO NOTHING RETURNING id` trả đúng `da_co_trong_hang_cho`.
   - **Client (`FaceID-Client/api_client.py`, `main_window.py`):** Thêm `gui_ma_sv(...)`, dropdown chọn phương thức **`Mã sinh viên`** / **`Camera`** (ẩn `Mã sinh viên` khi `--mock`), ô nhập `QLineEdit` + nút `"Gửi mã điểm danh"` (hỗ trợ Enter).
   - **Database & Dọn dẹp:** Tạo migration tối thiểu `FaceID-Database/migration_attendance_by_code.sql` (chỉ thêm `sinhvien.khoa`, `cahoc.phong_hoc`, `lophoc_sinhvien`); xóa file lộ key cũ `openAi.py`.
   - **Đã test thực tế:** FastAPI `TestClient` nối **PostgreSQL local thật** (QA001/QA002: tra cứu ca, chặn lượt chưa mở/đã đóng, chặn SV khác lớp, nhập trùng giữ 1 dòng, chốt 2 lượt cập nhật `(dau_gio, cuoi_gio)` từ `(true, false)` → `(true, true)`). PyQt đã kiểm tra riêng với API giả lập. **Chưa chạy e2e PyQt → FastAPI → Supabase.**
2. **Đồng bộ Supabase đầy đủ + Web Admin 4 vai trò (2026-11-25 → 2026-11-26):**
   - Đã chạy `FaceID-Database/migration_2026_11_25_phase1_sync.sql` trên project Supabase chính và xác nhận qua `FaceID-Database/schema_supabase_snapshot.json` (`2026-11-25T12:47:27Z`): đủ 13 bảng (`rls_enabled: true`), 2 view an toàn, 14 hàm/RPC, 3 trigger, vá sạch 3 lỗ hổng quyền.
   - Web Admin (`FaceID-Administration/`): đã bổ sung role `sinh_vien` (`StudentPortalView.tsx`), duyệt khuôn mặt (`FaceApprovalsView.tsx`), quản lý đa lớp `LopHoc_SinhVien` (`StudentsView.tsx`); **22/22 unit tests, `npm run lint`, `npm run build` đã pass**.

---

## 3. Bảng Trạng Thái Thực Tế Từng Module

| Module | Đã có trong mã nguồn | Trạng thái kiểm thử thực tế |
| :--- | :--- | :--- |
| **`FaceID-Database/`** | `schema_postgres.sql`, `migration_2026_11_25_phase1_sync.sql`, `migration_attendance_by_code.sql`, `schema_supabase_snapshot.json`, `docker-compose.yml` (`5434`) | Project Supabase chính **ĐÃ ÁP DỤNG** bản 13 bảng (`2026-11-25`). `migration_attendance_by_code.sql` đã test trên QA PG local. **Cần chốt dùng chung 1 project Supabase** giữa 2 thành viên. |
| **`FaceID-Backend/`** | FastAPI (`:8000`) + `ai_service/insightface_run.py` (`:8001`), `POST /api/v1/diem-danh/ma-sv`, đăng ký 1–5 ảnh, yêu cầu duyệt mặt, tra cứu `ma_sv`, mở/xem/chốt đợt, CORS | **`/api/v1/diem-danh/ma-sv` + tra cứu + chốt 2 lượt ĐÃ TEST** bằng `TestClient` + PG local thật. Nhánh camera/AI Core và kết nối Supabase thật **CHƯA TEST TÍCH HỢP**; chưa có xác thực JWT (JWKS). |
| **`FaceID-Client/`** | PyQt6 chọn lớp/ca, chọn **`Mã sinh viên`** hoặc **`Camera`**, mở lượt, xem hàng chờ, xác nhận lượt, tổng kết; `mock_api_client.py` (`--mock`); `local_attendance_core.py` (SQLite độc lập) | **6/6 unit tests đạt** cho `local_attendance_core.py`; luồng nhập `ma_sv` trên PyQt đã test bằng API giả lập. **CHƯA chạy e2e** PyQt → FastAPI → Supabase hoặc camera thật. |
| **`FaceID-Administration/`** *(repo Git riêng)* | React 19 + TS + Vite 8 + Tailwind v4 + Supabase RLS (4 role: `dev_admin`, `giang_vien`, `sinh_vien`, `guest`), duyệt khuôn mặt, quản lý `LopHoc_SinhVien`, runtime Backend URL cho `dev_admin` | **22/22 unit tests, `npm run lint`, `npm run build` ĐÃ PASS** (25/11). Cần test chạy Live trên Supabase; **CHƯA CÓ** thống kê chuyên cần & xuất CSV/Excel; `SessionsView` chưa đồng bộ `phong_hoc`/`DotDiemDanh`. |

---

## 4. Việc Cần Làm Tiếp Theo (Theo Thứ Tự Ưu Tiên)

1. **Chốt chung 1 project Supabase thử nghiệm & chạy e2e Pha 1:** Thống nhất 2 thành viên cùng dùng project Supabase đã có đủ 13 bảng (`schema_supabase_snapshot.json`), chạy trọn luồng **PyQt → FastAPI → Supabase** (AI Core tắt) trên 2–3 lớp, nhiều ca (gồm cả case gửi mã đúng lúc đóng lượt).
2. **Hoàn thiện Pha 1 trên Web Admin:**
   - Đồng bộ hiển thị/tạo sửa `phong_hoc`, `hinh_thuc`, `loai_ca` và trạng thái mở/đóng `DotDiemDanh` trên `SessionsView`.
   - Làm chức năng **Thống kê chuyên cần** (theo buổi, theo sinh viên, theo lớp) và **xuất file CSV (UTF-8 BOM) / Excel (.xlsx)**.
   - Test chạy Live 4 vai trò (`dev_admin`, `giang_vien`, `sinh_vien`, `guest`) trên Supabase.
3. **Hoàn thiện nghiệp vụ, sửa lỗi biên & bảo mật API Backend:**
   - Chốt quy tắc `LichSuDiemDanh.trang_thai` (`co_mat` / `tre` / `vang`) khi chỉ có 1 trong 2 mốc `dau_gio`/`cuoi_gio`.
   - Áp dụng cách fix của `/api/v1/diem-danh/ma-sv` (`FOR SHARE OF d` + `ON CONFLICT ... RETURNING id`) sang nhánh camera `/api/v1/diem-danh`.
   - Thêm xác thực JWT Supabase (JWKS) + kiểm tra quyền giảng viên theo lớp trong `FaceID-Backend/main.py`; bọc `gui_ma()` trên PyQt vào `QThread` khi gọi qua mạng chậm.
4. **Trao đổi dọn file với đồng đội:** Xử lý `CODEX.md` (hiện chứa quy ước Java/Spring Boot/Maven từ repo khác) và file `.postman/` rỗng.
5. **Chuyển sang Pha 2:** Chạy thật AI Core + Backend + Camera, kiểm thử độ chính xác đúng người / chặn người lạ / lọc ảnh mờ, rồi mới nối Liveness Detection & Offline SQLite sync.

---

## 5. Lưu Ý Đặc Biệt Về Môi Trường & Git

- **`FaceID-Administration/` là một Git repository ĐỘC LẬP** nằm bên trong thư mục dự án chính (có `.git/` riêng và `FaceID-Administration/AI_CONTEXT_LOG.md`). Không tự ý `git add FaceID-Administration` vào repo gốc hay chạy `git commit`/`push` khi chưa được chủ dự án yêu cầu.
- Máy phát triển chạy **Windows (PowerShell)**, Python virtual env tại `.\.venv\Scripts\python.exe`.
- Luôn giữ `FERNET_KEY` và `LOCAL_FERNET_KEY` cố định (không để tự sinh lại khi restart).
