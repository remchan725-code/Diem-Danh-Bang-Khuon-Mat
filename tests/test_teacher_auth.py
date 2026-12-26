import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import psycopg2
from pgvector.psycopg2 import register_vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "FaceID-Backend"))
sys.path.insert(0, str(ROOT / "FaceID-Client"))
import main
import api_client

API = "/api/v1"
CLASSES = API + "/lop-hoc"


def identity(i):
    return {"id": str(UUID(int=i)), "app_metadata": {
        "vai_tro": "giang_vien", "is_active": True, "lop_ids": [i]}}


class TeacherTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.enterContext(patch.dict(os.environ, SUPABASE_URL="https://qa.invalid",
                                     SUPABASE_PUBLISHABLE_KEY="qa"))
        self.auth = self.enterContext(patch("teacher_auth.requests.get"))
        self.db = self.enterContext(patch("main.get_connection", side_effect=AssertionError("Unexpected DB")))

    def test_denied(self):
        self.assertEqual(self.client.get(CLASSES).status_code, 401)
        self.auth.assert_not_called()
        self.client.headers["Authorization"] = "Bearer invalid"
        for status, expected in [(401, 401), (503, 503)]:
            self.auth.return_value.status_code = status
            self.assertEqual(self.client.get(CLASSES).status_code, expected)
        self.auth.return_value.status_code = 200
        for changes in [dict(is_active=False), dict(vai_tro="sinh_vien"), dict(lop_ids=[]),
                        dict(lop_ids=[True]), dict(lop_ids=["1"])]:
            user = identity(1)
            user["user_metadata"] = identity(1)["app_metadata"]
            user["app_metadata"].update(changes)
            self.auth.return_value.json.return_value = user
            self.assertEqual(self.client.get(CLASSES).status_code, 403)

    def test_client_refresh(self):
        self.enterContext(patch.multiple(api_client, _access=None, _refresh=None, _expires=0))
        with patch("api_client.requests.post") as token, patch("api_client.requests.request") as req:
            token.return_value.status_code = 200
            token.return_value.json.side_effect = [
                dict(access_token="old", refresh_token="r", expires_in=1),
                dict(access_token="new", refresh_token="rr", expires_in=3600)]
            api_client.dang_nhap("qa@example.invalid", "qa")
            api_client.lay_danh_sach_lop()
            self.assertEqual(token.call_args.kwargs["json"], {"refresh_token": "r"})
            self.assertEqual(req.call_args.kwargs["headers"]["Authorization"], "Bearer new")

    @unittest.skipUnless(os.getenv("FACEID_QA_PORT"), "Requires isolated local PostgreSQL with vector")
    def test_two_classes(self):
        schema = "qa_" + uuid4().hex
        def connect():
            conn = psycopg2.connect(host="127.0.0.1", port=int(os.environ["FACEID_QA_PORT"]),
                                    dbname="postgres", user="postgres", password=os.environ["FACEID_QA_PASSWORD"],
                                    options="-c search_path=" + schema + ",public")
            register_vector(conn)
            return conn

        conn = connect()
        self.addCleanup(conn.close)
        def cleanup():
            conn.rollback()
            with conn, conn.cursor() as cur:
                cur.execute("DROP SCHEMA " + schema + " CASCADE")
        with conn, conn.cursor() as cur:
            cur.execute("CREATE SCHEMA " + schema)
            cur.execute((ROOT / "FaceID-Database/schema_postgres.sql").read_text("utf8"))
            cur.execute("INSERT INTO LopHoc(ten_lop) VALUES ('A'),('B')")
            cur.execute("INSERT INTO CaHoc(lop_id, ngay, gio_bat_dau, gio_ket_thuc) "
                        "SELECT id, CURRENT_DATE, '08:00', '09:00' FROM LopHoc ORDER BY id")
            cur.execute("INSERT INTO SinhVien(ma_sv, ho_ten, lop_id) VALUES ('QA1','A',1),('QA2','B',2)")
        self.addCleanup(cleanup)
        self.db.side_effect = connect
        self.auth.side_effect = lambda url, headers, **kw: Mock(
            status_code=200, json=lambda: identity(int(headers["Authorization"].split()[1])))
        for i, other in [(1, 2), (2, 1)]:
            self.client.headers["Authorization"] = f"Bearer {i}"
            self.assertEqual([r["id"] for r in self.client.get(CLASSES).json()], [i])
            for ca, allowed in [(other, False), (i, True)]:
                def check(method, path, **kwargs):
                    r = self.client.request(method, API + path, **kwargs)
                    self.assertEqual(r.status_code, 200 if allowed else 403, r.text)
                    return r.json()
                check("GET", f"/ca-hoc?lop_id={ca}")
                self.assertEqual(self.client.get(API + f"/sinh-vien/tra-cuu/QA{ca}").status_code,
                                 200 if allowed else 404)
                for loai in ("dau_gio", "cuoi_gio"):
                    base = f"/ca-hoc/{ca}/dot-diem-danh/{loai}"
                    check("POST", base + "/mo?giang_vien_id=fake")
                    check("POST", "/diem-danh/ma-sv", json=dict(ca_hoc_id=ca, loai_dot=loai, ma_sv=f"QA{ca}"))
                    with patch("main.ai_core_client.process_frame", return_value=[]) as ai:
                        check("POST", "/diem-danh", json=dict(ca_hoc_id=ca, frame_base64="qa"))
                        self.assertEqual(ai.call_count, int(allowed))
                    check("GET", base + "/hang-cho")
                    check("POST", base + "/xac-nhan")
                check("GET", f"/diem-danh/{ca}")
                report = check("GET", f"/lop-hoc/{ca}/chuyen-can")
                if allowed:
                    self.assertEqual(report[0]["co_mat"], 1)
            with conn.cursor() as cur:
                cur.execute("SELECT giang_vien_id FROM DotDiemDanh WHERE ca_hoc_id=%s", (i,))
                self.assertEqual(cur.fetchall(), [(identity(i)["id"],)] * 2)
