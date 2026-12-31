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
        self.auth.side_effect = lambda url, headers, **kw: Mock(
            status_code=200, json=lambda: {"id": identity(int(headers["Authorization"].split()[1]))["id"],
                                           "app_metadata": identity(1)["app_metadata"]})
        return conn

    def scan_config(self, conn):
        config = conn.get_dsn_parameters()
        return {**{k: config[k] for k in ("host", "port", "dbname", "user", "options")},
                "password": os.environ["FACEID_QA_PASSWORD"]}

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
