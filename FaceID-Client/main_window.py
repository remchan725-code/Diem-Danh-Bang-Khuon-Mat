import os
import sys
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QStackedWidget, QWidget, QVBoxLayout,
    QLabel, QPushButton, QComboBox, QTableWidget, QTableWidgetItem,
    QMessageBox, QGroupBox, QHBoxLayout, QLineEdit,
)
from PyQt6.QtGui import QPixmap, QImage, QPainter, QPen, QColor, QFont
from PyQt6.QtCore import Qt

# ==============================================================================
# CẤU HÌNH MÔI TRƯỜNG
# ==============================================================================
# DEBUG: True -> Hiện hộp chọn camera & công cụ phát triển. False -> Sản phẩm cuối.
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

class ManHinhBatDauCa(QWidget):
    def __init__(self, chuyen_man_hinh, debug: bool = DEBUG):
        super().__init__()
        self.chuyen_man_hinh = chuyen_man_hinh
        self.debug = debug
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("Chọn lớp"))
        self.combo_lop = QComboBox()
        layout.addWidget(self.combo_lop)

        layout.addWidget(QLabel("Chọn ca học"))
        self.combo_ca = QComboBox()
        layout.addWidget(self.combo_ca)

        self.phuong_thuc = QComboBox()
        if not USE_MOCK:
            self.phuong_thuc.addItem("Mã sinh viên", "ma_sv")
        self.phuong_thuc.addItem("Camera", "camera")
        layout.addWidget(self.phuong_thuc)

        # Nhóm cấu hình Development
        self.group_dev = QGroupBox("⚙️ Cấu hình Nhà phát triển")
        layout_dev = QVBoxLayout(self.group_dev)

        layout_dev.addWidget(QLabel("Chọn thiết bị Camera:"))
        self.combo_camera = QComboBox()
        layout_dev.addWidget(self.combo_camera)
        layout.addWidget(self.group_dev)

        self.group_dev.setVisible(self.debug)
        if self.debug:
            self.tai_danh_sach_camera()

        nut_bat_dau = QPushButton("Bắt đầu điểm danh")
        nut_bat_dau.clicked.connect(self.bat_dau)
        layout.addWidget(nut_bat_dau)

        layout.addWidget(QLabel(
            "Đăng ký và quản lý sinh viên sẽ được thực hiện trên web quản trị; "
            "tính năng web chưa được tích hợp."
        ))

        nut_tai_lai = QPushButton("Tải lại danh sách (Thử kết nối lại)")
        nut_tai_lai.clicked.connect(self.tai_lai_toan_bo)
        layout.addWidget(nut_tai_lai)

        self.combo_lop.currentIndexChanged.connect(self.doi_lop)

    def tai_danh_sach_camera(self):
        self.combo_camera.clear()
        try:
            danh_sach = lay_danh_sach_camera()
            for idx, ten in danh_sach:
                self.combo_camera.addItem(f"[{idx}] {ten}", idx)
        except Exception:
            self.combo_camera.addItem("Camera 0 (Mặc định)", 0)

    def tai_danh_sach_lop(self):
        try:
            danh_sach = api_client.lay_danh_sach_lop()
            self.combo_lop.clear()
            for lop in danh_sach:
                self.combo_lop.addItem(lop["ten_lop"], lop["id"])
        except Exception as e:
            self.combo_lop.clear()
            self.combo_ca.clear()
            QMessageBox.warning(
                self,
                "Lỗi kết nối Backend API",
                f"Không thể kết nối đến Backend API ({api_client.BASE_URL}).\n\n"
                f"Chi tiết: {e}\n\nKiểm tra dịch vụ và cấu hình BACKEND_API_BASE_URL.",
            )

    def tai_lai_toan_bo(self):
        self.tai_danh_sach_lop()
        if self.debug:
            self.tai_danh_sach_camera()

    def doi_lop(self):
        lop_id = self.combo_lop.currentData()
        if lop_id is None:
            return

        self.combo_ca.clear()
        try:
            danh_sach_ca = api_client.lay_danh_sach_ca(lop_id)
        except Exception as e:
            QMessageBox.warning(self, "Lỗi kết nối", f"Không thể lấy danh sách ca học: {e}")
            return

        for ca in danh_sach_ca:
            self.combo_ca.addItem(f"{ca['ngay']} - {ca['gio_bat_dau']}", ca["id"])

    def bat_dau(self):
        ca_hoc_id = self.combo_ca.currentData()
        if ca_hoc_id is not None:
            camera_id = 0
            if self.debug and self.combo_camera.currentData() is not None:
                camera_id = self.combo_camera.currentData()
            self.chuyen_man_hinh("diem_danh_live", ca_hoc_id,
                                 camera_id if self.phuong_thuc.currentData() == "camera" else None)


class ManHinhDiemDanhLive(QWidget):
    def __init__(self, chuyen_man_hinh):
        super().__init__()
        self.chuyen_man_hinh = chuyen_man_hinh
        self.worker = None
        self.ca_hoc_id = None
        self.camera_id = 0
        self.cac_khuon_mat_hien_tai = []
        self.loai_dot = "dau_gio"

        layout = QVBoxLayout(self)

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
        layout.addWidget(self.nhan_ket_qua)

        hang_nut = QHBoxLayout()
        self.combo_dot = QComboBox()
        self.combo_dot.addItem("Đầu giờ", "dau_gio")
        self.combo_dot.addItem("Cuối giờ", "cuoi_gio")
        self.combo_dot.currentIndexChanged.connect(self.chon_dot)
        hang_nut.addWidget(self.combo_dot)

        nut_mo_dot = QPushButton("Mở lượt điểm danh")
        nut_mo_dot.clicked.connect(self.mo_dot)
        hang_nut.addWidget(nut_mo_dot)

        nut_xem_hang_cho = QPushButton("Xem hàng chờ")
        nut_xem_hang_cho.clicked.connect(self.xem_hang_cho)
        hang_nut.addWidget(nut_xem_hang_cho)

        nut_xac_nhan = QPushButton("Xác nhận và đóng lượt")
        nut_xac_nhan.clicked.connect(self.xac_nhan_dot)
        hang_nut.addWidget(nut_xac_nhan)
        layout.addLayout(hang_nut)

        nut_ket_thuc = QPushButton("Kết thúc ca")
        nut_ket_thuc.clicked.connect(self.ket_thuc)
        layout.addWidget(nut_ket_thuc)

    def vao_man_hinh(self, ca_hoc_id: int, camera_id: int = 0):
        self.ca_hoc_id = ca_hoc_id
        self.camera_id = camera_id
        self.loai_dot = self.combo_dot.currentData()
        self.cac_khuon_mat_hien_tai = []
        self.nhan_ket_qua.setText("")
        self.ma_sv.clear()
        self.ma_sv.setVisible(camera_id is None)
        self.nut_gui_ma.setVisible(camera_id is None)
        self.nhan_camera.setVisible(camera_id is not None)
        if camera_id is None:
            self.worker = None
            self.ma_sv.setFocus()
            return
        self.worker = CameraWorker(
            ca_hoc_id,
            lambda session_id, frame: api_client.goi_diem_danh(session_id, frame, self.loai_dot),
            camera_id=self.camera_id,
        )
        self.worker.khung_hinh_moi.connect(self.cap_nhat_khung_hinh)
        self.worker.ket_qua_diem_danh.connect(self.cap_nhat_ket_qua)
        self.worker.loi.connect(self._xu_ly_loi_worker)
        self.worker.start()

    def _xu_ly_loi_worker(self, msg: str):
        self.cac_khuon_mat_hien_tai = []
        self.nhan_ket_qua.setText(f"Lỗi: {msg}")

    def cap_nhat_khung_hinh(self, jpeg_bytes: bytes):
        image = QImage()
        image.loadFromData(jpeg_bytes)

        painter = QPainter(image)
        but_xanh = QPen(QColor("#2f9e44"), 3)   # nhận diện thành công (chap_nhan)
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
            painter.setPen(but_xanh if dat_yeu_cau else but_do)
            painter.drawRect(x1, y1, x2 - x1, y2 - y1)
            nhan = mat["ho_ten"] if dat_yeu_cau else "Không xác định"
            painter.drawText(x1, max(y1 - 8, 14), nhan)

        painter.end()

        pixmap = QPixmap.fromImage(image)
        self.nhan_camera.setPixmap(
            pixmap.scaled(640, 360, Qt.AspectRatioMode.KeepAspectRatio)
        )

    def cap_nhat_ket_qua(self, ket_qua: dict):
        cac_mat = ket_qua.get("ket_qua", [])
        self.cac_khuon_mat_hien_tai = cac_mat
        dong = [f"{r['ho_ten']} ({r.get('khoang_cach')})"
                for r in cac_mat if r.get("nhan_dien")]
        if dong:
            self.nhan_ket_qua.setText("Vừa nhận diện: " + ", ".join(dong))
        elif cac_mat:
            self.nhan_ket_qua.setText("Phát hiện khuôn mặt chưa xác định (từ chối).")

    def gui_ma(self):
        try:
            result = api_client.gui_ma_sv(self.ca_hoc_id, self.loai_dot, self.ma_sv.text())
            label = "Đã có trong hàng chờ" if result["da_co_trong_hang_cho"] else "Đã vào hàng chờ"
            self.nhan_ket_qua.setText(f"{label}: {result['ho_ten']}")
            self.ma_sv.clear()
        except Exception as e:
            self.nhan_ket_qua.setText(str(e))
        self.ma_sv.setFocus()

    def chon_dot(self):
        self.loai_dot = self.combo_dot.currentData()

    def mo_dot(self):
        try:
            api_client.mo_dot_diem_danh(self.ca_hoc_id, self.loai_dot)
            self.nhan_ket_qua.setText(f"Đã mở lượt {self.combo_dot.currentText().lower()}.")
        except Exception as e:
            QMessageBox.critical(self, "Không thể mở lượt", str(e))

    def xem_hang_cho(self):
        try:
            danh_sach = api_client.lay_hang_cho_diem_danh(self.ca_hoc_id, self.loai_dot)
            noi_dung = "\n".join(
                f"{sv['ma_sv']} - {sv['ho_ten']} [{sv.get('trang_thai', 'cho_xac_nhan')}]"
                for sv in danh_sach
            )
            QMessageBox.information(self, "Hàng chờ điểm danh", noi_dung or "Chưa có sinh viên trong hàng chờ.")
        except Exception as e:
            QMessageBox.critical(self, "Không tải được hàng chờ", str(e))

    def xac_nhan_dot(self):
        try:
            ket_qua = api_client.xac_nhan_dot_diem_danh(self.ca_hoc_id, self.loai_dot)
            self.nhan_ket_qua.setText(f"Đã xác nhận {ket_qua['xac_nhan']} sinh viên trong lượt {self.combo_dot.currentText().lower()}.")
        except Exception as e:
            QMessageBox.critical(self, "Không thể xác nhận lượt", str(e))

    def ket_thuc(self):
        if self.worker:
            self.worker.dung_lai()
            self.worker.wait()
        self.chuyen_man_hinh("tong_ket", self.ca_hoc_id)


class ManHinhTongKet(QWidget):
    def __init__(self, chuyen_man_hinh):
        super().__init__()
        self.chuyen_man_hinh = chuyen_man_hinh
        layout = QVBoxLayout(self)

        self.nhan_tieu_de = QLabel("Tổng kết")
        layout.addWidget(self.nhan_tieu_de)

        self.bang = QTableWidget(0, 3)
        self.bang.setHorizontalHeaderLabels(["Mã SV", "Họ tên", "Trạng thái"])
        layout.addWidget(self.bang)

        nut_quay_lai = QPushButton("Về màn hình bắt đầu")
        nut_quay_lai.clicked.connect(lambda: self.chuyen_man_hinh("bat_dau_ca", None))
        layout.addWidget(nut_quay_lai)

    def vao_man_hinh(self, ca_hoc_id: int):
        try:
            du_lieu = api_client.lay_ket_qua_diem_danh(ca_hoc_id)

            self.nhan_tieu_de.setText(
                f"Ca học #{ca_hoc_id} — {du_lieu['so_luong']} sinh viên đã điểm danh"
            )
            self.bang.setRowCount(len(du_lieu["danh_sach"]))
            for hang, sv in enumerate(du_lieu["danh_sach"]):
                self.bang.setItem(hang, 0, QTableWidgetItem(sv["ma_sv"]))
                self.bang.setItem(hang, 1, QTableWidgetItem(sv["ho_ten"]))
                self.bang.setItem(hang, 2, QTableWidgetItem(sv["trang_thai"]))
        except Exception as e:
            QMessageBox.warning(self, "Lỗi API", f"Không thể tải kết quả điểm danh: {e}")


class CuaSoChinh(QMainWindow):
    def __init__(self, debug: bool = DEBUG):
        super().__init__()
        self.debug = debug

        tieu_de = "Hệ thống điểm danh khuôn mặt"
        if USE_MOCK:
            tieu_de += " [MOCK DEMO]"
        elif self.debug:
            tieu_de += " [Chế độ Development]"
        self.setWindowTitle(tieu_de)
        self.resize(800, 600)

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.man_bat_dau = ManHinhBatDauCa(self.chuyen_man_hinh, debug=self.debug)
        self.man_diem_danh = ManHinhDiemDanhLive(self.chuyen_man_hinh)
        self.man_tong_ket = ManHinhTongKet(self.chuyen_man_hinh)

        self.stack.addWidget(self.man_bat_dau)
        self.stack.addWidget(self.man_diem_danh)
        self.stack.addWidget(self.man_tong_ket)

        self.man_bat_dau.tai_danh_sach_lop()

    def chuyen_man_hinh(self, ten_man_hinh: str, ca_hoc_id, camera_id: int = 0):
        if ten_man_hinh == "diem_danh_live":
            self.man_diem_danh.vao_man_hinh(ca_hoc_id, camera_id)
            self.stack.setCurrentWidget(self.man_diem_danh)
        elif ten_man_hinh == "tong_ket":
            self.man_tong_ket.vao_man_hinh(ca_hoc_id)
            self.stack.setCurrentWidget(self.man_tong_ket)
        elif ten_man_hinh == "bat_dau_ca":
            self.man_bat_dau.tai_lai_toan_bo()
            self.stack.setCurrentWidget(self.man_bat_dau)

    def closeEvent(self, event):
        if self.man_diem_danh.worker and self.man_diem_danh.worker.isRunning():
            self.man_diem_danh.worker.dung_lai()
            self.man_diem_danh.worker.wait()
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    cua_so = CuaSoChinh()
    cua_so.show()
    sys.exit(app.exec())

 
