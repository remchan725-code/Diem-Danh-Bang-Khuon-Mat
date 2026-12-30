---
trigger: model_decision
description: "SOP cập nhật kho tri thức AI (docs/ai_memory/), bàn giao cuối phiên, bảo toàn nhật ký con người và phân luồng tự học vào .agents/rules/ đồng bộ với PROTOCOL.md. Kích hoạt khi kết thúc phiên, chuyển chat, hoàn tất milestone hoặc rút ra bài học môi trường/hành vi mới cho AI."
---

# Quy Trình Duy Trì Bộ Nhớ AI & Tự Học Phân Luồng Với `PROTOCOL.md`

> Giao thức gốc của dự án là **`PROTOCOL.md`**. Cấm tự tạo lại `AGENTS.md`, `CLAUDE.md`, `CODEX.md`, `GEMINI.md` và cấm tự sửa `PROTOCOL.md` khi chưa được chủ dự án duyệt. Khi có xung đột, luôn ưu tiên `PROTOCOL.md` và quyết định mới nhất của chủ dự án.

## 1. Phân Luồng Ghi Tri Thức 3 Nhánh (Chủ Động, Không Cần `/learn`)

Chỉ cập nhật khi có thay đổi thực chất, chốt mốc hoặc rút ra bài học mới (nếu người dùng chỉ hỏi/đánh giá thì giữ nguyên file):

| Loại tri thức | Đích ghi | Nguyên tắc |
| :--- | :--- | :--- |
| **Dùng chung cho mọi AI** (tiến độ, kiến trúc/schema/API, ADR, bug mới/đã fix) | `docs/ai_memory/{CURRENT_STATE,ARCHITECTURE,DECISIONS,KNOWN_ISSUES}.md` | Cập nhật **in-place**, giữ chặt giới hạn dòng ở Mục 2 |
| **Mốc triển khai / bàn giao cho con người & đồng đội (Claude + Codex)** | `nhật ký dự án.txt` | **Chỉ nối thêm (`append`) ở cuối**, tuyệt đối không sửa/rút gọn lịch sử cũ |
| **Bài học vận hành / bẫy môi trường / sửa sai hành vi RIÊNG Antigravity** | Gom vào 3 file sẵn có trong `.agents/rules/` (`project-bootstrap.md`, `memory-maintenance.md`, `database-security.md`) + 1 dòng ở `docs/ai_memory/INSTRUCTION_CHANGELOG.md` | **Không đẻ thêm file rule/skill lắt nhắt**; báo ngắn gọn cuối phiên (xin duyệt trước nếu đổi quy ước quan trọng) |

## 2. Quy Trình Cập Nhật `docs/ai_memory/` & Chống Phình File

1. **`CURRENT_STATE.md` (`<= 150 dòng`):** Ghi đè theo hiện trạng mới nhất (ngày cập nhật, mốc vừa xong kèm bằng chứng test thật vs chưa test, bảng 4 module trong monorepo, việc ưu tiên tiếp theo).
2. **`ARCHITECTURE.md` (`<= 220 dòng`):** Chỉ sửa khi thay đổi bảng DB, view, RPC, endpoint API, file lõi hoặc lệnh chạy/test.
3. **`DECISIONS.md` (`<= 180 dòng`):** Chỉ sửa khi thêm ADR mới hoặc đánh dấu `Superseded` cho ADR cũ (không xóa không dấu vết).
4. **`KNOWN_ISSUES.md` (`<= 120 dòng`):** Xóa ngay lỗi đã sửa + xác minh xong; thêm bug biên / rủi ro mới phát hiện.
5. **Chống phình & an toàn:** Nén chi tiết cũ nếu vượt ngưỡng; không dán SQL dài hàng trăm dòng hay raw log terminal; tuyệt đối không ghi secret (`FERNET_KEY`, `LOCAL_FERNET_KEY`, `sb_secret_...`, mật khẩu DB, JWT thật, ảnh/vector sinh trắc học).

## 3. Bài Học Vận Hành & Môi Trường Riêng Cho Antigravity (Cập Nhật Tích Lũy)

- **Shell Windows PowerShell 5.1:** Không dùng `&&`/`||` (dùng `;` và kiểm tra `$LASTEXITCODE`); dùng `npm.cmd`/`npx.cmd` khi ExecutionPolicy chặn `.ps1`; dùng Python tại `.\.venv\Scripts\python.exe`.
- **Kiểm tra chuẩn trước bàn giao:** Chạy `git diff --check` để bắt trailing whitespace / lỗi cuối file và chạy `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` khi đụng code Python.
- **Ranh giới Git & tài nguyên cục bộ:** Không tự `git add`/`commit`/`push` khi chưa được giao; sau mỗi nhiệm vụ chỉnh sửa file hoàn tất, luôn đính kèm sẵn lệnh `git add` chọn lọc và **1 khối lời tóm tắt commit GitHub gộp chung (tiêu đề + mô tả ngắn) bằng tiếng Việt** để chủ dự án copy dán trực tiếp; không stage/commit thư mục tham chiếu cục bộ `FaceID-Administration-Old/`; tài khoản Antigravity dùng chung nên không gợi ý cài Supabase plugin.
- **Ngân sách rules:** Giữ `.agents/rules/project-bootstrap.md` luôn `< 40 dòng` và `< 3 KB`; mỗi file trong `.agents/rules/` luôn `< 20 KB` và giữ YAML frontmatter hợp lệ (`trigger`, `description`, `globs` nếu cần).
