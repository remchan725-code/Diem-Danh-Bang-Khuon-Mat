# Thử nghiệm chống giả mạo khi điểm danh trực tuyến

Xem [Mục 11 – Đo hiệu năng AI và thử tải liên tục](hieu-nang-ai.md) để chạy lại với CPU, DirectML và PostgreSQL tạm.

## Kiểm thử 1:N cục bộ bằng dữ liệu giả

Từ thư mục gốc trên Windows, dùng môi trường Python của dự án và Docker với ảnh `pgvector/pgvector:pg16`.

```powershell
$env:FACEID_QA_REAL_AI = '0'
& ./tests/qa_biometrics.ps1
```

Kịch bản tạo PostgreSQL tạm trên máy, giả lập đăng nhập giảng viên, khuôn mặt và vector. Khi có `face-lab/anti-spoof-mn3.onnx`, bài thử còn chạy mô hình thụ động trên hai khung hình sọc giống nhau. Các bước quay đầu và điểm kiểm tra còn lại do bài thử quy định. Không suy ra tỷ lệ phát hiện gian lận từ dữ liệu này.

- API chỉ so với mẫu của lớp. Nếu nhiều người cùng đạt khoảng cách nhỏ nhất trong ngưỡng 0,4 (sai số số học 1e-12), API trả `khong_ro_danh_tinh`, ghi từ chối không gắn tên và không thêm vào hàng chờ.
- Trong chế độ kết hợp, mỗi khung phải đạt điểm thụ động tối thiểu 0,50 theo cấu hình mặc định. Mất mặt, nhiều mặt, lỗi AI, ảnh không đạt hay đổi người sẽ ngắt chuỗi. Nhìn thẳng để bắt đầu lại. Trạng thái tách theo giảng viên, ca và loại đợt, gắn với mã đợt và sinh viên.
- Sau khi vượt thử thách, sinh viên vẫn phải chờ giảng viên xác nhận. Bài thử kiểm tra cả đầu giờ và cuối giờ. Chế độ thử không tự bật chống giả mạo cho máy chủ đang chạy.

## Đo tải nhiều thiết bị cùng ca (01/01/2027)

Chạy từ thư mục gốc với Docker đang hoạt động.

```powershell
$env:FACEID_QA_REAL_AI = '0'
& ./tests/qa_biometrics.ps1 -AttendanceLoad
```

Mỗi tiến trình ứng dụng tạo một UUID ngẫu nhiên khi khởi động và gửi qua `device_id`. Máy chủ dùng mã này cùng giảng viên, ca và loại đợt để tách thử thách. Mã do máy khách cung cấp không chứng minh danh tính thiết bị. Máy khách cũ bỏ trống mã vẫn dùng chung trạng thái khi cùng tài khoản và đợt. Cần cập nhật cả ứng dụng và API. Trạng thái chỉ nằm trong một tiến trình máy chủ.

Mỗi lượt đo dùng 100 sinh viên giả, đối sánh vector 512 chiều đã mã hóa, một tài khoản giảng viên và một ca riêng cho từng mức tải. Các thiết bị đồng loạt gửi một yêu cầu rồi chờ cả nhóm xong trước khi gửi tiếp. Trước mỗi mức tải, tất cả cùng quét một sinh viên để kiểm tra hàng chờ chỉ có một dòng. Bước này không tính vào thời gian đo.

| Thiết bị | Yêu cầu mỗi lượt | Yêu cầu/giây | P50 (ms) | P95 (ms) | Cao nhất (ms) |
|---:|---:|---:|---:|---:|---:|
| 1 | 64 | 13,90 | 66,3 | 98,0 | 140,8 |
| 4 | 64 | 34,96 | 104,5 | 123,7 | 133,8 |
| 8 | 64 | 45,71 | 162,1 | 195,3 | 204,8 |
| 16 | 96 | 50,68 | 300,9 | 327,1 | 340,3 |
| 32 | 192 | 50,09 | 600,7 | 705,8 | 797,5 |

Tốc độ, P50 và P95 là trung vị của ba lượt đo. Cột cuối lấy giá trị lớn nhất cả ba lượt. Trong 1.440 yêu cầu đo, 294 lượt có điểm PAD thấp được từ chối đúng dự kiến. Đã kiểm tra kết quả từng yêu cầu, số nhật ký, hàng chờ và danh sách đầu giờ sau xác nhận. Bài thử kết hợp riêng dùng bốn thiết bị, ba máy hoàn tất và một máy bị ngắt do PAD.

FastAPI TestClient gọi ứng dụng trong cùng tiến trình với PostgreSQL chạy trong Docker cục bộ. Giả lập Supabase Auth và kết quả AI. Độ trễ chưa gồm truyền ảnh qua mạng, suy luận mô hình hoặc thời gian người dùng quay đầu. Đây là thử tải ngắn theo đợt. Mốc 8 thiết bị phù hợp để thử tiếp với AI, chưa phải giới hạn triển khai.

## Hiệu chỉnh ngưỡng bằng camera (webcam laptop, USB hoặc DroidCam)

Sau khi cài mô hình theo hướng dẫn bên dưới, kết nối camera (webcam laptop, USB hoặc DroidCam) rồi chạy từ thư mục gốc. Dùng `--list-cameras` để xem danh sách thiết bị nếu máy có nhiều camera.

```powershell
.\.venv\Scripts\python.exe tools/pad_calibration.py --list-cameras
.\.venv\Scripts\python.exe tools/pad_calibration.py --camera 0 --device auto
.\.venv\Scripts\python.exe tools/pad_calibration.py --report
```

1. Chọn đúng thiết bị camera, chế độ xử lý AI (`Tự động GPU → fallback CPU` / `Chỉ GPU` / `Chỉ CPU`), nhãn và điều kiện ánh sáng trên cửa sổ GUI trước mỗi lượt. Bấm bắt đầu, đưa đúng một khuôn mặt vào khung. Với ảnh hoặc video, tránh để người cầm thiết bị lọt vào hình.
2. Giữ mẫu đến khi cửa sổ báo đã lưu. Mỗi lượt lấy 8 khung cách nhau khoảng một giây, không dừng khi điểm cao. Ngay khi xong 8 khung, cửa sổ hiện khung kết luận tiếng Việt dễ hiểu (Đạt / Chặn được giả mạo / Bị chặn nhầm / Bị lọt qua, khoảng điểm, số khung bị loại kèm nguyên nhân và tốc độ AI). Có thể bấm nút **"Xem bảng kết quả"** ngay trên cửa sổ để xem bảng tổng hợp mọi lượt đã đo mà không cần mở file log. Giữ cửa sổ mở, luân phiên người thật, ảnh màn hình, video phát lại và ảnh in nếu có. Thay đổi tư thế và khoảng cách giữa các lượt tương ứng. Kết thúc phiên trước khi đổi người.
3. Lệnh báo cáo đọc `face-lab/pad_trials.jsonl` và xuất `face-lab/pad_thresholds.csv`. Hai tệp đều được Git bỏ qua. Công cụ lưu nhãn, số đo và mã phiên ngẫu nhiên. Không ghi hình, vector hay điểm danh. Mỗi lần mở cửa sổ tạo một phiên mới. Ghi nhận mã người tham gia riêng theo quy trình nghiên cứu để tách người giữa các tập dữ liệu.

Ngưỡng áp dụng cho điểm lớp người thật. Điểm bằng hoặc trên ngưỡng được chấp nhận. Báo cáo tách từng phiên, thiết bị, mô hình, ánh sáng và loại mẫu. Với người thật, lỗi là từ chối. Với mẫu giả, lỗi là chấp nhận. `frame_errors` tính trên các khung có điểm. `trial_errors` giả định chỉ cần một khung trong lượt đạt ngưỡng, tương đương so sánh điểm lớn nhất với ngưỡng. Đây là phép đo riêng của bộ lọc thụ động, chưa xét nhận diện hoặc quay đầu. Các khung liên tiếp không độc lập.

Khung không có điểm được đếm ở `excluded_frames`. Lượt không có điểm nào được đếm ở `excluded_trials` và không đi vào mẫu số. Tỷ lệ trống nghĩa là không có mẫu hợp lệ. Không gộp lượt cũ từ `liveness.jsonl` do khác cách dừng. Không dùng một phiên để vừa chọn ngưỡng vừa công bố hiệu quả. Lệnh báo cáo không đổi cấu hình backend.

## Mô hình thụ động anti-spoof-mn3

AI Core chạy bản ONNX gốc bằng ONNX Runtime, hỗ trợ tự động ưu tiên GPU khả dụng (`CUDAExecutionProvider` cho NVIDIA, `DmlExecutionProvider` / DirectML cho AMD & Intel trên Windows, `ROCMExecutionProvider` cho AMD Linux, `CoreMLExecutionProvider` cho macOS) rồi fallback về `CPUExecutionProvider`. Có thể ép chế độ qua biến môi trường `FACE_DEVICE=auto|gpu|cuda|dml|rocm|cpu` (và ghi đè riêng PAD qua `FACE_PAD_DEVICE`). Lưu ý môi trường Python chỉ cài **một** gói ONNX Runtime trong `.venv` (`onnxruntime-gpu[cuda,cudnn]` cho NVIDIA hoặc `onnxruntime-directml` cho AMD/Intel Windows; không cài đè `onnxruntime` bản CPU lên bản GPU). Xem [đặc tả OpenVINO và giấy phép MIT](https://docs.openvino.ai/2023.3/omz_models_model_anti_spoof_mn3.html) và [nguồn tải kèm SHA-384](https://raw.githubusercontent.com/openvinotoolkit/open_model_zoo/master/models/public/anti-spoof-mn3/model.yml). Trọng số nằm ngoài Git. Trên máy mới, chạy tại thư mục gốc của dự án trên máy AI Core.

```powershell
New-Item -ItemType Directory -Force face-lab | Out-Null
$model = 'face-lab/anti-spoof-mn3.onnx'
if (!(Test-Path $model)) {
    Invoke-WebRequest -Uri 'https://storage.openvinotoolkit.org/repositories/open_model_zoo/public/2022.1/anti-spoof-mn3/anti-spoof-mn3.onnx' -OutFile $model
}
.\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0,'FaceID-Backend'); from ai_service.passive import session; print(session().get_providers())"
```

Có thể đặt `FACE_PAD_MODEL` thành đường dẫn tuyệt đối trên máy AI Core. Chỉ dùng đúng tệp có mã SHA-384 khớp. Khởi động lại AI Core sau khi cập nhật mã hoặc trọng số. Khi có yêu cầu kiểm tra, AI Core cắt vùng mặt đạt chất lượng, đổi sang RGB 128 × 128, chuẩn hóa theo đặc tả rồi trả điểm lớp 0 trong `pad_real`. Không áp dụng softmax lần thứ hai. Ngưỡng thử mặc định 0,5 độc lập với khoảng cách cosine 0,4. Điểm mô hình chưa được hiệu chỉnh cho camera của nhóm.

| FACE_LIVENESS trên backend | Kiểm tra trước khi thêm vào hàng chờ |
|---|---|
| off (mặc định) | Chất lượng ảnh và nhận diện |
| head_turn | Thêm thử thách quay đầu một người |
| passive | Thêm kiểm tra thụ động cho từng mặt, hỗ trợ nhiều người |
| hybrid | Mỗi bước quay đầu phải qua cả kiểm tra thụ động và nhận diện |

Ví dụ cấu hình ở cửa sổ PowerShell chạy backend sau khi AI Core đã cập nhật.

```powershell
$env:FACE_LIVENESS = 'hybrid'
$env:FACE_PAD_THRESHOLD = '0.5'
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir FaceID-Backend --host 127.0.0.1 --port 8000 --workers 1
```

Backend yêu cầu điểm qua kết nối nội bộ tới AI Core. Điểm dưới ngưỡng trả `khong_dat_pad`, bỏ qua mặt đó khi tìm ứng viên. Thiếu mô hình hoặc thiếu điểm hợp lệ trên mặt đủ chất lượng trả HTTP 503, không tự tắt kiểm tra. Áp dụng trên API quét trực tuyến, chưa áp dụng cho đăng ký ảnh, nhập mã và luồng offline.

## Đọc điểm trong nhật ký xác thực

Ở chế độ `passive` và `hybrid`, mỗi bản ghi xác thực của API quét lưu điểm `pad_real` do AI Core trả cho khuôn mặt tương ứng vào `NhatKyXacThuc.diem_song`. PostgreSQL lưu bốn chữ số thập phân. Quyết định dùng điểm gốc trước khi làm tròn. Điểm 0 là giá trị hợp lệ. NULL nghĩa là không có phép đo, chẳng hạn khi tắt PAD hoặc ảnh không đạt chất lượng.

Mặt bị chặn ở bước PAD có lý do `khong_dat_pad` và chưa được gắn sinh viên. Điểm PAD cao không bảo đảm khớp danh tính. Ở chế độ kết hợp, các bước đang chờ quay đầu không tạo bản ghi. Khi vào hàng chờ, điểm lưu là của khung hoàn thành thử thách. Dùng dữ liệu thu mẫu riêng để tính tỷ lệ lỗi theo khung.

## So sánh các chế độ trong phòng thử

```powershell
.\.venv\Scripts\python.exe tools/liveness_lab.py live --mode hybrid
.\.venv\Scripts\python.exe tools/liveness_lab.py live --mode passive
.\.venv\Scripts\python.exe tools/liveness_lab.py print --mode passive
.\.venv\Scripts\python.exe tools/liveness_lab.py screen --mode passive
.\.venv\Scripts\python.exe tools/liveness_lab.py replay --mode hybrid
.\.venv\Scripts\python.exe tools/liveness_lab.py summary
```

Không truyền `--mode` sẽ dùng `head_turn`. Chế độ thụ động cho phép thử lại trong 20 giây và kết thúc khi một khung đạt cả hai kiểm tra. Chế độ kết hợp giữ bước hiện tại khi một khung bị chặn. Báo cáo tách nhóm theo chế độ, mô hình và ngưỡng. `pad_scores` và `observations` theo thứ tự khung đủ chất lượng, chỉ lưu số đo cục bộ. Không dùng số khung như số lượt độc lập. `pad_rejected` ở cấp lượt nghĩa là không khung đủ chất lượng nào qua kiểm tra thụ động dù đã có ít nhất một điểm.

## Đo riêng bằng camera trên máy (webcam laptop, USB hoặc DroidCam)

Kết nối camera (hoặc DroidCam Client). Tại thư mục gốc, chọn một lệnh cho mỗi lượt thử (hoặc chạy `--list-cameras` để xem chỉ số thiết bị). Chỉ bật camera khi bấm nút trong cửa sổ; có thể đổi camera bằng danh sách chọn ngay trên cửa sổ trước khi bấm bắt đầu. Dùng mẫu đã được đồng ý và có vai trò `reference` trong `face-lab/manifest.csv`. Thay P001 bằng mã tương ứng. Nếu chưa xác định ánh sáng, bỏ `--light`.

```powershell
.\.venv\Scripts\python.exe tools/liveness_lab.py live --subject P001 --light normal
.\.venv\Scripts\python.exe tools/liveness_lab.py print --subject P001 --light normal
.\.venv\Scripts\python.exe tools/liveness_lab.py screen --subject P001 --light normal
.\.venv\Scripts\python.exe tools/liveness_lab.py replay --subject P001 --light normal
.\.venv\Scripts\python.exe tools/liveness_lab.py summary
```

Nhãn do người thử chọn theo thứ tự người thật, ảnh in, ảnh tĩnh trên màn hình và video phát lại. Chọn đúng nguồn bằng `--camera` nếu DroidCam có chỉ số khác 0. Công cụ gọi AI Core và HeadChallenge ngay trong máy, so khớp 1:1, không gọi API điểm danh. Khung hình và vector chỉ xử lý trong RAM. Đóng sớm sẽ hủy lượt. Kết quả hoàn tất nằm trong `face-lab/liveness.jsonl`, không đưa lên Git.

Thời gian tính từ lúc xử lý khung hình đầu tiên. Cứ khoảng 2 giây lấy một khung hình, kiểm tra hết hạn 20 giây ở lần lấy mẫu kế tiếp. `median_ai_ms` đo thời gian xử lý tại AI Core, không bao gồm truyền mạng. `summary` đếm lỗi theo lượt hoàn tất trong từng nhóm thiết bị, ánh sáng, loại thử và ngưỡng. Với người thật, lỗi là lượt không qua. Với vật giả, lỗi là lượt qua. Đọc riêng `capture_error` (thu ảnh), `mismatch` (đối sánh), `missing_pose` (thiếu mốc) và `incomplete` (chưa hoàn thành). Đây là số liệu toàn luồng 1:1, không thể quy mọi lượt bị chặn cho bộ kiểm tra chuyển động.

## Bật trên backend

Khởi động lại AI Core đã cập nhật để trả về `nose_offset`. Từ thư mục gốc, với môi trường backend đã cấu hình, chạy PowerShell trong cửa sổ riêng.

```powershell
$env:FACE_LIVENESS = 'head_turn'
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir FaceID-Backend --host 127.0.0.1 --port 8000 --workers 1
```

Đặt `FACE_LIVENESS=off` rồi khởi động lại để quay về quét nhiều người. Đây là mặc định. Thử nghiệm dùng một tiến trình, một camera cho mỗi giảng viên và đợt. Trạng thái nằm trong RAM và mất khi khởi động lại. Quét ngoại tuyến và nhập mã thủ công nằm ngoài phép kiểm tra.

## Kiểm tra trên máy QA

1. Mở đợt bằng tài khoản giảng viên QA, chọn camera trực tuyến. Một người đã đăng ký nhìn thẳng. Kiểm tra hướng trái và phải theo hình hiển thị, đặc biệt khi dùng DroidCam có lật ảnh.
2. Giữ từng tư thế đến khi hướng dẫn đổi. Máy chủ chọn ngẫu nhiên bên đầu tiên, sau đó yêu cầu bên còn lại rồi nhìn thẳng. Mỗi bước phải khớp sinh viên ở khoảng cách cosine ≤ 0,4. Kiểm tra hàng chờ chỉ thêm một dòng sau bước cuối. Giảng viên vẫn phải chốt.
3. Thử riêng ảnh tĩnh, ảnh in di chuyển, video phát lại và người thật. Dùng đợt mới hoặc người chưa có trong hàng chờ cho mỗi phép thử. Ghi số lần vào hàng chờ, số lần bị chặn, lỗi thu ảnh và thời gian theo thiết bị, ánh sáng, loại thử. Báo cáo riêng tỷ lệ tấn công lọt qua và tỷ lệ người thật bị chặn kèm mẫu số. Phân biệt lỗi đối sánh với lỗi thử thách.

## Giới hạn

AI Core chiếu độ lệch mũi lên trục nối hai mắt, chia cho khoảng cách hai mắt. Các mốc thử nghiệm là khoảng cách mắt tối thiểu 20 px, nhìn thẳng khi trị tuyệt đối ≤ 0,10 và quay khi đạt 0,20 theo hướng yêu cầu. Đây là tỷ số hình học, không phải góc theo độ hay xác suất người thật.

Thử thách kéo dài tối đa 20 giây, cách nhau ít nhất 0,4 giây giữa các bước được chấp nhận. Khung hình thiếu điểm mốc không được tính. Máy chủ chỉ so sánh mã băm của ảnh đã dùng trong cùng thử thách. Một chuỗi ảnh khác nhau đúng tư thế hoặc video phù hợp vẫn có thể vượt qua. Bộ lọc thụ động đã chặn một lượt video phát lại trên DroidCam ở ngưỡng 0,5 ngày 28/12/2026. Chưa thử ảnh in và chưa đủ dữ liệu để đánh giá hiệu quả chung. Không dùng kết quả này làm căn cứ duy nhất để kết luận gian lận.
