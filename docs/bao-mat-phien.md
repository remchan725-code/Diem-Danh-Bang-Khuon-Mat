# Mục 11.9–11.13 – Bảo mật và vòng đời phiên

## Kiểm thử cục bộ

Trong FaceID-Administration, chạy `npm run test:security` và `npm run test:auth` với Docker và Edge. Mỗi lần chạy tạo mạng Docker, Postgres, GoTrue và PostgREST riêng rồi dọn khi kết thúc. Không dùng tài khoản Cloud. Từ Mục 11.10, test:security cần môi trường Python .venv của dự án và khởi động FastAPI nội bộ với GoTrue trong Docker.

## Thứ tự tích hợp trên môi trường thử riêng

1. Kiểm tra schema quản trị, quyền chủ sở hữu và khả năng đọc auth.sessions. Sau schema_postgres.sql và migration quản trị, chạy FaceID-Database/migration_teacher_sessions.sql rồi FaceID-Database/web_security.sql. Giữ schema faceid_security ngoài danh sách schema công khai của PostgREST.
2. Kiểm tra cấu hình db-pre-request hiện hành ở cả PostgREST và vai trò authenticator. Nếu có hàm kiểm tra sẵn, tích hợp lời gọi `PERFORM faceid_security.guard();` vào hàm đó và giữ các kiểm tra cũ. Với PostgREST độc lập chưa có hàm, đặt `PGRST_DB_PRE_REQUEST=faceid_security.guard` rồi khởi động lại. Với cấu hình theo vai trò chưa có hàm, dùng lệnh dưới và kiểm tra lại trên môi trường thử.
3. Xác nhận phiên hợp lệ gọi rpc_bao_mat thành công, người dùng ẩn danh không được gọi, phiên bị thu hồi nhận 403 cả khi đọc bảng trực tiếp và sau làm mới token. Chỉ sau đó mới cập nhật web. RPC cố ý từ chối khi thiếu bước kiểm tra. Phát hành web trước SQL có thể khiến người dùng không tải được dữ liệu.
4. Nếu phải lùi phiên bản, giữ sổ phiên và hàm kiểm tra để tiếp tục chặn phiên đã thu hồi. Không xóa các dòng đã đóng khi token còn có thể làm mới. Kiểm tra lại tương thích ứng dụng cũ trước khi lùi.

```sql
ALTER ROLE authenticator SET pgrst.db_pre_request = 'faceid_security.guard';
NOTIFY pgrst, 'reload config';
```

## Cách hiểu kết quả

- Quản trị viên xem toàn hệ thống. Giảng viên và sinh viên xem tài khoản của mình. Dùng Đăng xuất để đóng phiên hiện tại. Mã hiển thị là phần đầu UUID của dòng sổ phiên, tách biệt với mã phiên Auth.
- Mở phiên là lần đầu ứng dụng ghi nhận sử dụng. Cảnh báo đánh dấu phiên mới nếu một phiên khác cùng tài khoản chưa đóng vừa hoạt động trong vòng 2 phút. Một máy có thể mở nhiều phiên. Hệ điều hành do ứng dụng báo. Không suy ra vị trí hay thiết bị vật lý. Không thu thập mật khẩu, token hoặc ảnh trong sổ phiên.
- Ba số tổng hợp tính theo phạm vi quyền. Tìm kiếm và phân trang chỉ áp dụng cho bảng. Làm mới để cập nhật bảng. Nhật ký lấy tên và vai trò hiện tại, không lưu ảnh chụp hồ sơ tại thời điểm xảy ra sự kiện.
- Web kiểm tra mỗi 15 giây, khi trở lại tab và khi có mạng. Nếu kiểm tra lỗi kết nối và lần thành công cuối cách ít nhất 60 giây, web gỡ nội dung khỏi màn hình, giữ phiên để thử xác minh lại. Khi thành công, web tải lại dữ liệu và trở về trang tổng quan. Thay đổi chưa lưu có thể mất. Nếu máy chủ báo phiên bị thu hồi, web xóa phiên cục bộ. Trình duyệt có thể trì hoãn bộ hẹn giờ.
- Thu hồi chặn các yêu cầu mới qua Data API có guard và FastAPI dùng chung sổ phiên. Không xóa tài khoản Auth hoặc dữ liệu đã tải. Storage, Realtime và các dịch vụ khác dùng quyền máy chủ nằm ngoài phạm vi này. Chốt thời gian lưu nhật ký với nhóm.

## Mục 11.10 – Xác minh xuyên suốt

FastAPI phải kết nối cùng dự án với Supabase Auth. Tài khoản kết nối máy chủ cần đọc được hai cột id, user_id của auth.sessions và có quyền đọc, thêm, cập nhật PhienGiangVien theo chính sách RLS. Không cấp các quyền này cho trình duyệt. Thiếu quyền hoặc thiếu bảng làm bước xác minh thất bại. Kiểm tra bằng đúng vai trò kết nối trước triển khai vì Docker QA dùng chủ sở hữu cơ sở dữ liệu.

FastAPI kiểm tra phiên sau khi xác minh danh tính và kiểm tra lại trước thao tác với hồ sơ. Khi đã khóa chia sẻ dòng phiên, giao dịch thu hồi phải đợi thao tác đó kết thúc. Phiên bị thu hồi trong lúc AI đang chạy sẽ bị chặn khi kiểm tra lại trước ghi. API khuôn mặt của Vercel chuyển tiếp mã người dùng qua PostgREST nên bắt buộc cấu hình guard. Không dựa vào việc giao diện tự đăng xuất để bảo vệ dữ liệu.

- Trong FaceID-Administration, chạy `npm run test:security` để thử mất mạng, thu hồi hai chiều, đổi token và đăng xuất trực tiếp tại Auth. Chạy `node qa-auth.js --faces --serverless --synthetic` để thử API Vercel trên máy với ảnh và kết quả AI giả.
- Từ gốc dự án, chạy `.\tests\qa_biometrics.ps1 -NetworkSync` với FACEID_QA_REAL_AI=0 để thử ứng dụng điểm danh qua hai tiến trình có mạng mô phỏng. Bài này dùng xác thực mô phỏng. Không dùng kết quả này để suy ra độ trễ trên Internet.

## Mục 11.11 – Đối soát và thời hạn lưu

Chạy lại migration_teacher_sessions.sql rồi web_security.sql trước khi cập nhật ứng dụng. Bản mới dùng cột system_reason và hàm faceid_security.reconcile(uuid). Nếu FastAPI dùng vai trò riêng, cấp cho vai trò máy chủ quyền USAGE trên schema faceid_security và EXECUTE hàm này. Giữ nguyên giới hạn quyền trên bảng. Không cấp quyền thực thi hàm đối soát trực tiếp cho người dùng web.

- Web đối soát phiên của chính tài khoản khi kiểm tra định kỳ và đối soát toàn hệ thống khi quản trị viên tải danh sách. Ứng dụng điểm danh đối soát khi giảng viên xem danh sách phiên. Không có tiến trình chạy nền khi mọi ứng dụng đều đóng. Chủ sở hữu DB có thể gọi `SELECT faceid_security.reconcile(NULL::uuid);` để đối soát toàn bộ. Dòng đang bị khóa sẽ được xét lại lần sau.
- Khi không còn cặp mã phiên và người dùng trong auth.sessions, hệ thống ghi auth_end tại thời điểm phát hiện. Đây không phải thời điểm đăng xuất chính xác. Cột ended_by dùng chính mã dòng để tương thích ràng buộc cũ, vì vậy luôn ưu tiên system_reason khi đọc nhật ký. Đã đóng thì không ghi đè lý do.
- Sau 24 giờ không có tín hiệu, phiên còn trong Auth được cảnh báo và có thể kết nối lại nếu quyền vẫn hợp lệ. Bộ lọc này dựa vào lần hoạt động cuối của ứng dụng, không khẳng định thiết bị bị mất hay tài khoản bị chiếm.
- Từ 90 ngày sau thời điểm đóng, mỗi phiên được tính một lần trong mục Nhật ký đến hạn của quản trị viên. Mốc này do máy chủ tính. Không tự xóa. Trước khi dọn cần kiểm tra phiên Auth còn khả năng làm mới và liên kết ended_by của các dòng khác. Giữ dấu thu hồi khi còn cần chặn truy cập.

## Mục 11.12 – Đối soát tự động

Lịch chạy độc lập với trình duyệt và ứng dụng điểm danh. Cơ sở dữ liệu và pg_cron cần hoạt động. Chỉ thử trong Docker tạm ở phiên này. Cài web_security.sql không tự bật lịch.

1. Trên môi trường thử riêng, áp dụng migration_teacher_sessions.sql và web_security.sql như trên. Kiểm tra pg_cron đã được bật trong đúng cơ sở dữ liệu.
2. Từ Mục 11.13, chủ sở hữu tin cậy của hàm maintain() cần đọc đầy đủ auth.sessions, kiểm tra và cập nhật sổ phiên, ghi báo cáo. Hàm dùng SECURITY DEFINER, đường tìm kiếm rỗng và không nhận tham số. Dùng FaceID-Database/security_maintenance_role.sql một lần để tạo vai trò chạy lịch riêng. Vai trò này chỉ cần quyền dùng schema cron và faceid_security, gọi hàm maintain() và đăng ký lịch. Không cấp quyền đọc hoặc sửa trực tiếp dữ liệu phiên. Không dùng tài khoản web làm chủ lịch.
3. Chạy `SELECT faceid_security.maintain();` và kiểm tra kết quả. `ok` là hoàn tất, `busy` là lượt khác đang chạy, `failed` là lỗi đã được ghi nhận. Khi thành công mới áp dụng FaceID-Database/security_schedule.sql với cùng vai trò để chạy mỗi 5 phút. Dùng cùng chủ sở hữu khi áp dụng lại.
4. Mở Bảo mật bằng tài khoản quản trị và bấm Làm mới. Báo cáo hiển thị lần thành công gần nhất. Nếu có lỗi, kiểm tra mã SQLSTATE và quyền của chủ lịch. Nếu chưa có báo cáo hoặc quá 15 phút chưa thành công, kiểm tra cron.job và cron.job_run_details. Trạng thái thành công của câu lệnh cron chưa đủ để khẳng định hàm trả về ok. Nếu mất cả quyền ghi báo cáo, chỉ có thể phát hiện qua lịch sử cron hoặc báo cáo quá hạn.
5. Dừng lịch bằng `SELECT cron.unschedule('faceid-security-maintenance');` với chủ lịch. Thao tác này giữ dữ liệu và cơ chế kiểm tra khi mở ứng dụng.

Mỗi lượt chỉ lưu kết quả tổng hợp gần nhất và mã lỗi của lần thử gần nhất. Dòng bị khóa được xét lại sau. Số liệu báo cáo chụp tại lúc chạy có thể khác danh sách hiện tại. Nhóm còn phiên Auth và nhóm có nhật ký khác tham chiếu có thể giao nhau, tổng cần giữ chỉ tính một lần. Không có thao tác xóa. Nhãn “Chưa thấy ràng buộc” chỉ phản ánh hai kiểm tra này.

Trong FaceID-Administration, chạy `npm run test:maintenance` để cài pg_cron trong PostgreSQL 16 Docker dùng một lần. Cần mạng để tải gói. Bài thử dùng bảng Auth giả trống, kiểm tra lịch 5 phút rồi đổi thành 2 giây trong Docker và hủy sau kiểm thử. Chạy `npm run test:security` để kiểm tra báo cáo qua GoTrue, PostgREST, FastAPI và Edge với tài khoản giả.

## Mục 11.13 – Kiểm thử độ tin cậy

Trong FaceID-Administration, chạy `npm run test:reliability`. Docker tạo một PostgreSQL tạm, cài pg_cron và dùng tiến trình nền của PostgreSQL. Không dùng mật khẩu Cloud, ảnh cá nhân hay dữ liệu sản xuất. Tài khoản faceid_maintenance không có mật khẩu, không được bỏ qua RLS. Chỉ áp dụng tệp tạo vai trò trên môi trường mới có quyền tạo vai trò. Nếu tên này đã tồn tại, kiểm tra quyền và chủ lịch hiện có trước khi thay đổi. Không tạo thêm lịch cùng tên dưới chủ khác.

Trong Docker, dùng `SET ROLE faceid_maintenance` trước khi nạp security_schedule.sql và `RESET ROLE` sau đó. Kiểm tra cron.job.username, lịch chạy và kết quả trong faceid_security.maintenance bằng tài khoản quản trị cơ sở dữ liệu. Đối với môi trường khác, xác minh cách pg_cron kết nối và quyền kế thừa từ PUBLIC trước khi cấp quyền. Không mặc định rằng cấu hình Docker dùng được trên Cloud.

Bài thử tạm dừng lịch, tạo phiên cần đối soát rồi bật lại trong lúc vai trò thiếu quyền gọi hàm. Sau khi xác nhận pg_cron báo lỗi, bài thử cấp lại quyền và kiểm tra phiên được xử lý tự động. Hai kết nối độc lập kiểm tra khóa giao dịch toàn tác vụ và khóa từng dòng. Xem [kết quả hai lượt thử với 200.000 phiên](benchmarks/bao-tri-phien.md).

Tham khảo [phiên Supabase Auth](https://supabase.com/docs/guides/auth/sessions) và [phạm vi kiểm tra Data API](https://supabase.com/docs/guides/api/securing-your-api).
