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


class GuiMaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.QApplication.instance() or ui.QApplication([])

    def setUp(self):
        self.window = ui.CuaSoChinh(debug=False)
        self.addCleanup(self.window.close)
        self.window.show()
        mock_api_client.reset_demo_state()
        mock_api_client.mo_dot_diem_danh(7, "dau_gio")
        status = patch.object(ui.api_client, "lay_trang_thai_ca", mock_api_client.lay_trang_thai_ca)
        status.start()
        self.addCleanup(status.stop)
        self.window.chuyen_man_hinh("diem_danh_live", 7, None)
        self.live = self.window.man_diem_danh
        self.wait_finished()
        self.live.ma_sv.setText(" QA1 ")

    def wait_finished(self):
        deadline = time.monotonic() + 3
        while self.window._co_tac_vu_dang_chay() and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertIsNone(self.live.gui_ma_worker)

    def test_denied_submission_returns_to_login_without_retry(self):
        with patch.object(ui.api_client, "gui_ma_sv", side_effect=ui.SessionEnded(403)) as send:
            self.live.gui_ma()
            self.wait_finished()
            send.assert_called_once()
        self.assertIs(self.window.stack.currentWidget(), self.window.vai_tro)
        self.assertIn("không còn quyền", self.window.vai_tro.error.text())
        self.assertFalse(self.live.ma_sv.text())
        self.assertFalse(self.live._timer.isActive())

    def test_slow_request(self):
        gate, tick = Event(), Event()
        threads = []

        def send(*args):
            threads.append(get_ident())
            gate.wait(2)
            return {"ho_ten": "QA", "da_co_trong_hang_cho": True}

        with patch.object(ui.api_client, "gui_ma_sv", side_effect=send, create=True) as api:
            QTimer.singleShot(0, tick.set)
            self.live.gui_ma()
            self.live.gui_ma()
            QTest.qWait(40)
            try:
                self.assertTrue(tick.is_set())
                self.assertFalse(self.live.combo_dot.isEnabled())
            finally:
                gate.set()
                self.wait_finished()
            api.assert_called_once_with(7, "dau_gio", "QA1", self.live._scan_round[1])
            self.assertNotEqual(threads[0], get_ident())
            self.assertTrue(self.live.isEnabled())
            self.assertEqual(self.live.ma_sv.text(), "")
            self.assertIn("Đã có", self.live.nhan_ket_qua.text())

    def test_retry_and_close(self):
        with patch.object(ui.api_client, "gui_ma_sv", side_effect=ValueError("Lượt đã đóng"), create=True):
            self.live.gui_ma()
            self.wait_finished()
            self.assertEqual(self.live.ma_sv.text().strip(), "QA1")
            self.assertTrue(self.live.nut_gui_ma.isEnabled())
            self.live.gui_ma()
            self.window.close()
            self.assertTrue(self.window.isVisible())
            self.wait_finished()
            self.assertFalse(self.window.isVisible())
