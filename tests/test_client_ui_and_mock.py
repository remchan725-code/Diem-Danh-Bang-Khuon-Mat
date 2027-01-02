import os
import sys
import time
import unittest
from pathlib import Path
from threading import Event, get_ident
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "FaceID-Client"))

from PyQt6.QtCore import QTimer
from PyQt6.QtTest import QTest

import main_window as ui
import mock_api_client
import api_client
import camera_worker
import numpy as np


def _wait_until(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        QTest.qWait(10)
    if not predicate():
        raise AssertionError("Timed out waiting for async Qt condition")


class ClientAsyncUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.QApplication.instance() or ui.QApplication([])

    def setUp(self):
        self.window = ui.CuaSoChinh(debug=False)
        self.addCleanup(self.window.close)
        self.window.show()

    def open_exceptions(self):
        from tempfile import TemporaryDirectory
        from cryptography.fernet import Fernet
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=root, LOCAL_FERNET_KEY=Fernet.generate_key().decode()))
        scope = ("session", "a" * 64)
        self.window._offline_scope = scope
        self.enterContext(patch.object(api_client, "offline_scope", return_value=scope))
        store = self.window.lay_offline_store()
        for n in (1, 2):
            store.record_attendance("101", str(n), ma_sv=f"SV{n}")
        def failed(*args):
            raise ValueError("Lượt đã đóng")
        ui.sync_pending_attendance(store, failed)
        start = self.window.man_bat_dau
        start.nut_ngoai_le.click()
        dialog = start._review_dialog
        self.assertEqual(dialog.table.rowCount(), 2)
        dialog.table.selectRow(0)
        return start, dialog, store

    def test_hold_release_and_single_retry_with_reason(self):
        start, dialog, store = self.open_exceptions()
        row = dialog.selected
        code = row["ma_sv"]
        dialog.hold.click()
        self.assertIn("nhập lý do", dialog.message.text())
        dialog.reason.setText("Cần xác minh")
        dialog.hold.click()
        dialog.table.selectRow(0)
        self.assertFalse(dialog.retry.isEnabled())
        dialog.reason.setText("Đã xác minh")
        dialog.hold.click()
        dialog.table.selectRow(0)
        snapshot = dict(ca_hoc_id=101, rows=[dict(id=int(row["sinh_vien_id"]), ma_sv=code,
                        loai_dot="dau_gio", mo_luc="v1", hang_cho=False, lich_su=False)])
        with patch.object(api_client, "doi_soat_ngoai_tuyen", return_value=snapshot), \
             patch.object(api_client, "gui_ma_sv", return_value={"da_co_trong_hang_cho": False}) as send:
            dialog.check.click()
            _wait_until(lambda: not start.co_tac_vu_dang_chay())
            send.assert_not_called()
            dialog.table.selectRow(0)
            dialog.reason.setText("Đã kiểm tra lượt")
            dialog.retry.click()
            _wait_until(lambda: not start.co_tac_vu_dang_chay())
            send.assert_called_once_with(101, "dau_gio", code, mo_luc="v1")
        self.assertEqual(store.cache_summary()["pending"], 1)
        events = store.sync_history(row["request_id"])
        self.assertEqual([e["action"] for e in events],
                         ["Gửi lại", "Yêu cầu gửi lại", "Kiểm tra", "Bỏ tạm giữ", "Tạm giữ", "Lỗi"])
        self.assertEqual(events[0]["reason"], "Đã kiểm tra lượt")
        dialog.filters.setCurrentIndex(2)
        dialog.table.selectRow(0)
        self.assertIn("Đã kiểm tra lượt", dialog.history.toPlainText())
        self.assertFalse(dialog.retry.isEnabled())
        dialog.reject()

    def test_exception_logout_drops_delayed_result(self):
        start, dialog, store = self.open_exceptions()
        ready, release = Event(), Event()
        def delayed(*args):
            ready.set()
            release.wait(3)
            return "late", True
        with patch.object(ui, "reconcile", side_effect=delayed):
            dialog.reason.setText("Đã kiểm tra lớp")
            dialog.retry.click()
            try:
                _wait_until(ready.is_set)
                self.window._xoa_phien()
                self.assertIsNone(start._review_dialog)
            finally:
                release.set()
                _wait_until(lambda: not start.co_tac_vu_dang_chay())
        self.assertEqual(store.cache_summary()["pending"], 2)
        self.assertEqual(len(store.sync_history()), 3)
        self.assertEqual(store.sync_history()[0]["action"], "Yêu cầu gửi lại")
        self.assertEqual(sum(row["held"] for row in store.get_pending_attendance()), 1)

    def test_recovery_requires_confirmation_and_rechecks_without_upload(self):
        from tempfile import TemporaryDirectory
        from cryptography.fernet import Fernet
        from local_attendance_core import CachedSession, LocalAttendanceStore, offline_root

        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=root, LOCAL_FERNET_KEY=Fernet.generate_key().decode()))
        old = LocalAttendanceStore(offline_root() / "attendance.sqlite3")
        old.replace_session_cache([CachedSession("101", "1", "2027-01-02", "08:00")])
        old.record_attendance_by_code("101", "SV1")
        scope = ("session", "a" * 64)
        self.window._offline_scope = scope
        self.enterContext(patch.object(api_client, "offline_scope", return_value=scope))
        info = self.enterContext(patch.object(ui.QMessageBox, "information"))
        send = self.enterContext(patch.object(api_client, "gui_ma_sv"))
        read = self.enterContext(patch.object(api_client, "doi_soat_ngoai_tuyen"))
        read.return_value = dict(ca_hoc_id=101, lop_id=1, ngay="2027-01-02", gio_bat_dau="08:00:00",
                                 rows=[dict(id=12, ma_sv="SV1", loai_dot="dau_gio", hang_cho=False,
                                            lich_su=False, mo_luc="2027-01-02T08:00:00+07:00")])
        start = self.window.man_bat_dau
        start.combo_ca.addItem("Ca 101", 101)
        store = self.window.lay_offline_store()
        for accept in (False, True):
            timer = QTimer(self.window)
            def respond():
                if start._review_dialog:
                    timer.stop()
                    if accept:
                        start._review_dialog.accept()
                    else:
                        start._review_dialog.reject()
            timer.timeout.connect(respond)
            timer.start(10)
            start.nut_doi_soat.click()
            _wait_until(lambda: not start.co_tac_vu_dang_chay())
            self.assertEqual(store.cache_summary()["pending"], int(accept))
        self.assertEqual(read.call_count, 3)
        info.assert_called_once()
        send.assert_not_called()

    def test_offline_accounts_isolate_cache_queue_and_late_sync(self):
        from tempfile import TemporaryDirectory
        from cryptography.fernet import Fernet
        from local_attendance_core import CachedSession, CachedStudent, LocalAttendanceStore, MODEL_VERSION

        root = Path(self.enterContext(TemporaryDirectory()))
        key = Fernet.generate_key().decode()
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(root), LOCAL_FERNET_KEY=key,
                                     SUPABASE_URL="https://one.invalid", SUPABASE_PUBLISHABLE_KEY="qa"))
        token = self.enterContext(patch.object(api_client.requests, "post")).return_value
        token.status_code = 200
        self.enterContext(patch.object(self.window, "_start_monitor"))
        self.enterContext(patch.object(ui.QMessageBox, "information"))
        self.addCleanup(api_client.dang_xuat)
        window = self.window
        start = window.man_bat_dau
        self.assertFalse(window.vai_tro.nut_offline.isVisible())

        def login(number):
            token.json.return_value = dict(access_token=f"token{number}", refresh_token="qa",
                                           expires_in=3600, user={"id": f"00000000-0000-4000-8000-{number:012}"})
            api_client.dang_nhap("shared@example.invalid", "qa")
            window.vao_lop([])
            return window.lay_offline_store()

        def seed(store, code):
            store.replace_session_cache([CachedSession("101", "1", "2027-01-02", "08:00")])
            store.replace_student_cache([CachedStudent("1", code, code, np.ones(512), MODEL_VERSION)])
            store.record_attendance_by_code("101", code)

        legacy = root / "DiemDanhBangKhuonMat" / "attendance.sqlite3"
        seed(LocalAttendanceStore(legacy, key), "UNOWNED")
        original = legacy.read_bytes()
        a = login(1)
        self.assertEqual(a.get_pending_attendance(), [])
        seed(a, "A")
        a.record_attendance_by_code("101", "A2")
        started, resume = Event(), Event()
        request = self.enterContext(patch.object(api_client.requests, "request"))
        request.return_value.status_code = 200

        def delayed(*args, **kwargs):
            started.set()
            resume.wait(3)
            return request.return_value

        request.side_effect = delayed
        start.dong_bo_offline()
        try:
            _wait_until(started.is_set)
            window._xoa_phien()
            with self.assertRaises(RuntimeError):
                window.lay_offline_store()
            b = login(2)
            self.assertNotEqual(a.database_path, b.database_path)
            self.assertEqual(b.cache_summary(), dict(students=0, sessions=0, pending=0))
            seed(b, "B")
        finally:
            resume.set()
            _wait_until(lambda: not start.co_tac_vu_dang_chay())
        self.assertEqual(request.call_count, 1)
        self.assertEqual(request.call_args.kwargs["headers"]["Authorization"], "Bearer token1")
        request.side_effect = None
        start.dong_bo_offline()
        _wait_until(lambda: not start.co_tac_vu_dang_chay())
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args.kwargs["json"]["ma_sv"], "B")
        self.assertEqual(b.cache_summary()["pending"], 0)
        b.clear_biometric_cache()
        restored = login(1)
        self.assertEqual(restored.database_path, a.database_path)
        self.assertEqual(restored.cache_summary(), dict(students=1, sessions=1, pending=2))
        self.assertEqual(restored.get_cached_students()[0].ma_sv, "A")
        os.environ["SUPABASE_URL"] = "https://two.invalid"
        self.assertEqual(login(1).get_pending_attendance(), [])
        self.assertEqual(legacy.read_bytes(), original)

    def test_dang_nhap_runs_off_main_thread_and_switches_screen(self):
        gate, tick = Event(), Event()
        threads = []

        def fake_login(email, password):
            threads.append(get_ident())
            gate.wait(2)

        def fake_classes():
            threads.append(get_ident())
            return [{"id": 1, "ten_lop": "CNTT 01"}]

        def fake_sessions(lop_id):
            return [{"id": 10, "ngay": "2026-12-27", "gio_bat_dau": "08:00:00"}]

        self.window.vai_tro.hien(1)
        self.window.vai_tro.email.setText("gv@example.invalid")
        self.window.vai_tro.password.setText("secret-password")

        with patch.object(ui.api_client, "dang_nhap", side_effect=fake_login, create=True), \
             patch.object(ui.api_client, "lay_danh_sach_lop", side_effect=fake_classes, create=True), \
             patch.object(ui.api_client, "lay_danh_sach_ca", side_effect=fake_sessions, create=True):
            QTimer.singleShot(0, tick.set)
            self.window.vai_tro.dang_nhap()
            QTest.qWait(40)
            try:
                self.assertTrue(tick.is_set())
                self.assertEqual(self.window.vai_tro.password.text(), "")
                self.assertFalse(self.window.vai_tro.submit.isEnabled())
            finally:
                gate.set()
                _wait_until(lambda: not self.window._co_tac_vu_dang_chay())

        self.assertEqual(len(threads), 2)
        self.assertTrue(all(tid != get_ident() for tid in threads))
        self.assertIs(self.window.stack.currentWidget(), self.window.man_bat_dau)
        self.assertEqual(self.window.man_bat_dau.combo_lop.count(), 1)
        self.assertEqual(self.window.man_bat_dau.combo_ca.count(), 1)

    def test_dang_nhap_rolls_back_session_when_loading_classes_fails(self):
        self.window.vai_tro.hien(1)
        self.window.vai_tro.email.setText("gv@example.invalid")
        self.window.vai_tro.password.setText("secret-password")

        with patch.object(ui.api_client, "dang_nhap", return_value=None, create=True), \
             patch.object(ui.api_client, "dang_xuat", create=True) as logout, \
             patch.object(
                 ui.api_client,
                 "lay_danh_sach_lop",
                 side_effect=RuntimeError("Kiểm tra vai trò và phân công lớp"),
                 create=True,
             ):
            self.window.vai_tro.dang_nhap()
            _wait_until(lambda: not self.window._co_tac_vu_dang_chay())

        logout.assert_called_once()
        self.assertIs(self.window.stack.currentWidget(), self.window.vai_tro)
        self.assertIn("phân công lớp", self.window.vai_tro.error.text())
        self.assertTrue(self.window.vai_tro.submit.isEnabled())

    def test_session_reply_cannot_refresh_expired_deadline_before_timer_tick(self):
        release, entered = Event(), Event()

        def delayed(*args):
            entered.set()
            release.wait(2)
            return dict(sessions=[dict(id="old", current=True, recent=True, platform="Windows",
                                       seen="2027-01-01T12:00:00+00:00")], events=[])

        with patch.multiple(api_client, _access="qa", _refresh="r", _expires=float("inf")), \
             patch.object(api_client, "devices", side_effect=delayed), patch.object(ui, "monotonic") as now:
            now.return_value = 100
            self.window._start_monitor()
            _wait_until(entered.is_set)
            now.return_value = 159.99
            self.window._tick_session()
            self.assertTrue(self.window._monitor.isActive())
            now.return_value = 160
            release.set()
            _wait_until(lambda: self.window._device_worker is None)
            self.assertIsNone(api_client.session_key())
            self.assertFalse(self.window._deadline.isActive())
            self.assertEqual(self.window.phien.devices.count(), 0)
            self.assertIn("60 giây", self.window.vai_tro.error.text())

    def test_unverified_session_list_never_extends_deadline(self):
        with patch.multiple(api_client, _access="qa", _expires=float("inf")), \
             patch.object(api_client, "devices", return_value=dict(sessions=[], events=[])), \
             patch.object(ui, "monotonic") as now:
            now.return_value = 100
            self.window._start_monitor()
            _wait_until(lambda: self.window._device_worker is None)
            now.return_value = 155
            self.window._tick_session()
            _wait_until(lambda: self.window._device_worker is None)
            self.assertEqual(self.window._last_verified, 100)
            self.assertTrue(self.window._session_retry.isActive())
            self.window.het_phien("QA")
            self.assertFalse(self.window._session_retry.isActive())

    def test_late_class_and_export_results_do_not_reach_other_account(self):
        release = Event()
        screen = self.window.man_bat_dau

        def delayed(*args):
            release.wait(2)
            return [{"id": 1, "ten_lop": "Old"}]

        with patch.object(api_client, "lay_danh_sach_lop", side_effect=delayed), \
             patch.object(api_client, "chuyen_can", side_effect=delayed), \
             patch.object(ui.QFileDialog, "getSaveFileName", return_value=("", "")) as save:
            screen.combo_lop.blockSignals(True)
            screen.combo_lop.addItem("Old", 1)
            screen.combo_lop.blockSignals(False)
            screen.xuat_chuyen_can()
            screen.tai_danh_sach_lop()
            self.window.het_phien("QA")
            screen.combo_lop.blockSignals(True)
            screen.combo_lop.addItem("New", 2)
            screen.combo_lop.blockSignals(False)
            release.set()
            _wait_until(lambda: not screen.co_tac_vu_dang_chay())
            save.assert_not_called()
            self.assertEqual(screen.combo_lop.currentData(), 2)

    def test_session_check_recovery_and_prolonged_outage(self):
        item = dict(id="fake1234", platform="Windows", current=True, recent=True,
                    seen="2027-01-01T12:00:00+00:00")
        ok = dict(sessions=[item], events=[])
        with patch.multiple(api_client, _access="qa", _refresh="r", _expires=float("inf")), \
             patch.object(api_client, "devices", side_effect=[TimeoutError(), ok, TimeoutError()]), \
             patch.object(ui, "monotonic") as clock:
            clock.return_value = 100
            self.window._start_monitor()
            _wait_until(lambda: self.window._device_worker is None)
            self.assertIsNotNone(api_client._access)
            clock.return_value = 115
            self.window._tick_session()
            _wait_until(lambda: self.window._device_worker is None)
            self.assertEqual(self.window.phien.devices.count(), 1)
            self.assertFalse(self.window.phien.revoke.isEnabled())
            clock.return_value = 160
            self.window._tick_session()
            _wait_until(lambda: self.window._device_worker is None)
            self.assertTrue(self.window._monitor.isActive())
            clock.return_value = 175
            self.window._tick_session()
            self.assertFalse(self.window._monitor.isActive())
            self.assertIsNone(api_client._access)
            self.assertIsNone(api_client._refresh)
            self.assertEqual(self.window.phien.devices.count(), 0)
            self.assertIn("60 giây", self.window.vai_tro.error.text())

    def test_doi_lop_ignores_stale_response(self):
        gate_class1 = Event()
        start_screen = self.window.man_bat_dau
        start_screen.combo_lop.blockSignals(True)
        start_screen.combo_lop.addItem("Lớp 1", 1)
        start_screen.combo_lop.addItem("Lớp 2", 2)
        start_screen.combo_lop.blockSignals(False)

        def fake_sessions(lop_id):
            if lop_id == 1:
                gate_class1.wait(2)
                return [{"id": 101, "ngay": "2026-12-27", "gio_bat_dau": "07:30:00"}]
            return [{"id": 202, "ngay": "2026-12-27", "gio_bat_dau": "13:30:00"}]

        with patch.object(ui.api_client, "lay_danh_sach_ca", side_effect=fake_sessions, create=True):
            start_screen.combo_lop.setCurrentIndex(0)
            start_screen.doi_lop()
            QTest.qWait(20)
            start_screen.combo_lop.setCurrentIndex(1)
            _wait_until(lambda: start_screen.combo_ca.count() == 1)
            gate_class1.set()
            _wait_until(lambda: not start_screen.co_tac_vu_dang_chay())

        self.assertEqual(start_screen.combo_ca.count(), 1)
        self.assertEqual(start_screen.combo_ca.itemData(0), 202)

    def test_late_snapshot_ignored_after_switch_and_logout(self):
        mock_api_client.reset_demo_state()
        mock_api_client.mo_dot_diem_danh(101, "dau_gio")
        mock_api_client.mo_dot_diem_danh(102, "cuoi_gio")
        entered, release = Event(), Event()
        live = self.window.man_diem_danh

        def delayed(ca_id):
            status = mock_api_client.lay_trang_thai_ca(ca_id)
            if ca_id == 101:
                entered.set()
                release.wait(3)
            return status

        with patch.object(ui.api_client, "lay_trang_thai_ca", side_effect=delayed), \
             patch.object(ui.api_client, "dang_xuat"):
            self.window.chuyen_man_hinh("diem_danh_live", 101, None)
            _wait_until(entered.is_set)
            self.window.chuyen_man_hinh("diem_danh_live", 102, None)
            self.assertFalse(live.nut_gui_ma.isEnabled())
            release.set()
            _wait_until(live.nut_gui_ma.isEnabled)
            self.assertEqual(live._status["ca_hoc_id"], 102)
            self.assertEqual(live.loai_dot, "cuoi_gio")
            entered.clear()
            release.clear()
            self.window.chuyen_man_hinh("diem_danh_live", 101, None)
            _wait_until(entered.is_set)
            live.ma_sv.setText("QA1")
            live.nut_dang_xuat.click()
            release.set()
            _wait_until(lambda: live._status_worker is None)
            self.assertIsNone(live.ca_hoc_id)
            self.assertIsNone(live._status)
            self.assertIsNone(live._scan_round)
            self.assertFalse(live.ma_sv.text())
            self.assertFalse(live._timer.isActive())
            self.assertIs(self.window.stack.currentWidget(), self.window.vai_tro)

    def test_two_live_screens_follow_shared_queue_automatically(self):
        mock_api_client.reset_demo_state()
        second = ui.CuaSoChinh(debug=False)
        self.addCleanup(second.close)
        with patch.object(ui, "api_client", mock_api_client):
            a, b = self.window.man_diem_danh, second.man_diem_danh
            for screen in (a, b):
                self.assertEqual(screen._timer.interval(), 3000)
                screen._timer.setInterval(100)
                screen.vao_man_hinh(101, None)
            _wait_until(lambda: a.nut_mo_dot.isEnabled() and b.nut_mo_dot.isEnabled())
            a.nut_mo_dot.click()
            _wait_until(b.nut_gui_ma.isEnabled)
            b.ma_sv.setText("B21DCCN001")
            b.nut_gui_ma.click()
            _wait_until(lambda: "1 chờ xác nhận" in a.nhan_trang_thai.text())
            a.nut_xac_nhan.click()
            _wait_until(lambda: "Đầu giờ đã đóng" in b.nhan_trang_thai.text())
            self.assertFalse(b.nut_gui_ma.isEnabled())
            for window in (self.window, second):
                window.close()
                _wait_until(lambda: not window._co_tac_vu_dang_chay())

    def test_stale_data_and_reopened_round_after_lost_confirmation(self):
        mock_api_client.reset_demo_state()
        with patch.object(ui, "api_client", mock_api_client):
            mock_api_client.mo_dot_diem_danh(101, "dau_gio")
            self.window.chuyen_man_hinh("diem_danh_live", 101, None)
            live = self.window.man_diem_danh
            _wait_until(live.nut_xac_nhan.isEnabled)
            old = live._scan_round
            self.assertEqual(live._stale.interval(), 6000)
            live._stale.timeout.emit()
            self.assertIn("Dữ liệu có thể đã cũ", live.nhan_ket_noi.text())
            self.assertFalse(live.nut_xac_nhan.isEnabled())
            live.dong_bo_ca()
            _wait_until(live.nut_xac_nhan.isEnabled)
            confirm = mock_api_client.xac_nhan_dot_diem_danh

            def reopen(*args):
                confirm(*args)
                mock_api_client.mo_dot_diem_danh(101, "dau_gio")
                raise api_client.RoundOutcomeUnknown()

            with patch.object(mock_api_client, "xac_nhan_dot_diem_danh", side_effect=reopen) as send:
                live.nut_xac_nhan.click()
                _wait_until(live.nut_xac_nhan.isEnabled)
                send.assert_called_once_with(101, *old)
            self.assertNotEqual(live._scan_round, old)
            self.assertIn("Chưa xác nhận được", live.nhan_ket_qua.text())
            self.assertIn("đang mở", live.nhan_ket_qua.text())

    def test_retry_hint_blocks_poll_ticks_and_is_cancelled_on_round_exit(self):
        mock_api_client.reset_demo_state()
        with patch.object(ui, "api_client", mock_api_client):
            live = self.window.man_diem_danh
            with patch.object(mock_api_client, "lay_trang_thai_ca",
                              side_effect=api_client.ReadUnavailable(7)) as read:
                self.window.chuyen_man_hinh("diem_danh_live", 101, None)
                _wait_until(live._read_retry.isActive)
                self.assertGreaterEqual(live._read_retry.interval(), 7000)
                live._timer.timeout.emit()
                live.dong_bo_ca()
                self.assertIsNone(live._status_worker)
                read.assert_called_once_with(101)
                live.roi_ca()
                self.assertFalse(live._read_retry.isActive())
                self.assertEqual(live._read_backoff.failures, 0)
            live.vao_man_hinh(102, None)
            _wait_until(live.nut_mo_dot.isEnabled)
            self.assertEqual(live._status["ca_hoc_id"], 102)

    def test_remote_round_changes_and_reconnect(self):
        mock_api_client.reset_demo_state()
        with patch.object(ui, "api_client", mock_api_client):
            self.window.chuyen_man_hinh("diem_danh_live", 101, None)
            live = self.window.man_diem_danh
            self.assertFalse(live.nut_gui_ma.isEnabled())
            _wait_until(live.nut_mo_dot.isEnabled)
            self.assertTrue(live._timer.isActive())
            mock_api_client.mo_dot_diem_danh(101, "dau_gio")
            mock_api_client.gui_ma_sv(101, "dau_gio", "B21DCCN001")
            live._timer.timeout.emit()
            _wait_until(live.nut_gui_ma.isEnabled)
            self.assertIn("1 chờ xác nhận", live.nhan_trang_thai.text())
            self.assertFalse(live.nut_mo_dot.isEnabled())
            with patch.object(mock_api_client, "lay_trang_thai_ca", side_effect=TimeoutError):
                live.dong_bo_ca()
                _wait_until(lambda: live._status_worker is None)
                self.assertFalse(live.nut_gui_ma.isEnabled())
                self.assertFalse(live.nut_xac_nhan.isEnabled())
            live.dong_bo_ca()
            _wait_until(live.nut_xac_nhan.isEnabled)
            mock_api_client.xac_nhan_dot_diem_danh(101, "dau_gio")
            mock_api_client.mo_dot_diem_danh(101, "cuoi_gio")
            live.dong_bo_ca()
            _wait_until(live.nut_mo_dot.isEnabled)
            self.assertFalse(live.nut_gui_ma.isEnabled())
            live.combo_dot.setCurrentIndex(1)
            self.assertTrue(live.nut_gui_ma.isEnabled())
            mock_api_client.xac_nhan_dot_diem_danh(101, "cuoi_gio")
            live.dong_bo_ca()
            _wait_until(lambda: "đã chốt" in live.nhan_trang_thai.text())
            self.assertFalse(live.nut_gui_ma.isEnabled())
            self.assertFalse(live.nut_mo_dot.isEnabled())
            self.window.close()
            self.assertFalse(live._timer.isActive())

    @patch.object(ui.api_client, "lay_trang_thai_ca", mock_api_client.lay_trang_thai_ca)
    def test_live_actions_run_off_main_thread_and_defer_close(self):
        mock_api_client.reset_demo_state()
        self.window.chuyen_man_hinh("diem_danh_live", 7, None)
        live = self.window.man_diem_danh
        _wait_until(live.nut_mo_dot.isEnabled)
        gate = Event()
        threads = []

        def fake_open(ca_id, loai, mo_luc):
            threads.append(get_ident())
            mock_api_client.mo_dot_diem_danh(ca_id, loai, mo_luc=mo_luc)
            return {"ca_hoc_id": ca_id, "loai": loai, "trang_thai": "mo"}

        def fake_queue(ca_id, loai):
            threads.append(get_ident())
            return [{"ma_sv": "SV01", "ho_ten": "An", "trang_thai": "cho_xac_nhan"}]

        def fake_confirm(ca_id, loai, opened):
            threads.append(get_ident())
            gate.wait(2)
            return {"ca_hoc_id": ca_id, "loai": loai, "xac_nhan": 1, "trang_thai": "dong"}

        with patch.object(ui.api_client, "mo_dot_diem_danh", side_effect=fake_open, create=True), \
             patch.object(ui.api_client, "lay_hang_cho_diem_danh", side_effect=fake_queue, create=True), \
             patch.object(ui.api_client, "xac_nhan_dot_diem_danh", side_effect=fake_confirm, create=True), \
             patch.object(ui.QMessageBox, "information") as info:
            live.mo_dot()
            _wait_until(live.nut_xac_nhan.isEnabled)
            self.assertIn("Đã mở lượt", live.nhan_ket_qua.text())

            live.xem_hang_cho()
            _wait_until(live.nut_xac_nhan.isEnabled)
            info.assert_called_once()
            self.assertIn("SV01", info.call_args[0][2])

            live.xac_nhan_dot()
            QTest.qWait(20)
            self.window.close()
            self.assertTrue(self.window.isVisible())
            gate.set()
            _wait_until(lambda: not self.window._co_tac_vu_dang_chay())

        self.assertEqual(len(threads), 3)
        self.assertTrue(all(tid != get_ident() for tid in threads))
        self.assertFalse(self.window.isVisible())

    def test_tong_ket_loads_async_and_enables_csv_when_finalized(self):
        threads = []

        def fake_summary(ca_id):
            threads.append(get_ident())
            return {
                "ca_hoc_id": ca_id,
                "da_chot": True,
                "so_luong": 2,
                "danh_sach": [
                    {"ma_sv": "SV1", "ho_ten": "An", "dau_gio": True, "cuoi_gio": True, "trang_thai": "co_mat"},
                    {"ma_sv": "SV2", "ho_ten": "Binh", "dau_gio": True, "cuoi_gio": False, "trang_thai": "vang"},
                ],
            }

        with patch.object(ui.api_client, "lay_ket_qua_diem_danh", side_effect=fake_summary, create=True):
            self.window.chuyen_man_hinh("tong_ket", 15)
            _wait_until(lambda: not self.window.man_tong_ket.co_tac_vu_dang_chay())

        self.assertEqual(len(threads), 1)
        self.assertNotEqual(threads[0], get_ident())
        tk = self.window.man_tong_ket
        self.assertTrue(tk.xuat.isEnabled())
        self.assertEqual(tk.bang.rowCount(), 2)
        self.assertIn("Có mặt 1 | Vắng 1", tk.nhan_tieu_de.text())
        self.assertEqual(tk.bang.item(0, 4).text(), "Có mặt")
        self.assertEqual(tk.bang.item(1, 4).text(), "Vắng")


class ScanFeedbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.QApplication.instance() or ui.QApplication([])

    def test_revoked_camera_stops_before_next_synthetic_frame(self):
        window = ui.CuaSoChinh(debug=False)
        self.addCleanup(window.close)
        mock_api_client.reset_demo_state()
        mock_api_client.mo_dot_diem_danh(101, "dau_gio")
        with patch.object(ui.api_client, "lay_trang_thai_ca", mock_api_client.lay_trang_thai_ca), \
             patch.object(camera_worker.CameraWorker, "start"), \
             patch.multiple(api_client, _access="qa", _refresh="r", _expires=float("inf"),
                            BASE_URL="http://127.0.0.1:8000"), \
             patch("api_client.requests.request") as send:
            send.return_value.status_code = 403
            window.chuyen_man_hinh("diem_danh_live", 101, 0)
            live = window.man_diem_danh
            _wait_until(live.nut_xac_nhan.isEnabled)
            worker = live.worker
            worker._lan_gui = float("-inf")
            worker.khoang_cach_giay = 0
            frame = np.zeros((24, 24, 3), np.uint8)
            worker._xu_ly_frame(frame)
            worker._xu_ly_frame(frame)
            send.assert_called_once()
            self.assertIsNone(api_client._access)
            self.assertIsNone(api_client._refresh)
            self.assertIsNone(live.worker)
            self.assertFalse(live._timer.isActive())
            self.assertIs(window.stack.currentWidget(), window.vai_tro)
            self.assertIn("không còn quyền", window.vai_tro.error.text())

    def test_camera_discards_late_results_and_pauses_on_close(self):
        frame = np.zeros((24, 24, 3), np.uint8)
        worker = camera_worker.CameraWorker(7, None, khoang_cach_giay=0)
        worker._lan_gui = float("-inf")
        results, preview = [], []
        worker.ket_qua_diem_danh.connect(results.append)
        worker.khung_hinh_moi.connect(preview.append)
        def old(*args):
            worker.dat_luot(None)
            return {"ket_qua": ["old"]}
        worker.dat_luot(old)
        worker._xu_ly_frame(frame)
        worker._xu_ly_frame(frame)
        worker.dat_luot(lambda *_: {"ket_qua": ["new"]})
        worker._xu_ly_frame(frame)
        self.assertEqual(len(preview), 3)
        self.assertEqual(results, [{"ket_qua": ["new"]}])

    def test_busy_preview_and_recovery_with_new_frame(self):
        live = ui.ManHinhDiemDanhLive(lambda *args: None)
        self.addCleanup(live.deleteLater)
        worker = camera_worker.CameraWorker(7, api_client.goi_diem_danh)
        live.worker = worker
        worker._lan_gui = float("-inf")
        previews, errors = [], []
        worker.khung_hinh_moi.connect(previews.append)
        worker.loi.connect(errors.append)
        worker.ket_qua_diem_danh.connect(live.cap_nhat_ket_qua)
        live.cac_khuon_mat_hien_tai = [{"ho_ten": "QA"}]
        with patch.multiple(api_client, _access="qa", _expires=float("inf"),
                            BASE_URL="http://127.0.0.1:8000"), \
             patch("api_client.requests.request") as request, \
             patch("camera_worker.random.uniform", return_value=.25), \
             patch("camera_worker.time.monotonic") as clock:
            def frame(at, value):
                clock.return_value = at
                worker._xu_ly_frame(np.full((24, 24, 3), value, np.uint8))

            response = request.return_value
            response.status_code = 503
            response.headers = {"Retry-After": "1"}
            frame(0, 0)
            self.assertIn("Máy chủ đang bận", live.nhan_ket_qua.text())
            self.assertEqual(live.cac_khuon_mat_hien_tai, [])
            frame(2, 10)
            self.assertEqual(request.call_count, 1)
            frame(2.25, 20)
            self.assertIn("4 giây", live.nhan_ket_qua.text())
            frame(6.4, 30)
            self.assertEqual(request.call_count, 2)
            response.status_code = 200
            response.json.return_value = {"ket_qua": [{"nhan_dien": True, "ho_ten": "QA"}]}
            frame(6.5, 40)
            self.assertIn("Chờ giảng viên", live.nhan_ket_qua.text())
            self.assertEqual(len(previews), 5)
            import base64
            self.assertEqual(base64.b64decode(request.call_args.kwargs["json"]["frame_base64"]),
                             previews[-1])
            response.status_code = 503
            frame(8.5, 50)
            self.assertIn("2 giây", live.nhan_ket_qua.text())
            worker.dung_lai()
            frame(100, 60)
            self.assertEqual(request.call_count, 4)
            self.assertEqual(errors, [])

    def test_retry_hint_only_for_busy_scans(self):
        with patch.multiple(api_client, _access="qa", _expires=float("inf"),
                            BASE_URL="http://127.0.0.1:8000"), \
             patch("api_client.requests.request") as request:
            response = request.return_value
            response.status_code = 503
            response.headers = {"Retry-After": "7"}
            with self.assertRaises(api_client.ScanBusy) as busy:
                api_client.goi_diem_danh(1, "AAAA")
            self.assertEqual(busy.exception.seconds, 7)
            with self.assertRaisesRegex(RuntimeError, "không khả dụng"):
                api_client.lay_danh_sach_lop()
            for headers in ({}, {"Retry-After": "xyz"}):
                response.headers = headers
                with self.assertRaisesRegex(RuntimeError, "không khả dụng"):
                    api_client.goi_diem_danh(1, "AAAA")

    def test_phan_loai_phan_hoi_quet_three_states(self):
        loai_ok, msg_ok = ui.phan_loai_phan_hoi_quet(
            {"ket_qua": [{"nhan_dien": True, "ho_ten": "Nguyễn Hồng Nam", "ket_qua": "cho_giang_vien_xac_nhan", "khoang_cach": 0.12}]}
        )
        self.assertEqual(loai_ok, "thanh_cong")
        self.assertIn("Chờ giảng viên xác nhận", msg_ok)
        self.assertIn("Nguyễn Hồng Nam", msg_ok)

        loai_reject, msg_reject = ui.phan_loai_phan_hoi_quet(
            {"ket_qua": [{"nhan_dien": False, "ket_qua": "khong_du_giong", "khoang_cach": 0.88}]}
        )
        self.assertEqual(loai_reject, "tu_choi")
        self.assertIn("Không xác nhận được", msg_reject)

        loai_blur, msg_blur = ui.phan_loai_phan_hoi_quet({"ket_qua": []})
        self.assertEqual(loai_blur, "anh_loi")
        self.assertIn("đủ sáng", msg_blur)

        loai_blur2, msg_blur2 = ui.phan_loai_phan_hoi_quet(
            {"ket_qua": [{"nhan_dien": False, "ket_qua": "anh_mo"}]}
        )
        self.assertEqual(loai_blur2, "anh_loi")
        self.assertIn("Ảnh bị lỗi, mờ", msg_blur2)

        loai_err_img, msg_err_img = ui.phan_loai_phan_hoi_quet(None, loi="Ảnh không hợp lệ: mờ")
        self.assertEqual(loai_err_img, "anh_loi")
        self.assertIn("Ảnh bị lỗi, mờ", msg_err_img)

        loai_sys, msg_sys = ui.phan_loai_phan_hoi_quet(None, loi="Mất kết nối máy chủ")
        self.assertEqual(loai_sys, "loi_he_thong")
        self.assertIn("Lỗi:", msg_sys)

    def test_live_screen_updates_label_and_color_for_three_states(self):
        live = ui.ManHinhDiemDanhLive(lambda *args: None)
        self.addCleanup(live.deleteLater)

        live.cap_nhat_ket_qua(
            {"ket_qua": [{"nhan_dien": True, "ho_ten": "An", "ket_qua": "da_vao_hang_cho"}]}
        )
        self.assertIn("Chờ giảng viên xác nhận", live.nhan_ket_qua.text())
        self.assertIn(ui.MAU_PHAN_HOI["thanh_cong"], live.nhan_ket_qua.styleSheet())

        live.cap_nhat_ket_qua({"ket_qua": [{"nhan_dien": False, "ket_qua": "khong_du_giong"}]})
        self.assertIn("Không xác nhận được", live.nhan_ket_qua.text())
        self.assertIn(ui.MAU_PHAN_HOI["tu_choi"], live.nhan_ket_qua.styleSheet())

        live.cap_nhat_ket_qua({"ket_qua": []})
        self.assertIn("Không phát hiện khuôn mặt rõ ràng", live.nhan_ket_qua.text())
        self.assertIn(ui.MAU_PHAN_HOI["anh_loi"], live.nhan_ket_qua.styleSheet())

        loai_off, msg_off = ui.phan_loai_phan_hoi_quet(
            {"ket_qua": [{"nhan_dien": True, "ho_ten": "Nam", "ket_qua": "thanh_cong", "khoang_cach": 0.15}]}
        )
        self.assertEqual(loai_off, "thanh_cong")
        self.assertIn("Ngoại tuyến (SQLite)", msg_off)
        self.assertIn("chờ đồng bộ", msg_off)

    def test_offline_camera_keeps_round_and_never_calls_server(self):
        from unittest.mock import Mock
        store = Mock()
        store.cache_summary.return_value = {"students": 1}
        live = ui.ManHinhDiemDanhLive(Mock())
        self.addCleanup(live.close)
        with patch.object(ui, "LocalAttendanceCore") as core, patch.object(ui, "CameraWorker") as camera, \
             patch.object(ui.api_client, "lay_trang_thai_ca") as status, \
             patch.object(ui.api_client, "goi_diem_danh") as online:
            live.vao_man_hinh("101", 0, offline=True, offline_store=store)
            self.assertFalse(live._timer.isActive())
            first = camera.return_value.dat_luot.call_args.args[0]
            live.combo_dot.setCurrentIndex(live.combo_dot.findData("cuoi_gio"))
            last = camera.return_value.dat_luot.call_args.args[0]
            first("101", "a")
            last("101", "b")
            self.assertEqual([c.kwargs["loai_dot"] for c in core.return_value.process_frame_base64.call_args_list],
                             ["dau_gio", "cuoi_gio"])
            live.roi_ca()
            self.assertIsNone(live._offline_core)
            status.assert_not_called()
            online.assert_not_called()

    def test_offline_sync_stops_on_revocation_without_marking_pending_rows(self):
        from unittest.mock import Mock
        store = Mock()
        store.get_pending_attendance.return_value = [
            dict(ca_hoc_id=101, loai_dot="dau_gio", ma_sv=code, request_id=code)
            for code in ("SV1", "SV2")]
        send = Mock(side_effect=api_client.SessionEnded(403))
        with self.assertRaises(api_client.SessionEnded):
            ui.sync_pending_attendance(store, send, stop_on=(api_client.SessionEnded,))
        send.assert_called_once_with(101, "dau_gio", "SV1")
        store.mark_attendance_synced.assert_not_called()

    @patch.object(ui, "USE_MOCK", True)
    def test_offline_ui_cache_record_sync_and_clear_workflow(self):
        import tempfile
        from cryptography.fernet import Fernet
        from local_attendance_core import LocalAttendanceStore

        mock_api_client.reset_demo_state()
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        store = LocalAttendanceStore(
            Path(temp_dir.name) / "offline_ui.sqlite3",
            Fernet.generate_key(),
        )
        window = ui.CuaSoChinh(debug=False)
        self.addCleanup(window.close)
        window._offline_store = store
        window.show()

        # 1. Tải cache lớp 1 từ mock_api_client vào SQLite mã hóa.
        start = window.man_bat_dau
        start.combo_lop.blockSignals(True)
        start.combo_lop.addItem("D21CQCN01-N (Demo)", 1)
        start.combo_lop.blockSignals(False)
        with patch.object(ui, "api_client", mock_api_client), \
             patch.object(ui.QMessageBox, "information"):
            start.tai_cache_offline()
            _wait_until(lambda: not start.co_tac_vu_dang_chay())
        self.assertEqual(store.cache_summary()["sessions"], 2)
        self.assertEqual(store.cache_summary()["students"], 4)

        # 2. Vào thẳng chế độ ngoại tuyến từ màn hình vai trò (không cần đăng nhập).
        window.vao_che_do_offline()
        self.assertIs(window.stack.currentWidget(), start)
        self.assertTrue(start._offline_mode_only)
        self.assertFalse(start.nut_bat_dau.isEnabled())

        # 3. Điểm danh ngoại tuyến bằng Mã SV (lượt đầu giờ) -> lưu pending trong SQLite.
        start.phuong_thuc.setCurrentIndex(0)  # ma_sv
        start.bat_dau_offline()
        live = window.man_diem_danh
        self.assertIs(window.stack.currentWidget(), live)
        self.assertTrue(live.offline)
        self.assertFalse(live.nut_mo_dot.isVisible())
        self.assertTrue(live.banner_offline.isVisible())
        live.ma_sv.setText("B21DCCN001")
        live.gui_ma()
        _wait_until(lambda: not live.co_tac_vu_dang_chay())
        self.assertIn("[Offline]", live.nhan_ket_qua.text())
        self.assertEqual(store.cache_summary()["pending"], 1)

        # Xem bản ghi cục bộ + quay lại màn chọn ca.
        with patch.object(ui.QMessageBox, "information") as info:
            live.xem_hang_cho()
            _wait_until(lambda: not live.co_tac_vu_dang_chay())
        info.assert_called_once()
        self.assertIn("B21DCCN001", info.call_args[0][2])
        live.ket_thuc()
        self.assertIs(window.stack.currentWidget(), start)

        # 4. Khi có mạng trở lại: mở lượt ở mock server rồi đồng bộ pending vào HangChoDiemDanh.
        ca_id = int(store.get_pending_attendance()[0]["ca_hoc_id"])
        mock_api_client.mo_dot_diem_danh(ca_id, "dau_gio")
        with patch.object(ui, "api_client", mock_api_client), \
             patch.object(ui.QMessageBox, "information"):
            start.dong_bo_offline()
            _wait_until(lambda: not start.co_tac_vu_dang_chay())
        self.assertEqual(store.cache_summary()["pending"], 0)
        hang_cho = mock_api_client.lay_hang_cho_diem_danh(ca_id, "dau_gio")
        self.assertEqual([item["ma_sv"] for item in hang_cho], ["B21DCCN001"])

        # 5. Xóa cache sinh trắc học tạm trên máy.
        with patch.object(ui.QMessageBox, "question", return_value=ui.QMessageBox.StandardButton.Yes), \
             patch.object(ui.QMessageBox, "information"):
            start.xoa_cache_offline()
        self.assertEqual(store.cache_summary()["students"], 0)
        self.assertEqual(store.cache_summary()["sessions"], 0)


class MockApiClientContractTests(unittest.TestCase):
    def setUp(self):
        mock_api_client.reset_demo_state()

    def test_mock_two_round_code_attendance_enforces_1_1_and_chuyen_can(self):
        with self.assertRaises(ValueError):
            mock_api_client.gui_ma_sv(101, "dau_gio", "B21DCCN001")

        mock_api_client.mo_dot_diem_danh(101, "dau_gio")
        r1 = mock_api_client.gui_ma_sv(101, "dau_gio", "b21dccn001")
        self.assertFalse(r1["da_co_trong_hang_cho"])
        r1_dup = mock_api_client.gui_ma_sv(101, "dau_gio", "B21DCCN001")
        self.assertTrue(r1_dup["da_co_trong_hang_cho"])
        mock_api_client.gui_ma_sv(101, "dau_gio", "B21DCCN002")

        with self.assertRaises(ValueError):
            mock_api_client.gui_ma_sv(101, "dau_gio", "SV_KHONG_TON_TAI")

        c1 = mock_api_client.xac_nhan_dot_diem_danh(101, "dau_gio")
        self.assertEqual(c1["xac_nhan"], 2)

        provisional = mock_api_client.lay_ket_qua_diem_danh(101)
        self.assertFalse(provisional["da_chot"])
        self.assertTrue(all(sv["trang_thai"] == "cho_chot" for sv in provisional["danh_sach"]))
        self.assertEqual(mock_api_client.chuyen_can(1), [])

        mock_api_client.mo_dot_diem_danh(101, "cuoi_gio")
        mock_api_client.gui_ma_sv(101, "cuoi_gio", "B21DCCN001")
        c2 = mock_api_client.xac_nhan_dot_diem_danh(101, "cuoi_gio")
        self.assertEqual(c2["xac_nhan"], 1)

        final = mock_api_client.lay_ket_qua_diem_danh(101)
        self.assertTrue(final["da_chot"])
        self.assertEqual(final["so_luong"], 4)
        by_code = {sv["ma_sv"]: sv for sv in final["danh_sach"]}
        self.assertEqual(by_code["B21DCCN001"]["trang_thai"], "co_mat")
        self.assertTrue(by_code["B21DCCN001"]["dau_gio"] and by_code["B21DCCN001"]["cuoi_gio"])
        self.assertEqual(by_code["B21DCCN002"]["trang_thai"], "vang")
        self.assertTrue(by_code["B21DCCN002"]["dau_gio"] and not by_code["B21DCCN002"]["cuoi_gio"])
        self.assertEqual(by_code["B21DCCN003"]["trang_thai"], "vang")
        self.assertEqual(by_code["B21DCCN004"]["trang_thai"], "vang")

        report = mock_api_client.chuyen_can(1)
        self.assertEqual(len(report), 4)
        report_by_code = {r["ma_sv"]: r for r in report}
        self.assertEqual(report_by_code["B21DCCN001"]["ty_le"], 100.0)
        self.assertEqual(report_by_code["B21DCCN002"]["ty_le"], 0.0)
