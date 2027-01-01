# FaceID – Hệ thống điểm danh dùng chung

Cả ba vai trò dùng một địa chỉ, một trang đăng nhập và một bản build Vite.
Tên thư mục FaceID-Administration và tên dự án Vercel được giữ để tương thích.
Giao diện lấy vai trò đang hoạt động từ NguoiDungHeThong theo UUID Supabase Auth.
RLS và các RPC kiểm tra quyền ở cơ sở dữ liệu.

| Vai trò | Phạm vi | Thao tác |
| --- | --- | --- |
| dev_admin | Toàn hệ thống | Quản lý lớp, ca, sinh viên, giảng viên và sổ điểm danh theo quy tắc nghiệp vụ |
| giang_vien | Lớp được phân công | Xem danh sách, ca học và sổ. Dời ca hoặc điều chỉnh điểm danh khi được bật từng quyền |
| sinh_vien | Hồ sơ cá nhân và lớp đã ghi danh | Xem lịch, hai lượt và thống kê bản ghi cá nhân theo lớp |

Sinh viên cần SinhVien.user_id trùng UUID đăng nhập. Thiếu liên kết thì ứng dụng
dừng trước khi tải lịch. Không tự liên kết theo email hay mã sinh viên.
Trong QA, kiểm tra thêm sinh viên cùng lớp và thử gọi RPC sửa trực tiếp.

## Chạy cục bộ

Trong FaceID-Administration, chạy `npm ci`, sau đó `npm run dev`. Mở URL Vite in ra.
Dùng `npm run build` để đóng gói và `npm test` để thử giao diện mẫu trên Edge.

Khi thiếu cả hai biến cấu hình, chỉ máy chủ phát triển dùng dữ liệu giả lưu trong bộ nhớ. Bản production báo thiếu cấu hình.
Thử sửa điểm danh ở CNTT 01, dời ca ở CNTT 03. Tải lại trang để đặt lại.
Số liệu đếm bản ghi đã có trong lịch sử. Sinh viên chưa có bản ghi không được tính vắng tự động.

## Kết nối môi trường QA

Dùng môi trường có schema quản trị, RLS và RPC theo ../docs/phan_quyen_giang_vien.md.
Tài khoản Auth cần có dòng nguoidunghethong đang hoạt động với vai trò dev_admin
hoặc giang_vien hoặc sinh_vien. Giảng viên cần phân công và quyền tương ứng để sửa.
Tạo .env.local và khởi động lại Vite.

```
VITE_SUPABASE_URL=https://PROJECT.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=YOUR_PUBLISHABLE_KEY
```

Chỉ dùng khóa công khai. Mọi biến VITE_ đều có thể đọc từ trình duyệt.
Phiên đăng nhập mặc định được giữ trong tab khi tải lại trang. Chỉ chọn “Ghi nhớ đăng nhập trên máy cá nhân” trên thiết bị riêng để lưu phiên qua lần mở trình duyệt sau. Web xác minh lại người dùng và quyền khi mở trang. Đăng xuất sau khi sử dụng máy chung. Kiểm tra phân quyền bằng tài khoản QA
trước khi dùng dữ liệu thật. Chế độ mẫu không kiểm thử RLS, JWT hoặc nhật ký SQL.

## Kiểm thử đăng nhập cục bộ

Chạy `npm run test:auth` từ FaceID-Administration với Docker Desktop đang chạy và Edge đã cài.
Script tạo mạng riêng và ba container tạm (pgvector/pgvector:pg16, supabase/gotrue:v2.177.0,
postgrest/postgrest:v12.2.12). Các cổng Auth và REST chỉ mở trên 127.0.0.1.
Vite chuyển tiếp yêu cầu đến các dịch vụ này và bỏ qua .env. Hai tài khoản tạm
dùng email tự xác nhận. Hàm auth.uid() trong QA đọc sub từ JWT do PostgREST xác minh.

Giảng viên chỉ thấy QA1, sửa một bản ghi rồi mất nút sửa khi tắt quyền và tải lại.
Quản trị viên thấy cả hai lớp và dời giờ kết thúc của QA2.
Script đối chiếu dữ liệu và hai dòng nhật ký SQL, sau đó dừng các container.
Kiểm thử này không bao gồm gateway Supabase cloud hoặc gửi thư xác nhận.

## Kích hoạt tài khoản Cloud

Chạy `npm run dev -- --host 127.0.0.1 --port 3000 --strictPort` khi cổng 3000 đang trống.
Mở http://localhost:3000/ và liên kết trong email Supabase trên cùng máy.
Đặt mật khẩu ít nhất 12 ký tự. Nếu liên kết hết hạn, nhập email trên trang đăng nhập
và chọn “Gửi liên kết đặt mật khẩu”. Không chia sẻ URL chứa token.
Địa chỉ chuyển hướng cần được Supabase Auth cho phép. Tài khoản phải có quyền
trong nguoidunghethong để xem sổ điểm danh. Không đưa .env.local vào Git.

## Quản lý sinh viên

Đăng nhập bằng dev_admin và chọn Sinh viên. Nếu chưa có lớp, dùng Thêm lớp.
Nhập mã sinh viên duy nhất, họ tên, lớp chính và khóa (tùy chọn). Tìm kiếm hỗ trợ
tên không dấu. Bộ lọc lớp tính cả lớp chính và lớp học phần. Cột khuôn mặt chỉ hiển thị trạng thái có
dữ liệu vector, không xác nhận chất lượng mẫu hay khả năng chống giả mạo.

Mã sinh viên được giữ cố định. Đổi lớp chính vẫn giữ liên kết lớp học phần cũ,
nên giảng viên phụ trách lớp cũ có thể còn quyền xem sinh viên. Chỉ xóa được
hồ sơ chưa có tài khoản, vector, yêu cầu đăng ký, lớp bổ sung, điểm danh,
hàng chờ hay nhật ký xác thực. Sau khi xác nhận, thao tác xóa là vĩnh viễn.

Migration tổng migration_admin_from_8.psql đã nạp student_admin.sql.
Với hệ thống đã có 13 bảng quản trị theo migration cũ, chạy riêng student_admin.sql.
Dùng npm run test:auth để thử với dữ liệu tạm. Danh sách mẫu trong chế độ demo
độc lập với sổ điểm danh mẫu.

## Lớp học và ghi danh

Tab Lớp học hiển thị số sinh viên ghi danh, số ca và giảng viên đang hoạt động.
Quản trị viên có thể tạo lớp, đổi tên (tối đa 25 ký tự) và xóa sau khi xác nhận.
Lớp có sinh viên, ghi danh, ca học hoặc phân công không thể xóa.

Trong Sinh viên, chọn Lớp học trên dòng cần sửa để ghi danh hoặc hủy lớp phụ.
Lớp chính được bảo vệ. Hủy ghi danh giữ lịch sử điểm danh và có thể thay đổi
quyền xem hồ sơ của giảng viên. Giảng viên chỉ đọc các lớp được phân công và
sinh viên thuộc các lớp đó. Lớp ngoài phạm vi phụ trách không hiện trong danh sách.

Hệ thống đã có migration giảng viên cần nạp FaceID-Database/class_admin.sql
trước khi cập nhật Web Admin. Migration tổng đã bao gồm tệp này.

## Ca học

Trên cơ sở dữ liệu đã có các chức năng quản trị lớp, áp dụng
`FaceID-Database/session_admin.sql` trong một giao dịch **trước** khi cập nhật Web Admin.
Với cơ sở dữ liệu mới, `migration_admin_from_8.psql` đã nạp tệp này.
Giữ schema `faceid_private` ngoài danh sách schema Data API. Không cần đưa khóa
dịch vụ vào trình duyệt. Nếu triển khai lại bản cũ, không tự gỡ các kiểm tra lịch.

- Tab Ca học cho phép lọc lớp và ngày, xem trạng thái hai đợt, giờ mở và đóng, mở sổ theo ca.
- Quản trị viên tạo, dời hoặc xóa ca tương lai. Cần lý do khi dời hoặc xóa.
  Ca đã bắt đầu theo giờ Việt Nam chỉ được xem. Ca có đợt điểm danh, lịch sử
  hoặc nhật ký xác thực cũng bị khóa. Giảng viên chỉ dời ca được phân công
  khi bật quyền. Việc điều chỉnh trạng thái điểm danh có quy tắc riêng.
- Giờ kết thúc phải sau giờ bắt đầu trong cùng ngày. Được phép xếp nối tiếp.
  Chặn giao nhau nếu chung lớp, chung giảng viên được phân công hoặc trùng tên
  phòng của hai ca tại lớp (bỏ khoảng trắng hai đầu và không phân biệt hoa thường).
  Phòng trống chưa được xếp. Giờ kết thúc bị thiếu ở dữ liệu cũ được tính tới cuối ngày.
- PostgreSQL kiểm tra cả khi thêm phân công. Các ca cũ không bị sửa tự động.
  Bản demo không có dữ liệu phân công thật. Kiểm tra quy tắc giảng viên bằng
  `tests/admin_migration.psql` trên cơ sở dữ liệu tạm và `npm run test:auth`.

## Vercel production

Địa chỉ triển khai hiện có là https://faceid-admin.vercel.app/ trong dự án faceid-admin,
nhóm to-doi-vibe-code. Đây là bản tĩnh từ dist, không tự đồng bộ Git.
Build lại bằng npm run build sau khi kiểm tra cấu hình .env.local.
Chỉ triển khai nội dung dist. Không đặt tệp môi trường hoặc khóa riêng trong dist.
Khi dùng liên kết đặt mật khẩu, thêm https://faceid-admin.vercel.app/ vào
Supabase Auth → URL Configuration → Redirect URLs. Giữ URL localhost nếu còn dùng.

## Quyền chung của giảng viên

Quản trị viên mở **Giảng viên → Quyền chung** để bật riêng quyền dời ca và
điều chỉnh điểm danh. Hai quyền mặc định tắt và chỉ có hiệu lực trong lớp được phân công.
Tải lại sổ để cập nhật nút thao tác. Máy chủ kiểm tra quyền mỗi lần ghi.
Nếu có người lưu trước, đóng và mở lại hộp thoại để xem cấu hình mới.

Với cơ sở dữ liệu đã có phần Ca học, chạy `FaceID-Database/teacher_permissions.sql`
trong một giao dịch trước khi triển khai web. Migration tổng đã bao gồm tệp này.
RPC ghi hành động `CAP_NHAT_QUYEN_GV` kèm cấu hình trước và sau khi thay đổi.

## Quản lý tài khoản và liên kết sinh viên

Chạy `FaceID-Database/account_admin.sql` trong giao dịch sau `session_admin.sql` trên nền quản trị đã có. Migration tổng đã bao gồm tệp này. Trước khi triển khai, kiểm tra chính sách đăng ký công khai, quyền RLS và cấu hình email mời trên môi trường đích.

1. Quản trị viên kiểm tra hồ sơ trong tab Sinh viên, đối chiếu mã sinh viên và email với danh sách đã xác minh.
2. Với người chưa có Auth, mời qua Supabase Authentication → Users và chờ xác nhận email. Với người đã có Auth, dùng email xác nhận trong cùng dự án.
3. Mở Tài khoản → Liên kết sinh viên hoặc chọn ngay dòng sinh viên chưa có hồ sơ. Nhập email, chọn đúng mã sinh viên và xác nhận.
4. Kiểm tra mã trong danh sách, sau đó sinh viên đăng nhập web chung. Nếu đã liên kết nhầm, khóa tài khoản và rà nhật ký. Web chưa hỗ trợ chuyển liên kết.

Với cơ sở dữ liệu đã cài account_admin.sql và teacher_admin.sql, chạy FaceID-Database/link_auth_email.sql trong một giao dịch trước khi phát hành giao diện. Migration tổng đã bao gồm tệp này. Chỉ quản trị viên đang hoạt động có thể liên kết. Cả tab Giảng viên và tab Tài khoản dùng rpc_lien_ket_email để tìm đúng một tài khoản theo địa chỉ đầy đủ, bỏ qua chữ hoa thường. UUID được tra trong cùng giao dịch, trình duyệt không tải danh sách Auth.

Thao tác liên kết tạo vai trò sinh_vien nếu chưa có dòng hệ thống. Không đổi vai trò hiện hữu.
Khóa chỉ áp dụng trong ứng dụng, giữ nguyên tài khoản Auth và lịch sử. Sửa tên tài khoản không sửa họ tên trong hồ sơ sinh viên.

## Nhật ký quản trị

Mở **Nhật ký** để lọc theo lớp, hành động, email được phép xem, lý do hoặc **Thao tác của tôi**. Giờ hiển thị theo Việt Nam. Tên và email phản ánh tài khoản hiện tại. Mỗi trang có 20 bản ghi.

- Quản trị viên xem toàn bộ, giải trình hoặc đính chính bản ghi gốc.
- Giảng viên xem nghiệp vụ lớp, ghi danh, ca học và điểm danh thuộc lớp đang phụ trách. Chỉ hiển thị email và UUID người thao tác nếu là chính mình. Nhật ký tài khoản, phân quyền và sinh trắc học dành cho quản trị viên.
- Giảng viên có thể giải trình trong lớp phụ trách. Đính chính chỉ dành cho chính thao tác dời ca hoặc điều chỉnh điểm danh của mình khi quyền tương ứng đang bật. Sau thu hồi phân công, lịch sử thao tác cá nhân vẫn xem được nhưng không được ghi hoặc xuất cho lớp cũ.
- Sinh viên xem điểm danh cá nhân, không truy cập nhật ký.

Chọn **Xem**, chọn loại bổ sung, nhập tối đa 2.000 ký tự và lưu. Không nhập thông tin nhạy cảm vào giải trình lớp. Mỗi bổ sung là dòng mới tham chiếu ID gốc. Mở lại bản gốc để xem các bổ sung. Muốn thay đổi dữ liệu nghiệp vụ phải thao tác tại chức năng tương ứng.

**Xuất CSV** lấy toàn bộ kết quả theo bộ lọc trong phạm vi cho phép, không chỉ trang hiện tại. Với giảng viên, máy chủ chỉ xuất các lớp còn phân công.

Áp dụng `FaceID-Database/audit_scope.sql` trong giao dịch sau `admin_audit.sql` và các migration quản trị trước khi cập nhật web. Migration tổng đã bao gồm hai tệp. Giữ schema faceid_private ngoài API. Quyền đọc bảng gốc vẫn chỉ dành cho quản trị viên trên web.

### Nhật ký xác thực AI (Mục 14)

Trong tab **Nhật ký**, chuyển sang mục **Xác thực AI** để tra cứu bản ghi chỉ đọc từ `NhatKyXacThuc` (lọc theo lớp, ca học, kết quả, lý do từ chối, khoảng ngày theo giờ Việt Nam, từ khóa mã SV/tên/thiết bị/request ID, phân trang 20 dòng và xuất CSV).

- Quản trị viên xem toàn hệ thống; giảng viên chỉ xem các ca thuộc lớp đang phụ trách; sinh viên bị chặn.
- Không đọc hay hiển thị dữ liệu vector sinh trắc học hoặc ảnh thô. Khoảng cách cosine và điểm sống PAD chỉ hỗ trợ đối soát kỹ thuật, không dùng đơn lẻ để kết luận gian lận.
- Áp dụng `FaceID-Database/auth_logs.sql` trong một giao dịch sau `audit_scope.sql` trước khi phát hành giao diện (đã nạp vào `migration_admin_from_8.psql` và kiểm tra trong `check_web_contract.sql`).

## Mục 8 – Thống kê điểm danh

Chọn **Thống kê**, chọn lớp và khoảng ngày học (gồm cả hai đầu). Quản trị viên xem toàn hệ thống, giảng viên xem lớp được phân công. Cả hai có thể tìm theo tên hoặc mã sinh viên và nhóm theo lớp hoặc sinh viên. Sinh viên chỉ xem và xuất lịch sử cá nhân theo lớp.

Mỗi bản ghi của một sinh viên trong một ca được tính một lần theo trạng thái hiện tại. Tỷ lệ chuyên cần = (có mặt + đi trễ) / tổng bản ghi, làm tròn đến một chữ số thập phân theo phần trăm. Tổng cộng tính trực tiếp từ các bản ghi. Ca thiếu bản ghi không tính vắng. Không có dữ liệu thì hiển thị dấu gạch và khóa xuất.

CSV UTF-8 xuất chi tiết. Excel (.xlsx) có trang Tổng hợp và Chi tiết. Cả hai lấy toàn bộ kết quả đã lọc, kể cả các trang chưa xem. Khi xuất, web tải lại hồ sơ và dữ liệu theo RLS của phiên hiện tại. Nếu mất quyền xem lớp đã chọn, web hủy xuất. Tệp đã tải có thông tin sinh viên, cần giữ trong phạm vi người được phép.

Chạy npm ci rồi npm test và npm run test:auth (cần Edge và Docker). QA dùng dữ liệu tạm.

## Mục 9 – Tổng quan

Sau đăng nhập hoặc đặt mật khẩu, web mở Tổng quan. Chọn một ca để vào đúng sổ, hoặc chọn Ca học để xem đầy đủ lịch. Lịch trong ngày tính theo Asia/Ho_Chi_Minh. Nút Làm mới đọc lại dữ liệu và phạm vi tài khoản.

| Vai trò | Nội dung |
| --- | --- |
| Quản trị viên | Số hồ sơ sinh viên, số giảng viên đang hoạt động, số lớp, lịch hôm nay và chuyên cần toàn hệ thống |
| Giảng viên | Lớp phụ trách, lịch dạy, số sinh viên có bản ghi, tổng lượt vắng và tối đa 5 sinh viên vắng nhiều nhất trong các lớp được phân công |
| Sinh viên | Số lớp ghi danh, lịch học, lượt trễ, lượt vắng và nhắc kiểm tra lịch sử khi có lượt vắng của chính mình |

Chuyên cần dùng mọi bản ghi trong phạm vi được đọc, cùng công thức với Mục 8. Biểu đồ theo lớp hiển thị tối đa 6 lớp có nhiều bản ghi nhất. Bảng vắng chỉ hiện các trường hợp có lượt vắng. Đây là nhắc nhở, chưa áp dụng ngưỡng cảnh báo học vụ. Không hiển thị phần trăm khi chưa có bản ghi.

Dùng npm test để kiểm tra giao diện mẫu và npm run test:auth với Edge, Docker để kiểm tra các vai trò.

### Đo thời gian với 10.000 bản ghi

Trong FaceID-Administration, chạy `npm run test:load` với Edge và Docker Desktop. Bài thử dùng dịch vụ cục bộ tạm, tạo 100 sinh viên thử nghiệm ở 2 lớp, mỗi lớp có 100 ca được ghi điểm danh. Ngày ca ở tương lai để thỏa quy tắc tạo lịch. Bài thử chỉ kiểm tra thống kê toàn kỳ và xuất tệp.

Mỗi vai trò đăng nhập lần lượt. Quản trị viên thấy 10.000 bản ghi, giảng viên 5.000 và sinh viên 100. Bài thử đối chiếu Tổng quan và Thống kê với dữ liệu đã tạo (80% có mặt, 10% đi trễ, 10% vắng), mở trang thứ hai, kiểm tra phạm vi và tính duy nhất của từng cặp ngày và mã sinh viên trong CSV, đếm hàng chi tiết trong Excel.

Kết quả tính bằng mili giây. Thời gian mở Tổng quan gồm đăng nhập. Thời gian xuất gồm đọc lại dữ liệu theo quyền và tải tệp. Web đọc lịch sử theo từng nhóm 500 dòng, tiếp tục sau ID cuối và tổng hợp trong trình duyệt. Phép đo này chưa đánh giá nhiều người truy cập đồng thời hoặc độ trễ trên Cloud.

## Mục 10 – Yêu cầu đăng ký khuôn mặt

Tab Khuôn mặt xuất hiện sau khi đăng nhập qua Supabase. Chế độ demo không nhận ảnh.

- Sinh viên đã liên kết hồ sơ chọn 1–5 ảnh JPEG/PNG hoặc bấm Mở camera, Chụp ảnh rồi Tắt camera. Chọn lại tệp thay thế danh sách ảnh hiện tại. Chụp bằng camera bổ sung vào danh sách. Khi thay mẫu đang hoạt động, nhập lý do tối thiểu 5 ký tự. Chỉ gửi khi đã đồng ý. Trong lúc chờ duyệt, sinh viên có thể xem lịch sử và phản hồi.
- Giảng viên xem và xử lý yêu cầu của sinh viên thuộc lớp phụ trách. Quản trị viên xem toàn hệ thống. Tìm theo mã hoặc tên, lọc trạng thái và mở Xét duyệt. Kiểm tra ảnh và hồ sơ trước khi xác nhận. Độ tin cậy phát hiện mặt không xác nhận danh tính hay chống giả mạo. Khi từ chối, nhập lý do tối thiểu 5 ký tự.
- Web đọc v_yeu_cau_khuon_mat_an_toan theo quyền tài khoản. Chỉ tải ảnh khi người xét duyệt mở chi tiết. RPC rpc_duyet_yeu_cau_khuon_mat ghi nhật ký, xóa ảnh và vector tạm ở cả hai quyết định. Chỉ phê duyệt mới thay mẫu chính thức.

### Cấu hình và kiểm thử

Khi build trên Vercel, để trống VITE_FACE_API_URL để dùng FastAPI cùng tên miền ở `/api/v1/yeu-cau-khuon-mat`. Khi dùng Vite dev với backend riêng, đặt VITE_FACE_API_URL trong .env.local bằng địa chỉ gốc tin cậy, ví dụ http://127.0.0.1:8000. Không thêm đường dẫn /api. Web gửi mã truy cập Supabase và ảnh tới máy chủ này. Khởi động lại Vite hoặc build lại sau khi thay biến.

Trên FastAPI, thêm chính xác nguồn web vào CORS_ALLOWED_ORIGINS hoặc FRONTEND_ORIGIN. Backend cần cùng dự án Supabase với web, kết nối PostgreSQL, khóa mã hóa và AI Core. Không đặt khóa bí mật trong biến VITE_. Cần chạy phiên bản backend có kiểm tra lý do khi thay mẫu. Camera cần HTTPS hoặc localhost và người dùng cấp quyền.

Chạy npm run test:faces với Docker Desktop và Edge. Bài thử dùng GoTrue, PostgREST, PostgreSQL tạm, mô phỏng camera và điểm nhận ảnh FastAPI. Kiểm tra riêng API bằng tests/test_backend_auth_and_locks.py. Các thử nghiệm này chưa đo chất lượng nhận diện trên ảnh thật.

### Kiểm thử Mục 10 với AI Core thật trên máy

Cần Docker Desktop, Edge, môi trường Python .venv ở gốc dự án, các thư viện Backend và bộ mô hình InsightFace buffalo_l. Trong thư mục FaceID-Administration, đặt biến FACEID_QA_IMAGE trỏ tới một tệp JPEG đã được đồng ý sử dụng ở ngoài thư mục web. Chạy `npm run test:faces:ai`. Không đưa ảnh vào Git hoặc biến VITE_.

Bài thử dùng cùng một ảnh cho hai lần gửi. Edge gọi FastAPI và AI Core qua các cổng loopback ngẫu nhiên. Bộ thử chỉ chuyển yêu cầu kiểm tra phiên từ địa chỉ QA sang GoTrue tạm, giữ xác thực token. PostgreSQL dùng tmpfs trong Docker. Mỗi lượt tạo khóa Fernet riêng và dừng dịch vụ khi kết thúc. Không dùng khóa tạm này cho môi trường triển khai. Bài thử kiểm tra vector 512 chiều, mẫu mã hóa, ảnh đối chiếu, quyền duyệt, nhật ký và việc xóa dữ liệu tạm. Camera vẫn được mô phỏng. Đây không phải phép đo FAR hay kiểm thử chống giả mạo.

Không đặt URL loopback của bài thử trong cấu hình Vercel thông thường. Để kiểm tra Cloud chỉ đọc, không gửi hay xử lý yêu cầu trên Preview.

### API đăng ký cùng tên miền trên Vercel

**Mục 10.1 đang thử cục bộ.** Hướng dẫn Mục 10 bên dưới chỉ mô tả cấu hình nền. Bản mới yêu cầu chuyển đổi đồng bộ SQL, máy chủ điểm danh và API đăng ký theo [quy trình bảo mật và khôi phục](../docs/bao-mat-sinh-trac-hoc.md). Không phát hành riêng giao diện hoặc chạy lại `face_submit.sql` sau chuyển đổi.

Chỉ sử dụng buffalo_l cho nghiên cứu phi thương mại theo [điều kiện của InsightFace](https://github.com/deepinsight/insightface/blob/master/model_zoo/README.md). Máy chủ chạy hai mạng phát hiện và nhận dạng bằng ONNX Runtime CPU. Mỗi tiến trình mới phải tải bộ mô hình từ nguồn chính thức và xác minh hai mã SHA-256. Lần gửi đầu có thể chậm. Trình duyệt thu nhỏ tệp lớn để tổng dung lượng ảnh không vượt 4,1 MB. Ảnh tĩnh đăng ký vẫn cần người đối chiếu, không chứng minh người thật đang ở trước camera.

1. Áp dụng FaceID-Database/face_submit.sql sau các migration quản trị. Máy chủ dùng VITE_SUPABASE_URL, VITE_SUPABASE_PUBLISHABLE_KEY và phiên sinh viên. Không cần khóa service_role. Chỉ thiết lập FERNET_KEY và FACE_SUBMIT_SECRET trong biến máy chủ Production, không đặt tiền tố VITE_. Giữ khóa Fernet ổn định để đọc được dữ liệu cũ. Cấu hình một hàng face_private.gateway chứa SHA-256 dạng bytea của chuỗi FACE_SUBMIT_SECRET UTF-8. Không đưa giá trị bí mật vào SQL hoặc Git.
2. GET đường dẫn API cho biết cấu hình có đầy đủ hay không. POST cần phiên sinh viên đang hoạt động đã liên kết. Cơ sở dữ liệu kiểm tra lại chủ hồ sơ và xác thực máy chủ trước khi nhận mẫu. SQL lưu cả vector dùng để so sánh, bản mã hóa và ảnh xem trước trong hàng chờ. Khi xét duyệt, RPC hiện có xóa dữ liệu tạm và chỉ chuyển mẫu sang hồ sơ khi phê duyệt.
3. Kiểm tra Docker bằng npm run test:faces:serverless với FACEID_QA_IMAGE như trên. Chế độ kiểm thử suy luận trên Preview dùng FACE_PROBE_TOKEN riêng trong nhánh thử, chỉ trả số đo và không gọi Supabase. Không cấu hình token này cho Production.

### Kiểm thử Vercel Preview với HTTPS cục bộ

Chỉ dùng cho một bản Preview riêng đã kiểm tra mã nguồn, trên máy chạy bộ thử. Giữ nguyên các biến môi trường của dự án Vercel. Trong yêu cầu tạo deployment thử nghiệm, đặt riêng buildCommand như sau.

```sh
VITE_SUPABASE_URL=https://127.0.0.1:37418 VITE_FACE_API_URL=https://127.0.0.1:37418 VITE_SUPABASE_PUBLISHABLE_KEY=isolated-qa npm run build
```

Chờ READY. Trên máy thử, đặt FACEID_QA_PREVIEW bằng URL deployment cụ thể có quyền truy cập và FACEID_QA_IMAGE bằng đường dẫn JPEG được phép dùng, dưới 2 MB. Giữ URL có mã truy cập trong biến môi trường riêng, tránh đưa vào Git hay nhật ký. Chạy `npm run test:faces:preview` trong FaceID-Administration.

Edge tải giao diện từ Vercel. Các lệnh đăng nhập, đọc dữ liệu, gửi mẫu và duyệt chạy qua cổng HTTPS 37418 chỉ lắng nghe trên loopback. Chứng chỉ được tạo trong bộ nhớ cho mỗi lần chạy và chỉ được tin theo khóa công khai trong tiến trình Edge thử nghiệm. Bộ thử giới hạn nguồn web, dùng khóa ngẫu nhiên ở cổng và tài khoản tạm trong Docker. Không cài chứng chỉ vào hệ thống. Không dùng tài khoản Cloud trên bản này. Kết thúc bài thử sẽ đóng cổng và dừng dịch vụ. Triển khai lại Preview thông thường để trả địa chỉ nhánh về cấu hình ban đầu. Không promote bản thử lên production.
