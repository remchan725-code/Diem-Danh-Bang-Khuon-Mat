# FaceID – Sổ điểm danh

Trong FaceID-Administration, chạy `npm ci`, sau đó `npm run dev`. Mở URL Vite in ra.
Dùng `npm run build` để đóng gói và `npm test` để thử giao diện mẫu trên Edge.

Khi thiếu cả hai biến cấu hình, trang dùng dữ liệu giả lưu trong bộ nhớ.
Thử sửa điểm danh ở CNTT 01, dời ca ở CNTT 03. Tải lại trang để đặt lại.
Số liệu đếm bản ghi đã có trong lịch sử. Sinh viên chưa có bản ghi không được tính vắng tự động.

## Kết nối môi trường QA

Dùng môi trường có schema quản trị, RLS và RPC theo ../docs/phan_quyen_giang_vien.md.
Tài khoản Auth cần có dòng nguoidunghethong đang hoạt động với vai trò dev_admin
hoặc giang_vien. Giảng viên cần phân công và quyền tương ứng để sửa.
Tạo .env.local và khởi động lại Vite.

```
VITE_SUPABASE_URL=https://PROJECT.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=YOUR_PUBLISHABLE_KEY
```

Chỉ dùng khóa công khai. Mọi biến VITE_ đều có thể đọc từ trình duyệt.
Phiên đăng nhập chỉ lưu trong bộ nhớ. Kiểm tra phân quyền bằng tài khoản QA
trước khi dùng dữ liệu thật. Chế độ mẫu không kiểm thử RLS, JWT hoặc nhật ký SQL.
