"""Fake samples only. Database case runs exclusively in the disposable QA database."""
import base64
import os
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
import numpy as np
import psycopg2
from pgvector.psycopg2 import register_vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import migrate_biometrics as migration
from biometrics import KeyRing, nearest

VERSION = "insightface_buffalo_l_v1"
JPEG = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xffsynthetic").decode()


def key():
    return Fernet.generate_key().decode()


class Privacy(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, FERNET_KEY=key(), FERNET_PREVIOUS_KEYS="",
                                     FACE_BACKUP_KEY=key()))
        self.keys = KeyRing()
        self.v = np.ones(512, dtype=np.float32)
        self.c = self.keys.seal(self.v)

    def test_bound_image(self):
        a = self.keys.preview(JPEG, 1, self.c)
        b = self.keys.preview(JPEG, 1, self.c)
        self.assertNotEqual(a, b)
        self.assertEqual(self.keys.read_preview(a, 1, self.c), JPEG)
        for blob, student, cipher in [(a, 2, self.c), (a, 1, self.keys.seal(self.v)),
                                       (a[:-8] + "AAAAAAAA", 1, self.c)]:
            with self.assertRaises(ValueError):
                self.keys.read_preview(blob, student, cipher)

    def test_reject_bad_keys_vectors_and_damaged_gallery(self):
        for vector in [np.zeros(512), [float("nan")] * 512, [1]]:
            with self.assertRaises(ValueError):
                self.keys.seal(vector)
        with patch.dict(os.environ, FERNET_KEY=""):
            with self.assertRaises(ValueError):
                KeyRing()
        with self.assertRaises(ValueError):
            nearest([self.v], [(1, "ok", self.c, VERSION), (2, "bad", b"x", VERSION)], VERSION)
        with self.assertRaises(ValueError):
            nearest([self.v], [(1, "old", self.c, "other")], VERSION)
        with self.assertRaises(ValueError):
            migration.convert([dict(cipher=self.c.hex(), raw="ff", pending=False)], self.keys)

    @unittest.skipUnless(os.getenv("FACEID_MIGRATION_FIXTURE") == "disposable", "requires disposable database")
    def test_migrate_rotate_restore(self):
        conn = psycopg2.connect(host="127.0.0.1", port=int(os.environ["FACEID_QA_PORT"]),
            dbname="faceid_privacy_qa", user="postgres", password=os.environ["FACEID_QA_PASSWORD"])
        self.addCleanup(conn.close)
        register_vector(conn)
        with conn, conn.cursor() as cur:
            cur.execute("INSERT INTO lophoc(ten_lop) VALUES ('QA')")
            cur.execute("""INSERT INTO sinhvien(ma_sv,ho_ten,lop_id,vector_tho,vector_khuon_mat,vector_version)
                        VALUES ('QA','QA',1,%s,%s,%s)""", (self.v,self.c,VERSION))
            cur.execute("""INSERT INTO yeucaudangkykhuonmat(sinh_vien_id,vector_tho_tam,
                        vector_khuon_mat_tam,anh_xem_truoc_base64,vector_version) VALUES(1,%s,%s,%s,%s)""",
                        (self.v,self.c,JPEG,VERSION))
        folder = Path(self.enterContext(TemporaryDirectory()))
        with patch.dict(os.environ, FERNET_KEY=key()):
            with self.assertRaises(ValueError):
                migration.run(conn,"migrate",folder / "wrong")
        self.assertEqual(migration.run(conn,"check"),2)
        with self.assertRaises(psycopg2.errors.InvalidSchemaName):
            migration.run(conn,"migrate",folder / "rollback")
        self.assertEqual(migration.run(conn,"verify-backup",folder / "rollback"),2)
        with conn, conn.cursor() as cur:
            self.assertEqual(migration.snapshot(cur),migration.load(folder / "rollback")["before"])
            # Exercise schedule registration only. Docker image lacks pg_cron.
            cur.execute("CREATE SCHEMA cron; CREATE FUNCTION cron.schedule(text,text,text) RETURNS int LANGUAGE sql AS 'SELECT 1'")
        migration.run(conn,"migrate",folder / "first")
        with self.assertRaises(ValueError):
            migration.run(conn,"verify-backup",folder / "first")
        with conn, conn.cursor() as cur:
            before = migration.snapshot(cur)
            self.assertTrue(all(r["raw"] is None for r in before))
            self.assertTrue(before[1]["preview"].startswith("v1:"))
            self.assertNotIn(JPEG.encode(),(folder / "first").read_bytes())
        with self.assertRaises(psycopg2.errors.CheckViolation), conn, conn.cursor() as cur:
            cur.execute("UPDATE sinhvien SET vector_tho=%s",(self.v,))
        old = os.environ["FERNET_KEY"]
        with patch.dict(os.environ, FERNET_KEY=key(), FERNET_PREVIOUS_KEYS=old):
            migration.run(conn,"rotate",folder / "rotate")
            with patch.dict(os.environ, FERNET_PREVIOUS_KEYS=""):
                self.assertEqual(migration.run(conn,"check"),2)
            migration.run(conn,"restore",folder / "rotate")
            with conn, conn.cursor() as cur:
                self.assertEqual(migration.snapshot(cur),before)
                cur.execute("UPDATE sinhvien SET vector_khuon_mat=NULL")
            with self.assertRaises(ValueError):
                migration.run(conn,"restore",folder / "rotate")
        self.benchmark(conn)

    def benchmark(self,conn):
        with conn, conn.cursor() as cur:
            cur.execute("CREATE TEMP TABLE bench(id int, v vector(512), cipher bytea)")
            vectors = np.random.default_rng(4).normal(size=(300,512)).astype(np.float32)
            cur.executemany("INSERT INTO bench VALUES (%s,%s,%s)",
                            [(i,v,self.keys.seal(v)) for i,v in enumerate(vectors)])
            for n in (30,100,300):
                old, new = [], []
                for i in range(21):
                    probe = vectors[i] + np.float32(.15)
                    start = perf_counter()
                    cur.execute("SELECT id,v <=> %s d FROM bench WHERE id<%s ORDER BY d,id LIMIT 1",(probe,n))
                    target,d = cur.fetchone()
                    mid = perf_counter()
                    cur.execute("SELECT id,'qa',cipher,%s FROM bench WHERE id<%s ORDER BY id",(VERSION,n))
                    result = nearest([probe],cur.fetchall(),VERSION)[1]
                    end = perf_counter()
                    self.assertEqual(result[0],target)
                    self.assertAlmostEqual(result[2],d,places=5)
                    if i:
                        old.append((mid-start)*1000)
                        new.append((end-mid)*1000)
                print(f"N={n}: pgvector={median(old):.3f} ms encrypted={median(new):.3f} ms (median)")
