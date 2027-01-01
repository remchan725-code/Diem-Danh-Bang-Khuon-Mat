# Kiểm thử bảo trì phiên ngày 01/01/2027

Chạy `npm run test:reliability` trong FaceID-Administration. Mỗi lượt dùng một PostgreSQL 16 trên Docker tạm với dữ liệu trong tmpfs, pg_cron chạy ở chế độ tiến trình nền. Không có người dùng thật hoặc kết nối Cloud. Lịch dự kiến 5 phút được kiểm tra rồi rút xuống 2 giây trong bài thử.

## Dữ liệu và tiêu chí

- Tạo 200.000 dòng riêng cho bài tải sau các bài thử chức năng. Tạm tắt trigger đánh dấu đăng nhập đồng thời trong lúc nhập lịch sử, bật lại trước khi đo. Không đo tốc độ đăng nhập.
- 150.000 phiên đóng cách đây 100 ngày, 48.000 phiên đóng cách đây 5 ngày. Một phiên đến hạn vừa có bản ghi Auth vừa được phiên khác tham chiếu. Báo cáo phải tính đúng một phiên cần giữ.
- 2.000 phiên đang mở, trong đó 1.000 phiên còn trong bảng Auth giả. Lượt đầu phải đóng đúng 1.000 phiên mất Auth. Năm lượt sau không được đóng thêm, không xóa dòng nào.
- Đo bằng chênh lệch success_at và attempted_at trong PostgreSQL. Đơn vị mili giây, làm tròn hai chữ số. Không tính kết nối, nhập dữ liệu, ghi kết quả cuối và commit. Trung vị chỉ lấy từ năm lần lặp sau lần đầu.

| Bộ dữ liệu | Lần đầu | Lặp 1 | Lặp 2 | Lặp 3 | Lặp 4 | Lặp 5 | Trung vị lặp |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 1.275,17 | 811,06 | 799,74 | 804,64 | 812,42 | 771,86 | 804,64 |
| 2 | 925,88 | 783,17 | 1.093,17 | 1.075,00 | 851,79 | 826,22 | 851,79 |

Hai bộ đều đạt tiêu chí số lượng. Cả hai lần, khi một giao dịch giữ khóa tác vụ, lượt cạnh tranh trả về busy và không ghi đè báo cáo. Khi chỉ một dòng bị khóa, báo cáo ghi một phiên chờ rồi xử lý ở lần sau. Bộ thứ hai còn thử thu hồi quyền gọi hàm khi lịch đang bật. pg_cron ghi nhận lỗi, báo cáo trước vẫn nguyên vẹn, phiên chờ được xử lý sau khi cấp lại quyền.

Không suy rộng kết quả sang Cloud, ổ đĩa thật hoặc hệ thống đang tiếp nhận điểm danh đồng thời. Bài thử khóa dùng hai kết nối riêng, chạy trước bài tải.
