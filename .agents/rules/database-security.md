---
trigger: glob
description: "Quy tắc bắt buộc về schema PostgreSQL/SQLite, bảo mật sinh trắc học, RLS, Views và RPC trên Supabase khi chỉnh sửa file SQL hoặc code truy vấn CSDL."
globs: "*.sql, FaceID-Database/*, *supabase*, *sqlScripts*"
---

# Quy Tắc Bảo Mật CSDL & Đồng Bộ Schema (PostgreSQL / Supabase / SQLite)

## 1. Bất Biến Về Dữ Liệu Sinh Trắc Học & Phân Quyền Supabase
- **Giữ 2 cột vector tách biệt:** `vector_tho VECTOR(512)` (truy vấn cosine `pgvector`) và `vector_khuon_mat BYTEA` (template mã hóa Fernet). Tuyệt đối không gộp thành 1 cột và không lưu ảnh khuôn mặt thô dài hạn.
- **Khóa tuyệt đối cột vector ở mức cột:** Mọi bảng chứa vector (`SinhVien`, `YeuCauDangKyKhuonMat`) chỉ được `GRANT SELECT` các cột an toàn cho `authenticated`; cấm `GRANT ALL` hoặc lộ `vector_tho`, `vector_khuon_mat`, `vector_tho_tam`, `vector_khuon_mat_tam`.
- **Truy vấn trình duyệt đi qua View an toàn:** Dùng `v_sinh_vien_an_toan` và `v_yeu_cau_khuon_mat_an_toan` (`WITH (security_invoker = true)`) kết hợp hàm `SECURITY DEFINER SET search_path = public` để tránh lỗi `permission denied` khi kết hợp `REVOKE SELECT`.
- **Thao tác nhạy cảm đi qua RPC:** Điều chỉnh điểm danh (`rpc_dieu_chinh_diem_danh`), dời ca (`rpc_doi_ca_hoc`) và duyệt khuôn mặt (`rpc_duyet_yeu_cau_khuon_mat`) phải kiểm tra role, bắt buộc lý do, xóa ảnh tạm (nếu có) và ghi dấu vết vào `NhatKyQuanTri`. Không mở policy `UPDATE` cho phép đi vòng RPC.
- **Chống leo thang quyền & lỗi quyền Supabase:** Giữ `trg_prevent_role_escalation` trên `NguoiDungHeThong`. **Không bao giờ** đặt trigger lên `auth.users` (SQL Editor không có quyền owner trên `auth.users`, sẽ gây lỗi `42501`).
- **Tài khoản `anon` (`guest`):** `REVOKE ALL` trên toàn bộ bảng nghiệp vụ; không trả PII cho khách chưa đăng nhập.
- **Nạp lại cache PostgREST:** Mọi migration thay đổi bảng/view/RPC trên Supabase nên kết thúc bằng `NOTIFY pgrst, 'reload schema';`.

## 2. Đặt Tên & Đồng Bộ Hai Hệ CSDL
- Giữ nguyên tên bảng/cột tiếng Việt chuẩn của dự án (`LopHoc`, `SinhVien`, `LopHoc_SinhVien`, `CaHoc`, `LichSuDiemDanh`, `DotDiemDanh`, `HangChoDiemDanh`, `YeuCauDangKyKhuonMat`, `NhatKyXacThuc`). Lưu ý PostgreSQL lưu chữ thường khi không bọc ngoặc kép.
- Khi sửa schema có ảnh hưởng tới điểm danh cục bộ, kiểm tra tác động lên **cả PostgreSQL (`FaceID-Database/`) lẫn SQLite (`FaceID-Client/local_attendance_core.py`)** và nêu rõ nếu chỉ một bên bị ảnh hưởng.
- Mọi thay đổi schema thực thi lên CSDL đang có dữ liệu phải viết dạng **additive migration không mất dữ liệu** (`ADD COLUMN IF NOT EXISTS`, `CREATE TABLE IF NOT EXISTS`, backfill an toàn).

## 3. Quy Tắc An Toàn Thực Thi
- **Không tự ý chạy migration, `DROP`, `TRUNCATE`, hoặc `DELETE` diện rộng** trên database thật / Supabase production khi chưa có xác nhận rõ ràng của chủ dự án.
- Sau khi chủ dự án chạy migration trên Supabase, nhắc chạy lại `FaceID-Database/inspect_supabase_schema.sql` để cập nhật `FaceID-Database/schema_supabase_snapshot.json` làm mốc đối chiếu chuẩn.
