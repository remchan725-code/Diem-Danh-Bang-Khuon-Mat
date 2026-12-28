# Đăng nhập giảng viên trên máy điểm danh

## Cấu hình

1. Cài `requirements.txt`. Trong môi trường của cả FastAPI và PyQt, đặt
   `SUPABASE_URL` bằng URL HTTPS của project và `SUPABASE_PUBLISHABLE_KEY`
   bằng khóa publishable của cùng project. Không dùng khóa service role.
2. Chỉ Backend cần `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`
   và `FERNET_KEY`. Kiểm tra DB và Auth thuộc cùng môi trường vì ID lớp là số
   và có thể trùng giữa các database. Backend cần quyền SQL trên bảng nghiệp vụ.
3. Chỉ đưa Backend mới vào sử dụng khi đã có hai bảng quản trị. Supabase
   Auth xác minh UUID. Tạo bản ghi NguoiDungHeThong cùng UUID, email, họ tên,
   vai_tro = 'giang_vien', is_active = true. Mỗi lớp cần một bản ghi
   PhanCongGiangVien với giang_vien_id bằng UUID đó và lop_id là ID lớp.
   Quản trị viên xóa phân công hoặc khóa tài khoản để thu hồi quyền.
   Backend đọc lại quyền mỗi yêu cầu và kiểm tra lại khi khóa ca.
   app_metadata và user_metadata không cấp quyền. Thiếu bảng trả 503.
   Tài khoản cũ cần được đối chiếu và cấp phân công trước khi chuyển phiên bản.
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

## Migration và kiểm thử local

Bản thử nghiệm `FaceID-Database/migration_admin_from_8.psql` dành cho nền
8 bảng có Supabase Auth. Dùng psql với tùy chọn -X -f vì có lệnh bao gồm file
SQL ngày 25/11. Script tạo bốn bảng nền rồi áp dụng migration cũ và các
policy bổ sung trong một giao dịch. Chỉ PostgreSQL thay đổi. SQLite không
quyết định quyền của giảng viên.

Chạy test từ thư mục gốc bằng psql đã kết nối đến container pgvector mới,
cô lập, có database trống tên faceid_admin_qa và chưa có vai trò Supabase.

```powershell
psql -X -h 127.0.0.1 -p 55439 -U postgres -d faceid_admin_qa -f tests/admin_migration.psql
```

Test tự tạo auth.users và auth.uid() giả lập, dựng nền 8 bảng từ schema local,
chạy migration hai lần và kiểm tra RLS. Chỉ dùng test này trong container
dùng một lần. Hủy container QA sau khi thử. Trước khi đưa lên cloud cần
kiểm tra schema, chính sách và các quyền cột hiện có, sao lưu và thử phục hồi.
Nếu có lỗi trong giao dịch, psql dừng và đóng kết nối để rollback.
Sau commit, phục hồi bằng bản sao đã kiểm chứng cùng phiên bản Backend tương ứng.

## Bốn hàm quản trị dựng lại cho local

Migration nạp `admin_functions.sql` trước COMMIT. Snapshot 25/11 chỉ lưu tên,
tham số và cờ SECURITY DEFINER. Kiểu trả về và hành vi sau đây là lựa chọn
cho bản tương thích, cần đối chiếu với SQL gốc và bên gọi Web Admin trước
khi phát hành. Không dùng script để ghi đè các hàm có sẵn trên project khác.

| Hàm | Hành vi đã chọn |
| --- | --- |
| `prevent_role_escalation()` | Trigger BEFORE UPDATE trên NguoiDungHeThong, giữ UUID cố định. Chỉ dev_admin đang hoạt động được đổi vai trò hoặc trạng thái của tài khoản khác. |
| `sync_auth_user_email()` | Gọi tường minh với phiên đăng nhập, sao chép email đã xác nhận của chính người gọi về hồ sơ đang hoạt động. Trả boolean cho biết có thay đổi. Không gắn trigger vào auth.users. |
| `rpc_doi_ca_hoc` | Đổi ngày và giờ, bắt buộc có giờ kết thúc sau giờ bắt đầu. Từ chối ca đã mở điểm danh hoặc có lịch sử. Trùng thời điểm bắt đầu cùng lớp bị ràng buộc UNIQUE chặn. Chưa kiểm tra mọi dạng giao nhau giữa hai khoảng giờ. |
| `rpc_dieu_chinh_diem_danh` | Chỉ sửa sau khi chốt hai lượt. Thiếu mốc chỉ cho phép vắng. Giữ mốc gốc và đặt is_synced=false khi thay đổi. |

Hai RPC trả JSONB gồm `id` và `changed`. Quản trị viên được thao tác trực tiếp
qua RPC. Giảng viên cần lớp được phân công và công tắc tương ứng đang bật.
Thay đổi phải có lý do và được ghi cùng giao dịch vào NhatKyQuanTri.
Gửi lại cùng giá trị trả changed=false và không tạo thêm nhật ký.

`tests/admin_migration.psql` tự nạp `tests/admin_functions.psql`. Phần kiểm thử
hàm chạy trong giao dịch được rollback. Môi trường này mô phỏng Auth bằng
SQL, chưa xác minh được JWT thật hoặc cách Web Admin xử lý kết quả.

### Đối chiếu kết quả trên Web Admin (27/12/2026)

Kiểm tra lỗi RPC trước khi đọc data. Khi thành công, đối chiếu id với bản ghi
đã chọn và kiểm tra changed là boolean. Nếu sai kiểu hoặc sai id, tải lại
bản ghi để xác minh trước khi báo thành công.

| Thao tác QA | Lưu lần đầu | Gửi lại cùng dữ liệu |
| --- | --- | --- |
| Dời ca 201 sang lịch mới | `{"id":201,"changed":true}` | `{"id":201,"changed":false}` |
| Sửa bản ghi điểm danh 101 thành trễ | `{"id":101,"changed":true}` | `{"id":101,"changed":false}` |
| Đồng bộ email đã xác nhận có thay đổi | `true` | `false` |

ID trên là dữ liệu QA. Với changed=false, hiển thị “Dữ liệu không thay đổi”.
Đồng bộ email trả false khi không cập nhật dòng nào, kể cả email chưa xác nhận.
Khi gặp 42501, báo thiếu quyền. Với 22023, kiểm tra dữ liệu và trạng thái ca.
Với 23505 khi dời ca, yêu cầu chọn lịch khác. Các mã này là SQLSTATE.

Sau khi nạp `session_admin.sql`, giảng viên được phân công và có quyền dời ca
chỉ có thể chuyển từ một ca chưa bắt đầu sang một thời điểm tương lai (giờ Việt Nam).
Ca có đợt điểm danh, lịch sử hoặc nhật ký xác thực bị khóa. Chỉ dev_admin được tạo
và xóa qua `rpc_quan_ly_ca_hoc`. Hai ca được nối tiếp. Ca giao nhau bị chặn nếu
cùng lớp, chung giảng viên được phân công hoặc dùng cùng phòng trực tiếp.
Khi phân công thêm giảng viên, hệ thống cũng kiểm tra các ca chưa kết thúc.
SQLSTATE 23P01 báo trùng lịch, P4001 báo thời gian đã qua và P4002 báo có dữ liệu liên kết.

## Giảng viên và phân công

Với quyền dev_admin, chọn Giảng viên → Liên kết giảng viên. Dùng UUID của
tài khoản Supabase Auth đã xác nhận email, chưa có vai trò hoặc liên kết
sinh viên. Đối chiếu email hiển thị trước khi phân công. Nếu chưa có lớp,
dùng Sinh viên → Thêm lớp. Chọn Phân công trên dòng giảng viên và xác nhận
đúng tên lớp cùng ID. Thu hồi chỉ gỡ lớp được chọn.

Khóa đặt is_active=false trong hệ thống điểm danh, giữ các lớp đã giao.
Đây không phải lệnh khóa Supabase Auth. Dữ liệu đã tải có thể vẫn còn trên
màn hình, các truy vấn mới kiểm tra lại quyền. Mở khóa phục hồi những phân
công còn lại. RPC rpc_quan_ly_giang_vien kiểm tra vai trò quản trị và ghi
nhật ký trong cùng giao dịch. Không dùng lệnh ghi trực tiếp từ trình duyệt
vào nguoidunghethong hoặc phanconggiangvien.

Cài mới dùng migration_admin_from_8.psql. Hệ thống đã có các bảng quản trị
và hàm phân quyền có thể nạp teacher_admin.sql. npm run test:auth trong
FaceID-Administration chạy bằng Docker và Edge. Không cần gửi email thật.
