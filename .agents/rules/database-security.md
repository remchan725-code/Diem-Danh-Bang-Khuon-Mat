---
trigger: glob
description: "Quy tắc bắt buộc về schema PostgreSQL/SQLite, bảo mật sinh trắc học, RLS, Views và RPC trên Supabase khi chỉnh sửa file SQL hoặc code truy vấn CSDL."
globs: "*.sql, *.psql, FaceID-Database/*, *supabase*, FaceID-Administration/data.js, FaceID-Administration/students.js"
---

# Quy Tắc Bảo Mật CSDL & Đồng Bộ Schema (PostgreSQL / Supabase / SQLite)

## 1. Bất Biến Về Dữ Liệu Sinh Trắc Học & Phân Quyền Supabase
- **Giữ 2 cột vector tách biệt:** `vector_tho VECTOR(512)` (truy vấn cosine `pgvector`) và `vector_khuon_mat BYTEA` (template mã hóa Fernet). Tuyệt đối không gộp thành 1 cột và không lưu ảnh khuôn mặt thô dài hạn.
- **Khóa tuyệt đối cột vector & xóa trực tiếp:** Mọi bảng chứa vector (`SinhVien`, `YeuCauDangKyKhuonMat`) chỉ `GRANT SELECT` các cột an toàn cho `authenticated`; cấm `GRANT ALL` hoặc lộ `vector_tho`, `vector_khuon_mat`, `vector_tho_tam`, `vector_khuon_mat_tam`; giữ `REVOKE DELETE ON SinhVien FROM authenticated` (xóa có điều kiện chỉ qua `rpc_quan_ly_sinh_vien`).
- **Truy vấn trình duyệt đi qua View an toàn:** Dùng `v_sinh_vien_an_toan` và `v_yeu_cau_khuon_mat_an_toan` (`WITH (security_invoker = true)`). Hàm `SECURITY DEFINER` mới ưu tiên `SET search_path = ''` và gọi đối tượng có schema tường minh (`public.*`).
- **Thao tác nhạy cảm đi qua RPC:** Điều chỉnh điểm danh (`rpc_dieu_chinh_diem_danh`), dời ca (`rpc_doi_ca_hoc`), quản lý SV/lớp (`rpc_quan_ly_sinh_vien`) và duyệt khuôn mặt (`rpc_duyet_yeu_cau_khuon_mat`) phải kiểm tra role, khóa dòng phù hợp (`FOR SHARE`/`FOR UPDATE`) và ghi vết vào `NhatKyQuanTri` (`REVOKE INSERT ON NhatKyQuanTri FROM authenticated`). Không mở policy `UPDATE`/`DELETE` đi vòng RPC.
- **Chống leo thang quyền & lỗi quyền Supabase:** Giữ `trg_prevent_role_escalation` trên `NguoiDungHeThong`; đồng bộ email qua RPC tường minh `sync_auth_user_email()`. **Không bao giờ** đặt trigger lên `auth.users`.
- **Tài khoản `anon`:** `REVOKE ALL` trên toàn bộ bảng, view và hàm nghiệp vụ; không trả PII cho khách chưa đăng nhập.
- **Nạp lại cache PostgREST:** Mọi migration thay đổi bảng/view/RPC trên Supabase cần kết thúc bằng `NOTIFY pgrst, 'reload schema';`.

## 2. Đặt Tên & Đồng Bộ Hai Hệ CSDL
- Giữ nguyên tên bảng/cột tiếng Việt chuẩn của dự án (`LopHoc`, `SinhVien`, `LopHoc_SinhVien`, `CaHoc`, `LichSuDiemDanh`, `DotDiemDanh`, `HangChoDiemDanh`, `YeuCauDangKyKhuonMat`, `NhatKyXacThuc`, `NguoiDungHeThong`, `PhanCongGiangVien`, `CauHinhQuyenGiangVien`, `NhatKyQuanTri`). Lưu ý PostgreSQL lưu chữ thường khi không bọc ngoặc kép.
- Khi sửa schema ảnh hưởng tới điểm danh cục bộ, kiểm tra tác động lên **cả PostgreSQL (`FaceID-Database/`) lẫn SQLite (`FaceID-Client/local_attendance_core.py`)** và nêu rõ nếu chỉ một bên bị ảnh hưởng.
- Mọi thay đổi schema lên CSDL đang có dữ liệu phải viết dạng **additive / idempotent migration**, thử trước trên PostgreSQL 16 + pgvector local cô lập (`tests/admin_migration.psql`).

## 3. Quy Tắc An Toàn Thực Thi (Theo `PROTOCOL.md` Mục 08 & 11)
- **Cloud Supabase mặc định CHỈ ĐỌC:** Không tự ý chạy migration, ghi dữ liệu, tạo tài khoản, đổi quyền, `DROP`, `TRUNCATE` hoặc `DELETE` trên Cloud khi chưa có phê duyệt rõ hành động và đúng project từ chủ dự án. Phê duyệt một lần không tự động áp dụng cho lần sau.
- Sau khi được duyệt và chạy migration trên Supabase Cloud, xác minh lại bảng/RLS/quyền và cập nhật snapshot schema mới bằng `FaceID-Database/inspect_supabase_schema.sql`.
