"""Loopback-only FastAPI and InsightFace for npm run test:faces:ai."""
import os
import socket
import sys
import threading
import time
from pathlib import Path

import requests
import uvicorn
from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "FaceID-Backend"))


def start(app):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    worker.start()
    while not server.started:
        if not worker.is_alive():
            raise RuntimeError("QA server failed to start")
        time.sleep(0.05)
    return f"http://127.0.0.1:{sock.getsockname()[1]}"


def run():
    auth_port, db_port, web_port = map(int, sys.argv[1:])
    os.environ.update(
        DB_HOST="127.0.0.1", DB_PORT=str(db_port), DB_NAME="postgres",
        DB_USER="postgres", DB_SSLMODE="disable", FERNET_KEY=Fernet.generate_key().decode(),
        SUPABASE_URL="https://qa.invalid", SUPABASE_PUBLISHABLE_KEY="local-qa",
        CORS_ALLOWED_ORIGINS=f"http://127.0.0.1:{web_port}",
        FRONTEND_ORIGIN="", CORS_ALLOW_ORIGIN_REGEX="", NO_PROXY="127.0.0.1,localhost",
    )
    if os.getenv("QA_FACE_SUBMIT"):
        import importlib.util
        from fastapi.middleware.cors import CORSMiddleware
        os.environ.update(FACE_SUBMIT_SECRET=os.environ["QA_FACE_SUBMIT"],
                          FACE_WEIGHTS=str(Path.home() / ".insightface/models/buffalo_l"),
                          VITE_SUPABASE_URL=f"http://127.0.0.1:{web_port}",
                          VITE_SUPABASE_PUBLISHABLE_KEY="qa", VERCEL_ENV="test")
        endpoint = Path(__file__).resolve().parents[1] / "FaceID-Administration/api/v1/yeu-cau-khuon-mat.py"
        spec = importlib.util.spec_from_file_location("enrollment", endpoint)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        # The Vite proxy to Docker PostgREST runs on HTTP loopback only.
        module.configured = lambda: True
        if os.getenv("QA_SYNTHETIC") == "1":
            import base64
            import numpy as np
            jpg = module.engine.cv2.imencode(".jpg", np.zeros((32, 32, 3), np.uint8))[1]
            preview = "data:image/jpeg;base64," + base64.b64encode(jpg).decode()
            module.infer = lambda _: (np.full(512, 512**-0.5, np.float32), .95, preview)
        module.app.add_middleware(CORSMiddleware, allow_origins=[os.environ["CORS_ALLOWED_ORIGINS"]],
                                  allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])
        print("QA_API=" + start(module.app), flush=True)
        sys.stdin.readline()
        return
    if os.getenv("QA_SECURITY") == "1":
        os.environ["AI_CORE_BASE_URL"] = "http://127.0.0.1:1"
    else:
        from ai_service.insightface_run import app as ai
        os.environ["AI_CORE_BASE_URL"] = start(ai)
    import main
    import teacher_auth

    # Docker GoTrue has no TLS gateway. Route only Auth's user lookup to it.
    class LocalAuth:
        RequestException = requests.RequestException

        @staticmethod
        def get(url, **kwargs):
            if url != "https://qa.invalid/auth/v1/user":
                raise ValueError("Unexpected Auth endpoint")
            return requests.get(f"http://127.0.0.1:{auth_port}/user", **kwargs)

    teacher_auth.requests = LocalAuth
    print("QA_API=" + start(main.app), flush=True)
    sys.stdin.readline()


if __name__ == "__main__":
    run()
