# CURRENT_STATE — Trạng Thái Hiện Tại Dự Án (Hot Context Cho AI Agent)

> **Cập nhật lần cuối:** 2027-01-02 (22:35, bổ sung benchmark CUDA RTX 2060 SUPER vào `docs/hieu-nang-ai.md`)
>
> **Giao thức gốc:** Đọc kèm `PROTOCOL.md` (v1.0, 26/12/2026 — thay thế `AGENTS.md`, `CLAUDE.md`, `CODEX.md`).
>
> **Quy tắc file này:** File "RAM nóng" bắt buộc đọc đầu mỗi phiên. Luôn **ghi đè theo hiện trạng mới nhất** (không cộng dồn thành nhật ký dài), giữ **≤ 150 dòng**. Lịch sử chi tiết cho con người nằm ở `nhật ký dự án.txt`.

---

## 1. Mục Tiêu Giai Đoạn Hiện Tại (Sau Buổi Báo Cáo 19/11/2026)

Theo góp ý GVHD ngày 19/11/2026 (`docs/ke_hoach/sau_buoi_bao_cao_tien_do_2026_11_19.md`), dự án chia làm **2 pha độc lập**:

- **Pha 1 (ĐÃ HOÀN THIỆN & LÊN PRODUCTION):** Hệ thống điểm danh không phụ thuộc khuôn mặt — nhập `ma_sv`, nhiều lớp/ca/phòng học, chốt 2 lượt (`1–1` = `co_mat`, còn lại = `vang`), công tắc quyền GV, quản lý tài khoản & liên kết `SinhVien.user_id`, nhật ký quản trị + giải trình/đính chính, thống kê + xuất CSV/Excel, Dashboard & cổng 3 vai trò trên Web chung `https://diem-danh-bang-khuon-mat.vercel.app/`.
- **Pha 2 (ĐANG TRIỂN KHAI & THỰC NGHIỆM KHOA HỌC):** Đăng ký/duyệt khuôn mặt trên Web chung (Mục 10 đã live; Mục 10.1/10.2 đang chờ mở khóa sao lưu), điểm danh trực tuyến 1:N (`InsightFace buffalo_l` SCRFD+ArcFace + lọc sáng/nét + `FACE_LIVENESS` + `anti-spoof-mn3`), tối ưu tải/đồng bộ đa thiết bị/bảo mật phiên/chịu lỗi DB & mạng (Mục `11–11.18`), nhật ký xác thực AI (Mục 14), ngoại tuyến SQLite phía Client và đo đạc khoa học FAR/FRR + PAD theo `PROTOCOL.md` Mục 16. Giữ `FACE_LIVENESS=off`, `FACE_PAD_THRESHOLD=0.5`, `NGUONG_KHOP=0.4` cho đến khi hiệu chỉnh đủ cỡ mẫu độc lập.

---

## 2. Mốc Vừa Hoàn Thành Gần Nhất (2026-12-30 → 2027-01-02)

1. **Production Web Chung & Kiểm Soát Phát Hành (`260cef2`, `3c82b06`, Đức):**
   - **Production ghim sạch ở `260cef2` (`dpl_9Qnzx2tLp22jx5LQWnpVJA8h6kEm`):** Đủ Mục 1–10 + sửa cận mặt (`74b893a`) + ghi nhớ đăng nhập (`260cef2`). Supabase Cloud `vvholtqyeyvvgcjyfsqq` đạt Mục 10 (3 tài khoản, 2 mẫu khuôn mặt thật, 0 yêu cầu chờ).
   - **Chặn auto-deploy từ `main`:** Bật `Ignored Build Step` trên Vercel và thêm `FaceID-Database/check_web_contract.sql` rà chữ ký/quyền RPC chỉ đọc trước khi phát hành thủ công.
2. **Mục 10.1 & 10.2 — Bảo Mật Sinh Trắc Học, Liên Kết Email & Sửa Webcam (`a48698b`, `ca39461`, CHƯA LÊN CLOUD):**
   - Đã có trên `main`: **Mục 10.1** (`biometric_privacy.sql`, `biometric_schedule.sql`, `biometrics.py`, `biometric_keys.py`, bỏ `vector_tho`, mã hóa ảnh AES-256-GCM hạn 14 ngày + cron 5 phút, `THU_HOI_MAU`, so khớp cosine RAM), **Liên kết Email** (`link_auth_email.sql`), **Sửa Webcam** (`capture.js` 1280×720 PNG + preview/xóa ảnh).
   - **Mục 10.2 (tạm dừng trước sao lưu thật):** Xác định Session Pooler `aws-0-ap-northeast-1.pooler.supabase.com:5432`, có `tools/backup_window.py` + `recovery_drill.py` + `fernet_probe.py`; đang chờ mật khẩu DB và xác minh `FERNET_KEY` gốc.
3. **Mục 11 & 11.1–11.13 — Hiệu Năng AI, Đồng Bộ Ca, Bảo Mật & Bảo Trì Phiên (`ca39461`, `93eccb9`, `a6df419`, Đức):**
   - AI Core chỉ nạp `SCRFD + ArcFace` (giảm `36,9%` CPU / `31,0%` GPU DirectML), 1 luồng suy luận với hàng đợi `FACE_AI_CAPACITY=16` (`503 + Retry-After: 1`); Client đồng bộ ca 3s + đối chiếu `mo_luc` + xử lý `409`. Thử tải GPU GTX 1060 dừng ở `85°C`/`78°C` (giây `466,87`, quạt `0%` — `docs/thu-tai-gpu.md`).
   - Thêm sổ phiên `PhienGiangVien`, schema `faceid_security` (`guard`, `manage`, `reconcile`, `maintain`), vai trò `faceid_maintenance`, lịch `pg_cron` 5 phút và tab **`Bảo mật`** cho 3 vai trò; xác minh xuyên suốt PostgREST/FastAPI/Vercel/Client, cảnh báo `24h`, khóa web mất mạng `60s`, lọc `90 ngày` không xóa. Đạt `test:security`, `test:maintenance`, `test:reliability` (`200.000` dòng giả).
4. **Mục 11.14–11.18 — Chịu Lỗi PostgreSQL, Chặn Quá Tải DB & Mạng Chập Chờn (`4dd76b7`, `6935102`, Đức):**
   - **Backend (`db.py`, `main.py`):** Chạy `SELECT 1` khi mượn kết nối từ pool để tự loại kết nối chết (8/8 lượt đọc đầu sau restart DB trả `200`), giới hạn `FACE_DB_MAX_REQUESTS=32` (`503 + Retry-After: 2`), `FACE_DB_STATEMENT_MS=5000`, `FACE_DB_IO_MS=8000` (qua FastAPI lifespan), tạm nghỉ `2s` khi DB hết hạn I/O, không tự phát lại lệnh ghi.
   - **Client (`read_retry.py`, `api_client.py`, `main_window.py`):** Giãn nhịp đọc ca/phiên `1–2`/`2–4`/`4–8`/`8–16s` + jitter + tôn trọng `Retry-After`; GET thao tác người dùng thử lại tối đa 1 lần; không tự phát lại POST; đổi ca/đăng xuất hủy sạch lịch cũ.
   - **Docker QA (`docs/benchmarks/tai-hon-hop.md`):** Đạt `npm run test:mixed` (bảo trì `200.000` phiên song song `8` máy giảm thông lượng `1,65–3,22%`; dừng đột ngột & tạm dừng Docker PostgreSQL `10,44s` hồi đủ `32/32` luồng trong `5,04s`) và `qa_biometrics.ps1 -NetworkSync` gồm `test_flapping` (`40/40` lượt phục hồi qua lỗi `429`/`503`/`504`/timeout `5,5s`, không ghi trùng).
5. **Mục 14 (`NhatKyXacThuc`), Ngoại Tuyến SQLite Client & Xác Minh Cục Bộ (`2ba514e`, `aaaa24b`, `93eccb9` + fix `_FakeConn` 02/01):**
   - Tab con **`Xác thực AI`** (`auth_logs.sql`, `auth_logs.js`) đạt `npm run test:auth`; chế độ **Ngoại tuyến SQLite 2 lượt** đã tách sạch khỏi polling trực tuyến 3s và dừng đồng bộ khi hết phiên (Backend chưa mở `/offline-cache`).
   - **Kiểm thử & benchmark trên máy Nam (`6935102` + fix `_FakeConn.closed`):** `unittest` đạt **131/139 OK, 0 lỗi, 8 bỏ qua** (8 bài Docker PG QA). Đã chạy `benchmark_ai_core.py --iterations 100 --profile` trên **RTX 2060 SUPER CUDA** (`28,17 ms`, giảm `35,2%`, nhanh gấp `11,72×` CPU `i7-9700K` `330,04 ms`, sai khác `0,0`, nhiệt độ `40,7→46,6°C`) và ghi vào `docs/hieu-nang-ai.md`.

---

## 3. Bảng Trạng Thái Thực Tế Từng Module

| Module | Đã có trong mã nguồn | Trạng thái kiểm thử thực tế |
| :--- | :--- | :--- |
| **`FaceID-Database/`** | 14 bảng `public` (gồm `PhienGiangVien`) + schema nội bộ `faceid_private`, `face_private`, `faceid_security` + vai trò `faceid_maintenance` + `check_web_contract.sql` + 4 gói SQL chờ Cloud (`10.1`, `link_auth_email`, `14`, `11.8–11.13`) | Cloud ở **Mục 10** (3 tài khoản, 2 mẫu thật). Toàn bộ SQL mới đã đạt trên Docker PG 16 cục bộ (`qa_biometrics.ps1`, `test:auth`, `test:security`, `test:maintenance`, `test:reliability`, `test:mixed`); **chưa chạy lên Cloud**. |
| **`FaceID-Backend/`** | FastAPI (`:8000`, **19/19 route** auth + session check, tự phục hồi pool `SELECT 1`, `FACE_DB_MAX_REQUESTS=32`, `FACE_DB_STATEMENT_MS=5000`, `FACE_DB_IO_MS=8000`, `biometrics.py`) + AI Core (`:8001`, 1 luồng suy luận, `FACE_AI_CAPACITY=16`, SCRFD+ArcFace, CUDA/DirectML/CPU) | **131/139 unittest đạt** trên máy Nam + **Docker `test:mixed` & `-NetworkSync` đạt** trên máy Đức. Chưa thử `options` trên Supabase Cloud/Pooler, camera thật, Supabase Auth thật hay tải GPU 15 phút ổn định nhiệt. |
| **`FaceID-Client/`** | PyQt6 (`camera_worker.py` bất đồng bộ + backoff `503`, `read_retry.py` giãn nhịp `1–16s` + jitter, đồng bộ ca 3s + `mo_luc` + `409`, hộp thoại `Phiên đăng nhập`, chế độ **Ngoại tuyến SQLite 2 lượt** + đồng bộ hàng chờ + xóa cache; `mock_api_client.py` đủ `--mock`) | **Đạt toàn bộ unit tests Client/Mock/Offline/ReadRetry & `-NetworkSync` (`test_flapping` 40/40)**. Nhập mã SV offline chạy ngay với Backend; Camera offline chờ `/offline-cache`; chưa test camera + Cloud thật. |
| **`FaceID-Administration/`** *(trong monorepo)* | 1 web chung 3 vai trò (11 mục gồm tab **`Bảo mật`** `security.js` + tab con **`Xác thực AI`** `auth_logs.js` trong `Nhật ký` + Vercel Python `/api/v1/yeu-cau-khuon-mat.py` + `capture.js` mới + liên kết email) | Production ghim sạch tại **`260cef2`** (`Ignored Build Step`). Bản `6935102` đạt toàn bộ `build`, `npm test` (`1366/375`), `test:auth`, `test:security`, `test:maintenance`, `test:reliability`, `test:mixed` trên Docker. |
| **`tools/`** *(NCKH & Vận hành)* | `capture_faces`, `face_trials`, `face_benchmark`, `liveness_lab`, `pad_calibration` (GPU/CPU + báo cáo tiếng Việt), `benchmark_ai_core`, `backup_window`, `recovery_drill`, `migrate_biometrics`, `fernet_probe` | Đã xong `benchmark_ai_core` **CUDA RTX 2060 SUPER** (`28,17 ms`, `docs/hieu-nang-ai.md`). Máy Nam có **6 lượt `Web Camera`** (`unknown`: 5 `live` chỉ 2/5 qua `0.5`, 2 lượt mới tụt `0.11–0.21`; 1 `screen` chặn 100%); **còn thiếu `print` & `replay` có gắn nhãn sáng rõ ràng.** |

---

## 4. Việc Cần Làm Tiếp Theo (Theo Thứ Tự Ưu Tiên)

1. **Thực nghiệm PAD trên máy Nam (không cần Docker — `Web Camera` + RTX 2060 SUPER):** Đo `pad_calibration.py` có chọn rõ mức sáng (`Đủ sáng`/`Thiếu sáng`/`Ngược sáng`) để giải mã 2 lượt `live` tụt điểm (`0.11–0.21`) và thu đủ `print` + `replay` phục vụ báo cáo NCKH.
2. **Mở khóa Mục 10.2 & lộ trình phát hành đồng bộ lên Cloud/Vercel:** Khi có mật khẩu DB, hoàn tất sao lưu thật (`tools/backup_window.py`) + xác minh `FERNET_KEY` gốc; rà tương thích `options` (`statement_timeout`) với Supabase Pooler và đủ 4 gói nâng cấp đang chờ trên `main` (`10.1`, `link_auth_email`, `14`, `11.8–11.18` + `pgrst.db_pre_request` theo `docs/bao-mat-phien.md` và `check_web_contract.sql`) trước mọi lần phát hành thủ công.
3. **Độ tin cậy phiên & kiểm chứng thiết bị thật (Mục 11.19 & Pha 2):** Phía máy Đức có Docker thử **Mục 11.19** (mất kết nối vượt mốc `60s` xác minh phiên, thu hồi quyền khi offline, dữ liệu chờ, phản hồi muộn & đăng nhập lại tài khoản khác) và kiểm tra tản nhiệt GPU; cả nhóm test webcam thật (`capture.js`), 2 máy thật với Supabase Auth QA và chốt có mở `/offline-cache` phía Backend hay không.

---

## 5. Lưu Ý Đặc Biệt Về Môi Trường & Git

- **`FaceID-Administration/` thuộc monorepo**; **không** `git add`/commit `FaceID-Administration-Old/` hay `/face-lab/` (trọng số `.onnx`, venv phụ & log thực nghiệm đều gitignored).
- **Cloud Supabase `vvholtqyeyvvgcjyfsqq` mặc định CHỈ ĐỌC** (`PROTOCOL.md` Mục 11); không tự `git add`/`commit`/`push`; phát hành Vercel từ `main` đã khóa thủ công (`Ignored Build Step`).
- Máy dev Nam: **Windows PowerShell 5.1** (dùng `;`, `npm.cmd`/`npx.cmd`, Python `.\.venv\Scripts\python.exe`, không có Docker). Chỉ cài **một** gói ONNX Runtime trong `.venv` (`onnxruntime-gpu[cuda,cudnn]` hoặc `onnxruntime-directml`; tránh cài trùng `onnxruntime` CPU).
