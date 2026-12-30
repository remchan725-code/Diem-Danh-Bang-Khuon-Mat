"""Offline operator command. Check by default. No plaintext files or secret arguments."""
import argparse
import json
import os
from pathlib import Path
import sys

import numpy as np
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "FaceID-Backend"))
from biometrics import KeyRing
from db import get_connection


def snapshot(cur):
    records = []
    for pending, table, columns in (
        (False, "sinhvien", "id,vector_tho,vector_khuon_mat,NULL::text,vector_version"),
        (True, "yeucaudangkykhuonmat", "sinh_vien_id,vector_tho_tam,vector_khuon_mat_tam,anh_xem_truoc_base64,vector_version"),
    ):
        where = "trang_thai='cho_duyet'" if pending else "vector_khuon_mat IS NOT NULL OR vector_tho IS NOT NULL"
        cur.execute(f"SELECT id,{columns} FROM public.{table} WHERE {where} ORDER BY id")
        for pk, student, raw, cipher, preview, version in cur:
            if hasattr(raw, "to_numpy"):
                raw = raw.to_numpy()
            if not cipher or version != "insightface_buffalo_l_v1":
                raise ValueError("Missing encrypted copy or incompatible version")
            records.append(dict(pending=pending, pk=pk, student=student, cipher=bytes(cipher).hex(),
                                raw=None if raw is None else np.asarray(raw, dtype="<f4").tobytes().hex(),
                                preview=preview, version=version))
    return records


def convert(records, ring):
    output = []
    for row in records:
        old = bytes.fromhex(row["cipher"])
        vector = ring.open(old)
        if row["raw"] is not None and vector.tobytes().hex() != row["raw"]:
            raise ValueError("Vector mismatch")
        cipher = ring.seal(vector)
        if ring.open(cipher).tobytes() != vector.tobytes():
            raise ValueError("Round-trip mismatch")
        preview = row["preview"]
        if row["pending"]:
            if preview and preview.startswith("v1:"):
                preview = ring.read_preview(preview, row["student"], old)
            sealed = ring.preview(preview, row["student"], cipher)
            if ring.read_preview(sealed, row["student"], cipher) != preview:
                raise ValueError("Preview mismatch")
            preview = sealed
        output.append(dict(row, raw=None, cipher=cipher.hex(), preview=preview))
    return output


def backup_key():
    key = os.environ["FACE_BACKUP_KEY"]
    if key in [os.environ["FERNET_KEY"], *os.getenv("FERNET_PREVIOUS_KEYS", "").split(",")]:
        raise ValueError("Use an independent backup key")
    return Fernet(key)


def save(path, before, after):
    if ROOT in path.resolve().parents:
        raise ValueError("Backup must be outside repository")
    data = {"before": before, "after": after}
    envelope = backup_key().encrypt(json.dumps(data, separators=(",", ":")).encode())
    with path.open("xb") as f:
        f.write(envelope)
        f.flush()
        os.fsync(f.fileno())
    if load(path) != data:
        raise ValueError("Backup check failed")


def load(path):
    return json.loads(backup_key().decrypt(path.read_bytes()))


def write_rows(cur, records):
    for row in records:
        cipher = bytes.fromhex(row["cipher"])
        if row["pending"]:
            cur.execute("""UPDATE public.yeucaudangkykhuonmat SET vector_tho_tam=NULL,
                vector_khuon_mat_tam=%s,anh_xem_truoc_base64=%s WHERE id=%s AND sinh_vien_id=%s
                AND trang_thai='cho_duyet'""", (cipher, row["preview"], row["pk"], row["student"]))
        else:
            cur.execute("UPDATE public.sinhvien SET vector_tho=NULL,vector_khuon_mat=%s WHERE id=%s",
                        (cipher, row["pk"]))
        if cur.rowcount != 1:
            raise ValueError("Stale snapshot")
    if snapshot(cur) != records:
        raise ValueError("Readback failed")


def run(conn, action, path=None):
    if action not in {"check", "verify-backup", "migrate", "rotate", "restore"}:
        raise ValueError("Unknown operation")
    ring = KeyRing()
    with conn, conn.cursor() as cur:
        cur.execute("SET LOCAL lock_timeout='5s'")
        if action in {"check", "verify-backup"}:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        else:
            cur.execute("LOCK TABLE public.sinhvien,public.yeucaudangkykhuonmat IN ACCESS EXCLUSIVE MODE")
            cur.execute("""SELECT EXISTS(SELECT FROM pg_constraint WHERE
                conrelid='public.sinhvien'::regclass AND conname='face_no_raw' AND convalidated)""")
            if cur.fetchone()[0] != (action != "migrate"):
                raise ValueError("Incorrect schema for operation")
        before = snapshot(cur)
        if action == "verify-backup":
            if load(path)["before"] != before:
                raise ValueError("Recovered database differs from protected snapshot")
            convert(before, ring)
            return len(before)
        if action == "restore":
            data = load(path)
            if any(row["raw"] is not None for row in data["before"]):
                raise ValueError("Legacy recovery requires a separate database")
            # Only undo a key rotation on an unchanged dataset. Never revive a revoked sample.
            if data["after"] != before:
                raise ValueError("Records changed")
            convert(data["before"], ring)
            after = [dict(row, raw=None) for row in data["before"]]
            if any(row["pending"] and not row["preview"].startswith("v1:") for row in after):
                raise ValueError("Restore legacy previews only on a separate recovery database")
        else:
            after = convert(before, ring)
            if action == "check":
                return len(before)
            save(path, before, after)
        write_rows(cur, after)
        if action == "migrate":
            for sql in ("biometric_privacy.sql", "biometric_schedule.sql"):
                cur.execute((ROOT / "FaceID-Database" / sql).read_text("utf8"))
        return len(before)


if __name__ == "__main__":
    from contextlib import closing
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["check", "verify-backup", "migrate", "rotate", "restore"], default="check", nargs="?")
    p.add_argument("--backup", type=Path)
    p.add_argument("--confirm-database")
    args = p.parse_args()
    if not os.getenv("DB_HOST") or not os.getenv("DB_PASSWORD"):
        p.error("Explicit DB_HOST and DB_PASSWORD required")
    if os.environ["DB_HOST"] not in {"127.0.0.1", "localhost", "::1"} and os.getenv("DB_SSLMODE") != "verify-full":
        p.error("Remote connections require DB_SSLMODE=verify-full")
    if args.action == "verify-backup" and not args.backup:
        p.error("Require --backup")
    if args.action not in {"check", "verify-backup"} and (not args.backup or args.confirm_database != os.environ["DB_HOST"] + "/" + os.getenv("DB_NAME", "postgres")):
        p.error("Require --backup and --confirm-database HOST/NAME")
    try:
        with closing(get_connection()) as conn:
            count = run(conn, args.action, args.backup)
        print("Verified records:", count)
    except Exception as exc:
        sys.exit("Stopped without printing sensitive data: " + type(exc).__name__)
