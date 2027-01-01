import csv
import os
import sys
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QStackedWidget, QWidget, QVBoxLayout,
    QLabel, QPushButton, QComboBox, QTableWidget, QTableWidgetItem,
    QMessageBox, QGroupBox, QHBoxLayout, QLineEdit, QFileDialog, QAbstractItemView,
)
from PyQt6.QtGui import QPixmap, QImage, QPainter, QPen, QColor, QFont
from PyQt6.QtCore import Qt, QThread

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

    def __init__(self, parent, fn, *args, **kwargs):
        super().__init__(parent)
        self._fn = fn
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

        hop_offline = QGroupBox("Chế độ ngoại tuyến (SQLite mã hóa)")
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

        self.nut_xoa_cache = QPushButton("Xóa cache trên máy")
        self.nut_xoa_cache.clicked.connect(self.xoa_cache_offline)
        hang_off_2.addWidget(self.nut_xoa_cache)
        bo_cuc_offline.addLayout(hang_off_2)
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
                "Chưa cấu hình LOCAL_FERNET_KEY (cần thiết lập biến môi trường để dùng SQLite ngoại tuyến)."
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
            self.cap_nhat_trang_thai_offline()
            if worker.error is not None:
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
        worker = ApiTaskWorker(self, sync_pending_attendance, store, api_client.gui_ma_sv)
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
            self.cap_nhat_trang_thai_offline()
            if worker.error is not None:
                QMessageBox.warning(self, "Lỗi đồng bộ", str(worker.error))
                return
            kq = worker.result
            chi_tiet = (
                f"Đã đẩy {kq['thanh_cong']}/{kq['tong']} bản ghi vào Hàng chờ điểm danh.\n"
                f"Còn chờ đồng bộ: {kq['con_cho']}."
            )
            if kq["loi"]:
                chi_tiet += "\n\nCác mục cần kiểm tra (nhớ mở lượt đầu/cuối giờ trước khi đồng bộ):\n" + "\n".join(kq["loi"][:10])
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
        ans = QMessageBox.question(
            self,
            "Xóa cache khuôn mặt trên máy",
            f"Xóa {info['sessions']} ca học và {info['students']} mẫu khuôn mặt mã hóa khỏi thiết bị này?\n"
            f"(Giữ nguyên {info['pending']} bản ghi điểm danh đang chờ đồng bộ.)",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        store.clear_biometric_cache()
        self.cap_nhat_trang_thai_offline()
        QMessageBox.information(self, "Đã xóa cache", "Đã xóa sạch mẫu khuôn mặt và danh sách ca tạm trên máy.")

    def xuat_chuyen_can(self):
        if self._export_worker is not None:
            return
        lop_id = self.combo_lop.currentData()
        if lop_id is None:
            return
        self.bao_cao.setEnabled(False)
        self.nhan_trang_thai.setText("Đang tải dữ liệu chuyên cần…")
        worker = ApiTaskWorker(self, api_client.chuyen_can, lop_id)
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
            if worker.error is not None:
                QMessageBox.warning(self, "Không thể xuất chuyên cần", str(worker.error))
                return
            rows = worker.result
            if not rows:
                QMessageBox.information(self, "Chuyên cần", "Lớp chưa có kết quả đã chốt.")
                return
            path, _ = QFileDialog.getSaveFileName(self, "Xuất chuyên cần", f"lop_{lop_id}.csv", "CSV (*.csv)")
            if not path:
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
            if seq != self._ca_request_seq:
                return
            self.nhan_trang_thai.setText("")
            if worker.error is not None:
                QMessageBox.warning(self, "Lỗi kết nối", f"Không thể lấy danh sách ca học: {worker.error}")
                return
            self.combo_ca.clear()
            for ca in worker.result:
                self.combo_ca.addItem(f"{ca['ngay']} - {ca['gio_bat_dau']}", ca["id"])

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
    def __init__(self, parent, ca_hoc_id, loai_dot, ma_sv):
        super().__init__(parent)
        self.args = (ca_hoc_id, loai_dot, ma_sv)
        self.success = False
        self.message = ""

    def run(self):
        try:
            result = api_client.gui_ma_sv(*self.args)
            label = "Đã có trong hàng chờ" if result["da_co_trong_hang_cho"] else "Đã vào hàng chờ"
            self.message = f"{label}: {result['ho_ten']}"
            self.success = True
        except Exception as exc:
            self.message = str(exc)


class ManHinhDiemDanhLive(QWidget):
    def __init__(self, chuyen_man_hinh):
        super().__init__()
        self.chuyen_man_hinh = chuyen_man_hinh
        self.gui_ma_worker = None
        self._action_worker = None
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

        self.nut_ket_thuc = QPushButton("Kết thúc ca")
        self.nut_ket_thuc.clicked.connect(self.ket_thuc)
        layout.addWidget(self.nut_ket_thuc)

    def co_tac_vu_dang_chay(self) -> bool:
        return self.gui_ma_worker is not None or self._action_worker is not None

    def _dat_thong_bao(self, loai: str, thong_diep: str):
        mau = MAU_PHAN_HOI.get(loai, MAU_PHAN_HOI["trung_tinh"])
        self.nhan_ket_qua.setStyleSheet(f"color: {mau}; font-weight: 600;")
        self.nhan_ket_qua.setText(thong_diep)

    def vao_man_hinh(
        self,
        ca_hoc_id: int | str,
        camera_id: int | None = 0,
        offline: bool = False,
        offline_store: LocalAttendanceStore | None = None,
    ):
        self.ca_hoc_id = ca_hoc_id
        self.camera_id = camera_id
        self.offline = bool(offline)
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
            core = LocalAttendanceCore(self.offline_store)
            self._offline_core = core
            callback = lambda session_id, frame: core.process_frame_base64(
                session_id, frame, loai_dot=self.loai_dot
            )
        else:
            callback = lambda session_id, frame: api_client.goi_diem_danh(
                session_id, frame, self.loai_dot
            )
        self.worker = CameraWorker(ca_hoc_id, callback, camera_id=effective_cam)
        self.worker.khung_hinh_moi.connect(self.cap_nhat_khung_hinh)
        self.worker.ket_qua_diem_danh.connect(self.cap_nhat_ket_qua)
        self.worker.loi.connect(self._xu_ly_loi_worker)
        self.worker.start()

    def _xu_ly_loi_worker(self, msg: str):
        self.cac_khuon_mat_hien_tai = []
        loai, thong_diep = phan_loai_phan_hoi_quet(None, loi=msg)
        self._dat_thong_bao(loai, thong_diep)

    def cap_nhat_khung_hinh(self, jpeg_bytes: bytes):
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
        cac_mat = ket_qua.get("ket_qua", [])
        self.cac_khuon_mat_hien_tai = cac_mat
        loai, thong_diep = phan_loai_phan_hoi_quet(ket_qua)
        self._dat_thong_bao(loai, thong_diep)

    def gui_ma(self):
        if self.co_tac_vu_dang_chay():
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
                lambda: self.offline_store.record_attendance_by_code(ca_id, ma_sv, loai_dot=loai),
                ghi_xong,
                "Không lưu được bản ghi ngoại tuyến",
            )
            return
        self._dat_thong_bao("trung_tinh", "Đang gửi mã điểm danh…")
        # Giữ nguyên ca và lượt trong lúc chờ phản hồi.
        self.setEnabled(False)
        self.gui_ma_worker = GuiMaWorker(self, self.ca_hoc_id, self.loai_dot, ma_sv)
        self.gui_ma_worker.finished.connect(self.gui_ma_xong)
        self.gui_ma_worker.start()

    def gui_ma_xong(self):
        worker = self.gui_ma_worker
        self.gui_ma_worker = None
        self._dat_thong_bao("thanh_cong" if worker.success else "tu_choi", worker.message)
        if worker.success:
            self.ma_sv.clear()
        worker.deleteLater()
        self.setEnabled(True)
        self.ma_sv.setFocus()
        if self.dong_sau_khi_gui:
            self.window().close()
        else:
            _thong_bao_dong_neu_cho(self)

    def _chay_hanh_dong_dot(self, trang_thai_cho: str, fn, on_ok, tieu_de_loi: str):
        if self.co_tac_vu_dang_chay():
            return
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
            if worker.error is not None:
                self._dat_thong_bao("loi_he_thong", f"{tieu_de_loi}: {worker.error}")
                QMessageBox.critical(self, tieu_de_loi, str(worker.error))
                return
            on_ok(worker.result)

        worker.finished.connect(xong)
        worker.start()

    def chon_dot(self):
        self.loai_dot = self.combo_dot.currentData()

    def mo_dot(self):
        ten_dot = self.combo_dot.currentText().lower()
        ca_id, loai = self.ca_hoc_id, self.loai_dot
        self._chay_hanh_dong_dot(
            f"Đang mở lượt {ten_dot}…",
            lambda: api_client.mo_dot_diem_danh(ca_id, loai),
            lambda _: self._dat_thong_bao("thanh_cong", f"Đã mở lượt {ten_dot}."),
            "Không thể mở lượt",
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
                lambda: self.offline_store.get_attendance(ca_id, loai_dot=loai),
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
        ten_dot = self.combo_dot.currentText().lower()
        ca_id, loai = self.ca_hoc_id, self.loai_dot
        self._chay_hanh_dong_dot(
            f"Đang xác nhận và đóng lượt {ten_dot}…",
            lambda: api_client.xac_nhan_dot_diem_danh(ca_id, loai),
            lambda kq: self._dat_thong_bao(
                "thanh_cong", f"Đã xác nhận {kq['xac_nhan']} sinh viên trong lượt {ten_dot}."
            ),
            "Không thể xác nhận lượt",
        )

    def ket_thuc(self):
        if self.co_tac_vu_dang_chay():
            return
        if self.worker:
            self.worker.dung_lai()
            self.worker.wait()
            self.worker = None
        if self.offline:
            self.chuyen_man_hinh("bat_dau_ca_offline", self.ca_hoc_id)
            return
        self.chuyen_man_hinh("tong_ket", self.ca_hoc_id)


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
            if seq != self._load_seq:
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

        worker = ApiTaskWorker(self, thuc_hien_dang_nhap)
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

        self.vai_tro = ManHinhVaiTro(self.vao_lop, vao_offline=self.vao_che_do_offline)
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

    def _co_tac_vu_dang_chay(self) -> bool:
        return any(
            man.co_tac_vu_dang_chay()
            for man in (self.vai_tro, self.man_bat_dau, self.man_diem_danh, self.man_tong_ket)
        )

    def _thu_dong_neu_dang_cho(self):
        if self._cho_dong and not self._co_tac_vu_dang_chay():
            self.close()

    def vao_lop(self, danh_sach_lop=None):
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

    def ve_trang_chu(self):
        self.man_bat_dau.huy_yeu_cau_cho()
        if not USE_MOCK:
            api_client.dang_xuat()
        self.man_bat_dau.combo_lop.blockSignals(True)
        self.man_bat_dau.combo_lop.clear()
        self.man_bat_dau.combo_lop.blockSignals(False)
        self.man_bat_dau.combo_ca.clear()
        self.stack.setCurrentWidget(self.vai_tro)
        self.vai_tro.hien(0)

    def lay_offline_store(self) -> LocalAttendanceStore:
        if self._offline_store is not None:
            return self._offline_store
        key = os.getenv("LOCAL_FERNET_KEY")
        if not key and USE_MOCK:
            from cryptography.fernet import Fernet
            key = Fernet.generate_key()
        self._offline_store = LocalAttendanceStore(
            database_path=default_database_path(mock=USE_MOCK),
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
