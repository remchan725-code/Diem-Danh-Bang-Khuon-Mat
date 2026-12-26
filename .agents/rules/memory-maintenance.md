---
trigger: model_decision
description: "SOP cập nhật kho tri thức AI (docs/ai_memory/), bàn giao cuối phiên, đồng bộ log Web Admin, bảo toàn nhật ký con người và tự cập nhật system instructions (AGENTS.md, CLAUDE.md, .agents/rules/). Kích hoạt khi kết thúc phiên, chuyển chat, hoàn tất milestone hoặc khi cần cập nhật luật/hướng dẫn cho AI."
---

# Quy Trình Duy Trì Bộ Nhớ AI & Tự Cập Nhật Instructions

## 1. Quy Trình Bàn Giao Phiên (Thay Thế `/compact` Bằng Prompt Thuần)

Khi người dùng kết thúc phiên, chuẩn bị mở đoạn chat mới, hoặc hoàn tất một milestone kỹ thuật:

1. **Cập nhật `docs/ai_memory/CURRENT_STATE.md` (ghi đè in-place, giữ `<= 150 dòng`):**
   - Cập nhật ngày `Cập nhật lần cuối`.
   - Thay mục *Mốc vừa hoàn thành gần nhất* bằng kết quả thực tế của phiên này (ghi rõ phần nào **đã chạy test thật**, phần nào mới **viết code chưa test tích hợp**).
   - Cập nhật bảng trạng thái 4 module và danh sách *Việc cần làm tiếp theo* theo thứ tự ưu tiên mới nhất.
2. **Cập nhật các file tri thức chuyên sâu (chỉ sửa file bị ảnh hưởng):**
   - `docs/ai_memory/ARCHITECTURE.md` (`<= 220 dòng`): Khi thêm/sửa bảng DB, view, RPC, endpoint API, file lõi hoặc lệnh chạy/test.
   - `docs/ai_memory/DECISIONS.md` (`<= 180 dòng`): Khi có quyết định kiến trúc mới hoặc quyết định cũ bị thay thế (đánh dấu `Superseded by ADR-XX`, không xóa không dấu vết).
   - `docs/ai_memory/KNOWN_ISSUES.md` (`<= 120 dòng`): Xóa các lỗi đã fix + verify xong; thêm lỗi biên/nợ kỹ thuật mới phát hiện.
3. **Đồng bộ chéo sub-repo Web Admin (nếu phiên có sửa `FaceID-Administration/`):**
   - Cập nhật thêm `FaceID-Administration/AI_CONTEXT_LOG.md` theo đúng giao thức ở Mục 0 của file đó (`<= 380 dòng`).
4. **Bảo vệ tuyệt đối `nhật ký dự án.txt`:**
   - **Không bao giờ** rút gọn, sửa viết lại hay xóa lịch sử cũ trong `nhật ký dự án.txt`.
   - Chỉ nối thêm (`append`) một mục có ngày tháng mới vào cuối `nhật ký dự án.txt` khi chủ dự án yêu cầu rõ hoặc khi chốt một milestone lớn để lưu hồ sơ cho con người đọc.

## 2. Quy Trình Chống Phình File (Auto-Pruning)

Trước khi kết thúc bước cập nhật bộ nhớ, kiểm tra độ dài từng file trong `docs/ai_memory/`:
- Nếu bất kỳ file nào vượt ngưỡng dòng quy định, hãy **nén/gộp** các chi tiết lặt vặt cũ (giữ lại quyết định còn hiệu lực, đường dẫn file chuẩn và nguyên nhân gốc bug quan trọng; bỏ các diễn giải dài dòng).
- Tuyệt đối không dán nguyên văn script SQL dài hàng trăm dòng hoặc output log terminal vào `docs/ai_memory/` — chỉ ghi đường dẫn file chuẩn và tóm tắt thay đổi.
- Kiểm tra lần cuối để chắc chắn **không lọt secret nào** (`FERNET_KEY`, `LOCAL_FERNET_KEY`, `sb_secret_...`, mật khẩu DB, JWT thật).

## 3. Quy Trình Tự Cập Nhật System Instructions (Self-Updating Instructions)

Khi phát hiện điểm lỗi thời trong `AGENTS.md`, `CLAUDE.md`, `.agents/rules/*.md` hoặc khi rút ra quy ước/bài học mới lặp lại:

1. **Phân loại thay đổi:**
   - *Sửa sai sự thật / đường dẫn / tên cột / trạng thái pha* → Cập nhật in-place trong `AGENTS.md` + `CLAUDE.md`.
   - *Quy tắc chuyên sâu theo phạm vi file hoặc tác vụ* → Đưa vào `.agents/rules/<ten-chuyen-de>.md` với YAML frontmatter hợp lệ (`trigger: model_decision` kèm `description`, hoặc `trigger: glob` kèm `globs`) để không ngốn ngân sách `always_on`.
2. **Xin duyệt hoặc áp dụng theo quyền hạn:**
   - Mặc định trình bày **Đề xuất cập nhật Instruction** ngắn gọn gồm: *(a) Lý do, (b) Tóm tắt thêm/sửa/xóa, (c) Kích thước file sau cập nhật*, chờ chủ dự án đồng ý.
   - Nếu chủ dự án đã ra lệnh cập nhật ngay trong prompt hiện tại thì áp dụng thẳng rồi báo cáo diff rõ ràng.
3. **Kiểm tra sau khi cập nhật Instructions:**
   - Xác nhận `AGENTS.md` và `CLAUDE.md` đồng bộ 100% nội dung luật lõi.
   - Xác nhận mỗi file rule dưới `20 KB` (an toàn dưới giới hạn `24 KB` của Antigravity).
   - Xác nhận **không làm mất** Part 1 (4 nguyên tắc coding), Part 3 (cách phối hợp/giảng giải với chủ dự án) và các Hard Rules bảo mật sinh trắc học.
   - Ghi 1 mục ngắn vào đầu `docs/ai_memory/INSTRUCTION_CHANGELOG.md`.
