# KNOWN_ISSUES — Lỗi Biên, Nợ Kỹ Thuật & Mục Chưa Kiểm Chứng

> **Cập nhật lần cuối:** 2026-12-31 (18:18, đã chặn build Git từ main trên Vercel)
>
> **Quy tắc file này:** Theo dõi các lỗi đã biết, rủi ro bảo mật và phần chưa test thật. **Xóa ngay** mục nào đã xử lý + xác minh xong; **không tự ý sửa ngoài phạm vi task** trừ khi chủ dự án yêu cầu. Giữ **≤ 120 dòng**.

---

## 1. Ưu Tiên Cao (Bảo Mật, Production & Thực Nghiệm Pha 2)

1. **[Supabase Cloud — Cảnh báo Security Advisor còn mở]** Trên project `vvholtqyeyvvgcjyfsqq`: (a) extension `vector` nằm trong schema `public`; (b) hàm `rls_auto_enable` có sẵn; (c) một số hàm `SECURITY DEFINER` trong `migration_2026_11_25_phase1_sync.sql` dùng `SET search_path = public` thay vì `''`; (d) tính năng chặn mật khẩu rò rỉ yêu cầu gói Pro (dự án đang Free). Cần rà trước khi nạp dữ liệu sinh trắc học thật.
2. **[Production & Mục 10.1 / 10.2 — KIỂM TRA TƯƠNG THÍCH TRƯỚC PHÁT HÀNH]**
   - Production hiện đã chạy Mục 10 (`face_submit.sql`) + ghi nhớ đăng nhập (`260cef2`), nhưng **chưa thử gửi email mời/khôi phục thật**, nộp/duyệt mẫu thật từ thiết bị ngoài và kiểm thử đủ 3 vai trò thật trên `https://diem-danh-bang-khuon-mat.vercel.app/`.
   - Đã xác nhận Vercel tự phát hành `400b7f9` có mã Mục 10.1 nhưng Supabase vẫn ở Mục 10. Đã triển khai lại `260cef2` lúc 31/12. **Main vẫn chứa giao thức mới.** Đã chặn build Git từ main bằng Ignored Build Step. Quy tắc chỉ kiểm tra nhánh. Redeploy thủ công, Promote hoặc CLI vẫn có thể phát hành mã chưa tương thích. Chưa thử push thật.
   - Chạy `FaceID-Database/check_web_contract.sql` chỉ đọc. Cloud ngày 31/12 đạt RPC Mục 10, thiếu RPC Mục 10.1 và liên kết email. Vẫn cần xác minh khóa Fernet, sao lưu và thử khôi phục thật theo Mục 10.2, kiểm tra cron và ba vai trò trước khi phát hành Mục 10.1.
3. **[PAD Thực Nghiệm — Tụt điểm `live` trên `Web Camera` & thiếu nhóm mẫu]**
   - Trong `face-lab/pad_trials.jsonl` máy Nam hiện có 6 lượt `Web Camera` (đều gắn nhãn ánh sáng `unknown`): **3/5 lượt `live` bị chặn nhầm ở ngưỡng `0.50`**, trong đó 2 lượt mới nhất (`8d4f5d`) chỉ đạt max `0.110` và `0.208` (đã xác minh không do GPU vì lệch CUDA vs CPU chỉ `9.31e-9`). Cần đo có kiểm soát theo ánh sáng (`Đủ sáng`/`Thiếu sáng`/`Ngược sáng`) để xác định nguyên nhân.
   - Cả hai máy vẫn **chưa có lượt `print` (ảnh in giấy)** và máy Nam chưa có `replay`; chưa đủ cỡ mẫu đa người độc lập để đổi ngưỡng khỏi mặc định (`PAD=0.5`, `NGUONG_KHOP=0.4`, `FACE_LIVENESS=off`).

---

## 2. Ưu Tiên Trung Bình (Pha 2 Hoàn Thiện & Chi Tiết Biên)

4. **[Pha 2 — Toàn tuyến 1:N & màn hình nhật ký xác thực]**
   - Chưa chạy kiểm thử e2e 1:N trực tuyến với **camera + AI Core + tài khoản `giang_vien` QA thật** (`Webcam/DroidCam → AI Core → Backend → HangChoDiemDanh → Chốt ca`) và đối chiếu thực tế `NhatKyXacThuc.diem_song` (mới kiểm thử 1:N với đầu ra AI mô phỏng trên Docker tạm).
   - Chưa có giao diện xem `NhatKyXacThuc` trên Web Admin (Mục 14 cũ); cần chốt lâu dài hợp đồng field `embedding` vs `vector` giữa AI Core và Backend (hiện cô lập ở `ai_core_client.py`).
5. **[Đo tải & thực tế Web Production]** Đo tải 10.000 dòng Mục 8–9 đã đạt trên Docker cục bộ với 1 người dùng tuần tự; chưa đo đa người dùng đồng thời hoặc độ trễ thực trên Supabase Cloud.
6. **[Web Admin & SQL — Chi tiết biên nhỏ]**
   - Ô tìm kiếm ở Sổ điểm danh (`main.js`) và Lớp học (`classroom.js`) chưa bỏ dấu tiếng Việt (lệch với `students.js`/`teachers.js`); `students.js` còn vài thuộc tính `aria-pressed` thừa.
   - `startAuth()` (`main.js`) mới đọc `#hash` (Implicit), chưa xử lý `?code=` (PKCE).
   - Chưa xuất snapshot JSON mới của Cloud sau migration `20261229102514` (`schema_supabase_20261226.json` là bản 8 bảng cũ).

---

## 3. Tạm Thời / Dọn Dẹp Về Sau

7. **[Tài liệu — Xác minh file Word bị xóa]** Commit `ddeadcf` đã xóa `docs/Mẫu 5 - Thuyết minh đề tài NCKH SV.docx` (73 KB); cần xác nhận với đồng đội xem cố tình dọn hay cần khôi phục từ `fa079be`.
8. **[Offline SQLite — Chưa nối GUI]** `FaceID-Client/local_attendance_core.py` đạt 6/6 unit test nhưng chưa ghép vào `main_window.py` và chưa có luồng đồng bộ lên server (cũng chưa có lọc chất lượng ảnh/PAD như nhánh online).
9. **[Cấu hình local]** `FaceID-Backend/db.py` giữ mặc định `DB_PORT = "5433"` (Postgres native), còn `FaceID-Database/docker-compose.yml` map `5434` (`attendance_db`); khi chạy Docker Compose hoặc Supabase cần đặt biến `DB_*` (và `DB_SSLMODE`/`PGSSLMODE=require` cho Supabase). Nhánh `appmod/typescript-upgrade-20261229124232` trên remote cần dọn khi đã chắc chắn không dùng.
