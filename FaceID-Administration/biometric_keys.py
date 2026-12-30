"""Server only. First key writes, all keys read during a staged rotation."""
import base64
import os

import numpy as np
from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

JPEG = "data:image/jpeg;base64,"


class KeyRing:
    def __init__(self):
        keys = [os.environ.get("FERNET_KEY", "")]
        keys.extend(k.strip() for k in os.getenv("FERNET_PREVIOUS_KEYS", "").split(",") if k.strip())
        if not keys[0] or len(set(keys)) != len(keys):
            raise ValueError("Missing or repeated biometric key")
        self.vectors = MultiFernet([Fernet(k) for k in keys])
        self.previews = [
            AESGCM(HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                        info=b"faceid/review/jpeg/v1").derive(base64.urlsafe_b64decode(k)))
            for k in keys
        ]

    @staticmethod
    def validate(vector):
        v = np.asarray(vector, dtype="<f4")
        if v.shape != (512,) or not np.isfinite(v).all() or not np.linalg.norm(v.astype(float)):
            raise ValueError("Invalid biometric template")
        return v

    def seal(self, vector):
        return self.vectors.encrypt(self.validate(vector).tobytes())

    def open(self, cipher):
        try:
            return self.validate(np.frombuffer(self.vectors.decrypt(bytes(cipher)), dtype="<f4"))
        except InvalidToken:
            raise ValueError("Unreadable biometric template") from None

    @staticmethod
    def context(student, cipher):
        import hashlib
        return f"faceid:v1:{int(student)}:".encode() + hashlib.sha256(bytes(cipher)).digest()

    def preview(self, data, student, cipher):
        if not data or not data.startswith(JPEG):
            raise ValueError("Missing JPEG")
        raw = base64.b64decode(data[len(JPEG):], validate=True)
        if not raw.startswith(b"\xff\xd8\xff") or len(raw) > 149900:
            raise ValueError("Invalid JPEG")
        nonce = os.urandom(12)
        encrypted = self.previews[0].encrypt(nonce, raw, self.context(student, cipher))
        return "v1:" + base64.b64encode(nonce + encrypted).decode()

    def read_preview(self, data, student, cipher):
        if not data or not data.startswith("v1:"):
            raise ValueError("Missing encrypted preview")
        blob = base64.b64decode(data[3:], validate=True)
        for key in self.previews:
            try:
                raw = key.decrypt(blob[:12], blob[12:], self.context(student, cipher))
                return JPEG + base64.b64encode(raw).decode()
            except InvalidTag:
                continue
        raise ValueError("Unreadable preview")
