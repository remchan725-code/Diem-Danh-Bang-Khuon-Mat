from datetime import datetime, timezone
import io
import os
from cryptography.fernet import Fernet
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "FaceID-Backend"))

from fastapi.testclient import TestClient

import db
import main
import teacher_auth


def _auth_response(user_int: int, status_code: int = 200):
    return Mock(status_code=status_code, json=lambda: {"id": str(UUID(int=user_int))})


class _ScriptedCursor:
    def __init__(self, handler):
        self._handler = handler
        self.executed = []
        self._one = None
        self._all = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=None):
        norm = " ".join(sql.split()).lower()
        self.executed.append((norm, params))
        res = self._handler(norm, params)
        if isinstance(res, dict):
            self._one = res.get("one")
            self._all = res.get("all", [])
        else:
            self._one = res
            self._all = []

    def fetchone(self):
        return self._one

    def fetchall(self):
        return self._all


class _FakeConn:
    def __init__(self, cursor):
        self._cursor = cursor
        self.committed = False
        self.rolled_back = False

    def cursor(self):
        return self._cursor

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        pass


class BackendProfileAuthTests(unittest.TestCase):
    def setUp(self):
        # Scripted role/profile cursors have no session tables. Covered by test:security.
        self.enterContext(patch("teacher_auth._profile_session", return_value="qa"))
        self.session_check = self.enterContext(patch("teacher_auth.SessionGuard.check_session"))
        self.enterContext(patch.dict(os.environ, FERNET_KEY=Fernet.generate_key().decode()))
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.addCleanup(main.app.dependency_overrides.clear)
        self.enterContext(
            patch.dict(
                os.environ,
                SUPABASE_URL="https://qa.invalid",
                SUPABASE_PUBLISHABLE_KEY="qa-key",
            )
        )

    def _dummy_file(self):
        import cv2
        import numpy as np
        raw = cv2.imencode(".jpg", np.zeros((32, 32, 3), np.uint8))[1].tobytes()
        return [("anh", ("face.jpg", io.BytesIO(raw), "image/jpeg"))]

    def test_four_profile_and_face_routes_reject_unauthenticated_requests(self):
        with patch("main.ai_core_client.register_face") as ai_mock, \
             patch("main.get_connection", side_effect=AssertionError("DB must not be called")):
            r1 = self.client.post(
                "/api/v1/dang-ky-sinh-vien",
                data={"ma_sv": "SV01", "ho_ten": "Nguyen A", "lop_id": "1"},
                files=self._dummy_file(),
            )
            r2 = self.client.post(
                "/api/v1/yeu-cau-khuon-mat",
                data={"sinh_vien_id": "1"},
                files=self._dummy_file(),
            )
            r3 = self.client.put(
                "/api/v1/sinh-vien/1/khuon-mat",
                files=self._dummy_file(),
            )
            r4 = self.client.delete("/api/v1/sinh-vien/1")

        self.assertEqual(r1.status_code, 401, r1.text)
        self.assertEqual(r2.status_code, 401, r2.text)
        self.assertEqual(r3.status_code, 401, r3.text)
        self.assertEqual(r4.status_code, 401, r4.text)
        ai_mock.assert_not_called()

    def test_admin_routes_reject_non_admin_role(self):
        # Auth hợp lệ nhưng truy vấn dev_admin trả None -> phải bị 403.
        role_cursor = _ScriptedCursor(lambda norm, params: None)
        self.client.headers["Authorization"] = "Bearer valid-non-admin"
        with patch("teacher_auth.requests.get", return_value=_auth_response(2)), \
             patch("teacher_auth.get_connection", return_value=_FakeConn(role_cursor)), \
             patch("main.get_connection", side_effect=AssertionError("DB must not be called")):
            r_reg = self.client.post(
                "/api/v1/dang-ky-sinh-vien",
                data={"ma_sv": "SV01", "ho_ten": "Nguyen A", "lop_id": "1"},
                files=self._dummy_file(),
            )
            r_upd = self.client.put("/api/v1/sinh-vien/1/khuon-mat", files=self._dummy_file())
            r_del = self.client.delete("/api/v1/sinh-vien/1")

        self.assertEqual(r_reg.status_code, 403, r_reg.text)
        self.assertEqual(r_upd.status_code, 403, r_upd.text)
        self.assertEqual(r_del.status_code, 403, r_del.text)

    def test_student_face_request_blocks_other_student_id_before_ai(self):
        student_cursor = _ScriptedCursor(lambda norm, params: (10, "SV010"))
        self.client.headers["Authorization"] = "Bearer student-token"
        with patch("teacher_auth.requests.get", return_value=_auth_response(10)), \
             patch("teacher_auth.get_connection", return_value=_FakeConn(student_cursor)), \
             patch("main.ai_core_client.register_face") as ai_mock, \
             patch("main.get_connection", side_effect=AssertionError("DB must not be called")):
            resp = self.client.post(
                "/api/v1/yeu-cau-khuon-mat",
                data={"sinh_vien_id": "999", "ghi_chu": "thu gian lan"},
                files=self._dummy_file(),
            )

        self.assertEqual(resp.status_code, 403, resp.text)
        ai_mock.assert_not_called()

    def test_delete_sinh_vien_blocks_linked_biometric_or_account_and_audits_clean_delete(self):
        admin_uid = str(UUID(int=1))
        self.client.headers["Authorization"] = "Bearer admin-token"

        # Case 1: Sinh viên đã có vector khuôn mặt -> bị chặn 409 giống rpc_quan_ly_sinh_vien.
        def handler_has_vector(norm, params):
            if "from nguoidunghethong" in norm:
                return (1,)
            if "from sinhvien where id" in norm:
                return (5, "SV005", 1, None, True)  # co_vector=True
            return (False,)

        conn_blocked = _FakeConn(_ScriptedCursor(handler_has_vector))
        with patch("teacher_auth.requests.get", return_value=_auth_response(1)), \
             patch("teacher_auth.get_connection", side_effect=lambda: _FakeConn(_ScriptedCursor(lambda *_: (1,)))), \
             patch("main.get_connection", return_value=conn_blocked):
            resp_blocked = self.client.delete("/api/v1/sinh-vien/5")

        self.assertEqual(resp_blocked.status_code, 409, resp_blocked.text)
        self.assertFalse(conn_blocked.committed)

        # Case 2: Sinh viên sạch (chưa liên kết gì) -> 204 và có ghi NhatKyQuanTri.
        def handler_clean(norm, params):
            if "from nguoidunghethong" in norm:
                return (1,)
            if "from sinhvien where id" in norm:
                return (6, "SV006", 1, None, False)
            if "select exists" in norm:
                return (False,)
            return None

        clean_cursor = _ScriptedCursor(handler_clean)
        conn_clean = _FakeConn(clean_cursor)
        with patch("teacher_auth.requests.get", return_value=_auth_response(1)), \
             patch("teacher_auth.get_connection", side_effect=lambda: _FakeConn(_ScriptedCursor(lambda *_: (1,)))), \
             patch("main.get_connection", return_value=conn_clean):
            resp_ok = self.client.delete("/api/v1/sinh-vien/6")

        self.assertEqual(resp_ok.status_code, 204, resp_ok.text)
        self.assertTrue(conn_clean.committed)
        audit_calls = [p for sql, p in clean_cursor.executed if "insert into nhatkyquantri" in sql]
        self.assertEqual(len(audit_calls), 1)
        self.assertEqual(audit_calls[0][0], admin_uid)
        self.assertEqual(audit_calls[0][1], "XOA_SV")

    def test_mo_dot_diem_danh_blocks_reopening_finalized_session(self):
        main.app.dependency_overrides[teacher_auth.current_teacher] = lambda: teacher_auth.Teacher(
            str(UUID(int=3)), (1,), session="qa"
        )

        def handler_finalized(norm, params):
            if norm.startswith("select lop_id from cahoc"):
                return (1,)
            if "from nguoidunghethong" in norm and "phanconggiangvien" in norm:
                return (1,)
            if "select count(*) = 2 from dotdiemdanh" in norm:
                return (True,)
            raise AssertionError(f"Should not reopen finalized round: {norm}")

        conn = _FakeConn(_ScriptedCursor(handler_finalized))
        with patch("main.get_connection", return_value=conn):
            resp = self.client.post("/api/v1/ca-hoc/10/dot-diem-danh/dau_gio/mo")

        self.assertEqual(resp.status_code, 409, resp.text)
        self.assertFalse(conn.committed)

    def test_mo_dot_diem_danh_allows_opening_when_session_not_finalized(self):
        main.app.dependency_overrides[teacher_auth.current_teacher] = lambda: teacher_auth.Teacher(
            str(UUID(int=3)), (1,), session="qa"
        )

        def handler_open(norm, params):
            if norm.startswith("select lop_id from cahoc"):
                return (1,)
            if "from nguoidunghethong" in norm and "phanconggiangvien" in norm:
                return (1,)
            if "select count(*) = 2 from dotdiemdanh" in norm:
                return (False,)
            if norm.startswith("insert into dotdiemdanh"):
                return (77,)
            return None

        conn = _FakeConn(_ScriptedCursor(handler_open))
        with patch("main.get_connection", return_value=conn):
            resp = self.client.post("/api/v1/ca-hoc/10/dot-diem-danh/dau_gio/mo")

        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.json()["trang_thai"], "mo")
        self.assertTrue(conn.committed)

    def test_admin_register_and_update_face_succeed_and_write_audit(self):
        admin_uid = str(UUID(int=1))
        self.client.headers["Authorization"] = "Bearer admin-token"
        ai_ok = {"face_count": 1, "vector": [0.5] * 512, "confidence": 0.98}

        def handler_reg(norm, params):
            if "from nguoidunghethong" in norm:
                return (1,)
            if norm.startswith("insert into sinhvien"):
                return (12,)
            return None

        reg_cursor = _ScriptedCursor(handler_reg)
        reg_conn = _FakeConn(reg_cursor)
        with patch("teacher_auth.requests.get", return_value=_auth_response(1)), \
             patch("teacher_auth.get_connection", side_effect=lambda: _FakeConn(_ScriptedCursor(lambda *_: (1,)))), \
             patch("main.ai_core_client.register_face", return_value=ai_ok), \
             patch("main.get_connection", return_value=reg_conn):
            r_reg = self.client.post(
                "/api/v1/dang-ky-sinh-vien",
                data={"ma_sv": "SV012", "ho_ten": "Tran Van B", "lop_id": "1"},
                files=self._dummy_file(),
            )

        self.assertEqual(r_reg.status_code, 200, r_reg.text)
        self.assertEqual(r_reg.json()["id"], 12)
        self.assertTrue(reg_conn.committed)
        reg_audits = [p for sql, p in reg_cursor.executed if "insert into nhatkyquantri" in sql]
        self.assertEqual(len(reg_audits), 1)
        self.assertEqual(reg_audits[0][:2], (admin_uid, "THEM_SV_KHUON_MAT"))

        def handler_upd(norm, params):
            if "from nguoidunghethong" in norm:
                return (1,)
            if norm.startswith("update sinhvien"):
                return (12,)
            return None

        upd_cursor = _ScriptedCursor(handler_upd)
        upd_conn = _FakeConn(upd_cursor)
        with patch("teacher_auth.requests.get", return_value=_auth_response(1)), \
             patch("teacher_auth.get_connection", side_effect=lambda: _FakeConn(_ScriptedCursor(lambda *_: (1,)))), \
             patch("main.ai_core_client.register_face", return_value=ai_ok), \
             patch("main.get_connection", return_value=upd_conn):
            r_upd = self.client.put("/api/v1/sinh-vien/12/khuon-mat", files=self._dummy_file())

        self.assertEqual(r_upd.status_code, 200, r_upd.text)
        self.assertTrue(upd_conn.committed)
        upd_audits = [p for sql, p in upd_cursor.executed if "insert into nhatkyquantri" in sql]
        self.assertEqual(len(upd_audits), 1)
        self.assertEqual(upd_audits[0][:2], (admin_uid, "CAP_NHAT_KHUON_MAT"))

    def test_session_revoked_while_processing_photo(self):
        conn = _FakeConn(_ScriptedCursor(lambda *_: None))
        self.client.headers["Authorization"] = "Bearer student-token"
        async def infer(_):
            self.session_check.side_effect = teacher_auth.HTTPException(401, "ended")
            return [0.5] * 512, b"qa", 0.96, b""
        with (
            patch("teacher_auth.requests.get", return_value=_auth_response(10)),
            patch("teacher_auth.get_connection", return_value=_FakeConn(_ScriptedCursor(lambda *_: (10, "SV010")))),
            patch("main.tao_template_tu_anh", side_effect=infer),
            patch("main.get_connection", return_value=conn),
        ):
            response = self.client.post("/api/v1/yeu-cau-khuon-mat",
                                        data={"sinh_vien_id": "10"}, files=self._dummy_file())
        self.assertEqual(response.status_code, 401)
        self.assertTrue(conn.rolled_back)
        self.assertFalse(conn.committed)
        self.assertFalse(conn.cursor().executed)

    def test_student_replacement_needs_reason(self):
        conn = _FakeConn(_ScriptedCursor(lambda *_: (10, "SV010", True)))
        self.client.headers["Authorization"] = "Bearer student-token"
        with (
            patch("teacher_auth.requests.get", return_value=_auth_response(10)),
            patch("teacher_auth.get_connection", return_value=_FakeConn(_ScriptedCursor(lambda *_: (10, "SV010")))),
            patch("main.tao_template_tu_anh", return_value=([0.5] * 512, b"qa", 0.96, b"")),
            patch("main._tao_anh_xem_truoc_base64", return_value=None),
            patch("main.get_connection", return_value=conn),
        ):
            resp = self.client.post(
                "/api/v1/yeu-cau-khuon-mat",
                data={"sinh_vien_id": "10", "ghi_chu": "  ab  "},
                files=self._dummy_file(),
            )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("lý do", resp.json()["detail"])
        self.assertTrue(conn.rolled_back)
        self.assertFalse(conn.committed)
        self.assertFalse(any("insert into" in sql for sql, _ in conn.cursor().executed))

    def test_student_own_face_request_succeeds(self):
        self.client.headers["Authorization"] = "Bearer student-token"
        ai_ok = {"face_count": 1, "vector": [0.5] * 512, "confidence": 0.96}
        created_at = datetime(2026, 12, 28, 3, 0, tzinfo=timezone.utc)

        def handler_req(norm, params):
            if "from nguoidunghethong" in norm:
                return (10, "SV010", False)
            if norm.startswith("insert into yeucaudangkykhuonmat"):
                return (55, created_at)
            return None

        req_conn = _FakeConn(_ScriptedCursor(handler_req))
        with patch("teacher_auth.requests.get", return_value=_auth_response(10)), \
             patch("teacher_auth.get_connection", side_effect=lambda: _FakeConn(_ScriptedCursor(lambda *_: (10, "SV010")))), \
             patch("main.ai_core_client.register_face", return_value=ai_ok), \
             patch("main.get_connection", return_value=req_conn):
            resp = self.client.post(
                "/api/v1/yeu-cau-khuon-mat",
                data={"sinh_vien_id": "10", "ghi_chu": "Anh the moi"},
                files=self._dummy_file(),
            )

        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["id"], 55)
        self.assertEqual(body["ma_sv"], "SV010")
        self.assertEqual(body["trang_thai"], "cho_duyet")
        self.assertTrue(req_conn.committed)


class DbConfigTests(unittest.TestCase):
    def test_get_connection_reads_dynamic_env_and_optional_sslmode(self):
        with patch.dict(
            os.environ,
            {
                "DB_HOST": "pooler.supabase.invalid",
                "DB_PORT": "6543",
                "DB_NAME": "postgres",
                "DB_USER": "postgres.proj",
                "DB_PASSWORD": "qa-pw",
                "DB_SSLMODE": "require",
            },
            clear=False,
        ), patch("db.psycopg2.connect") as connect_mock, patch("db.register_vector") as reg_mock:
            db.get_connection()

        kwargs = connect_mock.call_args.kwargs
        self.assertEqual(kwargs["host"], "pooler.supabase.invalid")
        self.assertEqual(kwargs["port"], "6543")
        self.assertEqual(kwargs["sslmode"], "require")
        reg_mock.assert_called_once()
