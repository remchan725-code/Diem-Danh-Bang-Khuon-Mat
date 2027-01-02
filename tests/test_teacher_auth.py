import os
from cryptography.fernet import Fernet
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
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
        self.enterContext(patch.dict(os.environ, FACE_SCAN_POOL_SIZE="0"))
        self.enterContext(patch.dict(os.environ, FERNET_KEY=Fernet.generate_key().decode()))
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.enterContext(patch.dict(os.environ, SUPABASE_URL="https://qa.invalid",
                                     SUPABASE_PUBLISHABLE_KEY="qa"))
        self.auth = self.enterContext(patch("teacher_auth.requests.get"))
        self.db = self.enterContext(patch("main.get_connection", side_effect=AssertionError("Unexpected DB")))
        self.role_db = self.enterContext(patch("teacher_auth.get_connection"))

    def test_denied(self):
        self.assertEqual(self.client.get(CLASSES).status_code, 401)
        self.auth.assert_not_called()
        self.client.headers["Authorization"] = "Bearer invalid"
        for status, expected in [(401, 401), (503, 503)]:
            self.auth.return_value.status_code = status
            self.assertEqual(self.client.get(CLASSES).status_code, expected)
        self.auth.return_value.status_code = 200
        self.auth.return_value.json.return_value = identity(1)
        self.role_db.side_effect = psycopg2.errors.UndefinedTable("missing")
        self.assertEqual(self.client.get(CLASSES).status_code, 503)
        self.role_db.side_effect = None
        self.role_db.return_value.cursor.return_value.__enter__.return_value.fetchall.return_value = []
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

    def test_refresh_denied_vs_temporary_failure(self):
        self.enterContext(patch.multiple(api_client, _access="qa", _refresh="old", _expires=0))
        with patch("api_client.requests.post") as token, patch("api_client.requests.request") as send:
            token.return_value.status_code = 503
            with self.assertRaisesRegex(RuntimeError, "tạm thời"):
                api_client.lay_trang_thai_ca(1)
            self.assertEqual(api_client._refresh, "old")
            token.return_value.status_code = 400
            with self.assertRaises(api_client.SessionEnded):
                api_client.lay_trang_thai_ca(1)
            self.assertIsNone(api_client._refresh)
            self.assertIsNone(api_client._access)
            send.assert_not_called()

    def test_late_denial_cannot_clear_next_session(self):
        self.enterContext(patch.multiple(api_client, _access="old", _refresh="r", _expires=float("inf")))
        def switch(*args, **kwargs):
            api_client.dang_xuat()
            api_client.dang_nhap("qa@example.invalid", "qa")
            return Mock(status_code=401)
        with patch("api_client.requests.request", side_effect=switch), patch("api_client.requests.post") as token:
            token.return_value.status_code = 200
            token.return_value.json.return_value = dict(access_token="new", refresh_token="rr", expires_in=3600)
            with self.assertRaisesRegex(RuntimeError, "phiên đăng nhập cũ"):
                api_client.lay_trang_thai_ca(1)
            self.assertEqual(api_client._access, "new")

    def test_device_session_stable_across_frames(self):
        with patch.object(api_client, "_api") as send:
            for frame in ("AAAA", "AAAB"):
                api_client.goi_diem_danh(1, frame)
            first, second = [call.kwargs["json"]["device_id"] for call in send.call_args_list]
            self.assertEqual(UUID(first).version, 4)
            self.assertEqual(first, second)

    def prepare_classes(self):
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
            cur.execute((ROOT / "FaceID-Database/migration_teacher_sessions.sql").read_text("utf8"))
            cur.execute("CREATE TABLE NguoiDungHeThong(user_id uuid PRIMARY KEY, vai_tro text, is_active boolean)")
            cur.execute("CREATE TABLE PhanCongGiangVien(giang_vien_id uuid, lop_id int)")
            for i in (1, 2):
                cur.execute("INSERT INTO NguoiDungHeThong VALUES (%s,'giang_vien',true)", (identity(i)["id"],))
                cur.execute("INSERT INTO PhanCongGiangVien VALUES (%s,%s)", (identity(i)["id"], i))
            cur.execute("INSERT INTO LopHoc(ten_lop) VALUES ('A'),('B')")
            cur.execute("INSERT INTO CaHoc(lop_id, ngay, gio_bat_dau, gio_ket_thuc) "
                        "SELECT id, CURRENT_DATE, '08:00', '09:00' FROM LopHoc ORDER BY id")
            cur.execute("INSERT INTO SinhVien(ma_sv, ho_ten, lop_id) VALUES ('QA1','A',1),('QA2','B',2)")
            cur.execute("CREATE TABLE NhatKyQuanTri(nguoi_thuc_hien uuid,hanh_dong text,doi_tuong text,doi_tuong_id text,ly_do text,thong_tin_thay_doi jsonb)")
            cur.execute("UPDATE SinhVien SET vector_khuon_mat=%s,vector_version=%s",
                        (main.KeyRing().seal([1.] * 512), main.MODEL_VERSION))
        self.addCleanup(cleanup)
        self.db.side_effect = connect
        self.role_db.side_effect = connect
        import teacher_auth
        # This schema-only fixture has no GoTrue. qa-security.js exercises real auth.sessions.
        self.enterContext(patch("teacher_auth._require_live_auth"))
        self.enterContext(patch("main._reconcile_sessions"))
        verified_id = teacher_auth._verified_session_id
        self.enterContext(patch("teacher_auth._verified_session_id",
                                new=lambda token, uid: str(UUID(int=int(token))) if token.isdigit()
                                else verified_id(token, uid)))
        self.auth.side_effect = lambda url, headers, **kw: Mock(
            status_code=200, json=lambda: {"id": identity(int(headers["Authorization"].split()[1]) % 100)["id"],
                                           "app_metadata": identity(1)["app_metadata"]})
        return conn

    def scan_config(self, conn):
        config = conn.get_dsn_parameters()
        return {**{k: config[k] for k in ("host", "port", "dbname", "user", "options")},
                "password": os.environ["FACEID_QA_PASSWORD"]}

    @unittest.skipUnless(os.getenv("FACEID_QA_PORT"), "Requires isolated local PostgreSQL with vector")
    def test_refresh_cannot_reactivate_revoked_session(self):
        import base64
        import json
        self.prepare_classes()
        self.auth.side_effect = None
        self.auth.return_value = Mock(status_code=200, json=lambda: identity(1))
        def request(claims):
            # The fixture simulates the provider's verification of the entire token.
            payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
            return self.client.get(API + "/phien", headers={"Authorization": f"Bearer qa.{payload}.fixture"})
        sid = str(uuid4())
        claims = dict(sub=identity(1)["id"], session_id=sid)
        self.assertEqual(request({}).status_code, 401)
        self.assertEqual(request(dict(claims, sub=identity(2)["id"])).status_code, 401)
        initial = request(claims).json()["sessions"][0]["id"]
        self.assertEqual(request(dict(claims, iat=10)).json()["sessions"][0]["id"], initial)
        self.client.post(API + f"/phien/{initial}/thu-hoi", headers={"Authorization": "Bearer 1"}).raise_for_status()
        self.assertEqual(request(dict(claims, iat=20)).status_code, 401)

    @unittest.skipUnless(os.getenv("FACEID_QA_PORT"), "Requires isolated local PostgreSQL with vector")
    def test_teacher_devices(self):
        self.prepare_classes()
        url = API + "/phien"
        def switch(token):
            self.client.headers["Authorization"] = f"Bearer {token}"
        switch(1)
        first = self.client.get(url).json()["sessions"][0]["id"]
        switch(101)
        devices = self.client.get(url).json()
        self.assertEqual(len(devices["sessions"]), 2)
        self.assertEqual(len(devices["events"]), 2)
        second = devices["sessions"][0]["id"]
        self.assertNotEqual(first, second)
        revoke = url + "/" + first + "/thu-hoi"
        switch(2)
        self.assertEqual(self.client.post(revoke).status_code, 404)
        switch(1)
        self.assertEqual(self.client.post(revoke).status_code, 409)
        self.client.post(API + "/ca-hoc/1/dot-diem-danh/dau_gio/mo").raise_for_status()

        def revoke_mid_scan(*args, **kwargs):
            self.client.post(revoke, headers={"Authorization": "Bearer 101"}).raise_for_status()
            return [dict(vector=[1.] * 512, bbox=[0, 0, 50, 50])]
        with patch("main.ai_core_client.process_frame", side_effect=revoke_mid_scan) as ai:
            response = self.client.post(API + "/diem-danh", json=dict(ca_hoc_id=1, frame_base64="qa"))
            self.assertEqual(response.status_code, 401)
            ai.assert_called_once()
        self.assertEqual(self.client.get(CLASSES).status_code, 401)
        switch(101)
        self.assertEqual(self.client.get(API + "/ca-hoc/1/dot-diem-danh/dau_gio/hang-cho").json(), [])
        self.assertEqual(self.client.post(revoke).status_code, 404)
        result = self.client.get(url).json()
        self.assertEqual(len(result["sessions"]), 1)
        self.assertEqual(result["events"][0]["actor"], second)
        self.client.post(url + "/dang-xuat").raise_for_status()
        self.assertEqual(self.client.get(url).status_code, 401)
        switch(201)
        logs = self.client.get(url).json()["events"]
        self.assertCountEqual([e["action"] for e in logs], ["login"] * 3 + ["logout", "revoke"])

    @unittest.skipUnless(os.getenv("FACEID_QA_PORT"), "Requires isolated local PostgreSQL with vector")
    def test_scan_pool_isolation(self):
        import db
        conn = self.prepare_classes()
        self.enterContext(patch.object(db, "_build_db_config", return_value=self.scan_config(conn)))
        self.enterContext(patch.dict(os.environ, FACE_SCAN_POOL_SIZE="1"))
        self.addCleanup(db.close_scan_pool)
        self.client.headers["Authorization"] = "Bearer 1"
        with db.scan_connection(db.get_connection) as first, first.cursor() as cur:
            cur.execute("DELETE FROM PhanCongGiangVien")
            # No spare connection: fail closed instead of bypassing permissions.
            self.assertEqual(self.client.get(CLASSES).status_code, 503)
        with db.scan_connection(db.get_connection) as reused, reused.cursor() as cur:
            self.assertIs(reused, first)
            cur.execute("SELECT count(*) FROM PhanCongGiangVien")
            self.assertEqual(cur.fetchone()[0], 2)
        self.assertEqual(self.client.get(CLASSES).status_code, 200)
        with conn, conn.cursor() as cur:
            cur.execute("DELETE FROM PhanCongGiangVien WHERE lop_id=1")
        self.assertEqual(self.client.get(CLASSES).status_code, 403)
        db.close_scan_pool()
        self.assertTrue(first.closed)

    @unittest.skipUnless(os.getenv("FACEID_QA_PORT"), "Requires isolated local PostgreSQL with vector")
    def test_pad_one_to_many(self):
        import base64
        from decimal import Decimal
        from types import SimpleNamespace
        import cv2
        import numpy as np
        from ai_service import insightface_run as core

        conn = self.prepare_classes()
        self.client.headers["Authorization"] = "Bearer 1"
        self.enterContext(patch("main.PAD_THRESHOLD", .5))
        self.enterContext(patch("main.head_challenge", None))
        with conn, conn.cursor() as cur:
            # The closest match overall belongs to class 2. Class 1 has two candidates.
            cur.execute("UPDATE SinhVien SET vector_khuon_mat=%s WHERE lop_id=2",
                        (main.KeyRing().seal([-1.] * 512),))
            cur.execute("INSERT INTO SinhVien(ma_sv,ho_ten,lop_id,vector_khuon_mat,vector_version) "
                        "VALUES ('QA3','C',1,%s,%s) RETURNING id",
                        (main.KeyRing().seal([-1.] * 511 + [1.]), main.MODEL_VERSION))
            target = cur.fetchone()[0]

        ai = TestClient(core.app)
        self.addCleanup(ai.close)
        model = self.enterContext(patch.object(core, "app_ai"))
        real_score = core.passive.real_score
        pad = self.enterContext(patch.object(core.passive, "real_score"))
        self.enterContext(patch.object(main.ai_core_client.httpx, "post",
            side_effect=lambda url, json, timeout: ai.post("/api/v1/process-frame", json=json)))
        tile = np.repeat(((np.indices((112, 112)).sum(axis=0)//8 % 2)*100+70)
                         .astype(np.uint8)[:, :, None], 3, axis=2)

        def face(i, vector, nose=56):
            return SimpleNamespace(bbox=np.array([112*i, 0, 112*(i+1), 112]), det_score=.98,
                                   embedding=np.array(vector, dtype=np.float32),
                                   kps=np.array([[36, 40], [76, 40], [nose, 60], [42, 80], [70, 80]]))

        def scan(round_name, image):
            encoded = base64.b64encode(cv2.imencode(".png", image)[1]).decode()
            response = self.client.post(API + "/diem-danh", json=dict(
                ca_hoc_id=1, loai_dot=round_name, frame_base64=encoded))
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()["ket_qua"]

        base = API + "/ca-hoc/1/dot-diem-danh/"
        start = base + "dau_gio"
        self.assertEqual(self.client.post(start + "/mo").status_code, 200)
        model.get.return_value = [face(0, [1]*512), face(1, [1]*512),
                                  face(2, [1, -1]*256), face(3, [-1]*512)]
        pad.side_effect = [0., .87654, .91236]
        results = scan("dau_gio", np.hstack([tile, np.zeros_like(tile), tile, tile]))
        self.assertEqual([r["ket_qua"] for r in results],
                         ["khong_dat_pad", "anh_loi", "khong_du_giong", "cho_giang_vien_xac_nhan"])
        self.assertEqual(results[-1]["sinh_vien_id"], target)
        with conn, conn.cursor() as cur:
            cur.execute("SELECT diem_song FROM NhatKyXacThuc ORDER BY id")
            self.assertEqual(cur.fetchall(), [(Decimal("0"),), (None,), (Decimal(".8765"),),
                                              (Decimal(".9124"),)])
        self.assertEqual([r["ma_sv"] for r in self.client.get(start + "/hang-cho").json()], ["QA3"])
        self.assertEqual(self.client.post(start + "/xac-nhan").status_code, 200)

        end = base + "cuoi_gio"
        self.assertEqual(self.client.post(end + "/mo").status_code, 200)
        # Duplicate enrollment must not select the lowest student ID.
        with conn, conn.cursor() as cur:
            cur.execute("UPDATE SinhVien SET vector_khuon_mat=%s WHERE id=%s",
                        (main.KeyRing().seal([1.] * 512), target))
        model.get.return_value = [face(0, [1]*512)]
        pad.side_effect = [.92]
        tied, = scan("cuoi_gio", tile)
        self.assertEqual(tied["ket_qua"], "khong_ro_danh_tinh")
        self.assertNotIn("sinh_vien_id", tied)
        with conn, conn.cursor() as cur:
            cur.execute("SELECT sinh_vien_id,ly_do_tu_choi FROM NhatKyXacThuc ORDER BY id DESC LIMIT 1")
            self.assertEqual(cur.fetchone(), (None, "khong_ro_danh_tinh"))
            cur.execute("UPDATE SinhVien SET vector_khuon_mat=%s WHERE id=%s",
                        (main.KeyRing().seal([-1.] * 511 + [1.]), target))
        self.assertEqual(self.client.get(end + "/hang-cho").json(), [])

        if core.passive.DEFAULT_PATH.is_file():
            # Exercise the actual ONNX model on synthetic pixels. No ground truth.
            model.get.return_value = [face(0, [-1]*512)]
            pad.side_effect = real_score
            with patch("main.head_challenge", main.HeadChallenge()), \
                 patch.dict(os.environ, FACE_PAD_MODEL=str(core.passive.DEFAULT_PATH), FACE_PAD_DEVICE="cpu"):
                for _ in range(2):
                    static, = scan("cuoi_gio", tile)
                    self.assertIn(static["ket_qua"], ("khong_dat_pad", "kiem_tra_song"))
                self.assertEqual(self.client.get(end + "/hang-cho").json(), [])

        pad.side_effect = [.81, .24, .85, .86, .87, .88, .93]
        with patch("main.head_challenge", main.HeadChallenge()), \
             patch("liveness.secrets.choice", return_value=1), \
             patch("liveness.monotonic", side_effect=[0, 2, 3, 4, 5, 6]):
            for i, nose in enumerate([56, 68, 68, 56, 68, 44, 56]):
                model.get.return_value = [face(0, [-1]*512, nose)]
                result, = scan("cuoi_gio", tile+i)
                if i == 2:
                    self.assertIn("bắt đầu", result["message"])
                if i < 6:
                    self.assertEqual(result["ket_qua"], "khong_dat_pad" if i == 1 else "kiem_tra_song")
                    self.assertEqual(self.client.get(end + "/hang-cho").json(), [])
                else:
                    self.assertEqual(result["sinh_vien_id"], target)
        self.assertEqual(self.client.post(end + "/xac-nhan").status_code, 200)
        with conn, conn.cursor() as cur:
            cur.execute("SELECT sinh_vien_id, dau_gio, cuoi_gio, trang_thai FROM LichSuDiemDanh "
                        "WHERE ca_hoc_id=1 ORDER BY sinh_vien_id")
            self.assertEqual(cur.fetchall(), [(1, False, False, "vang"), (target, True, True, "co_mat")])
            cur.execute("SELECT diem_song FROM NhatKyXacThuc ORDER BY id DESC LIMIT 2")
            self.assertEqual(cur.fetchall(), [(Decimal(".93"),), (Decimal(".24"),)])

    @unittest.skipUnless(os.getenv("FACEID_QA_PORT"), "Requires isolated local PostgreSQL with vector")
    def test_revoked_during_inference(self):
        conn = self.prepare_classes()
        self.client.headers["Authorization"] = "Bearer 1"
        base = API + "/ca-hoc/1/dot-diem-danh/dau_gio"
        self.client.post(base + "/mo").raise_for_status()

        def revoke(*args, **kwargs):
            with conn, conn.cursor() as cur:
                cur.execute("DELETE FROM PhanCongGiangVien WHERE lop_id=1")
            return [dict(vector=[1.] * 512, bbox=[0, 0, 50, 50])]

        with patch("main.ai_core_client.process_frame", side_effect=revoke) as ai:
            response = self.client.post(API + "/diem-danh", json=dict(ca_hoc_id=1, frame_base64="qa"))
            self.assertEqual(response.status_code, 403)
            ai.assert_called_once()
        self.assertEqual(self.client.post(base + "/xac-nhan").status_code, 403)
        with conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM HangChoDiemDanh")
            self.assertEqual(cur.fetchone()[0], 0)
            cur.execute("SELECT trang_thai FROM DotDiemDanh")
            self.assertEqual(cur.fetchall(), [("mo",)])

    @unittest.skipUnless(os.getenv("FACEID_QA_PORT"), "Requires isolated local PostgreSQL with vector")
    def test_two_recovered_stores_lost_commit_reply(self):
        from tempfile import TemporaryDirectory
        from threading import Barrier, local
        from urllib.parse import urlsplit
        from local_attendance_core import (CachedSession, LocalAttendanceStore, default_database_path,
                                           offline_root, sync_pending_attendance)
        from offline_recovery import review, restore

        conn = self.prepare_classes()
        self.client.headers["Authorization"] = "Bearer 1"
        self.client.post(API + "/ca-hoc/1/dot-diem-danh/dau_gio/mo").raise_for_status()
        snapshot = self.client.get(API + "/ca-hoc/1/doi-soat").json()
        scope = ("qa", "a" * 64)
        key = Fernet.generate_key()
        stores = []
        for index in range(2):
            root = self.enterContext(TemporaryDirectory())
            with patch.dict(os.environ, LOCALAPPDATA=root):
                source = offline_root() / "attendance.sqlite3"
                if index == 0:
                    old = LocalAttendanceStore(source, key)
                    old.replace_session_cache([CachedSession("1", "1", snapshot["ngay"], snapshot["gio_bat_dau"])])
                    old.record_attendance_by_code("1", "QA1")
                    original = source.read_bytes()
                else:
                    source.parent.mkdir(parents=True)
                    source.write_bytes(original)
                store = LocalAttendanceStore(default_database_path(owner=scope[1]), key)
                item, = review(store, scope, 1, snapshot)[0]
                restore(store, scope, item, snapshot, lambda: scope)
                stores.append(store)

        # Both devices see an empty queue. Discard only the first successful INSERT reply.
        barrier = Barrier(2, timeout=10)
        device = local()
        writes = []
        def transport(method, url, *, json, **kwargs):
            response = self.client.request(method, urlsplit(url).path, json=json,
                                           headers={"Authorization": "Bearer " + device.token})
            response.raise_for_status()
            state = response.json()["trang_thai"]
            if state == "chua_nhan":
                barrier.wait()
            if not json["chi_kiem_tra"]:
                writes.append(state)
                if state == "da_them":
                    raise api_client.requests.Timeout("reply lost after commit")
            return response

        def sync(index):
            device.token = ("1", "101")[index]
            return sync_pending_attendance(stores[index], self.fail, recover_fn=api_client.dong_bo_phuc_hoi)

        with patch.multiple(api_client, _access="qa", _expires=float("inf"), BASE_URL="http://127.0.0.1"), \
                patch.object(api_client.requests, "request", side_effect=transport), ThreadPoolExecutor(2) as pool:
            results = list(pool.map(sync, range(2)))
        self.assertCountEqual(writes, ["da_them", "da_nhan"])
        for result in results:
            self.assertEqual(result["loi"], [])
            self.assertEqual(result["con_cho"], 0)
        with conn, conn.cursor() as cur:
            cur.execute("SELECT request_id::text, trang_thai FROM HangChoDiemDanh")
            self.assertEqual(cur.fetchall(), [(item.request, "cho_xac_nhan")])
            cur.execute("SELECT count(*) FROM LichSuDiemDanh")
            self.assertEqual(cur.fetchone()[0], 0)

    @unittest.skipUnless(os.getenv("FACEID_QA_PORT"), "Requires isolated local PostgreSQL with vector")
    def test_recovery_two_devices_and_reopened_round(self):
        from threading import Barrier
        conn = self.prepare_classes()
        base = API + "/ca-hoc/1/dot-diem-danh"
        url = API + "/diem-danh/phuc-hoi"
        self.client.headers["Authorization"] = "Bearer 1"
        def open_round(kind):
            self.client.post(base + "/" + kind + "/mo").raise_for_status()
            return self.client.get(base).json()["cac_dot"][kind]["mo_luc"]

        payload = dict(ca_hoc_id=1, loai_dot="dau_gio", ma_sv="QA1", sinh_vien_id=1,
                       request_id=str(uuid4()), mo_luc=open_round("dau_gio"), chi_kiem_tra=False)
        def send(**changes):
            return self.client.post(url, json=dict(payload, **changes))

        self.assertEqual(self.client.post(url, headers={"Authorization": "Bearer 2"},
                                          json=payload).status_code, 403)
        self.assertEqual(send(sinh_vien_id=2).status_code, 409)
        self.assertEqual(send(chi_kiem_tra=True).json()["trang_thai"], "chua_nhan")
        self.client.post(base + "/dau_gio/xac-nhan").raise_for_status()
        self.assertEqual(send().status_code, 409)
        new = open_round("dau_gio")
        self.assertEqual(send().status_code, 409)
        payload["mo_luc"] = new
        barrier = Barrier(2, timeout=5)

        def device(token):
            headers = {"Authorization": "Bearer " + token}
            check = self.client.post(url, headers=headers, json=dict(payload, chi_kiem_tra=True))
            self.assertEqual(check.json()["trang_thai"], "chua_nhan")
            barrier.wait()
            return self.client.post(url, headers=headers, json=payload).json()["trang_thai"]

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(device, ["1", "101"]), ["da_them", "da_nhan"])
        self.assertEqual(send(request_id=str(uuid4())).status_code, 409)
        self.client.post(base + "/dau_gio/xac-nhan").raise_for_status()
        self.assertEqual(send(chi_kiem_tra=True).json()["trang_thai"], "da_nhan")
        self.assertEqual(send(loai_dot="cuoi_gio", mo_luc=open_round("cuoi_gio")).status_code, 409)
        with conn, conn.cursor() as cur:
            cur.execute("SELECT request_id::text, trang_thai FROM HangChoDiemDanh")
            self.assertEqual(cur.fetchall(), [(payload["request_id"], "chap_nhan")])

    @unittest.skipUnless(os.getenv("FACEID_QA_PORT"), "Requires isolated local PostgreSQL with vector")
    def test_shared_round_status(self):
        self.prepare_classes()
        base = API + "/ca-hoc/1/dot-diem-danh"
        self.client.headers["Authorization"] = "Bearer 2"
        review = API + "/ca-hoc/1/doi-soat"
        self.assertEqual(self.client.get(review).status_code, 403)
        self.assertEqual(self.client.get(base).status_code, 403)
        self.client.headers["Authorization"] = "Bearer 1"
        def status():
            return self.client.get(base).json()

        self.assertEqual(status()["cac_dot"]["dau_gio"]["trang_thai"], "chua_mo")
        start = base + "/dau_gio/mo"
        close = base + "/dau_gio/xac-nhan"
        self.assertEqual(self.client.post(start, params={"mo_luc": ""}).status_code, 200)
        old = status()["cac_dot"]["dau_gio"]["mo_luc"]
        self.assertTrue(old)
        code = dict(ca_hoc_id=1, loai_dot="dau_gio", ma_sv="QA1", mo_luc=old)
        frame = dict(ca_hoc_id=1, frame_base64="qa")
        def reopen_during_ai(_):
            self.client.post(close, params={"mo_luc": old}).raise_for_status()
            self.client.post(start, params={"mo_luc": old}).raise_for_status()
            return [dict(vector=[1.] * 512, bbox=[0, 0, 50, 50])]

        with patch("main.ai_core_client.process_frame", side_effect=reopen_during_ai) as ai:
            self.assertEqual(self.client.post(API + "/diem-danh", json=frame).status_code, 409)
            self.assertEqual(self.client.post(API + "/diem-danh", json=dict(frame, mo_luc=old)).status_code, 409)
            self.assertEqual(ai.call_count, 1)
        self.assertEqual(self.client.post(close, params={"mo_luc": old}).status_code, 409)
        manual = API + "/diem-danh/ma-sv"
        self.assertEqual(self.client.post(manual, json=code).status_code, 409)
        current = status()["cac_dot"]["dau_gio"]
        self.assertEqual(current["so_cho"], 0)
        code["mo_luc"] = current["mo_luc"]
        def snapshot():
            rows = self.client.get(review).json()["rows"]
            self.assertEqual({r["ma_sv"] for r in rows}, {"QA1"})
            return next(r for r in rows if r["loai_dot"] == "dau_gio")
        self.assertEqual(snapshot()["mo_luc"], current["mo_luc"])
        self.assertFalse(snapshot()["hang_cho"])
        self.client.post(manual, json=code).raise_for_status()
        self.assertTrue(snapshot()["hang_cho"])
        self.assertEqual(status()["cac_dot"]["dau_gio"]["so_cho"], 1)
        self.client.post(close, params={"mo_luc": current["mo_luc"]}).raise_for_status()
        self.assertTrue(snapshot()["lich_su"])
        self.assertIsNone(snapshot()["mo_luc"])
        self.assertEqual(status()["cac_dot"]["dau_gio"]["so_cho"], 0)
        self.assertFalse(status()["da_chot"])
        self.assertEqual(self.client.post(start, params={"mo_luc": old}).status_code, 409)
        self.client.post(base + "/cuoi_gio/mo").raise_for_status()
        self.client.post(base + "/cuoi_gio/xac-nhan").raise_for_status()
        self.assertTrue(status()["da_chot"])

    @unittest.skipUnless(os.getenv("FACEID_QA_PORT"), "Requires isolated local PostgreSQL with vector")
    def test_two_classes(self):
        conn = self.prepare_classes()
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
                    code = dict(ca_hoc_id=ca, loai_dot=loai, ma_sv=f"QA{ca}")
                    if loai == "dau_gio":
                        check("POST", "/diem-danh/ma-sv", json=code)
                    frame = dict(ca_hoc_id=ca, frame_base64="qa", loai_dot=loai)
                    if allowed and os.getenv("FACEID_QA_REAL_AI") == "1":
                        # Only the explicitly started loopback QA service sees this synthetic image.
                        import base64
                        import cv2
                        import numpy as np
                        raw = cv2.imencode(".png", np.full((240, 320, 3), 120, np.uint8))[1]
                        with patch.object(main.ai_core_client, "AI_CORE_BASE_URL", "http://127.0.0.1:18091"):
                            empty = check("POST", "/diem-danh", json=dict(
                                frame, frame_base64=base64.b64encode(raw).decode()))
                        self.assertEqual(empty, {"so_mat_thay": 0, "ket_qua": []})
                    face = dict(vector=[1.0] * 512, bbox=[0, 0, 50, 50])
                    blurred = dict(error_code="anh_mo", bbox=[50, 0, 100, 50])
                    if allowed:
                        with patch("main.ai_core_client.process_frame", return_value=[blurred]):
                            rejected = check("POST", "/diem-danh", json=frame)
                        self.assertEqual(rejected["ket_qua"][0]["ket_qua"], "anh_mo")
                        self.assertFalse(rejected["ket_qua"][0]["nhan_dien"])
                        with conn, conn.cursor() as cur:
                            cur.execute("SELECT count(*) FROM NhatKyXacThuc WHERE ca_hoc_id=%s "
                                        "AND ket_qua='tu_choi' AND ly_do_tu_choi='anh_mo'", (ca,))
                            self.assertGreater(cur.fetchone()[0], 0)
                    with patch("main.ai_core_client.process_frame", return_value=[blurred, face, face]) as ai:
                        result = check("POST", "/diem-danh", json=frame)
                        self.assertEqual(ai.call_count, int(allowed))
                    if allowed:
                        first = "da_vao_hang_cho" if loai == "dau_gio" else "cho_giang_vien_xac_nhan"
                        self.assertEqual([r["ket_qua"] for r in result["ket_qua"]],
                                         ["anh_mo", first, "da_vao_hang_cho"])
                        self.assertTrue(check("POST", "/diem-danh/ma-sv", json=code)["da_co_trong_hang_cho"])
                    queue = check("GET", base + "/hang-cho")
                    if allowed:
                        self.assertEqual([r["ma_sv"] for r in queue], [code["ma_sv"]])
                    if not allowed:
                        check("POST", base + "/xac-nhan")
                        continue
                    processing, resume = Event(), Event()

                    def slow_ai(_):
                        processing.set()
                        if not resume.wait(8):
                            raise TimeoutError("Confirmation did not finish")
                        return [face]

                    with patch("main.ai_core_client.process_frame", side_effect=slow_ai), ThreadPoolExecutor(1) as pool:
                        late = pool.submit(self.client.post, API + "/diem-danh", json=frame)
                        try:
                            self.assertTrue(processing.wait(5))
                            check("POST", base + "/xac-nhan")
                        finally:
                            resume.set()
                        self.assertEqual(late.result(timeout=5).status_code, 409)
                    self.assertEqual(len(check("GET", base + "/hang-cho")), 1)
                check("GET", f"/diem-danh/{ca}")
                report = check("GET", f"/lop-hoc/{ca}/chuyen-can")
                if allowed:
                    self.assertEqual(report[0]["co_mat"], 1)
            with conn.cursor() as cur:
                cur.execute("SELECT giang_vien_id FROM DotDiemDanh WHERE ca_hoc_id=%s", (i,))
                self.assertEqual(cur.fetchall(), [(identity(i)["id"],)] * 2)
        for change in ["is_active=false", "is_active=true, vai_tro='sinh_vien'"]:
            with conn, conn.cursor() as cur:
                cur.execute("UPDATE NguoiDungHeThong SET " + change)
            self.assertEqual(self.client.get(CLASSES).status_code, 403)
        with conn, conn.cursor() as cur:
            cur.execute("UPDATE NguoiDungHeThong SET vai_tro='giang_vien'")
            cur.execute("DELETE FROM PhanCongGiangVien WHERE lop_id=2")
        self.assertEqual(self.client.get(CLASSES).status_code, 403)
