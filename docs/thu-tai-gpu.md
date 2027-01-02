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

## Đối chiếu thử tải AI Core kéo dài 15 phút trên RTX 2060 SUPER CUDA (02/01/2027)

Đo bổ sung ngày 02/01/2027 trên Windows, Intel Core i7-9700K `5,0 GHz` all-core (tắt Tjunction offset), NVIDIA GeForce RTX 2060 SUPER 8 GB (trình điều khiển `621.47`), Python `3.14.7`, `onnxruntime-gpu 1.32.0`.

- **Phạm vi và tách biệt so với bài trên:** Máy đo không cài Docker nên chạy trực tiếp tầng **AI Core thuần** (`FaceID-Backend/ai_service/insightface_run.py` qua `FastAPI TestClient`, `POST /api/v1/process-frame`, hàng đợi `FACE_AI_CAPACITY=16`, `1` luồng suy luận chung, cùng 16 khung nhiễu tổng hợp hạt giống `2027` có `5/16` khung dưới ngưỡng PAD `0,50`, **không qua PostgreSQL/Auth**). Giữ nguyên chốt bảo vệ tự dừng khi GPU chạm **`78°C`** và ghi `nvidia-smi` mỗi giây. Chạy liên tiếp **hai lượt đủ 15 phút (`900 giây`)** ở tốc độ tối đa không giới hạn nhịp (`8` luồng đồng thời `0–450s`, `16` luồng đồng thời `450–900s`), tổng `30 phút` liên tục.

![So sánh nhiệt độ GPU GTX 1060 và RTX 2060 SUPER](benchmarks/gpu-rtx2060s-temperature.svg)

### Kết quả theo giai đoạn (`8` → `16` máy đồng thời, trọn `900 giây`)

| Chế độ AI trên RTX 2060 SUPER | Giai đoạn | Thời lượng | Yêu cầu | Yêu cầu/giây | Trung bình (ms) | P50 (ms) | P95 (ms) | Lớn nhất (ms) | Lỗi HTTP |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **CUDA thuần** (`FACE_DEVICE=cuda`) | 8 máy (`0–450s`) | 450,10 s | 18.672 | 41,48 | 111,40 | 117,97 | 184,00 | 421,61 | 0 |
| **CUDA thuần** (`FACE_DEVICE=cuda`) | 16 máy (`450–900s`) | 450,07 s | 18.672 | 41,49 | 210,02 | 214,20 | 362,60 | 625,43 | 0 |
| **CUDA thuần — Tổng 15 phút** | **8 → 16 máy** | **900,17 s** | **37.344** | **41,49** | **160,71** | **141,78** | **345,33** | **625,43** | **0** |
| **Lai `CUDA + PAD CPU`** | 8 máy (`0–450s`) | 450,13 s | 19.288 | 42,85 | 107,89 | 114,72 | 178,28 | 386,10 | 0 |
| **Lai `CUDA + PAD CPU`** | 16 máy (`450–900s`) | 450,24 s | 19.408 | 43,11 | 201,91 | 206,77 | 350,13 | 548,26 | 0 |
| **Lai `CUDA + PAD CPU` — Tổng 15 phút** | **8 → 16 máy** | **900,36 s** | **38.696** | **42,98** | **155,04** | **138,02** | **332,31** | **548,26** | **0** |

### Diễn biến tích lũy qua các mốc thời gian (`3 / 5 / 7,5 / 15 phút`)

| Mốc | CUDA thuần (`req` · `req/s` · `P95` · nhiệt độ · xung) | Lai `CUDA + PAD CPU` (`req` · `req/s` · `P95` · nhiệt độ · xung) |
|---|---|---|
| **3 phút (`180s`, 8 máy)** | `7.472` · `41,50/s` · `183,9 ms` · `62,1°C` · `1.965 MHz` | `7.720` · `42,87/s` · `178,2 ms` · `67,1°C` · `1.950 MHz` |
| **5 phút (`300s`, 8 máy)** | `12.448` · `41,47/s` · `184,1 ms` · `66,1°C` · `1.965 MHz` | `12.840` · `42,79/s` · `178,4 ms` · `66,8°C` · `1.950 MHz` |
| **7,5 phút (`450s`, hết 8 máy)** | `18.672` · `41,48/s` · `184,0 ms` · `66,7°C` · `1.950 MHz` | `19.288` · `42,85/s` · `178,3 ms` · `67,1°C` · `1.950 MHz` |
| **15 phút (`900s`, hết 16 máy)** | `37.344` · `41,49/s` · `345,3 ms` · `67,7°C` · `1.950 MHz` | `38.696` · `42,98/s` · `332,3 ms` · `67,6°C` · `1.950 MHz` |

### Chỉ số phần cứng, nhiệt độ và kiểm tra rò rỉ bộ nhớ

- [Nhật ký lấy mẫu CUDA thuần](benchmarks/gpu-rtx2060s-cuda.csv) (`857` mẫu, khởi đầu máy nguội `32,3°C`, mẫu đầu trong tải `37,1°C`).
- [Nhật ký lấy mẫu Lai CUDA + PAD CPU](benchmarks/gpu-rtx2060s-hybrid.csv) (`857` mẫu, chạy nối tiếp ngay khi GPU đang ấm `54,9°C`, mẫu đầu trong tải `57,3°C`).

| Chỉ số lấy mẫu (`nvidia-smi` ~1 giây/mẫu) | CUDA thuần (15 phút) | Lai `CUDA + PAD CPU` (15 phút) |
|---|---|---|
| Nhiệt độ GPU (`bắt đầu → đỉnh / cuối`) | `37,1 → 67,8°C` (cuối `67,7°C`) | `57,3 → 68,1°C` (cuối `67,6°C`) |
| Mức sử dụng GPU (`trung vị / lớn nhất`) | `49%` / `52%` | `47%` / `49%` |
| Quạt GPU (`phạm vi ổn định / trung vị`) | `41–77%` (trung vị `73%`)* | `55–78%` (trung vị `74%`)* |
| Xung nhịp GPU (`nhỏ nhất / trung vị / lớn nhất`) | `1.950 / 1.950 / 2.025 MHz` | `1.830 / 1.950 / 1.965 MHz` |
| VRAM toàn GPU (`đầu → cuối`, `min–max`) | `1.134 → 1.127 MiB` (`1.124–1.153`) | `1.074 → 1.081 MiB` (`1.067–1.098`) |
| RSS tiến trình Python (`đầu → cuối`, `min–max`) | `1.096,6 → 1.115,2 MiB` (`1.096,6–1.119,9`) | `1.009,7 → 1.028,5 MiB` (`1.009,7–1.039,6`) |
| RAM toàn hệ thống | `18,0–18,0%` | `18,0–19,0%` |
| Tỷ lệ khung dưới ngưỡng PAD `0,50` | `11.670 / 37.344` (`= 5/16` chính xác) | `12.094 / 38.696` (không lỗi/NaN) |

*\*Ghi chú cảm biến quạt: trình điều khiển NVIDIA `621.47` có `1/857` mẫu (`145%`) ở lượt CUDA thuần và `4/857` mẫu (`145–150%`) ở lượt lai ghi đột biến trên `100%`; toàn bộ các mẫu còn lại ổn định ở `41–78%`.*

### Kiểm tra quá tải `32` máy đồng thời trên GPU thật (`FACE_AI_CAPACITY=16`)

Ngay sau khi kết thúc lượt lai 15 phút, bộ thử bắn đồng thời `32` khung hình vào cùng tiến trình AI Core GPU thật:
- Kết quả: đúng **`16` phản hồi HTTP `200`** và **`16` phản hồi HTTP `503`** (cả `16/16` có `Retry-After: 1`, thời gian từ chối lớn nhất `39,94 ms`), `0` mã trạng thái lạ.
- Đợi `1` giây và gửi lại 1 yêu cầu đơn lẻ: phục hồi ngay **HTTP `200`** trong **`24,04 ms`**.

### Kết luận và giới hạn đối chiếu

1. **Đạt trọn 15 phút cho cả 8 và 16 luồng đồng thời ở tốc độ tối đa:** Cả hai lượt (`30` phút chạy liên tục tổng `76.040` khung hình AI thật, `0` lỗi) đều giữ nhiệt độ ổn định dưới **`68,1°C`** (thấp hơn ngưỡng tự dừng `78°C` gần `10°C`), xung nhịp giữ vững **`1.950 MHz`** không tụt xung do nhiệt, và **không có dấu hiệu rò rỉ VRAM hay RAM** (RSS chỉ dao động quanh `±18 MiB` suốt gần 39.000 lượt).
2. **Hiệu quả của cấu hình lai `FACE_DEVICE=cuda` + `FACE_PAD_DEVICE=cpu` dưới tải dài hạn:** Tăng thêm **`+3,6%` thông lượng** (`42,98` vs `41,49 req/s`), giảm P95 ở 16 máy từ `362,6` xuống **`350,1 ms`**, giảm `~86 MiB` RSS và `~46 MiB` VRAM mà nhiệt độ trần vẫn giữ `67,6°C`.
3. **Giới hạn so sánh với GTX 1060 ở đầu trang:** Bài đo trên RTX 2060 SUPER chỉ chạy tầng **AI Core thuần** (không có FastAPI điểm danh, xác thực hay PostgreSQL Docker), nên **không so sánh trực tiếp thông lượng `41,5–43,0 req/s` với `23,86 req/s` của bài đo toàn hệ thống trên GTX 1060** và chưa thay thế bước đối chiếu `HangChoDiemDanh`/`LichSuDiemDanh` sau chốt ca trên máy có Docker. Tuy nhiên, kết quả xác nhận phần cứng GPU có tản nhiệt chuẩn (quạt chủ động `73–76%`) đủ sức duy trì suy luận AI thật liên tục 15 phút cho nhóm 16 thiết bị mà không quá nhiệt.
