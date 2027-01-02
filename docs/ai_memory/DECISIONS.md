# DECISIONS — Các Quyết Định Kiến Trúc Cốt Lõi (ADR)

> **Cập nhật lần cuối:** 2027-01-02 (22:40)
>
> **Quy tắc file này:** Lưu *tại sao* nhóm chọn một thiết kế để AI Agent mới không tự ý "cải tiến ngược" phá vỡ thỏa thuận của nhóm hoặc góp ý GVHD. Chỉ giữ ADR còn hiệu lực (hoặc đánh dấu `Superseded`), giữ **≤ 180 dòng**.

---

## ADR-01: Tách Dự Án Thành 2 Pha Độc Lập (Điểm Danh Cốt Lõi Trước → AI Khuôn Mặt Sau)
- **Ngày:** 2026-11-19 (góp ý GVHD, chốt kế hoạch 2026-11-25)
- **Quyết định:** Xây dựng và chạy thông suốt **Pha 1** (điểm danh bằng nhập `ma_sv`, nhiều lớp/ca/phòng học, xác nhận giảng viên, thống kê + xuất CSV/Excel) trước khi nối **Pha 2** (nhận dạng khuôn mặt thay đúng bước đầu vào `ma_sv`).
- **Lý do:** Tách tầng định danh khỏi tầng nghiệp vụ để kiểm chứng chắc chắn luồng dữ liệu, phân quyền và báo cáo trước khi gắn AI.

## ADR-02: Điểm Danh 2 Lượt Qua Hàng Chờ Có Giảng Viên Xác Nhận
- **Ngày:** 2026-11-15 (GVHD đồng thuận 2026-11-19)
- **Quyết định:** AI/Client không ghi thẳng vào `LichSuDiemDanh`. Luồng bắt buộc: mở `DotDiemDanh` (`dau_gio`/`cuoi_gio`) → đưa vào `HangChoDiemDanh` (unique theo đợt + SV) → giảng viên kiểm tra và xác nhận/đóng lượt để chốt `LichSuDiemDanh`.
- **Lý do:** Giảm rủi ro nhận diện sai, đảm bảo trách nhiệm xác nhận thực tế của giảng viên.

## ADR-03: Lưu Song Song 2 Cột Vector & Khóa Tuyệt Đối Truy Cập Từ Trình Duyệt
- **Ngày:** 2026-09-15 (siết bảo mật 2026-11-12, 2026-11-25, 2026-12-27; tiến hóa tiếp theo ADR-15)
- **Quyết định:** Giữ cả `vector_tho VECTOR(512)` (truy vấn cosine `pgvector`) và `vector_khuon_mat BYTEA` (mã hóa Fernet) ở mốc Mục 10. Khóa đọc ở mức cột (`REVOKE` + chỉ `GRANT SELECT` cột an toàn), thu hồi `DELETE` trực tiếp trên `SinhVien` từ `authenticated`, trình duyệt chỉ đọc qua `v_sinh_vien_an_toan` / `v_yeu_cau_khuon_mat_an_toan`. Không lưu ảnh mặt thô dài hạn.
- **Lý do:** Ngăn rò rỉ dữ liệu sinh trắc học qua khóa công khai trình duyệt mà vẫn giữ tốc độ tìm kiếm vector ở Backend.

## ADR-04: Quan Hệ Đa Lớp `LopHoc_SinhVien` (n-n) Song Song Với `SinhVien.lop_id`
- **Ngày:** 2026-11-25
- **Quyết định:** Dùng bảng trung gian `LopHoc_SinhVien` (có backfill + trigger đồng bộ từ `SinhVien.lop_id`), giữ `SinhVien.lop_id` làm lớp hành chính chính. Đổi lớp chính vẫn giữ liên kết lớp học phần cũ. Backend kiểm tra cả `SinhVien.lop_id` và `LopHoc_SinhVien`.
- **Lý do:** Hỗ trợ 1 sinh viên học nhiều lớp học phần mà vẫn tương thích ngược với schema cũ.

## ADR-05: Tách Đăng Ký Khuôn Mặt Khỏi PyQt & Hàng Chờ Duyệt Khi Sinh Viên Tự Nộp
- **Ngày:** 2026-11-16 (mở rộng 2026-11-25)
- **Quyết định:** `FaceID-Client` chỉ làm nhiệm vụ điểm danh. Đăng ký khuôn mặt (hỗ trợ **1–5 ảnh**, gồm cả 1 ảnh thẻ 3×4 rõ nét) chuyển sang Web Admin. Sinh viên tự nộp mẫu phải đi qua hàng chờ `YeuCauDangKyKhuonMat` (`cho_duyet`) để `dev_admin`/`giang_vien` phụ trách duyệt qua `rpc_duyet_yeu_cau_khuon_mat` (xóa ảnh xem trước tạm ngay khi xử lý).
- **Lý do:** Tránh quá tải máy quét tại lớp và chống gian lận danh tính ngay từ đầu vào.

## ADR-06: Kiến Trúc Triển Khai Lai (Vercel Thủ Công + Supabase + Serverless Đăng Ký Mặt)
- **Ngày:** 2026-11-18 *(Cập nhật 2026-12-31 `3c82b06`: bật `Ignored Build Step` trên Vercel chặn auto-deploy từ `main`; phát hành Production thủ công sau khi kiểm tra `check_web_contract.sql`)*
- **Quyết định:** Web chung 3 vai trò triển khai trên Vercel (`https://diem-danh-bang-khuon-mat.vercel.app/`), CSDL + Auth trên Supabase Cloud (`vvholtqyeyvvgcjyfsqq`). Điểm danh thời gian thực tại lớp dùng `FaceID-Client` + `FaceID-Backend` + AI Core cục bộ (GPU/CPU); sinh viên tự nộp mẫu khuôn mặt trên Web qua Vercel Python serverless (`face_engine.py` ONNX CPU) + `face_submit.sql`. Mọi phát hành Production phải đối chiếu tương thích RPC bằng `check_web_contract.sql` trước khi redeploy thủ công.

## ADR-07: Ranh Giới Hợp Đồng AI Core & Chiến Lược Ngoại Tuyến SQLite
- **Ngày:** 2026-09-15 & 2026-11-01/12 *(Cập nhật 2027-01-01/02 `aaaa24b`, `93eccb9`, `26b45d8`)*
- **Quyết định:** Không tự ý đổi hợp đồng AI Core (`embedding` ↔ `vector`) khi chưa thống nhất giữa 2 thành viên; chuyển đổi tại `FaceID-Backend/ai_core_client.py`. Chế độ ngoại tuyến phía Client dùng chung model `buffalo_l` + SQLite mã hóa vector `LOCAL_FERNET_KEY` (`local_attendance_core.py`), cô lập kho theo tài khoản giảng viên (xem thêm ADR-18); chưa mở endpoint `/offline-cache` ở `FaceID-Backend` cho đến khi thống nhất chính sách bảo mật & audit.

## ADR-08: Giao Thức Chung `PROTOCOL.md` & Tách Kho Tri Thức AI Khỏi Nhật Ký Con Người
- **Ngày:** 2026-11-25 *(Cập nhật 2026-12-26/27: `PROTOCOL.md` thay thế `AGENTS.md`, `CLAUDE.md`, `CODEX.md`)*
- **Quyết định:** Gom toàn bộ quy trình phối hợp phòng Backend, kiểm thử, bảo mật, Git và nghiên cứu khoa học vào `PROTOCOL.md`. Giữ `nhật ký dự án.txt` làm hồ sơ cộng dồn cho con người (không cắt xén lịch sử) và `docs/ai_memory/` làm bộ nhớ gọn cho AI Agent.

## ADR-09: Quy Tắc Chốt Trạng Thái Điểm Danh 2 Lượt
- **Ngày:** 2026-12-26 (`PROTOCOL.md` Mục 07)
- **Quyết định:** Giảng viên chốt riêng `dau_gio` và `cuoi_gio`. Trước khi chốt đủ cả hai, kết quả chỉ là tạm thời (`cho_chot`). Khi cả hai lượt đã đóng (`dong_luc IS NOT NULL`), **chỉ tổ hợp `1–1` (`dau_gio && cuoi_gio`) tính `co_mat`**; các tổ hợp `1–0`, `0–1`, `0–0` đều tính `vang` (bao gồm sinh viên chưa từng gửi mã). Sửa thủ công qua `rpc_dieu_chinh_diem_danh` chỉ được thực hiện sau khi chốt đủ hai lượt và vẫn chặn chọn `co_mat`/`tre` nếu thiếu 1 trong 2 mốc.
- **Lý do:** Đảm bảo minh bạch, nhất quán giữa Backend, RPC và báo cáo chuyên cần.

## ADR-10: Một Web Chung 3 Vai Trò Trong Monorepo (Vanilla JS + Vite + Supabase JS)
- **Ngày:** 2026-12-27 *(Cập nhật 2026-12-29 Mục 9 web chung 3 vai trò & 2026-12-30 `260cef2` khôi phục phiên khi F5)*
- **Quyết định:** Hợp nhất Web Admin và cổng `sinh_vien` vào một ứng dụng Vanilla JS (ESM) + Vite + Supabase JS trong `FaceID-Administration/`. Mặc định giữ phiên trong tab khi F5 (`sessionStorage`), chỉ lưu qua lần mở trình duyệt sau khi người dùng chủ động chọn *"Ghi nhớ đăng nhập trên máy cá nhân"*, và luôn xác minh lại vai trò/trạng thái từ DB khi mở trang. Mọi ghi dữ liệu qua RPC có kiểm thử tích hợp bằng Docker QA (`qa-auth.js`).
- **Lý do:** Một địa chỉ duy nhất, nhẹ, cân bằng giữa trải nghiệm khi tải lại trang và an toàn trên máy dùng chung, dễ kiểm soát RLS và kiểm thử tự động.

## ADR-11: Xác Thực Qua Supabase Auth + Bảng Quản Trị (Không Dùng Metadata)
- **Ngày:** 2026-12-26 *(mở rộng 2026-12-28 & 2027-01-01/02 cho đủ 21/21 route FastAPI kèm kiểm tra phiên)*
- **Quyết định:** Backend xác minh Bearer token qua `SUPABASE_URL/auth/v1/user` (chỉ dùng publishable key, không service role) rồi kiểm tra trực tiếp `NguoiDungHeThong`, `PhanCongGiangVien`, `SinhVien.user_id` và sổ phiên `PhienGiangVien`/`auth.sessions` trong PostgreSQL với khóa `FOR SHARE`. Không dùng `app_metadata`/`user_metadata` để cấp quyền.
- **Lý do:** Thu hồi quyền, đổi phân công hoặc đăng xuất từ xa có hiệu lực ngay lập tức trên cả Web Admin và Backend mà không phụ thuộc thời hạn JWT cũ.

## ADR-12: Tách Bộ Lọc Chất Lượng Ảnh, Chống Giả Mạo Thử Nghiệm (`FACE_LIVENESS`) & Kỷ Luật Hiệu Chỉnh Ngưỡng
- **Ngày:** 2026-12-28 (`1987ab1`, `42c87f9`, `a1d512e`; `docs/face_benchmark.md`, `docs/liveness.md`)
- **Quyết định:**
  1. AI Core lọc độ sáng/độ nét từng khuôn mặt trước khi trả vector; tích hợp chống giả mạo trực tuyến theo 4 chế độ `FACE_LIVENESS` (`off` mặc định, `head_turn`, `passive` bằng `anti-spoof-mn3` ONNX kiểm tra SHA-384, `hybrid`). Trọng số và log thực nghiệm đặt trong `/face-lab/` (gitignored), tuyệt đối không lưu hình camera hay vector vào log và không đưa lên Cloud.
  2. Giữ nguyên `FACE_LIVENESS=off`, `FACE_PAD_THRESHOLD=0.5`, `NGUONG_KHOP=0.4` cho đến khi thu đủ mẫu có sự đồng ý của nhiều người, đủ 4 nhóm (`live`/`print`/`screen`/`replay`), tách tập hiệu chỉnh khỏi tập đánh giá theo `PROTOCOL.md` Mục 16.
- **Lý do:** Tránh công bố hoặc hạ ngưỡng theo cỡ mẫu nhỏ vài lượt, đảm bảo giá trị khoa học cho báo cáo NCKH và không làm hỏng luồng điểm danh Pha 1.

## ADR-13: Đăng Ký Khuôn Mặt Serverless Cùng Tên Miền Với Xác Thực 2 Lớp (`face_submit.sql`)
- **Ngày:** 2026-12-30 (commits `315ecdf` → `74b893a`)
- **Quyết định:** Chạy trích xuất vector `buffalo_l` ONNX CPU ngay trên Vercel Python function (`FaceID-Administration/api/v1/yeu-cau-khuon-mat.py`, kiểm tra SHA-256 trọng số trong RAM, retry ảnh cận mặt ở tỉ lệ chuẩn hóa). Không dùng khóa `service_role`; hàm dùng JWT phiên của sinh viên kèm header bí mật máy chủ `x-face-submit` đối chiếu SHA-256 tại `face_private.gateway` trong `face_submission_create()`.
- **Lý do:** Loại bỏ lỗi DNS/gián đoạn của Cloudflare Quick Tunnel cho đăng ký khuôn mặt web mà vẫn giữ nguyên tắc không lộ khóa bí mật hay quyền vượt RLS ra trình duyệt.

## ADR-14: Tối Ưu AI Core (SCRFD + ArcFace), Pool Kết Nối Tùy Chọn & Tách `device_id` (Mục 11)
- **Ngày:** 2027-01-01 (commit `ca39461`, `docs/hieu-nang-ai.md`)
- **Quyết định:** Chỉ nạp `allowed_modules=["detection", "recognition"]` trong `FaceAnalysis(buffalo_l)` (bỏ 3 mô hình phụ không dùng); mỗi tiến trình `FaceID-Client` tự phát UUID `device_id` để tách trạng thái thử thách quay đầu khi nhiều máy cùng đăng nhập 1 giảng viên; chặn khớp mập mờ đồng hạng (`khong_ro_danh_tinh`); cung cấp pool PostgreSQL tùy chọn `FACE_SCAN_POOL_SIZE` (mặc định `0`).
- **Lý do:** Giảm >31% độ trễ suy luận không đổi kết quả số học, chống ghép động tác giữa nhiều máy quét và ổn định dưới tải đồng thời 8–16 thiết bị.

## ADR-15: Chuyển Đổi Bảo Mật Sinh Trắc Học Mục 10.1 Có Cổng Chặn Mục 10.2
- **Ngày:** 2026-12-30/31 (`a48698b`, `3c82b06`, `docs/bao-mat-sinh-trac-hoc.md`)
- **Quyết định:** Hướng đích của Mục 10.1 là bỏ lưu `vector_tho` trong DB (chỉ giữ bản mã Fernet và so khớp cosine trong RAM tại Backend), mã hóa ảnh đối chiếu AES-256-GCM hạn 14 ngày kèm cron dọn mỗi 5 phút và cho sinh viên tự thu hồi (`THU_HOI_MAU`). **Cấm phát hành lẻ** Web, API hoặc SQL của Mục 10.1; chỉ chuyển đổi đồng bộ sau khi hoàn tất Mục 10.2 (sao lưu thật qua `tools/backup_window.py`, khôi phục cô lập và xác minh `FERNET_KEY` gốc).
- **Lý do:** Tránh mất khả năng giải mã dữ liệu sinh trắc học thật hoặc gây lỗi lệch giao thức giữa Vercel và Supabase Cloud.

## ADR-16: Chống Quá Tải AI, Đồng Bộ Ca Đa Thiết Bị & Vòng Đời Phiên Xuyên Suốt (Mục 11.1–11.13)
- **Ngày:** 2027-01-01 (commits `93eccb9`, `a6df419`, `docs/thu-tai-gpu.md`, `docs/bao-mat-phien.md`)
- **Quyết định:**
  1. AI Core giới hạn 1 luồng suy luận + hàng đợi `FACE_AI_CAPACITY=16`, đầy trả `503 + Retry-After: 1`; Client giữ preview, giãn nhịp `2/4/8/16s` + jitter, đồng bộ ca mỗi 3 giây, **không tự lặp lại lệnh mở/chốt khi mất phản hồi** (chỉ đọc lại và đối chiếu `mo_luc`).
  2. Quản lý phiên tập trung 3 vai trò qua `PhienGiangVien` + `faceid_security.guard()` (`pgrst.db_pre_request`) + xác minh lại trước ghi sau AI ở FastAPI và Vercel API; không lưu mật khẩu/token/ảnh vào sổ phiên.
  3. Đối soát `auth.sessions` ghi `auth_end` (theo phiên và qua `pg_cron` 5 phút dưới vai trò giới hạn quyền `faceid_maintenance`); mất tín hiệu `>= 24h` chỉ cảnh báo, web mất kiểm tra phiên `>= 60s` khóa màn hình chờ xác minh lại, nhật ký đóng `>= 90 ngày` chỉ thống kê/lọc và **không tự xóa**.
- **Lý do:** Giữ nhất quán dữ liệu khi nhiều thiết bị thao tác đồng thời hoặc đứt mạng, chặn phiên đã thu hồi ngay cả sau làm mới token và tránh xóa nhầm bằng chứng audit.

## ADR-17: Tự Phục Hồi Pool DB, Giới Hạn Quá Tải Backend & Giãn Nhịp Đọc Có Jitter (Mục 11.14–11.18)
- **Ngày:** 2027-01-02 (commits `4dd76b7`, `6935102`, `docs/benchmarks/tai-hon-hop.md`)
- **Quyết định:**
  1. `FaceID-Backend/db.py` chạy `SELECT 1` khi mượn kết nối từ pool để tự loại kết nối chết; đặt giới hạn mặc định `FACE_DB_MAX_REQUESTS=32` (`503 + Retry-After: 2`), `FACE_DB_STATEMENT_MS=5000`, `FACE_DB_IO_MS=8000` (qua FastAPI lifespan) và tạm nghỉ `2s` khi DB hết hạn I/O/mở kết nối thất bại.
  2. `FaceID-Client/read_retry.py` giãn nhịp đọc trạng thái ca/phiên `1–2`/`2–4`/`4–8`/`8–16s` cộng jitter ngẫu nhiên và tôn trọng `Retry-After`; GET theo thao tác người dùng thử lại tối đa 1 lần; **không bao giờ tự phát lại POST**; đổi ca hoặc đăng xuất hủy sạch lịch chờ cũ.
- **Lý do:** Chống hiệu ứng đổ xô (thundering herd) khi nhiều máy cùng kết nối lại sau sự cố DB/mạng mà vẫn bảo toàn tuyệt đối chống ghi trùng.

## ADR-18: Cô Lập Kho SQLite Theo Tài Khoản, Phục Hồi Bản Ghi Cũ & Xử Lý Ngoại Lệ (Mục 11.19–11.23)
- **Ngày:** 2027-01-02 (commit `26b45d8`, `docs/benchmarks/tai-hon-hop.md`)
- **Quyết định:**
  1. Mọi tác vụ nền của `FaceID-Client` gắn chặt với phiên lúc tạo; quá `60s` không xác minh được phiên tự đăng xuất cục bộ sạch. Kho SQLite ngoại tuyến tách theo `SHA-256(SUPABASE_URL + "\n" + UUID)` (`accounts/<mã kho>/attendance.sqlite3`, kho demo dùng `demo`); giữ nguyên tệp chung cũ, không tự gán chủ hay tự gửi.
  2. Phục hồi từng dòng cũ thực hiện thủ công qua `GET /api/v1/ca-hoc/{id}/doi-soat` + `offline_recovery.py` (`mode=ro` trên tệp nguồn, ghi dấu vào `recovery.sqlite3` và `recovery_rounds` trong cùng giao dịch), đồng bộ qua `POST /api/v1/diem-danh/phuc-hoi` (`chi_kiem_tra=true` + kiểm tra `mo_luc` chống gửi nhầm sang lượt mở lại và chống trùng nhiều máy).
  3. Ngoại lệ và nhật ký đồng bộ (`sync_events`) quản lý cục bộ theo tài khoản qua `sync_exceptions.py` (kiểm tra lại chỉ đọc, tạm giữ/gửi lại từng dòng bắt buộc nhập lý do, không ép ghi đè hay xóa lịch sử máy chủ).
- **Lý do:** Ngăn lẫn dữ liệu điểm danh ngoại tuyến khi nhiều giảng viên dùng chung một máy tính phòng học và giữ nguyên tính bất biến/chống ghi trùng của hàng chờ máy chủ.
