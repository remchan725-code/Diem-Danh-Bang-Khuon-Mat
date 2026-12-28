"""Fixed-length camera presentations (webcam/USB/DroidCam). No stopping early on a high PAD score."""
import argparse
import csv
import json
from collections import Counter
from time import monotonic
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
            print(f"{r['session'][:6]} [{r['device']}] {r['light']} {r['kind']} {r['threshold']:.2f} "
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


def collect(camera, initial_kind="live", initial_device="auto"):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QPixmap
    from PyQt6.QtWidgets import (QApplication, QComboBox, QLabel, QPushButton,
                                 QVBoxLayout, QWidget)
    from camera_worker import CameraWorker, chon_camera_theo_chi_so, lay_danh_sach_camera

    rp = lab.core.runtime_providers
    loaded_device = None
    active_compute = "CPUExecutionProvider"
    active_pad_compute = "CPUExecutionProvider"
    startup_error = None

    def ensure_models(device_mode: str):
        nonlocal loaded_device, active_compute, active_pad_compute
        if loaded_device == device_mode:
            return
        lab.core.passive.configure_device(device_mode)
        lab.core.passive.session()
        lab.core.load_ai_model(device_mode)
        loaded_device = device_mode
        active_compute = lab.core.active_provider()
        try:
            active_pad_compute = lab.core.passive.active_provider()
        except Exception:
            active_pad_compute = active_compute

    try:
        ensure_models(initial_device)
    except Exception as exc:
        startup_error = str(exc)

    app = QApplication.instance() or QApplication([])
    devices = lay_danh_sach_camera(cho_phep_mac_dinh=False)
    try:
        chon_camera_theo_chi_so(devices, camera)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    session = uuid4().hex
    counts = Counter()
    window = QWidget()
    window.setWindowTitle("FaceID • Hiệu chỉnh chống giả mạo")
    layout = QVBoxLayout(window)
    view = QLabel("Chỉ lưu số đo. Không lưu ảnh hay video.")
    view.setFixedSize(640, 360)
    view.setAlignment(Qt.AlignmentFlag.AlignCenter)
    camera_box = QComboBox()
    for idx, ten in devices:
        camera_box.addItem(f"[{idx}] {ten}", (idx, ten))
    camera_box.setCurrentIndex(next(i for i, (idx, _) in enumerate(devices) if idx == camera))
    device_box = QComboBox()
    for key, title in rp.gui_device_options():
        device_box.addItem(title, key)
    init_dev = (
        initial_device
        if device_box.findData(initial_device) >= 0
        else ("gpu" if initial_device in ("cuda", "dml", "rocm") else "auto")
    )
    if device_box.findData(init_dev) >= 0:
        device_box.setCurrentIndex(device_box.findData(init_dev))
    compute_info = QLabel()

    def refresh_compute_info():
        if loaded_device is None:
            compute_info.setText("Thiết bị AI: chưa nạp (chọn lại chế độ rồi bấm Bắt đầu)")
        else:
            compute_info.setText(
                f"Thiết bị AI đang dùng: {rp.provider_label(active_compute)} "
                f"· PAD: {rp.provider_label(active_pad_compute)}"
            )

    refresh_compute_info()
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
    status = QLabel(
        startup_error
        or "Chọn đúng camera, chế độ CPU/GPU, loại mẫu và ánh sáng trước mỗi lượt. Mỗi lần chỉ để một mặt trong hình."
    )
    status.setWordWrap(True)
    tally = QLabel()
    for widget in (view, status, compute_info, camera_box, device_box, label, light, start, tally, finish):
        layout.addWidget(widget)
    window.setStyleSheet("QLabel,QComboBox,QPushButton {font-size:16px;padding:4px;}")
    samples = []
    latencies_ms = []
    worker = None
    active_device = ""

    def measure_timed(ca_hoc_id, encoded):
        t0 = monotonic()
        value = measure(ca_hoc_id, encoded)
        latencies_ms.append((monotonic() - t0) * 1000.0)
        return value

    def stop():
        nonlocal worker
        if worker is not None:
            worker.dung_lai()
            worker.wait()
            worker = None
        view.clear()
        for w in (camera_box, device_box, label, light, start):
            w.setEnabled(True)

    def result(value):
        if worker is None or not worker._dang_chay or not value:
            return
        samples.append(value)
        ms_text = f" · {latencies_ms[-1]:.0f} ms" if latencies_ms else ""
        status.setText(f"{label.currentText()} · {len(samples)}/{N}{ms_text} · Giữ mẫu trong khung hình")
        if len(samples) < N:
            return
        device_name = active_device
        avg_ms = sum(latencies_ms) / len(latencies_ms) if latencies_ms else 0.0
        stop()
        kind = label.currentData()
        row = dict(session=session, device=device_name, model="anti-spoof-mn3",
                   light=light.currentData(), kind=kind, samples=samples,
                   compute=active_compute)
        try:
            LOG.parent.mkdir(parents=True, exist_ok=True)
            with LOG.open("a", encoding="utf8") as out:
                out.write(json.dumps(row) + "\n")
        except OSError as exc:
            status.setText(str(exc))
            return
        valid = sum("score" in sample for sample in samples)
        counts[kind] += int(valid > 0)
        tally.setText("  •  ".join(f"{name} {counts[k]}" for k, name in LABELS.items()))
        status.setText(
            f"Đã lưu {valid}/{N} điểm ({device_name}, {rp.provider_label(active_compute)}, "
            f"TB {avg_ms:.0f} ms/khung). Chọn mẫu cho lượt tiếp hoặc kết thúc phiên."
        )
        print(device_name, kind, valid, flush=True)

    def preview(raw):
        if worker is not None and worker._dang_chay:
            pix = QPixmap()
            pix.loadFromData(raw)
            view.setPixmap(pix.scaled(view.size(), Qt.AspectRatioMode.KeepAspectRatio))

    def fail(message):
        stop()
        status.setText(message)

    def begin():
        nonlocal worker, active_device
        samples.clear()
        latencies_ms.clear()
        cam_id, cam_name = camera_box.currentData()
        selected_compute = device_box.currentData()
        active_device = cam_name
        for w in (camera_box, device_box, label, light, start):
            w.setEnabled(False)
        if loaded_device != selected_compute:
            status.setText(f"Đang nạp model AI ({device_box.currentText()})…")
            app.processEvents()
            try:
                ensure_models(selected_compute)
                refresh_compute_info()
            except Exception as exc:
                for w in (camera_box, device_box, label, light, start):
                    w.setEnabled(True)
                status.setText(str(exc))
                return
        status.setText(f"Đang mở {cam_name} ({rp.provider_label(active_compute)}). Chuẩn bị mẫu trong 3 giây.")
        worker = CameraWorker(1, measure_timed, camera_id=cam_id, khoang_cach_giay=1, tre_khoi_dong_giay=3.0)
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
    parser.add_argument("--device", choices=lab.core.runtime_providers.VALID_DEVICES, default="auto")
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--list-cameras", action="store_true")
    args = parser.parse_args()
    if args.list_cameras:
        from camera_worker import lay_danh_sach_camera
        for idx, ten in lay_danh_sach_camera(cho_phep_mac_dinh=False):
            print(f"[{idx}] {ten}")
    elif args.report:
        report()
    else:
        collect(args.camera, args.kind, args.device)
