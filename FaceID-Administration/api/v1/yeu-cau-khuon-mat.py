"""Same-origin Vercel endpoint. No raw images or embeddings in logs/responses."""
import os
import secrets
import sys
from pathlib import Path

import requests
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import face_engine as engine
from biometric_keys import KeyRing
import numpy as np

app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
PATH = "/api/v1/yeu-cau-khuon-mat"
PREVIEW = os.getenv("VERCEL_ENV") == "preview"
DB = os.getenv("VITE_SUPABASE_URL", "").rstrip("/")
PUBLISHABLE = os.getenv("VITE_SUPABASE_PUBLISHABLE_KEY", "")
SUBMIT = os.getenv("FACE_SUBMIT_SECRET", "")


def configured():
    try:
        KeyRing()
    except ValueError:
        return False
    return bool(DB.startswith("https://") and PUBLISHABLE and SUBMIT)


@app.get(PATH)
def health(request: Request, review: int | None = None):
    token = request.headers.get("authorization", "")
    headers = {"apikey": PUBLISHABLE, "Authorization": token}
    if review is not None:
        if not token.startswith("Bearer ") or not configured() or review <= 0:
            raise HTTPException(403, "Không có quyền xem ảnh")
        headers["x-face-submit"] = SUBMIT
        response = rest("POST", "rpc/face_review_data", headers,
                        {"p_request": review})
        if response.status_code != 200:
            raise HTTPException(403, "Không có quyền xem hoặc yêu cầu đã đóng")
        try:
            data = response.json()
            ring = KeyRing()
            cipher = bytes.fromhex(data["cipher"])
            ring.open(cipher)
            image = ring.read_preview(data["preview"], data["student"], cipher)
        except (TypeError, KeyError, ValueError):
            raise HTTPException(503, "Không thể mở mẫu đối chiếu") from None
        return JSONResponse({"image": image}, headers={"Cache-Control": "private, no-store"})
    return JSONResponse({"service": "face-enrollment", "configured": configured(),
                         "preview": PREVIEW}, headers={"Cache-Control": "no-store"})


def rest(method, path, headers, payload=None):
    try:
        response = requests.request(method, DB + "/rest/v1/" + path, headers=headers, json=payload,
                                    timeout=(5, 12), allow_redirects=False)
    except requests.RequestException:
        raise HTTPException(503, "Không kết nối được cơ sở dữ liệu") from None
    if response.status_code == 401 or (response.status_code == 403 and "FACEID_SESSION_ENDED" in response.text):
        raise HTTPException(401, "Phiên đăng nhập đã kết thúc")
    if response.status_code >= 500:
        raise HTTPException(503, "Chưa thể xác minh quyền truy cập")
    return response


def infer(images):
    if not engine.LOCK.acquire(timeout=5):
        raise HTTPException(429, "Máy chủ đang xử lý ảnh khác")
    try:
        try:
            engine.networks()
        except Exception as exc:
            print("Model startup failed", type(exc).__name__, getattr(exc, "errno", None),
                  getattr(getattr(exc, "response", None), "status_code", None), flush=True)
            raise HTTPException(503, "AI chưa sẵn sàng") from None
        samples = []
        for index, image in enumerate(images, 1):
            try:
                samples.append(engine.extract(image))
            except engine.PhotoError as exc:
                raise HTTPException(400, f"Ảnh {index} – {exc}") from None
            except (ValueError, engine.cv2.error):
                raise HTTPException(400, f"Ảnh {index} – Không xử lý được ảnh. Hãy chọn JPEG hoặc PNG khác.") from None
        vector = np.mean([s[0] for s in samples], axis=0)
        norm = np.linalg.norm(vector)
        if not np.isfinite(norm) or not norm:
            raise HTTPException(400, "Mẫu không hợp lệ")
        return (vector / norm).astype(np.float32), round(float(np.mean([s[1] for s in samples])), 4), samples[0][2]
    finally:
        engine.LOCK.release()


@app.post(PATH)
async def submit(request: Request):
    token = request.headers.get("authorization", "")
    probe = os.getenv("FACE_PROBE_TOKEN", "")
    dry = PREVIEW and bool(probe) and secrets.compare_digest(token.encode(), ("Bearer " + probe).encode())
    if not token.isascii() or not token.startswith("Bearer ") or len(token) < 20:
        raise HTTPException(401, "Cần đăng nhập")
    headers = {"apikey": PUBLISHABLE, "Authorization": token}
    if not dry:
        if not configured():
            raise HTTPException(503, "Chưa cấu hình nhận mẫu")
        profile = await run_in_threadpool(rest, "GET", "rpc/face_submission_profile", headers)
        if profile.status_code != 200 or not profile.json():
            raise HTTPException(403, "Cần tài khoản sinh viên đã liên kết")
        owner = profile.json()
        if owner["pending"]:
            raise HTTPException(409, "Đang có yêu cầu chờ")
    size = request.headers.get("content-length", "")
    if not size.isdecimal() or not 0 < int(size) <= 4_400_000:
        raise HTTPException(413, "Ảnh vượt giới hạn")
    async with request.form(max_files=5, max_fields=3) as form:
        photos = form.getlist("anh")
        note = str(form.get("ghi_chu", "")).strip()
        if not 1 <= len(photos) <= 5 or len(note) > 500 or any(not hasattr(f, "read") for f in photos):
            raise HTTPException(400, "Dữ liệu không hợp lệ")
        if not dry:
            if str(owner["id"]) != form.get("sinh_vien_id"):
                raise HTTPException(403, "Sai hồ sơ")
            if owner["replacing"] and len(note) < 5:
                raise HTTPException(400, "Cần lý do cập nhật")
        images = [await f.read() for f in photos]
    vector, score, preview = await run_in_threadpool(infer, images)
    if dry:
        return {"dry_run": True, "dimensions": vector.size, "confidence": score, "images": len(images)}
    ring = KeyRing()
    cipher = ring.seal(vector)
    body = {"p_student": owner["id"], "p_note": note, "p_count": len(images),
            "p_score": score, "p_preview": ring.preview(preview, owner["id"], cipher),
            "p_cipher": cipher.hex()}
    headers["x-face-submit"] = SUBMIT
    saved = await run_in_threadpool(rest, "POST", "rpc/face_submission_create", headers, body)
    if saved.status_code not in (200, 201):
        raise HTTPException(saved.status_code if saved.status_code in (400, 403, 409) else 503, "Không thể lưu yêu cầu")
    return saved.json()
