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
DEFAULT_THRESHOLD = 0.5
THRESHOLDS = tuple(i / 100 for i in range(5, 100, 5)) + (.975, .99, .995, .999)
LABELS = {"live": "Người thật", "screen": "Ảnh màn hình",
          "print": "Ảnh in", "replay": "Video phát lại"}
LIGHT_LABELS = {"unknown": "Chưa rõ ánh sáng", "normal": "Đủ sáng",
                "dim": "Thiếu sáng", "backlit": "Ngược sáng"}
ERROR_LABELS = {"anh_loi": "thiếu/quá sáng", "anh_mo": "ảnh mờ",
                "no_face": "không thấy mặt", "multiple_faces": "nhiều hơn 1 mặt"}


def _error_detail(errors: Counter) -> str:
    if not errors:
        return "0"
    parts = [f"{count} {ERROR_LABELS.get(code, code)}" for code, count in errors.items()]
    return f"{sum(errors.values())} ({', '.join(parts)})"


def summarize_trial(row, threshold: float = DEFAULT_THRESHOLD, avg_ms: float | None = None) -> dict:
    """Create a plain-Vietnamese human-readable summary for one completed 8-frame trial."""
    kind = row["kind"]
    kind_label = LABELS.get(kind, kind)
    device = row.get("device", "?")
    light_label = LIGHT_LABELS.get(row.get("light", "unknown"), row.get("light", "unknown"))
    samples = row.get("samples", [])
    scores = [s["score"] for s in samples if "score" in s]
    errors = Counter(s["error"] for s in samples if "error" in s)
    passed_frames = sum(1 for s in scores if s >= threshold)

    if not scores:
        ok = None
        verdict = "CHƯA CHẤM ĐƯỢC ĐIỂM"
        tone = "warn"
    elif kind == "live":
        ok = max(scores) >= threshold
        verdict = "ĐẠT — Cho qua người thật" if ok else "BỊ CHẶN NHẦM — Người thật không qua"
        tone = "ok" if ok else "fail"
    else:
        ok = max(scores) < threshold
        verdict = "CHẶN ĐƯỢC GIẢ MẠO" if ok else "BỊ LỌT QUA — Mẫu giả vượt ngưỡng"
        tone = "ok" if ok else "fail"

    lines = [f"[{verdict} tại ngưỡng {threshold:.2f}] {kind_label} · {device} · {light_label}"]
    if scores:
        frame_label = "Đạt ngưỡng" if kind == "live" else "Bị lọt ngưỡng"
        lines.append(
            f"• Khung có điểm: {len(scores)}/{len(samples)} | "
            f"{frame_label}: {passed_frames}/{len(scores)} | "
            f"Điểm: {min(scores):.3f} → {max(scores):.3f}"
        )
    else:
        lines.append(f"• Không có khung nào đủ chất lượng để chấm điểm (0/{len(samples)}).")

    line3 = f"• Khung bị loại: {_error_detail(errors)}"
    if avg_ms is not None:
        line3 += f" | Tốc độ AI: TB {avg_ms:.0f} ms/khung"
    lines.append(line3)

    return {
        "ok": ok,
        "tone": tone,
        "verdict": verdict,
        "valid_frames": len(scores),
        "passed_frames": passed_frames,
        "min_score": min(scores) if scores else None,
        "max_score": max(scores) if scores else None,
        "errors": dict(errors),
        "text": "\n".join(lines),
    }


def format_report_text(raw_rows, compared_rows=None, threshold: float = DEFAULT_THRESHOLD) -> str:
    """Build a human-readable Vietnamese calibration summary from recorded JSONL rows."""
    raw_rows = list(raw_rows)
    if compared_rows is None:
        compared_rows = list(compare(raw_rows))

    out = [f"=== BÁO CÁO HIỆU CHỈNH CHỐNG GIẢ MẠO (Ngưỡng tham chiếu {threshold:.2f}) ==="]
    out.append(f"Tổng số lượt đã đo: {len(raw_rows)} lượt (mỗi lượt {N} khung hình)")
    out.append("")

    # 1. Tổng hợp dễ đọc tại ngưỡng mặc định theo Camera · Ánh sáng · Loại mẫu
    out.append(f"1) TỔNG HỢP THEO NHÓM TẠI NGƯỠNG {threshold:.2f}:")
    grouped = {}
    for row in raw_rows:
        key = (row.get("device", "?"), row.get("light", "unknown"), row["kind"])
        grouped.setdefault(key, []).append(row)

    for (device, light, kind), items in sorted(grouped.items()):
        kind_label = LABELS.get(kind, kind)
        light_label = LIGHT_LABELS.get(light, light)
        valid_trials = 0
        excluded_trials = 0
        ok_trials = 0
        total_scores = 0
        passed_scores = 0
        excluded_frames = 0
        for item in items:
            s = summarize_trial(item, threshold=threshold)
            excluded_frames += sum(s["errors"].values())
            if s["valid_frames"] == 0:
                excluded_trials += 1
                continue
            valid_trials += 1
            total_scores += s["valid_frames"]
            passed_scores += s["passed_frames"]
            if s["ok"]:
                ok_trials += 1
        err_trials = valid_trials - ok_trials
        if kind == "live":
            verdict_part = (
                f"Qua {ok_trials}/{valid_trials} lượt (chặn nhầm {err_trials}) "
                f"| Khung qua: {passed_scores}/{total_scores}"
            )
        else:
            verdict_part = (
                f"Chặn được {ok_trials}/{valid_trials} lượt (lọt qua {err_trials}) "
                f"| Khung lọt: {passed_scores}/{total_scores}"
            )
        extra = f" | Loại: {excluded_frames} khung"
        if excluded_trials:
            extra += f", {excluded_trials} lượt không chấm được"
        out.append(f"  • [{device}] {light_label} · {kind_label}: {verdict_part}{extra}")

    # 2. Chi tiết từng lượt đo theo thứ tự trong file
    out.append("")
    out.append("2) CHI TIẾT TỪNG LƯỢT ĐO:")
    for idx, row in enumerate(raw_rows, start=1):
        s = summarize_trial(row, threshold=threshold)
        kind_label = LABELS.get(row["kind"], row["kind"])
        light_label = LIGHT_LABELS.get(row.get("light", "unknown"), row.get("light", "unknown"))
        sid = str(row.get("session", ""))[:6]
        score_txt = (
            f"điểm {s['min_score']:.3f}→{s['max_score']:.3f}"
            if s["valid_frames"] > 0
            else "không có điểm"
        )
        err_txt = f" | lỗi: {_error_detail(Counter(s['errors']))}" if s["errors"] else ""
        out.append(
            f"  #{idx} [{sid}] {kind_label} · {row.get('device', '?')} · {light_label} · "
            f"{s['valid_frames']}/{N} khung · {score_txt}{err_txt} ⇒ {s['verdict']}"
        )

    # 3. So sánh nhanh một số mốc ngưỡng (tách riêng theo từng camera)
    out.append("")
    out.append("3) SO SÁNH NHANH CÁC MỐC NGƯỠNG THEO CAMERA (chi tiết 23 mốc ở face-lab/pad_thresholds.csv):")
    devices = sorted({r["device"] for r in compared_rows})
    for dev in devices:
        if len(devices) > 1:
            out.append(f"  [{dev}]")
        for th in (.1, .3, .5, .7, .9, .95):
            live_trials = live_err = attack_trials = attack_err = 0
            for r in compared_rows:
                if r["device"] != dev or r["threshold"] != th:
                    continue
                if r["kind"] == "live":
                    live_trials += r["trials"]
                    live_err += r["trial_errors"]
                else:
                    attack_trials += r["trials"]
                    attack_err += r["trial_errors"]
            live_ok = live_trials - live_err
            attack_ok = attack_trials - attack_err
            out.append(
                f"  • Ngưỡng {th:.2f} [{dev}]: "
                f"Người thật qua {live_ok}/{live_trials} lượt (chặn nhầm {live_err}) · "
                f"Mẫu giả chặn {attack_ok}/{attack_trials} lượt (bị lọt {attack_err})"
            )

    # 4. Nhắc nhở khoa học về độ đầy đủ mẫu
    present_kinds = {row["kind"] for row in raw_rows}
    missing = [LABELS[k] for k in LABELS if k not in present_kinds]
    out.append("")
    notes = []
    if missing:
        notes.append(f"chưa có nhóm: {', '.join(missing)}")
    if len(raw_rows) < 12:
        notes.append(f"cỡ mẫu còn nhỏ ({len(raw_rows)} lượt)")
    if notes:
        out.append(
            f"Lưu ý NCKH: Chưa đủ cơ sở để đổi ngưỡng mặc định ({'; '.join(notes)}). "
            "Không xóa lượt đo chỉ vì kết quả trái dự đoán."
        )
    else:
        out.append("Lưu ý NCKH: Chỉ dùng tập hiệu chỉnh để chọn ngưỡng và đánh giá lại trên người độc lập.")
    return "\n".join(out)


def load_raw_trials(log_path=None) -> list[dict]:
    path = LOG if log_path is None else log_path
    if not path.exists():
        return []
    with path.open(encoding="utf8") as f:
        return [json.loads(line) for line in f if line.strip()]


def build_report(log_path=None, threshold: float = DEFAULT_THRESHOLD) -> tuple[list[dict], str]:
    path = LOG if log_path is None else log_path
    raw_rows = load_raw_trials(path)
    if not raw_rows:
        return [], ""
    compared = list(compare(raw_rows))
    with path.with_name("pad_thresholds.csv").open("w", encoding="utf8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=compared[0].keys())
        writer.writeheader()
        writer.writerows(compared)
    return compared, format_report_text(raw_rows, compared, threshold=threshold)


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
    compared, text = build_report()
    if not compared:
        raise SystemExit("Chưa có lượt đo nào hoàn tất trong face-lab/pad_trials.jsonl.")
    print(text)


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
    from PyQt6.QtWidgets import (QApplication, QComboBox, QDialog, QHBoxLayout,
                                 QLabel, QPlainTextEdit, QPushButton,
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
    for key, title in LIGHT_LABELS.items():
        light.addItem(title, key)
    start = QPushButton("Bắt đầu lượt đo")
    view_report = QPushButton("Xem bảng kết quả")
    finish = QPushButton("Kết thúc phiên")
    status = QLabel(
        startup_error
        or "Chọn đúng camera, chế độ CPU/GPU, loại mẫu và ánh sáng trước mỗi lượt. Mỗi lần chỉ để một mặt trong hình."
    )
    status.setWordWrap(True)
    result_box = QLabel("Kết quả lượt gần nhất sẽ hiện dễ hiểu tại đây sau khi đo xong 8 khung.")
    result_box.setWordWrap(True)
    result_box.setStyleSheet(
        "background:#f8fafc;color:#334155;border:1px solid #cbd5e1;border-radius:6px;padding:8px;font-size:14px;"
    )
    tally = QLabel()
    btn_row = QHBoxLayout()
    btn_row.addWidget(view_report)
    btn_row.addWidget(finish)
    for widget in (view, status, result_box, compute_info, camera_box, device_box, label, light, start, tally):
        layout.addWidget(widget)
    layout.addLayout(btn_row)
    window.setStyleSheet("QLabel,QComboBox,QPushButton {font-size:15px;padding:4px;}")
    samples = []
    latencies_ms = []
    worker = None
    active_device = ""

    TONE_STYLES = {
        "ok": "background:#f0fdf4;color:#166534;border:1px solid #86efac;border-radius:6px;padding:8px;font-size:14px;font-weight:600;",
        "fail": "background:#fef2f2;color:#991b1b;border:1px solid #fca5a5;border-radius:6px;padding:8px;font-size:14px;font-weight:600;",
        "warn": "background:#fffbeb;color:#92400e;border:1px solid #fcd34d;border-radius:6px;padding:8px;font-size:14px;font-weight:600;",
    }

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
        for w in (camera_box, device_box, label, light, start, view_report):
            w.setEnabled(True)

    def show_report_dialog():
        try:
            compared, text = build_report()
        except Exception as exc:
            status.setText(f"Không tạo được báo cáo: {exc}")
            return
        if not compared:
            text = "Chưa có lượt đo nào được lưu trong face-lab/pad_trials.jsonl.\nHãy bấm 'Bắt đầu lượt đo' để thu ít nhất 1 lượt."
        dlg = QDialog(window)
        dlg.setWindowTitle("Bảng kết quả hiệu chỉnh chống giả mạo")
        dlg.resize(860, 520)
        dlg_layout = QVBoxLayout(dlg)
        box = QPlainTextEdit()
        box.setReadOnly(True)
        box.setPlainText(text)
        box.setStyleSheet("font-family: Consolas, 'Courier New', monospace; font-size: 13px;")
        close_btn = QPushButton("Đóng")
        close_btn.clicked.connect(dlg.accept)
        dlg_layout.addWidget(box)
        dlg_layout.addWidget(close_btn)
        dlg.exec()

    def result(value):
        if worker is None or not worker._dang_chay or not value:
            return
        samples.append(value)
        ms_text = f" · {latencies_ms[-1]:.0f} ms" if latencies_ms else ""
        if "score" in value:
            live_info = f"điểm {value['score']:.3f}"
        else:
            err_code = value.get("error", "?")
            live_info = f"lỗi: {ERROR_LABELS.get(err_code, err_code)}"
        status.setText(f"{label.currentText()} · {len(samples)}/{N} · {live_info}{ms_text} · Giữ mẫu trong khung hình")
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
        summary = summarize_trial(row, threshold=DEFAULT_THRESHOLD, avg_ms=avg_ms)
        valid = summary["valid_frames"]
        counts[kind] += int(valid > 0)
        tally.setText("  •  ".join(f"{name}: {counts[k]}" for k, name in LABELS.items()))
        result_box.setStyleSheet(TONE_STYLES[summary["tone"]])
        result_box.setText(summary["text"])
        status.setText("Đã lưu lượt đo. Xem tóm tắt phía dưới hoặc bấm 'Xem bảng kết quả'.")
        print(summary["text"].replace("\n", " | "), flush=True)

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
        for w in (camera_box, device_box, label, light, start, view_report):
            w.setEnabled(False)
        if loaded_device != selected_compute:
            status.setText(f"Đang nạp model AI ({device_box.currentText()})…")
            app.processEvents()
            try:
                ensure_models(selected_compute)
                refresh_compute_info()
            except Exception as exc:
                for w in (camera_box, device_box, label, light, start, view_report):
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
    view_report.clicked.connect(show_report_dialog)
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
