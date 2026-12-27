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

class ManHinhBatDauCa(QWidget):
    def __init__(self, chuyen_man_hinh, debug: bool = DEBUG):
        super().__init__()
        self.chuyen_man_hinh = chuyen_man_hinh
        self.debug = debug
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("Chọn lớp"))
        self.combo_lop = QComboBox()
        layout.addWidget(self.combo_lop)
        if not USE_MOCK:
            bao_cao = QPushButton("Xuất chuyên cần theo lớp (CSV)")
            bao_cao.clicked.connect(self.xuat_chuyen_can)
            layout.addWidget(bao_cao)

        layout.addWidget(QLabel("Chọn ca học"))
        self.combo_ca = QComboBox()
        layout.addWidget(self.combo_ca)

        self.phuong_thuc = QComboBox()
        if not USE_MOCK:
            self.phuong_thuc.addItem("Mã sinh viên", "ma_sv")
        self.phuong_thuc.addItem("Camera", "camera")
        layout.addWidget(self.phuong_thuc)

        self.combo_camera = QComboBox()
        layout.addWidget(self.combo_camera)
        self.phuong_thuc.currentIndexChanged.connect(self.doi_phuong_thuc)
        self.doi_phuong_thuc()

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

    def xuat_chuyen_can(self):
        lop_id = self.combo_lop.currentData()
        if lop_id is None:
            return
        try:
            rows = api_client.chuyen_can(lop_id)
            if not rows:
                QMessageBox.information(self, "Chuyên cần", "Lớp chưa có kết quả đã chốt.")
                return
            path, _ = QFileDialog.getSaveFileName(self, "Xuất chuyên cần", f"lop_{lop_id}.csv", "CSV (*.csv)")
            if not path:
                return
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

    def tai_danh_sach_lop(self):
        try:
            danh_sach = api_client.lay_danh_sach_lop()
            self.combo_lop.clear()
            for lop in danh_sach:
                self.combo_lop.addItem(lop["ten_lop"], lop["id"])
            return True
        except Exception as e:
            self.combo_lop.clear()
            self.combo_ca.clear()
            QMessageBox.warning(
                self,
                "Lỗi kết nối Backend API",
                f"Không thể kết nối đến Backend API ({api_client.BASE_URL}).\n\n"
                f"Chi tiết: {e}\n\nKiểm tra dịch vụ và cấu hình BACKEND_API_BASE_URL.",
            )

            return False

    def tai_lai_toan_bo(self):
        self.tai_danh_sach_lop()
        self.doi_phuong_thuc()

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
        self.dong_sau_khi_gui = False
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
        if self.gui_ma_worker is not None:
            return
        ma_sv = self.ma_sv.text().strip()
        if not ma_sv:
            self.nhan_ket_qua.setText("Vui lòng nhập mã sinh viên.")
            return
        self.nhan_ket_qua.setText("Đang gửi mã điểm danh…")
        # Giữ nguyên ca và lượt trong lúc chờ phản hồi.
        self.setEnabled(False)
        self.gui_ma_worker = GuiMaWorker(self, self.ca_hoc_id, self.loai_dot, ma_sv)
        self.gui_ma_worker.finished.connect(self.gui_ma_xong)
        self.gui_ma_worker.start()

    def gui_ma_xong(self):
        worker = self.gui_ma_worker
        self.gui_ma_worker = None
        self.nhan_ket_qua.setText(worker.message)
        if worker.success:
            self.ma_sv.clear()
        worker.deleteLater()
        self.setEnabled(True)
        self.ma_sv.setFocus()
        if self.dong_sau_khi_gui:
            self.window().close()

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


def csv_text(value):
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


class ManHinhTongKet(QWidget):
    def __init__(self, chuyen_man_hinh):
        super().__init__()
        self.chuyen_man_hinh = chuyen_man_hinh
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
        nut_quay_lai.clicked.connect(lambda: self.chuyen_man_hinh("bat_dau_ca", None))
        layout.addWidget(nut_quay_lai)

    def vao_man_hinh(self, ca_hoc_id: int):
        self.ca_hoc_id = ca_hoc_id
        self.bang.setRowCount(0)
        self.xuat.setEnabled(False)
        self.nhan_tieu_de.setText(f"Ca học #{ca_hoc_id}")
        try:
            du_lieu = api_client.lay_ket_qua_diem_danh(ca_hoc_id)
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
        except Exception as e:
            QMessageBox.warning(self, "Lỗi API", f"Không thể tải kết quả điểm danh: {e}")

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
    def __init__(self, vao_lop):
        super().__init__()
        self.vao_lop = vao_lop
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
        layout.addStretch()
        self.teacher.clicked.connect(self.mo_giang_vien)
        self.student.clicked.connect(lambda: self.hien(2))
        self.back.clicked.connect(lambda: self.hien(0))
        self.submit.clicked.connect(self.dang_nhap)
        self.password.returnPressed.connect(self.dang_nhap)
        self.email.returnPressed.connect(self.password.setFocus)
        self.hien(0)

    def hien(self, index):
        self.password.clear()
        self.email.clear()
        self.error.clear()
        self.title.setText(("Bạn là ai?", "Đăng nhập giảng viên", "Điểm danh dành cho sinh viên")[index])
        self.pages.setCurrentIndex(index)
        self.back.setVisible(index != 0)
        (self.teacher, self.email, self.back)[index].setFocus()

    def mo_giang_vien(self):
        if USE_MOCK:
            self.vao_lop()
        else:
            self.hien(1)

    def dang_nhap(self):
        if not self.email.text().strip() or not self.password.text():
            self.error.setText("Vui lòng nhập email và mật khẩu.")
            return
        try:
            api_client.dang_nhap(self.email.text(), self.password.text())
            self.vao_lop()
        except (ValueError, RuntimeError) as exc:
            self.error.setText(str(exc))
        finally:
            self.password.clear()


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

        self.vai_tro = ManHinhVaiTro(self.vao_lop)
        self.stack.addWidget(self.vai_tro)
        self.man_bat_dau = ManHinhBatDauCa(self.chuyen_man_hinh, debug=self.debug)
        self.man_diem_danh = ManHinhDiemDanhLive(self.chuyen_man_hinh)
        self.man_tong_ket = ManHinhTongKet(self.chuyen_man_hinh)

        self.stack.addWidget(self.man_bat_dau)
        self.stack.addWidget(self.man_diem_danh)
        self.stack.addWidget(self.man_tong_ket)

        self.doi_vai_tro = QPushButton("Chọn lại vai trò" if USE_MOCK else "Đăng xuất và chọn lại vai trò")
        self.doi_vai_tro.clicked.connect(self.ve_trang_chu)
        self.man_bat_dau.layout().addWidget(self.doi_vai_tro)

    def vao_lop(self):
        if self.man_bat_dau.tai_danh_sach_lop():
            self.vai_tro.hien(0)
            self.stack.setCurrentWidget(self.man_bat_dau)
        elif not USE_MOCK:
            api_client.dang_xuat()

    def ve_trang_chu(self):
        if not USE_MOCK:
            api_client.dang_xuat()
        self.man_bat_dau.combo_lop.clear()
        self.man_bat_dau.combo_ca.clear()
        self.stack.setCurrentWidget(self.vai_tro)
        self.vai_tro.hien(0)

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
        if self.man_diem_danh.gui_ma_worker is not None:
            event.ignore()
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

 
