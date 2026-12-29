# KNOWN_ISSUES — Lỗi Biên, Nợ Kỹ Thuật & Mục Chưa Kiểm Chứng

> **Cập nhật lần cuối:** 2026-12-28 (21:10)
>
> **Quy tắc file này:** Theo dõi các lỗi đã biết, rủi ro bảo mật và phần chưa test thật. **Xóa ngay** mục nào đã xử lý + xác minh xong; **không tự ý sửa ngoài phạm vi task** trừ khi chủ dự án yêu cầu. Giữ **≤ 120 dòng**.

---

## 1. Ưu Tiên Cao (Bảo Mật & Dữ Liệu Cloud)

1. **[Supabase Cloud — Cảnh báo Security Advisor còn mở]** Trên project `vvholtqyeyvvgcjyfsqq`: (a) extension `vector` nằm trong schema `public`; (b) hàm `rls_auto_enable` có sẵn; (c) các hàm `SECURITY DEFINER` cấp cho `authenticated` (các hàm trong `migration_2026_11_25_phase1_sync.sql` đang dùng `SET search_path = public` thay vì `''`); (d) bảo vệ mật khẩu bị lộ. Cần rà soát trước khi nạp dữ liệu sinh trắc học thật.
2. **[Auth Production — Chưa xác minh `Redirect URLs` & email thật trên Vercel]** Chưa kiểm tra `Supabase Auth > URL Configuration > Redirect URLs` với `https://faceid-admin.vercel.app/` và chưa thử đặt lại mật khẩu thật qua email trên tên miền production.

---

## 2. Ưu Tiên Trung Bình (Pha 1 Web Admin, Nghiệp Vụ & Thực Nghiệm Pha 2)

3. **[Web Admin — Các mục Pha 1 & Pha 2 còn lại (tiến độ QA cục bộ)]** Theo checklist 27/12 trong `nhật ký dự án.txt`:
   - *Pha 1 còn lại:* Mục 8 (Dashboard + thống kê 3 góc nhìn & xuất CSV/Excel Web).
   - Mục 5 đã đạt QA cục bộ, chờ áp dụng `teacher_permissions.sql` sau `session_admin.sql`. Mục 9 đã đạt QA cục bộ trên web chung. Mục 6 đã có giao diện liên kết UUID ở QA cục bộ. Mục 7.1 đã đạt QA cục bộ. Cần áp dụng account_admin.sql, admin_audit.sql, audit_scope.sql và rà cấu hình đăng ký công khai trước khi triển khai. Cần kiểm tra RLS trên môi trường đích trước khi triển khai.
   - *Pha 2:* Mục 11–14 (đăng ký mặt qua FastAPI + Runtime Backend URL `dev_admin`, SV tự nộp chờ duyệt, màn duyệt `v_yeu_cau_khuon_mat_an_toan`, xem `NhatKyXacThuc`).
4. **[Triển khai Ca học]** Đã kiểm tra quy tắc lịch ở QA cục bộ. Cần rà lịch cũ thiếu giờ kết thúc và xung đột tồn tại trước khi áp dụng `FaceID-Database/session_admin.sql` trên Cloud. Chưa cập nhật Vercel.
5. **[AI Core & Anti-spoofing (Pha 2) — Dữ liệu thực nghiệm & audit chưa đủ]**
   - Hiệu chỉnh PAD (`tools/pad_calibration.py`) mới có 4 lượt thăm dò trên DroidCam (`live` 2, `screen` 1, `replay` 1) — **chưa có lượt `print` (ảnh in giấy)**, chưa đủ cỡ mẫu nhiều người/nhiều ánh sáng và chưa đo độc lập để đổi ngưỡng khỏi mặc định (`PAD=0.5`, `NGUONG_KHOP=0.4`, `FACE_LIVENESS=off`).
   - `diem_song` đã được kiểm thử trên PostgreSQL tạm. Nhật ký chỉ ghi các sự kiện xác thực, không ghi từng khung đang chờ động tác. Dùng công cụ đo PAD để phân tích đủ các khung.
   - Chưa chạy e2e 1:N trực tuyến (`DroidCam/Webcam → AI Core → hàng chờ → chốt ca`) bằng tài khoản `giang_vien` QA thật; cần chốt lâu dài field `embedding` vs `vector` (đang cô lập ở `ai_core_client.py`).
6. **[Web Admin & SQL — Chi tiết biên nhỏ]**
   - Ô tìm kiếm ở Sổ điểm danh (`main.js`) và Lớp học (`classroom.js:90`) chưa bỏ dấu tiếng Việt (lệch với `students.js` và `teachers.js`); `students.js:35-36` còn 2 dòng `aria-pressed` thừa.
   - `startAuth()` (`main.js`) mới đọc `#hash` (Implicit), chưa xử lý `?code=` (PKCE).
   - `migration_admin_from_8.psql`, `student_admin.sql`, `teacher_admin.sql`, `class_admin.sql` chưa có `NOTIFY pgrst, 'reload schema';` ở cuối file; chưa xuất snapshot JSON mới của Cloud sau 27/12 (`schema_supabase_20261226.json` là bản 8 bảng cũ).

---

## 3. Tạm Thời / Dọn Dẹp Về Sau

7. **[Tài liệu — Xác minh file Word bị xóa]** Commit `ddeadcf` đã xóa `docs/Mẫu 5 - Thuyết minh đề tài NCKH SV.docx` (73 KB); cần xác nhận với đồng đội xem cố tình dọn hay cần khôi phục từ `fa079be`.
8. **[Offline SQLite — Chưa nối GUI]** `FaceID-Client/local_attendance_core.py` đạt 6/6 unit test nhưng chưa ghép vào `main_window.py` và chưa có luồng đồng bộ lên server (cũng chưa có lọc chất lượng ảnh/PAD như nhánh online).
9. **[Cấu hình local]** `FaceID-Backend/db.py` giữ mặc định `DB_PORT = "5433"` (Postgres native), còn `FaceID-Database/docker-compose.yml` map `5434` (`attendance_db`); khi chạy Docker Compose hoặc Supabase cần đặt biến `DB_*` (và `DB_SSLMODE`/`PGSSLMODE=require` cho Supabase).
