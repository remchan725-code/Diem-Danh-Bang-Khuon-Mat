# CURRENT_STATE — Trạng Thái Hiện Tại Dự Án (Hot Context Cho AI Agent)

> **Cập nhật lần cuối:** 2026-12-31 (18:18, đã chặn build Git từ main trên Vercel)
>
> **Giao thức gốc:** Đọc kèm `PROTOCOL.md` (v1.0, 26/12/2026 — thay thế `AGENTS.md`, `CLAUDE.md`, `CODEX.md`).
>
> **Quy tắc file này:** File "RAM nóng" bắt buộc đọc đầu mỗi phiên. Luôn **ghi đè theo hiện trạng mới nhất** (không cộng dồn thành nhật ký dài), giữ **≤ 150 dòng**. Lịch sử chi tiết cho con người nằm ở `nhật ký dự án.txt`.

---

## 1. Mục Tiêu Giai Đoạn Hiện Tại (Sau Buổi Báo Cáo 19/11/2026)

Theo góp ý GVHD ngày 19/11/2026 (`docs/ke_hoach/sau_buoi_bao_cao_tien_do_2026_11_19.md`), dự án chia làm **2 pha độc lập**:

- **Pha 1 (ĐÃ HOÀN THIỆN & LÊN PRODUCTION):** Hệ thống điểm danh không phụ thuộc khuôn mặt — nhập `ma_sv`, nhiều lớp/ca/phòng học, chốt 2 lượt (`1–1` = `co_mat`, còn lại = `vang`), công tắc quyền GV, quản lý tài khoản & liên kết `SinhVien.user_id`, nhật ký quản trị + giải trình/đính chính, thống kê + xuất CSV/Excel, Dashboard & cổng 3 vai trò trên Web chung `https://diem-danh-bang-khuon-mat.vercel.app/`.
- **Pha 2 (ĐANG TRIỂN KHAI & THỰC NGHIỆM KHOA HỌC):** Đăng ký/duyệt khuôn mặt trên Web chung (Mục 10 — đã có serverless CPU cùng tên miền), điểm danh trực tuyến 1:N (`InsightFace buffalo_l` + lọc sáng/nét + `FACE_LIVENESS` + `anti-spoof-mn3`), và đo đạc khoa học FAR/FRR + PAD theo `PROTOCOL.md` Mục 16. Giữ `FACE_LIVENESS=off`, `FACE_PAD_THRESHOLD=0.5`, `NGUONG_KHOP=0.4` cho đến khi hiệu chỉnh đủ cỡ mẫu độc lập.

---

## 2. Mốc Vừa Hoàn Thành Gần Nhất (2026-12-29 → 2026-12-30)

1. **Web Admin Pha 1 & Supabase Production (`98003ff` → `0ca9a40` → `260cef2`, Đức):**
   - **Cloud & Auth (`vvholtqyeyvvgcjyfsqq`):** Chạy migration `20261229102514` (`session_admin`, `teacher_permissions`, `account_admin`, `admin_audit`, `audit_scope`); tắt tự đăng ký (`disable_signup=true`), tăng mật khẩu ≥ `12` ký tự, bật Secure password change, cấu hình Site URL & Redirect URLs cho `https://diem-danh-bang-khuon-mat.vercel.app/`.
   - **Production Vercel:** Hoàn tất & phát hành Mục 3 (Ca học), Mục 5 (Quyền chung GV), Mục 6 (Tài khoản + liên kết SV), Mục 7 & 7.1 (Nhật ký phạm vi lớp + giải trình/đính chính + CSV), Mục 8 (Thống kê + CSV/Excel 2 sheet), Mục 9 (Dashboard & 1 web chung 3 vai trò, tối ưu phân trang cursor 500 dòng vượt bài đo tải `10.000` bản ghi). Commit mới nhất `260cef2`: giữ phiên trong tab khi F5 + tùy chọn ghi nhớ đăng nhập trên máy cá nhân.
2. **Pha 2 — Mục 10, 10.1, 10.2, Liên kết Email & Sửa Webcam (`b7dab79` → `74b893a` → `a48698b`, Đức):**
   - **Phát hành thủ công.** Vercel → Settings → Build and Deployment → Ignored Build Step hủy build Git từ `main` hoặc khi thiếu tên nhánh. Dùng nhánh khác để thử Preview. Trước khi phát hành, đối chiếu `FaceID-Database/check_web_contract.sql` với đúng phiên bản. Xem nhật ký 31/12 lúc 18:18.
   - **Production đã khôi phục `260cef2` ngày 31/12 (dpl_9Qnzx2tLp22jx5LQWnpVJA8h6kEm):** Tab **Khuôn mặt** (`faces.js`, `api/v1/yeu-cau-khuon-mat.py`, `face_submit.sql` đã chạy trên Cloud), sửa ảnh cận mặt (`74b893a`), và lưu phiên / ghi nhớ đăng nhập (`260cef2`).
   - **Có trên main nhưng đã gỡ khỏi production ngày 31/12, chưa áp SQL Cloud:** (a) **Mục 10.1** bảo mật sinh trắc học (`biometric_privacy.sql`, `biometrics.py`, `biometric_keys.py`, bỏ `vector_tho`, mã hóa ảnh AES-256-GCM, hạn 14 ngày + `pg_cron` 5 phút, SV tự thu hồi `THU_HOI_MAU`, so khớp cosine RAM); (b) **Mục 10.2** diễn tập sao lưu/xác minh khóa (`tools/recovery_drill.py`, `tools/fernet_probe.py`, `docs/bao-mat-sinh-trac-hoc.md`); (c) **Liên kết theo Email** (`link_auth_email.sql` `rpc_lien_ket_email` tự dò UUID trong `auth.users` cho cả SV & GV); (d) **Sửa Webcam** (`capture.js` ưu tiên `1280×720` PNG + thumbnail + nút xóa ảnh + khóa lúc encode, `face_engine.py` lọc ngoài khung & căn giữa). **Cảnh báo:** Không phát hành Mục 10.1 hay `link_auth_email` lên Vercel Production trước khi chạy SQL tương ứng và hoàn tất điều kiện khôi phục Mục 10.2!
3. **Backend, GPU/Async & Công cụ đo PAD (`e7e5dbe`, `fba232c`, `50d356f`, Nam & Đức):**
   - Ghi `NhatKyXacThuc.diem_song` trong `FaceID-Backend/main.py` + `test_pad_one_to_many`.
   - Tách luồng AI bất đồng bộ trong `camera_worker.py`, thêm chọn CPU/GPU đa nền tảng (`ai_service/runtime_providers.py`: CUDA/ROCm/DirectML/CoreML → fallback CPU) và hiển thị kết luận + báo cáo tiếng Việt trong `tools/pad_calibration.py`. Đo RTX 2060 SUPER: `buffalo_l` `16.7 ms` (CUDA) vs `525.7 ms` (CPU), `anti-spoof-mn3` `6.7 ms` (lệch `9.31e-9`).
   - **Kiểm thử Python cục bộ (31/12):** `.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"` đạt **83/86 OK, 0 lỗi, 3 skipped** (3 bài PG QA local).

---

## 3. Bảng Trạng Thái Thực Tế Từng Module

| Module | Đã có trong mã nguồn | Trạng thái kiểm thử thực tế |
| :--- | :--- | :--- |
| **`FaceID-Database/`** | Schema 13 bảng + migration quản trị đầy đủ (`session_admin`, `teacher_permissions`, `account_admin`, `admin_audit`, `audit_scope`) + `face_submit.sql` | Cloud đã chạy tới `audit_scope.sql` (`20261229102514`); còn kiểm tra/áp dụng `face_submit.sql` + `face_private.gateway` cho Mục 10 Production & xử lý cảnh báo Security Advisor. |
| **`FaceID-Backend/`** | FastAPI (`:8000`, 14/14 route có auth, ghi `diem_song`, 4 chế độ `FACE_LIVENESS`) + `ai_service/{insightface_run,passive,runtime_providers}.py` (`:8001`, CUDA/DirectML/CPU) | Unit test Python pass **78/80** (2 test PG QA đã pass trên Docker tạm). Chưa thử e2e 1:N trực tuyến với camera & tài khoản giảng viên QA thật. |
| **`FaceID-Client/`** | PyQt6 (`ApiTaskWorker`, `GuiMaWorker`, `camera_worker.py` bất đồng bộ hỗ trợ Webcam/USB/DroidCam, phản hồi 3 trạng thái + `kiem_tra_song`/`khong_dat_pad`, xuất CSV); `mock_api_client.py`; `local_attendance_core.py` | Unit tests Client, Mock & Async Camera đạt + smoke `--mock` đạt. Chưa chạy e2e Cloud + camera thật; nhánh offline SQLite chưa nối GUI. |
| **`FaceID-Administration/`** *(trong monorepo)* | 1 web chung 3 vai trò (Vanilla JS ESM + Vite 8 + Supabase JS): Tổng quan, Sổ điểm danh, Lớp học, Ca học, Sinh viên, Giảng viên + Quyền chung, Tài khoản, Nhật ký, Thống kê (CSV/XLSX), Khuôn mặt + Python serverless `api/v1/yeu-cau-khuon-mat.py` | Production live tại `https://diem-danh-bang-khuon-mat.vercel.app/` (Mục 1–9 đã lên Prod; Mục 10 & `260cef2` đạt build/smoke/QA cục bộ & Preview, chờ xác nhận triển khai Prod). Chưa thử email mời/khôi phục thật trên Cloud. |
| **`tools/`** *(Thực nghiệm NCKH)* | `capture_faces.py`, `face_trials.py`, `face_benchmark.py`, `liveness_lab.py`, `pad_calibration.py` (GPU/CPU + giao diện & báo cáo tiếng Việt) | Máy Nam hiện có **6 lượt `Web Camera`** (`unknown`: 5 `live` chỉ 2/5 qua ngưỡng `0.5`, 2 lượt mới tụt `0.11–0.21`; 1 `screen` chặn 100%); Đức có 4 lượt DroidCam cũ. **Thiếu `print` và `replay` trên `Web Camera`.** |

---

## 4. Việc Cần Làm Tiếp Theo (Theo Thứ Tự Ưu Tiên)

1. **Điều tra & hoàn thiện thực nghiệm PAD (`tools/pad_calibration.py`):** Đo đối chứng có gắn nhãn ánh sáng rõ ràng (`Đủ sáng` vs `Thiếu sáng` vs `Ngược sáng`) để giải thích nguyên nhân 2 lượt `live` gần nhất tụt điểm (`0.11–0.21`), thu đủ 4 nhóm `live`/`print`/`screen`/`replay` đa người/đa camera theo `PROTOCOL.md` Mục 16.
2. **Xác nhận & phát hành Mục 10 + kiểm thử Production:** Xác nhận áp dụng `face_submit.sql`, `face_private.gateway`, biến `FERNET_KEY`/`FACE_SUBMIT_SECRET` trên Cloud/Vercel; thử luồng email mời/khôi phục và đăng nhập 3 vai trò thật trên `https://diem-danh-bang-khuon-mat.vercel.app/`.
3. **Kiểm thử toàn tuyến Pha 2 (1:N) & mục mở rộng còn lại:** Chạy e2e `Webcam/DroidCam → AI Core → Backend → HangChoDiemDanh → Chốt ca` với tài khoản GV QA thật; cân nhắc màn hình xem `NhatKyXacThuc` (Mục 14) và nối `local_attendance_core.py` (offline) nếu cần.

---

## 5. Lưu Ý Đặc Biệt Về Môi Trường & Git

- **`FaceID-Administration/` thuộc monorepo**; **không** `git add`/commit `FaceID-Administration-Old/` hay `/face-lab/` (trọng số `.onnx` & log thực nghiệm nằm trong `/face-lab/`, đã gitignore).
- **Cloud Supabase `vvholtqyeyvvgcjyfsqq` mặc định CHỈ ĐỌC** (`PROTOCOL.md` Mục 11); không tự `git add`/`commit`/`push`.
- Máy dev chạy **Windows PowerShell 5.1** (dùng `;`, `npm.cmd`/`npx.cmd`, Python `.\.venv\Scripts\python.exe`). Giữ `FERNET_KEY` ổn định. Trong `.venv` chỉ cài **một** gói ONNX Runtime (`onnxruntime-gpu[cuda,cudnn]` cho NVIDIA hoặc `onnxruntime-directml` cho AMD/Intel Windows; tránh cài trùng `onnxruntime` CPU).
