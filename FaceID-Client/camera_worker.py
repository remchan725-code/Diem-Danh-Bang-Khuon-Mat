import time
import random
from api_client import ScanBusy, SessionEnded
from threading import Event, Lock, Thread

import numpy as np
import base64
import cv2
from PyQt6.QtCore import QEventLoop, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QImage
 
 
def lay_danh_sach_camera(cho_phep_mac_dinh: bool = True) -> list[tuple[int, str]]:
    """Trả về danh sách các camera khả dụng dạng [(index, ten_thiet_bi), ...].
    Ưu tiên lấy tên thiết bị từ QMediaDevices (PyQt6). Nếu không có, fallback về OpenCV."""
    danh_sach = []
    try:
        from PyQt6.QtMultimedia import QMediaDevices
        devices = QMediaDevices.videoInputs()
        for i, device in enumerate(devices):
            ten = device.description().strip() or f"Camera {i}"
            danh_sach.append((i, ten))
    except Exception:
        pass

    # Nếu không phát hiện qua Qt, quét index bằng OpenCV
    if not danh_sach:
        for i in range(4):
            cap = cv2.VideoCapture(i)
            if cap.isOpened():
                danh_sach.append((i, f"Camera {i}"))
                cap.release()

    if not danh_sach and cho_phep_mac_dinh:
        danh_sach = [(0, "Camera 0 (Mặc định)")]

    return danh_sach


def chon_camera_theo_chi_so(
    danh_sach: list[tuple[int, str]],
    camera_id: int,
) -> tuple[int, str]:
    """Xác nhận chỉ số camera nằm trong danh sách khả dụng và trả về (index, ten_thiet_bi)."""
    if not danh_sach:
        raise ValueError("Không tìm thấy camera nào đang kết nối.")
    for idx, ten in danh_sach:
        if idx == camera_id:
            return (idx, ten)
    hop_le = ", ".join(f"{idx} ({ten})" for idx, ten in danh_sach)
    raise ValueError(f"Không tìm thấy camera chỉ số {camera_id}. Thiết bị khả dụng: {hop_le}")


class CameraWorker(QThread):
    het_phien = pyqtSignal(object)
    _phan_hoi = pyqtSignal(object, object, str)
    khung_hinh_moi = pyqtSignal(bytes)      # phát khung hình JPEG mới cho main thread vẽ
    ket_qua_diem_danh = pyqtSignal(dict)    # phát kết quả trả về từ API điểm danh
    loi = pyqtSignal(str)                   # báo lỗi (mất camera, lỗi gọi API...)

    def __init__(
        self,
        ca_hoc_id: int,
        goi_api_diem_danh,
        camera_id: int = 0,
        khoang_cach_giay: float = 2.0,
        tre_khoi_dong_giay: float = 0.0,
    ):
        super().__init__()
        self.ca_hoc_id = ca_hoc_id
        self.goi_api_diem_danh = goi_api_diem_danh  # callback sang api_client.goi_diem_danh
        self.camera_id = camera_id                  # chỉ số (index) camera được chọn
        self.khoang_cach_giay = khoang_cach_giay    # không gọi API mỗi khung hình — quá tốn
        self.tre_khoi_dong_giay = max(0.0, float(tre_khoi_dong_giay))
        self._dang_chay = True
        self._state_lock = Lock()
        self._pending_event = Event()
        self._pending_jpeg: bytes | None = None
        self._ai_busy = False
        self._retry_at = 0.0
        self._busy_count = 0
        self._ai_thread: Thread | None = None
        self._phan_hoi.connect(self._nhan_phan_hoi)

    def _nhan_phan_hoi(self, callback, result, error):
        # Recheck on the GUI thread, after any queued change of round.
        if not self._dang_chay or callback is not self.goi_api_diem_danh:
            return
        if error:
            self.loi.emit(error)
        else:
            self.ket_qua_diem_danh.emit(result)

    def dat_luot(self, callback):
        """Discard queued frames on round changes. None keeps only the preview."""
        with self._state_lock:
            self.goi_api_diem_danh = callback
            self._pending_jpeg = None
            self._pending_event.clear()

    def dung_lai(self):
        self._dang_chay = False
        self._pending_event.set()

    def run(self):
        self._lan_gui = (
            time.monotonic() + self.tre_khoi_dong_giay - self.khoang_cach_giay
            if self.tre_khoi_dong_giay > 0
            else float("-inf")
        )
        self._ai_thread = Thread(target=self._vong_lap_ai, name="CameraWorkerAI", daemon=True)
        self._ai_thread.start()
        try:
            try:
                from PyQt6.QtMultimedia import QMediaDevices
                devices = QMediaDevices.videoInputs()
            except (ImportError, RuntimeError):
                devices = []
            if 0 <= self.camera_id < len(devices):
                device = devices[self.camera_id]
                if "droidcam" in device.description().casefold():
                    # Chọn đúng thiết bị Qt, tránh nhầm index với DirectShow.
                    self._doc_droidcam(device)
                    return
            self._doc_opencv()
        finally:
            self._dang_chay = False
            self._pending_event.set()
            self._ai_thread.join(timeout=5.0)
            self._ai_thread = None

    def _doc_droidcam(self, device):
        from PyQt6.QtMultimedia import QCamera, QMediaCaptureSession, QVideoSink

        loop = QEventLoop()
        camera = QCamera(device)
        for fmt in device.videoFormats():
            if fmt.resolution().width() == 1280 and fmt.maxFrameRate() == 30:
                camera.setCameraFormat(fmt)
                break
        session = QMediaCaptureSession()
        sink = QVideoSink()
        session.setCamera(camera)
        session.setVideoSink(sink)
        timer = QTimer()
        fresh = Event()
        sink.videoFrameChanged.connect(lambda _: fresh.set(), Qt.ConnectionType.DirectConnection)
        last_frame = time.monotonic()

        def read_latest():
            nonlocal last_frame
            if not self._dang_chay:
                loop.quit()
                return
            if camera.error() != QCamera.Error.NoError:
                self.loi.emit("DroidCam: " + camera.errorString())
                loop.quit()
                return
            # Lấy hình mới nhất để không tích lũy khung cũ khi chờ API.
            if not fresh.is_set():
                if time.monotonic() - last_frame > 5:
                    self.loi.emit("Không nhận được hình. Kiểm tra kết nối trong DroidCam Client.")
                    loop.quit()
                return
            fresh.clear()
            image = sink.videoFrame().toImage()
            if image.isNull():
                return
            last_frame = time.monotonic()
            image = image.convertToFormat(QImage.Format.Format_BGR888)
            data = np.frombuffer(image.constBits().asstring(image.sizeInBytes()), dtype=np.uint8)
            rows = data.reshape(image.height(), image.bytesPerLine())
            self._xu_ly_frame(rows[:, :image.width() * 3].reshape(image.height(), image.width(), 3))

        timer.timeout.connect(read_latest)
        try:
            camera.start()
            timer.start(40)
            loop.exec()
        finally:
            timer.stop()
            camera.stop()
            session.setVideoSink(None)
            session.setCamera(None)

    def _doc_opencv(self):
        cap = cv2.VideoCapture(self.camera_id)
        try:
            if not cap.isOpened():
                self.loi.emit(f"Không mở được webcam (Camera ID: {self.camera_id})")
                return
            while self._dang_chay:
                ok, frame = cap.read()
                if not ok:
                    self.loi.emit("Mất tín hiệu webcam")
                    break
                self._xu_ly_frame(frame)
                self.msleep(10)
        finally:
            cap.release()

    def _vong_lap_ai(self):
        while self._dang_chay:
            if not self._pending_event.wait(timeout=0.05):
                continue
            with self._state_lock:
                jpeg = self._pending_jpeg
                callback = self.goi_api_diem_danh
                self._pending_jpeg = None
                self._pending_event.clear()
                if jpeg is None:
                    continue
                self._ai_busy = True
            try:
                if self._dang_chay:
                    self._gui_khung_hinh_ai(jpeg, callback)
            finally:
                with self._state_lock:
                    self._ai_busy = False

    def _gui_khung_hinh_ai(self, jpeg: bytes, callback):
        try:
            result = callback(
                self.ca_hoc_id,
                base64.b64encode(jpeg).decode("ascii"),
            )
            self._busy_count = 0
            self._phan_hoi.emit(callback, result, "")
        except SessionEnded as exc:
            self.dung_lai()
            self.het_phien.emit(exc)
        except ScanBusy as busy:
            # Spread retries across devices. Never resubmit a stored image.
            self._busy_count = min(5, self._busy_count + 1)
            interval = max(1, self.khoang_cach_giay)
            delay = max(busy.seconds, interval, min(16, interval * 2 ** (self._busy_count - 1)))
            with self._state_lock:
                self._retry_at = time.monotonic() + delay + random.uniform(0, .5)
            self._phan_hoi.emit(callback, {"trang_thai": "may_chu_ban", "thu_lai_sau": delay}, "")
        except Exception as e:
            self._busy_count = 0
            self._phan_hoi.emit(callback, None, f"Lỗi gọi API điểm danh: {e}")

    def _xu_ly_frame(self, frame):
        callback = self.goi_api_diem_danh
        if not self._dang_chay:
            return
        ok, buffer = cv2.imencode(".jpg", frame)
        if not ok:
            return
        jpeg = buffer.tobytes()
        self.khung_hinh_moi.emit(jpeg)
        now = time.monotonic()
        if now - self._lan_gui < self.khoang_cach_giay:
            return
        with self._state_lock:
            if (callback is None or callback is not self.goi_api_diem_danh
                    or not self._dang_chay or now < self._retry_at
                    or self._ai_busy or self._pending_jpeg is not None):
                return
            self._lan_gui = now
            if self._ai_thread is not None and self._ai_thread.is_alive():
                self._pending_jpeg = jpeg
                self._pending_event.set()
                return
        self._gui_khung_hinh_ai(jpeg, callback)


if __name__ == "__main__":
    import sys
    from PyQt6.QtWidgets import QApplication, QWidget, QVBoxLayout, QLabel, QComboBox
    from PyQt6.QtGui import QPixmap

    print("Đang chạy thử nghiệm CameraWorker... (Bấm đóng cửa sổ để thoát)")
    app = QApplication(sys.argv)
    
    cua_so_test = QWidget()
    cua_so_test.setWindowTitle("Test Camera Worker Feed (Hỗ trợ nhiều camera)")
    layout_test = QVBoxLayout(cua_so_test)

    cameras = lay_danh_sach_camera()
    layout_test.addWidget(QLabel("Chọn Camera để kiểm tra:"))
    combo_cam = QComboBox()
    for idx, ten in cameras:
        combo_cam.addItem(f"[{idx}] {ten}", idx)
    layout_test.addWidget(combo_cam)

    label_view = QLabel("Đang mở webcam...")
    label_view.setMinimumSize(640, 480)
    layout_test.addWidget(label_view)

    worker_hien_tai = [None]

    def khoi_dong_worker(cam_id):
        if worker_hien_tai[0]:
            worker_hien_tai[0].dung_lai()
            worker_hien_tai[0].wait()

        def mock_api(ca_hoc_id, frame_b64):
            return {"ket_qua": []}

        w = CameraWorker(ca_hoc_id=1, goi_api_diem_danh=mock_api, camera_id=cam_id)

        def on_frame(jpeg_bytes):
            pixmap = QPixmap()
            pixmap.loadFromData(jpeg_bytes)
            label_view.setPixmap(pixmap)

        w.khung_hinh_moi.connect(on_frame)
        w.loi.connect(lambda msg: print(f"Lỗi: {msg}"))
        w.start()
        worker_hien_tai[0] = w

    combo_cam.currentIndexChanged.connect(lambda: khoi_dong_worker(combo_cam.currentData()))
    khoi_dong_worker(combo_cam.currentData() if combo_cam.currentData() is not None else 0)

    cua_so_test.show()
    ret = app.exec()
    if worker_hien_tai[0]:
        worker_hien_tai[0].dung_lai()
        worker_hien_tai[0].wait()
    sys.exit(ret)
