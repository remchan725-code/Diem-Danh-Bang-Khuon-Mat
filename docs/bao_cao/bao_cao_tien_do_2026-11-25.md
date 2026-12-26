# Báo cáo tiến độ dự án NCKH — Ngày 25/11/2026

Em chào Cô ạ!
Em thay mặt nhóm xin phép báo cáo tiến độ thực hiện dự án NCKH trong tuần này (từ sau buổi góp ý ngày 19/11 đến ngày 25/11/2026) ạ:

Sau khi nghe nhận xét và định hướng của Cô ở buổi họp ngày 19/11, nhóm đã rà soát lại toàn bộ hệ thống và chốt lại kế hoạch triển khai theo đúng lộ trình **2 pha độc lập** (Pha 1 hoàn thiện hệ thống điểm danh cốt lõi dùng mã sinh viên trước, Pha 2 mới ghép nhận dạng khuôn mặt vào). Trong tuần qua, nhóm đã thực hiện được các nội dung sau:

## 1. Những phần nhóm đã hoàn thành và xác minh được

1. **Rà soát góp ý ngày 19/11, nâng cấp đồng bộ CSDL trên Supabase thật và vá sạch 3 lỗ hổng bảo mật:**
   - Nhóm đã đối chiếu từng yêu cầu của Cô ngày 19/11 (quản lý nhiều lớp – nhiều ca – phòng học, thời gian mở/đóng điểm danh, option tài khoản sinh viên, thống kê & xuất CSV/Excel, gắn nhãn dữ liệu có thêm khóa học, ưu tiên độ chính xác trước độ trễ...) với hiện trạng hệ thống để chốt kế hoạch 2 pha chi tiết.
   - Nhóm đã xuất snapshot cấu trúc thực tế từ Supabase, phát hiện 3 vấn đề phân quyền/bảo mật (quyền đọc/sửa mức bảng có nguy cơ làm lộ cột vector sinh trắc học, 2 policy cho phép sửa dữ liệu đi vòng qua hàm kiểm toán RPC, và quyền TRUNCATE thừa), sau đó **viết và chạy áp dụng thành công script nâng cấp không mất dữ liệu (migration_2026_11_25_phase1_sync.sql) lên Supabase thật**, đồng thời xuất lại snapshot xác nhận toàn bộ 13 bảng, 2 view an toàn, 14 hàm/RPC và 3 trigger đều khớp 100%:
     - Bổ sung cột địa điểm phòng học (phong_hoc), hình thức, loại ca cho bảng CaHoc; bổ sung cột niên khóa (khoa) và liên kết tài khoản (user_id) cho bảng SinhVien theo đúng góp ý của Cô.
     - Tạo bảng trung gian LopHoc_SinhVien (quan hệ nhiều – nhiều, có trigger tự đồng bộ) để giải quyết bài toán 1 sinh viên học nhiều lớp học phần khác nhau.
     - Đồng bộ đầy đủ bảng DotDiemDanh, HangChoDiemDanh, các mốc đầu giờ / cuối giờ trong LichSuDiemDanh và bổ sung bảng hàng chờ duyệt khuôn mặt YeuCauDangKyKhuonMat.
     - Mở rộng hệ thống phân quyền RLS thêm vai trò sinh_vien (chỉ xem được lớp học phần và lịch sử điểm danh của chính mình), thu hồi toàn bộ quyền bảng thừa (không còn TRUNCATE, anon không có quyền đọc bảng nào), khóa tuyệt đối các cột vector sinh trắc học (chỉ cấp quyền đọc đúng 9 cột an toàn và đọc qua View v_sinh_vien_an_toan / v_yeu_cau_khuon_mat_an_toan), gỡ 2 policy đi vòng RPC và bổ sung RPC duyệt mẫu khuôn mặt (rpc_duyet_yeu_cau_khuon_mat, tự xóa ảnh đối chiếu tạm ngay sau khi duyệt/từ chối và ghi nhật ký quản trị).

2. **Cập nhật Website quản trị (FaceID-Administration) theo góp ý mới của Cô:**
   - **Bổ sung vai trò và Cổng Sinh viên (StudentPortalView):** Đáp ứng gợi ý của Cô về option tài khoản sinh viên — sinh viên sau khi đăng nhập có thể tự xem danh sách lớp học phần đang học, lịch học và lịch sử điểm danh cá nhân để kiểm tra mình đã điểm danh thành công hay chưa; đồng thời có khung tự nộp 1–5 ảnh khuôn mặt đưa vào hàng chờ duyệt.
   - **Bổ sung màn hình Duyệt yêu cầu khuôn mặt (FaceApprovalsView):** Cho phép Quản trị viên hoặc Giảng viên phụ trách lớp kiểm tra ảnh đối chiếu thu nhỏ tạm của sinh viên nộp lên rồi bấm duyệt hoặc từ chối kèm lý do (tự động ghi nhật ký quản trị và xóa ảnh tạm ngay sau khi xử lý).
   - **Hỗ trợ quản lý đa lớp (LopHoc_SinhVien):** Nâng cấp màn hình Quản lý sinh viên cho phép gắn 1 sinh viên vào nhiều lớp học phần thay vì chỉ cố định 1 lớp hành chính; bổ sung phần hỗ trợ tạo và liên kết tài khoản sinh viên trên màn hình Quản lý tài khoản.
   - **Kết quả kiểm tra phía Web:** Sau bản cập nhật ngày 25/11, nhóm đã chạy kiểm tra lại toàn bộ mã nguồn Web quản trị — **22/22 unit tests đều đạt** (tăng từ 19 lên 22 test, bao phủ thêm quyền vai trò sinh viên, quyền duyệt khuôn mặt và cấu trúc đa lớp), kiểm tra kiểu TypeScript (lint) và đóng gói sản phẩm (build) đều thành công không lỗi.

3. **Bổ sung chế độ demo tách biệt trên ứng dụng máy quét (FaceID-Client):**
   - Nhóm đã viết thêm module giả lập tách rời hoàn toàn (chỉ kích hoạt chủ động bằng tham số --mock khi cần trình diễn giao diện, dùng bộ phát hiện mặt cục bộ trên webcam) để thuận tiện cho việc trình bày luồng thao tác máy quét khi chưa bật máy chủ Backend mà vẫn giữ sạch mã nguồn kết nối thật.

## 2. Những phần đã viết xong mã nguồn theo thiết kế nhưng CHƯA chạy kiểm thử thực tế

- **Mở rộng Backend FastAPI (FaceID-Backend):**
  - Điều chỉnh quy trình đăng ký khuôn mặt từ bắt buộc 2–5 ảnh sang linh hoạt **1–5 ảnh** (hỗ trợ cả phương án tải 1 ảnh thẻ 3x4 / 4x6 rõ nét như Cô gợi ý, lẫn chụp 2–5 ảnh nhiều góc), hỗ trợ lưu thêm cột khóa học và tự ghi nhận vào bảng đa lớp LopHoc_SinhVien.
  - Cập nhật truy vấn đối chiếu điểm danh lọc đúng ứng viên theo bảng đa lớp LopHoc_SinhVien.
  - Viết thêm 2 API mới: API tiếp nhận yêu cầu sinh viên tự nộp khuôn mặt chờ duyệt (POST /api/v1/yeu-cau-khuon-mat) và API tra cứu nhanh danh sách lớp, ca học từ 1 mã sinh viên (GET /api/v1/sinh-vien/tra-cuu/{ma_sv}) để làm nền cho luồng điểm danh bằng mã sinh viên ở Pha 1.
  - **Tình trạng hiện tại:** Toàn bộ phần FastAPI và AI Core vẫn đang ở mức hoàn thiện mã nguồn, **chưa chạy kiểm thử tích hợp thực tế** với CSDL Supabase thật và camera. Ngoài ra các màn hình mới vừa bổ sung trên Web quản trị cũng cần chạy kiểm thử thực tế (Live) cùng dữ liệu thật trên Supabase vừa nâng cấp.

## 3. Những phần còn thiếu để hoàn thành trọn vẹn Pha 1 (và chuẩn bị sang Pha 2)

- **Chưa hoàn thiện luồng điểm danh bằng nhập mã sinh viên (Pha 1):** Mới có API tra cứu mã sinh viên, chưa viết xong API và giao diện nhập mã sinh viên đưa vào hàng chờ xác nhận của giảng viên để có thể chạy trọn vẹn hệ thống điểm danh mà không cần camera/AI.
- **Chưa có chức năng Thống kê và Xuất báo cáo CSV / Excel trên Web quản trị:** Cần xây dựng thống kê chuyên cần theo 3 góc nhìn (theo buổi học, theo sinh viên, theo lớp) kèm xuất file CSV (hỗ trợ tiếng Việt cho Excel) hoặc Excel (.xlsx).
- **Chưa đồng bộ đủ giao diện quản lý Ca học trên Web:** Màn hình quản lý ca học (SessionsView) cần bổ sung hiển thị và nhập trường phòng học, hình thức, loại ca và trạng thái thời gian mở/đóng điểm danh khớp với các cột vừa nâng cấp trên Supabase.
- **Chưa hoàn thiện xác thực JWT và xử lý lỗi biên phía Backend:** FastAPI chưa gắn bước xác minh chữ ký JWT từ Supabase, còn lỗi biên xử lý trạng thái sinh viên trùng trong hàng chờ và chưa chốt dứt điểm quy tắc xếp loại trạng thái (có mặt / trễ / vắng) khi chỉ điểm danh 1 trong 2 lượt đầu/cuối giờ.
- **Phần Pha 2 (nhận dạng khuôn mặt thực tế):** Việc thu thập dữ liệu sinh viên Học viện có gắn nhãn, kiểm thử độ chính xác đúng người / từ chối người lạ, bổ sung thông báo lỗi ảnh mờ trên máy quét và chống giả mạo (Liveness Detection) vẫn giữ đúng kế hoạch triển khai ngay sau khi hoàn tất Pha 1.

## 4. Dự kiến kế hoạch tuần tới (tập trung chốt dứt điểm Pha 1)

1. Kiểm thử chạy thật (Live) trên Web quản trị với cấu trúc Supabase vừa nâng cấp (kiểm tra đăng nhập tài khoản sinh viên, quản lý đa lớp LopHoc_SinhVien và quy trình duyệt khuôn mặt).
2. Cập nhật giao diện Quản lý ca học trên Web (bổ sung phòng học, hình thức, loại ca, thời gian mở/đóng điểm danh) và hoàn thiện chức năng **Thống kê chuyên cần (theo buổi / theo sinh viên / theo lớp) + Xuất file CSV / Excel**.
3. Hoàn thiện luồng **điểm danh bằng nhập mã sinh viên** (API Backend + giao diện ứng dụng điểm danh theo quy trình mở ca → nhập mã SV vào hàng chờ → giảng viên xác nhận chốt kết quả), xử lý lỗi biên hàng chờ trùng và bổ sung xác thực JWT cho FastAPI.
4. Chạy thử nghiệm thực tế trọn vẹn Pha 1 trên **2–3 lớp mẫu với nhiều ca học** trên 1 máy demo để đảm bảo toàn bộ hệ thống điểm danh vận hành ổn định, làm nền tảng bước sang Pha 2 ghép nhận dạng khuôn mặt.

Trên đây là báo cáo tiến độ tuần này của nhóm em. Rất mong nhận được góp ý thêm của Cô ạ.
Nhóm em cảm ơn Cô và chúc Cô nhiều sức khỏe ạ!
