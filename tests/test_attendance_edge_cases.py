import os
import sys
import time
import unittest
from pathlib import Path
from threading import get_ident
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "FaceID-Backend"))
sys.path.insert(0, str(ROOT / "FaceID-Client"))

from PyQt6.QtTest import QTest
from fastapi.testclient import TestClient
from psycopg2 import errors as pg_errors

import main
from teacher_auth import Teacher, current_teacher
import main_window as ui


class _FakeAttendanceCursor:
    """Giả lập cursor PostgreSQL có ép ràng buộc chk_ly_do_tu_choi như schema thật."""

    def __init__(self, *, match_rows, fail_on_audit=None):
        self.match_rows = match_rows
        self.fail_on_audit = fail_on_audit
        self.audit_params = []
        self.queue_inserts = 0
        self._next_fetchone = None
        self._next_fetchall = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=None):
        normalized = " ".join(sql.split()).lower()
        if normalized.startswith("select lop_id from cahoc"):
            self._next_fetchone = (1,)
        elif "from nguoidunghethong" in normalized and "phanconggiangvien" in normalized:
            self._next_fetchone = (1,)
        elif "from dotdiemdanh" in normalized:
            self._next_fetchone = (10, None)
        elif "s.vector_khuon_mat" in normalized:
            self._next_fetchall = list(self.match_rows)
        elif "from hangchodiemdanh" in normalized:
            self._next_fetchone = (1,) if self.queue_inserts else None
        elif "insert into nhatkyxacthuc" in normalized:
            if self.fail_on_audit is not None:
                raise self.fail_on_audit
            ket_qua = params[2]
            ly_do = params[3]
            if ket_qua == "tu_choi" and ly_do is None:
                raise pg_errors.CheckViolation("new row violates check constraint chk_ly_do_tu_choi")
            self.audit_params.append(params)
        elif "insert into hangchodiemdanh" in normalized:
            self.queue_inserts += 1
            self._next_fetchone = (99,)

    def fetchone(self):
        return self._next_fetchone

    def fetchall(self):
        return self._next_fetchall


class _FakeConn:
    def __init__(self, cursor):
        self._cursor = cursor
        self.closed = 0
        self.committed = False
        self.rolled_back = False

    def cursor(self):
        return self._cursor

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = 1


class AttendanceEdgeCaseTests(unittest.TestCase):
    def test_pad_required_before_attendance(self):
        cursor = _FakeAttendanceCursor(match_rows=[(1, 5, "QA", .4)])
        with patch("main.get_connection", return_value=_FakeConn(cursor)), \
             patch("main.PAD_THRESHOLD", .5), patch("main.head_challenge", None), \
             patch("main.ai_core_client.process_frame") as detect:
            for score in (None, .01, .8):
                detect.return_value = [dict(vector=[.1] * 512, bbox=[0, 0, 80, 80], pad_real=score)]
                response = self.client.post("/api/v1/diem-danh", json={
                    "ca_hoc_id": 1, "frame_base64": "AAAA", "loai_dot": "dau_gio"})
                detect.assert_called_with("AAAA", check_passive=True)
                if score is None:
                    self.assertEqual(response.status_code, 503)
                    self.assertEqual(cursor.audit_params, [])
                else:
                    self.assertEqual(cursor.audit_params[-1][5], score)
                if score is not None and score < .5:
                    self.assertEqual(response.json()["ket_qua"][0]["ket_qua"], "khong_dat_pad")
                    self.assertEqual(cursor.audit_params[-1][3], "khong_dat_pad")
                self.assertEqual(cursor.queue_inserts, int(score == .8))

    def test_interrupted_hybrid_scan_requires_new_neutral_frame(self):
        cursor = _FakeAttendanceCursor(match_rows=[(1, 5, "QA", .2)])
        face = dict(vector=[.1]*512, bbox=[0, 0, 80, 80], pad_real=.8, nose_offset=0)
        with patch("main.get_connection", return_value=_FakeConn(cursor)), \
             patch("main.PAD_THRESHOLD", .5), patch("main.head_challenge", main.HeadChallenge()), \
             patch("main.ai_core_client.process_frame") as detect:
            def scan(faces):
                detect.return_value = faces
                return self.client.post("/api/v1/diem-danh", json={
                    "ca_hoc_id": 1, "frame_base64": "AAAA", "loai_dot": "dau_gio"})

            for interruption, status in [([], 200), ([face, face], 200),
                                         ([dict(face, pad_real=None)], 503),
                                         ([dict(face, error_code="anh_mo")], 200)]:
                with self.subTest(interruption=len(interruption), status=status):
                    self.assertEqual(scan([face]).json()["ket_qua"][0]["ket_qua"], "kiem_tra_song")
                    self.assertEqual(scan(interruption).status_code, status)
                    result = scan([dict(face, nose_offset=.3)]).json()["ket_qua"][0]
                    self.assertIn("bắt đầu", result["message"])
                    self.assertEqual(cursor.queue_inserts, 0)

    def test_two_devices_cannot_join_steps_for_same_student(self):
        cursor = _FakeAttendanceCursor(match_rows=[(1, 5, "QA", .2)])
        with patch("main.get_connection", return_value=_FakeConn(cursor)), \
             patch("main.PAD_THRESHOLD", .5), patch("main.head_challenge", main.HeadChallenge()), \
             patch("liveness.secrets.choice", return_value=1), \
             patch("liveness.monotonic", side_effect=range(7)), \
             patch("main.ai_core_client.process_frame") as detect:
            steps = [("A", 0), ("B", .3), ("A", -.3), ("B", 0),
                     ("A", .3), ("A", -.3), ("A", 0)]
            for i, (device, offset) in enumerate(steps):
                detect.return_value = [dict(vector=[.1]*512, bbox=[0, 0, 80, 80],
                                            pad_real=.9, nose_offset=offset)]
                response = self.client.post("/api/v1/diem-danh", json={
                    "ca_hoc_id": 1, "frame_base64": f"AAA{i}", "device_id": device})
                self.assertEqual(response.status_code, 200, response.text)
                row, = response.json()["ket_qua"]
                self.assertEqual(row["nhan_dien"], i == 6)
                self.assertEqual(cursor.queue_inserts, int(i == 6))

    def test_online_challenge_before_queue(self):
        cursor = _FakeAttendanceCursor(match_rows=[(1, 5, "QA", .4)])
        face = {"vector": [.1] * 512, "bbox": [10, 20, 110, 120]}
        with patch("main.get_connection", return_value=_FakeConn(cursor)), \
             patch("main.head_challenge", main.HeadChallenge()), \
             patch("liveness.secrets.choice", return_value=1), \
             patch("main.ai_core_client.process_frame") as detect:
            def scan(offset, image, count=1):
                detect.return_value = [dict(face, nose_offset=offset)] * count
                response = self.client.post("/api/v1/diem-danh", json={
                    "ca_hoc_id": 1, "frame_base64": image, "loai_dot": "dau_gio"})
                self.assertEqual(response.status_code, 200, response.text)
                return response.json()

            self.assertEqual(scan(0, "AAAA", 2)["ket_qua"][0]["ket_qua"], "nhieu_mat")
            self.assertFalse(scan(None, "AAAA")["ket_qua"][0]["nhan_dien"])
            with patch("liveness.monotonic", side_effect=range(7)):
                for angle, image in [(0, "AAAA"), (0, "AAAA"), (-.3, "AAAB"),
                                     (.3, "AAAC"), (-.3, "AAAD"), (0, "AAAA")]:
                    result = scan(angle, image)
                    self.assertEqual(ui.phan_loai_phan_hoi_quet(result)[0], "trung_tinh")
                    self.assertEqual(cursor.queue_inserts, 0)
                self.assertTrue(scan(0, "AAAE")["ket_qua"][0]["nhan_dien"])
                self.assertEqual(cursor.queue_inserts, 1)
                self.assertIsNone(cursor.audit_params[-1][5])

    def setUp(self):
        # Preserve exact boundary distances in these queue/PAD unit tests.
        # The real matcher and encrypted gallery are exercised in test_teacher_auth.
        self.enterContext(patch("main.nearest", side_effect=lambda probes, rows, version:
                                {idx: (sid, name, distance) for idx, sid, name, distance in rows}))
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.enterContext(patch.object(Teacher, "check_session"))
        main.app.dependency_overrides[current_teacher] = lambda: Teacher(
            "00000000-0000-0000-0000-000000000001", (1,), session="qa"
        )
        self.addCleanup(main.app.dependency_overrides.clear)

    def test_ghi_audit_log_guarantees_reason_for_tu_choi(self):
        cur = Mock()
        main.ghi_audit_log(cur, 1, 2, "khong_du_giong", 0.72)
        params = cur.execute.call_args[0][1]
        self.assertEqual(params[2], "tu_choi")
        self.assertTrue(params[3])

    def test_stranger_face_writes_rejection_reason_and_returns_200(self):
        cursor = _FakeAttendanceCursor(match_rows=[(1, 5, "Nguyen Van A", 0.72)])
        conn_check = _FakeConn(_FakeAttendanceCursor(match_rows=[]))
        conn_main = _FakeConn(cursor)
        face = {"vector": [0.1] * 512, "bbox": [10, 20, 110, 120]}

        with patch("main.get_connection", side_effect=[conn_check, conn_main]), \
             patch("main.ai_core_client.process_frame", return_value=[face]):
            resp = self.client.post(
                "/api/v1/diem-danh",
                json={"ca_hoc_id": 1, "frame_base64": "qa", "loai_dot": "dau_gio"},
            )

        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["so_mat_thay"], 1)
        self.assertFalse(body["ket_qua"][0]["nhan_dien"])
        self.assertEqual(body["ket_qua"][0]["ket_qua"], "khong_du_giong")
        self.assertEqual(cursor.queue_inserts, 0)
        self.assertEqual(len(cursor.audit_params), 1)
        self.assertEqual(cursor.audit_params[0][2], "tu_choi")
        self.assertIsNotNone(cursor.audit_params[0][3])
        self.assertTrue(conn_main.committed)

    def test_integrity_error_returns_400_and_operational_error_returns_503(self):
        face = {"vector": [0.1] * 512, "bbox": [0, 0, 50, 50]}

        for exc, expected_status in [
            (pg_errors.CheckViolation("bad data"), 400),
            (pg_errors.OperationalError("db down"), 503),
        ]:
            conn_check = _FakeConn(_FakeAttendanceCursor(match_rows=[]))
            conn_main = _FakeConn(
                _FakeAttendanceCursor(match_rows=[(1, 5, "Nguyen Van A", 0.72)], fail_on_audit=exc)
            )
            with patch("main.get_connection", side_effect=[conn_check, conn_main]), \
                 patch("main.ai_core_client.process_frame", return_value=[face]):
                resp = self.client.post(
                    "/api/v1/diem-danh",
                    json={"ca_hoc_id": 1, "frame_base64": "qa", "loai_dot": "dau_gio"},
                )
            self.assertEqual(resp.status_code, expected_status, resp.text)
            self.assertTrue(conn_main.rolled_back)


class ClientExportErrorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.QApplication.instance() or ui.QApplication([])

    def test_xuat_chuyen_can_handles_runtime_error_with_warning(self):
        screen = ui.ManHinhBatDauCa(lambda *args: None, debug=False)
        self.addCleanup(screen.deleteLater)
        screen.combo_lop.blockSignals(True)
        screen.combo_lop.addItem("CNTT 01", 1)
        screen.combo_lop.blockSignals(False)

        caller_threads = []

        def fake_chuyen_can(_lop_id):
            caller_threads.append(get_ident())
            raise RuntimeError("Phiên hết hạn, vui lòng đăng nhập lại")

        with patch.object(
            ui.api_client,
            "chuyen_can",
            side_effect=fake_chuyen_can,
            create=True,
        ), patch.object(ui.QMessageBox, "warning") as warn:
            screen.xuat_chuyen_can()
            deadline = time.monotonic() + 3
            while screen.co_tac_vu_dang_chay() and time.monotonic() < deadline:
                QTest.qWait(10)

        self.assertFalse(screen.co_tac_vu_dang_chay())
        self.assertEqual(len(caller_threads), 1)
        self.assertNotEqual(caller_threads[0], get_ident())
        warn.assert_called_once()
        self.assertIn("Phiên hết hạn", warn.call_args[0][2])
