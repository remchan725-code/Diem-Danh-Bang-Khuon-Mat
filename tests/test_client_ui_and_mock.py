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

    def test_live_actions_run_off_main_thread_and_defer_close(self):
        self.window.chuyen_man_hinh("diem_danh_live", 7, None)
        live = self.window.man_diem_danh
        gate = Event()
        threads = []

        def fake_open(ca_id, loai):
            threads.append(get_ident())
            return {"ca_hoc_id": ca_id, "loai": loai, "trang_thai": "mo"}

        def fake_queue(ca_id, loai):
            threads.append(get_ident())
            return [{"ma_sv": "SV01", "ho_ten": "An", "trang_thai": "cho_xac_nhan"}]

        def fake_confirm(ca_id, loai):
            threads.append(get_ident())
            gate.wait(2)
            return {"ca_hoc_id": ca_id, "loai": loai, "xac_nhan": 1, "trang_thai": "dong"}

        with patch.object(ui.api_client, "mo_dot_diem_danh", side_effect=fake_open, create=True), \
             patch.object(ui.api_client, "lay_hang_cho_diem_danh", side_effect=fake_queue, create=True), \
             patch.object(ui.api_client, "xac_nhan_dot_diem_danh", side_effect=fake_confirm, create=True), \
             patch.object(ui.QMessageBox, "information") as info:
            live.mo_dot()
            _wait_until(lambda: not live.co_tac_vu_dang_chay())
            self.assertIn("Đã mở lượt", live.nhan_ket_qua.text())

            live.xem_hang_cho()
            _wait_until(lambda: not live.co_tac_vu_dang_chay())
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
