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

## Mục 11.19 – Bảo mật và phục hồi phiên khi mất kết nối kéo dài (02/01/2027)

Chạy từ thư mục gốc bằng `.\tests\qa_biometrics.ps1 -NetworkSync` cho cả bộ hoặc `.\tests\qa_biometrics.ps1 -LongOutage` để chọn riêng kịch bản mất kết nối kéo dài sau các kiểm thử nền.

Hai ứng dụng Qt trên cùng máy đăng nhập cùng giảng viên giả, mở ca 1 và gửi một mã. Mô phỏng gián đoạn bằng HTTP 503 trên máy cục bộ. Gỡ phân công trong PostgreSQL Docker tạm khi hai ứng dụng đều mất kết nối. Máy B kết nối lại sớm, nhận 403 và đăng xuất (1,211 giây từ khi mở lại kết nối trong lần chạy cả bộ). Máy A không được mở, gửi hoặc chốt trong khi chờ xác minh. Điều kiện đạt là đăng xuất từ 60 đến dưới 62 giây tính từ lần xác minh thành công cuối cùng và không tự đăng nhập lại.

| Lần chạy | Gián đoạn máy A | Tuổi phiên từ lần xác minh cuối khi đăng xuất | Kết quả |
| --- | ---: | ---: | --- |
| Cả bộ mạng | 61,01 giây | 60,021 giây | Đạt |
| Chạy riêng sau khi ràng buộc tác vụ với phiên | 61,01 giây | 60,108 giây | Đạt |

Kiểm tra thông tin đăng nhập trong ứng dụng, danh sách phiên và bộ hẹn giờ đã được dọn. Giảng viên thứ hai chỉ thấy lớp 2 với hàng chờ trống. Máy chủ vẫn có đúng một dòng cho_xac_nhan của ca 1 và chưa có lịch sử chính thức. Chỉ ghi một lần mở và một lần gửi mã.

Giới hạn đo gồm xác thực giả lập, kiểm tra phân công thật trong cơ sở dữ liệu tạm và lỗi HTTP thay cho ngắt mạng vật lý. Mốc 60 giây áp dụng tại ứng dụng, không thu hồi phiên Supabase Auth từ xa. Phép thử đối chiếu hàng chờ máy chủ. SQLite ngoại tuyến vẫn dùng chung theo người dùng hệ điều hành.

## Mục 11.20 – Cô lập dữ liệu ngoại tuyến theo tài khoản giảng viên (02/01/2027)

Ứng dụng chọn kho sau khi đăng nhập và tải danh sách lớp thành công. Đường dẫn trên Windows là `%LOCALAPPDATA%\DiemDanhBangKhuonMat\accounts\<mã kho>\attendance.sqlite3`. Mã kho được tính bằng SHA-256 từ URL dự án Supabase, ký tự xuống dòng và UUID chuẩn hóa trong phản hồi Auth. Email nhập, mật khẩu và token không dùng làm tên kho. Kho demo dùng thư mục riêng `demo`.

Khi dùng lần đầu, đăng nhập trực tuyến và chọn **Tải cache lớp**. Chọn **Điểm danh ngoại tuyến** khi phiên còn hiệu lực. Sau 60 giây không xác minh được phiên, đăng nhập lại đúng tài khoản để tiếp tục. Kiểm tra hàng chờ trên máy chủ trước khi gửi lại một yêu cầu đã mất phản hồi. Nút **Xóa cache của tôi** chỉ xóa ca và mẫu của tài khoản đang dùng, giữ các bản ghi chờ.

Tệp chung cũ nằm ngoài thư mục accounts. Ứng dụng không mở, xóa, gán chủ hoặc tự gửi dữ liệu từ tệp này. Giữ tệp để đối soát riêng. Tách kho ở tầng ứng dụng không ngăn người có quyền đọc trực tiếp thư mục Windows. LOCAL_FERNET_KEY vẫn dùng cho vector, chưa mã hóa toàn bộ SQLite.

### Kiểm thử bằng dữ liệu giả

- Trong test_client_ui_and_mock.py, hai UUID dùng cùng email và cùng mã ca. Giữ phản hồi đầu của A, đăng xuất, chuyển sang B rồi trả phản hồi. Chỉ một yêu cầu của A rời máy. B bắt đầu với kho trống, gửi đúng mã B và xóa cache riêng. Khi A quay lại, A còn một ca, một mẫu và hai dòng chờ. Đổi dự án nhưng giữ UUID tạo kho khác. Tệp cũ có dòng chưa rõ chủ không đổi từng byte.
- Trong test_read_retry.py, thiếu UUID hoặc UUID sai định dạng không mở được kho. Làm mới cùng UUID giữ kho, đổi UUID chấm dứt phiên trước khi gửi mã tiếp theo.
- Chạy từng bộ bằng `.venv\Scripts\python.exe -m unittest discover -s tests -p <tên_tệp>`. Đạt 25 kiểm thử giao diện, 10 kiểm thử gửi lại và phiên, 12 kiểm thử test_local_attendance_core.py. Chạy thêm `.\tests\qa_biometrics.ps1` đạt 3 kiểm thử bảo mật sinh trắc học và 12 kiểm thử giảng viên trên PostgreSQL Docker tạm. Phản hồi Auth được mô phỏng.

## Mục 11.21 – Đối soát và phục hồi từng bản ghi chưa rõ chủ (02/01/2027)

1. Cập nhật cả FastAPI và ứng dụng giảng viên. Đăng nhập, chọn đúng lớp và ca, nhấn **Đối soát dữ liệu cũ của ca đã chọn**. Chế độ demo không có nút này.
2. API GET `/api/v1/ca-hoc/{ca_hoc_id}/doi-soat` kiểm tra phiên và phân công hiện tại, trả về lịch, mã sinh viên trong lớp, trạng thái lượt, hàng chờ và lịch sử. Ứng dụng không tải bản ghi cũ lên để đối soát. Nếu thiếu quyền, mất kết nối hoặc máy chủ chưa hỗ trợ thì dừng.
3. Ứng dụng đọc `%LOCALAPPDATA%\DiemDanhBangKhuonMat\attendance.sqlite3` bằng mode=ro. Chỉ xét dòng pending của ca đã chọn. So khớp lớp, ngày, giờ bắt đầu, sinh viên và lượt. Giữ riêng trường hợp thiếu thông tin, mã không duy nhất, trùng dữ liệu, đã có trong kho hoặc trên máy chủ, lượt chưa mở hoặc đã đóng. Không mở lại ca chỉ để phục hồi.
4. **Phân công hiện tại không chứng minh ai đã tạo bản ghi cũ.** Chỉ chọn dòng có thể xác nhận là của mình. Nếu không chắc chắn, bấm Hủy. Khi xác nhận, ứng dụng đọc lại trạng thái máy chủ và dữ liệu trên máy, kiểm tra cả thời điểm mở lượt. Nếu phù hợp, ứng dụng sao chép một dòng vào kho riêng ở trạng thái pending, giữ mã yêu cầu và thời điểm gốc. Không nhập mẫu khuôn mặt.
5. Trong cùng giao dịch SQLite, tệp `recovery.sqlite3` cạnh tệp chung ghi mã yêu cầu, mã kho nhận và thời điểm sao chép. Giữ tệp này cùng các kho khi sao lưu để tránh nhận lại trên cùng hồ sơ Windows. Tệp gốc vẫn ghi pending. Cơ chế này không phối hợp giữa các máy có bản sao riêng.
6. Kiểm tra lại hàng chờ trước khi bấm **Đồng bộ bản ghi chờ**. Nút đồng bộ xử lý toàn bộ hàng chờ cá nhân. Máy chủ có thể thay đổi sau lần đối soát. Phục hồi cục bộ không thay đổi lịch sử chính thức.

Kiểm thử bằng dữ liệu giả trong thư mục tạm và Docker. Đạt 9 kiểm thử test_offline_recovery.py, 26 giao diện, 12 lõi SQLite, 10 phiên và thử lại, 3 bảo mật sinh trắc học và 12 giảng viên. Hai tác vụ đồng thời cùng xem được một dòng trước khi ghi, chỉ một kho nhận được dòng đó. Đổi phiên giữa giao dịch hoàn tác cả hai tệp đích. Đã so sánh từng byte tệp gốc, thử hủy và xác nhận bằng Qt, kiểm tra 403 ngoài lớp và đối chiếu trước khi gửi mã, khi chờ, sau khi chốt bằng PostgreSQL Docker. API trong kiểm thử Qt được mô phỏng riêng.

## Mục 11.22 – Đồng bộ bản ghi phục hồi trên nhiều thiết bị (02/01/2027)

Khi xác nhận phục hồi, ứng dụng giữ UUID yêu cầu gốc và lưu ID sinh viên cùng thời điểm mở lượt trong bảng SQLite recovery_rounds. Các trường này được ghi cùng giao dịch với dòng chờ và dấu nhận cục bộ. Cập nhật FastAPI trước rồi cập nhật các ứng dụng. Chức năng dùng hai ràng buộc duy nhất hiện có của HangChoDiemDanh theo request_id và theo cặp đợt, sinh viên. Không cần thay đổi cấu trúc PostgreSQL.

Khi bấm **Đồng bộ bản ghi chờ**, mỗi bản ghi phục hồi được kiểm tra qua POST /api/v1/diem-danh/phuc-hoi với chi_kiem_tra=true. Máy chủ kiểm tra quyền, ca, sinh viên và mã yêu cầu. Nếu đã nhận đúng dòng đang chờ hoặc đã chấp nhận, ứng dụng đánh dấu đồng bộ kể cả khi lượt vừa đóng. Nếu chưa nhận, chỉ gửi lệnh ghi khi lượt đang mở đúng mo_luc đã lưu. Máy chủ kiểm tra lại trong giao dịch. Dòng bị từ chối, khác mã yêu cầu, sai sinh viên hoặc đã có lịch sử không được tự ghi đè. Khi mất phản hồi ghi, ứng dụng chỉ hỏi lại kết quả. Nếu chưa rõ, dữ liệu vẫn chờ cho lần đồng bộ kế tiếp.

**Lưu ý nâng cấp.** Giữ recovery.sqlite3 đi kèm kho cá nhân. Các dòng phục hồi từ 11.21 thiếu thời điểm mở lượt được nhận biết qua tệp này và giữ lại để đối soát thủ công. Nếu mất tệp này, các dòng cũ đó có thể không phân biệt được với dòng ngoại tuyến thông thường. Chưa triển khai công cụ gán lại lượt. Các dòng mới lưu thông tin lượt ngay trong kho cá nhân.

### Phép thử tích hợp

- Chạy .\tests\qa_biometrics.ps1 với PostgreSQL Docker tạm. Trong test_two_recovered_stores_lost_commit_reply, hai kho ở hai thư mục tạm phục hồi từ cùng nội dung SQLite. Hai phiên của cùng giảng viên đều kiểm tra trước khi ghi, sau đó đồng thời gửi qua FastAPI TestClient. Giả lập mất phản hồi sau khi giao dịch thêm mới đã hoàn tất. Mỗi thiết bị gửi đúng một lệnh ghi. Kết quả là một lần thêm, một lần nhận diện yêu cầu trùng, cả hai kho hết dòng chờ, PostgreSQL có đúng một dòng cho_xac_nhan cùng UUID và không có dòng lịch sử.
- test_recovery_two_devices_and_reopened_round kiểm tra sai phân công, sai sinh viên, lượt đóng hoặc mở lại, mã yêu cầu xung đột, đối chiếu sau khi chốt và dùng lại UUID cho lượt khác.
- Đạt 3 kiểm thử bảo mật sinh trắc học và 14 kiểm thử giảng viên trong Docker. Chạy riêng từng bộ bằng .venv\Scripts\python.exe -m unittest discover -s tests -p tên_tệp, đạt 13 test_offline_recovery.py, 12 test_local_attendance_core.py, 10 test_read_retry.py và 26 test_client_ui_and_mock.py. Tổng 78 kiểm thử. Dùng xác thực mô phỏng và dữ liệu giả, không đo mạng vật lý.

## Mục 11.23 – Ngoại lệ và nhật ký xử lý điểm danh (02/01/2027)

Trong ứng dụng giảng viên, mở **Ngoại lệ và nhật ký** ở màn hình chọn ca. Bộ lọc **Cần xử lý** liệt kê các dòng chờ có lỗi hoặc đã được xử lý, dòng thiếu mã và bản phục hồi cũ nhận biết được qua recovery.sqlite3. Dùng **Tất cả bản ghi chờ** để kiểm tra cả dòng chưa thử gửi. **Nhật ký xử lý** hiển thị cả sự kiện đã giải quyết. Chọn một dòng để xem lịch sử theo mã yêu cầu, thời điểm UTC và lý do.

- **Kiểm tra lại** chỉ đối chiếu với máy chủ. Nếu máy chủ xác nhận đúng UUID, ca, lượt và sinh viên của dòng phục hồi, ứng dụng cập nhật trạng thái cục bộ. Với dòng nhập mã thông thường, sự hiện diện của sinh viên trong hàng chờ hoặc lịch sử không đủ để suy ra cùng yêu cầu.
- **Tạm giữ** loại dòng khỏi lần đồng bộ hàng loạt. **Bỏ tạm giữ** cho phép xử lý tiếp, không tự gửi. Cả hai đều yêu cầu lý do.
- **Gửi lại dòng này** cần lý do và chỉ xử lý dòng được chọn. Ứng dụng lưu lý do và tạm giữ trước khi liên hệ máy chủ. Với dòng nhập mã, ứng dụng kiểm tra lại ca, sinh viên, hàng chờ, lịch sử và sử dụng thời điểm mở lượt vừa đọc. Với dòng phục hồi, bắt buộc đối chiếu phiên bản lượt đã lưu ở Mục 11.22. Dòng phục hồi cũ thiếu phiên bản không thể gửi lại. Khi chưa xác minh được kết quả, kiểm tra lại trước khi bỏ giữ.
- Nếu phiên kết thúc trong lúc gửi, chỉ kết quả đã xác minh trong đúng phiên mới được ghi nhận. Kiểm tra hàng chờ máy chủ sau khi đăng nhập lại vì thao tác có thể đã đến máy chủ.

Nhật ký sync_events nằm trong SQLite riêng theo tài khoản trên thiết bị. Bản ghi lỗi dùng thông báo chuẩn hóa. Lý do do người dùng nhập lưu dạng văn bản, không nhập mật khẩu, khóa hoặc dữ liệu sinh trắc học. Chưa đồng bộ nhật ký giữa các máy, chưa chống chỉnh sửa trực tiếp tệp. Không có chức năng ép ghi nhận điểm danh, ghi đè kết quả bị từ chối hoặc xóa lịch sử.

Kiểm thử với dữ liệu giả theo lệnh ở Mục 11.22 đạt 16 kiểm thử phục hồi, 12 lõi SQLite, 10 phiên và thử lại, 28 giao diện Qt, 3 bảo mật sinh trắc học và 14 giảng viên. Các trường hợp mới gồm lưu tạm giữ qua lần mở lại, cô lập theo tài khoản, từ chối cập nhật cũ, kiểm tra chỉ đọc, tránh gửi lại khi đã có hàng chờ, giải trình từng dòng và đăng xuất trong lúc chờ phản hồi.
