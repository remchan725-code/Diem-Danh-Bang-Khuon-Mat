# Mục 11.14 – Tải hỗn hợp và phục hồi PostgreSQL

Ngày 02/01/2027. Chạy `npm run test:mixed` trong `FaceID-Administration`. Cần Docker Linux, Node.js và môi trường Python `.venv` ở gốc dự án có các thư viện kiểm thử FastAPI và Backend. Container tải pg_cron khi khởi tạo. Lệnh chỉ khởi động lại PostgreSQL của container vừa tạo, công bố cổng ngẫu nhiên trên loopback và dùng volume ẩn danh có vòng đời theo container.

## Thiết kế

- PostgreSQL 16, pgvector, fsync và synchronous_commit bật. Tạo 200.000 phiên giả, chạy bảo trì trước khi đo để đóng 1.000 phiên thiếu Auth. Đo chi phí đối soát định kỳ khi đã xử lý tồn.
- FastAPI TestClient trong cùng tiến trình với 8 kết nối dùng lại, 8 phiên của một giảng viên, 80 sinh viên. Giả lập xác thực token và đầu ra AI bằng vector ngẫu nhiên cố định cùng điểm chống giả mạo giả lập. Kiểm tra phiên, phân công, so khớp 1:N, ghi hàng chờ và chốt đầu giờ chạy qua mã ứng dụng và PostgreSQL.
- Một ca làm nóng, sau đó lần lượt chạy đối chứng, hỗn hợp, hỗn hợp, đối chứng. Mỗi ca gồm 10 đợt đồng thời, mỗi đợt 8 lượt quét. Mỗi ca phải có đúng 64 sinh viên được ghi nhận và 16 lượt bị chặn do điểm chống giả mạo. Kiểm tra danh sách trước và sau khi chốt.
- Tạm dừng lịch trong phần đo. Một kết nối riêng dưới vai trò faceid_maintenance gọi liên tục cùng hàm bảo trì trong hai ca hỗn hợp. Đếm giao nhau theo khoảng thời gian gọi từ Python. Đây là tải cao hơn lịch 5 phút thông thường. P50 và P95 tính trên thời gian gọi API của tất cả lượt quét, kể cả lượt bị chặn. Thông lượng lấy số lượt chia tổng thời gian các ca từ lần quét đầu đến lần cuối, gồm thời gian giữa các đợt, loại trừ mở và chốt ca.
- Ca thứ sáu giữ một lượt chờ, kích hoạt lại lịch 2 giây và dừng PostgreSQL bằng pg_ctl ở chế độ immediate khi giao dịch tạo lớp chưa hoàn tất. Giữ nguyên FastAPI. Sau khi PostgreSQL sẵn sàng, chỉ thử lại yêu cầu đọc danh sách lớp theo nhóm 8, cách nhau 100 ms, tối đa 10 nhóm. Mốc phục hồi tính từ lúc yêu cầu khởi động lại tới khi cả nhóm trả 200. Đây là thời gian quan sát của công cụ.

## Số đo cục bộ

| Lần | Chế độ | Số lượt | P50 (ms) | P95 (ms) | Lượt/giây |
|---|---|---:|---:|---:|---:|
| 1 | Đối chứng | 160 | 136,50 | 159,81 | 54,12 |
| 1 | Bảo trì liên tục | 160 | 143,74 | 160,41 | 52,38 |
| 2 | Đối chứng | 160 | 142,25 | 171,61 | 52,11 |
| 2 | Bảo trì liên tục | 160 | 146,12 | 165,74 | 51,25 |

Cả hai lần đều có 4 lượt bảo trì giao với tổng cộng 160/160 lần quét hỗn hợp mỗi lần chạy. Thông lượng giảm 3,22% và 1,65%. P95 thay đổi theo hai hướng (+0,60 ms và −5,87 ms). Hai lần chạy ngắn chưa đủ để kết luận về độ trễ dài hạn hoặc công suất triển khai thực tế. Phép đo không bao gồm mạng bên ngoài, camera, GoTrue hoặc suy luận AI.

## Phục hồi

| Lần | PostgreSQL sẵn sàng | Nhóm 8 đọc thành công | Số phản hồi 503 khi đọc |
|---|---:|---:|---:|
| 1 | 2,20 giây | 2,67 giây | 8 |
| 2 | 2,18 giây | 2,59 giây | 8 |

Lần đầu kiểm tra dữ liệu trước khi đọc API nên mốc 2,67 giây bao gồm cả bước kiểm tra. Lần hai đọc API trước. Cả hai lần đều đối chiếu nguyên trạng nội dung đợt, hàng chờ, lịch sử và nhật ký xác thực, kiểm tra số phiên, xác minh lớp chưa commit không tồn tại. Quét lại sinh viên đang chờ không tạo bản sao. Quét thêm một người rồi xác nhận thành công, chốt lặp trả 409. Lịch tự chạy lại.

Lần hai bổ sung kiểm tra 320 dòng lịch sử và 321 dòng hàng chờ trước sự cố, 322 dòng lịch sử sau chốt, cùng một phiên thiếu Auth bị khóa tới lúc dừng. Lịch đã đóng đúng phiên đó với lý do auth_end sau khởi động lại.

Đây là thử nghiệm dừng tiến trình giữa hai lượt quét trên cùng volume. Chưa thử hỏng ổ đĩa, mất máy, khôi phục từ bản sao lưu hay mất kết nối ngay trong lúc chốt. Mục tiếp theo nên kiểm chứng giả thuyết kết nối cũ trong pool gây 503 bằng cách theo dõi lúc mượn và thay kết nối. Tránh phát lại lệnh ghi khi chưa biết kết quả giao dịch.

## Mục 11.15 – Tự phục hồi kết nối (02/01/2027)

Từ mục này, `npm run test:mixed` yêu cầu cả 8 lần đọc đầu tiên thành công sau khi PostgreSQL báo sẵn sàng. Bài thử đếm số kết nối bị loại và không gửi lại yêu cầu đọc. Các số đo phía trên là kết quả của bản 11.14.

Mỗi lần mượn kết nối từ pool, Backend chạy `SELECT 1` trước khi giao cho nghiệp vụ. Nếu mất kết nối, Backend loại kết nối đó và thử tối đa số kết nối trong pool cộng một lần lấy ban đầu. Pool đầy vẫn báo bận. Khi tạo kết nối, thời gian chờ kết nối mặc định là 5 giây. Giới hạn này không áp dụng cho truy vấn đang chạy hay toàn bộ yêu cầu. Mỗi lần kiểm tra làm tăng một lượt trao đổi với PostgreSQL.

| Chỉ số | Kết quả một lần chạy sau sửa |
|---|---|
| PostgreSQL sẵn sàng | 2,40 giây |
| 8 lượt đọc đầu tiên | 8 HTTP 200 sau 2,65 giây tính từ lúc yêu cầu khởi động lại |
| Kết nối cũ bị loại | 8 |
| Đối chứng, 160 lượt | 49,66 lượt/giây, P95 198,93 ms |
| Bảo trì đồng thời, 160 lượt | 51,25 lượt/giây, P95 171,90 ms |

Không suy ra bảo trì làm tăng tốc độ từ một lần chạy. Thử nghiệm này kiểm tra khả năng phục hồi sau khi máy chủ sẵn sàng. Trong thời gian mất kết nối vẫn có thể gặp 503.

### Hai tình huống khi chốt cuối giờ

1. Khóa bảng lịch sử trong Docker, đợi giao dịch chốt bị chặn khi ghi lịch sử rồi ngắt chính kết nối đó. API báo 503. Đọc lại thấy đợt vẫn mở, cùng mốc mở và một sinh viên chờ. Đối chiếu hàng chờ, lịch sử, đợt và nhật ký cho kết quả khớp trước khi thử lại.
2. Sau khi đối chiếu, thử chốt lại đúng mốc mở. Cho PostgreSQL commit thật rồi giả lập mất phản hồi tại trình điều khiển. API báo 503, đọc lại thấy đã đóng và không còn ai chờ. Chỉ trong bài thử, gửi thêm lệnh chốt trùng để xác minh trả 409 và dữ liệu giữ nguyên. Có 80 sinh viên khác nhau trong 80 dòng lịch sử của ca, 79 vắng.

Ứng dụng không tự phát lại thao tác ghi. Khi nhận 503 lúc chốt, cần đọc lại trạng thái trước khi quyết định thao tác tiếp. Bài thử chưa mô phỏng đường truyền treo kéo dài hoặc mất toàn bộ volume.

## Mục 11.16 – Giới hạn tải khi PostgreSQL ngừng phản hồi

Ngày 02/01/2027. Lệnh `npm run test:mixed` chạy thêm thử nghiệm tạm dừng và tiếp tục đúng container Docker của bộ thử. Cần Docker hỗ trợ pause trên container Linux. Chỉ dùng dữ liệu giả. Phép thử mô phỏng máy chủ im lặng trên kết nối TCP còn mở, chưa đo chất lượng mạng Internet thực tế.

### Cấu hình của FastAPI

Đặt biến môi trường trước khi khởi động Backend. Các giá trị mặc định là lựa chọn ban đầu cho thử nghiệm.

| Biến | Mặc định | Trong bài thử | Phạm vi |
|---|---:|---:|---|
| `FACE_DB_STATEMENT_MS` | 5000 | 2000 | Thời gian tối đa của từng câu lệnh trên PostgreSQL |
| `FACE_DB_IO_MS` | 8000 | 4000 | Thời gian chờ một thao tác giao tiếp với libpq, phải lớn hơn giới hạn câu lệnh |
| `FACE_DB_MAX_REQUESTS` | 32 | 8 | Số yêu cầu HTTP đang xử lý trên mỗi tiến trình cho /api/v1/, trừ OPTIONS |
| `FACE_SCAN_POOL_SIZE` | 0 | 8 | Số kết nối dùng lại cho điểm danh, 0 là tắt pool |

- Yêu cầu vượt tải nhận 503 kèm `Retry-After: 2` trước khi đọc ảnh hoặc chiếm luồng xử lý. Giới hạn áp dụng cả khi xác thực, suy luận và trả kết quả. Khi tăng số tiến trình, cần tính tổng số yêu cầu và kết nối cho toàn máy chủ.
- Khi thao tác mạng hết thời gian hoặc mở kết nối thất bại, Backend tạm ngừng nhận yêu cầu API mới trong 2 giây. Kết nối hết hạn bị loại. Giao dịch lỗi được hoàn tác trước khi trả kết nối để tránh giữ khóa nội bộ của pool. Lỗi hủy câu lệnh do PostgreSQL trả về không kích hoạt thời gian nghỉ toàn hệ thống.
- Không tự gửi lại lệnh ghi. Nếu mất phản hồi khi chốt, đọc trạng thái và kiểm tra mốc mở trước khi thao tác tiếp. Các giới hạn trên không phải thời hạn cho toàn bộ yêu cầu HTTP.
- Chạy FastAPI với lifespan bật để kích hoạt giới hạn I/O. Hook chờ của psycopg2 có phạm vi toàn tiến trình, được khôi phục khi tắt. Tránh dùng chung tiến trình với tác vụ COPY hoặc hook khác. Với dịch vụ trung gian PostgreSQL cần kiểm tra hỗ trợ tham số khởi tạo `options` trước khi triển khai. Chưa xác minh trên Supabase Cloud.

### Kết quả chạy cuối

32 yêu cầu đồng thời dùng lại 8 phiên giả của giảng viên. Phần tải chạy trên FastAPI TestClient, không dùng camera hay AI thật. Trước khi tạm dừng Docker, truy vấn pg_sleep(10) bị PostgreSQL hủy sau 2,00 giây và lượt đọc kế tiếp thành công.

| Tình huống | Quan sát |
|---|---|
| Đối chứng và bảo trì đồng thời | 49,46 và 47,40 lượt/giây, P95 lần lượt 178,45 và 185,52 ms |
| Khởi động lại PostgreSQL | Loại 8 kết nối cũ, 8/8 lần đọc đầu thành công sau 2,45 giây |
| Docker tạm dừng khoảng 10,47 giây | 24 yêu cầu nhận 503 kèm Retry-After trong tối đa 21 ms. 8 yêu cầu đã nhận bị giới hạn trong 4,08 giây |
| 8 lượt trong thời gian nghỉ | Trả 503, không mượn kết nối |
| 8 lượt cùng thử lại khi máy chủ còn treo | Cả nhóm kết thúc sau 4,03 giây với 503 |
| 32 yêu cầu ngay sau thời gian nghỉ | 8 thành công, 24 báo bận. Hoàn tất sau 2,33 giây từ lúc Docker tiếp tục |
| 4 nhóm tiếp theo, mỗi nhóm 8 lượt đọc | 32/32 thành công ở mốc 2,93 giây. Dữ liệu điểm danh không đổi |

Khi thử tải sau kết nối lại, bài thử giữ khóa bảng phân công tới khi 24 yêu cầu vượt tải bị từ chối để bảo đảm có đủ 8 yêu cầu đang xử lý. Các nhóm đọc tiếp theo do bài thử chủ động chia đợt. Client chưa tự điều phối lịch thử lại giữa các thiết bị. Kịch bản riêng `tests/qa_biometrics.ps1 -NetworkSync` dùng hai ứng dụng giảng viên để kiểm tra mất phản hồi và đồng bộ trạng thái qua HTTP.

## Mục 11.17 – Client tự giãn nhịp kết nối lại

Ngày 02/01/2027. Từ phiên bản này, bài thử tải dùng chính hàm đọc danh sách lớp của Client thay cho bước chia nhóm thủ công ở Mục 11.16.

### Quy tắc

- Mỗi ứng dụng tự chọn thời gian chờ ngẫu nhiên. Sau các lần đọc trạng thái ca hoặc phiên thất bại liên tiếp, khoảng chờ lần lượt là 1–2, 2–4, 4–8 rồi 8–16 giây. Khi có Retry-After hợp lệ, dùng mức lớn hơn giữa giá trị đó và cận dưới rồi mới cộng phần ngẫu nhiên. Hỗ trợ số giây và ngày giờ HTTP, giới hạn gợi ý ở 24 giờ.
- Đọc thành công đưa nhịp về 3 giây cho ca và 15 giây cho phiên. Dữ liệu ca cũ vẫn khóa nhận điểm danh. Rời ca hủy lịch đọc ca. Đăng xuất hủy lịch kiểm tra phiên. Nếu không xác minh được phiên trong 60 giây, ứng dụng vẫn yêu cầu đăng nhập lại.
- GET theo thao tác người dùng thử lại tối đa một lần trên luồng nền khi lỗi kết nối, hết thời gian chờ hoặc nhận HTTP 408, 429, 502, 503, 504. Nếu máy chủ yêu cầu chờ hơn 2 giây, ứng dụng trả lỗi cho người dùng thay vì giữ luồng lâu. Không gửi lại khi đã đổi phiên. Không tự phát lại POST. Nếu chưa rõ kết quả mở hoặc chốt ca, chỉ đọc lại để đối chiếu.

### Kết quả cục bộ

Chạy npm run test:mixed trong FaceID-Administration. Docker tạm ngừng PostgreSQL 10,44 giây. Dùng 32 luồng đọc chia sẻ 8 phiên giả. Mỗi luồng chạy mã Client thật với lớp vận chuyển thay bằng FastAPI TestClient. Giữ khóa bảng phân công để chiếm đúng 8 suất khi máy chủ vừa mở nhận yêu cầu.

| Chỉ số | Kết quả |
|---|---|
| Thành công ngay | 8/32 |
| Nhận HTTP 503 kèm Retry-After 2 giây | 24/32 |
| Tự thử lại thành công | 24/24, mỗi yêu cầu thử lại đúng một lần |
| Thời gian từ khi nhận 503 đến khi thử lại | 2,024–2,991 giây |
| Tổng thời gian từ khi Docker chạy lại đến khi đủ 32 kết quả | 5,04 giây |

Đợt, hàng chờ, lịch sử điểm danh và nhật ký xác thực khớp ảnh chụp dữ liệu trước sự cố. Đây là một lần đo với thời gian chờ ngẫu nhiên trên máy cục bộ, chưa đại diện 32 thiết bị vật lý.

Chạy tests/qa_biometrics.ps1 -NetworkSync. Hai ứng dụng giảng viên qua HTTP nội bộ đợi 2,345 giây khi đối chiếu mở lượt và 2,824 giây khi đối chiếu chốt lượt sau 503 có Retry-After 2 giây. Kiểm tra số lệnh ghi, hàng chờ và lịch sử không phát hiện ghi trùng.

## Mục 11.18 – Độ ổn định khi đường truyền chập chờn

Ngày 02/01/2027. Từ gốc dự án chạy `./tests/qa_biometrics.ps1 -NetworkSync` trong PowerShell. Kịch bản `NetworkSync.test_flapping` chạy trước kịch bản đồng bộ đã có. Cần môi trường Python của dự án, PyQt6 và Docker. Bộ thử dùng HTTP trên máy, PostgreSQL tạm, hai tiến trình ứng dụng giảng viên, tài khoản và sinh viên giả. Không dùng ảnh, camera hoặc Supabase Cloud.

### Cách đo

1. Mở lượt đầu giờ, gửi một mã sinh viên, đợi cả hai ứng dụng thấy đúng một người trong hàng chờ.
2. Chạy 10 chu kỳ trên mỗi ứng dụng. Mỗi chu kỳ kích hoạt đọc trạng thái ban đầu, sau đó để bộ hẹn giờ thật của ứng dụng tự thử lại. Lỗi chỉ tác động đến đường đọc trạng thái ca 1. Kiểm tra các nút mở, chốt và gửi mã bị khóa khi chờ kết nối lại.
3. Mỗi lần giao diện cho phép gửi mã trở lại, kiểm tra hàng chờ, số lần đọc và việc đặt lại thời gian chờ. Cuối từng chu kỳ, đối chiếu toàn bộ đợt điểm danh, hàng chờ, lịch sử điểm danh và nhật ký xác thực với dữ liệu trước thử nghiệm.
4. Đo đến thời điểm chương trình quan sát thấy giao diện sẵn sàng. **Thời gian phục hồi** bắt đầu lúc máy chủ trả lỗi giả lập cuối cùng và sẵn sàng nhận lần đọc kế tiếp. **Tổng thời gian** bắt đầu từ khi máy chủ nhận yêu cầu lỗi đầu tiên. Hai chỉ số đều gồm thời gian thử lại và độ trễ giao diện. P95 lấy giá trị thứ 19 trong 20 số đo xếp tăng dần ở từng lần chạy.

| Chu kỳ | Lỗi theo thứ tự |
|---|---|
| 1, 9 | 503 |
| 2, 6 | 429, yêu cầu đợi 2 giây |
| 3, 7 | 504 |
| 4 | 503 rồi 503 |
| 5 | Phản hồi chậm 5,5 giây vượt hạn 5 giây của Client, sau đó 503 |
| 8 | 503 rồi 429, yêu cầu đợi 2 giây |
| 10 | 504 rồi 503 |

Sau các lỗi, thêm 0–300 ms trễ vào phản hồi thành công. Ở chu kỳ 5, số 0 trong đầu ra kiểm thử ký hiệu lỗi quá hạn. Số lần thử lại chỉ tính các GET trạng thái sau yêu cầu đầu tiên của mỗi chu kỳ.

### Kết quả ngày 02/01/2027

| Lần chạy | Phục hồi | GET thử lại | P95 phục hồi | Lâu nhất sau phục hồi mạng | P95 tổng | Tổng lâu nhất |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 20/20 | 28 | 3,542 s | 3,774 s | Chưa đo | Chưa đo |
| 2 | 20/20 | 28 | 4,172 s | 4,261 s | 10,680 s | 11,105 s |

Các cặp thời gian dưới đây tính bằng giây, theo thứ tự quan sát thấy ứng dụng phục hồi trong chu kỳ. Thứ tự không cố định theo thiết bị.

| Chu kỳ | Lần chạy 1 | Lần chạy 2 |
|---|---|---|
| 1 | 2,200 / 1,818 | 1,355 / 1,679 |
| 2 | 2,619 / 2,943 | 2,902 / 3,264 |
| 3 | 1,573 / 2,146 | 1,853 / 1,842 |
| 4 | 3,015 / 2,297 | 2,844 / 3,383 |
| 5 | 2,523 / 2,419 | 4,172 / 4,001 |
| 6 | 2,588 / 2,975 | 2,548 / 3,269 |
| 7 | 1,675 / 2,151 | 1,711 / 2,190 |
| 8 | 2,357 / 3,774 | 3,271 / 3,424 |
| 9 | 1,993 / 2,171 | 1,956 / 2,208 |
| 10 | 2,670 / 3,542 | 3,796 / 4,261 |

Cả hai lần đều giữ nguyên dữ liệu đã đối chiếu sau từng chu kỳ. Mỗi lần có 20 GET đầu tiên và 28 GET thử lại. Hai thiết bị dùng chung máy chủ và cùng kịch bản nên các lượt đo có liên quan với nhau. Kết quả chưa đủ để dự báo tỷ lệ thành công trên Internet hoặc trên nhiều máy vật lý.

### Đổi ca và đăng xuất khi chưa nhận được kết quả ghi

Bộ thử thay phản hồi HTTP 200 của Backend bằng 503 sau khi giao dịch hoàn tất. Máy B chốt đầu giờ rồi chuyển sang ca 2 trong lúc chờ đối chiếu. Ca mới không mang theo lịch thử lại hay thao tác chờ của ca 1. Máy A thấy đầu giờ đã đóng, mở cuối giờ rồi đăng xuất khi chưa nhận được kết quả. Khi đăng nhập lại và trở về ca 1, máy A hiển thị đúng lượt cuối giờ đang mở.

Trong mỗi lần chạy, máy chủ nhận đúng bốn lệnh nghiệp vụ gồm mở đầu giờ, gửi mã, chốt đầu giờ và mở cuối giờ. Chỉ có một dòng hàng chờ đã chấp nhận và một dòng lịch sử của ca 1 ghi nhận đầu giờ. Không có lệnh ghi tự phát lại.
