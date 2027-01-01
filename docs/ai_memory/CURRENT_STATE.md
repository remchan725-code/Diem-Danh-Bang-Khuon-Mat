# CURRENT_STATE — Trạng Thái Hiện Tại Dự Án (Hot Context Cho AI Agent)

> **Cập nhật lần cuối:** 2027-01-01 (20:15, ghép chế độ ngoại tuyến SQLite vào FaceID-Client)
>
> **Giao thức gốc:** Đọc kèm `PROTOCOL.md` (v1.0, 26/12/2026 — thay thế `AGENTS.md`, `CLAUDE.md`, `CODEX.md`).
>
> **Quy tắc file này:** File "RAM nóng" bắt buộc đọc đầu mỗi phiên. Luôn **ghi đè theo hiện trạng mới nhất** (không cộng dồn thành nhật ký dài), giữ **≤ 150 dòng**. Lịch sử chi tiết cho con người nằm ở `nhật ký dự án.txt`.

---

## 1. Mục Tiêu Giai Đoạn Hiện Tại (Sau Buổi Báo Cáo 19/11/2026)

Theo góp ý GVHD ngày 19/11/2026 (`docs/ke_hoach/sau_buoi_bao_cao_tien_do_2026_11_19.md`), dự án chia làm **2 pha độc lập**:

- **Pha 1 (ĐÃ HOÀN THIỆN & LÊN PRODUCTION):** Hệ thống điểm danh không phụ thuộc khuôn mặt — nhập `ma_sv`, nhiều lớp/ca/phòng học, chốt 2 lượt (`1–1` = `co_mat`, còn lại = `vang`), công tắc quyền GV, quản lý tài khoản & liên kết `SinhVien.user_id`, nhật ký quản trị + giải trình/đính chính, thống kê + xuất CSV/Excel, Dashboard & cổng 3 vai trò trên Web chung `https://diem-danh-bang-khuon-mat.vercel.app/`.
- **Pha 2 (ĐANG TRIỂN KHAI & THỰC NGHIỆM KHOA HỌC):** Đăng ký/duyệt khuôn mặt trên Web chung (Mục 10 đã live; Mục 10.1/10.2 đang chờ mở khóa sao lưu), điểm danh trực tuyến 1:N (`InsightFace buffalo_l` SCRFD+ArcFace + lọc sáng/nét + `FACE_LIVENESS` + `anti-spoof-mn3`), tối ưu hiệu năng/tải (Mục 11) và đo đạc khoa học FAR/FRR + PAD theo `PROTOCOL.md` Mục 16. Giữ `FACE_LIVENESS=off`, `FACE_PAD_THRESHOLD=0.5`, `NGUONG_KHOP=0.4` cho đến khi hiệu chỉnh đủ cỡ mẫu độc lập.

---

## 2. Mốc Vừa Hoàn Thành Gần Nhất (2026-12-30 → 2027-01-01)

1. **Production Web Chung & Kiểm Soát Phát Hành (`260cef2`, `3c82b06`, Đức):**
   - **Production ghim sạch ở `260cef2` (`dpl_9Qnzx2tLp22jx5LQWnpVJA8h6kEm`):** Đủ Mục 1–10 + sửa cận mặt (`74b893a`) + ghi nhớ đăng nhập (`260cef2`). Supabase Cloud `vvholtqyeyvvgcjyfsqq` đã có migration quản trị (`20261229102514`) + `face_submit.sql` (3 tài khoản, 2 mẫu khuôn mặt thật, 0 yêu cầu chờ).
   - **Chặn auto-deploy từ `main`:** Đặt `Ignored Build Step` trên Vercel (hủy build Git từ `main`, chỉ build Preview nhánh khác) và thêm [check_web_contract.sql](file:///d:/GitHub/Diem-Danh-Bang-Khuon-Mat/FaceID-Database/check_web_contract.sql) kiểm tra chữ ký/quyền RPC chỉ đọc trước khi phát hành thủ công.
2. **Mục 10.1 & 10.2 — Bảo Mật Sinh Trắc Học, Liên Kết Email & Sửa Webcam (`a48698b`, `ca39461`, CHƯA LÊN PRODUCTION):**
   - Đã có trên `main`: **Mục 10.1** (`biometric_privacy.sql`, `biometric_schedule.sql`, `biometrics.py`, `biometric_keys.py`, bỏ `vector_tho`, mã hóa ảnh AES-256-GCM hạn 14 ngày + cron 5 phút, `THU_HOI_MAU`, so khớp cosine RAM), **Liên kết theo Email** (`link_auth_email.sql`), **Sửa Webcam** (`capture.js` 1280×720 PNG + preview/xóa ảnh).
   - **Mục 10.2 (tạm dừng trước sao lưu thật):** Xác định Session Pooler `aws-0-ap-northeast-1.pooler.supabase.com:5432` (TLS 1.3 `verify-full`), bổ sung `tools/backup_window.py` + `tools/recovery_drill.py` + `tools/fernet_probe.py`; đang chờ mật khẩu DB và xác minh `FERNET_KEY` gốc.
3. **Mục 11 — Điểm Danh 1:N Đa Máy, Tối Ưu AI Core & Đo Tải Liên Tục (`ca39461`, 01/01, Đức & Nam):**
   - **Điểm danh 1:N & đa thiết bị:** Từ chối kết quả đồng hạng (`khong_ro_danh_tinh`), reset thử thách quay đầu khi lỗi/PAD thấp, tách trạng thái quay đầu theo `device_id` (UUID mỗi tiến trình client), thêm pool kết nối tùy chọn `FACE_SCAN_POOL_SIZE` (mặc định `0`).
   - **Tối ưu AI Core & đo tải (`docs/hieu-nang-ai.md`):** Chỉ nạp `allowed_modules=["detection", "recognition"]` (SCRFD + ArcFace) giảm độ trễ **36,9% CPU** và **31,0% GPU DirectML** (sai khác = `0`). Thử tải `900 giây` (`8→16` máy, `67.528` yêu cầu, `0` lỗi HTTP) với AI giả lập và `60 giây` với AI thật (`23,69 req/s` GPU DirectML, gấp `4,35×` CPU trên GTX 1060).
   - **Kiểm thử Python cục bộ (01/01):** `unittest` đạt **96/100 OK, 0 lỗi, 4 skipped** (4 bài PG QA local; đã thêm 7 test mới cho offline SQLite 2 lượt + đồng bộ + giao diện PyQt).
5. **Desktop Client — Chế Độ Điểm Danh Ngoại Tuyến SQLite (`FaceID-Client/`, không sửa `FaceID-Backend/`):**
   - Nâng cấp `local_attendance_core.py` hỗ trợ đủ 2 lượt `dau_gio`/`cuoi_gio` (tự migrate bảng SQLite cũ), nhập `ma_sv` offline kể cả khi chưa cache vector, lọc sáng/mờ + chặn đồng hạng `khong_ro_danh_tinh`, SCRFD+ArcFace GPU/CPU, `clear_biometric_cache()` và `sync_pending_attendance()` đẩy vào `HangChoDiemDanh` qua `POST /api/v1/diem-danh/ma-sv`.
   - Nối trọn vào `main_window.py`, `api_client.py` và `mock_api_client.py` (giữ nguyên `--mock` để demo được cả online lẫn toàn bộ vòng đời offline): vào thẳng Offline từ `ManHinhVaiTro` khi mất mạng, tải cache mã hóa `LOCAL_FERNET_KEY`, điểm danh 2 lượt (Mã SV & Camera nếu đã có mẫu), xem bản ghi cục bộ, đồng bộ vào hàng chờ và xóa cache tạm trên máy.
4. **Pha 2 — Mục 14 Màn Hình Xem `NhatKyXacThuc` (cục bộ, CHƯA ÁP SQL CLOUD / CHƯA PHÁT HÀNH):**
   - Bổ sung `FaceID-Database/auth_logs.sql` (`rpc_nhat_ky_xac_thuc` qua `faceid_private.auth_log_report`, `REVOKE` mọi quyền ghi trên `NhatKyXacThuc`, `dev_admin` xem toàn hệ thống, `giang_vien` xem lớp đang phụ trách, chặn `sinh_vien`/`anon`, không đọc cột vector) + nạp vào `migration_admin_from_8.psql` & `check_web_contract.sql`.
   - Bổ sung `FaceID-Administration/auth_logs.js` và 2 tab con **`Quản trị` | `Xác thực AI`** ngay trong tab `Nhật ký` (`audit.js`, `style.css`): lọc lớp/ca/kết quả/lý do/ngày/từ khóa, thống kê 4 chỉ số (gồm số lượt PAD chặn), hộp thoại chi tiết chỉ số Cosine & PAD tiếng Việt, xuất CSV chống formula injection. Đã đạt `npm run build` (`382ms`) và `npm test` Edge `1366/375px`; đã viết sẵn test Docker trong `tests/admin_functions.psql` và `qa-auth.js` chờ máy có Docker xác minh.

---

## 3. Bảng Trạng Thái Thực Tế Từng Module

| Module | Đã có trong mã nguồn | Trạng thái kiểm thử thực tế |
| :--- | :--- | :--- |
| **`FaceID-Database/`** | Schema 13 bảng + quản trị đầy đủ + `face_submit.sql` + `check_web_contract.sql` + nhóm chờ Mục 10.1/14 (`biometric_privacy.sql`, `biometric_schedule.sql`, `link_auth_email.sql`, `auth_logs.sql`) | Cloud đạt Mục 10 (`check_web_contract.sql` bản `10` = `true`, 3 tài khoản, 2 mẫu thật); **chưa chạy Mục 10.1, `link_auth_email.sql` & `auth_logs.sql`** (chờ Mục 10.2). Còn cảnh báo Security Advisor. |
| **`FaceID-Backend/`** | FastAPI (`:8000`, 14/14 route auth, `biometrics.py`, `db.py` `FACE_SCAN_POOL_SIZE`, `diem_song`, `device_id`, `khong_ro_danh_tinh`) + `ai_service/{insightface_run,passive,runtime_providers}.py` (SCRFD+ArcFace, CUDA/DirectML/CPU) | **86/90 unittest đạt** + **4/4 PG QA & tải 900s đạt trên Docker** (`tests/qa_biometrics.ps1`). Chưa chạy e2e 1:N trực tuyến với camera & tài khoản GV QA thật. |
| **`FaceID-Client/`** | PyQt6 (`ApiTaskWorker`, `GuiMaWorker`, `camera_worker.py` bất đồng bộ Webcam/USB/DroidCam, `api_client.py` `device_id` + `tai_cache_offline`, chế độ **Ngoại tuyến SQLite 2 lượt + đồng bộ hàng chờ + xóa cache** trong `main_window.py` & `local_attendance_core.py`); `mock_api_client.py` giữ nguyên `--mock` và hỗ trợ demo offline | **23/23 unit tests Client, Mock & Offline SQLite đạt** + smoke `--mock` đạt. Chưa chạy e2e Cloud + camera thật; tải mẫu khuôn mặt offline chờ Backend mở endpoint `/offline-cache` (hiện Nhập mã SV offline chạy ngay với Backend hiện có). |
| **`FaceID-Administration/`** *(trong monorepo)* | 1 web chung 3 vai trò (10 màn hình + tab con **Xác thực AI** `auth_logs.js` trong `Nhật ký` + `api/v1/yeu-cau-khuon-mat.py` + `face_engine.py` + `biometric_keys.py` + sửa webcam `capture.js` + liên kết email `accounts.js`/`teachers.js`) | Production ghim sạch tại `260cef2` (`https://diem-danh-bang-khuon-mat.vercel.app/`, đã bật `Ignored Build Step`). Bản cục bộ có Mục 14 đạt `npm run build` & `npm test` Edge `1366/375px`; chờ chạy `npm run test:auth` + `qa_biometrics.ps1` trên máy có Docker. |
| **`tools/`** *(NCKH & Vận hành)* | `capture_faces`, `face_trials`, `face_benchmark`, `liveness_lab`, `pad_calibration` (GPU/CPU + báo cáo tiếng Việt), `benchmark_ai_core`, `backup_window`, `recovery_drill`, `migrate_biometrics`, `fernet_probe` | Máy Nam có **6 lượt `Web Camera`** (`unknown`: 5 `live` chỉ 2/5 qua `0.5`, 2 lượt mới tụt `0.11–0.21`; 1 `screen` chặn 100%); Đức có 4 lượt DroidCam cũ. **Thiếu `print`, `replay` trên `Web Camera` và chưa chạy `benchmark_ai_core` trên RTX 2060 SUPER CUDA.** |

---

## 4. Việc Cần Làm Tiếp Theo (Theo Thứ Tự Ưu Tiên)

1. **Mở khóa Mục 10.2 → phát hành đồng bộ Mục 10.1 + Liên kết Email + Sửa Webcam:** Khi có mật khẩu DB, chạy `tools/backup_window.py`, kiểm tra khôi phục cách ly và xác minh `FERNET_KEY` gốc theo `docs/bao-mat-sinh-trac-hoc.md`, đối chiếu `check_web_contract.sql` trước khi phát hành thủ công trên Vercel.
2. **Thực nghiệm PAD & benchmark NCKH trên máy Nam (RTX 2060 SUPER + `Web Camera`):** Đo `pad_calibration.py` có gắn rõ mức ánh sáng (`Đủ sáng`/`Thiếu sáng`/`Ngược sáng`) để giải mã 2 lượt `live` tụt điểm, thu đủ `print` và `replay`; chạy thêm `tools/benchmark_ai_core.py --device cuda --iterations 100` để lấy bảng CUDA đối chiếu với DirectML (`docs/hieu-nang-ai.md`).
3. **Kiểm chứng Docker/camera thật & mở rộng Pha 2:** Chạy `npm run test:auth`, `tests/admin_functions.psql` và `qa_biometrics.ps1` trên máy có Docker để nghiệm thu Mục 14 (`auth_logs.sql`); test webcam thật với `capture.js` mới, chạy e2e 1:N trực tuyến với camera + tài khoản GV QA thật, thử tải kết hợp GPU 15 phút (8–16 máy) + đo mạng; nếu cần quét mặt (camera) ngoại tuyến thì bổ sung endpoint có kiểm soát `/api/v1/lop-hoc/{lop_id}/offline-cache` ở `FaceID-Backend` (bật bằng cờ môi trường + ghi audit).

---

## 5. Lưu Ý Đặc Biệt Về Môi Trường & Git

- **`FaceID-Administration/` thuộc monorepo**; **không** `git add`/commit `FaceID-Administration-Old/` hay `/face-lab/` (trọng số `.onnx`, venv phụ `qa-dml` & log thực nghiệm đều gitignored).
- **Cloud Supabase `vvholtqyeyvvgcjyfsqq` mặc định CHỈ ĐỌC** (`PROTOCOL.md` Mục 11); không tự `git add`/`commit`/`push`; phát hành Vercel từ `main` đã khóa thủ công (`Ignored Build Step`).
- Máy dev chạy **Windows PowerShell 5.1** (dùng `;`, `npm.cmd`/`npx.cmd`, Python `.\.venv\Scripts\python.exe`). Giữ `FERNET_KEY` ổn định. Trong `.venv` chỉ cài **một** gói ONNX Runtime (`onnxruntime-gpu[cuda,cudnn]` hoặc `onnxruntime-directml`; tránh cài trùng `onnxruntime` CPU).
