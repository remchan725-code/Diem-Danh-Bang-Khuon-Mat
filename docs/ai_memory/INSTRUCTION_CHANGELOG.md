# INSTRUCTION_CHANGELOG — Lịch Sử Tiến Hóa System Instructions

> **Mục đích:** Ghi vết mọi thay đổi đối với `AGENTS.md`, `CLAUDE.md` và `.agents/rules/*.md` để chủ dự án dễ kiểm soát, đối chiếu và rollback nếu một quy tắc mới không hiệu quả. Giữ **≤ 100 dòng** (nén các mốc cũ nhất khi vượt ngưỡng).

---

## Lịch Sử Thay Đổi

- **[2026-11-25 | v2.0 | Khởi tạo hệ thống tri thức AI tách riêng & cơ chế tự cập nhật]**
  - **File tạo/cập nhật:** Tạo `AGENTS.md`, `.agents/rules/memory-maintenance.md`, `.agents/rules/database-security.md`, bộ `docs/ai_memory/*` (`README.md`, `CURRENT_STATE.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `KNOWN_ISSUES.md`, `INSTRUCTION_CHANGELOG.md`); cập nhật đồng bộ `CLAUDE.md`.
  - **Lý do:** (1) Antigravity tự nạp `AGENTS.md` + `.agents/rules/*.md` chứ không tự nạp `CLAUDE.md`; (2) `CLAUDE.md` bản 25/10 đã cũ so với hiện trạng dự án (thiếu `FaceID-Administration`, Supabase RLS, 9 bảng hiện tại, Pha 1/Pha 2) và có nhầm tên cột `vector_ma_hoa` → sửa thành `vector_khuon_mat`; (3) tách bộ nhớ gọn cho AI Agent khỏi `nhật ký dự án.txt` (file chi tiết cho con người đọc) để chống phình context khi chat dài hơi và chuyển đổi mượt giữa các AI Agent; (4) bổ sung giao thức **Self-Updating Instructions** có kiểm soát.
  - **Bảo toàn:** Giữ nguyên 100% chi tiết 4 nguyên tắc coding cốt lõi và phong cách làm việc/giảng giải với chủ dự án từ `CLAUDE.md` gốc; giữ nguyên `nhật ký dự án.txt` không sửa đổi.

- **[2026-10-25 | v1.0 | Khởi tạo `CLAUDE.md` ban đầu]**
  - Thiết lập bộ behavioral guidelines (Part 1) và project context + cách phối hợp với chủ dự án (Part 2).
