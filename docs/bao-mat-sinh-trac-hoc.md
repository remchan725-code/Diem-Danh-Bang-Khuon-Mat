# Mục 10.1 – Bảo vệ dữ liệu khuôn mặt

## Trạng thái và phạm vi

Bản thử cục bộ. Production Mục 10 còn dùng cả vector thô và bản mã. Không phát hành riêng web, API hoặc SQL của Mục 10.1. Cả ba cùng đổi giao thức.

- API chỉ gửi bản mã Fernet của 512 số float32 và ảnh đối chiếu đã mã hóa đến PostgreSQL. Ảnh JPEG thu nhỏ dùng AES-256-GCM, nonce ngẫu nhiên 12 byte. HKDF-SHA256 tách khóa ảnh từ khóa gốc. Dữ liệu xác thực gắn ảnh với mã hồ sơ nội bộ và giá trị băm bản mã vector. Cột cũ anh_xem_truoc_base64 chỉ còn chứa chuỗi v1: và Base64 của dữ liệu đã mã hóa.
- Khi xét duyệt, API kiểm tra phiên, quyền quản trị hoặc phân công giảng viên, hạn 14 ngày và tính toàn vẹn của mẫu. Ảnh giải mã trả về với Cache-Control private, no-store. Người duyệt vẫn có thể chụp màn hình. Nhật ký XEM_ANH_DOI_CHIEU ghi việc cấp dữ liệu cho máy chủ, không chứng minh người duyệt đã nhìn thấy ảnh.
- Chấp nhận hoặc từ chối đều dọn dữ liệu tạm. Sau 14 ngày, không thể mở hoặc duyệt yêu cầu. Tác vụ bảo trì mỗi 5 phút chuyển yêu cầu quá hạn thành tu_choi kèm lý do và xóa bản mã tạm. Đây là thời gian dự kiến nếu bộ lập lịch hoạt động. Trạng thái và lý do vẫn được lưu. Không xóa mẫu đã được duyệt trước đó.
- Sinh viên có thể tự thu hồi mẫu đang dùng và yêu cầu chờ trong cùng giao dịch. Nhật ký THU_HOI_MAU và lịch sử điểm danh vẫn còn. Thu hồi chỉ tác động đến cơ sở dữ liệu trực tuyến. Không tự xóa bản sao lưu, WAL hoặc bộ nhớ đệm trên thiết bị ngoại tuyến. Kiểm tra và vô hiệu hóa các bản sao này trước khi mở rộng thực nghiệm.
- Máy chủ điểm danh truy vấn các bản mã thuộc lớp của ca đã kiểm tra quyền, ghi DOI_CHIEU_MAU với số mẫu và so khớp cosine trong RAM, ngưỡng 0,4. Không có bộ nhớ đệm vector dùng lại giữa các yêu cầu. Python không bảo đảm xóa vật lý ngay mọi vùng nhớ. Không bật ghi nội dung yêu cầu, phản hồi, thông số SQL hoặc kết xuất bộ nhớ ở môi trường thật.

## Kiểm thử độc lập

Từ thư mục gốc, dùng PowerShell 7, Docker Desktop, môi trường .venv và Edge.

```powershell
pwsh -NoProfile -File tests/qa_biometrics.ps1
.venv/Scripts/python.exe -m unittest discover -s tests
Set-Location FaceID-Administration
node qa-auth.js --faces --serverless --synthetic
npm.cmd run test:faces
npm.cmd test
npm.cmd run build
```

Bài thử synthetic thay đầu ra AI bằng dữ liệu giả, giữ nguyên máy chủ mã hóa, xác thực, PostgREST, SQL và giao diện. Bài thử PostgreSQL dùng hàm giả cho cron.schedule vì ảnh Docker không chứa pg_cron. Hàm dọn dẹp thật được gọi trực tiếp. Trước khi phát hành phải thử bộ lập lịch thật ở staging.

## Chuyển đổi có kiểm soát

1. Xác nhận có quyền chuyển đổi, môi trường staging riêng và bản sao toàn bộ cơ sở dữ liệu trước thay đổi. Phục hồi thử bản sao vào môi trường cách ly. Dừng ghi trên mọi máy chủ liên quan trong cửa sổ bảo trì. Không gửi khóa qua chat hoặc ghi vào Git.
2. Dùng trình quản lý bí mật cấp FERNET_KEY trùng khóa đang dùng trên Vercel cho máy chủ đăng ký và điểm danh. FACE_SUBMIT_SECRET chỉ cấp cho API Vercel. FACE_BACKUP_KEY là một khóa Fernet độc lập chỉ cấp cho công cụ vận hành. Không dùng tiền tố VITE_ cho bất kỳ khóa bí mật nào. Khi đóng gói backend phải kèm FaceID-Administration/biometric_keys.py theo cấu trúc kho.
3. Đặt DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD, DB_SSLMODE. Dùng kết nối trực tiếp và verify-full với CA phù hợp khi truy cập từ xa. Công cụ dùng tài khoản bảo trì có quyền DDL. Xác minh nền schema Mục 10 gồm face_submit.sql và pg_cron hoạt động. Không chạy lại migration Mục 10 cũ trên schema đã chuyển đổi.
4. Chạy lệnh kiểm tra chỉ đọc. Đối chiếu số bản ghi với số mẫu chính thức cộng số yêu cầu chờ. Nếu sai khóa, thiếu bản mã, khác phiên bản hoặc dữ liệu thô và bản giải mã không trùng khớp, dừng chuyển đổi. Không tạo khóa ngẫu nhiên để thay khóa thất lạc.
5. Chỉ khi kiểm tra đạt, dùng migrate với tệp mới ngoài kho, trong thư mục chỉ người vận hành có quyền truy cập. Lệnh khóa hai bảng, ghi bản sao mã hóa, đọc lại kiểm tra, chuyển dữ liệu, kiểm tra ràng buộc và đăng ký lịch trong một giao dịch. Tệp chứa dữ liệu nhạy cảm và không thay thế bản sao toàn cơ sở dữ liệu. Giới hạn thời gian lưu và thu hồi quyền truy cập khi hết nhu cầu.
6. Sau chuyển đổi, chạy lại check, xác nhận hai cột thô đều NULL, theo dõi cron.job và cron.job_run_details. Kiểm thử cấp quyền, nộp, duyệt, điểm danh, hết hạn, thu hồi tại staging trước khi mở ghi thật.

```powershell
.venv/Scripts/python.exe tools/migrate_biometrics.py check
# Ví dụ cho staging sau khi hoàn tất các bước trên
.venv/Scripts/python.exe tools/migrate_biometrics.py migrate --backup D:/Protected/initial.enc --confirm-database "$env:DB_HOST/$env:DB_NAME"
```

## Đổi khóa và khôi phục

- Đổi khóa theo hai giai đoạn. Trước hết cho mọi máy chủ đọc được cả hai khóa bằng FERNET_PREVIOUS_KEYS (phân tách bởi dấu phẩy). Sau đó dùng khóa mới làm FERNET_KEY, khóa cũ làm FERNET_PREVIOUS_KEYS. Chạy check rồi rotate với cùng cú pháp như migrate và đường dẫn sao lưu mới. Kiểm tra lại chỉ bằng khóa mới trước khi gỡ khóa cũ khỏi các máy chủ. Bảo quản riêng khóa cần để khôi phục các bản sao chưa hết hạn.
- Nếu giao dịch lỗi, PostgreSQL hoàn tác. Dùng check xác minh lại, xem xét riêng tệp đã tạo. Không ghi đè tệp cũ.
- Nếu cần hoàn tác một lần đổi khóa, dừng ghi, cấu hình cả hai khóa. Dùng restore với tệp của lần rotate và tham số xác nhận cơ sở dữ liệu. Công cụ từ chối khi dữ liệu hiện tại đã khác, kể cả khi sinh viên đã thu hồi. Không dùng restore để đảo schema hoặc phục hồi vector thô.
- Nếu cần quay về Mục 10, phục hồi bản sao toàn bộ vào máy cách ly. Dùng verify-backup --backup D:/Protected/initial.enc với khóa cũ và khóa sao lưu để so sánh các bản ghi sinh trắc học với thời điểm chuyển đổi. Đối chiếu và áp dụng lại mọi yêu cầu thu hồi, thay đổi, hết hạn từ sau thời điểm sao lưu trước khi cân nhắc chuyển lưu lượng. Không tự động ghi đè production.

Tài liệu tham khảo gồm [Supabase Cron](https://supabase.com/docs/guides/cron/quickstart), [Fernet](https://cryptography.io/en/latest/fernet/) và [AES-GCM](https://cryptography.io/en/latest/hazmat/primitives/aead/).

## Mục 10.2 – Kiểm tra khả năng khôi phục trước chuyển đổi

**Đang dừng trước chuyển đổi.** Chỉ đã diễn tập trên dữ liệu giả. Vercel có FERNET_KEY loại Sensitive ở production. Chưa có bản sao khóa và chưa có mật khẩu PostgreSQL để chạy bản sao thật. Không đổi khóa, không xóa vector thô và không push main.

### Diễn tập trên Windows

Cần Docker Desktop cục bộ, PostgreSQL client 18 trong Program Files, môi trường Python của dự án có psycopg2, pgvector, cryptography, numpy, certifi, FastAPI, httpx. Từ thư mục gốc chạy

```powershell
docker pull pgvector/pgvector@sha256:5b07d56d9dff59b4dcfa6bb385f1870c9c4a2f30389bab4444e8d361e0739061
.venv/Scripts/python.exe tools/recovery_drill.py rehearse
```

Nguồn và đích là hai container PostgreSQL 17 riêng, dùng tmpfs và cổng ngẫu nhiên tại 127.0.0.1. Dữ liệu thử gồm một tài khoản Auth giả lập, một mẫu đã duyệt và một mẫu chờ. Tệp tạm được dọn sau khi chạy. Công cụ không có lựa chọn khôi phục lên Cloud.

### Khi được phép sao lưu thật

1. Dùng máy tin cậy, Docker cục bộ, thư mục riêng trên ổ đĩa mã hóa ngoài Git, không đồng bộ tự động. Chỉ dùng bản sao do nhóm tạo và tin cậy vì khôi phục có thể chạy mã SQL. Dự trù RAM cho toàn bộ bản sao và thư mục dữ liệu. Tạm dừng ghi trong cửa sổ bảo trì đã thống nhất để tránh lệch sequence. Lấy chứng chỉ gốc từ Supabase và xác nhận đích dự án trong Connect. Lệnh mẫu dưới đây chưa chạy trên Cloud.
2. Đặt mật khẩu sao lưu ngẫu nhiên riêng tối thiểu 20 ký tự, cất trong kho bí mật riêng để mở lại từ máy khác. Nhập mật khẩu qua terminal tương tác, không ghi vào lệnh. Không dùng lại mật khẩu DB hoặc khóa sinh trắc học.

```powershell
.venv/Scripts/python.exe tools/recovery_drill.py backup --file D:/Protected/db-01.enc --ca D:/Protected/supabase-ca.crt
.venv/Scripts/python.exe tools/recovery_drill.py restore --file D:/Protected/db-01.enc --prepare-pin
```

Trên Windows có thể chạy `.venv/Scripts/python.exe tools/backup_window.py`. Cửa sổ yêu cầu mật khẩu database và nhập hai lần mật khẩu riêng cho bản sao. Tệp có tên theo thời điểm mở cửa sổ, nằm tại `%LOCALAPPDATA%\FaceID\Backups`. Kiểm tra kết quả trong terminal. Có tệp chưa đủ để kết luận khôi phục thành công.

Máy này sử dụng Session pooler `aws-0-ap-northeast-1.pooler.supabase.com:5432` với TLS verify-full. Khi dùng dòng lệnh, thêm `--pool aws-0`. Nếu bỏ `--ca`, công cụ tải chứng chỉ công khai Supabase Root 2021 CA qua HTTPS và đối chiếu SHA-256 trước khi kết nối. Khi nhà cung cấp thay chứng chỉ, lấy CA trong Dashboard và truyền `--ca` sau khi kiểm tra. Không tắt xác minh TLS. Chỉ dùng `--check-key` nếu có khóa gốc. Nếu lỗi, giữ tệp để điều tra riêng, không ghi đè và không chuyển đổi.

3. pg_dump tạo bản sao logic của cơ sở dữ liệu theo cùng snapshot chỉ đọc với số liệu đối chiếu. Tệp gồm dữ liệu Auth và sinh trắc học, được mã hóa Fernet với khóa dẫn xuất từ mật khẩu qua scrypt và salt ngẫu nhiên. Không xuất tệp SQL rõ. Kiểm tra lại bằng restore từ bản sao cất riêng. Lệnh phục hồi thử giới hạn ở public, auth, face_private, faceid_private. Đối chiếu số dòng, giá trị hàng, cờ RLS, chính sách, hàm ngoài extension, ràng buộc và giá trị sequence. Chủ sở hữu được ánh xạ lại. Cần kiểm tra thêm quyền, trigger, view, dịch vụ Auth thật, role toàn cụm, extension, Vault, cấu hình và tệp Storage trước khi kết luận khôi phục đầy đủ. Docker giả lập chưa kiểm chứng các phụ thuộc riêng của Supabase. Không đưa bản sao lên dịch vụ công cộng.

### Phương án kiểm tra tại Vercel, chưa triển khai

- --prepare-pin chỉ in dấu băm của một yêu cầu cố định. Hàm challenge tạo lại nội dung trong RAM từ đúng bản sao đã đối chiếu. Nội dung gồm nonce từ bản sao, bản mã và dấu băm vector kèm nonce. Coi cả yêu cầu là dữ liệu nhạy cảm. Không ghi vào Git, log hay chat.
- Sau khi được phép, chuẩn bị bản thử riêng có bảo vệ truy cập trong đúng dự án, dùng biến production, không gán tên miền đang phục vụ. Preview hiện thiếu khóa. Chỉ đóng gói tools/fernet_probe.py thành api/check.py và các phụ thuộc FastAPI, cryptography, thay PIN trong bản thử bằng dấu băm vừa tạo. Không đóng gói dữ liệu hoặc khóa. Nếu không bảo đảm cách ly và kiểm soát truy cập thì dừng.
- Bước gửi chưa tự động hóa. Cần bổ sung trình gửi dùng challenge trong RAM, xác minh đúng URL triển khai được bảo vệ, không theo chuyển hướng, không ghi thân yêu cầu. Chỉ gửi sau khi được phép. POST /api/check trả 204 rỗng nếu tất cả mẫu khớp từng byte với bản tham chiếu, 404 nếu không đạt. Kiểm tra cả yêu cầu sai, sau đó gỡ bản thử và thu hồi quyền tạm. PIN không thay thế xác thực và không ngăn phát lại cùng yêu cầu.
- Dù bước này đạt, máy điểm danh vẫn cần khóa có thể khôi phục. Nếu mất bản gốc, lập kế hoạch riêng để mã hóa lại bằng khóa mới được sao lưu và kiểm chứng độc lập hoặc đăng ký lại. Không thay FERNET_KEY hiện tại cho tới khi đã có đường lui và được duyệt. Kiểm tra lại các yêu cầu thu hồi phát sinh sau sao lưu, cron 14 ngày và ba vai trò trước khi xin chuyển đổi.

Tham khảo [Vercel Secrets](https://vercel.com/docs/environment-variables/sensitive-environment-variables), [Supabase backup](https://supabase.com/docs/guides/platform/migrating-within-supabase/backup-restore), [pg_dump](https://www.postgresql.org/docs/17/app-pgdump.html), [pg_restore](https://www.postgresql.org/docs/17/app-pgrestore.html).
