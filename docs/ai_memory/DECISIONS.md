# DECISIONS — Các Quyết Định Kiến Trúc Cốt Lõi (ADR)

> **Cập nhật lần cuối:** 2026-11-25  
> **Quy tắc file này:** Lưu *tại sao* nhóm chọn một thiết kế để AI Agent mới không tự ý "cải tiến ngược" phá vỡ thỏa thuận của nhóm hoặc góp ý của giảng viên hướng dẫn. Chỉ giữ ADR còn hiệu lực (hoặc đánh dấu `Superseded`), giữ **≤ 180 dòng**.

---

## ADR-01: Tách Dự Án Thành 2 Pha Độc Lập (Điểm Danh Cốt Lõi Trước → AI Khuôn Mặt Sau)
- **Ngày:** 2026-11-19 (góp ý GVHD, chốt kế hoạch 2026-11-25)
- **Quyết định:** Xây dựng và chạy thông suốt **Pha 1** (hệ thống điểm danh bằng nhập `ma_sv`, nhiều lớp/ca/phòng học, xác nhận giảng viên, thống kê + xuất CSV/Excel) trước khi tích hợp **Pha 2** (nhận dạng khuôn mặt thay đúng bước đầu vào `ma_sv`).
- **Lý do:** Tách tầng định danh khỏi tầng nghiệp vụ giúp kiểm chứng chắc chắn toàn bộ luồng dữ liệu, lịch học và báo cáo trên 1 máy demo trước; khi gắn AI khuôn mặt vào chỉ cần thay đầu vào mà không vỡ nghiệp vụ.

## ADR-02: Điểm Danh 2 Lượt Qua Hàng Chờ Có Giảng Viên Xác Nhận
- **Ngày:** 2026-11-15 (GVHD đồng thuận 2026-11-19)
- **Quyết định:** AI/Client không ghi thẳng vào `LichSuDiemDanh`. Luồng bắt buộc: Giảng viên mở `DotDiemDanh` (`dau_gio` hoặc `cuoi_gio`) → Nhận diện/nhập mã đưa vào `HangChoDiemDanh` (unique theo đợt + SV) → Giảng viên kiểm tra và bấm xác nhận/đóng lượt để chốt `dau_gio`/`cuoi_gio` trong `LichSuDiemDanh`.
- **Lý do:** Giảm rủi ro sai lệch nhận diện tự động, đảm bảo trách nhiệm xác nhận thực tế của giảng viên và xử lý tốt tình huống điểm danh đầu/cuối giờ hoặc học bù (`loai_ca`, `ca_goc_id`).

## ADR-03: Lưu Song Song 2 Cột Vector & Khóa Tuyệt Đối Truy Cập Từ Trình Duyệt
- **Ngày:** 2026-09-15 (siết bảo mật 2026-11-12 & 2026-11-25)
- **Quyết định:** Giữ cả `vector_tho VECTOR(512)` (phục vụ tìm kiếm cosine `pgvector`) và `vector_khuon_mat BYTEA` (template mã hóa Fernet). Không gộp 2 cột. Trên Supabase, khóa đọc 2 cột vector ở cấp độ cột (`REVOKE` + chỉ `GRANT SELECT` cột an toàn) và chỉ cho Web đọc qua view `v_sinh_vien_an_toan` / `v_yeu_cau_khuon_mat_an_toan`. Không lưu ảnh khuôn mặt thô dài hạn.
- **Lý do:** Bảo vệ dữ liệu sinh trắc học khỏi rò rỉ qua `sb_publishable_...` / trình duyệt trong khi vẫn giữ hiệu năng truy vấn vector ở Backend.

## ADR-04: Quan Hệ Đa Lớp `LopHoc_SinhVien` (n-n) Song Song Với `SinhVien.lop_id`
- **Ngày:** 2026-11-25
- **Quyết định:** Thêm bảng trung gian `LopHoc_SinhVien` (có backfill + trigger đồng bộ từ `SinhVien.lop_id`), vẫn giữ `SinhVien.lop_id` làm lớp hành chính mặc định. Backend điểm danh và tra cứu phải lọc theo `LopHoc_SinhVien`.
- **Lý do:** Đáp ứng bài toán 1 sinh viên học nhiều lớp học phần khác nhau mà không phá vỡ tương thích ngược của schema và code cũ.

## ADR-05: Tách Đăng Ký Khuôn Mặt Khỏi Client PyQt & Thêm Hàng Chờ Duyệt Khi Sinh Viên Tự Nộp
- **Ngày:** 2026-11-16 (mở rộng 2026-11-25)
- **Quyết định:** Gỡ chức năng đăng ký khỏi máy quét `FaceID-Client` để Client chỉ làm nhiệm vụ điểm danh. Việc đăng ký/quản lý hồ sơ chuyển sang `FaceID-Administration` (hỗ trợ **1–5 ảnh**, bao gồm cả 1 ảnh thẻ 3×4 rõ nét). Nếu `sinh_vien` tự nộp mẫu khuôn mặt, mẫu phải vào `YeuCauDangKyKhuonMat` ở trạng thái `cho_duyet` để `dev_admin` hoặc `giang_vien` phụ trách duyệt qua RPC `rpc_duyet_yeu_cau_khuon_mat` (xóa ảnh xem trước tạm ngay khi duyệt/từ chối).
- **Lý do:** Tránh quá tải trách nhiệm trên máy quét tại lớp và chống gian lận danh tính ngay từ khâu nạp khuôn mặt đầu vào.

## ADR-06: Kiến Trúc Triển Khai Lai (Vercel + Supabase + Cloudflare Tunnel Runtime URL)
- **Ngày:** 2026-11-18
- **Quyết định:** Web quản trị deploy lên Vercel (HTTPS), CSDL + Auth đặt trên Supabase Cloud, còn Backend + AI Core chạy ở máy trạm có GPU qua Cloudflare Quick Tunnel. Cho phép riêng `dev_admin` cập nhật URL Tunnel trực tiếp trên giao diện (`localStorage` key `faceid_custom_backend_url`).
- **Lý do:** Không cần mở port mạng nhà hay redeploy Vercel mỗi khi Quick Tunnel đổi URL sau khi tắt/bật máy trạm.

## ADR-07: Ranh Giới Hợp Đồng AI Core & Chiến Lược Offline Tương Lai
- **Ngày:** 2026-09-15 & 2026-11-01/12
- **Quyết định:**
  1. Không tự ý đổi tên field trong hợp đồng AI Core (`FaceID-Backend/ai_service/`) nếu chưa có sự thống nhất của 2 thành viên (Nam & Đức). Mọi chuyển đổi format (`embedding` ↔ dạng phẳng) phải nằm gọn trong `FaceID-Backend/ai_core_client.py`.
  2. Về lâu dài, Client sẽ chạy **cùng** model pack InsightFace `buffalo_l` + cache SQLite **tối thiểu** (mã hóa Fernet theo máy, kiểm tra `vector_version = 'insightface_buffalo_l_v1'`) để chịu được mất mạng / sập server. Hiện mới dừng ở module độc lập `local_attendance_core.py`.

## ADR-08: Tách Riêng Kho Tri Thức AI (`docs/ai_memory/`) Khỏi Nhật Ký Con Người (`nhật ký dự án.txt`)
- **Ngày:** 2026-11-25
- **Quyết định:** Giữ `nhật ký dự án.txt` làm tài liệu cộng dồn chi tiết cho con người đọc và viết báo cáo (không cắt xén lịch sử). Toàn bộ bộ nhớ vận hành gọn nhẹ cho AI Agent (tự cập nhật, có giới hạn dòng) đặt riêng tại `docs/ai_memory/` kết hợp `AGENTS.md` / `CLAUDE.md` và `.agents/rules/`.
- **Lý do:** Tránh nhồi hàng nghìn dòng log lịch sử vào context window mỗi lần mở phiên mới, đồng thời giúp chuyển đổi mượt mà giữa các đoạn chat, model và AI Agent khác nhau mà không mất tri thức.
