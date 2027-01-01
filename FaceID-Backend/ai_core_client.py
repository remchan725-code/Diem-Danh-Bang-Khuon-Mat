import base64
import os

import httpx


AI_CORE_BASE_URL = os.getenv("AI_CORE_BASE_URL", "http://127.0.0.1:8001").rstrip("/")


class InferenceBusy(RuntimeError):
    """The AI queue is full. Do not count this as a biometric rejection."""


def _check_capacity(response):
    if response.status_code == 503 and response.headers.get("Retry-After") == "1":
        raise InferenceBusy("AI đang bận, vui lòng thử lại.")


def register_face(image_bytes: bytes) -> dict:
    response = httpx.post(
        f"{AI_CORE_BASE_URL}/api/v1/register-face",
        files={"file": ("face.jpg", image_bytes, "image/jpeg")},
        timeout=30.0,
    )
    _check_capacity(response)
    response.raise_for_status()
    data = response.json()

    if not data.get("faces"):
        return {
            "error_code": data.get("error_code"), "message": data.get("message"),
            "vector": [], "confidence": 0.0, "bbox": None,
            "face_count": data.get("face_count", 0),
        }

    face = data["faces"][0]
    return {
        "vector": face["embedding"],
        "confidence": face["confidence"],
        "bbox": face["bbox"],
        "face_count": data.get("face_count", 1),
    }


def process_frame(base64_image: str, *, check_passive=False) -> list:
    encoded_data = base64_image.split(",")[-1]
    response = httpx.post(
        f"{AI_CORE_BASE_URL}/api/v1/process-frame",
        json={"image_base64": encoded_data, "check_passive": check_passive},
        timeout=15.0,
    )
    _check_capacity(response)
    if response.status_code == 503:
        raise RuntimeError("AI Core chưa sẵn sàng. Kiểm tra cấu hình mô hình.")
    response.raise_for_status()
    data = response.json()
    return [
        {"error_code": face["error_code"], "message": face.get("message"), "bbox": face["bbox"]}
        if face.get("error_code") in ("anh_mo", "anh_loi") else
        {"vector": face["embedding"], "confidence": face["confidence"], "bbox": face["bbox"],
         "nose_offset": face.get("nose_offset"), "pad_real": face.get("pad_real")}
        for face in data.get("faces", [])
    ]
