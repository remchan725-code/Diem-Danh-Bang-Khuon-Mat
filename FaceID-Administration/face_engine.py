"""CPU-only inference for the two buffalo_l networks used for enrollment."""
import base64
import hashlib
import os
from io import BytesIO
import threading
from pathlib import Path
from zipfile import ZipFile

os.environ.setdefault("OPENCV_IO_MAX_IMAGE_PIXELS", "20000000")
import cv2
import numpy as np
import onnxruntime as ort
import requests

WEIGHTS = {
    "det_10g.onnx": "5838f7fe053675b1c7a08b633df49e7af5495cee0493c7dcf6697200b85b5b91",
    "w600k_r50.onnx": "4c06341c33c2ca1f86781dab0e829f88ad5b64be9fba56e56bc9ebdefc619e43",
}
URL = "https://github.com/deepinsight/insightface/releases/download/model-zoo/buffalo_l.zip"
LOCK = threading.Lock()
_sessions = None


def verified(path):
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == WEIGHTS[path.name]


def networks():
    global _sessions
    if _sessions:
        return _sessions
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1
    opts.inter_op_num_threads = 1
    opts.enable_cpu_mem_arena = False

    def session(source):
        return ort.InferenceSession(source, opts, providers=["CPUExecutionProvider"])

    if os.getenv("FACE_WEIGHTS"):
        root = Path(os.environ["FACE_WEIGHTS"])
        if not all(verified(root / name) for name in WEIGHTS):
            raise ValueError("Local model mismatch")
        _sessions = [session(str(root / name)) for name in WEIGHTS]
    else:
        # Vercel unpacks Python dependencies under /tmp. Avoid a second archive on disk.
        with BytesIO() as archive, requests.get(URL, stream=True, timeout=(8, 40)) as response:
            response.raise_for_status()
            for chunk in response.iter_content(1024 * 1024):
                archive.write(chunk)
                if archive.tell() > 320_000_000:
                    raise ValueError("Unexpected archive size")
            models = []
            with ZipFile(archive) as bundle:
                for name, digest in WEIGHTS.items():
                    item = next(i for i in bundle.infolist() if Path(i.filename).name == name)
                    if item.file_size > 180_000_000:
                        raise ValueError("Unexpected model size")
                    weights = bundle.read(item)
                    if hashlib.sha256(weights).hexdigest() != digest:
                        raise ValueError("Model mismatch")
                    models.append(session(weights))
            _sessions = models
    return _sessions


class PhotoError(ValueError):
    """A public, actionable validation error without biometric data."""


def same_detection(first, second, boxes, landmarks):
    # Keep genuinely different faces, even if their bounding boxes overlap.
    a, b = (np.asarray(boxes[i]) for i in (first, second))
    size = np.minimum(a[2:], b[2:]).min()
    if size <= 0:
        return False
    overlap = np.minimum(a[:2]+a[2:], b[:2]+b[2:]) - np.maximum(a[:2], b[:2])
    if np.maximum(overlap, 0).prod() < .8 * min(a[2:].prod(), b[2:].prod()):
        return False
    distance = np.linalg.norm(landmarks[first]-landmarks[second], axis=1)
    return distance.max() <= .06 * size


def locate(image, detector, *, centered=False):
    h, w = image.shape[:2]
    size = (int(w * 640 / max(h, w)), int(h * 640 / max(h, w)))
    if min(size) < 32:
        raise ValueError("Invalid proportions")
    canvas = np.zeros((640, 640, 3), np.uint8)
    offset = (640 - np.array(size)) // 2 if centered else np.zeros(2, dtype=int)
    ox, oy = offset
    canvas[oy:oy+size[1], ox:ox+size[0]] = cv2.resize(image, size)
    blob = cv2.dnn.blobFromImage(canvas, 1 / 128, (640, 640), (127.5,) * 3, swapRB=True)
    out = detector.run(None, {detector.get_inputs()[0].name: blob})
    boxes, scores, landmarks = [], [], []
    for i, stride in enumerate((8, 16, 32)):
        width = 640 // stride
        for j in np.flatnonzero(out[i].ravel() >= 0.5):
            center = np.array([(j // 2) % width, (j // 2) // width]) * stride
            l, t, r, b = out[i + 3][j] * stride
            x, y = center - offset
            if x+r <= 0 or y+b <= 0 or x-l >= size[0] or y-t >= size[1]:
                continue  # Entirely in letterbox padding.
            boxes.append([x - l, y - t, l + r, t + b])
            scores.append(float(out[i][j, 0]))
            landmarks.append(out[i + 6][j].reshape(5, 2) * stride + center - offset)
    keep = np.asarray(cv2.dnn.NMSBoxes(boxes, scores, 0.49, 0.4)).reshape(-1)
    if not len(keep):
        if not centered and w > h:
            return locate(image, detector, centered=True)
        raise PhotoError("Không tìm thấy khuôn mặt. Hãy đến gần camera, nhìn thẳng và bật đèn phía trước.")
    idx = keep[0]
    if any(not same_detection(idx, other, boxes, landmarks) for other in keep[1:]):
        raise PhotoError("Phát hiện nhiều khuôn mặt. Hãy kiểm tra người, ảnh hoặc màn hình phía sau và chụp lại.")
    scale = np.array([w, h]) / size
    return np.array(boxes[idx]) * np.tile(scale, 2), landmarks[idx] * scale, scores[idx]


def detect(image, detector):
    box, points, score = locate(image, detector)
    x, y, dx, dy = box
    crop = image[max(0, int(y)):int(y + dy), max(0, int(x)):int(x + dx)]
    if min(crop.shape[:2]) < 2:
        raise ValueError("Invalid crop")
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    method = cv2.INTER_AREA if min(gray.shape) > 112 else cv2.INTER_LINEAR
    sharpness = cv2.Laplacian(cv2.resize(gray, (112, 112), interpolation=method), cv2.CV_64F).var()
    if not 40 <= gray.mean() <= 220:
        raise PhotoError("Khuôn mặt quá tối hoặc quá sáng. Hãy chọn nơi có ánh sáng đều.")
    if sharpness < 35:
        raise PhotoError("Khuôn mặt bị mờ. Hãy giữ máy ổn định và lấy nét lại.")
    # Retry a single close-up at a standard face height. Quality and face
    # count above always use the original frame, never the smaller view.
    if score < 0.9 and dy >= 0.4 * image.shape[0]:
        factor = 128 / dy
        offset = 320 - (box[:2] + box[2:] / 2) * factor
        matrix = np.array([[factor, 0, offset[0]], [0, factor, offset[1]]])
        view = cv2.warpAffine(image, matrix, (640, 640))
        try:
            second, landmarks, confidence = locate(view, detector)
        except PhotoError as exc:
            raise PhotoError("Không xác định chắc chắn khuôn mặt. Hãy lùi xa camera một chút.") from exc
        second[:2] -= offset
        second /= factor
        overlap = np.minimum(box[:2] + box[2:], second[:2] + second[2:]) - np.maximum(box[:2], second[:2])
        area = np.maximum(overlap, 0).prod()
        if area >= 0.7 * (dx * dy + second[2:].prod() - area):
            points, score = (landmarks - offset) / factor, confidence
    if score < 0.9:
        raise PhotoError("Đã thấy một khuôn mặt nhưng chưa đủ rõ để xác nhận. Hãy nhìn thẳng, chỉnh ánh sáng và chụp lại.")
    return points, score


def extract(raw):
    if not raw.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
        raise ValueError("Unsupported image")
    image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Invalid image")
    detector, recognizer = networks()
    points, confidence = detect(image, detector)
    # Least squares similarity transform to ArcFace's five-point 112px template.
    target = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                       [41.5493, 92.3655], [70.7299, 92.2041]])
    design = np.array([[x, -y, 1, 0] if axis == 0 else [y, x, 0, 1]
                       for x, y in points for axis in (0, 1)])
    a, b, tx, ty = np.linalg.lstsq(design, target.ravel(), rcond=None)[0]
    aligned = cv2.warpAffine(image, np.array([[a, -b, tx], [b, a, ty]]), (112, 112))
    blob = cv2.dnn.blobFromImage(aligned, 1 / 127.5, (112, 112), (127.5,) * 3, swapRB=True)
    vector = recognizer.run(None, {recognizer.get_inputs()[0].name: blob})[0].reshape(512)
    scale = min(1, 240 / max(image.shape[:2]))
    thumb = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    ok, jpeg = cv2.imencode(".jpg", thumb, [cv2.IMWRITE_JPEG_QUALITY, 70])
    if not ok or not np.isfinite(vector).all():
        raise ValueError("Invalid template")
    return vector, confidence, "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
