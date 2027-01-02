import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "FaceID-Client"))
import api_client as api
from read_retry import ReadBackoff, ReadUnavailable, retry_after


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.multiple(api, _access="qa", _expires=float("inf"),
                                         _scan_session="qa", BASE_URL="http://127.0.0.1"))
        self.request = self.enterContext(patch.object(api.requests, "request"))
        self.sleep = self.enterContext(patch.object(api, "sleep"))
        self.busy = Mock(status_code=503, headers={"Retry-After": "2"})

    def test_offline_scope_requires_auth_uuid_and_rejects_identity_change(self):
        self.enterContext(patch.dict(api.os.environ, SUPABASE_URL="https://qa.invalid",
                                     SUPABASE_PUBLISHABLE_KEY="qa"))
        self.enterContext(patch.multiple(api, _owner=None, _refresh=None))
        token = self.enterContext(patch.object(api.requests, "post")).return_value
        token.status_code = 200
        data = dict(access_token="qa", refresh_token="r", expires_in=1)
        token.json.return_value = data
        for user in (None, {"id": "../unsafe"}):
            data["user"] = user
            api.dang_nhap("qa@example.invalid", "qa")
            self.assertIsNone(api.offline_scope())
        data["user"] = {"id": "00000000-0000-4000-8000-000000000001"}
        api.dang_nhap("qa@example.invalid", "qa")
        scope = api.offline_scope()
        self.assertIsNotNone(scope)
        self.request.return_value.status_code = 200
        api.gui_ma_sv(1, "dau_gio", "A")
        self.assertEqual(api.offline_scope(), scope)
        data["user"] = {"id": "00000000-0000-4000-8000-000000000002"}
        with self.assertRaises(api.SessionEnded):
            api.gui_ma_sv(1, "dau_gio", "B")
        self.request.assert_called_once()
        self.assertIsNone(api.offline_scope())
        self.assertIsNone(api.session_key())

    def test_backoff_floor_cap_and_reset(self):
        backoff = ReadBackoff()
        with patch("read_retry.uniform", return_value=10):
            self.assertEqual([backoff.delay_ms(None) for _ in range(5)],
                             [1010, 2010, 4010, 8010, 8010])
            backoff.reset()
            self.assertEqual(backoff.delay_ms(ReadUnavailable(7)), 7010)
        self.assertEqual(retry_after(" 12 "), 12)
        self.assertEqual(retry_after("invalid"), 0)
        self.assertEqual(retry_after("-4"), 0)
        self.assertEqual(retry_after("Wed, 01 Jan 2098 00:00:00 GMT"), 86400)

    def test_get_retries_once_after_hint(self):
        ok = Mock(status_code=200)
        ok.json.return_value = [{"id": 1}]
        self.request.side_effect = [self.busy, ok]
        self.assertEqual(api.lay_danh_sach_lop(), [{"id": 1}])
        self.assertEqual(self.request.call_count, 2)
        delay = self.sleep.call_args.args[0]
        self.assertTrue(2 <= delay <= 3)

    def test_repeated_timeouts_bounded(self):
        self.request.side_effect = requests.Timeout
        with self.assertRaises(ReadUnavailable):
            api.lay_danh_sach_ca(1)
        self.assertEqual(self.request.call_count, 2)
        self.sleep.assert_called_once()

    def test_old_session_cannot_retry_under_new_login(self):
        self.request.return_value = self.busy
        self.sleep.side_effect = lambda delay: setattr(api, "_scan_session", "new")
        with self.assertRaisesRegex(RuntimeError, "thay đổi"):
            api.lay_danh_sach_lop()
        self.request.assert_called_once()

    def test_polls_delegate_to_timers_and_writes_are_never_replayed(self):
        self.request.return_value = self.busy
        for call in (lambda: api.lay_trang_thai_ca(1), lambda: api.devices("qa")):
            with self.assertRaises(ReadUnavailable) as error:
                call()
            self.assertEqual(error.exception.seconds, 2)
        with self.assertRaises(api.RoundOutcomeUnknown):
            api.xac_nhan_dot_diem_danh(1, "dau_gio")
        with self.assertRaises(RuntimeError):
            api.gui_ma_sv(1, "dau_gio", "QA")
        self.assertEqual(self.request.call_count, 4)
        self.sleep.assert_not_called()

    def test_old_denial_does_not_clear_new_login(self):
        def reply(*args, **kwargs):
            api._scan_session = "other"
            api._access = "later"
            return Mock(status_code=403)
        self.request.side_effect = reply
        with self.assertRaises(api.SessionChanged):
            api.lay_danh_sach_lop()
        self.assertEqual(api.session_key(), "other")
        self.assertEqual(api._access, "later")

    def test_task_queued_while_signed_out_cannot_use_next_login(self):
        api._access = None
        queued = api.bind_session(api.gui_ma_sv)
        api._scan_session = "other"
        api._access = "later"
        with self.assertRaises(api.SessionChanged):
            queued(1, "dau_gio", "QA1")
        self.request.assert_not_called()

    def test_batch_cannot_submit_second_row_under_other_account(self):
        def batch():
            api.gui_ma_sv(1, "dau_gio", "QA1")
            api._scan_session = "other"
            api._access = "later"
            api.gui_ma_sv(1, "dau_gio", "QA2")
        self.request.return_value = Mock(status_code=200)
        with self.assertRaises(api.SessionChanged):
            api.bind_session(batch)()
        self.request.assert_called_once()
        self.assertEqual(api.session_key(), "other")
        api.lay_danh_sach_lop()
        self.assertEqual(self.request.call_count, 2)

    def test_revocation_does_not_retry(self):
        self.request.return_value = Mock(status_code=403)
        with self.assertRaises(api.SessionEnded):
            api.lay_danh_sach_lop()
        self.request.assert_called_once()
        self.sleep.assert_not_called()
