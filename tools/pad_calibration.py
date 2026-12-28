"""Fixed-length DroidCam presentations. No stopping early on a high PAD score."""
import argparse
import csv
import json
from time import monotonic
from collections import Counter
from uuid import uuid4

if __package__:
    from . import liveness_lab as lab
else:
    import liveness_lab as lab

LOG = lab.LAB / "pad_trials.jsonl"
N = 8
THRESHOLDS = tuple(i / 100 for i in range(5, 100, 5)) + (.975, .99, .995, .999)
LABELS = {"live": "Người thật", "screen": "Ảnh màn hình",
          "print": "Ảnh in", "replay": "Video phát lại"}


def compare(rows, thresholds=THRESHOLDS):
    """Compare isolated PAD decisions. A single passing frame clears the PAD gate."""
    groups = {}
    for row in rows:
        kind = row["kind"]
        if kind not in LABELS or len(row["samples"]) != N:
            raise ValueError("Unexpected label or presentation length")
        key = (row["session"], row["device"], row["model"], row["light"], kind)
        scores = []
        for sample in row["samples"]:
            if "error" not in sample:
                lab.passes_pad(sample["score"], .5)
                scores.append(sample["score"])
        groups.setdefault(key, []).append(scores)
    for (session, device, model, light, kind), trials in sorted(groups.items()):
        valid = [s for s in trials if s]
        frames = [score for scores in valid for score in scores]
        for threshold in thresholds:
            def error(score):
                return (score >= threshold) != (kind == "live")
            trial_errors = sum(error(max(scores)) for scores in valid)
            frame_errors = sum(map(error, frames))
            yield dict(session=session, device=device, model=model, light=light, kind=kind,
                       threshold=threshold, excluded_trials=len(trials)-len(valid),
                       trials=len(valid), trial_errors=trial_errors,
                       trial_error_rate=trial_errors/len(valid) if valid else None,
                       excluded_frames=N*len(trials)-len(frames), frames=len(frames),
                       frame_errors=frame_errors,
                       frame_error_rate=frame_errors/len(frames) if frames else None)


def report():
    if not LOG.exists():
        raise SystemExit("No completed calibration trials")
    with LOG.open(encoding="utf8") as f:
        rows = list(compare(json.loads(line) for line in f if line.strip()))
    if not rows:
        raise SystemExit("No completed calibration trials")
    with LOG.with_name("pad_thresholds.csv").open("w", encoding="utf8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    for r in rows:
        if r["threshold"] in (.1, .3, .5, .7, .9, .95):
            print(f"{r['session'][:6]} {r['light']} {r['kind']} {r['threshold']:.2f} "
                  f"trial errors {r['trial_errors']}/{r['trials']} "
                  f"frame errors {r['frame_errors']}/{r['frames']}")


def measure(_, encoded):
    faces = lab.analyze(encoded, check_passive=True)
    if len(faces) != 1:
        return {"error": "multiple_faces" if faces else "no_face"}
    face = faces[0]
    if face.get("error_code"):
        return {"error": face["error_code"]}
    score = face["pad_real"]
    lab.passes_pad(score, .5)  # Validate the output, never filter on it.
    return {"score": score, "offset": face.get("nose_offset")}


def collect(camera, initial_kind="live"):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QPixmap
    from PyQt6.QtMultimedia import QMediaDevices
    from PyQt6.QtWidgets import (QApplication, QComboBox, QLabel, QPushButton,
                                 QVBoxLayout, QWidget)
    from camera_worker import CameraWorker

    lab.core.passive.session()
    lab.core.load_ai_model()
    app = QApplication([])
    devices = QMediaDevices.videoInputs()
    if not 0 <= camera < len(devices) or "droidcam" not in devices[camera].description().lower():
        raise SystemExit("DroidCam not found")
    device = devices[camera]
    session = uuid4().hex
    counts = Counter()
    window = QWidget()
    window.setWindowTitle("DroidCam • Hiệu chỉnh chống giả mạo")
    layout = QVBoxLayout(window)
    view = QLabel("Chỉ lưu số đo. Không lưu ảnh hay video.")
    view.setFixedSize(640, 360)
    view.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label = QComboBox()
    for key, title in LABELS.items():
        label.addItem(title, key)
    label.setCurrentIndex(label.findData(initial_kind))
    light = QComboBox()
    for key, title in [("unknown", "Chưa rõ ánh sáng"), ("normal", "Đủ sáng"),
                       ("dim", "Thiếu sáng"), ("backlit", "Ngược sáng")]:
        light.addItem(title, key)
    start = QPushButton("Bắt đầu lượt đo")
    finish = QPushButton("Kết thúc phiên")
    status = QLabel("Chọn đúng loại mẫu trước mỗi lượt. Mỗi lần chỉ để một mặt trong hình.")
    status.setWordWrap(True)
    tally = QLabel()
    for widget in (view, status, label, light, start, tally, finish):
        layout.addWidget(widget)
    window.setStyleSheet("QLabel,QComboBox,QPushButton {font-size:16px;padding:4px;}")
    samples = []
    worker = None

    class Droid(CameraWorker):
        def run(self):
            self._lan_gui = monotonic() + 2  # First sample after 3 s including the interval.
            self._doc_droidcam(device)

    def stop():
        if worker:
            worker.dung_lai()
            worker.wait()
        view.clear()
        for w in (label, light, start):
            w.setEnabled(True)

    def result(value):
        if not worker._dang_chay or not value:
            return
        samples.append(value)
        status.setText(f"{label.currentText()} · {len(samples)}/{N} · Giữ mẫu trong khung hình")
        if len(samples) < N:
            return
        stop()
        kind = label.currentData()
        row = dict(session=session, device=device.description(), model="anti-spoof-mn3",
                   light=light.currentData(), kind=kind, samples=samples)
        try:
            with LOG.open("a", encoding="utf8") as out:
                out.write(json.dumps(row) + "\n")
        except OSError as exc:
            status.setText(str(exc))
            return
        valid = sum("score" in sample for sample in samples)
        counts[kind] += int(valid > 0)
        tally.setText("  •  ".join(f"{name} {counts[k]}" for k, name in LABELS.items()))
        status.setText(f"Đã lưu {valid}/{N} điểm. Chọn mẫu cho lượt tiếp hoặc kết thúc phiên.")
        print(kind, valid, flush=True)

    def preview(raw):
        if worker._dang_chay:
            pix = QPixmap()
            pix.loadFromData(raw)
            view.setPixmap(pix.scaled(view.size(), Qt.AspectRatioMode.KeepAspectRatio))

    def fail(message):
        stop()
        status.setText(message)

    def begin():
        nonlocal worker
        samples.clear()
        for w in (label, light, start):
            w.setEnabled(False)
        status.setText("Đang mở DroidCam. Chuẩn bị mẫu trong 3 giây.")
        worker = Droid(1, measure, camera_id=camera, khoang_cach_giay=1)
        worker.khung_hinh_moi.connect(preview)
        worker.ket_qua_diem_danh.connect(result)
        worker.loi.connect(fail)
        worker.start()

    start.clicked.connect(begin)
    finish.clicked.connect(app.quit)
    app.aboutToQuit.connect(stop)
    window.show()
    app.exec()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--kind", choices=LABELS, default="live")
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if args.report:
        report()
    else:
        collect(args.camera, args.kind)
