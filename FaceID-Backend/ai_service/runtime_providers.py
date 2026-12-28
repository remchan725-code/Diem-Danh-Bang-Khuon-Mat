"""ONNX Runtime execution provider selection with GPU->CPU fallback.

Supports NVIDIA CUDA (onnxruntime-gpu), AMD/Intel DirectML on Windows
(onnxruntime-directml), AMD ROCm on Linux, Apple CoreML, and CPU.
"""
from __future__ import annotations

import logging
import os

GPU_PROVIDER_ORDER = (
    "CUDAExecutionProvider",
    "ROCMExecutionProvider",
    "DmlExecutionProvider",
    "CoreMLExecutionProvider",
)
VALID_DEVICES = ("auto", "gpu", "cuda", "dml", "rocm", "cpu")
PROVIDER_LABELS = {
    "CUDAExecutionProvider": "GPU (NVIDIA CUDA)",
    "DmlExecutionProvider": "GPU (DirectML — AMD/Intel/DX12)",
    "ROCMExecutionProvider": "GPU (AMD ROCm)",
    "CoreMLExecutionProvider": "GPU (Apple CoreML)",
    "CPUExecutionProvider": "CPU",
}

_PRELOADED = False


def normalize_device(device: str | None = None) -> str:
    raw = os.getenv("FACE_DEVICE", "auto") if device is None else device
    mode = str(raw).strip().lower() or "auto"
    if mode not in VALID_DEVICES:
        raise ValueError(
            f"Chế độ thiết bị AI không hợp lệ: '{raw}'. "
            f"Hỗ trợ: {', '.join(VALID_DEVICES)}"
        )
    return mode


def is_strict_gpu_mode(device: str | None = None) -> bool:
    return normalize_device(device) in ("gpu", "cuda", "dml", "rocm")


def preload_gpu_dlls() -> None:
    """Preload pip-installed CUDA/cuDNN DLLs for ONNX Runtime on Windows/Linux."""
    global _PRELOADED
    if _PRELOADED:
        return
    _PRELOADED = True
    try:
        import onnxruntime as ort
        preload = getattr(ort, "preload_dlls", None)
        if callable(preload):
            preload()
    except Exception:
        logging.debug("Skipping onnxruntime.preload_dlls()", exc_info=True)


def available_providers() -> list[str]:
    preload_gpu_dlls()
    import onnxruntime as ort
    return list(ort.get_available_providers())


def resolve_providers(
    device: str | None = None,
    available: list[str] | tuple[str, ...] | None = None,
) -> list[str]:
    mode = normalize_device(device)
    if mode == "cpu":
        return ["CPUExecutionProvider"]

    avail = list(available) if available is not None else available_providers()
    gpus = [p for p in GPU_PROVIDER_ORDER if p in avail]

    if mode == "auto":
        return [*gpus, "CPUExecutionProvider"]

    if mode == "gpu":
        if not gpus:
            raise RuntimeError(
                "Không tìm thấy GPU provider (CUDA / DirectML / ROCm) trong ONNX Runtime. "
                "Cài onnxruntime-gpu (NVIDIA) hoặc onnxruntime-directml (AMD/Intel Windows), "
                "hoặc chọn chế độ Tự động / CPU."
            )
        return gpus

    required = {
        "cuda": (
            "CUDAExecutionProvider",
            "Chưa có CUDAExecutionProvider (NVIDIA CUDA). Kiểm tra onnxruntime-gpu và cuDNN, "
            "hoặc chọn chế độ Tự động / CPU.",
        ),
        "dml": (
            "DmlExecutionProvider",
            "Chưa có DmlExecutionProvider (DirectML cho AMD/Intel/DX12 trên Windows). "
            "Cài onnxruntime-directml thay cho onnxruntime-gpu, hoặc chọn Tự động / CPU.",
        ),
        "rocm": (
            "ROCMExecutionProvider",
            "Chưa có ROCMExecutionProvider (AMD ROCm trên Linux). Chọn chế độ Tự động / CPU.",
        ),
    }
    provider_name, error_message = required[mode]
    if provider_name not in avail:
        raise RuntimeError(error_message)
    return [provider_name]


def primary_provider(providers: list[str] | tuple[str, ...] | None) -> str:
    if not providers:
        return "CPUExecutionProvider"
    return str(providers[0])


def provider_label(provider: str) -> str:
    return PROVIDER_LABELS.get(provider, provider)


def gui_device_options(
    available: list[str] | tuple[str, ...] | None = None,
) -> list[tuple[str, str]]:
    """Return (mode_key, label) choices for GUI dropdowns."""
    avail = list(available) if available is not None else available_providers()
    gpus = [p for p in GPU_PROVIDER_ORDER if p in avail]
    if not gpus:
        return [
            ("auto", "Tự động (Hiện chỉ có CPU)"),
            ("gpu", "Chỉ GPU (Chưa khả dụng — thiếu CUDA/DirectML)"),
            ("cpu", "Chỉ CPU"),
        ]
    top_label = provider_label(gpus[0])
    options = [
        ("auto", f"Tự động (Ưu tiên {top_label} → fallback CPU)"),
        ("gpu", f"Chỉ {top_label}"),
        ("cpu", "Chỉ CPU"),
    ]
    return options
