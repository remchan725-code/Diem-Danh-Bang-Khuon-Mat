# KNOWN_ISSUES — Lỗi Biên, Nợ Kỹ Thuật & Mục Chưa Kiểm Chứng

> **Cập nhật lần cuối:** 2027-01-01 (20:15, nối offline SQLite vào PyQt Client)
>
> **Quy tắc file này:** Theo dõi các lỗi đã biết, rủi ro bảo mật và phần chưa test thật. **Xóa ngay** mục nào đã xử lý + xác minh xong; **không tự ý sửa ngoài phạm vi task** trừ khi chủ dự án yêu cầu. Giữ **≤ 120 dòng**.

---

## 1. Ưu Tiên Cao (Bảo Mật, Production & Thực Nghiệm Pha 2)

1. **[Supabase Cloud — Cảnh báo Security Advisor còn mở]** Trên project `vvholtqyeyvvgcjyfsqq`: (a) extension `vector` nằm trong schema `public`; (b) hàm `rls_auto_enable` có sẵn; (c) một số hàm `SECURITY DEFINER` trong `migration_2026_11_25_phase1_sync.sql` dùng `SET search_path = public` thay vì `''`; (d) tính năng chặn mật khẩu rò rỉ yêu cầu gói Pro (dự án đang Free). Cần rà trước khi nạp rộng dữ liệu sinh trắc học thật.
2. **[Production & Mục 10.1 / 10.2 — Đang tạm dừng trước sao lưu thật]**
   - Production đã khôi phục sạch về `260cef2` và bật `Ignored Build Step` chặn auto-deploy từ `main`; tuy nhiên **`main` vẫn mang giao thức Mục 10.1 + `link_auth_email.sql`**, nên redeploy/promote thủ công vẫn bắt buộc chạy `FaceID-Database/check_web_contract.sql` trước.
   - Cloud hiện có 3 tài khoản và 2 mẫu khuôn mặt thật (`vector_tho` + bản mã), đã xác định Session Pooler `aws-0-ap-northeast-1.pooler.supabase.com:5432`, có sẵn `tools/backup_window.py`, nhưng **đang tạm dừng Mục 10.2** vì chưa có mật khẩu DB và chưa xác minh `FERNET_KEY` gốc.
   - Chưa thử gửi email mời/khôi phục thật, nộp/duyệt mẫu thật từ thiết bị ngoài và đủ 3 vai trò thật trên `https://diem-danh-bang-khuon-mat.vercel.app/`.
3. **[PAD Thực Nghiệm — Tụt điểm `live` trên `Web Camera` & thiếu nhóm mẫu]**
   - Trong `face-lab/pad_trials.jsonl` máy Nam hiện có 6 lượt `Web Camera` (đều gắn nhãn ánh sáng `unknown`): **3/5 lượt `live` bị chặn nhầm ở ngưỡng `0.50`**, trong đó 2 lượt mới nhất (`8d4f5d`) chỉ đạt max `0.110` và `0.208` (đã xác minh không do GPU vì lệch CUDA vs CPU chỉ `9.31e-9`). Cần đo có kiểm soát theo ánh sáng (`Đủ sáng`/`Thiếu sáng`/`Ngược sáng`).
   - Cả hai máy vẫn **chưa có lượt `print` (ảnh in giấy)** và máy Nam chưa có `replay`; chưa đủ cỡ mẫu đa người độc lập để đổi ngưỡng khỏi mặc định (`PAD=0.5`, `NGUONG_KHOP=0.4`, `FACE_LIVENESS=off`).

---

## 2. Ưu Tiên Trung Bình (Pha 2 Hoàn Thiện, Hiệu Năng & Chi Tiết Biên)

4. **[Pha 2 — Kiểm chứng camera thật, tải GPU dài hạn & màn hình nhật ký xác thực]**
   - Đã đạt kiểm thử 1:N đồng thời và thử tải `900s` (`67.528` req AI giả lập) + `60s` AI thật trên Docker, nhưng **chưa thử webcam vật lý** cho bản sửa `capture.js` (Mục 10), **chưa chạy e2e 1:N với camera & tài khoản GV QA thật**, và **chưa đo tải kết hợp GPU 15 phút (8–16 máy) + độ trễ mạng thực** (chưa rõ nguyên nhân gốc lỗi 503 sau `78s` khi tắt `FACE_SCAN_POOL_SIZE`).
   - Mục 14 (xem `NhatKyXacThuc` qua `auth_logs.sql` + `auth_logs.js`) đã hoàn tất cục bộ và đạt Edge smoke `1366/375px`; cần chạy nghiệm thu SQL/Auth trên Docker (`tests/admin_functions.psql`, `npm run test:auth`, `qa_biometrics.ps1`) và áp `auth_logs.sql` lên đích trước khi phát hành. Cần chốt lâu dài hợp đồng field `embedding` vs `vector` (hiện cô lập ở `ai_core_client.py`).
5. **[Đo tải Web Production]** Đo tải 10.000 dòng Mục 8–9 đã đạt trên Docker cục bộ với 1 người dùng tuần tự; chưa đo đa người dùng đồng thời hoặc độ trễ thực trên Supabase Cloud.
6. **[Web Admin & SQL — Chi tiết biên nhỏ]**
   - Ô tìm kiếm ở Sổ điểm danh (`main.js`) và Lớp học (`classroom.js`) chưa bỏ dấu tiếng Việt (lệch với `students.js`/`teachers.js`); `students.js` còn vài thuộc tính `aria-pressed` thừa.
   - `startAuth()` (`main.js`) mới đọc `#hash` (Implicit), chưa xử lý `?code=` (PKCE).
   - Chưa xuất snapshot JSON mới của Cloud sau migration `20261229102514` + `face_submit.sql`.

---

## 3. Tạm Thời / Dọn Dẹp Về Sau

7. **[Tài liệu — Xác minh file Word bị xóa]** Commit `ddeadcf` đã xóa `docs/Mẫu 5 - Thuyết minh đề tài NCKH SV.docx` (73 KB); cần xác nhận với đồng đội xem cố tình dọn hay cần khôi phục từ `fa079be`.
8. **[Offline SQLite — Giới hạn phía Backend & chống giả mạo]** `FaceID-Client` đã nối hoàn chỉnh chế độ ngoại tuyến SQLite (2 lượt, mã hóa `LOCAL_FERNET_KEY`, đồng bộ vào `HangChoDiemDanh`, xóa cache và hỗ trợ `--mock`). Hiện **Nhập mã SV ngoại tuyến** chạy ngay với Backend hiện có; riêng **Camera ngoại tuyến** chờ bổ sung endpoint có kiểm soát `/api/v1/lop-hoc/{lop_id}/offline-cache` ở `FaceID-Backend` (chưa đụng Backend để tránh xung đột với đồng đội) và chế độ offline chưa tích hợp chống giả mạo PAD/quay đầu.
9. **[Cấu hình local]** `FaceID-Backend/db.py` giữ mặc định `DB_PORT = "5433"`, còn `FaceID-Database/docker-compose.yml` map `5434` (`attendance_db`); khi chạy Docker Compose hoặc Supabase cần đặt biến `DB_*` (và `DB_SSLMODE`/`PGSSLMODE=require` cho Supabase). Nhánh `appmod/typescript-upgrade-20261229124232` trên remote cần dọn khi đã chắc chắn không dùng.
