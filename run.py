"""Convenience launcher from the workspace root."""
import os
import sys
from pathlib import Path

APP_DIR = Path(__file__).parent / "CrimeVision_AI"
os.chdir(APP_DIR)
sys.path.insert(0, str(APP_DIR))

import uvicorn

if __name__ == "__main__":
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=True)
