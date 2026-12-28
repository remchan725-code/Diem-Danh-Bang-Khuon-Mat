# Thử nghiệm quay đầu khi điểm danh trực tuyến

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

Thử thách kéo dài tối đa 20 giây, cách nhau ít nhất 0,4 giây giữa các bước được chấp nhận. Khung hình thiếu điểm mốc không được tính. Máy chủ chỉ so sánh mã băm của ảnh đã dùng trong cùng thử thách. Một chuỗi ảnh khác nhau đúng tư thế hoặc video phù hợp vẫn có thể vượt qua. Chưa có mô hình phân biệt chất liệu ảnh in, màn hình hay mặt thật. Không dùng kết quả này làm căn cứ duy nhất để kết luận gian lận.
