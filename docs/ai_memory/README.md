# Hệ Thống Tri Thức Dành Riêng Cho AI Agent (`docs/ai_memory/`)

> **Mục đích:** Duy trì bộ nhớ dài hạn, gọn nhẹ và chính xác cho mọi AI Agent (Antigravity, Claude Code, Cursor, Codex...) khi làm việc trên dự án **Điểm Danh Bằng Khuôn Mặt (NCKH)** — **tách biệt hoàn toàn** với `nhật ký dự án.txt` (file lịch sử chi tiết cộng dồn dành cho cả con người và báo cáo).

---

## 1. Phân Vai Các Kho Tài Liệu (Tránh Chồng Chéo & Phình Context)

| File / Thư mục | Đối tượng chính | Cách quản lý | Quy tắc kích thước |
| :--- | :--- | :--- | :--- |
| `AGENTS.md` (và bản đồng bộ `CLAUDE.md`) | AI Agent (tự nạp mọi phiên) | System instructions, quy tắc bất biến, phong cách hướng dẫn chủ dự án & giao thức tự cập nhật | `< 20 KB` (dưới ngưỡng 24 KB của Antigravity) |
| `.agents/rules/*.md` | Antigravity (nạp theo ngữ cảnh) | Luật chuyên sâu theo tác vụ (`memory-maintenance`, `database-security`) — chỉ nạp khi liên quan | Gọn nhẹ, đúng YAML frontmatter |
| `docs/ai_memory/CURRENT_STATE.md` | AI Agent (**đọc bắt buộc đầu phiên**) | Trạng thái nóng nhất: đang ở pha nào, vừa xong gì, việc ưu tiên tiếp theo, lưu ý thao tác tay | **Ghi đè theo trạng thái mới**, giữ `<= 150 dòng` |
| `docs/ai_memory/ARCHITECTURE.md` | AI Agent (đọc khi sửa code/DB/API) | Bản đồ kỹ thuật hiện hành: 4 module, bảng/view/RPC, endpoints, lệnh chạy & kiểm thử | Cập nhật in-place, giữ `<= 220 dòng` |
| `docs/ai_memory/DECISIONS.md` | AI Agent (đọc trước khi đổi thiết kế) | Các quyết định kiến trúc (ADR) kèm lý do *tại sao* để AI mới không đảo ngược quyết định cũ | Chỉ giữ ADR còn hiệu lực, giữ `<= 180 dòng` |
| `docs/ai_memory/KNOWN_ISSUES.md` | AI Agent (đọc khi debug / lập kế hoạch) | Lỗi biên, nợ kỹ thuật, mục chưa test thật (xóa ngay mục đã fix xong) | Giữ `<= 120 dòng` |
| `docs/ai_memory/INSTRUCTION_CHANGELOG.md` | Chủ dự án & AI Agent | Lịch sử tiến hóa của `AGENTS.md` / `CLAUDE.md` / `.agents/rules/*.md` để dễ truy vết & rollback | Nén các mốc quá cũ, giữ `<= 100 dòng` |
| `FaceID-Administration/AI_CONTEXT_LOG.md` | AI Agent làm trên Web Admin | Kho tri thức chi tiết riêng của sub-repo Web Admin (`FaceID-Administration/` có `.git` riêng) | Theo giao thức riêng (`<= 380 dòng`) |
| `nhật ký dự án.txt` | **Con người + lưu trữ lịch sử** | Nhật ký cộng dồn đầy đủ theo thời gian để người đọc & viết báo cáo NCKH | **KHÔNG rút gọn/xóa lịch sử cũ**; chỉ append mốc mới khi chốt milestone |

---

## 2. Bộ Prompt Mẫu Dành Cho Chủ Dự Án (Thay Thế Hoàn Hảo Cho `/compact`)

Bạn có thể giữ nguyên thói quen điều khiển AI bằng prompt thuần (không phụ thuộc lệnh `/compact` hay 1 công cụ AI cụ thể nào):

### A. Prompt cuối phiên / trước khi mở chat mới (Bàn giao RAM → Ổ cứng)
```text
Kết thúc phiên làm việc này. Hãy cập nhật bộ nhớ AI trong docs/ai_memory/ (tối thiểu là CURRENT_STATE.md, và ARCHITECTURE.md / DECISIONS.md / KNOWN_ISSUES.md nếu có thay đổi). Nếu hôm nay có bài học/quy ước mới cần nhớ lâu dài, đề xuất cập nhật vào AGENTS.md & CLAUDE.md theo giao thức tự cập nhật. Không sửa hay rút gọn các mục cũ trong nhật ký dự án.txt.
```

### B. Prompt đầu phiên mới (Dù đổi chat, đổi model hay đổi AI Agent)
```text
Bắt đầu phiên mới. Hãy đọc AGENTS.md và docs/ai_memory/CURRENT_STATE.md, kiểm tra git status và 5 commit gần nhất. Tóm tắt ngắn trạng thái hiện tại và đề xuất bước làm tiếp theo trước khi sửa code.
```

### C. Prompt ép AI tự rà soát & cập nhật System Instructions
```text
Hãy đối chiếu AGENTS.md, CLAUDE.md và .agents/rules/ với codebase và trạng thái hiện tại trong docs/ai_memory/. Nếu có quy tắc nào đã lỗi thời, sai tên file/cột, hoặc thiếu bài học mới vừa rút ra, hãy đề xuất bản cập nhật (diff) rõ ràng để tôi duyệt trước khi áp dụng.
```

### D. Prompt cập nhật cả nhật ký cho con người (khi chốt mốc lớn)
```text
Mốc này đã xong. Hãy vừa cập nhật bộ nhớ AI trong docs/ai_memory/, vừa bổ sung 1 mục nhật ký chi tiết mới vào cuối file nhật ký dự án.txt (giữ nguyên toàn bộ nội dung cũ).
```
