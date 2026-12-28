import base64
import os

import httpx


AI_CORE_BASE_URL = os.getenv("AI_CORE_BASE_URL", "http://127.0.0.1:8001").rstrip("/")


def register_face(image_bytes: bytes) -> dict:
    response = httpx.post(
        f"{AI_CORE_BASE_URL}/api/v1/register-face",
        files={"file": ("face.jpg", image_bytes, "image/jpeg")},
        timeout=30.0,
    )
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


def process_frame(base64_image: str) -> list:
    encoded_data = base64_image.split(",")[-1]
    response = httpx.post(
        f"{AI_CORE_BASE_URL}/api/v1/process-frame",
        json={"image_base64": encoded_data},
        timeout=15.0,
    )
    response.raise_for_status()
    data = response.json()
    return [
        {"error_code": face["error_code"], "message": face.get("message"), "bbox": face["bbox"]}
        if face.get("error_code") in ("anh_mo", "anh_loi") else
        {"vector": face["embedding"], "confidence": face["confidence"], "bbox": face["bbox"],
         "nose_offset": face.get("nose_offset")}
        for face in data.get("faces", [])
    ]
