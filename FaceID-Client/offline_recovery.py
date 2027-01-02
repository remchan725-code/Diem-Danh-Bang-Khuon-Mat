"""Review the unowned SQLite file without running migrations or sending its data."""
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, time
import sqlite3
from uuid import UUID

from local_attendance_core import default_database_path, offline_root


@dataclass(frozen=True)
class Candidate:
    request: str
    session: int
    kind: str
    student: int
    code: str
    timestamp: str
    opened: str


def _read(path):
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("BEGIN")
    return db


def _local_keys(db, session):
    rows = db.execute("""
        SELECT a.loai_dot, a.sinh_vien_id, coalesce(a.ma_sv, s.ma_sv, '')
        FROM local_attendance a LEFT JOIN cached_students s USING(sinh_vien_id)
        WHERE a.ca_hoc_id=?
    """, (str(session),))
    return {(kind, sid, code.strip().upper()) for kind, sid, code in rows}


def _duplicate(keys, item):
    return any(kind == item.kind and (sid == str(item.student) or code == item.code.upper()
               or sid.upper() == "CODE:" + item.code.upper()) for kind, sid, code in keys)


def review(store, scope, session, snapshot):
    target = default_database_path(owner=scope[1])
    if target != store.database_path or snapshot["ca_hoc_id"] != session:
        raise ValueError("Kho hoặc ca đã thay đổi.")
    root = offline_root()
    source = root / "attendance.sqlite3"
    ledger = root / "recovery.sqlite3"
    if not source.is_file():
        return [], Counter({"Không có tệp chung cũ": 1})
    with closing(_read(source)) as old:
        count = old.execute("SELECT count(*) FROM local_attendance WHERE ca_hoc_id=? AND sync_status='pending'",
                            (str(session),)).fetchone()[0]
        if not count:
            return [], Counter()
        cols = {r["name"] for r in old.execute("PRAGMA table_info(local_attendance)")}
        if not {"loai_dot", "ma_sv"} <= cols:
            return [], Counter({"Thiếu mã hoặc lượt trong phiên bản cũ": count})
        cached = old.execute("SELECT * FROM cached_sessions WHERE ca_hoc_id=?", (str(session),)).fetchone()
        if (not cached or cached["lop_id"] != str(snapshot["lop_id"]) or cached["ngay"] != snapshot["ngay"]
                or time.fromisoformat(cached["gio_bat_dau"]) != time.fromisoformat(snapshot["gio_bat_dau"])):
            return [], Counter({"Thiếu hoặc lệch lịch lớp": count})
        rows = old.execute("""SELECT * FROM local_attendance WHERE ca_hoc_id=?
                            AND sync_status='pending' ORDER BY thoi_gian, request_id""", (str(session),)).fetchall()
    with closing(_read(target)) as db:
        keys = _local_keys(db, session)
        used = {r[0] for r in db.execute("SELECT request_id FROM local_attendance")}
    if ledger.exists():
        with closing(_read(ledger)) as db:
            used.update(r[0] for r in db.execute("SELECT request_id FROM claims"))
    roster = defaultdict(list)
    for sv in snapshot["rows"]:
        roster[sv["loai_dot"], sv["ma_sv"].strip().upper()].append(sv)
    blocked = Counter()
    choices = []
    for row in rows:
        request, kind = row["request_id"], row["loai_dot"]
        code = (row["ma_sv"] or "").strip().upper()
        matches = roster[kind, code]
        try:
            if (str(UUID(request)) != request or not datetime.fromisoformat(row["thoi_gian"]).tzinfo
                    or row["trang_thai"] != "co_mat" or kind not in ("dau_gio", "cuoi_gio")):
                raise ValueError
        except (TypeError, AttributeError, ValueError):
            blocked["Dữ liệu không hợp lệ"] += 1
            continue
        if not code or len(matches) != 1 or row["sinh_vien_id"] not in (str(matches[0]["id"]), "code:" + code):
            blocked["Không xác minh được sinh viên"] += 1
            continue
        sv = matches[0]
        item = Candidate(request, session, kind, sv["id"], sv["ma_sv"], row["thoi_gian"], sv["mo_luc"])
        if request in used or _duplicate(keys, item):
            blocked["Đã phục hồi hoặc có trong kho"] += 1
        elif sv["lich_su"] is not False or sv["hang_cho"] is not False:
            blocked["Đã có trên máy chủ"] += 1
        elif not item.opened:
            blocked["Lượt chưa mở hoặc đã đóng"] += 1
        else:
            choices.append(item)
    frequencies = Counter((item.kind, item.student) for item in choices)
    unique = [item for item in choices if frequencies[item.kind, item.student] == 1]
    if len(choices) != len(unique):
        blocked["Trùng sinh viên và lượt trong tệp cũ"] += len(choices) - len(unique)
    return unique, blocked


def restore(store, scope, selected, snapshot, current_scope):
    # Re-read both stores after confirmation. The caller supplies a fresh server snapshot.
    choices, _ = review(store, scope, selected.session, snapshot)
    if selected not in choices:
        raise ValueError("Bản ghi hoặc lượt đã thay đổi. Hãy đối soát lại.")
    ledger = offline_root() / "recovery.sqlite3"
    with closing(sqlite3.connect(store.database_path, timeout=1)) as db, db:
        db.execute("ATTACH DATABASE ? AS recovery", (str(ledger),))
        db.execute("""CREATE TABLE IF NOT EXISTS recovery.claims (
            request_id TEXT PRIMARY KEY, owner TEXT NOT NULL, claimed_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        db.execute("BEGIN IMMEDIATE")
        if _duplicate(_local_keys(db, selected.session), selected):
            raise ValueError("Đã có bản ghi cục bộ.")
        claimed = db.execute("""INSERT INTO recovery.claims(request_id, owner) VALUES (?,?)
                                ON CONFLICT(request_id) DO NOTHING""", (selected.request, scope[1]))
        if not claimed.rowcount:
            raise ValueError("Bản ghi đã được phục hồi trên thiết bị này.")
        db.execute("""INSERT INTO local_attendance
            (request_id, ca_hoc_id, loai_dot, sinh_vien_id, ma_sv, thoi_gian, trang_thai, sync_status)
            VALUES (?, ?, ?, ?, ?, ?, 'co_mat', 'pending')""",
            (selected.request, str(selected.session), selected.kind, "code:" + selected.code.upper(),
             selected.code, selected.timestamp))
        db.execute("INSERT INTO recovery_rounds(request_id, student_id, opened) VALUES (?,?,?)",
                   (selected.request, selected.student, selected.opened))
        if scope != current_scope():
            raise ValueError("Phiên đã thay đổi.")
