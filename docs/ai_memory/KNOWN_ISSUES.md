# KNOWN_ISSUES — Lỗi Biên, Nợ Kỹ Thuật & Mục Chưa Kiểm Chứng

> **Cập nhật lần cuối:** 2026-12-27
>
> **Quy tắc file này:** Theo dõi các lỗi đã biết, rủi ro bảo mật và phần chưa test thật. **Xóa ngay** mục nào đã xử lý + xác minh xong; **không tự ý sửa ngoài phạm vi task** trừ khi chủ dự án yêu cầu. Giữ **≤ 120 dòng**.

---

## 1. Ưu Tiên Cao (Bug Thật & Bảo Mật)

1. **[Backend — Bug 503 khi gặp người lạ qua camera]** Trong `FaceID-Backend/main.py` (`POST /api/v1/diem-danh`), khi `khoang_cach > NGUONG_KHOP` (`"khong_du_giong"` → `ket_qua = 'tu_choi'`), code gọi `ghi_audit_log(..., ly_do=None)` nên vi phạm ràng buộc `chk_ly_do_tu_choi` (`ket_qua <> 'tu_choi' OR ly_do_tu_choi IS NOT NULL`) của `NhatKyXacThuc`. Đồng thời khối `except` có **2 nhánh `except pg_errors.IntegrityError` trùng lặp** (nhánh trên trả HTTP 503). Hậu quả: chỉ cần 1 mặt lạ xuất hiện là cả frame rollback và báo 503.
2. **[Backend — 4 API hồ sơ & khuôn mặt chưa gắn xác thực]** `POST /api/v1/dang-ky-sinh-vien`, `POST /api/v1/yeu-cau-khuon-mat`, `PUT /api/v1/sinh-vien/{id}/khuon-mat`, `DELETE /api/v1/sinh-vien/{id}` trong `FaceID-Backend/main.py` chưa có `Depends(...)` kiểm tra vai trò; riêng `DELETE` kiểm tra điều kiện lỏng hơn `rpc_quan_ly_sinh_vien` và không ghi `NhatKyQuanTri`. Không mở FastAPI ra mạng công khai trước khi khóa 4 route này.
3. **[Supabase Cloud — Cảnh báo Security Advisor còn mở]** Trên project `vvholtqyeyvvgcjyfsqq`: (a) extension `vector` nằm trong schema `public`; (b) hàm `rls_auto_enable` có sẵn; (c) các hàm `SECURITY DEFINER` cấp cho `authenticated` (các hàm tạo trong `migration_2026_11_25_phase1_sync.sql` đang dùng `SET search_path = public` thay vì `''`). Cần rà soát trước khi nạp dữ liệu sinh trắc học thật.

---

## 2. Ưu Tiên Trung Bình (Pha 1 Web Admin, Client & Kiểm Thử Tích Hợp)

4. **[Web Admin — Các tính năng Pha 1 & Pha 2 chưa có trên bản cải tổ mới]** Bản `FaceID-Administration/` mới mới có Login/Reset mật khẩu, Sổ điểm danh và tab Sinh viên (`dev_admin`). Còn thiếu theo prototype cũ & góp ý GVHD 19/11 (xem checklist 14 mục ngày 27/12 trong `nhật ký dự án.txt`):
   - *Pha 1:* Quản lý `LopHoc` (sửa/xóa an toàn), đa lớp `LopHoc_SinhVien` + quyền xem SV cho GV, quản lý `CaHoc` (tạo/xóa + `phong_hoc`/`DotDiemDanh`), `PhanCongGiangVien`, công tắc `CauHinhQuyenGiangVien`, `NguoiDungHeThong`, `NhatKyQuanTri`, Dashboard + thống kê & xuất CSV/Excel, vai trò `sinh_vien` (`data.js` đang chặn).
   - *Pha 2:* Modal đăng ký khuôn mặt qua FastAPI + Runtime Backend URL (`dev_admin`), SV tự nộp mặt chờ duyệt, màn duyệt `v_yeu_cau_khuon_mat_an_toan`, xem `NhatKyXacThuc`.
5. **[Client — Lỗi bắt exception & trạng thái mở lại lượt]**
   - `ManHinhBatDauCa.xuat_chuyen_can()` (`FaceID-Client/main_window.py`) chỉ bắt `(OSError, ValueError)` nên sẽ không bắt được `RuntimeError` khi `api_client._api()` trả lỗi phiên 401/403/503.
   - `POST .../dot-diem-danh/{loai}/mo` trong `FaceID-Backend/main.py` vẫn cho mở lại đợt đã `'dong'`; nếu chốt lại lần 2 có thể ghi đè mất trạng thái `'tre'` đã điều chỉnh thủ công qua `rpc_dieu_chinh_diem_danh`.
6. **[Web Admin & SQL — Chi tiết biên nhỏ]**
   - Ô tìm kiếm ở tab Sổ điểm danh (`FaceID-Administration/main.js`) chưa bỏ dấu tiếng Việt (lệch với tab `Sinh viên`).
   - `startAuth()` (`FaceID-Administration/main.js`) mới đọc `#hash` (Implicit), chưa xử lý `?code=` (PKCE).
   - `rpc_doi_ca_hoc` chưa chặn lịch quá khứ và 2 khoảng giờ giao nhau một phần (đã ghi chú trong `docs/phan_quyen_giang_vien.md`).
   - `migration_admin_from_8.psql` và `student_admin.sql` chưa có `NOTIFY pgrst, 'reload schema';` ở cuối cùng sau khi nạp hàm mới.
7. **[Kiểm thử — Chưa chạy e2e Cloud & AI Core thật]** Chưa thử đăng nhập thật trên Cloud + luồng `DroidCam → AI Core → Backend` (lưu ý `teacher_auth.py` chỉ cho `vai_tro = 'giang_vien'` có phân công lớp, tài khoản `dev_admin` sẽ bị 403). Chưa xuất snapshot JSON mới của Cloud sau khi deploy 13 bảng ngày 27/12 (`schema_supabase_20261226.json` là bản 8 bảng cũ).
8. **[AI Core — Độ chính xác, chất lượng ảnh & Liveness (Pha 2)]** Ngưỡng `NGUONG_KHOP = 0.4` chưa hiệu chỉnh bằng thực nghiệm; chưa lọc ảnh mờ/lỗi & hiển thị đủ 3 trạng thái phản hồi; chưa tích hợp Liveness Detection (`diem_song` đang trống); vẫn cần chốt thống nhất lâu dài field `embedding` vs `vector` (đang cô lập ở `ai_core_client.py`).

---

## 3. Tạm Thời / Dọn Dẹp Về Sau

9. **[Client — Mock & text cũ]** `FaceID-Client/mock_api_client.py` chưa trả `da_chot`/`dau_gio`/`cuoi_gio` cho `ManHinhTongKet` (chạy `--mock` luôn hiện "Kết quả tạm thời" và khóa nút Xuất CSV); dòng chữ ở `ManHinhBatDauCa` vẫn ghi *"tính năng web chưa được tích hợp"*.
10. **[Offline SQLite — Chưa nối GUI]** `FaceID-Client/local_attendance_core.py` đạt 6/6 unit test nhưng chưa ghép vào `main_window.py` và chưa có cơ chế đồng bộ lên server.
11. **[Cấu hình & file cục bộ]** `FaceID-Backend/db.py` mặc định `DB_PORT = "5433"` trong khi `FaceID-Database/docker-compose.yml` map `5434`; trên máy local có `FaceID-Administration-Old/` (untracked, chỉ để tham chiếu — cấm commit), `Diem-Danh-Bang-Khuon-Mat.zip`, `.postman/`, `postman/`.
