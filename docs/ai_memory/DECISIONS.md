# DECISIONS — Các Quyết Định Kiến Trúc Cốt Lõi (ADR)

> **Cập nhật lần cuối:** 2026-12-28 (20:35)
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
- **Ngày:** 2026-09-15 (siết bảo mật 2026-11-12, 2026-11-25, 2026-12-27)
- **Quyết định:** Giữ cả `vector_tho VECTOR(512)` (truy vấn cosine `pgvector`) và `vector_khuon_mat BYTEA` (mã hóa Fernet). Khóa đọc ở mức cột (`REVOKE` + chỉ `GRANT SELECT` cột an toàn), thu hồi `DELETE` trực tiếp trên `SinhVien` từ `authenticated`, trình duyệt chỉ đọc qua `v_sinh_vien_an_toan` / `v_yeu_cau_khuon_mat_an_toan`. Không lưu ảnh mặt thô dài hạn.
- **Lý do:** Ngăn rò rỉ dữ liệu sinh trắc học qua khóa công khai trình duyệt mà vẫn giữ tốc độ tìm kiếm vector ở Backend.

## ADR-04: Quan Hệ Đa Lớp `LopHoc_SinhVien` (n-n) Song Song Với `SinhVien.lop_id`
- **Ngày:** 2026-11-25
- **Quyết định:** Dùng bảng trung gian `LopHoc_SinhVien` (có backfill + trigger đồng bộ từ `SinhVien.lop_id`), giữ `SinhVien.lop_id` làm lớp hành chính chính. Đổi lớp chính vẫn giữ liên kết lớp học phần cũ. Backend kiểm tra cả `SinhVien.lop_id` và `LopHoc_SinhVien`.
- **Lý do:** Hỗ trợ 1 sinh viên học nhiều lớp học phần mà vẫn tương thích ngược với schema cũ.

## ADR-05: Tách Đăng Ký Khuôn Mặt Khỏi PyQt & Hàng Chờ Duyệt Khi Sinh Viên Tự Nộp
- **Ngày:** 2026-11-16 (mở rộng 2026-11-25)
- **Quyết định:** `FaceID-Client` chỉ làm nhiệm vụ điểm danh. Đăng ký khuôn mặt (hỗ trợ **1–5 ảnh**, gồm cả 1 ảnh thẻ 3×4 rõ nét) chuyển sang Web Admin. Sinh viên tự nộp mẫu phải đi qua hàng chờ `YeuCauDangKyKhuonMat` (`cho_duyet`) để `dev_admin`/`giang_vien` phụ trách duyệt qua `rpc_duyet_yeu_cau_khuon_mat` (xóa ảnh xem trước tạm ngay khi xử lý).
- **Lý do:** Tránh quá tải máy quét tại lớp và chống gian lận danh tính ngay từ đầu vào.

## ADR-06: Kiến Trúc Triển Khai Lai (Vercel + Supabase + Cloudflare Tunnel Runtime URL)
- **Ngày:** 2026-11-18 *(Cập nhật 2026-12-27: Web Admin đã deploy bản tĩnh lên `https://faceid-admin.vercel.app/` từ `dist`, chưa nối tự động Git; phần Runtime Backend URL + Tunnel giữ cho Pha 2)*
- **Quyết định:** Web Admin triển khai tĩnh lên Vercel, CSDL + Auth đặt trên Supabase Cloud (`vvholtqyeyvvgcjyfsqq`); khi nối máy trạm GPU cục bộ ở Pha 2, cho riêng `dev_admin` đổi URL Backend AI Core runtime để không phải redeploy mỗi lần Tunnel đổi địa chỉ.

## ADR-07: Ranh Giới Hợp Đồng AI Core & Chiến Lược Offline Tương Lai
- **Ngày:** 2026-09-15 & 2026-11-01/12
- **Quyết định:** Không tự ý đổi hợp đồng AI Core (`embedding` ↔ `vector`) khi chưa có sự thống nhất của 2 thành viên; chuyển đổi tại `FaceID-Backend/ai_core_client.py`. Chiến lược Offline tương lai dùng chung model `buffalo_l` + cache SQLite tối thiểu (`local_attendance_core.py`, hiện chưa nối GUI).

## ADR-08: Giao Thức Chung `PROTOCOL.md` & Tách Kho Tri Thức AI Khỏi Nhật Ký Con Người
- **Ngày:** 2026-11-25 *(Cập nhật 2026-12-26/27: `PROTOCOL.md` thay thế `AGENTS.md`, `CLAUDE.md`, `CODEX.md`)*
- **Quyết định:** Gom toàn bộ quy trình phối hợp phòng Backend, kiểm thử, bảo mật, Git và nghiên cứu khoa học vào `PROTOCOL.md`. Giữ `nhật ký dự án.txt` làm hồ sơ cộng dồn cho con người (không cắt xén lịch sử) và `docs/ai_memory/` làm bộ nhớ gọn cho AI Agent.

## ADR-09: Quy Tắc Chốt Trạng Thái Điểm Danh 2 Lượt
- **Ngày:** 2026-12-26 (`PROTOCOL.md` Mục 07)
- **Quyết định:** Giảng viên chốt riêng `dau_gio` và `cuoi_gio`. Trước khi chốt đủ cả hai, kết quả chỉ là tạm thời (`cho_chot`). Khi cả hai lượt đã đóng (`dong_luc IS NOT NULL`), **chỉ tổ hợp `1–1` (`dau_gio && cuoi_gio`) tính `co_mat`**; các tổ hợp `1–0`, `0–1`, `0–0` đều tính `vang` (bao gồm sinh viên chưa từng gửi mã). Sửa thủ công qua `rpc_dieu_chinh_diem_danh` chỉ được thực hiện sau khi chốt đủ hai lượt và vẫn chặn chọn `co_mat`/`tre` nếu thiếu 1 trong 2 mốc.
- **Lý do:** Đảm bảo minh bạch, nhất quán giữa Backend, RPC và báo cáo chuyên cần.

## ADR-10: Cải Tổ 100% Web Admin Về Monorepo Với Vanilla JS + Vite + Supabase JS
- **Ngày:** 2026-12-27 (commit `222f6f0`, `8aab2a2`)
- **Quyết định:** Thay thế bản prototype React/TS/Tailwind (repo con riêng cũ) bằng `FaceID-Administration/` đặt thẳng trong monorepo, viết gọn bằng Vanilla JS (ES Modules) + Vite + Supabase JS, lưu phiên hoàn toàn trên RAM (`persistSession: false`), mọi ghi dữ liệu qua RPC và kiểm thử tích hợp bằng Docker QA (`qa-auth.js`).
- **Lý do:** Nhẹ, đồng bộ 1 repo duy nhất giữa 2 thành viên, dễ kiểm soát bảo mật phiên/RLS và kiểm thử tự động thật; các tính năng nghiệp vụ còn thiếu từ prototype cũ sẽ được bổ sung dần trên nền mới theo checklist ngày 27/12 trong `nhật ký dự án.txt`.

## ADR-11: Xác Thực Giảng Viên Qua Supabase Auth + Bảng Quản Trị (Không Dùng Metadata)
- **Ngày:** 2026-12-26 *(mở rộng 2026-12-28 cho `AdminDep` và `StudentDep` — đủ 14/14 route FastAPI)*
- **Quyết định:** Backend xác minh Bearer token qua `SUPABASE_URL/auth/v1/user` (chỉ dùng publishable key, không service role) rồi kiểm tra trực tiếp `NguoiDungHeThong`, `PhanCongGiangVien` và `SinhVien.user_id` trong PostgreSQL với khóa `FOR SHARE`. Không dùng `app_metadata`/`user_metadata` để cấp quyền.
- **Lý do:** Thu hồi quyền / đổi phân công có hiệu lực ngay lập tức trên cả Web Admin (RLS) và Backend mà không phụ thuộc thời hạn JWT cũ.

## ADR-12: Tách Bộ Lọc Chất Lượng Ảnh, Chống Giả Mạo Thử Nghiệm (`FACE_LIVENESS`) & Kỷ Luật Hiệu Chỉnh Ngưỡng
- **Ngày:** 2026-12-28 (`1987ab1`, `42c87f9`, `a1d512e`; `docs/face_benchmark.md`, `docs/liveness.md`)
- **Quyết định:**
  1. AI Core lọc độ sáng/độ nét từng khuôn mặt trước khi trả vector; tích hợp chống giả mạo trực tuyến theo 4 chế độ `FACE_LIVENESS` (`off` mặc định, `head_turn`, `passive` bằng `anti-spoof-mn3` ONNX CPU kiểm tra SHA-384, `hybrid`). Trọng số và log thực nghiệm đặt trong `/face-lab/` (gitignored), tuyệt đối không lưu hình camera hay vector vào log và không đưa lên Cloud.
  2. Giữ nguyên `FACE_LIVENESS=off`, `FACE_PAD_THRESHOLD=0.5`, `NGUONG_KHOP=0.4` cho đến khi thu đủ mẫu có sự đồng ý của nhiều người, đủ 4 nhóm (`live`/`print`/`screen`/`replay`), tách tập hiệu chỉnh khỏi tập đánh giá theo `PROTOCOL.md` Mục 16.
- **Lý do:** Tránh công bố hoặc hạ ngưỡng theo cỡ mẫu nhỏ vài lượt, đảm bảo giá trị khoa học cho báo cáo NCKH và không làm hỏng luồng điểm danh Pha 1.
