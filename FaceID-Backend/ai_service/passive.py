"""Open Model Zoo anti-spoof-mn3, original ONNX RGB input, class 0 = real."""
import hashlib
import os
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

if __package__:
    from . import runtime_providers
else:
    import runtime_providers

SHA384 = ("6de4534964b723397b3e8c995cadcf43bc007cc2f9930b95ae25f76adccece5d"
          "1d4d058d0b15117b9e4a9f758424f92a")
DEFAULT_PATH = Path(__file__).resolve().parents[2] / "face-lab" / "anti-spoof-mn3.onnx"
MEAN = np.array([151.2405, 119.5950, 107.8395], dtype=np.float32)
SCALE = np.array([63.0105, 56.4570, 55.0035], dtype=np.float32)
_DEVICE: str | None = None


def configure_device(device: str | None = None) -> str:
    """Set target execution mode ('auto', 'gpu', 'cuda', 'dml', 'rocm', 'cpu') or None for env."""
    global _DEVICE
    normalized = None if device is None else runtime_providers.normalize_device(device)
    if normalized != _DEVICE:
        _DEVICE = normalized
        session.cache_clear()
    return _effective_device()


def _effective_device() -> str:
    if _DEVICE is not None:
        return _DEVICE
    env_mode = os.getenv("FACE_PAD_DEVICE") or os.getenv("FACE_DEVICE") or "auto"
    return runtime_providers.normalize_device(env_mode)


def active_provider() -> str:
    return runtime_providers.primary_provider(session().get_providers())


@lru_cache(maxsize=1)
def session():
    import onnxruntime as ort
    data = Path(os.getenv("FACE_PAD_MODEL", DEFAULT_PATH)).read_bytes()
    if hashlib.sha384(data).hexdigest() != SHA384:
        raise ValueError("anti-spoof-mn3 checksum mismatch")
    mode = _effective_device()
    providers = runtime_providers.resolve_providers(mode)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    sess = ort.InferenceSession(data, sess_options=options, providers=providers)
    actual = runtime_providers.primary_provider(sess.get_providers())
    if runtime_providers.is_strict_gpu_mode(mode) and actual == "CPUExecutionProvider":
        raise RuntimeError(
            "Model chống giả mạo không chạy được trên GPU (ONNX Runtime đã fallback về CPU). "
            "Kiểm tra CUDA/cuDNN hoặc DirectML, hoặc chọn Tự động / CPU."
        )
    return sess


def real_score(image, bbox):
    h, w = image.shape[:2]
    x1, y1, x2, y2 = map(int, bbox)
    crop = image[max(0, y1):max(0, min(h, y2)), max(0, x1):max(0, min(w, x2))]
    if min(crop.shape[:2]) < 2:
        raise ValueError("Empty face crop")
    rgb = cv2.cvtColor(cv2.resize(crop, (128, 128)), cv2.COLOR_BGR2RGB)
    tensor = ((rgb.astype(np.float32) - MEAN) / SCALE).transpose(2, 0, 1)[None]
    output, = session().run(["output1"], {"actual_input_1": np.ascontiguousarray(tensor)})
    if (output.shape != (1, 2) or not np.isfinite(output).all()
            or (output < 0).any() or (output > 1).any() or not np.isclose(output.sum(), 1)):
        raise ValueError("Invalid anti-spoof-mn3 output")
    return float(output[0, 0])
