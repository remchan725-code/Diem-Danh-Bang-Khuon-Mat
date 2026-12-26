# Đăng nhập giảng viên trên máy điểm danh

## Cấu hình

1. Cài `requirements.txt`. Trong môi trường của cả FastAPI và PyQt, đặt
   `SUPABASE_URL` bằng URL HTTPS của project và `SUPABASE_PUBLISHABLE_KEY`
   bằng khóa publishable của cùng project. Không dùng khóa service role.
2. Chỉ Backend cần `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`
   và `FERNET_KEY`. Kiểm tra DB và Auth thuộc cùng môi trường vì ID lớp là số
   và có thể trùng giữa các database. Backend cần quyền SQL trên bảng nghiệp vụ.
3. Quản trị viên tạo tài khoản email/mật khẩu trên Supabase Auth. Qua Admin API
   phía server, cập nhật **app_metadata** của đúng UUID, giữ các trường cũ.
   Ví dụ cho giảng viên phụ trách lớp có ID 12 và 18

   ```json
   {"vai_tro":"giang_vien","is_active":true,"lop_ids":[12,18]}
   ```

   Thay các số bằng ID thật trong LopHoc. Thu hồi lớp bằng cách bỏ ID hoặc
   khóa quyền giảng viên bằng `is_active=false`. Backend gọi Auth mỗi yêu cầu
   nên áp dụng thay đổi ở lần kiểm tra tiếp theo. Không dùng user_metadata.
   Phân công này chưa đồng bộ với PhanCongGiangVien trong schema quản trị 25/11.
4. Chạy Backend và PyQt với `APP_MOCK=false`. Client dùng `BACKEND_API_BASE_URL`
   mặc định http://127.0.0.1:8000, dùng HTTPS khi truy cập từ máy khác.
   Đăng nhập trước khi chọn lớp. Token chỉ ở RAM, tự làm mới trước khi hết hạn.
   Đóng ứng dụng sau buổi học hoặc khi đổi giảng viên.

## Kiểm tra quyền

Gửi `Authorization: Bearer <access_token>` tới `GET /api/v1/lop-hoc`.
Thiếu phiên trả 401, sai quyền trả 403, lỗi dịch vụ xác thực trả 503.
Tra cứu mã ngoài phạm vi trả 404. Khi mở lượt, Backend ghi UUID đã xác thực.
Phân quyền áp dụng cho tra cứu, lớp, ca, hai cách điểm danh, hàng chờ, chốt
và báo cáo. Các API quản lý hồ sơ và ảnh cần chính sách riêng trước khi công khai.

Chạy `python -m unittest discover -s tests -v`. Để chạy cả test hai lớp, dùng
PostgreSQL QA riêng ở 127.0.0.1 đã cài extension vector trong DB postgres,
đặt `FACEID_QA_PORT` và `FACEID_QA_PASSWORD` cho user postgres. Test tạo
schema ngẫu nhiên rồi dọn riêng schema đó. Auth và nhận diện được giả lập.
