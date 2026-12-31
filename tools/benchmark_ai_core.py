"""Offline benchmark on seeded noise. Never opens a camera or reads photos."""
import argparse
import asyncio
import base64
from collections import Counter, defaultdict
import gc
import json
import os
from pathlib import Path
import sys
import tempfile
from time import perf_counter
from unittest.mock import patch

import cv2
import numpy as np
import onnxruntime as ort
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "FaceID-Backend"))
os.environ["NO_ALBUMENTATIONS_UPDATE"] = "1"
from ai_service import insightface_run as core

MODELS = Path.home() / ".insightface" / "models" / "buffalo_l"
BOX = np.array([[200, 100, 440, 380, .99]], dtype=np.float32)
POINTS = np.array([[[270, 195], [370, 195], [320, 250], [280, 300], [360, 300]]],
                  dtype=np.float32)


def check_models():
    for file in ("det_10g.onnx", "w600k_r50.onnx", "1k3d68.onnx", "2d106det.onnx", "genderage.onnx"):
        if not (MODELS / file).is_file():
            raise FileNotFoundError(file)


def synthetic_frames(count=8):
    rng = np.random.default_rng(2027)
    for _ in range(count):
        image = rng.integers(0, 256, (480, 640, 3), dtype=np.uint8)
        ok, jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok:
            raise RuntimeError("JPEG encoding failed")
        yield core.FrameRequest(image_base64=base64.b64encode(jpeg).decode(), check_passive=True)


def verify_nodes(provider):
    """Independent execution trace for each file. Profiling stays out of timed runs."""
    files = [(MODELS / "det_10g.onnx", 640), (MODELS / "w600k_r50.onnx", 112),
             (core.passive.DEFAULT_PATH, 128)]
    with tempfile.TemporaryDirectory(dir=ROOT / "face-lab") as tmp:
        for path, size in files:
            options = ort.SessionOptions()
            options.log_severity_level = 3
            options.enable_profiling = True
            options.profile_file_prefix = str(Path(tmp) / path.stem)
            session = ort.InferenceSession(str(path), sess_options=options, providers=[provider])
            session.run(None, {session.get_inputs()[0].name: np.zeros((1, 3, size, size), np.float32)})
            events = json.loads(Path(session.end_profiling()).read_text(encoding="utf8"))
            nodes = Counter(event["args"]["provider"] for event in events
                            if event.get("args", {}).get("provider"))
            print(path.name, dict(nodes), flush=True)
            if not nodes[provider]:
                raise RuntimeError(f"No {provider} kernels observed for {path.name}")
            del session


def timed(func, samples, name):
    def call(*args, **kwargs):
        t = perf_counter()
        out = func(*args, **kwargs)
        samples[name].append((perf_counter()-t)*1000)
        return out
    return call


def fixed_geometry(detect):
    def synthetic_detection(*args, **kwargs):
        # Run the real detector, then inject geometry so later models always run.
        detect(*args, **kwargs)
        return BOX.copy(), POINTS.copy()
    return synthetic_detection


async def measure(model, frames, iterations):
    samples = defaultdict(list)
    detect = timed(model.det_model.detect, samples, "SCRFD")
    recognize = model.models["recognition"]
    outputs = []

    with patch.object(model.det_model, "detect", fixed_geometry(detect)), \
         patch.object(recognize, "get", timed(recognize.get, samples, "ArcFace")), \
         patch.object(core.passive, "real_score", timed(core.passive.real_score, samples, "PAD")):
        for i in range(-len(frames), iterations):
            t = perf_counter()
            result = await core.process_frame(frames[i % len(frames)])
            samples["total"].append((perf_counter()-t)*1000)
            row, = result["faces"]
            if len(row["embedding"]) != 512 or not 0 <= row["pad_real"] <= 1:
                raise RuntimeError("Bad model output")
            if i < 0:
                outputs.append([*row["embedding"], row["pad_real"], row["nose_offset"]])
            if i == -1:
                samples.clear()
    for name, values in samples.items():
        if len(values) != iterations:
            raise RuntimeError(f"Missing measurements for {name}")
        print(f"{name:8} mean={np.mean(values):.2f} p50={np.median(values):.2f} "
              f"p95={np.percentile(values,95):.2f} ms", flush=True)
    print(f"RSS={psutil.Process().memory_info().rss/2**20:.1f} MiB", flush=True)
    return np.asarray(outputs)


async def run(device, iterations, profile):
    check_models()
    from insightface.app import FaceAnalysis
    provider, = core.runtime_providers.resolve_providers(device)
    print(ort.__version__, provider, "iterations per configuration", iterations, flush=True)
    os.environ["FACE_PAD_MODEL"] = str(core.passive.DEFAULT_PATH)
    core.passive.configure_device(device)
    if core.passive.active_provider() != provider:
        raise RuntimeError("Unexpected PAD provider")
    if profile:
        verify_nodes(provider)
    frames = list(synthetic_frames())
    core.app_ai = FaceAnalysis(name="buffalo_l", providers=[provider])
    core.app_ai.prepare(ctx_id=-1 if device == "cpu" else 0, det_size=(640, 640))
    print("baseline", sorted(core.app_ai.models), flush=True)
    for model in core.app_ai.models.values():
        if model.session.get_providers()[0] != provider:
            raise RuntimeError("Unexpected baseline provider")
    baseline = await measure(core.app_ai, frames, iterations)
    core.app_ai = None
    del model
    gc.collect()
    core.load_ai_model(device)
    print("optimized", sorted(core.app_ai.models), flush=True)
    for model in core.app_ai.models.values():
        if model.session.get_providers()[0] != provider:
            raise RuntimeError("Unexpected optimized provider")
    optimized = await measure(core.app_ai, frames, iterations)
    np.testing.assert_allclose(baseline, optimized, rtol=1e-5, atol=1e-5, equal_nan=False)
    print("maximum absolute change", np.max(np.abs(baseline-optimized)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", required=True, choices=("cpu", "dml", "cuda"))
    parser.add_argument("--iterations", type=int, default=100)
    parser.add_argument("--profile", action="store_true")
    args = parser.parse_args()
    if args.iterations < 1:
        parser.error("iterations must be positive")
    asyncio.run(run(args.device, args.iterations, args.profile))
