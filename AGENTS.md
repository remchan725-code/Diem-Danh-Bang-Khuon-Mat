# AGENTS.md

> **Canonical System Instructions** cho mọi AI Agent (Antigravity, Codex, Cursor...) làm việc trên dự án **Điểm Danh Bằng Khuôn Mặt (NCKH)**. Bản gương đồng bộ cho Claude Code là `CLAUDE.md` — mọi thay đổi luật lõi phải đồng bộ cả hai file và ghi vết tại `docs/ai_memory/INSTRUCTION_CHANGELOG.md`.

Behavioral guidelines to reduce common LLM coding mistakes, merged with project-specific context, long-term AI memory protocol, and self-updating instruction rules for the face recognition attendance system (NCKH).

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

---

# Part 1: General Guidelines

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```text
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

---

# Part 2: Project Context & Hard Rules

## Overview

Two-person NCKH research project (Khoa CNTT&TT HVQLGD — Nguyễn Hồng Nam & Nguyễn Minh Đức): an automated face recognition attendance system with anti-spoofing focus.

- **Member B (backend + infrastructure + web/client integration):** the project owner of this repo, an IT student.
- **AI service:** InsightFace (`buffalo_l`) 512-dim embeddings, located in `FaceID-Backend/ai_service/` (runs as a separate process on port `8001`). Keep its response contract stable unless both project members agree to change it.
- **Current 2-Phase Strategy (from advisor review 2026-11-19):**
  - **Pha 1 (active priority):** Solidify and run the core attendance system end-to-end **without depending on face recognition** (input via `ma_sv`, multi-class/multi-session/room schedule, lecturer confirmation queue, audit-logged edits, statistics + CSV/Excel export, student portal).
  - **Pha 2 (next):** Plug face recognition (`InsightFace`) cleanly into the `ma_sv` identification step, prioritizing accurate identity matching + stranger rejection + blurry/bad-image feedback before latency tuning, then Liveness Detection and Offline SQLite sync.

## Stack & Repository Layout

- **Client (`FaceID-Client/`):** PyQt6 (`QStackedWidget`, `QThread`, `pyqtSignal`), OpenCV, local SQLite cache (`local_attendance_core.py`, not yet wired to main GUI or sync API). Student face registration was intentionally removed from Client and moved to Web Admin.
- **Backend (`FaceID-Backend/`):** Python 3.12+ / FastAPI (`:8000`) + InsightFace AI service (`ai_service/insightface_run.py`, `:8001`) + Fernet encryption (`crypto_utils.py`) + AI adapter (`ai_core_client.py`).
- **Database (`FaceID-Database/`):** PostgreSQL + `pgvector` (`schema_postgres.sql`, `migration_2026_11_25_phase1_sync.sql`, Docker Compose mapping host port `5434 -> 5432`, and Supabase Cloud with RLS/Column Security/Views/RPCs).
- **Web Admin (`FaceID-Administration/`):** **Separate nested Git repository** (`.git/` inside) — React 19 + TypeScript + Vite 8 + Tailwind v4 + Supabase JS (`sb_publishable_...`, PKCE, `sessionStorage`). Deployed to Vercel; connects to FastAPI via Cloudflare Tunnel with `dev_admin`-only runtime Backend URL override. Detailed sub-context lives in `FaceID-Administration/AI_CONTEXT_LOG.md`.
- **Tests:** `tests/test_local_attendance_core.py` (Python pytest); `FaceID-Administration/src/lib/*.test.ts` (Node `tsx --test`). No PostgreSQL/Supabase integration test suite yet.

## Project-Specific Hard Rules

**Database & Supabase Security**
- Core Vietnamese table names (`LopHoc`, `SinhVien`, `LopHoc_SinhVien`, `CaHoc`, `LichSuDiemDanh`, `DotDiemDanh`, `HangChoDiemDanh`, `YeuCauDangKyKhuonMat`, `NhatKyXacThuc`, plus Supabase admin tables `NguoiDungHeThong`, `PhanCongGiangVien`, `CauHinhQuyenGiangVien`, `NhatKyQuanTri`). **Keep Vietnamese naming consistent; never rename to English.**
- Face vectors use **dual columns on purpose**: `vector_tho VECTOR(512)` for pgvector cosine search and `vector_khuon_mat BYTEA` for Fernet-encrypted template storage. **Never merge them into one column** and **never persist raw face images** long-term.
- **Biometric protection:** Never expose `vector_tho`, `vector_khuon_mat`, `vector_tho_tam`, or `vector_khuon_mat_tam` to browser clients. Web queries must go through safe views (`v_sinh_vien_an_toan`, `v_yeu_cau_khuon_mat_an_toan`) and controlled RPCs (`rpc_dieu_chinh_diem_danh`, `rpc_doi_ca_hoc`, `rpc_duyet_yeu_cau_khuon_mat`).
- `NhatKyXacThuc` is append-only / read-only for clients; never allow edit/delete.
- `ON CONFLICT DO NOTHING` on attendance inserts is intentional (handles duplicate frame captures). Don't replace it blindly with error handling — though note the known queue-duplicate response edge case in `docs/ai_memory/KNOWN_ISSUES.md`.
- Any schema change that impacts local attendance must be considered for **both** SQLite and PostgreSQL. State explicitly if only one is affected.
- **Never** run migrations on live Supabase or drop/truncate shared databases without explicit owner approval, and **never** put triggers on `auth.users`.

**AI Core Boundary**
- Never change field names in the AI Core contract (`FaceID-Backend/ai_service/`) unilaterally. If a mismatch appears (e.g. `embedding` vs `vector`), surface it and let the owner raise it with Member A.
- Keep adaptation logic inside `FaceID-Backend/ai_core_client.py` so `main.py` stays insulated from Member A's payload format.
- Keep `vector_version` consistent (`insightface_buffalo_l_v1`) between Backend and local Client core.

**UI & Web Client**
- **PyQt6 (`FaceID-Client/`):** Never run camera/network calls on the main Qt thread. Always use `QThread` + `pyqtSignal` (as `camera_worker.py` does).
- **Web Admin (`FaceID-Administration/`):** Never expose `service_role` / `sb_secret_...` keys or DB credentials in browser code. Keep `shouldCreateUser: false`, `sessionStorage` + PKCE, and never fake success responses when running in Supabase Live mode (`!isDemoMode`).

**Testing & Verification**
- Previously established cosine distance references: stranger ≈ `0.96` (rejected), matching student ≈ `0.08`. Any change that shifts these significantly is a red flag — report it.
- New Python tests go in `pytest` format (`.\.venv\Scripts\python.exe -m pytest`).
- DB changes should be verified against a real/isolated PostgreSQL or test Supabase instance, not just by reading SQL.
- When modifying `FaceID-Administration/`, verify with `npx tsx --test src/lib/*.test.ts`, `npm run lint`, and `npm run build`.

**Environment & Git Safety**
- Dev machine is **Windows (PowerShell)**. Prefer Windows-compatible commands and paths (e.g., `.\.venv\Scripts\python.exe`); flag anything requiring Linux/macOS.
- Do not `git add`, `commit`, or `push` unless explicitly requested. Remember `FaceID-Administration/` is a nested Git repo — do not accidentally stage it into the parent repo.
- Never write real secrets (`FERNET_KEY`, `LOCAL_FERNET_KEY`, `sb_secret_...`, DB passwords, JWTs) into code, logs, or memory files.

---

# Part 3: How to Work With the Owner

The owner is learning while building, so the goal is **understanding**, not just a working diff.

- **Hint first, solution second.** When fixing a bug or reviewing code, point to where the problem is and what kind of problem it is. Give the full fix only if asked or after they've tried. *(Exception: when the owner explicitly asks you to implement/build a feature or file system directly, implement it cleanly while still explaining the reasoning.)*
- **Review concretely.** Point out specific errors (typos, missing columns/semicolons, Docker volume misconfig, RLS leaks) rather than vague advice.
- **Respect their variations.** They often extend provided schemas/code on their own (extra constraints, audit tables, UI additions). Review what they wrote; don't overwrite it with a generic version.
- **Explain with everyday analogies** (e.g. restaurant / shift-work / RAM vs. hard drive) and short visuals when introducing a concept. **Reply in Vietnamese, casual tone; keep code identifiers in their original form.**
- Explain the *why* behind a design decision, not only the *what*.

---

# Part 4: AI Knowledge System & Self-Updating Instructions

## 1. Memory Separation (AI RAM vs. Human Archive)

To avoid bloating the context window on long-running sessions and to allow seamless switching between chats, models, or AI agents, project knowledge is strictly separated:

- **`docs/ai_memory/` (AI-dedicated, lean & bounded):**
  - `docs/ai_memory/CURRENT_STATE.md` — **MANDATORY read at session start** (hot status, ≤ 150 lines, overwritten in-place).
  - `docs/ai_memory/ARCHITECTURE.md` — Technical map: modules, tables/views/RPCs, endpoints, run/test commands (≤ 220 lines, read on demand).
  - `docs/ai_memory/DECISIONS.md` — Active ADRs explaining *why* choices were made (≤ 180 lines, read before changing design).
  - `docs/ai_memory/KNOWN_ISSUES.md` — Active edge cases, tech debt, unverified pieces (≤ 120 lines; don't fix unprompted, keep in mind).
  - `docs/ai_memory/INSTRUCTION_CHANGELOG.md` — Audit log of changes to `AGENTS.md`, `CLAUDE.md`, and `.agents/rules/*.md` (≤ 100 lines).
  - `docs/ai_memory/README.md` — Usage guide & copy-paste handoff prompts.
- **`FaceID-Administration/AI_CONTEXT_LOG.md`:** Detailed sub-repo memory for Web Admin (read & update whenever working inside `FaceID-Administration/`).
- **`nhật ký dự án.txt` (Human-facing chronological archive):** Detailed cumulative log designed for both humans and NCKH progress reporting. **NEVER shorten, condense, or rewrite historical entries in `nhật ký dự án.txt`.** Do not load all of it into context unless checking historical context or drafting a report; only append a new dated milestone at the end when asked or when closing a major milestone.

## 2. Session Lifecycle Protocol

1. **Session Start (Bootstrap):**
   - Always read `docs/ai_memory/CURRENT_STATE.md` and inspect `git status` + `git log -n 5` before making plans or edits.
   - Load `ARCHITECTURE.md`, `DECISIONS.md`, `KNOWN_ISSUES.md`, or `FaceID-Administration/AI_CONTEXT_LOG.md` **only when relevant** to the current task.
2. **Session Handoff / Before Switching Chat (replaces `/compact` via prompt):**
   - When the owner wraps up a session or asks to hand off / save state, update `docs/ai_memory/CURRENT_STATE.md` (in-place) and any impacted files in `docs/ai_memory/` (plus `FaceID-Administration/AI_CONTEXT_LOG.md` if Web Admin changed), respecting every file's line budget.

## 3. Self-Updating Instructions Protocol (Cơ Chế Tự Cập Nhật Instructions)

AI Agents are expected to keep these instructions alive and accurate as the project evolves — **with guardrails against drift and bloat**:

- **When to trigger an instruction update check:**
  1. You discover a stale fact in `AGENTS.md`, `CLAUDE.md`, or `.agents/rules/*.md` (wrong file path, renamed column/endpoint, completed milestone still listed as missing).
  2. The owner corrects your behavior, establishes a new recurring convention, or approves a major architectural shift (e.g., completing Pha 1 → starting Pha 2, enabling JWT auth, adding Liveness).
  3. The owner explicitly asks you to update or refine instructions.
- **Two-tier update authority:**
  - **Tier A — Dynamic Memory (`docs/ai_memory/*`):** Update directly at the end of completed milestones or upon handoff prompt; auto-prune resolved items to stay within line limits.
  - **Tier B — System Instructions (`AGENTS.md`, `CLAUDE.md`, `.agents/rules/*.md`):**
    - *Default (Propose-First):* Present a concise **Instruction Update Proposal** (Why + exact additions/edits/removals + byte-size impact) and wait for owner confirmation before editing.
    - *Direct Apply:* If the owner explicitly commands you to update instructions immediately (e.g., *"cập nhật instruction luôn đi"*), apply directly and summarize the diff clearly afterward.
- **Mandatory invariants on every instruction update:**
  1. **Dual-file sync:** Keep `AGENTS.md` and `CLAUDE.md` synchronized (same rules, context, and protocols; only the top title/mirror note differs).
  2. **Budget cap:** Keep `AGENTS.md` and `CLAUDE.md` strictly **under 20 KB** (safely below Antigravity's 24 KB per-file truncation cap and 20,000-token rules budget). Move specialized checklists to `.agents/rules/<topic>.md` with valid YAML frontmatter (`trigger: model_decision` or `glob`).
  3. **Anti-drift lock:** Never silently delete or water down **Part 1 (General Guidelines)**, **Part 3 (How to Work With the Owner)**, or **Security/Biometric Hard Rules** unless explicitly instructed by the owner.
  4. **Traceability:** Record every edit to `AGENTS.md`, `CLAUDE.md`, or `.agents/rules/*.md` as a brief entry in `docs/ai_memory/INSTRUCTION_CHANGELOG.md`.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, clarifying questions come before implementation rather than after mistakes, new chat sessions resume seamlessly in seconds from `docs/ai_memory/CURRENT_STATE.md`, and the owner understands each change well enough to explain it themselves.
