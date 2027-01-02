import csv
import offline_recovery
from sync_exceptions import ExceptionDialog, reconcile
import os
import sys
from datetime import datetime
from time import monotonic
from api_client import RoundConflict, RoundOutcomeUnknown, SessionChanged, SessionEnded, bind_session
from read_retry import ReadBackoff
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QStackedWidget, QWidget, QVBoxLayout, QDialog, QListWidget, QInputDialog,
    QLabel, QPushButton, QComboBox, QTableWidget, QTableWidgetItem,
    QMessageBox, QGroupBox, QHBoxLayout, QLineEdit, QFileDialog, QAbstractItemView,
)
from PyQt6.QtGui import QPixmap, QImage, QPainter, QPen, QColor, QFont
from PyQt6.QtCore import Qt, QThread, QTimer

# ==============================================================================
# CẤU HÌNH MÔI TRƯỜNG
# ==============================================================================
# DEBUG: Bật thông tin phát triển.
DEBUG: bool = os.getenv("APP_DEBUG", "True").lower() in ("true", "1", "yes")
# USE_MOCK: Chỉ bật chủ động bằng `--mock` hoặc `APP_MOCK=true` để demo giao diện,
# tuyệt đối không tự fallback khi Backend thật lỗi.
USE_MOCK: bool = (
    "--mock" in sys.argv
    or os.getenv("APP_MOCK", "False").lower() in ("true", "1", "yes")
)

if USE_MOCK:
    import mock_api_client as api_client
else:
    import api_client
from camera_worker import CameraWorker, lay_danh_sach_camera
from local_attendance_core import (
    CachedSession,
    CachedStudent,
    LocalAttendanceCore,
    LocalAttendanceStore,
    MODEL_VERSION,
    default_database_path,
    sync_error_message,
    sync_pending_attendance,
)


MA_LOI_ANH = {"anh_mo", "anh_loi", "khong_ro_mat", "nhieu_mat", "khong_dat_pad"}

MAU_PHAN_HOI = {
    "thanh_cong": "#1b7f3a",
    "tu_choi": "#c92a2a",
    "anh_loi": "#b45309",
    "loi_he_thong": "#c92a2a",
    "trung_tinh": "#334155",
}


def phan_loai_phan_hoi_quet(
    ket_qua: dict | None = None,
    loi: str | None = None,
) -> tuple[str, str]:
    """Chuẩn hóa thông báo quét mặt thành 3 trạng thái rõ ràng theo yêu cầu GVHD 19/11."""
    if loi:
        lowered = loi.lower()
        if any(tu in lowered for tu in ("ảnh không hợp lệ", "ảnh mờ", "chưa rõ", "ảnh bị lỗi", "mờ")):
            return ("anh_loi", f"Ảnh bị lỗi, mờ hoặc chưa rõ: {loi}")
        return ("loi_he_thong", f"Lỗi: {loi}")

    if not ket_qua:
        return ("anh_loi", "Ảnh bị lỗi, mờ hoặc chưa rõ khuôn mặt. Vui lòng đứng thẳng, đủ sáng.")

    if ket_qua.get("trang_thai") == "may_chu_ban":
        delay = ket_qua["thu_lai_sau"]
        return ("trung_tinh", f"Máy chủ đang bận. Tự động quét lại sau khoảng {delay:g} giây.")

    cac_mat = ket_qua.get("ket_qua") or []
    if not cac_mat:
        return ("anh_loi", "Không phát hiện khuôn mặt rõ ràng. Vui lòng đứng thẳng, đủ sáng.")

    da_nhan = [r for r in cac_mat if r.get("nhan_dien")]
    if da_nhan:
        chi_tiet = []
        offline_codes = {"thanh_cong", "da_diem_danh_roi"}
        la_offline = all(r.get("ket_qua") in offline_codes for r in da_nhan)
        for r in da_nhan:
            kq = r.get("ket_qua")
            if kq == "thanh_cong":
                trang_thai = "đã ghi cục bộ (chờ đồng bộ)"
            elif kq == "da_diem_danh_roi":
                trang_thai = "đã ghi cục bộ trước đó"
            elif kq == "da_vao_hang_cho":
                trang_thai = "đã có trong hàng chờ"
            else:
                trang_thai = "đã vào hàng chờ"
            khoang_cach = r.get("khoang_cach")
            kc_str = f", kc={khoang_cach}" if khoang_cach is not None else ""
            chi_tiet.append(f"{r['ho_ten']} ({trang_thai}{kc_str})")
        tien_to = "Ngoại tuyến (SQLite) — " if la_offline else "Chờ giảng viên xác nhận — "
        return ("thanh_cong", tien_to + ", ".join(chi_tiet))

    for result in cac_mat:
        if result.get("ket_qua") == "kiem_tra_song":
            return ("trung_tinh", result["message"])
        if result.get("ket_qua") == "khong_ro_danh_tinh":
            return ("tu_choi", result["message"])
        if result.get("ket_qua") in MA_LOI_ANH and result.get("message"):
            return ("anh_loi", result["message"])
    if any(r.get("ket_qua") in MA_LOI_ANH for r in cac_mat):
        return ("anh_loi", "Ảnh bị lỗi, mờ hoặc chưa rõ khuôn mặt. Vui lòng đứng thẳng, đủ sáng.")

    return ("tu_choi", "Không xác nhận được (người lạ hoặc không thuộc lớp).")


class ApiTaskWorker(QThread):
    """Chạy lời gọi mạng/API trên luồng nền để không làm đơ giao diện PyQt6."""

    def __init__(self, parent, fn, *args, creates_session=False, **kwargs):
        super().__init__(parent)
        self._fn = fn if creates_session else bind_session(fn)
        self._args = args
        self._kwargs = kwargs
        self.result = None
        self.error = None

    def run(self):
        try:
            self.result = self._fn(*self._args, **self._kwargs)
        except Exception as exc:
            self.error = exc


def _thong_bao_dong_neu_cho(widget: QWidget):
    win = widget.window()
    if hasattr(win, "_thu_dong_neu_dang_cho"):
        win._thu_dong_neu_dang_cho()


def _kiem_tra_phien(widget, error):
    if not isinstance(error, SessionEnded):
        return False
    win = widget.window()
    if error.is_current() and hasattr(win, "het_phien") and not win._cho_dong:
        win.het_phien(str(error))
    return True


class ManHinhBatDauCa(QWidget):
    def __init__(self, chuyen_man_hinh, debug: bool = DEBUG):
        super().__init__()
        self.chuyen_man_hinh = chuyen_man_hinh
        self.debug = debug
        self._tac_vu_dang_chay: set[QThread] = set()
        self._lop_worker = None
        self._ca_worker = None
        self._export_worker = None
        self._offline_worker = None
        self._offline_mode_only = False
        self.offline_store_getter = None
        self._ca_request_seq = 0
        self._session_generation = 0
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("Chọn lớp"))
        self.combo_lop = QComboBox()
        layout.addWidget(self.combo_lop)
        self.bao_cao = QPushButton("Xuất chuyên cần theo lớp (CSV)")
        self.bao_cao.clicked.connect(self.xuat_chuyen_can)
        layout.addWidget(self.bao_cao)

        layout.addWidget(QLabel("Chọn ca học"))
        self.combo_ca = QComboBox()
        layout.addWidget(self.combo_ca)

        self.phuong_thuc = QComboBox()
        self.phuong_thuc.addItem("Mã sinh viên", "ma_sv")
        self.phuong_thuc.addItem("Camera", "camera")
        layout.addWidget(self.phuong_thuc)

        self.combo_camera = QComboBox()
        layout.addWidget(self.combo_camera)
        self.phuong_thuc.currentIndexChanged.connect(self.doi_phuong_thuc)
        self.doi_phuong_thuc()

        self.nut_bat_dau = QPushButton("Bắt đầu điểm danh")
        self.nut_bat_dau.clicked.connect(self.bat_dau)
        layout.addWidget(self.nut_bat_dau)

        self.nhan_trang_thai = QLabel("")
        layout.addWidget(self.nhan_trang_thai)

        hop_offline = QGroupBox("Ngoại tuyến · Kho riêng của tài khoản (mẫu khuôn mặt được mã hóa)")
        bo_cuc_offline = QVBoxLayout(hop_offline)
        self.nhan_offline = QLabel("Chưa kiểm tra bộ nhớ đệm ngoại tuyến.")
        self.nhan_offline.setWordWrap(True)
        bo_cuc_offline.addWidget(self.nhan_offline)

        hang_off_1 = QHBoxLayout()
        self.nut_tai_cache = QPushButton("Tải cache lớp")
        self.nut_tai_cache.clicked.connect(self.tai_cache_offline)
        hang_off_1.addWidget(self.nut_tai_cache)

        self.nut_vao_offline = QPushButton("Điểm danh ngoại tuyến")
        self.nut_vao_offline.clicked.connect(self.bat_dau_offline)
        hang_off_1.addWidget(self.nut_vao_offline)
        bo_cuc_offline.addLayout(hang_off_1)

        hang_off_2 = QHBoxLayout()
        self.nut_dong_bo_offline = QPushButton("Đồng bộ bản ghi chờ")
        self.nut_dong_bo_offline.clicked.connect(self.dong_bo_offline)
        hang_off_2.addWidget(self.nut_dong_bo_offline)

        self.nut_xoa_cache = QPushButton("Xóa cache của tôi")
        self.nut_xoa_cache.clicked.connect(self.xoa_cache_offline)
        hang_off_2.addWidget(self.nut_xoa_cache)
        bo_cuc_offline.addLayout(hang_off_2)
        self.nut_doi_soat = QPushButton("Đối soát dữ liệu cũ của ca đã chọn")
        self.nut_doi_soat.setVisible(not USE_MOCK)
        self.nut_doi_soat.clicked.connect(self.doi_soat_cu)
        self._review_dialog = None
        review_buttons = QHBoxLayout()
        review_buttons.addWidget(self.nut_doi_soat)
        self.nut_ngoai_le = QPushButton("Ngoại lệ và nhật ký")
        self.nut_ngoai_le.setVisible(not USE_MOCK)
        self.nut_ngoai_le.clicked.connect(self.mo_ngoai_le)
        review_buttons.addWidget(self.nut_ngoai_le)
        bo_cuc_offline.addLayout(review_buttons)
        layout.addWidget(hop_offline)

        layout.addWidget(QLabel(
            "Quản lý lớp học, sinh viên và phân công giảng viên thực hiện trên "
            "Web quản trị (FaceID Admin)."
        ))

        self.nut_tai_lai = QPushButton("Tải lại danh sách (Thử kết nối lại)")
        self.nut_tai_lai.clicked.connect(self.tai_lai_toan_bo)
        layout.addWidget(self.nut_tai_lai)

        self.combo_lop.currentIndexChanged.connect(self.doi_lop)

    def co_tac_vu_dang_chay(self) -> bool:
        return bool(self._tac_vu_dang_chay)

    def huy_yeu_cau_cho(self):
        self._ca_request_seq += 1
        self._session_generation += 1
        if self._review_dialog:
            self._review_dialog.reject()

    def nap_danh_sach_lop(self, danh_sach: list):
        self._offline_mode_only = False
        self._cap_nhat_nut_online(True)
        self.combo_lop.blockSignals(True)
        self.combo_lop.clear()
        for lop in danh_sach:
            self.combo_lop.addItem(lop["ten_lop"], lop["id"])
        self.combo_lop.blockSignals(False)
        self.combo_ca.clear()
        if danh_sach:
            self.doi_lop()
        self.cap_nhat_trang_thai_offline()

    def _cap_nhat_nut_online(self, online: bool):
        self.nut_bat_dau.setEnabled(online)
        self.bao_cao.setEnabled(online)
        self.nut_tai_cache.setEnabled(online)
        self.nut_dong_bo_offline.setEnabled(online)

    def _lay_store_offline(self, bao_loi: bool = True):
        if not callable(self.offline_store_getter):
            return None
        try:
            return self.offline_store_getter()
        except Exception as exc:
            if bao_loi:
                QMessageBox.warning(self, "Chế độ ngoại tuyến", str(exc))
            return None

    def cap_nhat_trang_thai_offline(self):
        store = self._lay_store_offline(bao_loi=False)
        if store is None:
            self.nhan_offline.setText(
                "Không mở được kho riêng. Kiểm tra phiên giảng viên và LOCAL_FERNET_KEY."
            )
            self.nut_dong_bo_offline.setText("Đồng bộ bản ghi chờ")
            return
        try:
            info = store.cache_summary()
            self.nhan_offline.setText(
                f"SQLite cục bộ: {info['sessions']} ca đã cache · "
                f"{info['students']} mẫu SV mã hóa · {info['pending']} bản ghi chờ đồng bộ."
            )
            self.nut_dong_bo_offline.setText(f"Đồng bộ bản ghi chờ ({info['pending']})")
        except Exception as exc:
            self.nhan_offline.setText(f"Lỗi đọc SQLite ngoại tuyến: {exc}")

    def nap_tu_cache_offline(self, store: LocalAttendanceStore) -> bool:
        """Nạp danh sách lớp & ca học trực tiếp từ SQLite khi máy mất mạng."""
        sessions = store.get_cached_sessions()
        if not sessions:
            return False
        self._offline_mode_only = True
        self._cap_nhat_nut_online(False)
        self.combo_lop.blockSignals(True)
        self.combo_lop.clear()
        seen_lops: dict[str, str] = {}
        for ca in sessions:
            lid = str(ca["lop_id"])
            if lid not in seen_lops:
                seen_lops[lid] = ca.get("ten_lop") or f"Lớp #{lid}"
                self.combo_lop.addItem(seen_lops[lid], lid)
        self.combo_lop.blockSignals(False)
        self._nap_ca_tu_cache_theo_lop(store)
        self.cap_nhat_trang_thai_offline()
        return True

    def _nap_ca_tu_cache_theo_lop(self, store: LocalAttendanceStore):
        lop_id = self.combo_lop.currentData()
        self.combo_ca.clear()
        if lop_id is None:
            return
        for ca in store.get_cached_sessions():
            if str(ca["lop_id"]) == str(lop_id):
                self.combo_ca.addItem(f"{ca['ngay']} - {ca['gio_bat_dau']} [Offline]", ca["ca_hoc_id"])

    def tai_cache_offline(self):
        if self._offline_worker is not None:
            return
        lop_id = self.combo_lop.currentData()
        if lop_id is None:
            QMessageBox.information(self, "Tải cache lớp", "Hãy chọn một lớp trước.")
            return
        store = self._lay_store_offline(bao_loi=True)
        if store is None:
            return
        ten_lop = self.combo_lop.currentText()
        self.nut_tai_cache.setEnabled(False)
        self.nhan_trang_thai.setText("Đang tải và mã hóa cache ngoại tuyến…")

        def thuc_hien():
            payload = api_client.tai_cache_offline(int(lop_id), ten_lop)
            sessions = [
                CachedSession(
                    ca_hoc_id=str(s["ca_hoc_id"]),
                    lop_id=str(s["lop_id"]),
                    ngay=str(s["ngay"]),
                    gio_bat_dau=str(s["gio_bat_dau"]),
                    gio_ket_thuc=s.get("gio_ket_thuc"),
                    ten_lop=str(s.get("ten_lop") or ten_lop),
                )
                for s in payload.get("sessions", [])
            ]
            store.replace_session_cache(sessions)
            students_raw = payload.get("students") or []
            if students_raw:
                students = [
                    CachedStudent(
                        sinh_vien_id=str(st["sinh_vien_id"]),
                        ma_sv=str(st["ma_sv"]),
                        ho_ten=str(st["ho_ten"]),
                        embedding=st.get("embedding", st.get("vector")),
                        vector_version=str(st.get("vector_version") or MODEL_VERSION),
                    )
                    for st in students_raw
                ]
                store.replace_student_cache(students)
            return payload

        worker = ApiTaskWorker(self, thuc_hien)
        generation = self._session_generation
        self._offline_worker = worker
        self._tac_vu_dang_chay.add(worker)

        def xong():
            self._tac_vu_dang_chay.discard(worker)
            if self._offline_worker is worker:
                self._offline_worker = None
            self.nut_tai_cache.setEnabled(not self._offline_mode_only)
            self.nhan_trang_thai.setText("")
            worker.deleteLater()
            if getattr(self.window(), "_cho_dong", False):
                _thong_bao_dong_neu_cho(self)
                return
            if generation != self._session_generation:
                return
            self.cap_nhat_trang_thai_offline()
            if worker.error is not None:
                if not _kiem_tra_phien(self, worker.error):
                    QMessageBox.warning(self, "Không tải được cache", str(worker.error))
                return
            QMessageBox.information(self, "Đã tải cache ngoại tuyến", worker.result.get("note", "Hoàn tất."))

        worker.finished.connect(xong)
        worker.start()

    def bat_dau_offline(self):
        store = self._lay_store_offline(bao_loi=True)
        if store is None:
            return
        ca_hoc_id = self.combo_ca.currentData()
        if ca_hoc_id is None or not store.has_cached_session(str(ca_hoc_id)):
            cached = store.get_cached_sessions()
            if not cached:
                QMessageBox.information(
                    self,
                    "Chưa có cache ngoại tuyến",
                    "Hãy bấm 'Tải cache lớp' khi đang có mạng trước khi vào chế độ ngoại tuyến.",
                )
                return
            ca_hoc_id = cached[0]["ca_hoc_id"]
        camera_id = 0
        if self.combo_camera.currentData() is not None:
            camera_id = self.combo_camera.currentData()
        use_camera = self.phuong_thuc.currentData() == "camera"
        self.chuyen_man_hinh(
            "diem_danh_live_offline",
            str(ca_hoc_id),
            camera_id if use_camera else None,
        )

    def doi_soat_cu(self):
        if USE_MOCK or self._offline_worker is not None:
            return
        ca = self.combo_ca.currentData()
        if ca is None:
            QMessageBox.information(self, "Đối soát", "Hãy chọn ca học trước.")
            return
        store = self._lay_store_offline()
        scope = api_client.offline_scope()
        if not store or not scope:
            return
        generation = self._session_generation

        def run(selected=None):
            def task():
                snapshot = api_client.doi_soat_ngoai_tuyen(int(ca))
                if selected is None:
                    return offline_recovery.review(store, scope, int(ca), snapshot)
                offline_recovery.restore(store, scope, selected, snapshot, api_client.offline_scope)

            worker = ApiTaskWorker(self, task)
            self._offline_worker = worker
            self._tac_vu_dang_chay.add(worker)
            self.nut_doi_soat.setEnabled(False)
            self.nhan_trang_thai.setText("Đang kiểm tra phân công và bản ghi của ca…")

            def done():
                self._tac_vu_dang_chay.discard(worker)
                self._offline_worker = None
                self.nut_doi_soat.setEnabled(True)
                worker.deleteLater()
                if getattr(self.window(), "_cho_dong", False):
                    _thong_bao_dong_neu_cho(self)
                    return
                if generation != self._session_generation or _kiem_tra_phien(self, worker.error):
                    return
                self.nhan_trang_thai.clear()
                if scope != api_client.offline_scope():
                    return
                if worker.error:
                    msg = str(worker.error) if isinstance(worker.error, ValueError) else (
                        "Kiểm tra kết nối, phiên bản máy chủ và tệp SQLite. Tệp gốc vẫn được giữ nguyên.")
                    QMessageBox.warning(self, "Không thể đối soát", msg)
                    return
                if selected:
                    self.cap_nhat_trang_thai_offline()
                    QMessageBox.information(self, "Đã phục hồi", "Đã thêm một bản ghi vào kho riêng. "
                                            "Chưa gửi lên máy chủ. Hãy kiểm tra trước khi đồng bộ.")
                    return
                if ca != self.combo_ca.currentData():
                    return
                choices, blocked = worker.result
                summary = "\n".join(f"{reason}: {count}" for reason, count in blocked.items())
                if not choices:
                    QMessageBox.information(self, "Không có bản ghi có thể phục hồi",
                                            summary or "Không có bản ghi chờ của ca này trong tệp cũ.")
                    return
                dialog = self._review_dialog = QInputDialog(self)
                dialog.setWindowTitle(f"Đối soát ca #{ca} · {len(choices)} bản ghi có thể chọn")
                dialog.setLabelText((summary + "\n" if summary else "") +
                                    "Chỉ chọn bản ghi bạn đã tạo. Xác nhận sẽ sao chép vào kho riêng, "
                                    "giữ nguyên tệp gốc và chưa gửi lên máy chủ.")
                labels = [f"{i}. {row.code} · {'Đầu giờ' if row.kind == 'dau_gio' else 'Cuối giờ'} · "
                          f"{row.timestamp}" for i, row in enumerate(choices, 1)]
                dialog.setComboBoxItems(labels)
                dialog.setComboBoxEditable(False)
                dialog.setOkButtonText("Xác nhận bản ghi của tôi")
                dialog.setCancelButtonText("Hủy")
                accepted = dialog.exec()
                self._review_dialog = None
                dialog.deleteLater()
                if (accepted and generation == self._session_generation and ca == self.combo_ca.currentData()
                        and self._lay_store_offline(False) is store and api_client.offline_scope() == scope):
                    run(choices[labels.index(dialog.textValue())])

            worker.finished.connect(done)
            worker.start()

        run()

    def mo_ngoai_le(self):
        if USE_MOCK or self._offline_worker or self._review_dialog:
            return
        store = self._lay_store_offline()
        scope = api_client.offline_scope()
        if not store or not scope:
            return

        def current():
            return scope == api_client.offline_scope() and self._lay_store_offline(False) is store

        dialog = self._review_dialog = ExceptionDialog(self, store, self._kiem_tra_ngoai_le, current)
        def closed():
            self._review_dialog = None
            if current():
                self.cap_nhat_trang_thai_offline()
            dialog.deleteLater()
        dialog.finished.connect(closed)
        dialog.open()

    def _kiem_tra_ngoai_le(self, dialog, row, retry, reason):
        worker = ApiTaskWorker(self, reconcile, row, retry)
        self._offline_worker = worker
        self._tac_vu_dang_chay.add(worker)
        def done():
            self._tac_vu_dang_chay.discard(worker)
            self._offline_worker = None
            worker.deleteLater()
            if getattr(self.window(), "_cho_dong", False):
                _thong_bao_dong_neu_cho(self)
                return
            if _kiem_tra_phien(self, worker.error) or self._review_dialog is not dialog:
                return
            if worker.error:
                detail, synced = sync_error_message(worker.error), False
            else:
                detail, synced = worker.result
            dialog.finish(row, "Gửi lại" if retry else "Kiểm tra", detail, reason, synced=synced)
        worker.finished.connect(done)
        worker.start()

    def dong_bo_offline(self):
        if self._offline_worker is not None:
            return
        store = self._lay_store_offline(bao_loi=True)
        if store is None:
            return
        if store.cache_summary()["pending"] == 0:
            QMessageBox.information(self, "Đồng bộ ngoại tuyến", "Không có bản ghi nào đang chờ đồng bộ.")
            return
        self.nut_dong_bo_offline.setEnabled(False)
        self.nhan_trang_thai.setText("Đang đồng bộ bản ghi ngoại tuyến vào hàng chờ…")
        worker = ApiTaskWorker(self, sync_pending_attendance, store, api_client.gui_ma_sv,
                               recover_fn=getattr(api_client, "dong_bo_phuc_hoi", None),
                               recheck_fn=None if USE_MOCK else reconcile,
                               stop_on=(SessionEnded, SessionChanged))
        generation = self._session_generation
        self._offline_worker = worker
        self._tac_vu_dang_chay.add(worker)

        def xong():
            self._tac_vu_dang_chay.discard(worker)
            if self._offline_worker is worker:
                self._offline_worker = None
            self.nut_dong_bo_offline.setEnabled(not self._offline_mode_only)
            self.nhan_trang_thai.setText("")
            worker.deleteLater()
            if getattr(self.window(), "_cho_dong", False):
                _thong_bao_dong_neu_cho(self)
                return
            if generation != self._session_generation:
                return
            self.cap_nhat_trang_thai_offline()
            if worker.error is not None:
                if not _kiem_tra_phien(self, worker.error):
                    QMessageBox.warning(self, "Lỗi đồng bộ", str(worker.error))
                return
            kq = worker.result
            chi_tiet = (
                f"Đã xác nhận đồng bộ {kq['thanh_cong']}/{kq['tong']} bản ghi.\n"
                f"Trong đó, máy chủ đã nhận trước {kq['da_nhan_truoc']} bản ghi phục hồi.\n"
                f"Còn chờ đồng bộ: {kq['con_cho']} (tạm giữ: {kq['tam_giu']})."
            )
            if kq["loi"]:
                chi_tiet += "\n\nMở Ngoại lệ và nhật ký để đối soát từng dòng:\n" + "\n".join(kq["loi"][:10])
                QMessageBox.warning(self, "Đồng bộ hoàn tất một phần", chi_tiet)
            else:
                chi_tiet += "\n\nLưu ý: Vào màn điểm danh để giảng viên xem hàng chờ và xác nhận chốt lượt."
                QMessageBox.information(self, "Đồng bộ thành công", chi_tiet)

        worker.finished.connect(xong)
        worker.start()

    def xoa_cache_offline(self):
        store = self._lay_store_offline(bao_loi=True)
        if store is None:
            return
        info = store.cache_summary()
        if info["sessions"] == 0 and info["students"] == 0:
            QMessageBox.information(self, "Xóa cache", "Không có cache lớp/mẫu khuôn mặt nào trên máy.")
            return
        generation = self._session_generation
        ans = QMessageBox.question(
            self,
            "Xóa cache của tài khoản hiện tại",
            f"Xóa {info['sessions']} ca học và {info['students']} mẫu khuôn mặt mã hóa khỏi thiết bị này?\n"
            f"(Giữ nguyên {info['pending']} bản ghi điểm danh đang chờ đồng bộ.)",
        )
        if ans != QMessageBox.StandardButton.Yes or generation != self._session_generation:
            return
        store.clear_biometric_cache()
        self.cap_nhat_trang_thai_offline()
        QMessageBox.information(self, "Đã xóa cache", "Đã xóa mẫu khuôn mặt và danh sách ca tạm của tài khoản này.")

    def xuat_chuyen_can(self):
        if self._export_worker is not None:
            return
        lop_id = self.combo_lop.currentData()
        if lop_id is None:
            return
        self.bao_cao.setEnabled(False)
        self.nhan_trang_thai.setText("Đang tải dữ liệu chuyên cần…")
        worker = ApiTaskWorker(self, api_client.chuyen_can, lop_id)
        generation = self._session_generation
        self._export_worker = worker
        self._tac_vu_dang_chay.add(worker)

        def xong():
            self._tac_vu_dang_chay.discard(worker)
            if self._export_worker is worker:
                self._export_worker = None
            self.bao_cao.setEnabled(True)
            self.nhan_trang_thai.setText("")
            worker.deleteLater()
            if getattr(self.window(), "_cho_dong", False):
                _thong_bao_dong_neu_cho(self)
                return
            if generation != self._session_generation or _kiem_tra_phien(self, worker.error):
                return
            if worker.error is not None:
                QMessageBox.warning(self, "Không thể xuất chuyên cần", str(worker.error))
                return
            rows = worker.result
            if not rows:
                QMessageBox.information(self, "Chuyên cần", "Lớp chưa có kết quả đã chốt.")
                return
            path, _ = QFileDialog.getSaveFileName(self, "Xuất chuyên cần", f"lop_{lop_id}.csv", "CSV (*.csv)")
            if not path or generation != self._session_generation:
                return
            try:
                with open(path, "w", encoding="utf-8-sig", newline="") as file:
                    writer = csv.writer(file)
                    writer.writerow(["Lớp", "Mã SV", "Họ tên", "Số buổi", "Có mặt", "Trễ", "Vắng", "Tỷ lệ (%)"])
                    for sv in rows:
                        writer.writerow([lop_id, csv_text(sv["ma_sv"]), csv_text(sv["ho_ten"]),
                                         sv["tong"], sv["co_mat"], sv["tre"], sv["vang"], sv["ty_le"]])
                    tong = sum(s["tong"] for s in rows)
                    vang = sum(s["vang"] for s in rows)
                    writer.writerow([lop_id, "", "Tổng lượt", tong, sum(s["co_mat"] for s in rows),
                                     sum(s["tre"] for s in rows), vang, round(100 * (tong - vang) / tong, 2)])
            except (OSError, ValueError, RuntimeError) as e:
                QMessageBox.warning(self, "Không thể xuất chuyên cần", str(e))

        worker.finished.connect(xong)
        worker.start()

    def doi_phuong_thuc(self):
        use_camera = self.phuong_thuc.currentData() == "camera"
        self.combo_camera.setVisible(use_camera)
        if use_camera:
            self.tai_danh_sach_camera()

    def tai_danh_sach_camera(self):
        selected = self.combo_camera.currentText()
        self.combo_camera.clear()
        try:
            danh_sach = lay_danh_sach_camera()
            for idx, ten in danh_sach:
                self.combo_camera.addItem(f"[{idx}] {ten}", idx)
            previous = self.combo_camera.findText(selected)
            if previous >= 0:
                self.combo_camera.setCurrentIndex(previous)
        except Exception:
            self.combo_camera.addItem("Camera 0 (Mặc định)", 0)

    def tai_danh_sach_lop(self, on_done=None):
        if self._lop_worker is not None:
            return
        self.nut_tai_lai.setEnabled(False)
        self.nut_bat_dau.setEnabled(False)
        self.nhan_trang_thai.setText("Đang tải danh sách lớp…")
        worker = ApiTaskWorker(self, api_client.lay_danh_sach_lop)
        generation = self._session_generation
        self._lop_worker = worker
        self._tac_vu_dang_chay.add(worker)

        def xong():
            self._tac_vu_dang_chay.discard(worker)
            if self._lop_worker is worker:
                self._lop_worker = None
            self.nut_tai_lai.setEnabled(True)
            self.nut_bat_dau.setEnabled(True)
            self.nhan_trang_thai.setText("")
            worker.deleteLater()
            if getattr(self.window(), "_cho_dong", False):
                _thong_bao_dong_neu_cho(self)
                return
            if generation != self._session_generation or _kiem_tra_phien(self, worker.error):
                return
            if worker.error is not None:
                self.combo_lop.blockSignals(True)
                self.combo_lop.clear()
                self.combo_lop.blockSignals(False)
                self.combo_ca.clear()
                QMessageBox.warning(
                    self,
                    "Lỗi kết nối Backend API",
                    f"Không thể kết nối đến Backend API ({api_client.BASE_URL}).\n\n"
                    f"Chi tiết: {worker.error}\n\nKiểm tra dịch vụ và cấu hình BACKEND_API_BASE_URL.",
                )
                if on_done:
                    on_done(False)
                return
            self.nap_danh_sach_lop(worker.result)
            if on_done:
                on_done(True)

        worker.finished.connect(xong)
        worker.start()

    def tai_lai_toan_bo(self):
        self.tai_danh_sach_lop()
        self.doi_phuong_thuc()

    def doi_lop(self):
        if self._offline_mode_only:
            store = self._lay_store_offline(bao_loi=False)
            if store is not None:
                self._nap_ca_tu_cache_theo_lop(store)
            return
        lop_id = self.combo_lop.currentData()
        self._ca_request_seq += 1
        seq = self._ca_request_seq
        self.combo_ca.clear()
        if lop_id is None:
            return
        self.nhan_trang_thai.setText("Đang tải danh sách ca học…")
        worker = ApiTaskWorker(self, api_client.lay_danh_sach_ca, lop_id)
        self._ca_worker = worker
        self._tac_vu_dang_chay.add(worker)

        def xong():
            self._tac_vu_dang_chay.discard(worker)
            if self._ca_worker is worker:
                self._ca_worker = None
            worker.deleteLater()
            if getattr(self.window(), "_cho_dong", False):
                _thong_bao_dong_neu_cho(self)
                return
            if _kiem_tra_phien(self, worker.error) or seq != self._ca_request_seq:
                return
            self.nhan_trang_thai.setText("")
            if worker.error is not None:
                QMessageBox.warning(self, "Lỗi kết nối", f"Không thể lấy danh sách ca học: {worker.error}")
                return
            self.combo_ca.clear()
            for ca in worker.result:
                label = f"{ca['ngay']} - {ca['gio_bat_dau']}"
                active = ca.get("luot_dang_mo", [])
                if active:
                    names = {"dau_gio": "đầu giờ", "cuoi_gio": "cuối giờ"}
                    label += " · Đang mở " + ", ".join(names[k] for k in names if k in active)
                self.combo_ca.addItem(label, ca["id"])

        worker.finished.connect(xong)
        worker.start()

    def bat_dau(self):
        ca_hoc_id = self.combo_ca.currentData()
        if ca_hoc_id is not None:
            camera_id = 0
            if self.combo_camera.currentData() is not None:
                camera_id = self.combo_camera.currentData()
            self.chuyen_man_hinh("diem_danh_live", ca_hoc_id,
                                 camera_id if self.phuong_thuc.currentData() == "camera" else None)


class GuiMaWorker(QThread):
    def __init__(self, parent, ca_hoc_id, loai_dot, ma_sv, mo_luc):
        super().__init__(parent)
        self.args = (ca_hoc_id, loai_dot, ma_sv, mo_luc)
        self._send = bind_session(api_client.gui_ma_sv)
        self.error = None
        self.success = False
        self.message = ""

    def run(self):
        try:
            result = self._send(*self.args)
            label = "Đã có trong hàng chờ" if result["da_co_trong_hang_cho"] else "Đã vào hàng chờ"
            self.message = f"{label}: {result['ho_ten']}"
            self.success = True
        except Exception as exc:
            self.error = exc
            self.message = str(exc)


class ManHinhDiemDanhLive(QWidget):
    def __init__(self, chuyen_man_hinh):
        super().__init__()
        self.chuyen_man_hinh = chuyen_man_hinh
        self.gui_ma_worker = None
        self._action_worker = None
        self._status_worker = None
        self._epoch = 0
        self._status = None
        self._scan_round = None
        self._pending_action = None
        self._restore_round = False
        self._last_sync = None
        self._stale = QTimer(self)
        self._stale.setSingleShot(True)
        self._stale.setTimerType(Qt.TimerType.PreciseTimer)
        self._stale.setInterval(6000)
        self._stale.timeout.connect(lambda: self._hien_ca(None))
        self._timer = QTimer(self)
        self._timer.setInterval(3000)
        self._timer.timeout.connect(self.dong_bo_ca)
        self._read_backoff = ReadBackoff()
        self._read_retry = QTimer(self)
        self._read_retry.setSingleShot(True)
        self._read_retry.setTimerType(Qt.TimerType.PreciseTimer)
        self._read_retry.timeout.connect(self.dong_bo_ca)
        self.dong_sau_khi_gui = False
        self.worker = None
        self.ca_hoc_id = None
        self.camera_id = 0
        self.offline = False
        self.offline_store = None
        self._offline_core = None
        self.cac_khuon_mat_hien_tai = []
        self.loai_dot = "dau_gio"

        layout = QVBoxLayout(self)

        self.banner_offline = QLabel(
            "CHẾ ĐỘ NGOẠI TUYẾN (SQLite mã hóa) — Ghi nhận tạm trên máy, không cần mạng. "
            "Nhớ đồng bộ vào Hàng chờ và xác nhận chốt lượt khi có mạng lại."
        )
        self.banner_offline.setWordWrap(True)
        self.banner_offline.setStyleSheet(
            "background:#fffbeb;color:#92400e;border:1px solid #fcd34d;border-radius:6px;padding:8px;font-weight:600;"
        )
        self.banner_offline.setVisible(False)
        layout.addWidget(self.banner_offline)

        self.nhan_camera = QLabel("Đang chờ camera...")
        self.nhan_camera.setMinimumHeight(360)
        layout.addWidget(self.nhan_camera)

        self.ma_sv = QLineEdit()
        self.ma_sv.setPlaceholderText("Nhập mã sinh viên")
        self.ma_sv.returnPressed.connect(self.gui_ma)
        layout.addWidget(self.ma_sv)
        self.nut_gui_ma = QPushButton("Gửi mã điểm danh")
        self.nut_gui_ma.clicked.connect(self.gui_ma)
        layout.addWidget(self.nut_gui_ma)

        self.nhan_ket_qua = QLabel("")
        self.nhan_ket_qua.setWordWrap(True)
        layout.addWidget(self.nhan_ket_qua)
        self.nhan_trang_thai = QLabel()
        self.nhan_trang_thai.setWordWrap(True)
        layout.addWidget(self.nhan_trang_thai)
        self.nhan_ket_noi = QLabel()
        self.nhan_ket_noi.setWordWrap(True)
        layout.addWidget(self.nhan_ket_noi)

        hang_nut = QHBoxLayout()
        self.combo_dot = QComboBox()
        self.combo_dot.addItem("Đầu giờ", "dau_gio")
        self.combo_dot.addItem("Cuối giờ", "cuoi_gio")
        self.combo_dot.currentIndexChanged.connect(self.chon_dot)
        hang_nut.addWidget(self.combo_dot)

        self.nut_mo_dot = QPushButton("Mở lượt điểm danh")
        self.nut_mo_dot.clicked.connect(self.mo_dot)
        hang_nut.addWidget(self.nut_mo_dot)

        self.nut_xem_hang_cho = QPushButton("Xem hàng chờ")
        self.nut_xem_hang_cho.clicked.connect(self.xem_hang_cho)
        hang_nut.addWidget(self.nut_xem_hang_cho)

        self.nut_xac_nhan = QPushButton("Xác nhận và đóng lượt")
        self.nut_xac_nhan.clicked.connect(self.xac_nhan_dot)
        hang_nut.addWidget(self.nut_xac_nhan)
        layout.addLayout(hang_nut)

        self.nut_ket_thuc = QPushButton("Xem tổng kết")
        self.nut_ket_thuc.clicked.connect(self.ket_thuc)
        navigation = QHBoxLayout()
        self.nut_doi_ca = QPushButton("Đổi ca")
        self.nut_doi_ca.clicked.connect(lambda: self.chuyen_man_hinh("bat_dau_ca", None))
        self.nut_dang_xuat = QPushButton("Đăng xuất")
        self.nut_dang_xuat.clicked.connect(lambda: self.chuyen_man_hinh("dang_xuat", None))
        for button in (self.nut_ket_thuc, self.nut_doi_ca, self.nut_dang_xuat):
            navigation.addWidget(button)
        layout.addLayout(navigation)

    def co_tac_vu_dang_chay(self) -> bool:
        return self.gui_ma_worker is not None or self._action_worker is not None

    def _dat_thong_bao(self, loai: str, thong_diep: str):
        mau = MAU_PHAN_HOI.get(loai, MAU_PHAN_HOI["trung_tinh"])
        self.nhan_ket_qua.setStyleSheet(f"color: {mau}; font-weight: 600;")
        self.nhan_ket_qua.setText(thong_diep)

    def _hen_doc_ca(self, error):
        delay = self._read_backoff.delay_ms(error)
        self._read_retry.start(delay)
        self.nhan_ket_noi.setText(
            f"{self.nhan_ket_noi.text()} · Thử lại sau {(delay + 999) // 1000} giây")

    def dong_bo_ca(self):
        if (not self._timer.isActive() or self._read_retry.isActive()
                or self._status_worker or self.co_tac_vu_dang_chay()):
            return
        epoch = self._epoch
        started = monotonic()
        worker = ApiTaskWorker(self, api_client.lay_trang_thai_ca, self.ca_hoc_id)
        self._status_worker = worker

        def xong():
            self._status_worker = None
            worker.deleteLater()
            if not _kiem_tra_phien(self, worker.error) and self._timer.isActive():
                if epoch != self._epoch:
                    self.dong_bo_ca()
                else:
                    try:
                        age_ms = int((monotonic() - started) * 1000)
                        self._hien_ca(worker.result if age_ms < self._stale.interval() else None)
                    except (KeyError, TypeError, ValueError, AttributeError):
                        self._hien_ca(None)
                    if self._status is None:
                        self._hen_doc_ca(worker.error)
                    elif self._read_backoff.failures:
                        self._read_backoff.reset()
                        self._timer.start()
            _thong_bao_dong_neu_cho(self)

        worker.finished.connect(xong)
        worker.start()

    def _hien_ca(self, status, waiting=False):
        if status is None:
            self._stale.stop()
            connection = "Đang đồng bộ" if waiting else "Dữ liệu có thể đã cũ"
            text = ("Đang đồng bộ ca học…" if waiting else
                    "Chưa đồng bộ được ca học. Tạm dừng nhận điểm danh, đang thử lại…")
        else:
            if status["ca_hoc_id"] != self.ca_hoc_id:
                raise ValueError("Sai ca học")
            labels = {"chua_mo": "chưa mở", "mo": "đang mở", "dong": "đã đóng"}
            parts = []
            for key, name in (("dau_gio", "Đầu giờ"), ("cuoi_gio", "Cuối giờ")):
                dot = status["cac_dot"][key]
                if dot["trang_thai"] == "mo" and not dot["mo_luc"]:
                    raise ValueError("Thiếu thời điểm mở")
                parts.append(f"{name} {labels[dot['trang_thai']]} · {dot['so_cho']} chờ xác nhận")
            text = "   |   ".join(parts) if not status["da_chot"] else "Ca học đã chốt đủ hai lượt."
            connection = "Đã kết nối"
            self._last_sync = datetime.now().strftime("%H:%M:%S")
            self._stale.start()
        if self._last_sync:
            connection += f" · Đồng bộ gần nhất lúc {self._last_sync}"
        self.nhan_ket_noi.setText(connection)
        self.nhan_trang_thai.setText(text)
        self._status = status
        if status and self._restore_round:
            self._restore_round = False
            active = [key for key, dot in status["cac_dot"].items() if dot["trang_thai"] == "mo"]
            if len(active) == 1:
                self.combo_dot.setCurrentIndex(self.combo_dot.findData(active[0]))
                self._dat_thong_bao("trung_tinh", f"Đã tiếp tục lượt {self.combo_dot.currentText().lower()}.")
        self.combo_dot.setEnabled(not self._restore_round)
        self.chon_dot()
        if status and self._pending_action:
            key, action, prior = self._pending_action
            dot = status["cac_dot"][key]
            name = "đầu giờ" if key == "dau_gio" else "cuối giờ"
            state = dot["trang_thai"]
            matched = (state == "mo" and dot["mo_luc"] != prior if action == "mo"
                       else state == "dong" and dot["mo_luc"] == prior)
            message = f"Đã đối chiếu với máy chủ. Lượt {name} {labels[state]}."
            if not matched:
                message += " Chưa xác nhận được thao tác vừa gửi. Hãy kiểm tra trước khi tiếp tục."
            self._dat_thong_bao("thanh_cong" if matched else "trung_tinh", message)
            self._pending_action = None

    def dung_dong_bo(self):
        self._timer.stop()
        self._read_retry.stop()
        self._read_backoff.reset()
        self._last_sync = None
        self._pending_action = None
        self._epoch += 1
        self._hien_ca(None, waiting=True)

    def vao_man_hinh(
        self,
        ca_hoc_id: int | str,
        camera_id: int | None = 0,
        offline: bool = False,
        offline_store: LocalAttendanceStore | None = None,
    ):
        self.roi_ca()
        self.ca_hoc_id = ca_hoc_id
        self.camera_id = camera_id
        self.offline = bool(offline)
        self._restore_round = not self.offline
        self.combo_dot.setEnabled(self.offline)
        self.combo_dot.setCurrentIndex(0)
        if self.offline:
            self.nhan_ket_noi.setText("Ngoại tuyến · SQLite")
            self.nhan_trang_thai.setText("Chọn lượt để ghi điểm danh trên máy.")
            self.chon_dot()
        else:
            self._timer.start()
            self.dong_bo_ca()
        self.offline_store = offline_store if self.offline else None
        self._offline_core = None
        self.loai_dot = self.combo_dot.currentData()
        self.cac_khuon_mat_hien_tai = []
        self._dat_thong_bao("trung_tinh", "")
        self.ma_sv.clear()
        self.banner_offline.setVisible(self.offline)
        self.nut_mo_dot.setVisible(not self.offline)
        self.nut_xac_nhan.setVisible(not self.offline)
        self.nut_xem_hang_cho.setText("Xem bản ghi cục bộ" if self.offline else "Xem hàng chờ")
        self.nut_ket_thuc.setText("Quay lại màn chọn ca" if self.offline else "Kết thúc ca")

        effective_cam = camera_id
        if self.offline and effective_cam is not None:
            has_students = bool(self.offline_store and self.offline_store.cache_summary()["students"] > 0)
            if not has_students:
                effective_cam = None
                self._dat_thong_bao(
                    "anh_loi",
                    "Chưa có mẫu khuôn mặt trong SQLite (chỉ có danh sách ca). Đã chuyển sang Nhập mã sinh viên ngoại tuyến.",
                )

        self.ma_sv.setVisible(effective_cam is None)
        self.nut_gui_ma.setVisible(effective_cam is None)
        self.nhan_camera.setVisible(effective_cam is not None)
        if effective_cam is None:
            self.worker = None
            self.ma_sv.setFocus()
            return
        if self.offline:
            self._offline_core = LocalAttendanceCore(self.offline_store)
        self.worker = CameraWorker(ca_hoc_id, None, camera_id=effective_cam)
        self._scan_round = None
        self.chon_dot()
        self.worker.khung_hinh_moi.connect(self.cap_nhat_khung_hinh)
        self.worker.ket_qua_diem_danh.connect(self.cap_nhat_ket_qua)
        self.worker.loi.connect(self._xu_ly_loi_worker)
        self.worker.het_phien.connect(self._het_phien_camera)
        self.worker.start()

    def _het_phien_camera(self, error):
        _kiem_tra_phien(self, error)

    def _xu_ly_loi_worker(self, msg: str):
        if self.sender() is not None and self.sender() is not self.worker:
            return
        self.cac_khuon_mat_hien_tai = []
        loai, thong_diep = phan_loai_phan_hoi_quet(None, loi=msg)
        self._dat_thong_bao(loai, thong_diep)

    def cap_nhat_khung_hinh(self, jpeg_bytes: bytes):
        if self.sender() is not None and self.sender() is not self.worker:
            return
        image = QImage()
        image.loadFromData(jpeg_bytes)

        painter = QPainter(image)
        but_xanh = QPen(QColor("#2f9e44"), 3)   # nhận diện thành công (chap_nhan)
        but_cam = QPen(QColor("#d97706"), 3)    # ảnh mờ / chưa rõ
        but_do = QPen(QColor("#e03131"), 3)     # từ chối hoặc không xác định
        phong_chu = QFont()
        phong_chu.setPointSize(14)
        painter.setFont(phong_chu)

        for mat in self.cac_khuon_mat_hien_tai:
            bbox = mat.get("bbox")
            if not bbox:
                continue
            x1, y1, x2, y2 = bbox
            dat_yeu_cau = mat.get("nhan_dien", False)
            if dat_yeu_cau:
                painter.setPen(but_xanh)
                nhan = mat["ho_ten"]
            elif mat.get("ket_qua") in ("kiem_tra_song", "nhieu_mat", "khong_dat_pad", "khong_ro_danh_tinh"):
                painter.setPen(but_cam)
                nhan = mat["message"]
            elif mat.get("ket_qua") in MA_LOI_ANH:
                painter.setPen(but_cam)
                nhan = "Ảnh mờ / chưa rõ"
            else:
                painter.setPen(but_do)
                nhan = "Không xác nhận được"
            painter.drawRect(x1, y1, x2 - x1, y2 - y1)
            painter.drawText(x1, max(y1 - 8, 14), nhan)

        painter.end()

        pixmap = QPixmap.fromImage(image)
        self.nhan_camera.setPixmap(
            pixmap.scaled(640, 360, Qt.AspectRatioMode.KeepAspectRatio)
        )

    def cap_nhat_ket_qua(self, ket_qua: dict):
        if self.sender() is not None and self.sender() is not self.worker:
            return
        cac_mat = ket_qua.get("ket_qua", [])
        self.cac_khuon_mat_hien_tai = cac_mat
        loai, thong_diep = phan_loai_phan_hoi_quet(ket_qua)
        self._dat_thong_bao(loai, thong_diep)

    def gui_ma(self):
        if self.co_tac_vu_dang_chay() or not self._scan_round:
            return
        ma_sv = self.ma_sv.text().strip()
        if not ma_sv:
            self._dat_thong_bao("anh_loi", "Vui lòng nhập mã sinh viên.")
            return
        if self.offline:
            if self.offline_store is None:
                self._dat_thong_bao("loi_he_thong", "Chưa khởi tạo bộ nhớ đệm SQLite.")
                return
            ca_id, loai = self.ca_hoc_id, self.loai_dot

            def ghi_xong(result):
                nhan = "Đã ghi cục bộ trước đó" if result["da_co_trong_hang_cho"] else "Đã ghi cục bộ (chờ đồng bộ)"
                self._dat_thong_bao("thanh_cong", f"[Offline] {nhan}: {result['ho_ten']}")
                self.ma_sv.clear()
                self.ma_sv.setFocus()

            self._chay_hanh_dong_dot(
                "Đang lưu mã điểm danh vào SQLite…",
                lambda store=self.offline_store: store.record_attendance_by_code(ca_id, ma_sv, loai_dot=loai),
                ghi_xong,
                "Không lưu được bản ghi ngoại tuyến",
            )
            return
        self._dat_thong_bao("trung_tinh", "Đang gửi mã điểm danh…")
        # Giữ nguyên ca và lượt trong lúc chờ phản hồi.
        self.setEnabled(False)
        self._epoch += 1
        self.gui_ma_worker = GuiMaWorker(self, self.ca_hoc_id, self.loai_dot, ma_sv, self._scan_round[1])
        self.gui_ma_worker.finished.connect(self.gui_ma_xong)
        self.gui_ma_worker.start()

    def gui_ma_xong(self):
        worker = self.gui_ma_worker
        self.gui_ma_worker = None
        worker.deleteLater()
        self.setEnabled(True)
        if _kiem_tra_phien(self, worker.error) or not self._timer.isActive():
            _thong_bao_dong_neu_cho(self)
            return
        self.dong_bo_ca()
        self._dat_thong_bao("thanh_cong" if worker.success else "tu_choi", worker.message)
        if worker.success:
            self.ma_sv.clear()
        self.ma_sv.setFocus()
        if self.dong_sau_khi_gui:
            self.window().close()
        else:
            _thong_bao_dong_neu_cho(self)

    def _chay_hanh_dong_dot(self, trang_thai_cho: str, fn, on_ok, tieu_de_loi: str, action=None):
        if self.co_tac_vu_dang_chay():
            return
        self._epoch += 1
        if not self.offline:
            self._hien_ca(None, waiting=True)
        self._dat_thong_bao("trung_tinh", trang_thai_cho)
        self.setEnabled(False)
        worker = ApiTaskWorker(self, fn)
        self._action_worker = worker

        def xong():
            self._action_worker = None
            worker.deleteLater()
            self.setEnabled(True)
            if self.dong_sau_khi_gui or getattr(self.window(), "_cho_dong", False):
                _thong_bao_dong_neu_cho(self)
                return
            if _kiem_tra_phien(self, worker.error) or (not self.offline and not self._timer.isActive()):
                return
            if not self.offline:
                if isinstance(worker.error, RoundOutcomeUnknown) and worker.error.seconds:
                    self._hien_ca(None)
                    self._hen_doc_ca(worker.error)
                else:
                    self.dong_bo_ca()
            if action and isinstance(worker.error, RoundConflict):
                self._dat_thong_bao("trung_tinh", f"Thao tác bị từ chối. {worker.error}")
                return
            if action and isinstance(worker.error, RoundOutcomeUnknown):
                self._pending_action = action
                self._dat_thong_bao("trung_tinh", "Chưa nhận được kết quả. Đang kiểm tra lại với máy chủ…")
                return
            if worker.error is not None:
                self._dat_thong_bao("loi_he_thong", f"{tieu_de_loi}: {worker.error}")
                QMessageBox.critical(self, tieu_de_loi, str(worker.error))
                return
            on_ok(worker.result)

        worker.finished.connect(xong)
        worker.start()

    def chon_dot(self):
        previous = self.loai_dot
        self.loai_dot = self.combo_dot.currentData()
        if self.offline:
            self.nut_gui_ma.setEnabled(True)
            self.ma_sv.setEnabled(True)
            self.nut_xem_hang_cho.setEnabled(True)
            self._scan_round = (self.loai_dot, None)
            if previous != self.loai_dot:
                self.nhan_ket_qua.clear()
                self.ma_sv.clear()
                self.cac_khuon_mat_hien_tai = []
            if self.worker and self._offline_core:
                core, round_name = self._offline_core, self.loai_dot
                self.worker.dat_luot(lambda sid, frame: core.process_frame_base64(
                    sid, frame, loai_dot=round_name))
            return
        dot = self._status["cac_dot"][self.loai_dot] if self._status else {}
        available = bool(self._status and not self._status["da_chot"])
        opened = available and dot.get("trang_thai") == "mo"
        self.nut_mo_dot.setEnabled(available and not opened)
        self.nut_xem_hang_cho.setEnabled(dot.get("trang_thai") in ("mo", "dong"))
        self.nut_xac_nhan.setEnabled(opened)
        self.nut_gui_ma.setEnabled(opened)
        self.ma_sv.setEnabled(opened)
        current = (self.loai_dot, dot["mo_luc"]) if opened else None
        if previous != self.loai_dot or (self._scan_round and current != self._scan_round):
            self.nhan_ket_qua.clear()
        if previous != self.loai_dot:
            self.ma_sv.clear()
        if current != self._scan_round:
            self._scan_round = current
            self.cac_khuon_mat_hien_tai = []
            if opened and self.camera_id is None:
                self.ma_sv.setFocus()
            if self.worker:
                callback = None
                if current:
                    def callback(session_id, frame):
                        return api_client.goi_diem_danh(session_id, frame, *current)
                self.worker.dat_luot(callback)

    def mo_dot(self):
        if not self.nut_mo_dot.isEnabled():
            return
        opened = self._status["cac_dot"][self.loai_dot]["mo_luc"] or ""
        ten_dot = self.combo_dot.currentText().lower()
        ca_id, loai = self.ca_hoc_id, self.loai_dot
        self._chay_hanh_dong_dot(
            f"Đang mở lượt {ten_dot}…",
            lambda: api_client.mo_dot_diem_danh(ca_id, loai, mo_luc=opened),
            lambda _: self._dat_thong_bao("thanh_cong", f"Đã mở lượt {ten_dot}."),
            "Không thể mở lượt",
            action=(loai, "mo", opened),
        )

    def xem_hang_cho(self):
        ca_id, loai = self.ca_hoc_id, self.loai_dot
        if self.offline:
            if self.offline_store is None:
                return

            def hien_cuc_bo(danh_sach):
                self._dat_thong_bao("trung_tinh", "")
                noi_dung = "\n".join(
                    f"{sv['ma_sv']} - {sv['ho_ten']} [{sv['sync_status']}]"
                    for sv in danh_sach
                )
                QMessageBox.information(
                    self,
                    "Bản ghi cục bộ (SQLite)",
                    noi_dung or "Chưa có bản ghi nào trong lượt này trên SQLite.",
                )

            self._chay_hanh_dong_dot(
                "Đang đọc bản ghi cục bộ…",
                lambda store=self.offline_store: store.get_attendance(ca_id, loai_dot=loai),
                hien_cuc_bo,
                "Không đọc được SQLite cục bộ",
            )
            return

        def hien_hang_cho(danh_sach):
            self._dat_thong_bao("trung_tinh", "")
            noi_dung = "\n".join(
                f"{sv['ma_sv']} - {sv['ho_ten']} [{sv.get('trang_thai', 'cho_xac_nhan')}]"
                for sv in danh_sach
            )
            QMessageBox.information(
                self, "Hàng chờ điểm danh", noi_dung or "Chưa có sinh viên trong hàng chờ."
            )

        self._chay_hanh_dong_dot(
            "Đang tải hàng chờ điểm danh…",
            lambda: api_client.lay_hang_cho_diem_danh(ca_id, loai),
            hien_hang_cho,
            "Không tải được hàng chờ",
        )

    def xac_nhan_dot(self):
        if not self._scan_round:
            return
        opened = self._scan_round[1]
        ten_dot = self.combo_dot.currentText().lower()
        ca_id, loai = self.ca_hoc_id, self.loai_dot
        self._chay_hanh_dong_dot(
            f"Đang xác nhận và đóng lượt {ten_dot}…",
            lambda: api_client.xac_nhan_dot_diem_danh(ca_id, loai, opened),
            lambda kq: self._dat_thong_bao(
                "thanh_cong", f"Đã xác nhận {kq['xac_nhan']} sinh viên trong lượt {ten_dot}."
            ),
            "Không thể xác nhận lượt",
            action=(loai, "dong", opened),
        )

    def roi_ca(self):
        self.offline = False
        self.dung_dong_bo()
        if self.worker:
            self.worker.dung_lai()
            self.worker.wait()
            self.worker = None
        self._offline_core = None
        self.offline_store = None
        self.ma_sv.clear()
        self.nhan_camera.clear()
        self.nhan_ket_qua.clear()
        self.cac_khuon_mat_hien_tai = []
        self.ca_hoc_id = None

    def ket_thuc(self):
        if self.co_tac_vu_dang_chay():
            return
        self.chuyen_man_hinh("bat_dau_ca_offline" if self.offline else "tong_ket", self.ca_hoc_id)


def csv_text(value):
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


class ManHinhTongKet(QWidget):
    def __init__(self, chuyen_man_hinh):
        super().__init__()
        self.chuyen_man_hinh = chuyen_man_hinh
        self._tac_vu_dang_chay: set[QThread] = set()
        self._load_seq = 0
        self.ca_hoc_id = None
        layout = QVBoxLayout(self)

        self.nhan_tieu_de = QLabel("Tổng kết")
        layout.addWidget(self.nhan_tieu_de)

        self.cot = ["Mã SV", "Họ tên", "Đầu giờ", "Cuối giờ", "Trạng thái"]
        self.bang = QTableWidget(0, len(self.cot))
        self.bang.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.bang.setHorizontalHeaderLabels(self.cot)
        layout.addWidget(self.bang)
        self.xuat = QPushButton("Xuất CSV")
        self.xuat.clicked.connect(self.xuat_csv)
        layout.addWidget(self.xuat)

        nut_quay_lai = QPushButton("Về màn hình bắt đầu")
        nut_quay_lai.clicked.connect(self.quay_lai)
        layout.addWidget(nut_quay_lai)

    def co_tac_vu_dang_chay(self) -> bool:
        return bool(self._tac_vu_dang_chay)

    def quay_lai(self):
        self._load_seq += 1
        self.chuyen_man_hinh("bat_dau_ca", None)

    def vao_man_hinh(self, ca_hoc_id: int):
        self.ca_hoc_id = ca_hoc_id
        self._load_seq += 1
        seq = self._load_seq
        self.bang.setRowCount(0)
        self.xuat.setEnabled(False)
        self.nhan_tieu_de.setText(f"Ca học #{ca_hoc_id} | Đang tải kết quả…")

        worker = ApiTaskWorker(self, api_client.lay_ket_qua_diem_danh, ca_hoc_id)
        self._tac_vu_dang_chay.add(worker)

        def xong():
            self._tac_vu_dang_chay.discard(worker)
            worker.deleteLater()
            if getattr(self.window(), "_cho_dong", False):
                _thong_bao_dong_neu_cho(self)
                return
            if _kiem_tra_phien(self, worker.error) or seq != self._load_seq:
                return
            if worker.error is not None:
                self.nhan_tieu_de.setText(f"Ca học #{ca_hoc_id} | Không tải được kết quả")
                QMessageBox.warning(self, "Lỗi API", f"Không thể tải kết quả điểm danh: {worker.error}")
                return
            du_lieu = worker.result
            if du_lieu.get("da_chot"):
                vang = sum(sv["trang_thai"] == "vang" for sv in du_lieu["danh_sach"])
                self.nhan_tieu_de.setText(
                    f"Ca #{ca_hoc_id} | Có mặt {du_lieu['so_luong'] - vang} | Vắng {vang}")
                self.xuat.setEnabled(True)
            else:
                self.nhan_tieu_de.setText(f"Ca #{ca_hoc_id} | Kết quả tạm thời")
            self.bang.setRowCount(len(du_lieu["danh_sach"]))
            for hang, sv in enumerate(du_lieu["danh_sach"]):
                self.bang.setItem(hang, 0, QTableWidgetItem(sv["ma_sv"]))
                self.bang.setItem(hang, 1, QTableWidgetItem(sv["ho_ten"]))
                for i, moc in enumerate(("dau_gio", "cuoi_gio"), 2):
                    self.bang.setItem(hang, i, QTableWidgetItem("Có" if sv.get(moc) else "-"))
                nhan = {"co_mat": "Có mặt", "vang": "Vắng", "tre": "Trễ", "cho_chot": "Chờ chốt"}
                self.bang.setItem(hang, 4, QTableWidgetItem(nhan.get(sv["trang_thai"], sv["trang_thai"])))
            self.bang.resizeColumnsToContents()

        worker.finished.connect(xong)
        worker.start()

    def xuat_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Xuất CSV", f"ca_{self.ca_hoc_id}.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(["Ca học", *self.cot])
                for row in range(self.bang.rowCount()):
                    cells = [self.bang.item(row, i).text() for i in range(len(self.cot))]
                    for i in (0, 1):
                        cells[i] = csv_text(cells[i])
                    writer.writerow([self.ca_hoc_id, *cells])
        except OSError as e:
            QMessageBox.warning(self, "Không thể xuất CSV", str(e))


class ManHinhVaiTro(QWidget):
    def __init__(self, vao_lop, vao_offline=None):
        super().__init__()
        self.vao_lop = vao_lop
        self.vao_offline = vao_offline
        self._login_worker = None
        self.setObjectName("vaiTro")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet("""
            QWidget#vaiTro { background: #f1f6fc; }
            QLabel { color: #455670; font: 15px 'Segoe UI'; }
            QLabel#brand { color: #145baf; font: bold 14px 'Segoe UI'; letter-spacing: 2px; }
            QLabel#title { color: #132c4c; font: bold 30px 'Segoe UI'; }
            QPushButton { background: white; color: #174678; border: 2px solid #d7e3f1;
                border-radius: 16px; font: bold 19px 'Segoe UI'; padding: 14px; }
            QPushButton#student { color: #09685e; border-color: #bfdfd9; }
            QPushButton:hover, QPushButton:focus { background: #e2eeff; border-color: #286ad1; }
            QPushButton#student:hover, QPushButton#student:focus {
                background: #dff7f1; border-color: #138879; }
            QPushButton#primary { background: #175eb9; color: white; font-size: 16px; }
            QPushButton#primary:hover { background: #10488f; }
            QPushButton#back { background: transparent; border: none; font-size: 15px; }
            QPushButton#back:hover, QPushButton#back:focus { color: #1268d5; }
            QLineEdit { background: white; color: #132c4c; padding: 12px;
                border: 1px solid #b4c7de; border-radius: 8px; font-size: 16px; }
            QLineEdit:focus { border-color: #175eb9; }
            QLabel#error { color: #ac3131; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 32, 36, 32)
        layout.setSpacing(14)
        layout.addStretch()
        brand = QLabel("FACE ID   /   ĐIỂM DANH")
        brand.setObjectName("brand")
        layout.addWidget(brand, alignment=Qt.AlignmentFlag.AlignCenter)
        self.title = QLabel()
        self.title.setObjectName("title")
        layout.addWidget(self.title, alignment=Qt.AlignmentFlag.AlignCenter)
        self.pages = QStackedWidget()
        self.pages.setMinimumWidth(540)
        self.pages.setMaximumWidth(620)
        layout.addWidget(self.pages)
        layout.setAlignment(self.pages, Qt.AlignmentFlag.AlignHCenter)

        choices = QWidget()
        row = QHBoxLayout(choices)
        row.setSpacing(18)
        self.teacher = QPushButton("Giảng viên")
        self.student = QPushButton("Sinh viên")
        self.student.setObjectName("student")
        for button, caption in [(self.teacher, "Quản lý ca và xem kết quả"),
                                (self.student, "Hướng dẫn điểm danh tại lớp")]:
            column = QVBoxLayout()
            button.setMinimumHeight(108)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            column.addStretch()
            column.addWidget(button)
            note = QLabel(caption)
            note.setWordWrap(True)
            note.setMinimumHeight(44)
            note.setAlignment(Qt.AlignmentFlag.AlignCenter)
            column.addWidget(note)
            column.addStretch()
            row.addLayout(column, 1)
        self.pages.addWidget(choices)

        login = QWidget()
        form = QVBoxLayout(login)
        self.email = QLineEdit()
        self.email.setPlaceholderText("Email giảng viên")
        self.password = QLineEdit()
        self.password.setPlaceholderText("Mật khẩu")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.submit = QPushButton("Đăng nhập")
        self.submit.setObjectName("primary")
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setObjectName("error")
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        for widget in (self.email, self.password, self.submit, self.error):
            form.addWidget(widget)
        self.pages.addWidget(login)

        guide = QLabel(
            "<b>1. Chờ giảng viên mở lượt</b><br>Kiểm tra đúng lớp và ca học trên máy điểm danh."
            "<p><b>2. Điểm danh tại máy của lớp</b><br>Nhập mã sinh viên và nhấn Enter, "
            "hoặc nhìn vào camera theo phương thức giảng viên đã chọn.</p>"
            "<b>3. Kiểm tra kết quả</b><br>Chờ xác nhận và nhớ điểm danh cả đầu giờ lẫn cuối giờ.")
        guide.setWordWrap(True)
        guide.setMargin(12)
        self.pages.addWidget(guide)
        self.back = QPushButton("←  Chọn lại vai trò")
        self.back.setObjectName("back")
        layout.addWidget(self.back, alignment=Qt.AlignmentFlag.AlignCenter)
        self.nut_offline = QPushButton("Chế độ ngoại tuyến (Offline SQLite)")
        self.nut_offline.setObjectName("back")
        self.nut_offline.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.nut_offline, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()
        self.teacher.clicked.connect(self.mo_giang_vien)
        self.student.clicked.connect(lambda: self.hien(2))
        self.back.clicked.connect(lambda: self.hien(0))
        self.nut_offline.clicked.connect(self.mo_offline)
        self.submit.clicked.connect(self.dang_nhap)
        self.password.returnPressed.connect(self.dang_nhap)
        self.email.returnPressed.connect(self.password.setFocus)
        self.hien(0)

    def mo_offline(self):
        if callable(self.vao_offline):
            self.vao_offline()

    def co_tac_vu_dang_chay(self) -> bool:
        return self._login_worker is not None

    def hien(self, index):
        self.password.clear()
        self.email.clear()
        self.error.clear()
        self.title.setText(("Bạn là ai?", "Đăng nhập giảng viên", "Điểm danh dành cho sinh viên")[index])
        self.pages.setCurrentIndex(index)
        self.back.setVisible(index != 0)
        self.nut_offline.setVisible(index == 0 and callable(self.vao_offline))
        (self.teacher, self.email, self.back)[index].setFocus()

    def mo_giang_vien(self):
        if USE_MOCK:
            self.vao_lop()
        else:
            self.hien(1)

    def _dat_trang_thai_dang_nhap(self, dang_chay: bool):
        for widget in (self.email, self.password, self.submit, self.back):
            widget.setEnabled(not dang_chay)
        self.submit.setText("Đang đăng nhập…" if dang_chay else "Đăng nhập")

    def dang_nhap(self):
        if self._login_worker is not None:
            return
        email = self.email.text().strip()
        password = self.password.text()
        if not email or not password:
            self.error.setText("Vui lòng nhập email và mật khẩu.")
            return
        self.password.clear()
        self.error.clear()
        self._dat_trang_thai_dang_nhap(True)

        def thuc_hien_dang_nhap():
            api_client.dang_nhap(email, password)
            try:
                return api_client.lay_danh_sach_lop()
            except Exception:
                if not USE_MOCK:
                    api_client.dang_xuat()
                raise

        worker = ApiTaskWorker(self, thuc_hien_dang_nhap, creates_session=True)
        self._login_worker = worker

        def xong():
            self._login_worker = None
            worker.deleteLater()
            self._dat_trang_thai_dang_nhap(False)
            if getattr(self.window(), "_cho_dong", False):
                _thong_bao_dong_neu_cho(self)
                return
            if worker.error is not None:
                self.error.setText(str(worker.error))
                self.password.setFocus()
                return
            self.vao_lop(worker.result)

        worker.finished.connect(xong)
        worker.start()


class QuanLyPhien(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("Phiên điểm danh của tôi")
        self.resize(660, 490)
        layout = QVBoxLayout(self)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.devices = QComboBox()
        layout.addWidget(self.devices)
        buttons = QHBoxLayout()
        self.refresh = QPushButton("Tải lại")
        self.revoke = QPushButton("Đăng xuất thiết bị đã chọn")
        self.refresh.clicked.connect(lambda: window.tai_phien())
        self.revoke.clicked.connect(self.confirm)
        self.devices.currentIndexChanged.connect(self.selection)
        buttons.addWidget(self.refresh)
        buttons.addWidget(self.revoke)
        layout.addLayout(buttons)
        layout.addWidget(QLabel("Nhật ký phiên điểm danh · 30 sự kiện gần nhất"))
        self.history = QListWidget()
        layout.addWidget(self.history)
        self.reset()

    def reset(self):
        self.devices.clear()
        self.history.clear()
        self.summary.setText("Đang kiểm tra phiên…")
        self.revoke.setEnabled(False)

    def selection(self):
        self.revoke.setEnabled(bool(self.devices.currentData()) and self.refresh.isEnabled())

    def confirm(self):
        target = self.devices.currentData()
        if not target:
            return
        message = (f"{self.devices.currentText()}\n\nĐăng xuất phiên này khỏi ứng dụng điểm danh? "
                   "Dữ liệu điểm danh đã ghi sẽ được giữ nguyên.")
        if QMessageBox.question(self, "Xác nhận đăng xuất từ xa", message,
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            if self.isVisible() and self.devices.findData(target) >= 0:
                self.parent().tai_phien(target)

    def display(self, data):
        def local(value):
            return datetime.fromisoformat(value).astimezone().strftime("%d/%m/%Y %H:%M:%S")
        selected = self.devices.currentData()
        self.reset()
        recent = sum(item["recent"] for item in data["sessions"])
        self.summary.setText(f"{recent} phiên hoạt động trong 2 phút qua. Mỗi lần đăng nhập có một mã riêng. "
                             "Phiên mất tín hiệu 24 giờ vẫn có thể kết nối lại nếu còn quyền.")
        for item in data["sessions"]:
            state = "Máy này" if item["current"] else ("Gần đây" if item["recent"] else "Không hoạt động gần đây")
            if item.get("idle"):
                state = "Mất tín hiệu từ 24 giờ"
            label = f"{state} · {item['platform']} · {item['id'][:8]} · {local(item['seen'])}"
            self.devices.addItem(label, None if item["current"] else item["id"])
        self.devices.setCurrentIndex(max(0, self.devices.findData(selected)))
        labels = {"login": "Bắt đầu phiên", "logout": "Đăng xuất", "revoke": "Đăng xuất từ xa",
                  "auth_end": "Phiên Auth đã kết thúc"}
        for event in data["events"]:
            actor = f" từ {event['actor'][:8]}" if event["action"] == "revoke" else ""
            self.history.addItem(f"{local(event['at'])} · {labels[event['action']]} · "
                                 f"{event['platform']} · {event['id'][:8]}{actor}")
        self.selection()
        return recent


class CuaSoChinh(QMainWindow):
    def __init__(self, debug: bool = DEBUG):
        super().__init__()
        self.debug = debug
        self._cho_dong = False

        tieu_de = "Hệ thống điểm danh khuôn mặt"
        if USE_MOCK:
            tieu_de += " [MOCK DEMO]"
        elif self.debug:
            tieu_de += " [Chế độ Development]"
        self.setWindowTitle(tieu_de)
        self.resize(800, 600)

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self._offline_store = None
        self._offline_scope = None

        self.vai_tro = ManHinhVaiTro(self.vao_lop, vao_offline=self.vao_che_do_offline if USE_MOCK else None)
        self.stack.addWidget(self.vai_tro)
        self.man_bat_dau = ManHinhBatDauCa(self.chuyen_man_hinh, debug=self.debug)
        self.man_bat_dau.offline_store_getter = self.lay_offline_store
        self.man_diem_danh = ManHinhDiemDanhLive(self.chuyen_man_hinh)
        self.man_tong_ket = ManHinhTongKet(self.chuyen_man_hinh)

        self.stack.addWidget(self.man_bat_dau)
        self.stack.addWidget(self.man_diem_danh)
        self.stack.addWidget(self.man_tong_ket)

        self.doi_vai_tro = QPushButton("Chọn lại vai trò" if USE_MOCK else "Đăng xuất và chọn lại vai trò")
        self.doi_vai_tro.clicked.connect(self.ve_trang_chu)
        self.man_bat_dau.layout().addWidget(self.doi_vai_tro)
        self.phien = QuanLyPhien(self)
        self._device_worker = None
        self._logout_workers = set()
        self._session_buttons = []
        self._monitor = QTimer(self)
        self._monitor.setInterval(1000)
        self._monitor.timeout.connect(self._tick_session)
        self._deadline = QTimer(self)
        self._deadline.setSingleShot(True)
        self._deadline.setTimerType(Qt.TimerType.PreciseTimer)
        self._deadline.timeout.connect(self._tick_session)
        self._session_backoff = ReadBackoff()
        self._session_retry_at = 0
        self._session_retry = QTimer(self)
        self._session_retry.setSingleShot(True)
        self._session_retry.setTimerType(Qt.TimerType.PreciseTimer)
        self._session_retry.timeout.connect(self._tick_session)
        self._last_verified = self._last_check = 0
        if not USE_MOCK:
            for screen in (self.man_bat_dau, self.man_diem_danh, self.man_tong_ket):
                button = QPushButton("Phiên đăng nhập")
                button.clicked.connect(self.mo_phien)
                screen.layout().addWidget(button)
                self._session_buttons.append(button)

    def _session_caption(self, text):
        for button in self._session_buttons:
            button.setText(text)

    def mo_phien(self):
        self.phien.show()
        self.tai_phien()

    def _start_monitor(self):
        if not USE_MOCK and hasattr(api_client, "session_key") and api_client.session_key() and not self._monitor.isActive():
            self._mark_verified()
            self._last_check = 0
            self._session_backoff.reset()
            self._session_retry_at = 0
            self._monitor.start()
            self.tai_phien()

    def _mark_verified(self):
        self._last_verified = monotonic()
        self._deadline.start(60_000)

    def _session_expired(self):
        if self._monitor.isActive() and monotonic() - self._last_verified >= 60:
            self.het_phien("Không xác minh được phiên trong 60 giây. Vui lòng đăng nhập lại.")
            return True
        return False

    def _tick_session(self):
        if not self._monitor.isActive() or self._session_expired():
            return
        now = monotonic()
        if now >= (self._session_retry_at or self._last_check + 15):
            self.tai_phien()

    def tai_phien(self, target=None):
        key = api_client.session_key()
        if not key or self._device_worker or self._cho_dong or self._session_expired():
            return
        if not target and monotonic() < self._session_retry_at:
            return
        self._last_check = monotonic()
        self.phien.refresh.setEnabled(False)
        self.phien.revoke.setEnabled(False)
        worker = ApiTaskWorker(self, api_client.devices, key, target)
        self._device_worker = worker

        def done():
            self._device_worker = None
            worker.deleteLater()
            self.phien.refresh.setEnabled(True)
            if self._cho_dong:
                _thong_bao_dong_neu_cho(self)
                return
            if _kiem_tra_phien(self, worker.error) or key != api_client.session_key():
                return
            # A queued reply can reach Qt before a delayed timer event.
            if self._session_expired():
                return
            try:
                if sum(item["current"] is True for item in worker.result["sessions"]) != 1:
                    raise ValueError("Không xác định được phiên hiện tại")
                recent = self.phien.display(worker.result)
            except (TypeError, ValueError, KeyError, AttributeError):
                delay = self._session_backoff.delay_ms(worker.error)
                self._session_retry_at = monotonic() + delay / 1000
                self._session_retry.start(delay)
                self.phien.reset()
                self.phien.summary.setText(f"Chưa xác minh được phiên. Thử lại sau {(delay + 999) // 1000} giây.")
                self._session_caption("Chưa xác minh được phiên · Tải lại")
                return
            self._mark_verified()
            self._session_retry.stop()
            self._session_backoff.reset()
            self._session_retry_at = 0
            self._session_caption(f"Phiên đăng nhập · {recent} phiên gần đây" if recent > 1 else "Phiên đăng nhập")

        worker.finished.connect(done)
        worker.start()

    def _co_tac_vu_dang_chay(self) -> bool:
        return bool(self._device_worker or self._logout_workers or self.man_diem_danh._status_worker) or any(
            man.co_tac_vu_dang_chay()
            for man in (self.vai_tro, self.man_bat_dau, self.man_diem_danh, self.man_tong_ket)
        )

    def _thu_dong_neu_dang_cho(self):
        if self._cho_dong and not self._co_tac_vu_dang_chay():
            self.close()

    def vao_lop(self, danh_sach_lop=None):
        if not USE_MOCK:
            self._offline_store = None
            self._offline_scope = api_client.offline_scope()
        self._start_monitor()
        if danh_sach_lop is not None:
            self.man_bat_dau.nap_danh_sach_lop(danh_sach_lop)
            self.vai_tro.hien(0)
            self.stack.setCurrentWidget(self.man_bat_dau)
            return

        def sau_khi_tai(ok: bool):
            if ok:
                self.vai_tro.hien(0)
                self.stack.setCurrentWidget(self.man_bat_dau)
            elif not USE_MOCK:
                api_client.dang_xuat()

        self.man_bat_dau.tai_danh_sach_lop(on_done=sau_khi_tai)

    def het_phien(self, reason):
        self._xoa_phien()
        self.vai_tro.hien(1)
        self.vai_tro.error.setText(reason)

    def ve_trang_chu(self):
        if self.man_diem_danh.co_tac_vu_dang_chay():
            return
        if self.man_bat_dau._lop_worker or self.man_bat_dau._export_worker or self.man_bat_dau._offline_worker:
            self.man_bat_dau.nhan_trang_thai.setText("Vui lòng đợi tác vụ đang chạy hoàn tất rồi đăng xuất.")
            return
        notify = api_client.logout_request() if self._monitor.isActive() else None
        self._xoa_phien()
        self.vai_tro.hien(0)
        if notify:
            worker = ApiTaskWorker(self, notify)
            self._logout_workers.add(worker)
            def done():
                self._logout_workers.discard(worker)
                worker.deleteLater()
                if worker.error and not self._cho_dong and not api_client.session_key():
                    QMessageBox.warning(self, "Đã đăng xuất trên máy",
                                        "Chưa xác nhận được với máy chủ. Có thể thu hồi phiên này sau khi đăng nhập lại.")
                _thong_bao_dong_neu_cho(self)
            worker.finished.connect(done)
            worker.start()

    def _xoa_phien(self):
        self._offline_store = None
        self._offline_scope = None
        self.man_bat_dau.nhan_offline.clear()
        self.man_bat_dau.nhan_trang_thai.clear()
        self.man_bat_dau.nut_dong_bo_offline.setText("Đồng bộ bản ghi chờ")
        self._monitor.stop()
        self._deadline.stop()
        self._session_retry.stop()
        self.phien.close()
        self.phien.reset()
        self._session_caption("Phiên đăng nhập")
        self.man_diem_danh.roi_ca()
        self.man_tong_ket._load_seq += 1
        self.man_tong_ket.nhan_tieu_de.setText("Tổng kết")
        self.man_tong_ket.xuat.setEnabled(False)
        self.man_tong_ket.bang.setRowCount(0)
        self.man_tong_ket.ca_hoc_id = None
        self.man_bat_dau.phuong_thuc.setCurrentIndex(0)
        self.man_bat_dau.huy_yeu_cau_cho()
        if not USE_MOCK:
            api_client.dang_xuat()
        self.man_bat_dau.combo_lop.blockSignals(True)
        self.man_bat_dau.combo_lop.clear()
        self.man_bat_dau.combo_lop.blockSignals(False)
        self.man_bat_dau.combo_ca.clear()
        self.stack.setCurrentWidget(self.vai_tro)

    def lay_offline_store(self) -> LocalAttendanceStore:
        owner = "demo"
        if not USE_MOCK:
            scope = self._offline_scope
            if not scope or scope != api_client.offline_scope() or self._session_expired():
                raise RuntimeError("Hãy đăng nhập giảng viên để mở kho ngoại tuyến của bạn.")
            owner = scope[1]
        if self._offline_store is not None:
            return self._offline_store
        key = os.getenv("LOCAL_FERNET_KEY")
        if not key and USE_MOCK:
            from cryptography.fernet import Fernet
            key = Fernet.generate_key()
        self._offline_store = LocalAttendanceStore(
            database_path=default_database_path(owner=owner),
            encryption_key=key,
        )
        return self._offline_store

    def vao_che_do_offline(self):
        try:
            store = self.lay_offline_store()
        except Exception as exc:
            QMessageBox.warning(self, "Chế độ ngoại tuyến", str(exc))
            return
        if not self.man_bat_dau.nap_tu_cache_offline(store):
            QMessageBox.information(
                self,
                "Chưa có cache ngoại tuyến",
                "Chưa có ca học nào được lưu trong SQLite trên máy này.\n"
                "Hãy đăng nhập giảng viên khi đang có mạng rồi bấm 'Tải cache lớp' trước.",
            )
            return
        self.vai_tro.hien(0)
        self.stack.setCurrentWidget(self.man_bat_dau)

    def chuyen_man_hinh(self, ten_man_hinh: str, ca_hoc_id, camera_id: int = 0):
        if self.man_diem_danh.co_tac_vu_dang_chay():
            return
        if ten_man_hinh == "dang_xuat":
            self.ve_trang_chu()
            return
        if self.stack.currentWidget() is self.man_diem_danh and ten_man_hinh != "diem_danh_live":
            self.man_diem_danh.roi_ca()
        if ten_man_hinh == "diem_danh_live":
            self.man_diem_danh.vao_man_hinh(ca_hoc_id, camera_id, offline=False)
            self.stack.setCurrentWidget(self.man_diem_danh)
        elif ten_man_hinh == "diem_danh_live_offline":
            try:
                store = self.lay_offline_store()
            except Exception as exc:
                QMessageBox.warning(self, "Chế độ ngoại tuyến", str(exc))
                return
            self.man_diem_danh.vao_man_hinh(
                ca_hoc_id, camera_id, offline=True, offline_store=store
            )
            self.stack.setCurrentWidget(self.man_diem_danh)
        elif ten_man_hinh == "tong_ket":
            self.man_tong_ket.vao_man_hinh(ca_hoc_id)
            self.stack.setCurrentWidget(self.man_tong_ket)
        elif ten_man_hinh == "bat_dau_ca_offline":
            self.man_bat_dau.cap_nhat_trang_thai_offline()
            self.stack.setCurrentWidget(self.man_bat_dau)
        elif ten_man_hinh == "bat_dau_ca":
            self.man_bat_dau.tai_lai_toan_bo()
            self.stack.setCurrentWidget(self.man_bat_dau)

    def closeEvent(self, event):
        self._monitor.stop()
        self._deadline.stop()
        self._session_retry.stop()
        self.man_diem_danh.dung_dong_bo()
        if self._co_tac_vu_dang_chay():
            event.ignore()
            self._cho_dong = True
            if self.man_diem_danh.gui_ma_worker is not None:
                self.man_diem_danh.dong_sau_khi_gui = True
            return
        if self.man_diem_danh.worker and self.man_diem_danh.worker.isRunning():
            self.man_diem_danh.worker.dung_lai()
            self.man_diem_danh.worker.wait()
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    cua_so = CuaSoChinh()
    cua_so.show()
    sys.exit(app.exec())
