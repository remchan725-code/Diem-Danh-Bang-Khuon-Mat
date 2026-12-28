"""Manual local capture for consenting participants. Never sends images to a server."""
import argparse
import csv
import hashlib
import re
import sys
from pathlib import Path
from uuid import uuid4

import cv2
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton, QVBoxLayout, QWidget

ROOT = Path(__file__).resolve().parents[1] / "face-lab"
FIELDS = ("split", "subject", "session", "role", "image", "device", "conditions", "sha256")


def check_samples(root, args):
    if not all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,39}", key)
               for key in (args.subject, args.session)):
        raise ValueError("Mã người và phiên chỉ dùng chữ, số, dấu gạch ngang hoặc gạch dưới.")
    if not args.device.strip() or not args.conditions.strip():
        raise ValueError("Thiếu thiết bị hoặc điều kiện đo.")
    manifest = root / "manifest.csv"
    if not manifest.exists():
        return []
    with manifest.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != list(FIELDS):
            raise ValueError("Không đúng định dạng manifest của công cụ chụp.")
        rows = list(reader)
    own = [r for r in rows if r["subject"] == args.subject]
    if any(r["split"] != args.split for r in own):
        raise ValueError("Mã người đã được dùng ở tập khác.")
    if any(r["session"] == args.session and r["role"] != args.role for r in own):
        raise ValueError("Ảnh thử và ảnh đăng ký phải khác phiên.")
    refs = [r for r in own if r["role"] == "reference"]
    if args.role == "reference" and (len(refs) >= 5 or any(r["session"] != args.session for r in refs)):
        raise ValueError("Chỉ dùng 1–5 ảnh đăng ký trong cùng một phiên.")
    return rows


def save_frame(root, args, frame):
    rows = check_samples(root, args)
    ok, encoded = cv2.imencode(".png", frame)
    if not ok:
        raise ValueError("Không mã hóa được ảnh.")
    digest = hashlib.sha256(encoded).hexdigest()
    if any(r["sha256"] == digest for r in rows):
        raise ValueError("Ảnh này đã được lưu.")
    directory = root / "images"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (uuid4().hex + ".png")
    with path.open("xb") as output:
        output.write(encoded.tobytes())
    manifest = root / "manifest.csv"
    with manifest.open("a", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        if stream.tell() == 0:
            writer.writerow(FIELDS)
        writer.writerow([args.split, args.subject, args.session, args.role,
                         path.relative_to(root).as_posix(), args.device, args.conditions, digest])
    return path


class Capture(QWidget):
    def __init__(self, camera, args, root):
        super().__init__()
        self.camera, self.args, self.root = camera, args, root
        self.frame = None
        self.setWindowTitle("FaceID · Thu mẫu cục bộ")
        layout = QVBoxLayout(self)
        role = "Đăng ký" if args.role == "reference" else "Thử nhận diện"
        layout.addWidget(QLabel(f"{args.subject} · {args.session} · {args.split} · {role}"))
        self.preview = QLabel("Đang mở camera…")
        self.preview.setFixedSize(640, 480)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.preview)
        self.status = QLabel("Chỉ một người trong khung hình. Chỉ lưu khi bấm nút.")
        layout.addWidget(self.status)
        self.button = QPushButton("Chụp và lưu ảnh")
        self.button.setEnabled(False)
        self.button.clicked.connect(self.capture)
        layout.addWidget(self.button)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(50)

    def tick(self):
        ok, frame = self.camera.read()
        self.frame = frame if ok else None
        self.button.setEnabled(ok)
        if not ok:
            self.preview.setText("Không đọc được camera. Kiểm tra thiết bị.")
            return
        h, w = frame.shape[:2]
        image = QImage(frame.data, w, h, frame.strides[0], QImage.Format.Format_BGR888)
        self.preview.setPixmap(QPixmap.fromImage(image).scaled(
            self.preview.size(), Qt.AspectRatioMode.KeepAspectRatio))

    def capture(self):
        if self.frame is None:
            return
        try:
            path = save_frame(self.root, self.args, self.frame)
            self.status.setText(f"Đã lưu {path.name}")
        except (OSError, ValueError, cv2.error) as exc:
            self.status.setText(str(exc))

    def closeEvent(self, event):
        self.timer.stop()
        self.camera.release()
        super().closeEvent(event)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--subject", required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--role", choices=["reference", "probe"], required=True)
    parser.add_argument("--split", choices=["calibration", "evaluation"], required=True)
    parser.add_argument("--device", required=True)
    parser.add_argument("--conditions", required=True)
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--consent-confirmed", action="store_true", required=True)
    args = parser.parse_args()
    try:
        check_samples(ROOT, args)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    app = QApplication(sys.argv[:1])
    camera = cv2.VideoCapture(args.camera)
    if not camera.isOpened():
        camera.release()
        parser.error("Camera unavailable")
    window = Capture(camera, args, ROOT)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
