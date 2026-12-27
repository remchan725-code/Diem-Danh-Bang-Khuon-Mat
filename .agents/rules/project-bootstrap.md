---
trigger: always_on
description: "Bootstrap đầu phiên, phân luồng tự cập nhật tri thức và ràng buộc an toàn cho Antigravity trong dự án FaceID (ưu tiên PROTOCOL.md)."
---

# FaceID — Antigravity Bootstrap & Tự Học Tri Thức

- **Nguồn luật cao nhất:** `PROTOCOL.md` (luôn ưu tiên khi có xung đột). Cấm tự tạo `AGENTS.md`, `CLAUDE.md`, `CODEX.md`, `GEMINI.md` và cấm tự sửa `PROTOCOL.md` khi chưa được duyệt.

## 1. Tự Nạp Ngữ Cảnh Đầu Phiên
Trước khi phân tích hay triển khai trong workspace này, chủ động đọc:
1. `PROTOCOL.md`
2. `docs/ai_memory/CURRENT_STATE.md`
3. Phần cuối mới nhất của `nhật ký dự án.txt`
4. Chạy `git status --short` để nắm đúng thay đổi đang có.

## 2. Tự Học & Phân Luồng Ghi Tri Thức (Không Cần `/learn`)
Khi có thay đổi thực chất, rút ra bài học mới hoặc chốt mốc (không sửa file khi người dùng chỉ hỏi/đánh giá):
- **Tri thức dùng chung mọi AI (Antigravity, Claude, Codex):** Cập nhật in-place `docs/ai_memory/{CURRENT_STATE,ARCHITECTURE,DECISIONS,KNOWN_ISSUES}.md` theo giới hạn dòng tại `.agents/rules/memory-maintenance.md`.
- **Bàn giao cho con người & đồng đội:** Chỉ nối thêm (`append`) vào cuối `nhật ký dự án.txt`; tuyệt đối không sửa hay xóa lịch sử cũ.
- **Bài học vận hành / bẫy môi trường / sửa sai hành vi RIÊNG Antigravity:** Gom vào các file sẵn có trong `.agents/rules/` (không đẻ thêm file rule/skill lắt nhắt), ghi 1 dòng vào `docs/ai_memory/INSTRUCTION_CHANGELOG.md`, rồi báo ngắn gọn cuối phiên (hoặc xin duyệt trước nếu đổi quy ước quan trọng).

## 3. Ràng Buộc An Toàn Bắt Buộc
- Tuân thủ `PROTOCOL.md` Mục 01: chỉ viết/sửa mã nguồn khi kế hoạch hoặc phạm vi đã được duyệt; không tự sửa ngoài phạm vi.
- **Supabase Cloud mặc định CHỈ ĐỌC** (`PROTOCOL.md` Mục 11): mọi ghi dữ liệu, tạo tài khoản, đổi quyền hoặc migration cloud cần phê duyệt rõ từng lần.
- Không tự `git add`/`commit`/`push` khi chưa được yêu cầu; cấm đưa secret, token, mật khẩu DB, ảnh mặt hay vector vào tài liệu/nhật ký; không commit thư mục tham chiếu cục bộ `FaceID-Administration-Old/`.
- Môi trường máy dev: Windows PowerShell 5.1 (dùng `;`, không dùng `&&`/`||`), dùng `npm.cmd`/`npx.cmd`, Python tại `.\.venv\Scripts\python.exe`.
