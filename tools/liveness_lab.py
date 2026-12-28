"""Local 1:1 head-turn experiment. Only numeric results and trial labels persist."""
import argparse
import asyncio
import base64
import csv
import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path
from time import monotonic

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "face-lab"
LOG = LAB / "liveness.jsonl"
sys.path[:0] = [str(ROOT / "FaceID-Backend"), str(ROOT / "FaceID-Client")]
os.environ.setdefault("NO_ALBUMENTATIONS_UPDATE", "1")
from ai_service import insightface_run as core
from liveness import HeadChallenge, pad_threshold, passes_pad

KINDS = ("live", "print", "screen", "replay")
LIMIT = 0.4


def analyze(encoded, check_passive=False):
    request = core.FrameRequest(image_base64=encoded, check_passive=check_passive)
    return asyncio.run(core.process_frame(request))["faces"]


def unit(vector):
    x = np.asarray(vector, dtype=np.float32)
    size = np.linalg.norm(x)
    if x.shape != (512,) or not np.isfinite(size) or size <= 0:
        raise ValueError("Invalid face vector")
    return x / size


def reference(subject):
    with (LAB / "manifest.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f)
                if r["subject"] == subject and r["role"] == "reference"]
    if not 1 <= len(rows) <= 5 or len({(r["split"], r["session"]) for r in rows}) != 1:
        raise ValueError("Expected 1-5 references from one session")
    vectors = []
    seen = set()
    for row in rows:
        path = (LAB / row["image"]).resolve()
        if not path.is_relative_to((LAB / "images").resolve()):
            raise ValueError("Invalid image path")
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != row["sha256"] or digest in seen:
            raise ValueError("Changed or duplicate reference")
        seen.add(digest)
        faces = analyze(base64.b64encode(raw).decode())
        if len(faces) != 1 or faces[0].get("confidence", 0) < .9:
            raise ValueError("Reference rejected")
        unit(faces[0]["embedding"])
        vectors.append(faces[0]["embedding"])
    return unit(np.mean(vectors, axis=0))


class Trial:
    def __init__(self, template, mode="head_turn"):
        self.template = template
        self.mode = mode
        self.pad_limit = pad_threshold() if mode in ("passive", "hybrid") else None
        self.scores = []
        self.observations = []
        self.last_prompt = ""
        self.challenge = HeadChallenge()
        self.frames = Counter()
        self.times = []
        self.start = None
        self.elapsed = 0
        self.outcome = None

    def scan(self, _, encoded):
        if self.outcome:
            return {}
        before = monotonic()
        if self.start is None:
            self.start = before
        if before - self.start > 20:
            self.elapsed = before - self.start
            return self.timeout()
        faces = analyze(encoded, check_passive=self.pad_limit is not None)
        now = monotonic()
        self.times.append((now - before) * 1000)
        self.elapsed = now - self.start
        if self.elapsed > 20:
            return self.timeout()
        if len(faces) != 1 or faces[0].get("error_code"):
            reason = ("no_face" if not faces else "multiple_faces" if len(faces) > 1
                      else faces[0]["error_code"])
            self.frames[reason] += 1
            return {"prompt": faces[0]["message"] if len(faces) == 1 else "Cần đúng một khuôn mặt."}
        face = faces[0]
        if self.pad_limit is not None:
            score = face.get("pad_real")
            accepted = passes_pad(score, self.pad_limit)
            self.scores.append(round(score, 6))
            offset = face.get("nose_offset")
            self.observations.append(dict(seconds=round(self.elapsed, 2),
                                          nose_offset=None if offset is None else round(offset, 3),
                                          pad_pass=accepted))
            if not accepted:
                self.frames["pad_rejected"] += 1
                return {"prompt": "Chưa đạt kiểm tra thụ động. " + (self.last_prompt or "Nhìn thẳng vào camera.")}
        distance = 1 - float(self.template @ unit(face["embedding"]))
        if distance > LIMIT:
            self.frames["mismatch"] += 1
            return {"prompt": "Chưa khớp mẫu. Nhìn thẳng và điều chỉnh khoảng cách."}
        if self.mode == "passive":
            self.frames["matched"] += 1
            self.outcome = "passed"
            return {"prompt": "Đạt kiểm tra thụ động và đối sánh."}
        offset = face.get("nose_offset")
        self.frames["matched" if offset is not None else "missing_pose"] += 1
        prompt = self.challenge.check(1, 1, offset, hashlib.sha256(base64.b64decode(encoded)).digest())
        self.last_prompt = prompt or ""
        if prompt is None:
            self.outcome = "passed"
        return {"prompt": prompt or "Hoàn thành thử thách."}

    def timeout(self):
        self.outcome = ("incomplete" if self.frames["matched"] else
                        "missing_pose" if self.frames["missing_pose"] else
                        "mismatch" if self.frames["mismatch"] else
                        "pad_rejected" if self.frames["pad_rejected"] else "capture_error")
        return {"prompt": "Hết thời gian."}

    def report(self, kind, device, light):
        if not self.outcome:
            raise ValueError("Unfinished trial")
        row = dict(kind=kind, device=device, light=light, outcome=self.outcome,
                    threshold=LIMIT, frames=dict(self.frames),
                    duration_s=round(self.elapsed, 2),
                    median_ai_ms=round(float(np.median(self.times)), 1))
        if self.pad_limit is not None:
            row.update(mode=self.mode, pad_model="anti-spoof-mn3",
                       pad_threshold=self.pad_limit, pad_scores=self.scores,
                       observations=self.observations)
        return row


def summary(rows):
    groups = {}
    for row in rows:
        key = (row["device"], row["light"], row["kind"], row["threshold"],
               row.get("mode", "head_turn"), row.get("pad_model", "-"), row.get("pad_threshold", 0))
        groups.setdefault(key, Counter())[row["outcome"]] += 1
    for key, counts in sorted(groups.items()):
        total = sum(counts.values())
        errors = total - counts["passed"] if key[2] == "live" else counts["passed"]
        yield f"{key} errors={errors}/{total} ({errors/total:.1%}) {dict(counts)}"


def run_camera(args, template):
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QPixmap
    from PyQt6.QtWidgets import QApplication, QComboBox, QLabel, QPushButton, QVBoxLayout, QWidget
    from camera_worker import CameraWorker, chon_camera_theo_chi_so, lay_danh_sach_camera

    app = QApplication.instance() or QApplication([])
    devices = lay_danh_sach_camera(cho_phep_mac_dinh=False)
    try:
        chon_camera_theo_chi_so(devices, args.camera)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    trial = Trial(template, args.mode)
    worker = None
    active_device = ""
    loaded_compute = getattr(args, "device", "auto")

    window = QWidget()
    window.setWindowTitle(f"FaceID · {args.mode} · {args.kind} · {args.light}")
    layout = QVBoxLayout(window)
    view = QLabel("Không lưu ảnh hoặc video. Mỗi lượt tối đa 20 giây.")
    view.setFixedSize(640, 360)
    view.setAlignment(Qt.AlignmentFlag.AlignCenter)
    camera_box = QComboBox()
    for idx, ten in devices:
        camera_box.addItem(f"[{idx}] {ten}", (idx, ten))
    camera_box.setCurrentIndex(next(i for i, (idx, _) in enumerate(devices) if idx == args.camera))
    device_box = QComboBox()
    for key, title in core.runtime_providers.gui_device_options():
        device_box.addItem(title, key)
    init_dev = loaded_compute if device_box.findData(loaded_compute) >= 0 else ("gpu" if loaded_compute in ("cuda", "dml", "rocm") else "auto")
    if device_box.findData(init_dev) >= 0:
        device_box.setCurrentIndex(device_box.findData(init_dev))
    compute_label = QLabel(
        f"Thiết bị AI đang nạp: {core.runtime_providers.provider_label(core.active_provider())}"
    )
    status = QLabel("Chọn camera và chế độ AI, sau đó nhìn thẳng vào khung hình.")
    status.setWordWrap(True)
    status.setStyleSheet("font-size: 18px; font-weight: 600")
    button = QPushButton("Mở camera và bắt đầu")
    for widget in (view, status, compute_label, camera_box, device_box, button):
        layout.addWidget(widget)

    def preview(raw):
        if worker is not None and worker._dang_chay:
            pix = QPixmap()
            pix.loadFromData(raw)
            view.setPixmap(pix.scaled(view.size(), Qt.AspectRatioMode.KeepAspectRatio))

    def stop():
        nonlocal worker
        if worker is not None:
            worker.dung_lai()
            worker.wait()
            worker = None
        view.clear()

    def fail(message):
        stop()
        print(message, flush=True)
        status.setText(message)
        QTimer.singleShot(5000, app.quit)

    def result(data):
        if not data or worker is None or not worker._dang_chay:
            return
        status.setText(data["prompt"])
        if trial.outcome:
            device_name = active_device
            stop()
            row = trial.report(args.kind, device_name, args.light)
            row["compute"] = core.active_provider()
            print(json.dumps(row), flush=True)
            QTimer.singleShot(5000, app.quit)
            try:
                LOG.parent.mkdir(parents=True, exist_ok=True)
                with LOG.open("a", encoding="utf8") as f:
                    f.write(json.dumps(row) + "\n")
            except OSError as error:
                status.setText(f"Không lưu được kết quả. {error}")
                return
            status.setText(f"{data['prompt']} {trial.outcome} · AI {row['median_ai_ms']} ms")

    def begin():
        nonlocal worker, active_device, loaded_compute
        cam_id, cam_name = camera_box.currentData()
        selected_compute = device_box.currentData()
        active_device = cam_name
        camera_box.setEnabled(False)
        device_box.setEnabled(False)
        button.setEnabled(False)
        if selected_compute != loaded_compute:
            status.setText(f"Đang nạp lại model AI ({device_box.currentText()})…")
            app.processEvents()
            try:
                if args.mode != "head_turn":
                    core.passive.configure_device(selected_compute)
                    core.passive.session()
                core.load_ai_model(selected_compute)
                loaded_compute = selected_compute
                compute_label.setText(
                    f"Thiết bị AI đang nạp: {core.runtime_providers.provider_label(core.active_provider())}"
                )
            except Exception as exc:
                camera_box.setEnabled(True)
                device_box.setEnabled(True)
                button.setEnabled(True)
                status.setText(str(exc))
                return
        status.setText(f"Đang mở {cam_name}…")
        worker = CameraWorker(1, trial.scan, camera_id=cam_id)
        worker.khung_hinh_moi.connect(preview)
        worker.ket_qua_diem_danh.connect(result)
        worker.loi.connect(fail)
        worker.start()

    button.clicked.connect(begin)
    app.aboutToQuit.connect(stop)
    window.show()
    app.exec()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", nargs="?", choices=(*KINDS, "summary"))
    parser.add_argument("--subject", default="P001")
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--device", choices=core.runtime_providers.VALID_DEVICES, default="auto")
    parser.add_argument("--mode", choices=["head_turn", "passive", "hybrid"], default="head_turn")
    parser.add_argument("--light", choices=["normal", "dim", "backlit", "unknown"], default="unknown")
    parser.add_argument("--list-cameras", action="store_true")
    args = parser.parse_args()
    if args.list_cameras:
        from camera_worker import lay_danh_sach_camera
        for idx, ten in lay_danh_sach_camera(cho_phep_mac_dinh=False):
            print(f"[{idx}] {ten}")
    elif not args.kind:
        parser.error("Cần truyền loại lượt (live/print/screen/replay/summary) hoặc --list-cameras.")
    elif args.kind == "summary":
        if not LOG.exists():
            raise SystemExit("No completed trials")
        with LOG.open(encoding="utf8") as f:
            print(*summary(map(json.loads, f)), sep="\n")
    else:
        if args.mode != "head_turn":
            core.passive.configure_device(args.device)
            core.passive.session()
        core.load_ai_model(args.device)
        run_camera(args, reference(args.subject))
