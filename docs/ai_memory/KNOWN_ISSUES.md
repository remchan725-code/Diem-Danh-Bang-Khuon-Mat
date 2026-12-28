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

3. **[Web Admin — Các mục Pha 1 & Pha 2 còn lại (đã xong Mục 1, 2, 4 và phần GV của Mục 6)]** Theo checklist 27/12 trong `nhật ký dự án.txt`:
   - *Pha 1 còn lại:* Mục 3 (**tab Ca học** — tạo/xóa + `phong_hoc`/`hinh_thuc`/`loai_ca`/`DotDiemDanh`), Mục 5 (công tắc `CauHinhQuyenGiangVien`), Mục 6 phần còn lại (tài khoản `sinh_vien`/admin & liên kết `SinhVien.user_id`), Mục 7 (xem `NhatKyQuanTri`), Mục 8 (Dashboard + thống kê 3 góc nhìn & xuất CSV/Excel Web), Mục 9 (cổng `sinh_vien`, `data.js` đang chặn).
   - *Pha 2:* Mục 11–14 (đăng ký mặt qua FastAPI + Runtime Backend URL `dev_admin`, SV tự nộp chờ duyệt, màn duyệt `v_yeu_cau_khuon_mat_an_toan`, xem `NhatKyXacThuc`).
4. **[Nghiệp vụ — Quy tắc Ca học cần chốt trước khi làm Mục 3]** `rpc_doi_ca_hoc` & tạo ca mới cần chốt quy tắc lịch trong quá khứ và 2 khoảng giờ giao nhau một phần (`docs/phan_quyen_giang_vien.md`).
5. **[AI Core & Anti-spoofing (Pha 2) — Dữ liệu thực nghiệm & audit chưa đủ]**
   - Hiệu chỉnh PAD (`tools/pad_calibration.py`) mới có 4 lượt thăm dò trên DroidCam (`live` 2, `screen` 1, `replay` 1) — **chưa có lượt `print` (ảnh in giấy)**, chưa đủ cỡ mẫu nhiều người/nhiều ánh sáng và chưa đo độc lập để đổi ngưỡng khỏi mặc định (`PAD=0.5`, `NGUONG_KHOP=0.4`, `FACE_LIVENESS=off`).
   - `FaceID-Backend/main.py` (`ghi_audit_log`) chưa truyền `face.get("pad_real")` vào cột `NhatKyXacThuc.diem_song` khi bật `passive`/`hybrid`.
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
