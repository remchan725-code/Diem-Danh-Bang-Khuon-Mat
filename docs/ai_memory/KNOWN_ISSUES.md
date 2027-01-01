# KNOWN_ISSUES — Lỗi Biên, Nợ Kỹ Thuật & Mục Chưa Kiểm Chứng

> **Cập nhật lần cuối:** 2027-01-01 (21:15, đồng bộ tới commit `a6df419` — Mục `11.1–11.13`)
>
> **Quy tắc file này:** Theo dõi các lỗi đã biết, rủi ro bảo mật và phần chưa test thật. **Xóa ngay** mục nào đã xử lý + xác minh xong; **không tự ý sửa ngoài phạm vi task** trừ khi chủ dự án yêu cầu. Giữ **≤ 120 dòng**.

---

## 1. Ưu Tiên Cao (Bảo Mật, Production & Thực Nghiệm Pha 2)

1. **[Supabase Cloud — Cảnh báo Security Advisor còn mở]** Trên project `vvholtqyeyvvgcjyfsqq`: (a) extension `vector` nằm trong schema `public`; (b) hàm `rls_auto_enable` có sẵn; (c) một số hàm `SECURITY DEFINER` trong `migration_2026_11_25_phase1_sync.sql` dùng `SET search_path = public` thay vì `''`; (d) chặn mật khẩu rò rỉ yêu cầu gói Pro (dự án đang Free). Cần rà trước khi nạp rộng dữ liệu sinh trắc học thật.
2. **[Production & 4 Gói Nâng Cấp Chờ Trên `main` — Bị Chặn Bởi Mục 10.2]**
   - Production ghim sạch tại `260cef2` (Mục 10) với `Ignored Build Step` chặn auto-deploy từ `main`. Tuy nhiên `main` hiện đi trước Production **4 gói nâng cấp lớn**: (1) **Mục 10.1** (`biometric_privacy.sql`, `biometric_schedule.sql`), (2) **Liên kết Email** (`link_auth_email.sql`), (3) **Mục 14** (`auth_logs.sql`), và (4) **Mục 11.8–11.13** (`migration_teacher_sessions.sql`, `web_security.sql` + `pgrst.db_pre_request = 'faceid_security.guard'` + tùy chọn `security_maintenance_role.sql`/`security_schedule.sql`). **Cấm phát hành Web trước SQL/guard** (xem `docs/bao-mat-phien.md` và `check_web_contract.sql`).
   - **Mục 10.2 đang tạm dừng trước sao lưu thật** vì chưa có mật khẩu DB và chưa xác minh `FERNET_KEY` gốc cho 2 mẫu khuôn mặt thật trên Cloud.
   - Chưa thử gửi email mời/khôi phục thật, nộp/duyệt mẫu thật từ thiết bị ngoài, đủ 3 vai trò thật trên `https://diem-danh-bang-khuon-mat.vercel.app/`, hoặc xác minh quyền vai trò kết nối máy chủ thật ngoài Docker (Docker QA dùng chủ sở hữu DB).
3. **[PAD Thực Nghiệm — Tụt điểm `live` trên `Web Camera` & thiếu nhóm mẫu]**
   - Trong `face-lab/pad_trials.jsonl` máy Nam hiện có 6 lượt `Web Camera` (đều gắn nhãn ánh sáng `unknown`): **3/5 lượt `live` bị chặn nhầm ở ngưỡng `0.50`**, trong đó 2 lượt mới nhất (`8d4f5d`) chỉ đạt max `0.110` và `0.208` (đã xác minh không do GPU vì lệch CUDA vs CPU chỉ `9.31e-9`). Cần đo có kiểm soát theo ánh sáng (`Đủ sáng`/`Thiếu sáng`/`Ngược sáng`).
   - Cả hai máy vẫn **chưa có lượt `print` (ảnh in giấy)** và máy Nam chưa có `replay`; chưa đủ cỡ mẫu đa người độc lập để đổi ngưỡng khỏi mặc định (`PAD=0.5`, `NGUONG_KHOP=0.4`, `FACE_LIVENESS=off`).

---

## 2. Ưu Tiên Trung Bình (Hiệu Năng, Độ Tin Cậy & Kiểm Chứng Thực Tế)

4. **[Tải GPU 15 Phút, Camera Thật & Mục 11.14 Bảo Trì Phiên]**
   - **Quá nhiệt GPU máy Đức (Mục 11.1, `docs/thu-tai-gpu.md`):** Thử tải AI thật trên GTX 1060 phải dừng ở `85°C` (liên tục 8 máy, `300,7s`) và tự dừng ở `78°C` (giới hạn nhịp, giây `466,87` ngay khi lên 16 máy); driver báo quạt `0%` suốt lượt đo → **chưa đạt 15 phút 16 máy liên tục**, cần kiểm tra phần cứng tản nhiệt máy Đức và đo đối chiếu CUDA trên RTX 2060 SUPER máy Nam.
   - **Mục 11.14 chưa thực hiện:** Bảo trì phiên tự động (`faceid_security.maintain()` trên `200.000` dòng) mới đo trên Docker `tmpfs` cô lập; **chưa đo ảnh hưởng tới độ trễ điểm danh đồng thời** và **chưa thử phục hồi sau khởi động lại PostgreSQL có lưu trữ bền vững** hay bật `pg_cron` ngoài Docker.
   - **Chưa test thiết bị/Auth thật:** Chưa thử webcam vật lý cho `capture.js` mới, chưa chạy e2e 1:N với camera + Supabase Auth QA thật trên 2 máy vật lý, chưa rõ nguyên nhân gốc lỗi `503` sau `78s` khi tắt `FACE_SCAN_POOL_SIZE`, và cần chốt lâu dài hợp đồng field `embedding` vs `vector` (hiện cô lập tại `ai_core_client.py`).
5. **[Đo tải Web Production]** Đo tải 10.000 dòng Mục 8–9 đã đạt trên Docker cục bộ với 1 người dùng tuần tự; chưa đo đa người dùng đồng thời hoặc độ trễ thực trên Supabase Cloud.
6. **[Web Admin & SQL — Chi tiết biên nhỏ]**
   - Ô tìm kiếm ở Sổ điểm danh (`main.js`) và Lớp học (`classroom.js`) chưa bỏ dấu tiếng Việt (lệch với `students.js`/`teachers.js`); `students.js` còn vài thuộc tính `aria-pressed` thừa.
   - `startAuth()` (`main.js`) mới đọc `#hash` (Implicit), chưa xử lý `?code=` (PKCE).
   - Chưa xuất snapshot JSON mới của Cloud sau migration `20261229102514` + `face_submit.sql`.

---

## 3. Tạm Thời / Dọn Dẹp Về Sau

7. **[Tài liệu — Xác minh file Word bị xóa]** Commit `ddeadcf` đã xóa `docs/Mẫu 5 - Thuyết minh đề tài NCKH SV.docx` (73 KB); cần xác nhận với đồng đội xem cố tình dọn hay cần khôi phục từ `fa079be`.
8. **[Offline SQLite — Giới hạn phía Backend & chống giả mạo]** `FaceID-Client` đã nối hoàn chỉnh chế độ ngoại tuyến SQLite (2 lượt, mã hóa `LOCAL_FERNET_KEY`, đồng bộ vào `HangChoDiemDanh`, xóa cache, dừng đồng bộ khi phiên hết hiệu lực và hỗ trợ `--mock`). Hiện **Nhập mã SV ngoại tuyến** chạy ngay với Backend hiện có; riêng **Camera ngoại tuyến** chờ bổ sung endpoint có kiểm soát `/api/v1/lop-hoc/{lop_id}/offline-cache` ở `FaceID-Backend` và chưa tích hợp PAD/quay đầu.
9. **[Cấu hình local]** `FaceID-Backend/db.py` giữ mặc định `DB_PORT = "5433"`, còn `FaceID-Database/docker-compose.yml` map `5434` (`attendance_db`); khi chạy Docker Compose hoặc Supabase cần đặt biến `DB_*` (và `DB_SSLMODE`/`PGSSLMODE=require` cho Supabase). Nhánh `appmod/typescript-upgrade-20261229124232` trên remote cần dọn khi đã chắc chắn không dùng.
