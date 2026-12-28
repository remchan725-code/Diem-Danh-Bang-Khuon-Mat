# Đánh giá chất lượng ảnh và xác minh khuôn mặt 1:1

## Thiết kế trước khi đo

Câu hỏi nghiên cứu là bộ lọc chất lượng ảnh thay đổi tỷ lệ chấp nhận nhầm (FAR),
tỷ lệ từ chối nhầm (FRR) và độ trễ bao nhiêu ở cùng ngưỡng khoảng cách cosine.
Giả thuyết cần kiểm chứng là lọc ảnh xấu làm giảm FAR nhưng có thể tăng FRR.
So sánh trên cùng danh sách cặp ảnh và cùng phiên bản mô hình. Đăng ký trước
mục tiêu FAR, FRR, cỡ mẫu và mức trễ chấp nhận được với nhóm nghiên cứu.

- Đường cơ sở đặt FACE_MIN_LIGHT=0, FACE_MAX_LIGHT=255 và FACE_MIN_SHARPNESS=0.
  Bộ lọc thử nghiệm lần lượt dùng 40, 220, 35. Đặt biến môi trường trước khi
  khởi động AI Core. Không đổi ngưỡng giữa chừng trong tập đánh giá.
- Đo mức xám trung bình trong vùng mặt đã cắt theo biên ảnh. Ngoài khoảng
  [40, 220] trả anh_loi. Tính phương sai Laplacian ảnh xám sau đổi cỡ 112 × 112.
  Dưới 35 trả anh_mo. Kiểm tra này sau khi phát hiện mặt và trước khi trả vector.
  Nhiễu, kích thước vùng mặt và thiết bị có thể ảnh hưởng kết quả.
  Không tìm thấy mặt được ghi riêng là no_face. Bộ lọc chưa được hiệu chỉnh
  trên người thật và không kiểm tra liveness.
- Cố định mô hình, phiên bản trọng số, camera, thiết bị chạy, khoảng cách, độ
  phân giải và điều kiện sáng cho mỗi lượt so sánh. Ghi rõ cách lấy mẫu cặp
  khác người. Tách danh tính calibration và evaluation trước khi tạo cặp.
  Không dùng lại ảnh đăng ký làm ảnh thử. Cặp cùng người phải khác phiên.
  Chọn ngưỡng trên calibration và khóa trước khi chạy evaluation.
- Chỉ dùng dữ liệu đã được phép. Mã danh tính ẩn danh phải nhất quán giữa
  hai tập. Không đưa ảnh, vector, email hoặc bảng ánh xạ danh tính vào Git.

## Dữ liệu và cách chạy

CSV UTF-8, mỗi dòng là một phép so sánh với danh tính được khai báo.
Ví dụ tổng hợp để kiểm tra lệnh có trong tests/fixtures/face_trials_demo.csv.

```powershell
.\.venv\Scripts\python.exe tools/face_benchmark.py tests/fixtures/face_trials_demo.csv --threshold 0.4 --model synthetic --device simulated --conditions "synthetic, no camera"
```

- trial_id là mã phép thử duy nhất. reference_id, probe_id là mã người đăng ký
  và người thử. reference_session, session là mã phiên tương ứng.
- status nhận scored, anh_mo, anh_loi hoặc no_face. Chỉ scored có cosine_distance
  trong [0, 2], dùng giá trị chưa làm tròn. latency_ms đo cùng một khoảng thời
  gian cho mọi dòng, kể cả khi từ chối. Ghi điều kiện sáng, khoảng cách,
  ngưỡng chất lượng và mốc đo thời gian trong --conditions.
- Chấp nhận nếu scored và khoảng cách ≤ ngưỡng. FAR = số lần chấp nhận khác
  người / số lần thử khác người. FRR = số lần từ chối cùng người / số lần
  thử cùng người. Cả hai mẫu số bao gồm các lần không có điểm. Trả null
  khi mẫu số bằng 0. JSON báo riêng số lần thiếu điểm theo lý do, trung vị
  và p95 độ trễ (nearest rank), số mẫu và số lỗi theo tập.
- 0.4 là ngưỡng đang dùng trong backend, chưa phải ngưỡng nghiệm thu. Công cụ
  không suy ra FAR/FRR từ quyết định top-1 trong lớp (1:N). Đánh giá 1:N cần
  tập ứng viên, danh tính đúng và kết quả chọn ứng viên. Chưa đo chống giả mạo.
  Khi có mô hình liveness cần đo riêng từng kiểu tấn công và mẫu thật.

## Kiểm thử tích hợp

Dùng PostgreSQL QA cục bộ tách biệt, database postgres có extension vector,
đặt FACEID_QA_PORT và FACEID_QA_PASSWORD cho phiên kiểm thử. Để kiểm tra thêm
HTTP thật, khởi động AI Core với trọng số buffalo_l cục bộ ở cửa sổ riêng.

```powershell
.\.venv\Scripts\python.exe -m uvicorn ai_service.insightface_run:app --app-dir FaceID-Backend --host 127.0.0.1 --port 18091
```

Trong cửa sổ có cấu hình QA, đặt $env:FACEID_QA_REAL_AI='1' và chạy
`.\.venv\Scripts\python.exe -m unittest discover -s tests -v`.
test_two_classes kiểm tra HTTP bằng ảnh trống. Mô phỏng danh tính Auth và
các khuôn mặt có vector để kiểm tra luồng nhận diện, hàng chờ và chốt ca.
Không dùng kết quả unit test để báo cáo độ chính xác mô hình.

## Thu mẫu cục bộ và chọn ngưỡng

Chạy trong PowerShell tại thư mục gốc. Chỉ chụp người đã đồng ý tham gia.
Gán một mã ẩn danh duy nhất cho mỗi người trong toàn bộ nghiên cứu. Lưu danh
sách đồng ý riêng. Thư mục face-lab chứa ảnh gốc không mã hóa, được Git bỏ qua.
Hạn chế quyền đọc và xóa theo thời hạn đã thống nhất. Không mở hai cửa sổ thu
mẫu cùng lúc. Khi có nhiều camera, đổi --camera 0 thành số thiết bị phù hợp.

Ví dụ cho một người mới, thay thông số bằng điều kiện đo thực tế.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py tools/capture_faces.py --subject P002 --session S01 --role reference --split calibration --device webcam --conditions "indoor 1m" --consent-confirmed
& $py tools/capture_faces.py --subject P002 --session S02 --role probe --split calibration --device webcam --conditions "indoor 1m" --consent-confirmed
```

Bấm Chụp và lưu ảnh, sau đó đóng cửa sổ. Chụp 1–5 ảnh đăng ký trong một
phiên và ảnh thử ở phiên khác, tốt nhất khác thời điểm thực tế. Mỗi ảnh chỉ
có một người. Giữ lại lần thử khó. Không dùng ảnh lật, cắt hay đổi sáng từ
ảnh gốc làm phiên độc lập. Các mã S01, S02 chỉ là nhãn phiên, không quy định
thứ tự đăng ký và thử. Ảnh đăng ký cần đạt bộ lọc và det_score ≥ 0,90.
Giá trị này độc lập với ngưỡng khoảng cách cosine 0,4.

Công cụ lưu ảnh và manifest.csv trong face-lab. Tập calibration cần ít nhất
hai người có cả hai loại ảnh để tạo được hai loại cặp. Đây chỉ là điều kiện
chạy kỹ thuật. Thực nghiệm cần nhiều người, nhiều phiên và đủ phép thử theo
mục tiêu đã đăng ký. Gán người khác cho evaluation, không dùng lại danh tính.
Mỗi ảnh thử được so với từng mẫu đại diện trong cùng tập. Độ trễ mỗi cặp gồm
đọc ảnh, trích xuất ảnh thử và so khớp, không gồm khởi động hoặc lập mẫu.

```powershell
& $py tools/face_trials.py face-lab/manifest.csv face-lab/trials.csv --consent-confirmed
& $py tools/face_benchmark.py face-lab/trials.csv --target-far 0.01 0.005 0.001 --model buffalo_l --device CPU --conditions "see manifest; light 40-220; sharpness 35"
```

Đổi tên tệp đầu ra khi chạy lại. Công cụ không ghi đè CSV. Với nhiều mức FAR,
báo cáo chỉ hiện tập calibration. Tại mỗi mức, chọn ngưỡng có FRR thấp nhất
trong số ngưỡng đạt FAR, ưu tiên ngưỡng nhỏ nhất nếu hòa. Không có phương án
chấp nhận đúng ít nhất một lần thì trả null. far_step bằng 1 chia số cặp khác
người. Mục tiêu thấp hơn bước này sẽ có cảnh báo. Các cặp dùng chung ảnh hoặc
người có tương quan, nên số cặp không thể thay thế số người độc lập.

Chỉ sau khi chốt mục tiêu, chạy lại với một giá trị --target-far duy nhất và
CSV có cả hai tập. Báo cáo so sánh ngưỡng đề xuất và 0,4 trên evaluation.
Không điều chỉnh dựa vào kết quả evaluation. Không tự ghi ngưỡng vào ứng dụng.
