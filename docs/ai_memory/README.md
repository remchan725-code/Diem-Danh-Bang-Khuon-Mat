# Hệ Thống Tri Thức Dành Riêng Cho AI Agent (`docs/ai_memory/`)

> **Mục đích:** Duy trì bộ nhớ dài hạn, gọn nhẹ và chính xác cho mọi AI Agent (Antigravity, Claude, Codex, Cursor...) làm việc trên dự án **Điểm Danh Bằng Khuôn Mặt (NCKH)** — **tách biệt hoàn toàn** với `nhật ký dự án.txt` (file lịch sử chi tiết cộng dồn cho con người và viết báo cáo).

---

## 1. Phân Vai Các Kho Tài Liệu (Tránh Chồng Chéo & Phình Context)

| File / Thư mục | Đối tượng chính | Cách quản lý | Quy tắc kích thước |
| :--- | :--- | :--- | :--- |
| `PROTOCOL.md` | Toàn bộ AI Agent & 2 thành viên | Giao thức làm việc chung của phòng Backend (luồng duyệt kế hoạch, DB/migration, kiểm thử, bảo mật, Git, nghiên cứu khoa học) | Cập nhật khi chủ dự án duyệt thay đổi giao thức |
| `.agents/rules/*.md` | Antigravity (`project-bootstrap` luôn nạp; còn lại nạp theo ngữ cảnh) | `project-bootstrap.md` (`always_on`: bootstrap đầu phiên + phân luồng tự học), `memory-maintenance.md`, `database-security.md` | `project-bootstrap.md` `< 40 dòng`, `< 3 KB`; mỗi file `< 20 KB` |
| `docs/ai_memory/CURRENT_STATE.md` | AI Agent (**đọc bắt buộc đầu phiên**) | Trạng thái nóng nhất: đang ở pha nào, vừa xong gì, việc ưu tiên tiếp theo, lưu ý môi trường | **Ghi đè theo trạng thái mới**, giữ `<= 150 dòng` |
| `docs/ai_memory/ARCHITECTURE.md` | AI Agent (đọc khi sửa code/DB/API) | Bản đồ kỹ thuật hiện hành: 4 module trong monorepo, bảng/view/RPC, endpoints, lệnh chạy & kiểm thử | Cập nhật in-place, giữ `<= 220 dòng` |
| `docs/ai_memory/DECISIONS.md` | AI Agent (đọc trước khi đổi thiết kế) | Các quyết định kiến trúc (ADR) kèm lý do *tại sao* để AI mới không đảo ngược quyết định đã chốt | Chỉ giữ ADR còn hiệu lực, giữ `<= 180 dòng` |
| `docs/ai_memory/KNOWN_ISSUES.md` | AI Agent (đọc khi debug / lập kế hoạch) | Lỗi biên, nợ kỹ thuật, mục chưa test thật (xóa ngay mục đã fix + verify xong) | Giữ `<= 120 dòng` |
| `docs/ai_memory/INSTRUCTION_CHANGELOG.md` | Chủ dự án & AI Agent | Lịch sử tiến hóa của giao thức và `.agents/rules/*.md` để dễ truy vết & rollback | Nén các mốc cũ, giữ `<= 100 dòng` |
| `nhật ký dự án.txt` | **Con người + lưu trữ lịch sử** | Nhật ký cộng dồn đầy đủ theo thời gian để đọc, bàn giao giữa 2 thành viên & viết báo cáo NCKH | **KHÔNG rút gọn/xóa lịch sử cũ**; chỉ append mốc mới |

---

## 2. Bộ Prompt Mẫu Dành Cho Chủ Dự Án

### A. Prompt đầu phiên mới (Dù đổi chat, đổi model hay đổi AI Agent)
```text
Đọc PROTOCOL.md và docs/ai_memory/CURRENT_STATE.md, kiểm tra git status --short và 5 commit gần nhất. Tóm tắt ngắn trạng thái hiện tại, cho biết nhiệm vụ đang ở bước nào và chỉ tiếp tục phần đã được duyệt.
```

### B. Prompt cuối phiên / trước khi mở chat mới (Bàn giao RAM → Ổ cứng)
```text
Kết thúc phiên làm việc này. Hãy cập nhật bộ nhớ AI trong docs/ai_memory/ (tối thiểu CURRENT_STATE.md, và ARCHITECTURE.md / DECISIONS.md / KNOWN_ISSUES.md nếu có thay đổi). Nếu có quy ước mới cần nhớ lâu dài, đề xuất cập nhật vào .agents/rules/ hoặc PROTOCOL.md để tôi duyệt. Không sửa hay rút gọn các mục cũ trong nhật ký dự án.txt.
```

### C. Prompt cập nhật cả nhật ký cho con người (khi chốt mốc lớn)
```text
Mốc này đã xong. Hãy vừa cập nhật bộ nhớ AI trong docs/ai_memory/, vừa bổ sung 1 mục nhật ký chi tiết mới vào cuối file nhật ký dự án.txt (giữ nguyên toàn bộ nội dung cũ).
```
