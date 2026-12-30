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
