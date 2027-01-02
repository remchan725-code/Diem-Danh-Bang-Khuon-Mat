# CURRENT_STATE — Trạng Thái Hiện Tại Dự Án (Hot Context Cho AI Agent)

> **Cập nhật lần cuối:** 2027-01-02 (23:40, hoàn tất thử tải AI Core GPU kéo dài 15 phút × 2 trên RTX 2060 SUPER)
>
> **Giao thức gốc:** Đọc kèm `PROTOCOL.md` (v1.0, 26/12/2026 — thay thế `AGENTS.md`, `CLAUDE.md`, `CODEX.md`).
>
> **Quy tắc file này:** File "RAM nóng" bắt buộc đọc đầu mỗi phiên. Luôn **ghi đè theo hiện trạng mới nhất** (không cộng dồn thành nhật ký dài), giữ **≤ 150 dòng**. Lịch sử chi tiết cho con người nằm ở `nhật ký dự án.txt`.

---

## 1. Mục Tiêu Giai Đoạn Hiện Tại (Sau Buổi Báo Cáo 19/11/2026)

Theo góp ý GVHD ngày 19/11/2026 (`docs/ke_hoach/sau_buoi_bao_cao_tien_do_2026_11_19.md`), dự án chia làm **2 pha độc lập**:

- **Pha 1 (ĐÃ HOÀN THIỆN & LÊN PRODUCTION):** Hệ thống điểm danh không phụ thuộc khuôn mặt — nhập `ma_sv`, nhiều lớp/ca/phòng học, chốt 2 lượt (`1–1` = `co_mat`, còn lại = `vang`), công tắc quyền GV, quản lý tài khoản & liên kết `SinhVien.user_id`, nhật ký quản trị + giải trình/đính chính, thống kê + xuất CSV/Excel, Dashboard & cổng 3 vai trò trên Web chung `https://diem-danh-bang-khuon-mat.vercel.app/`.
- **Pha 2 (ĐANG TRIỂN KHAI & THỰC NGHIỆM KHOA HỌC):** Đăng ký/duyệt khuôn mặt trên Web chung (Mục 10 đã live; Mục 10.1/10.2 đang chờ mở khóa sao lưu), điểm danh trực tuyến 1:N (`InsightFace buffalo_l` SCRFD+ArcFace + lọc sáng/nét + `FACE_LIVENESS` + `anti-spoof-mn3`), tải/bảo mật phiên/chịu lỗi DB & ngoại tuyến đa tài khoản (Mục `11–11.23`), nhật ký xác thực AI (Mục 14) và đo đạc khoa học FAR/FRR + PAD theo `PROTOCOL.md` Mục 16. Giữ `FACE_LIVENESS=off`, `FACE_PAD_THRESHOLD=0.5`, `NGUONG_KHOP=0.4` cho đến khi hiệu chỉnh đủ cỡ mẫu độc lập.

---

## 2. Mốc Vừa Hoàn Thành Gần Nhất (2026-12-30 → 2027-01-02)

1. **Production Web Chung & Kiểm Soát Phát Hành (`260cef2`, `3c82b06`, Đức):**
   - **Production ghim sạch ở `260cef2` (`dpl_9Qnzx2tLp22jx5LQWnpVJA8h6kEm`):** Đủ Mục 1–10 + sửa cận mặt (`74b893a`) + ghi nhớ đăng nhập (`260cef2`). Supabase Cloud `vvholtqyeyvvgcjyfsqq` đạt Mục 10 (3 tài khoản, 2 mẫu khuôn mặt thật, 0 yêu cầu chờ). Bật `Ignored Build Step` trên Vercel và thêm `check_web_contract.sql`.
2. **Mục 10.1 & 10.2 — Bảo Mật Sinh Trắc Học, Liên Kết Email & Sửa Webcam (`a48698b`, `ca39461`, CHƯA LÊN CLOUD):**
   - Đã có trên `main`: **Mục 10.1** (`biometric_privacy.sql`, `biometric_schedule.sql`, `biometrics.py`, `biometric_keys.py`, bỏ `vector_tho`, mã hóa ảnh AES-256-GCM 14 ngày + cron 5 phút, `THU_HOI_MAU`, so khớp RAM), **Liên kết Email** (`link_auth_email.sql`), **Sửa Webcam** (`capture.js` 1280×720 PNG). **Mục 10.2** tạm dừng trước sao lưu thật (chờ mật khẩu DB & xác minh `FERNET_KEY` gốc).
3. **Mục 11 & 11.1–11.13 — Hiệu Năng AI, Đồng Bộ Ca, Bảo Mật & Bảo Trì Phiên (`ca39461`, `93eccb9`, `a6df419`, Đức):**
   - AI Core chỉ nạp `SCRFD + ArcFace`, 1 luồng suy luận với hàng đợi `FACE_AI_CAPACITY=16` (`503 + Retry-After: 1`); tải GPU GTX 1060 dừng ở `85°C`/`78°C` (quạt `0%` — `docs/thu-tai-gpu.md`).
   - Thêm `PhienGiangVien`, schema `faceid_security` (`guard`, `manage`, `reconcile`, `maintain`), vai trò `faceid_maintenance`, lịch `pg_cron` 5 phút và tab **`Bảo mật`** cho 3 vai trò; kiểm tra xuyên suốt PostgREST/FastAPI/Vercel/Client (`test:security`, `test:maintenance`, `test:reliability` `200.000` dòng đạt).
4. **Mục 11.14–11.18 — Chịu Lỗi PostgreSQL, Chặn Quá Tải DB & Mạng Chập Chờn (`4dd76b7`, `6935102`, Đức):**
   - Backend (`db.py`, `main.py`): `SELECT 1` loại kết nối chết (8/8 lượt đọc đầu sau restart DB trả `200`), `FACE_DB_MAX_REQUESTS=32` (`503 Retry-After: 2`), `FACE_DB_STATEMENT_MS=5000`, `FACE_DB_IO_MS=8000` (lifespan), nghỉ `2s` khi DB treo. Client (`read_retry.py`): giãn nhịp đọc `1–2`/`2–4`/`4–8`/`8–16s` + jitter, GET thao tác thử lại tối đa 1 lần, không tự phát lại POST. Đạt `test:mixed` & `test_flapping` (`40/40` phục hồi).
5. **Mục 11.19–11.23 — Cô Lập SQLite Theo Tài Khoản, Phục Hồi Bản Ghi Cũ & Quản Lý Ngoại Lệ (`26b45d8`, Đức):**
   - Ràng buộc tác vụ nền với đúng phiên và kiểm tra hạn `60s` mất kết nối (`qa_biometrics.ps1 -LongOutage` đăng xuất ở `60,02–60,11s`); tách kho SQLite theo `SHA-256(url + uuid)` tại `%LOCALAPPDATA%\DiemDanhBangKhuonMat\accounts\<mã kho>\attendance.sqlite3` (kho demo riêng `demo`, giữ nguyên tệp chung cũ).
   - Bổ sung `GET /api/v1/ca-hoc/{id}/doi-soat`, `POST /api/v1/diem-danh/phuc-hoi` (kiểm tra `chi_kiem_tra=true` & `mo_luc` chống gửi sang lượt mở lại, không đổi schema PostgreSQL), [offline_recovery.py](file:///d:/GitHub/Diem-Danh-Bang-Khuon-Mat/FaceID-Client/offline_recovery.py) (`recovery.sqlite3` + `recovery_rounds`) và [sync_exceptions.py](file:///d:/GitHub/Diem-Danh-Bang-Khuon-Mat/FaceID-Client/sync_exceptions.py) (nút **Ngoại lệ và nhật ký**, lọc/kiểm tra lại/tạm giữ/gửi lại từng dòng kèm lý do & `sync_events`).
6. **Mục 14, Benchmark CUDA & Thử Tải GPU Kéo Dài 15 Phút Trên RTX 2060 SUPER (`2ba514e`, `aaaa24b`, `e3c0d57`, `ae1fecd`, 02/01, Nam):**
   - Tab con **`Xác thực AI`** (`auth_logs.sql`, `auth_logs.js`) đã đạt `npm run test:auth` trên Docker.
   - Đã hoàn tất bộ đo hiệu năng AI trên máy Nam (`i7-9700K 5,0 GHz` OC + `RTX 2060 SUPER` + `ORT 1.32.0`) trong `docs/hieu-nang-ai.md` (CPU `spin=0` `88,74 ms`, CUDA thuần `22,23 ms`, lai `CUDA + PAD CPU` **`21,31 ms`**) và **thử tải AI Core GPU kéo dài `15 phút × 2` (`8 → 16` máy, không qua DB)** trong `docs/thu-tai-gpu.md`: CUDA thuần **`37.344` req** (`41,49 req/s`, đỉnh `67,8°C`), lai `CUDA + PAD CPU` **`38.696` req** (`42,98 req/s`, đỉnh `68,1°C`, `0` lỗi, không leak RAM/VRAM, `overload_32` đạt `16/16` `503 + Retry-After: 1`).
   - **Kiểm thử Python trên máy Nam (`ae1fecd` trên `26b45d8`):** `unittest` đạt **158/168 OK, 0 lỗi, 10 bỏ qua** (10 bài Docker PG QA).

---

## 3. Bảng Trạng Thái Thực Tế Từng Module

| Module | Đã có trong mã nguồn | Trạng thái kiểm thử thực tế |
| :--- | :--- | :--- |
| **`FaceID-Database/`** | 14 bảng `public` (gồm `PhienGiangVien`) + schema nội bộ `faceid_private`, `face_private`, `faceid_security` + vai trò `faceid_maintenance` + `check_web_contract.sql` + 4 gói SQL chờ Cloud (`10.1`, `link_auth_email`, `14`, `11.8–11.13`) | Cloud ở **Mục 10** (3 tài khoản, 2 mẫu thật). Toàn bộ SQL mới đã đạt trên Docker PG 16 cục bộ (`qa_biometrics.ps1`, `test:auth`, `test:security`, `test:maintenance`, `test:reliability`, `test:mixed`); **chưa chạy lên Cloud**. |
| **`FaceID-Backend/`** | FastAPI (`:8000`, **21/21 route** auth + session check, gồm `/ca-hoc/{id}/doi-soat` & `/diem-danh/phuc-hoi`, tự phục hồi pool `SELECT 1`, `FACE_DB_MAX_REQUESTS=32`, `FACE_DB_STATEMENT_MS=5000`, `FACE_DB_IO_MS=8000`, `biometrics.py`) + AI Core (`:8001`, 1 luồng suy luận, `FACE_AI_CAPACITY=16`, SCRFD+ArcFace, CUDA/DirectML/CPU) | **158/168 unittest đạt** trên máy Nam + **Docker `test:mixed`, `-NetworkSync`, `-LongOutage` & `17` bài PG QA đạt** trên máy Đức. Chưa thử `options` trên Supabase Pooler, camera/Auth thật hay tải GPU 15 phút ổn định nhiệt. |
| **`FaceID-Client/`** | PyQt6 (`camera_worker.py` bất đồng bộ + backoff `503`, `read_retry.py` `1–16s` + jitter, đồng bộ ca 3s + `mo_luc` + `409`, hộp thoại `Phiên đăng nhập`, chế độ **Ngoại tuyến SQLite 2 lượt** cô lập theo tài khoản + `offline_recovery.py` đối soát tệp cũ + `sync_exceptions.py` ngoại lệ & nhật ký; `mock_api_client.py` đủ `--mock`) | **Đạt toàn bộ unit tests Client/Mock/Offline/Recovery/ReadRetry & `-NetworkSync`/`-LongOutage`**. Nhập mã SV offline & phục hồi chạy ngay với Backend mới; Camera offline chờ `/offline-cache`; chưa test camera + Cloud thật. |
| **`FaceID-Administration/`** *(trong monorepo)* | 1 web chung 3 vai trò (11 mục gồm tab **`Bảo mật`** `security.js` + tab con **`Xác thực AI`** `auth_logs.js` trong `Nhật ký` + Vercel Python `/api/v1/yeu-cau-khuon-mat.py` + `capture.js` mới + liên kết email) | Production ghim sạch tại **`260cef2`** (`Ignored Build Step`). Bản `main` đạt toàn bộ `build`, `npm test` (`1366/375`), `test:auth`, `test:security`, `test:maintenance`, `test:reliability`, `test:mixed` trên Docker. |
| **`tools/`** *(NCKH & Vận hành)* | `capture_faces`, `face_trials`, `face_benchmark`, `liveness_lab`, `pad_calibration` (GPU/CPU + báo cáo tiếng Việt), `benchmark_ai_core`, `backup_window`, `recovery_drill`, `migrate_biometrics`, `fernet_probe` | Đã xong `benchmark_ai_core` (`21,31 ms` lai CUDA+PAD CPU) và **thử tải AI Core GPU 15 phút × 2 trên RTX 2060 SUPER** (`docs/hieu-nang-ai.md`, `docs/thu-tai-gpu.md`). Máy Nam có **6 lượt `Web Camera`** (`unknown`: 5 `live` chỉ 2/5 qua `0.5`, 2 lượt mới tụt `0.11–0.21`; 1 `screen` chặn 100%); **còn thiếu `print` & `replay` có gắn nhãn sáng rõ ràng.** |

---

## 4. Việc Cần Làm Tiếp Theo (Theo Thứ Tự Ưu Tiên)

1. **Thực nghiệm PAD trên máy Nam (không cần Docker — `Web Camera` + RTX 2060 SUPER):** Đo `pad_calibration.py` có chọn rõ mức sáng (`Đủ sáng`/`Thiếu sáng`/`Ngược sáng`) để giải mã 2 lượt `live` tụt điểm (`0.11–0.21`) và thu đủ `print` + `replay` phục vụ báo cáo NCKH.
2. **Mở khóa Mục 10.2 & lộ trình phát hành đồng bộ lên Cloud/Vercel:** Khi có mật khẩu DB, hoàn tất sao lưu thật (`tools/backup_window.py`) + xác minh `FERNET_KEY` gốc; rà tương thích `options` (`statement_timeout`) với Supabase Pooler và đủ 4 gói nâng cấp chờ trên `main` (`10.1`, `link_auth_email`, `14`, `11.8–11.23` + `pgrst.db_pre_request`, cập nhật FastAPI trước Client cho `/diem-danh/phuc-hoi`) trước mọi lần phát hành thủ công.
3. **Chuẩn hóa ngoại tuyến & kiểm chứng thiết bị thật (Mục 11.24 & Pha 2):** Phía máy Đức có Docker triển khai **Mục 11.24** (chuẩn hóa `request_id` & biên nhận cho bản ghi nhập mã ngoại tuyến thông thường để đối chiếu khi mất phản hồi và chặn gửi sang lượt khác) và kiểm tra tản nhiệt GPU; cả nhóm test webcam thật (`capture.js`), 2 máy thật với Supabase Auth QA và chốt có mở `/offline-cache` phía Backend hay không.

---

## 5. Lưu Ý Đặc Biệt Về Môi Trường & Git

- **`FaceID-Administration/` thuộc monorepo**; **không** `git add`/commit `FaceID-Administration-Old/` hay `/face-lab/` (trọng số `.onnx`, venv phụ & log thực nghiệm đều gitignored).
- **Cloud Supabase `vvholtqyeyvvgcjyfsqq` mặc định CHỈ ĐỌC** (`PROTOCOL.md` Mục 11); không tự `git add`/`commit`/`push`; phát hành Vercel từ `main` đã khóa thủ công (`Ignored Build Step`).
- Máy dev Nam: **Windows PowerShell 5.1** (dùng `;`, `npm.cmd`/`npx.cmd`, Python `.\.venv\Scripts\python.exe`, không có Docker). Chỉ cài **một** gói ONNX Runtime trong `.venv` (`onnxruntime-gpu[cuda,cudnn]` hoặc `onnxruntime-directml`; tránh cài trùng `onnxruntime` CPU).
