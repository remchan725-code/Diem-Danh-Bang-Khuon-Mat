# INSTRUCTION_CHANGELOG — Lịch Sử Tiến Hóa System Instructions

> **Mục đích:** Ghi vết mọi thay đổi đối với giao thức gốc (`PROTOCOL.md`) và `.agents/rules/*.md` để chủ dự án dễ kiểm soát, đối chiếu và rollback nếu một quy tắc mới không hiệu quả. Giữ **≤ 100 dòng** (nén các mốc cũ nhất khi vượt ngưỡng).

---

## Lịch Sử Thay Đổi

- **[2026-12-30 | v3.3 | Chuẩn hóa lời tóm tắt commit GitHub gộp 1 khối bằng tiếng Việt]**
  - **File cập nhật:** `.agents/rules/memory-maintenance.md` (Mục 3).
  - **Lý do:** Theo yêu cầu của chủ dự án (`28–29/12`), gộp tiêu đề + mô tả commit vào 1 khối code duy nhất và mặc định viết bằng tiếng Việt sau mỗi nhiệm vụ chỉnh sửa file.

- **[2026-12-28 | v3.2 | Bổ sung quy ước tự viết lời tóm tắt commit GitHub sau mỗi nhiệm vụ]**
  - **File cập nhật:** `.agents/rules/memory-maintenance.md` (Mục 3).
  - **Lý do:** Chủ dự án yêu cầu sau mỗi lần hoàn tất chỉnh sửa file, Antigravity luôn kèm sẵn mẫu lời tóm tắt commit GitHub để copy commit nhanh mà vẫn giữ nguyên quy tắc không tự `git add`/`commit`/`push`.

- **[2026-12-27 | v3.1 | Thiết lập bootstrap `always_on` & cơ chế tự học phân luồng 3 nhánh cho Antigravity]**
  - **File tạo/cập nhật:** Tạo `.agents/rules/project-bootstrap.md` (`trigger: always_on`, `< 40 dòng`, `< 3 KB`); cập nhật `.agents/rules/memory-maintenance.md` và `docs/ai_memory/README.md`.
  - **Lý do:** Chuẩn hóa tự nạp ngữ cảnh đầu phiên (`PROTOCOL.md`, `CURRENT_STATE.md`, cuối `nhật ký dự án.txt`, `git status --short`) và phân luồng tự học 3 nhánh (dùng chung mọi AI → `docs/ai_memory/*`; bàn giao con người/đồng đội → append `nhật ký dự án.txt`; bài học vận hành riêng Antigravity → gom trong `.agents/rules/` hiện có) mà không tạo lại `AGENTS.md`/`CLAUDE.md`/`CODEX.md`/`GEMINI.md` và không sửa `PROTOCOL.md`.

- **[2026-12-27 | v3.0 | Đồng bộ theo `PROTOCOL.md` & kiến trúc monorepo Web Admin mới]**
  - **File cập nhật:** `.agents/rules/memory-maintenance.md`, `.agents/rules/database-security.md`, `docs/ai_memory/{README,CURRENT_STATE,ARCHITECTURE,DECISIONS,KNOWN_ISSUES}.md`.
  - **Lý do:** (1) `AGENTS.md`, `CLAUDE.md`, `CODEX.md` đã bị gỡ và hợp nhất thành `PROTOCOL.md` (v1.0, 26/12/2026); (2) `FaceID-Administration/` đã được cải tổ 100% thành Vanilla JS + Vite + Supabase JS nằm thẳng trong monorepo (bỏ sub-repo React/TS/Tailwind cũ và `AI_CONTEXT_LOG.md`); (3) Supabase Cloud `vvholtqyeyvvgcjyfsqq` đã triển khai đủ 13 bảng + `admin_functions.sql` + `student_admin.sql` (`rpc_quan_ly_sinh_vien`, `REVOKE DELETE` trên `SinhVien`); (4) Backend đã có `teacher_auth.py` và chốt quy tắc điểm danh 2 lượt (`1–1` = `co_mat`, còn lại = `vang`).
  - **Bảo toàn:** Giữ nguyên quy tắc bảo toàn lịch sử `nhật ký dự án.txt`, giới hạn dòng bộ nhớ AI, bảo mật sinh trắc học và quy tắc chỉ đọc Cloud mặc định theo `PROTOCOL.md`.

- **[2026-11-25 | v2.0 | Khởi tạo hệ thống tri thức AI tách riêng & cơ chế tự cập nhật]**
  - Tạo `AGENTS.md`, `.agents/rules/{memory-maintenance,database-security}.md`, bộ `docs/ai_memory/*` và cập nhật `CLAUDE.md` để tách bộ nhớ AI khỏi `nhật ký dự án.txt`.

- **[2026-10-25 | v1.0 | Khởi tạo `CLAUDE.md` ban đầu]**
  - Thiết lập bộ behavioral guidelines và project context ban đầu.
