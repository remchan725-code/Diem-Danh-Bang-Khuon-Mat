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

Đo bổ sung ngày 02/01/2027 trên Windows, Intel Core i7-9700K ép xung `4,9 GHz` all-core (tên thiết bị Windows mặc định ghi `3,60 GHz`), NVIDIA GeForce RTX 2060 SUPER 8 GB (trình điều khiển `621.47`), Python `3.14.7`, `onnxruntime-gpu 1.32.0`. Dùng nguyên kịch bản `tools/benchmark_ai_core.py --device cuda|cpu --iterations 100 --profile` trên cùng bộ ảnh nhiễu tổng hợp `640 × 480` (8 khung làm nóng, 100 khung đo mỗi cấu hình; RSS lấy từ `WorkingSetSize` qua `K32GetProcessMemoryInfo` do môi trường đo ngoại tuyến không cài sẵn `psutil`).

| Thiết bị (`ORT 1.32.0`) | Cấu hình | Trung bình (ms) | P50 (ms) | P95 (ms) | RSS cuối lượt (MiB) |
|---|---|---:|---:|---:|---:|
| GPU CUDA (RTX 2060 SUPER) | Ban đầu (5 mô hình + PAD) | 43,46 | 42,12 | 50,64 | 1.180,4 |
| GPU CUDA (RTX 2060 SUPER) | Tối ưu (2 mô hình + PAD) | 28,17 | 27,56 | 32,97 | 1.102,7 |
| CPU (i7-9700K 4,9 GHz) | Ban đầu (5 mô hình + PAD) | 680,33 | 681,49 | 871,38 | 678,5 |
| CPU (i7-9700K 4,9 GHz) | Tối ưu (2 mô hình + PAD) | 330,04 | 323,66 | 398,42 | 510,5 |

| Thời gian trung bình sau tối ưu | CPU i7-9700K 4,9 GHz (ms) | GPU CUDA RTX 2060 SUPER (ms) |
|---|---:|---:|
| Phát hiện SCRFD (`det_10g`) | 168,39 | 13,54 |
| Trích đặc trưng ArcFace (`w600k_r50`) | 154,54 | 5,96 |
| Chống giả mạo thụ động (`anti-spoof-mn3`) | 3,23 | 4,89 |

- Bỏ 3 mô hình phụ giúp giảm **35,2%** độ trễ trung bình trên GPU CUDA và **51,5%** trên CPU; sai khác tuyệt đối lớn nhất trên 8 khung đối chứng giữa hai cấu hình là **0,0** ở cả hai thiết bị.
- Trên cùng máy sau tối ưu, GPU CUDA nhanh gấp **11,72 lần** CPU (ArcFace nhanh gấp `25,9×`, SCRFD nhanh gấp `12,4×`). Riêng mô hình nhỏ PAD (`128 × 128`) chạy CPU (`3,23 ms`) nhanh hơn CUDA (`4,89 ms`) do chi phí truyền dữ liệu và khởi chạy kernel GPU.
- Phân bổ phép tính độc lập (`--profile`) xác nhận `det_10g.onnx` chạy `141` nút CUDA / `12` nút CPU, `w600k_r50.onnx` chạy `130` nút CUDA và `anti-spoof-mn3.onnx` chạy `236` nút CUDA. Nhiệt độ GPU đo bằng `nvidia-smi` tăng từ `40,7°C` (quạt `45%`, `2.298 MiB`) trước khi đo lên `46,6°C` (quạt `49%`, `1.995 MHz`, `2.311 MiB`) ngay sau lượt CUDA.

### So sánh trực quan giữa 2 máy đo AI Core

Bảng đặt cạnh nhau cùng một bài đo `tools/benchmark_ai_core.py --iterations 100` (giá trị ms càng **nhỏ** càng nhanh):

| Tiêu chí | Máy A (01/01/2027)<br>i5-10400F · GTX 1060 5 GB<br>DirectML · ORT `1.24.4` | Máy B (02/01/2027)<br>i7-9700K `4,9 GHz` OC · RTX 2060 SUPER 8 GB<br>CUDA · ORT `1.32.0` | Chênh lệch (B so với A) |
|---|---:|---:|---:|
| **GPU — Ban đầu** (5 mô hình + PAD) | 46,11 ms (`P95: 48,99`) | 43,46 ms (`P95: 50,64`) | **−5,7%** (`−2,65 ms`) |
| **GPU — Tối ưu** (2 mô hình + PAD) | 31,80 ms (`P50: 31,72` · `P95: 32,97`) | **28,17 ms** (`P50: 27,56` · `P95: 32,97`) | **−11,4%** (nhanh hơn `1,13×`) |
| └ SCRFD (GPU tối ưu) | 14,70 ms | **13,54 ms** | **−7,9%** (nhanh hơn `1,09×`) |
| └ ArcFace (GPU tối ưu) | 11,10 ms | **5,96 ms** | **−46,3%** (nhanh hơn `1,86×`) |
| └ PAD `128×128` (GPU tối ưu) | **2,33 ms** | 4,89 ms | **+109,9%** (`+2,56 ms`) |
| **Giảm độ trễ khi tối ưu (GPU)** | −31,0% | **−35,2%** | Giảm thêm `4,2 điểm %` |
| **RSS cuối lượt (GPU tối ưu)** | **626,4 MiB** | 1.102,7 MiB | `+476,3 MiB` (ngữ cảnh CUDA/cuDNN) |
| **CPU — Ban đầu** (5 mô hình + PAD) | **288,43 ms** (`P95: 319,21`) | 680,33 ms (`P95: 871,38`) | `+135,9%` |
| **CPU — Tối ưu** (2 mô hình + PAD) | **181,86 ms** (`P50: 175,07` · `P95: 223,96`) | 330,04 ms (`P50: 323,66` · `P95: 398,42`) | `+81,5%` |
| └ SCRFD / ArcFace / PAD (CPU tối ưu) | `94,62` / `78,83` / `4,10 ms` | `168,39` / `154,54` / **`3,23 ms`** | PAD CPU nhanh hơn `−21,2%` |
| **Giảm độ trễ khi tối ưu (CPU)** | −36,9% | **−51,5%** | Giảm thêm `14,6 điểm %` |
| **Tăng tốc GPU so với CPU (cùng máy)** | `5,72×` | **`11,72×`** | GPU CUDA tạo cách biệt lớn hơn |
| **Sai khác số học (Ban đầu vs Tối ưu)** | `0,0` | `0,0` | Tương đương tuyệt đối |

```text
Độ trễ trung bình GPU sau tối ưu (ms/khung — thanh càng ngắn càng nhanh):
  Tổng pipeline  | A (GTX 1060 DML)  ████████████████████████████████ 31,80 ms
                 | B (RTX 2060S CUDA)████████████████████████████     28,17 ms  (-11,4%)
  SCRFD          | A (GTX 1060 DML)  ███████████████                  14,70 ms
                 | B (RTX 2060S CUDA)██████████████                   13,54 ms  (-7,9%)
  ArcFace        | A (GTX 1060 DML)  ███████████                      11,10 ms
                 | B (RTX 2060S CUDA)██████                            5,96 ms  (-46,3%)
  PAD (128x128)  | A (GTX 1060 DML)  ██                                2,33 ms
                 | B (RTX 2060S CUDA)█████                             4,89 ms  (+109,9%)

Độ trễ tổng CPU vs GPU sau tối ưu (mỗi 1 khối ≈ 10 ms):
  A · GPU DirectML  ███                                31,80 ms
  B · GPU CUDA      ███                                28,17 ms
  A · CPU i5-10400F ██████████████████                181,86 ms
  B · CPU i7-9700K  █████████████████████████████████ 330,04 ms
```

- **Tóm tắt nhanh:** (1) Tối ưu bỏ 3 mô hình phụ phát huy hiệu quả rõ trên cả hai máy (`−31,0%` đến `−51,5%`) với sai khác `0,0`; (2) Ở mô hình nặng nhất **ArcFace**, RTX 2060 SUPER CUDA (`5,96 ms`) nhanh gần gấp đôi GTX 1060 DirectML (`11,10 ms`), kéo tổng độ trễ GPU thuần xuống `28,17 ms`; (3) Ở mô hình nhẹ **PAD (`128×128`)**, CUDA bị hao phí phóng `236` kernel rời rạc (`4,89 ms`) nên chạy chậm hơn CPU trên cùng máy (`3,23 ms`) lẫn DirectML (`2,33 ms`, gộp `1` nút); (4) Độ trễ CPU mặc định trên Máy B cao hơn Máy A đã được xác định nguyên nhân gốc do tranh chấp quay vòng luồng `allow_spinning=1` giữa nhiều session ONNX Runtime trên CPU `8` nhân/`8` luồng (xem mục phân tích và đo kiểm chứng ngay dưới).
- **Giới hạn đối chiếu:** Hai máy thử khác đồng thời CPU, GPU, phiên bản ONNX Runtime (`1.24.4` DirectML vs `1.32.0` CUDA) và tải nền hệ thống, nên số liệu chỉ dùng đối chiếu hiệu năng thực tế giữa hai cấu hình triển khai, không quy kết thuần túy cho một yếu tố đơn lẻ và không phản ánh độ chính xác nhận diện hay độ trễ mạng/CSDL.

### Phân tích nguyên nhân nghẽn CPU (`allow_spinning`) và tối ưu lai GPU + CPU (02/01/2027)

Để giải thích hai điểm nghịch lý trên Máy B (`i7-9700K 4,9 GHz` OC chậm hơn `i5-10400F` khi chạy CPU mặc định; `PAD` trên CUDA chậm hơn CPU), nhóm đã chạy bổ sung hai phép đo chẩn đoán trên cùng máy (Windows, `ORT 1.32.0`, cùng bộ ảnh tổng hợp hạt giống `2027`, chưa sửa mã nguồn chính thức):

1. **Khảo sát độc lập từng mô hình theo số luồng CPU (`15` lượt đo sau `3` lượt làm nóng):**
   - `w600k_r50.onnx` (ArcFace) đơn lẻ: `1` luồng `211,68 ms`, `2` luồng `107,90 ms`, `4` luồng `57,66 ms`, `8` luồng (`allow_spinning=1`) `46,95 ms`, và `8` luồng (`allow_spinning=0`) còn **`42,39 ms`** (`P50: 41,05`, `min: 37,95 ms`).
   - `det_10g.onnx` (SCRFD) đơn lẻ: `8` luồng mặc định (`allow_spinning=1`) vọt lên **`101,38 ms`** (`P95: 163,90 ms`), nhưng tắt quay vòng luồng (`allow_spinning=0`) tụt ngay về **`56,06 ms`** (`P50: 53,72`, `P95: 66,92 ms`).
2. **Đo lại toàn bộ pipeline `process_frame` (`SCRFD + ArcFace + PAD`) với 3 cấu hình:**

| Cấu hình thử nghiệm trên Máy B (`ORT 1.32.0`) | Số khung đo | SCRFD (ms) | ArcFace (ms) | PAD (ms) | **Tổng `total` (ms)** | P50 (ms) | P95 (ms) | RSS (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| CPU tối ưu — mặc định (`allow_spinning=1`) | 30 | 164,64 | 147,16 | 7,15 | 324,52 | 316,85 | 402,06 | 507,8 |
| **CPU tối ưu — tắt quay vòng (`allow_spinning=0`)** | 30 | **57,48** | **49,85** | **2,85** | **113,65** | **113,07** | **129,33** | 507,5 |
| GPU CUDA thuần (`FACE_DEVICE=cuda`, từ bảng trên) | 100 | 13,54 | 5,96 | 4,89 | 28,17 | 27,56 | 32,97 | 1.102,7 |
| **Lai GPU + CPU (`FACE_DEVICE=cuda`, `FACE_PAD_DEVICE=cpu`)** | 100 | **11,81** | **5,40** | **2,93** | **23,59** | **23,32** | **25,19** | **991,0** |

```text
Hiệu quả sau khi gỡ đúng nút thắt trên Máy B (ms/khung — càng ngắn càng nhanh):
  CPU mặc định (spin=1)       ████████████████████████████████  324,52 ms
  CPU Máy A (i5-10400F, ref)  ██████████████████                181,86 ms
  CPU Máy B (spin=0)          ███████████                       113,65 ms  (-65,0% vs spin=1; -37,5% vs Máy A)

  GPU Máy A (GTX 1060 DML)    ████████████████████████████████   31,80 ms
  GPU Máy B (CUDA thuần)      ████████████████████████████       28,17 ms
  GPU Máy B (CUDA + PAD CPU)  ████████████████████████           23,59 ms  (-16,3% vs CUDA thuần; -25,8% vs Máy A)
```

- **Nguyên nhân gốc đã chứng minh (CPU):** Mỗi `onnxruntime.InferenceSession` mặc định tự tạo một nhóm luồng nội bộ riêng và bật chế độ **busy-spin (`session.intra_op.allow_spinning=1`)**. Khi chạy nối tiếp nhiều session trong cùng tiến trình (`SCRFD` + `ArcFace` + `PAD` = `3` session; cấu hình ban đầu là `6` session), các luồng của session vừa chạy xong vẫn quay vòng chiếm nhân CPU ngay lúc session kế tiếp khởi chạy, gây tranh chấp nặng trên CPU `8` nhân/`8` luồng không Hyper-Threading. Chỉ cần đặt `session.intra_op.allow_spinning=0`, tổng độ trễ CPU trên `i7-9700K 4,9 GHz` giảm **65,0%** (`324,52 → 113,65 ms`, nhanh gấp **2,86 lần**) và nhanh hơn `i5-10400F` (`181,86 ms`) tới **37,5%** (`1,60×`) ở cả ba giai đoạn (`SCRFD`, `ArcFace`, `PAD`).
- **Khuyến nghị cấu hình triển khai thực tế trên GPU NVIDIA:** Do `anti-spoof-mn3.onnx` (`128 × 128`) bị phân rã thành `236` nút CUDA rời rạc khi không dùng TensorRT, đặt **`FACE_DEVICE=cuda`** kết hợp **`FACE_PAD_DEVICE=cpu`** *(cả hai biến môi trường đã được hỗ trợ sẵn trong `FaceID-Backend/ai_service/passive.py`)* giúp hạ tổng độ trễ xuống **`23,59 ms`** (`P95: 25,19 ms`, giảm thêm **16,3%** trung bình và **23,6%** ở P95 so với CUDA thuần, đồng thời tiết kiệm `111,7 MiB` RAM và nhanh hơn **25,8%** / `1,35×` so với GTX 1060 DirectML).
- **Ghi chú phạm vi:** Phép đo `allow_spinning=0` dùng `30` khung đo với monkey-patch cục bộ (chưa thay đổi mã nguồn chính thức `insightface_run.py`); cần kiểm chứng lại trên cả hai máy trước khi cân nhắc áp dụng làm cấu hình mặc định cho chế độ CPU.

### Đối chiếu thêm sau khi nâng i7-9700K lên `5,0 GHz` all-core và tắt Tjunction offset (02/01/2027)

Chạy lại đúng 4 cấu hình tối ưu trên Máy B sau khi nâng ép xung CPU `i7-9700K` từ `4,9 GHz` lên **`5,0 GHz` all-core**, tắt **Tjunction offset** trong BIOS và khởi động lại máy ở trạng thái tải nền nhẹ (`nvidia-smi` trước đo: `38,8°C`, quạt `44%`, VRAM nền `529 / 8.192 MiB` so với `2.298 MiB` ở lượt trước).

| Cấu hình trên Máy B (`5,0 GHz` OC · tắt TjOffset · `ORT 1.32.0`) | Số khung đo | SCRFD (ms) | ArcFace (ms) | PAD (ms) | **Tổng `total` (ms)** | P50 (ms) | P95 (ms) | RSS (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| CPU tối ưu — mặc định (`allow_spinning=1`) | 30 | 122,21 | 124,00 | 6,96 | 257,63 | 261,13 | 297,76 | 507,2 |
| **CPU tối ưu — tắt quay vòng (`allow_spinning=0`)** | 100 | **44,00** | **38,72** | **2,70** | **88,74** | **83,06** | **117,03** | 507,1 |
| GPU CUDA thuần (`FACE_DEVICE=cuda`) | 100 | 10,66 | 4,83 | 3,50 | 22,23 | 21,64 | 24,98 | 1.078,0 |
| **Lai GPU + CPU (`FACE_DEVICE=cuda`, `FACE_PAD_DEVICE=cpu`)** | 100 | **10,65** | **4,78** | **2,62** | **21,31** | **21,06** | **22,40** | **1.061,5** |

```text
So sánh nhanh sau khi tối ưu trọn gói trên Máy B (5,0 GHz OC, nền sạch — ms/khung):
  CPU Máy A (i5-10400F, ref)      ██████████████████  181,86 ms
  CPU Máy B (5,0 GHz, spin=0)     █████████            88,74 ms  (-51,2%, nhanh gấp 2,05x)

  GPU Máy A (GTX 1060 DirectML)   ████████████████████████████████  31,80 ms (P95 32,97)
  GPU Máy B (CUDA thuần, 5,0 GHz) ██████████████████████            22,23 ms (P95 24,98)
  GPU Máy B (CUDA + PAD CPU)      █████████████████████             21,31 ms (P95 22,40, -33,0% / 1,49x vs Máy A)
```

- **Chế độ CPU (`allow_spinning=0`, 100 khung):** Hạ xuống **`88,74 ms`** (`~11,3 khung/giây` thuần CPU), nhanh gấp **`2,90×`** so với `allow_spinning=1` (`257,63 ms`) trên cùng lượt đo và nhanh gấp **`2,05×`** (`−51,2%`) so với `i5-10400F` (`181,86 ms`) ở cả ba bước (`SCRFD 44,00` vs `94,62 ms`, `ArcFace 38,72` vs `78,83 ms`, `PAD 2,70` vs `4,10 ms`).
- **Chế độ GPU & Lai (`100` khung):** CUDA thuần đạt **`22,23 ms`** (`−21,1%` so với lượt `4,9 GHz` có tải nền), còn cấu hình lai **`FACE_DEVICE=cuda` + `FACE_PAD_DEVICE=cpu`** đạt **`21,31 ms`** (`P95: 22,40 ms`, `~46,9 khung/giây` lý thuyết đơn luồng — nhanh hơn **33,0%** / `1,49×` so với GTX 1060 DirectML; riêng ArcFace đạt **`4,78 ms`**, nhanh gấp **`2,32×`**). Nhiệt độ GPU ngay sau lượt đo chỉ `42,1°C` (quạt `48%`, xung `2.010 MHz`, VRAM `507 MiB`).
- **Lưu ý khoa học khi tách nguyên nhân:** Mức cải thiện `−21,9%` trên CPU (`113,65 → 88,74 ms`) và `−21,1%` trên CUDA (`28,17 → 22,23 ms`) lớn hơn nhiều so với mức tăng xung danh định `+2%` (`4,9 → 5,0 GHz`), phản ánh tác động đồng thời của việc **tắt Tjunction offset** (giữ xung thực ổn định dưới tải AVX2), **nâng xung `5,0 GHz`** và **tải nền hệ thống sạch hơn sau khởi động lại** (VRAM nền `529 MiB` vs `2.298 MiB`); không quy kết toàn bộ mức giảm cho riêng một yếu tố đơn lẻ.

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
