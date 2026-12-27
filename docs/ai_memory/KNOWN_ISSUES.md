# KNOWN_ISSUES — Lỗi Biên, Nợ Kỹ Thuật & Mục Chưa Kiểm Chứng

> **Cập nhật lần cuối:** 2026-12-27 (22:30)
>
> **Quy tắc file này:** Theo dõi các lỗi đã biết, rủi ro bảo mật và phần chưa test thật. **Xóa ngay** mục nào đã xử lý + xác minh xong; **không tự ý sửa ngoài phạm vi task** trừ khi chủ dự án yêu cầu. Giữ **≤ 120 dòng**.

---

## 1. Ưu Tiên Cao (Bảo Mật & Dữ Liệu Cloud)

1. **[Backend — 4 API hồ sơ & khuôn mặt chưa gắn xác thực]** `POST /api/v1/dang-ky-sinh-vien`, `POST /api/v1/yeu-cau-khuon-mat`, `PUT /api/v1/sinh-vien/{id}/khuon-mat`, `DELETE /api/v1/sinh-vien/{id}` trong `FaceID-Backend/main.py` chưa có `Depends(...)` kiểm tra vai trò; riêng `DELETE` kiểm tra lỏng hơn `rpc_quan_ly_sinh_vien` và không ghi `NhatKyQuanTri`. Không mở FastAPI ra mạng công khai trước khi khóa 4 route này.
2. **[Supabase Cloud — Cảnh báo Security Advisor còn mở]** Trên project `vvholtqyeyvvgcjyfsqq`: (a) extension `vector` nằm trong schema `public`; (b) hàm `rls_auto_enable` có sẵn; (c) các hàm `SECURITY DEFINER` cấp cho `authenticated` (các hàm trong `migration_2026_11_25_phase1_sync.sql` đang dùng `SET search_path = public` thay vì `''`); (d) bảo vệ mật khẩu bị lộ. Cần rà soát trước khi nạp dữ liệu sinh trắc học thật.
3. **[Auth Production — Chưa xác minh `Redirect URLs` & email thật trên Vercel]** Chưa kiểm tra `Supabase Auth > URL Configuration > Redirect URLs` với `https://faceid-admin.vercel.app/` và chưa thử đặt lại mật khẩu thật qua email trên tên miền production.

---

## 2. Ưu Tiên Trung Bình (Pha 1 Web Admin, Nghiệp Vụ & Kiểm Thử Tích Hợp)

4. **[Web Admin — Các mục Pha 1 & Pha 2 còn lại (đã xong Mục 1, 2, 4 và phần GV của Mục 6)]** Theo checklist 27/12 trong `nhật ký dự án.txt`:
   - *Pha 1 còn lại:* Mục 3 (**tab Ca học** — tạo/xóa + `phong_hoc`/`hinh_thuc`/`loai_ca`/`DotDiemDanh`), Mục 5 (công tắc `CauHinhQuyenGiangVien`), Mục 6 phần còn lại (tài khoản `sinh_vien`/admin & liên kết `SinhVien.user_id`), Mục 7 (xem `NhatKyQuanTri`), Mục 8 (Dashboard + thống kê 3 góc nhìn & xuất CSV/Excel Web), Mục 9 (cổng `sinh_vien`, `data.js` đang chặn).
   - *Pha 2:* Mục 11–14 (đăng ký mặt qua FastAPI + Runtime Backend URL `dev_admin`, SV tự nộp chờ duyệt, màn duyệt `v_yeu_cau_khuon_mat_an_toan`, xem `NhatKyXacThuc`).
5. **[Nghiệp vụ — Các quy tắc cần chốt trước khi làm tiếp]**
   - `rpc_doi_ca_hoc` & tạo ca mới: cần chốt quy tắc lịch trong quá khứ và 2 khoảng giờ giao nhau một phần (`docs/phan_quyen_giang_vien.md`).
   - `POST .../dot-diem-danh/{loai}/mo` (`FaceID-Backend/main.py`) vẫn cho mở lại đợt đã `'dong'`; nếu chốt lại lần 2 có thể ghi đè mất trạng thái `'tre'` đã điều chỉnh thủ công qua `rpc_dieu_chinh_diem_danh`.
6. **[Web Admin & SQL — Chi tiết biên nhỏ]**
   - Ô tìm kiếm ở Sổ điểm danh (`main.js`) và Lớp học (`classroom.js:90`) chưa bỏ dấu tiếng Việt (lệch với `students.js` và `teachers.js`); `students.js:35-36` còn 2 dòng `aria-pressed` thừa.
   - `startAuth()` (`main.js`) mới đọc `#hash` (Implicit), chưa xử lý `?code=` (PKCE).
   - `migration_admin_from_8.psql`, `student_admin.sql`, `teacher_admin.sql`, `class_admin.sql` chưa có `NOTIFY pgrst, 'reload schema';` ở cuối file.
7. **[Kiểm thử — Chưa chạy e2e Cloud & AI Core thật]** Chưa thử đăng nhập thật Cloud + luồng `DroidCam → AI Core → Backend` (cần tạo tài khoản `giang_vien` + phân công lớp vì `teacher_auth.py` trả 403 cho `dev_admin`). Chưa xuất snapshot JSON mới của Cloud sau khi deploy các migration ngày 27/12 (`schema_supabase_20261226.json` là bản 8 bảng cũ).
8. **[AI Core — Độ chính xác, chất lượng ảnh & Liveness (Pha 2)]** Ngưỡng `NGUONG_KHOP = 0.4` chưa hiệu chỉnh bằng thực nghiệm; chưa lọc ảnh mờ/lỗi & hiển thị đủ 3 trạng thái phản hồi; chưa tích hợp Liveness Detection (`diem_song` trống); cần chốt lâu dài field `embedding` vs `vector` (đang cô lập ở `ai_core_client.py`).

---

## 3. Tạm Thời / Dọn Dẹp Về Sau

9. **[Tài liệu — Xác minh file Word bị xóa]** Commit `ddeadcf` đã xóa `docs/Mẫu 5 - Thuyết minh đề tài NCKH SV.docx` (73 KB); cần xác nhận với đồng đội xem cố tình dọn hay cần khôi phục từ `fa079be`.
10. **[Client — Mock & text cũ]** `FaceID-Client/mock_api_client.py` chưa trả `da_chot`/`dau_gio`/`cuoi_gio` cho `ManHinhTongKet` (chạy `--mock` luôn hiện "Kết quả tạm thời" và khóa nút Xuất CSV); dòng chữ ở `ManHinhBatDauCa` vẫn ghi *"tính năng web chưa được tích hợp"*.
11. **[Offline SQLite — Chưa nối GUI]** `FaceID-Client/local_attendance_core.py` đạt 6/6 unit test nhưng chưa ghép vào `main_window.py` và chưa có luồng đồng bộ lên server.
12. **[Cấu hình local]** `FaceID-Backend/db.py` mặc định `DB_PORT = "5433"` trong khi `FaceID-Database/docker-compose.yml` map `5434`.
