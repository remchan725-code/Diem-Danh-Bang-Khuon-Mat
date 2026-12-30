"""Copy only this file to a protected, isolated Vercel test build after approval."""
import hashlib
import hmac
import json
import os

from cryptography.fernet import Fernet
from fastapi import FastAPI, Request, Response

PIN = "UNCONFIGURED"
LIMIT = 128 * 1024
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def verify(body, pin, key):
    if not body or len(body) > LIMIT or not hmac.compare_digest(hashlib.sha256(body).hexdigest(), pin):
        return False
    try:
        challenge = json.loads(body)
        nonce = bytes.fromhex(challenge["nonce"])
        rows = challenge["samples"]
        if len(nonce) != 32 or not rows:
            return False
        cipher = Fernet(key)
        for token, expected in rows:
            vector = cipher.decrypt(token.encode("ascii"))
            if len(vector) != 2048 or not hmac.compare_digest(
                    hashlib.sha256(nonce + vector).hexdigest(), expected):
                return False
        return True
    except Exception:
        return False


@app.post("/api/check")
async def check(request: Request):
    headers = {"Cache-Control": "private, no-store"}
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > LIMIT:
            return Response(status_code=404, headers=headers)
        body.extend(chunk)
    ok = verify(bytes(body), PIN, os.getenv("FERNET_KEY", ""))
    return Response(status_code=204 if ok else 404, headers=headers)
