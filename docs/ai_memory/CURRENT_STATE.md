# CURRENT_STATE — Trạng Thái Hiện Tại Dự Án (Hot Context Cho AI Agent)

> **Cập nhật lần cuối:** 2026-12-29 (01:42)
>
> **Giao thức gốc:** Đọc kèm `PROTOCOL.md` (v1.0, 26/12/2026 — thay thế `AGENTS.md`, `CLAUDE.md`, `CODEX.md`).
>
> **Quy tắc file này:** File "RAM nóng" bắt buộc đọc đầu mỗi phiên. Luôn **ghi đè theo hiện trạng mới nhất** (không cộng dồn thành nhật ký dài), giữ **≤ 150 dòng**. Lịch sử chi tiết cho con người nằm ở `nhật ký dự án.txt`.

---

## 1. Mục Tiêu Giai Đoạn Hiện Tại (Sau Buổi Báo Cáo 19/11/2026)

Theo góp ý GVHD ngày 19/11/2026 (`docs/ke_hoach/sau_buoi_bao_cao_tien_do_2026_11_19.md`), dự án chia làm **2 pha độc lập**:

- **Pha 1 (VẬN HÀNH CỐT LÕI):** Hoàn thiện **Hệ thống điểm danh không phụ thuộc khuôn mặt** — nhập `ma_sv`, nhiều lớp/ca/phòng học, chốt 2 lượt (`dau_gio` + `cuoi_gio`, chỉ `1–1` = `co_mat`, còn lại = `vang`), sửa có lý do + log, thống kê & xuất CSV/Excel, đủ tab quản trị & cổng `sinh_vien` trên Web Admin.
- **Pha 2 (ĐANG THỰC NGHIỆM KHOA HỌC):** Nối **InsightFace `buffalo_l`**, lọc chất lượng ảnh, chống giả mạo (`head_turn` + passive ONNX `anti-spoof-mn3` + `hybrid`) và đo đạc khoa học FAR/FRR + PAD theo `PROTOCOL.md` Mục 16. Giữ `FACE_LIVENESS=off`, `FACE_PAD_THRESHOLD=0.5`, `NGUONG_KHOP=0.4` cho đến khi hiệu chỉnh đủ cỡ mẫu độc lập.

---

## 2. Mốc Vừa Hoàn Thành Gần Nhất (2026-12-27 → 2026-12-28)

1. **Pha 2 — Lọc chất lượng ảnh, Liveness/Anti-spoofing & bộ công cụ đo đạc (`1987ab1`, `42c87f9`, `a1d512e`, Đức):**
   - **AI Core & Passive PAD:** Thêm lọc độ sáng (`40–220`) & độ nét (Laplacian `35` trên crop `112×112`) trong `ai_service/insightface_run.py`; tích hợp ONNX `anti-spoof-mn3` (`ai_service/passive.py`, SHA-384, CPU, trọng số ngoài Git trong `face-lab/`).
   - **Backend & Client:** Thêm `FaceID-Backend/liveness.py` (`HeadChallenge`, `pad_threshold`, `passes_pad`) hỗ trợ 4 chế độ `FACE_LIVENESS` = `off` (mặc định) / `head_turn` / `passive` / `hybrid`; PyQt hiển thị hướng dẫn quay đầu & lý do `khong_dat_pad`/`nhieu_mat`/`anh_mo`/`anh_loi`.
   - **Bộ công cụ nghiên cứu (`tools/` + `docs/{face_benchmark,liveness}.md`):** Thêm `capture_faces.py`, `face_trials.py`, `face_benchmark.py`, `liveness_lab.py` và `pad_calibration.py` (xuất 23 ngưỡng ra `face-lab/pad_thresholds.csv`, dữ liệu trong `/face-lab/` bị `.gitignore`).
   - **Kết quả đo thăm dò ban đầu (DroidCam, đủ sáng, PAD = `0.5`, 4 lượt = 32 khung):** `live` qua `2/2` lượt (`8/8` và `6/8` khung), `screen` chặn `1/1` (`0/8`), `replay` chặn `1/1` (`0/8`); **chưa có lượt `print` (ảnh in giấy)** và chưa đủ nhiều người/điều kiện để chốt ngưỡng.
   - **Kiểm thử & tăng tốc GPU/Async/UX (28–29/12):** Đã tách luồng AI song song với luồng vẽ webcam trong `FaceID-Client/camera_worker.py`, thêm bộ chọn thiết bị AI đa nền tảng (`ai_service/runtime_providers.py`: `auto` GPU→CPU fallback, `gpu`, `cuda`, `dml` DirectML, `rocm`, `cpu`) và nâng cấp GUI/báo cáo tiếng Việt dễ hiểu (`summarize_trial`, `format_report_text`, nút **"Xem bảng kết quả"**) trong `tools/pad_calibration.py`. Đã xác minh thực tế trên **RTX 2060 SUPER**: `buffalo_l` đạt `16.7 ms` (CUDA) so với `525.7 ms` (CPU), `anti-spoof-mn3` đạt `6.7 ms` (CUDA, sai lệch CUDA vs CPU `9.31e-9`). `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` đạt **74/76 OK, 0 lỗi, 2 skipped** (`test_two_classes`, `test_pad_one_to_many` cần PG QA local).
2. **Bảo mật Backend & Desktop PyQt Client (`66be75c`, `4949dcd`, Nam):**
   - Toàn bộ **14/14 route FastAPI** đã khóa xác thực server-side (`TeacherDep`, `AdminDep`, `StudentDep`), siết `DELETE /api/v1/sinh-vien/{id}` + ghi `NhatKyQuanTri`, chặn mở lại ca đã chốt đủ 2 lượt (HTTP 409), `db.py` đọc env động + `DB_SSLMODE`.
   - `FaceID-Client/` chạy nền toàn bộ lời gọi mạng qua `ApiTaskWorker(QThread)` + chống stale response + 3 trạng thái phản hồi + đồng bộ `mock_api_client.py`.
3. **Web Admin (`ddeadcf`, `18a360e`, Đức):** Đã có 4 tab (`Sổ điểm danh`, `Lớp học`, `Sinh viên` đa lớp + GV chỉ xem, `Giảng viên` + phân công), live bản tĩnh tại `https://faceid-admin.vercel.app/` nối Cloud `vvholtqyeyvvgcjyfsqq` (13 bảng RLS, 8 RPC, 2 lớp, 2 ghi danh, 0 GV).

---

## 3. Bảng Trạng Thái Thực Tế Từng Module

| Module | Đã có trong mã nguồn | Trạng thái kiểm thử thực tế |
| :--- | :--- | :--- |
| **`FaceID-Database/`** | `schema_postgres.sql`, `migration_admin_from_8.psql`, `migration_2026_11_25_phase1_sync.sql`, `admin_functions.sql`, `student_admin.sql`, `teacher_admin.sql`, `class_admin.sql`, `session_admin.sql` | Cloud `vvholtqyeyvvgcjyfsqq` **ĐÃ CHẠY** 13 bảng + 8 RPC (chưa áp `session_admin.sql`). `admin_migration.psql` + `admin_functions.psql` đạt trên PG 16 QA. Chưa xuất snapshot JSON mới sau 27/12; còn cảnh báo Security Advisor. |
| **`FaceID-Backend/`** | FastAPI (`:8000`, 14/14 route có auth) + `liveness.py` (4 chế độ `FACE_LIVENESS`) + `ai_service/{insightface_run,passive}.py` (`:8001`, lọc sáng/nét + `anti-spoof-mn3`) | Ngày 29/12, 67/67 kiểm thử đạt với PG QA. Đã ghi `NhatKyXacThuc.diem_song` và kiểm thử 1:N bằng Auth và đầu ra mô hình mô phỏng. Còn thử với camera và tài khoản giảng viên QA thật. |
| **`FaceID-Client/`** | PyQt6 (`ApiTaskWorker`/`GuiMaWorker`/DroidCam + phản hồi 3 trạng thái + hướng dẫn `kiem_tra_song`/`khong_dat_pad`, xuất CSV); `mock_api_client.py`; `local_attendance_core.py` | **17/17 unit tests Client & Mock đạt** + smoke `--mock` đạt. Chưa chạy e2e Cloud + DroidCam → AI Core → Backend. |
| **`FaceID-Administration/`** *(trong monorepo)* | Vanilla JS + Vite 8 + Supabase JS: Login/Reset pass, Sổ điểm danh, Lớp học, Ca học (`sessions.js`), Sinh viên, Giảng viên, cổng 3 vai trò (`dev_admin`/`giang_vien`/`sinh_vien`), `smoke.js`, `qa-auth.js` | Bản cũ 4 tab live tại `https://faceid-admin.vercel.app/`; bản mới có Mục 3 (`sessions.js`) + Mục 9 (cổng `sinh_vien`) đạt build, smoke 1366/375 và `qa-auth.js` cục bộ (chưa deploy Vercel/Cloud). Chưa thử email khôi phục thật (`Redirect URLs`). |
| **`tools/`** *(Thực nghiệm NCKH)* | `capture_faces.py`, `face_trials.py`, `face_benchmark.py`, `liveness_lab.py`, `pad_calibration.py` (`docs/{face_benchmark,liveness}.md`) | Unit tests (`test_benchmark`, `test_face_trials`, `test_liveness_lab`, `test_pad_calibration`, `test_camera_selection`) đạt. Đã mở rộng chọn camera dùng chung (webcam laptop/USB + DroidCam + `--list-cameras` + tách kết quả theo thiết bị); mới có 4 lượt thăm dò DroidCam. |

---

## 4. Việc Cần Làm Tiếp Theo (Theo Thứ Tự Ưu Tiên)

1. **Thực nghiệm PAD & đo đạc đa thiết bị (`tools/` + `docs/liveness.md`):**
   - Thu thêm lượt **`print` (ảnh in giấy)** và lặp xen kẽ `live`/`print`/`screen`/`replay` trên webcam laptop/USB & DroidCam (nhiều người, nhiều ánh sáng; tách tập hiệu chỉnh và tập đánh giá theo thiết bị).
   - Thử toàn tuyến 1:N với camera và tài khoản giảng viên QA. Đối chiếu `diem_song` với kết quả AI Core, hàng chờ và lịch sử sau khi chốt.
2. **Web Admin Pha 1 còn lại (checklist 27/12 trong `nhật ký dự án.txt`):**
   - **Mục 3** đã có tab Ca học và kiểm tra lịch trên QA cục bộ. Cần áp dụng `session_admin.sql` trước khi triển khai giao diện. **Mục 5** đã kiểm thử cục bộ, cần chạy `teacher_permissions.sql` sau `session_admin.sql`. **Mục 6** đã có tab Tài khoản và liên kết sinh viên ở QA cục bộ, cần áp dụng account_admin.sql. **Mục 7.1** mở rộng Nhật ký cho giảng viên theo lớp, giải trình và đính chính bằng bản ghi mới, xuất CSV. Cần áp dụng admin_audit.sql rồi audit_scope.sql. Tiếp theo Mục 8 (thống kê và xuất báo cáo).
   - **Mục 9** đã kiểm thử cục bộ ngày 29/12. Một web chung trong FaceID-Administration, một trang đăng nhập, hiện chức năng theo vai trò. Sinh viên cần liên kết SinhVien.user_id để xem lịch và điểm danh cá nhân. Chưa triển khai thay đổi này.
   - Kiểm tra `Redirect URLs` trong Supabase Dashboard cho `https://faceid-admin.vercel.app/` và rà cảnh báo Security Advisor trước khi nạp dữ liệu sinh trắc học thật.

---

## 5. Lưu Ý Đặc Biệt Về Môi Trường & Git

- **`FaceID-Administration/` thuộc monorepo**; **không** `git add`/commit `FaceID-Administration-Old/` hay `/face-lab/` (dữ liệu thực nghiệm & trọng số `.onnx` nằm trong `/face-lab/`, đã gitignore).
- **Cloud Supabase `vvholtqyeyvvgcjyfsqq` mặc định CHỈ ĐỌC** (`PROTOCOL.md` Mục 11); không tự `git add`/`commit`/`push`.
- Máy dev chạy **Windows PowerShell 5.1** (dùng `;`, `npm.cmd`/`npx.cmd`, Python `.\.venv\Scripts\python.exe`). Luôn giữ `FERNET_KEY` cố định. Trong `.venv` chỉ cài **một** gói ONNX Runtime (`onnxruntime-gpu[cuda,cudnn]` cho NVIDIA hoặc `onnxruntime-directml` cho AMD/Intel Windows; tránh cài trùng `onnxruntime` CPU gây mất CUDA).
