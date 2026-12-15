"""Convenience launcher from the workspace root with automatic port fallback."""
import os
import socket
import sys
from pathlib import Path

APP_DIR = Path(__file__).parent / "CrimeVision_AI"
os.chdir(APP_DIR)
sys.path.insert(0, str(APP_DIR))

import uvicorn


def pick_port(preferred: int = 8000) -> int:
    for port in [preferred, 8001, 8008, 8080, 8085, 8888]:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return 0


if __name__ == "__main__":
    req_port = int(os.getenv("PORT", "8000"))
    port = pick_port(req_port)
    if port != req_port:
        print(f"[CrimeVision AI] Port {req_port} unavailable — starting on http://127.0.0.1:{port}")
    else:
        print(f"[CrimeVision AI] Starting on http://127.0.0.1:{port}")
    uvicorn.run("app:app", host="127.0.0.1", port=port, reload=True)
