---
trigger: model_decision
description: "SOP cập nhật kho tri thức AI (docs/ai_memory/), bàn giao cuối phiên, bảo toàn nhật ký con người và đồng bộ luật trong .agents/rules/ với PROTOCOL.md. Kích hoạt khi kết thúc phiên, chuyển chat, hoàn tất milestone hoặc khi cần cập nhật luật/hướng dẫn cho AI."
---

# Quy Trình Duy Trì Bộ Nhớ AI & Đồng Bộ Luật Với `PROTOCOL.md`

> Giao thức làm việc gốc của dự án là **`PROTOCOL.md`** (thay thế `AGENTS.md`, `CLAUDE.md`, `CODEX.md`). Khi có mâu thuẫn giữa rule này và `PROTOCOL.md` hoặc quyết định mới nhất của chủ dự án, ưu tiên `PROTOCOL.md` và quyết định hiện hành của chủ dự án.

## 1. Quy Trình Bàn Giao Phiên (RAM → Ổ Cứng)

Khi người dùng kết thúc phiên, chuẩn bị mở đoạn chat mới, hoặc hoàn tất một milestone kỹ thuật:

1. **Cập nhật `docs/ai_memory/CURRENT_STATE.md` (ghi đè in-place, giữ `<= 150 dòng`):**
   - Cập nhật ngày `Cập nhật lần cuối`.
   - Thay mục *Mốc vừa hoàn thành gần nhất* bằng kết quả thực tế của phiên này (ghi rõ phần nào **đã chạy test thật**, phần nào mới **viết code chưa test tích hợp**).
   - Cập nhật bảng trạng thái 4 module (tất cả nằm trong monorepo) và danh sách *Việc cần làm tiếp theo* theo thứ tự ưu tiên mới nhất.
2. **Cập nhật các file tri thức chuyên sâu (chỉ sửa file bị ảnh hưởng):**
   - `docs/ai_memory/ARCHITECTURE.md` (`<= 220 dòng`): Khi thêm/sửa bảng DB, view, RPC, endpoint API, file lõi hoặc lệnh chạy/test.
   - `docs/ai_memory/DECISIONS.md` (`<= 180 dòng`): Khi có quyết định kiến trúc mới hoặc quyết định cũ bị thay thế (đánh dấu `Superseded`, không xóa không dấu vết).
   - `docs/ai_memory/KNOWN_ISSUES.md` (`<= 120 dòng`): Xóa ngay các lỗi đã fix + verify xong; thêm lỗi biên/nợ kỹ thuật mới phát hiện.
3. **Bảo vệ tuyệt đối `nhật ký dự án.txt`:**
   - **Không bao giờ** rút gọn, sửa viết lại hay xóa lịch sử cũ trong `nhật ký dự án.txt`.
   - Chỉ nối thêm (`append`) một mục có ngày tháng mới vào cuối `nhật ký dự án.txt` khi chủ dự án yêu cầu rõ hoặc khi hoàn tất nhiệm vụ triển khai theo `PROTOCOL.md` Mục 13.

## 2. Quy Trình Chống Phình File (Auto-Pruning)

Trước khi kết thúc bước cập nhật bộ nhớ, kiểm tra độ dài từng file trong `docs/ai_memory/`:
- Nếu bất kỳ file nào vượt ngưỡng dòng quy định, **nén/gộp** các chi tiết lặt vặt cũ (giữ lại quyết định còn hiệu lực, đường dẫn file chuẩn và nguyên nhân gốc bug quan trọng; bỏ diễn giải dài dòng).
- Tuyệt đối không dán nguyên văn script SQL dài hàng trăm dòng hoặc output log terminal vào `docs/ai_memory/` — chỉ ghi đường dẫn file chuẩn và tóm tắt thay đổi.
- Kiểm tra lần cuối để chắc chắn **không lọt secret nào** (`FERNET_KEY`, `LOCAL_FERNET_KEY`, `sb_secret_...`, mật khẩu DB, JWT thật, ảnh/vector sinh trắc học).

## 3. Quy Trình Cập Nhật Rules (`.agents/rules/*.md`)

Khi phát hiện điểm lỗi thời trong `.agents/rules/*.md` hoặc rút ra quy ước/bài học mới:

1. **Phân loại & tuân thủ `PROTOCOL.md`:**
   - Thay đổi luật trong `.agents/rules/*.md` phải giữ YAML frontmatter hợp lệ (`trigger: model_decision` kèm `description`, hoặc `trigger: glob` kèm `globs`) và dung lượng `< 20 KB` mỗi file.
   - Nếu cần đổi chính `PROTOCOL.md`, phải ghi phiên bản, ngày, lý do và chỉ áp dụng sau khi chủ dự án duyệt.
2. **Xin duyệt hoặc áp dụng theo quyền hạn:**
   - Mặc định trình bày **Đề xuất cập nhật** ngắn gọn gồm *(a) Lý do, (b) Tóm tắt thêm/sửa/xóa, (c) Kích thước file sau cập nhật*, chờ chủ dự án duyệt.
   - Nếu chủ dự án đã phê duyệt cập nhật ngay trong prompt hiện tại thì áp dụng thẳng và báo cáo diff rõ ràng.
3. **Kiểm tra sau cập nhật:**
   - Xác nhận không mâu thuẫn với `PROTOCOL.md` (đặc biệt Mục 08, 09, 11, 12).
   - Ghi 1 mục ngắn vào đầu `docs/ai_memory/INSTRUCTION_CHANGELOG.md`.
