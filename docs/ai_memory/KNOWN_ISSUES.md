# KNOWN_ISSUES — Lỗi Biên, Nợ Kỹ Thuật & Mục Chưa Kiểm Chứng

> **Cập nhật lần cuối:** 2026-12-26  
> **Quy tắc file này:** Theo dõi các lỗi đã biết, rủi ro bảo mật và phần chưa test thật. **Xóa ngay** mục nào đã xử lý + xác minh xong; **không tự ý sửa ngoài phạm vi task** trừ khi chủ dự án yêu cầu. Giữ **≤ 120 dòng**.

---

## 1. Ưu Tiên Cao (Ảnh Hưởng Trực Tiếp Đến Pha 1 & Bảo Mật)

1. **[Môi trường — Lệch project Supabase giữa 2 thành viên]** Nhật ký ngày 24/12 ghi nhận project Supabase mà đồng đội kiểm tra thiếu `NguoiDungHeThong`, `SinhVien.khoa`, `CaHoc.phong_hoc`, `LopHoc_SinhVien`, trong khi project Supabase chính đã chụp `schema_supabase_snapshot.json` (25/11) đã có đủ 13 bảng + RLS/RPC. Cần thống nhất dùng chung **1 project Supabase thử nghiệm duy nhất**.
2. **[Backend — Lỗi biên hàng chờ trùng & race ở nhánh Camera]** Nhánh mới `POST /api/v1/diem-danh/ma-sv` đã xử lý chuẩn (`FOR SHARE OF d` + `ON CONFLICT ... DO NOTHING RETURNING id`), nhưng nhánh camera `POST /api/v1/diem-danh` trong `FaceID-Backend/main.py` vẫn dùng `ON CONFLICT DO NOTHING` (không vào nhánh `UniqueViolation`) và chưa khóa `FOR SHARE` khi kiểm tra `DotDiemDanh`, cộng thêm 2 nhánh `except IntegrityError` trùng lặp.
3. **[Backend — Chưa xác thực JWT]** `FaceID-Backend/main.py` đã bật CORS nhưng **chưa xác minh chữ ký JWT Supabase (JWKS)** và chưa kiểm tra phân quyền server-side (kể cả `POST /api/v1/diem-danh/ma-sv` và `giang_vien_id` ở endpoint mở lượt). Tham khảo mẫu `FASTAPI_AUTH_DIFF` trong `FaceID-Administration/src/lib/sqlScripts.ts`.
4. **[Nghiệp vụ — Quy tắc trạng thái 2 lượt]** Chưa chốt quy tắc cuối cùng cho `LichSuDiemDanh.trang_thai` (`co_mat` / `tre` / `vang`) khi sinh viên chỉ có mặt 1 trong 2 lượt (`dau_gio` hoặc `cuoi_gio`).
5. **[Pha 1 — Hạng mục Web Admin còn thiếu theo góp ý GVHD 19/11]:**
   - Chưa có màn hình **Thống kê chuyên cần** (theo buổi, theo SV, theo lớp) và **xuất báo cáo CSV (UTF-8 BOM) / Excel (.xlsx)**.
   - `SessionsView` trên Web Admin cần đồng bộ hiển thị/tạo sửa `phong_hoc`, `hinh_thuc`, `loai_ca` và trạng thái mở/đóng `DotDiemDanh`.

---

## 2. Ưu Tiên Trung Bình (Pha 2 & Kiểm Thử Tích Hợp)

6. **[Kiểm thử — Chưa chạy e2e với Supabase & AI Core thật]** `POST /api/v1/diem-danh/ma-sv` đã qua test `TestClient` + PostgreSQL local thật, nhưng luồng trọn vẹn **PyQt → FastAPI → Supabase** (AI Core tắt), nhánh camera/AI Core, và kiểm thử Live 4 vai trò Web Admin trên Supabase vẫn chưa chạy. Chưa có bộ pytest tích hợp cố định trong `tests/`.
7. **[Client — Network call trên main thread Qt]** `ManHinhDiemDanhLive.gui_ma()` trong `FaceID-Client/main_window.py` gọi `api_client.gui_ma_sv(...)` đồng bộ (`timeout=5s`) trực tiếp trên main Qt thread — có thể làm khựng UI khi gọi qua mạng/cloud chậm; nên chuyển sang `QThread`.
8. **[AI Core — Độ chính xác, chất lượng ảnh & Liveness]**
   - Ngưỡng `NGUONG_KHOP = 0.4` mới là giá trị khởi đầu, cần benchmark bằng dữ liệu khuôn mặt sinh viên Học viện thật (ưu tiên đúng người + từ chối người lạ trước độ trễ).
   - Cần bổ sung kiểm tra ảnh mờ/lỗi/ngược sáng và hiển thị đủ 3 trạng thái phản hồi trên `FaceID-Client` (*Điểm danh thành công* / *Không xác nhận được* / *Ảnh bị lỗi, mờ, chưa rõ*).
   - Chưa tích hợp mô hình **Liveness Detection / Anti-spoofing** (cột `NhatKyXacThuc.diem_song` đang trống).
9. **[Hợp đồng AI Core]** Vẫn cần 2 thành viên (Nam & Đức) thống nhất dứt điểm tên field `embedding` vs `vector` (hiện đang cô lập qua adapter `FaceID-Backend/ai_core_client.py`).

---

## 3. Tạm Thời / Dọn Dẹp Về Sau

10. **[Repo — File nhầm từ dự án khác]** `CODEX.md` (commit `a16e186`) hiện chứa quy ước cho dự án Java/Spring Boot/Maven (`pom.xml`, `mvn test`) — chủ dự án giữ lại để trao đổi với đồng đội trước khi xóa/sửa; tương tự với `.postman/resources.yaml` và `postman/globals/workspace.globals.yaml`.
11. **[Client — File mock tạm thời]** `FaceID-Client/mock_api_client.py` (kích hoạt bằng `--mock` hoặc `APP_MOCK=true`, chưa có `gui_ma_sv`) chỉ phục vụ demo giao diện khi chưa có Backend; cần gỡ hoặc tách rõ sau khi chạy tích hợp ổn định.
12. **[Offline SQLite — Chưa nối GUI]** `FaceID-Client/local_attendance_core.py` đã qua 6/6 unit test độc lập nhưng chưa ghép vào `main_window.py`, chưa có API tải roster/vector bảo mật và chưa có luồng đồng bộ lượt pending lên server.
13. **[Môi trường Docker Windows]** Chưa xác nhận lại lần chạy gần nhất của `FaceID-Database/docker-compose.yml` trên máy Windows dev (khi dùng DB local thay cho Supabase).
