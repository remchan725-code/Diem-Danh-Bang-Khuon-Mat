# Mục 11 – Đo hiệu năng AI và thử tải liên tục

Ngày thử 01/01/2027 trên Windows, Intel Core i5-10400F, NVIDIA GeForce GTX 1060 5 GB. Dữ liệu tổng hợp, không cần camera, tài khoản thật, ảnh cá nhân hoặc dịch vụ đám mây.

## Phân biệt các phép đo

1. **AI Core** đo trực tiếp hàm xử lý khung hình, gồm giải mã JPEG, phát hiện, căn chỉnh, trích xuất đặc trưng, kiểm tra chất lượng và chống giả mạo thụ động (PAD). Mỗi cấu hình làm nóng 8 khung rồi đo 100 khung. Thời gian không gồm khởi động, kiểm tra phân bổ phép tính, mạng hay PostgreSQL.
2. **Tải API và PostgreSQL** dùng một ca, 100 mẫu 512 chiều mã hóa, 16 kết nối dùng lại, giả lập Auth và đầu ra AI. Tám máy quét trong nửa đầu, 16 máy trong nửa sau. Cứ 5 yêu cầu thì 1 yêu cầu có điểm PAD thấp. Mỗi nhóm máy gửi đồng thời rồi đợi nhóm hoàn tất. Thời gian từng yêu cầu tính từ khi qua hàng rào đồng bộ đến khi nhận phản hồi. Tốc độ tính trên thời gian thực của cả giai đoạn.
3. **Tải kết hợp** chạy lại với AI thật qua hai ứng dụng FastAPI dùng TestClient, 4 rồi 8 máy. Cùng một vòng lặp xử lý AI chia sẻ cho mọi máy. Chuẩn bị 16 mẫu bằng cách trích vector từ chính 16 khung tổng hợp trước khi bấm giờ. Dùng điểm PAD đo ban đầu để kiểm tra phản hồi về sau ở ngưỡng 0,50. Mỗi lần gọi vẫn thực hiện suy luận. Điểm PAD dưới ngưỡng dừng trước khi đối sánh. Mẫu được chấp nhận chỉ vào hàng chờ một lần.

Hai bài tải kiểm tra kết quả từng yêu cầu, danh sách hàng chờ, lịch sử sau khi chốt đầu giờ và số dòng nhật ký. P50 là trung vị, P95 là phân vị 95 của độ trễ, RSS là bộ nhớ vật lý của tiến trình Python tại thời điểm lấy mẫu. RSS không tính Docker hay bộ nhớ GPU. Các bài tải không tính đường truyền Internet hoặc thời gian người dùng quay đầu.

### Dữ liệu AI

Khung hình nhiễu 640 × 480, JPEG chất lượng 85, hạt giống 2027. SCRFD chạy với đầu vào 640 × 640. Sau khi SCRFD xử lý xong, công cụ thử thay kết quả bằng một khung bao và năm điểm mốc cố định để ArcFace và PAD luôn có đầu vào. Việc thay kết quả chỉ tồn tại trong tiến trình thử. Ảnh nhiễu không có nhãn người thật hay giả mạo. Không dùng kết quả tính FAR, FRR, APCER hoặc BPCER.

## Chạy lại trên máy

Cần môi trường Python của dự án, Docker với ảnh pgvector/pgvector:pg16, bộ buffalo_l tại `~/.insightface/models/buffalo_l` và mô hình `face-lab/anti-spoof-mn3.onnx`. Máy thử dùng Python 3.14.7. Cài một lần vào thư mục riêng nếu chưa có.

```powershell
.venv/Scripts/python.exe -m pip install --target face-lab/qa-dml --only-binary=:all: --no-deps onnxruntime-directml==1.24.4 psutil==7.2.2
```

Trong cửa sổ PowerShell riêng ở thư mục gốc, chạy tuần tự. Đóng cửa sổ sau khi thử để môi trường chính tiếp tục dùng ONNX Runtime mặc định.

```powershell
$env:PYTHONPATH = (Resolve-Path face-lab/qa-dml).Path
$env:FACEID_QA_REAL_AI = '0'
$env:NO_ALBUMENTATIONS_UPDATE = '1'
$env:PYTHONIOENCODING = 'utf-8'
.venv/Scripts/python.exe tools/benchmark_ai_core.py --device cpu --iterations 100 --profile
.venv/Scripts/python.exe tools/benchmark_ai_core.py --device dml --iterations 100 --profile
& ./tests/qa_biometrics.ps1 -SoakSeconds 900
& ./tests/qa_biometrics.ps1 -SoakSeconds 60 -AiDevice cpu
& ./tests/qa_biometrics.ps1 -SoakSeconds 60 -AiDevice dml
```

## Triển khai thử nghiệm

- Chỉ giữ SCRFD và ArcFace trong FaceAnalysis. SCRFD đã trả năm điểm dùng cho căn chỉnh và đo hướng đầu. Bỏ suy luận tuổi, giới tính và hai mô hình mốc chi tiết khỏi mỗi lượt xử lý. PAD vẫn chạy riêng. Công cụ so sánh vector, điểm PAD và độ lệch mũi trước và sau trên cùng thiết bị.
- Máy chủ dùng `FACE_SCAN_POOL_SIZE=0` theo mặc định. Giá trị 1–64 bật nhóm kết nối PostgreSQL cho phần kiểm tra giảng viên và quét, tính riêng từng tiến trình. Dự trù kết nối ngoài nhóm cho tác vụ quản trị và chốt ca. Cấu hình thử tạo nhóm 16 kết nối trong Docker. Dùng hết nhóm thì API trả 503. Không giữ kết nối trong lúc chờ AI. Giao dịch chưa hoàn tất được hoàn tác khi trả kết nối. Quyền của giảng viên được kiểm tra lại sau khi xử lý ảnh.
- Lần chạy ban đầu không dùng nhóm kết nối dừng sau 78 giây với HTTP 503 tại bước kiểm tra phân công. Chưa có lỗi PostgreSQL gốc để kết luận nguyên nhân. Không suy ra mức tăng tốc chỉ bằng so sánh hai lần chạy khác thời lượng.

## Kết quả đo AI Core

Chạy riêng sau khi bài thử tải 15 phút kết thúc. Dùng cùng ONNX Runtime DirectML 1.24.4 cho cả hai thiết bị. Thời gian tính bằng mili giây mỗi khung. Cấu hình ban đầu chạy 5 mô hình InsightFace, cấu hình mới chạy 2. Cả hai đều chạy thêm PAD.

| Thiết bị | Cấu hình | Trung bình | P50 | P95 | RSS cuối lượt (MiB) |
|---|---|---:|---:|---:|---:|
| CPU | Ban đầu | 288,43 | 288,77 | 319,21 | 676,9 |
| CPU | Tối ưu | 181,86 | 175,07 | 223,96 | 510,1 |
| GPU DirectML | Ban đầu | 46,11 | 45,60 | 48,99 | 604,8 |
| GPU DirectML | Tối ưu | 31,80 | 31,72 | 32,97 | 626,4 |

| Thời gian trung bình sau tối ưu | CPU (ms) | GPU DirectML (ms) |
|---|---:|---:|
| Phát hiện SCRFD | 94,62 | 14,70 |
| Trích đặc trưng ArcFace | 78,83 | 11,10 |
| Chống giả mạo thụ động | 4,10 | 2,33 |

Tổng thời gian trung bình giảm 36,9% trên CPU và 31,0% trên GPU. RSS cuối lượt GPU tăng 21,6 MiB, chưa có bằng chứng tiết kiệm bộ nhớ GPU. Hai cấu hình chạy nối tiếp trong cùng tiến trình cho từng thiết bị. Sai khác tuyệt đối lớn nhất khi so sánh 8 khung đối chứng trước và sau trên cùng thiết bị là 0. Chưa kiểm chứng tính tương đương trên khuôn mặt thật.

Phiên đo phân bổ phép tính độc lập ghi nhận SCRFD có 105 sự kiện DirectML và 12 sự kiện CPU, ArcFace có 130 sự kiện DirectML và PAD có 1 sự kiện DirectML sau tối ưu đồ thị. Số sự kiện không thể hiện tỷ lệ thời gian chạy trên GPU.

### Đối chiếu trên NVIDIA CUDA (RTX 2060 SUPER, 02/01/2027)

Đo bổ sung ngày 02/01/2027 trên Windows, Intel Core i7-9700K @ 3,60 GHz, NVIDIA GeForce RTX 2060 SUPER 8 GB (trình điều khiển `621.47`), Python `3.14.7`, `onnxruntime-gpu 1.32.0`. Dùng nguyên kịch bản `tools/benchmark_ai_core.py --device cuda|cpu --iterations 100 --profile` trên cùng bộ ảnh nhiễu tổng hợp `640 × 480` (8 khung làm nóng, 100 khung đo mỗi cấu hình; RSS lấy từ `WorkingSetSize` qua `K32GetProcessMemoryInfo` do môi trường đo ngoại tuyến không cài sẵn `psutil`).

| Thiết bị (`ORT 1.32.0`) | Cấu hình | Trung bình (ms) | P50 (ms) | P95 (ms) | RSS cuối lượt (MiB) |
|---|---|---:|---:|---:|---:|
| GPU CUDA (RTX 2060 SUPER) | Ban đầu (5 mô hình + PAD) | 43,46 | 42,12 | 50,64 | 1.180,4 |
| GPU CUDA (RTX 2060 SUPER) | Tối ưu (2 mô hình + PAD) | 28,17 | 27,56 | 32,97 | 1.102,7 |
| CPU (i7-9700K) | Ban đầu (5 mô hình + PAD) | 680,33 | 681,49 | 871,38 | 678,5 |
| CPU (i7-9700K) | Tối ưu (2 mô hình + PAD) | 330,04 | 323,66 | 398,42 | 510,5 |

| Thời gian trung bình sau tối ưu | CPU i7-9700K (ms) | GPU CUDA RTX 2060 SUPER (ms) |
|---|---:|---:|
| Phát hiện SCRFD (`det_10g`) | 168,39 | 13,54 |
| Trích đặc trưng ArcFace (`w600k_r50`) | 154,54 | 5,96 |
| Chống giả mạo thụ động (`anti-spoof-mn3`) | 3,23 | 4,89 |

- Bỏ 3 mô hình phụ giúp giảm **35,2%** độ trễ trung bình trên GPU CUDA và **51,5%** trên CPU; sai khác tuyệt đối lớn nhất trên 8 khung đối chứng giữa hai cấu hình là **0,0** ở cả hai thiết bị.
- Trên cùng máy sau tối ưu, GPU CUDA nhanh gấp **11,72 lần** CPU (ArcFace nhanh gấp `25,9×`, SCRFD nhanh gấp `12,4×`). Riêng mô hình nhỏ PAD (`128 × 128`) chạy CPU (`3,23 ms`) nhanh hơn CUDA (`4,89 ms`) do chi phí truyền dữ liệu và khởi chạy kernel GPU.
- Phân bổ phép tính độc lập (`--profile`) xác nhận `det_10g.onnx` chạy `141` nút CUDA / `12` nút CPU, `w600k_r50.onnx` chạy `130` nút CUDA và `anti-spoof-mn3.onnx` chạy `236` nút CUDA. Nhiệt độ GPU đo bằng `nvidia-smi` tăng từ `40,7°C` (quạt `45%`, `2.298 MiB`) trước khi đo lên `46,6°C` (quạt `49%`, `1.995 MHz`, `2.311 MiB`) ngay sau lượt CUDA.
- **Giới hạn đối chiếu:** Hai máy thử khác đồng thời CPU, GPU, phiên bản ONNX Runtime (`1.24.4` DirectML vs `1.32.0` CUDA) và tải nền hệ thống, nên số liệu chỉ dùng đối chiếu hiệu năng thực tế giữa hai cấu hình triển khai, không quy kết thuần túy cho một yếu tố đơn lẻ và không phản ánh độ chính xác nhận diện hay độ trễ mạng/CSDL.

## Kết quả tải 900 giây với AI giả lập

| Máy | Giây | Yêu cầu | Yêu cầu/giây | P50 (ms) | P95 (ms) | Lớn nhất (ms) |
|---:|---:|---:|---:|---:|---:|---:|
| 8 | 450,1 | 32.328 | 71,83 | 99,3 | 129,1 | 397,1 |
| 16 | 450,1 | 35.200 | 78,20 | 189,5 | 219,6 | 292,4 |

Trong 67.528 phản hồi, 80 lượt thêm vào hàng chờ, 53.942 lượt báo đã có và 13.506 lượt bị từ chối do điểm PAD thấp. Sau khi chốt, danh sách đầu giờ khớp đúng 80 sinh viên, số dòng nhật ký và số lượt từ chối khớp kết quả API. Không có lỗi HTTP trong lần chạy này. RSS lấy mẫu dao động 90,1–98,8 MiB. Trong một phần giai đoạn 8 máy có chạy thử công cụ AI và kiểm thử khác trên cùng máy. Không dùng chênh lệch tốc độ hai giai đoạn để kết luận mức tăng do số thiết bị.

## Kết quả tải kết hợp AI, API và PostgreSQL

Hai lần chạy riêng sau bài tải dài, mỗi lần tối thiểu 60 giây, hoàn thành cả nhóm cuối trước khi dừng.

| Thiết bị xử lý | Máy quét | Yêu cầu | Yêu cầu/giây | P50 (ms) | P95 (ms) | Lớn nhất (ms) |
|---|---:|---:|---:|---:|---:|---:|
| CPU | 4 | 160 | 5,23 | 527,0 | 778,4 | 867,5 |
| CPU | 8 | 168 | 5,45 | 852,9 | 1.465,2 | 1.517,6 |
| GPU DirectML | 4 | 652 | 21,71 | 130,8 | 187,0 | 213,4 |
| GPU DirectML | 8 | 712 | 23,69 | 206,2 | 333,4 | 366,7 |

Cả hai lần đều có 5/16 khung nhiễu dưới ngưỡng PAD và 11 mẫu vào hàng chờ. CPU ghi nhận 104 lượt bị từ chối và 213 lượt trùng. GPU ghi nhận 427 lượt bị từ chối và 926 lượt trùng. Không có lỗi HTTP hay sai lệch khi chốt. Kết quả này chỉ giúp kiểm tra luồng xử lý.

Với 8 máy, thông lượng GPU cao gấp 4,35 lần CPU. Xem [Mục 11.1 – Thử tải GPU kéo dài](thu-tai-gpu.md) để biết giới hạn nhiệt và kết quả khi nhiều máy gửi cùng lúc.
