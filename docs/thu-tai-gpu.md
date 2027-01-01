# Mục 11.1 – Thử tải GPU kéo dài

Ngày 01/01/2027 trên Windows, i5-10400F, GTX 1060 5 GB, DirectML. Máy chủ, trình tạo tải và Docker chạy trên cùng máy. Xem [Mục 11](hieu-nang-ai.md) về mô hình, môi trường và dữ liệu tổng hợp.

## Kết quả và giới hạn

**Chưa đạt mục tiêu 15 phút chạy AI liên tục.** Lượt giới hạn tự dừng sau 466,87 giây khi NVIDIA báo 78°C. Chưa thể kết luận máy chịu được 16 camera. Cả hai lượt đều dừng trước khi chốt ca và đối chiếu toàn bộ lịch sử.

![Nhiệt độ GPU của hai lần thử](benchmarks/gpu-temperature.svg)

| Lượt | Khoảng đo API | Số yêu cầu | Yêu cầu/giây | P50 | P95 | Lớn nhất |
|---|---:|---:|---:|---:|---:|---:|
| Liên tục, 8 máy | 300,7 giây | 7.176 | 23,86 | 206,3 ms | 332,3 ms | 421,2 ms |
| Giới hạn nhịp, 8 máy | 450,1 giây | 736 | 1,64 | 220,6 ms | 369,6 ms | 934,6 ms |

- [Lượt liên tục](benchmarks/gpu-full.csv) ghi 66 mẫu cách nhau khoảng 5 giây. Nhiệt độ tăng từ 43°C lên 85°C. Trình điều khiển báo mục tiêu 83°C và có giảm xung do nhiệt, từ khoảng 1.820 xuống 1.518 MHz. Dừng thủ công sau hơn 329 giây. Số liệu API chỉ tính đến mốc báo cáo gần nhất 300,7 giây.
- [Lượt giới hạn](benchmarks/gpu-paced.csv) ghi 440 mẫu cách nhau khoảng 1 giây, bắt đầu ở 70°C. Giai đoạn 8 máy hoàn tất. Từ mốc 450,1 giây chuyển sang 16 máy, sau khoảng 17 giây thì dừng. Chưa có thống kê độ trễ riêng cho 16 máy. Mức 1,64 yêu cầu/giây bao gồm thời gian chủ động nghỉ giữa các đợt.

| Chỉ số lấy mẫu | Liên tục | Giới hạn nhịp |
|---|---:|---:|
| Nhiệt độ GPU | 43–85°C | 70–78°C |
| Mức sử dụng GPU | 5–67% | 4–88% |
| VRAM | 1.587–1.838 MiB | 1.562–1.975 MiB |
| RSS tiến trình | 457,9–593,9 MiB | 165,2–586,0 MiB |
| RAM toàn máy | 71,7–80,5% | 65,3–72,0% |

Hai lần có nhiệt độ khởi đầu, thời lượng và chu kỳ lấy mẫu khác nhau. Không thể quy toàn bộ chênh lệch nhiệt độ cho việc giới hạn nhịp. NVIDIA báo quạt 0% trong cả 440 mẫu của lượt giới hạn. Chưa xác minh được quạt có quay thực tế hay không.

**Đề xuất vận hành.** Với máy chủ riêng, ưu tiên một tiến trình AI dùng chung GPU, kiểm soát số yêu cầu chờ và theo dõi nhiệt. Trước khi chọn cấu hình triển khai, kiểm tra tản nhiệt, chạy lại đủ hai giai đoạn sau khi máy nguội và đo độ trễ qua mạng riêng. Chưa có căn cứ để cam kết thông lượng lâu dài hoặc tăng số tiến trình trên GPU này.

## Phạm vi

- Mỗi máy quét là một luồng gửi ảnh nhiễu có mã phiên riêng. Mỗi đợt gửi đồng thời một yêu cầu mỗi máy. API và AI Core dùng FastAPI TestClient. Đường truyền tới máy chủ từ xa và độ trễ webcam chưa được đo.
- SCRFD thực sự xử lý khung hình. Kịch bản thay kết quả bằng khung bao và năm mốc giả để luôn chạy ArcFace và PAD. Trong 100 mẫu mã hóa, 16 mẫu đến từ chính các ảnh kiểm thử, 84 mẫu là vector giả. Điểm PAD dưới 0,50 dừng trước đối sánh. Ngưỡng khoảng cách là 0,40. Bài này kiểm tra hiệu năng và xử lý đồng thời, không đo chất lượng nhận diện hay khả năng phát hiện gian lận.
- Trong bài tải kéo dài, tín hiệu từ NVIDIA phản ánh cả GPU số 0, kể cả các ứng dụng khác. VRAM là tổng bộ nhớ đồ họa đang dùng. RSS là RAM của tiến trình thử, gồm cả ứng dụng và trình tạo tải. RAM phần trăm là mức dùng bộ nhớ toàn hệ thống. Số đo theo thời điểm có thể bỏ sót đỉnh giữa hai mẫu.

## Điều phối yêu cầu

Một luồng riêng chạy suy luận cho cả đăng ký và quét. API tiếp tục nhận hoặc từ chối yêu cầu trong lúc mô hình chạy. Biến `FACE_AI_CAPACITY` tính cả tác vụ đang chạy và đang chờ, mặc định 16 mỗi tiến trình, cho phép 1–64. Giới hạn áp dụng sau khi máy chủ nhận dữ liệu. Dịch vụ trả HTTP 503 với `Retry-After: 1` khi hết chỗ. Backend chuyển tiếp tín hiệu này. Không tự thử lại một khung hình cũ. Khi tác vụ đang chạy mà máy khách ngắt kết nối, chỗ trống chỉ được trả sau khi suy luận kết thúc.

## Kiểm tra khi hết chỗ

Bài thử tạo 32 yêu cầu đồng thời cho cùng một sinh viên. Backend dùng nhóm 32 kết nối để số kết nối PostgreSQL không giới hạn phép thử. AI Core chạy qua HTTP trên 127.0.0.1 với cổng ngẫu nhiên và mã truy cập dùng riêng trong lượt thử. Mỗi yêu cầu được nhận mất 100 ms xử lý giả lập. Không dùng GPU trong bài này.

Lượt độc lập ghi nhận 16 phản hồi báo bận, 1 lượt thêm vào hàng chờ và 15 lượt báo đã có. Chỉ 16 lượt được xử lý tạo nhật ký xác thực. Sau khi đợi một giây, lượt quét sinh viên khác hoàn tất trong 131,1 ms. Số phản hồi báo bận từng lần có thể thay đổi khi các tác vụ hoàn tất trong lúc yêu cầu còn tới.

Sau khi lượt GPU tự dừng, bài mô phỏng chạy lại trên CPU cho cùng phân bố phản hồi và lượt phục hồi mất 127,8 ms. Có thể chạy riêng nhóm kiểm thử mô phỏng bằng `& ./tests/qa_biometrics.ps1 -AttendanceLoad` với các biến môi trường CPU bên dưới.

## Điều kiện chạy lại

Trình điều khiển đã báo quạt 0% trong lần đo này. Cần kiểm tra quạt thực tế và hệ thống tản nhiệt trước khi thử lại tải cao. Không thay đổi điều khiển quạt hay mức công suất. Mốc dừng 78°C do người dùng chọn cho phép thử này.

Sau khi chuẩn bị môi trường như Mục 11, chạy trong PowerShell ở gốc dự án. Môi trường thử nằm riêng trong thư mục bị Git bỏ qua. Bài thử dùng CPU cho các kiểm tra chuẩn bị, chuyển sang DirectML khi đo GPU.

```powershell
$env:PYTHONPATH = (Resolve-Path face-lab/qa-dml).Path
$env:FACEID_QA_REAL_AI = '0'
$env:PYTHONIOENCODING = 'utf-8'
$env:NO_ALBUMENTATIONS_UPDATE = '1'
$env:FACE_DEVICE = 'cpu'
$env:FACE_PAD_DEVICE = 'cpu'
$env:FACE_AI_CAPACITY = '16'
& ./tests/qa_biometrics.ps1 -SoakSeconds 900 -AiDevice dml -GpuStress -Rate 4
```

Chỉ dùng chế độ này khi GPU thử là NVIDIA số 0 và có `nvidia-smi`. Cờ `-GpuStress` bật theo dõi nhiệt và giới hạn nhịp cho bài thử, không cài bộ điều khiển nhiệt cho máy chủ chính thức. Mỗi lần chạy tạo một CSV trong `face-lab`. Kết quả cuối cùng cần có cả kiểm tra hàng chờ, nhật ký và lịch sử sau chốt. Lượt dừng giữa chừng chỉ có giá trị mô tả thời gian trước khi dừng.

| Nhiệt độ lấy mẫu | Giới hạn tổng khi dùng `-Rate 4` |
|---|---:|
| Dưới 72°C | 4 khung/giây |
| Từ 72 đến dưới 74°C | 2 khung/giây |
| Từ 74 đến dưới 76°C | 1 khung/giây |
| Từ 76 đến dưới 78°C | 0,5 khung/giây |
| Từ 78°C hoặc lỗi đo | Dừng gửi tải GPU |

Các mức nhịp là lựa chọn thử nghiệm. Công cụ lấy mẫu khoảng mỗi giây và dừng sau khi phát hiện lỗi hoặc đạt mốc, có thể còn yêu cầu đang xử lý. Mỗi đợt vẫn gửi đồng thời nên P95 đo thời gian chờ phản hồi kể từ khi gửi, không bao gồm khoảng nghỉ giữa các đợt.
