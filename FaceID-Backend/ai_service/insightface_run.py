import base64
import logging
import os
import cv2
import numpy as np
from fastapi import FastAPI, File, UploadFile, HTTPException
from pydantic import BaseModel
from typing import List

if __package__:
    from . import passive, runtime_providers
else:
    import passive
    import runtime_providers

# Khởi tạo ứng dụng FastAPI
app = FastAPI(
    title="Smart Attendance AI Core Service",
    description="Microservice trích xuất Vector khuôn mặt phục vụ điểm danh thông minh",
    version="1.0.0"
)

# Biến toàn cục chứa Model AI (Singleton pattern để tránh load lại model mỗi request)
app_ai = None
_loaded_device: str | None = None
_active_provider: str = "CPUExecutionProvider"

# Experimental defaults, independent of detection confidence and cosine distance.
MIN_LIGHT = float(os.getenv("FACE_MIN_LIGHT", "40"))
MAX_LIGHT = float(os.getenv("FACE_MAX_LIGHT", "220"))
MIN_SHARPNESS = float(os.getenv("FACE_MIN_SHARPNESS", "35"))
if not (0 <= MIN_LIGHT < MAX_LIGHT <= 255 and 0 <= MIN_SHARPNESS < float("inf")):
    raise ValueError("Invalid face quality thresholds")


def quality_error(img, bbox):
    """Return a public reason for rejecting this face, or None."""
    h, w = img.shape[:2]
    x1, y1, x2, y2 = map(int, bbox)
    crop = img[max(0, y1):max(0, min(y2, h)), max(0, x1):max(0, min(x2, w))]
    if min(crop.shape[:2]) < 2:
        return "anh_loi", "Vùng khuôn mặt không hợp lệ"
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    light = gray.mean()
    if light < MIN_LIGHT:
        return "anh_loi", "Khuôn mặt thiếu sáng"
    if light > MAX_LIGHT:
        return "anh_loi", "Khuôn mặt quá sáng"
    # Normalize resolution so the sharpness score is comparable across boxes.
    resized = cv2.resize(gray, (112, 112), interpolation=cv2.INTER_AREA if min(gray.shape)>112 else cv2.INTER_LINEAR)
    if cv2.Laplacian(resized, cv2.CV_64F).var() < MIN_SHARPNESS:
        return "anh_mo", "Ảnh mờ, vui lòng giữ yên và lấy nét lại"
    return None

def _detect_loaded_providers(model) -> list[str]:
    """Read actual active ONNX providers from a loaded InsightFace FaceAnalysis instance."""
    for candidate in (
        getattr(model, "det_model", None),
        *getattr(model, "models", {}).values(),
    ):
        sess = getattr(candidate, "session", None)
        if sess is not None and hasattr(sess, "get_providers"):
            providers = list(sess.get_providers())
            if providers:
                return providers
    return []


def active_provider() -> str:
    return _active_provider


@app.on_event("startup")
def load_ai_model(device: str | None = None) -> str:
    from insightface.app import FaceAnalysis
    global app_ai, _loaded_device, _active_provider
    mode = runtime_providers.normalize_device(device)
    if app_ai is not None and _loaded_device == mode:
        return _active_provider

    providers = runtime_providers.resolve_providers(mode)
    has_gpu = any(p in runtime_providers.GPU_PROVIDER_ORDER for p in providers)
    # Ưu tiên GPU khả dụng (CUDA / ROCm / DirectML), fallback về CPU ở chế độ auto
    model = FaceAnalysis(
        name="buffalo_l",
        providers=providers,
    )
    # Kích thước det_size=(640, 640) cân bằng hoàn hảo giữa nhận diện xa và tốc độ
    model.prepare(ctx_id=0 if has_gpu else -1, det_size=(640, 640))
    actual = _detect_loaded_providers(model) or providers
    primary = runtime_providers.primary_provider(actual)
    if runtime_providers.is_strict_gpu_mode(mode) and primary == "CPUExecutionProvider":
        raise RuntimeError(
            "InsightFace không khởi tạo được trên GPU (ONNX Runtime đã fallback về CPU). "
            "Kiểm tra CUDA/cuDNN hoặc DirectML, hoặc chọn chế độ Tự động / CPU."
        )
    app_ai = model
    _loaded_device = mode
    _active_provider = primary
    print(f"[AI Core] InsightFace ready (ArcFace + SCRFD) on {runtime_providers.provider_label(primary)}")
    return primary

# Schema định dạng dữ liệu Base64 gửi lên từ Client
class FrameRequest(BaseModel):
    image_base64: str
    check_passive: bool = False

def format_face_object(face) -> dict:
    """Hàm bổ trợ chuẩn hóa dữ liệu Face của InsightFace sang kiểu Native Python (JSON Serializable)"""
    return {
        "bbox": face.bbox.astype(int).tolist(),  # Tọa độ khung [x1, y1, x2, y2]
        "confidence": float(face.det_score),     # Độ tin cậy phát hiện mặt (0.0 - 1.0)
        "embedding": face.embedding.tolist()    # Vector đặc trưng 512 chiều kiểu float
    }

@app.post("/api/v1/register-face", summary="Trích xuất Vector từ ảnh thẻ 3x4")
async def register_face(file: UploadFile = File(...)):
    """
    Endpoint nhận file ảnh nhị phân (UploadFile) từ form đăng ký sinh viên.
    Yêu cầu ảnh có đúng một khuôn mặt và trả về embedding của khuôn mặt đó.
    """
    contents = await file.read()
    if not contents:
        raise HTTPException(400, "Ảnh bị lỗi hoặc trống")
    nparr = np.frombuffer(contents, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

    if img is None:
        raise HTTPException(status_code=400, detail="File ảnh tải lên không đúng định dạng hoặc bị lỗi")

    # Tiến hành phát hiện và trích xuất
    faces = app_ai.get(img)

    if len(faces) != 1:
        return {
            "success": False,
            "message": "Ảnh phải chứa đúng một khuôn mặt",
            "face_count": len(faces),
            "faces": []
        }

    error = quality_error(img, faces[0].bbox)
    if error:
        return {"success": False, "error_code": error[0], "message": error[1],
                "face_count": 1, "faces": []}
    return {
        "success": True,
        "message": "Trích xuất vector thành công",
        "face_count": 1,
        "faces": [format_face_object(faces[0])]
    }

@app.post("/api/v1/process-frame", summary="Xử lý frame hình webcam thời gian thực")
async def process_frame(payload: FrameRequest):
    """
    Endpoint nhận chuỗi ảnh Base64 từ luồng Webcam của Frontend.
    Trả về danh sách tất cả các mặt xuất hiện trong khung hình kèm BBox và Vector 512-D.
    """
    try:
        # Cắt bỏ tiền tố Data URL (ví dụ: 'data:image/jpeg;base64,') nếu client gửi thừa
        encoded_data = payload.image_base64.split(",")[-1]
        image_bytes = base64.b64decode(encoded_data)
        nparr = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        if img is None:
            raise HTTPException(status_code=400, detail="Không thể giải mã chuỗi Base64 thành hình ảnh")

    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Lỗi định dạng Base64: {str(e)}")

    # Trích xuất toàn bộ khuôn mặt trong frame
    faces = app_ai.get(img)
    processed_faces = []
    for face in faces:
        error = quality_error(img, face.bbox)
        if error:
            processed_faces.append({"bbox": face.bbox.astype(int).tolist(),
                                    "error_code": error[0], "message": error[1]})
        else:
            result = format_face_object(face)
            if payload.check_passive:
                try:
                    result["pad_real"] = passive.real_score(img, face.bbox)
                except Exception as exc:
                    logging.exception("Passive face check failed")
                    raise HTTPException(503, "Không thể kiểm tra chống giả mạo.") from exc
            points = getattr(face, "kps", None)
            if points is not None and np.shape(points) == (5, 2) and np.isfinite(points).all():
                # Project nose displacement onto the eye axis to compensate for roll.
                left, right, nose = points[:3]
                axis = right - left
                scale = float(axis @ axis)
                if scale >= 20 ** 2:
                    result["nose_offset"] = float((nose - (left + right) / 2) @ axis / scale)
            processed_faces.append(result)

    return {
        "success": True,
        "face_count": len(processed_faces),
        "faces": processed_faces
    }

if __name__ == "__main__":
    import uvicorn
    
    current_dir = os.path.dirname(os.path.abspath(__file__))
    uvicorn.run(
        "insightface_run:app",
        host=os.getenv("AI_CORE_HOST", "0.0.0.0"),
        port=int(os.getenv("AI_CORE_PORT", "8001")),
        reload=True,
        app_dir=current_dir
    )
