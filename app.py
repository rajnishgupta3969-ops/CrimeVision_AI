"""Root ASGI entrypoint so `uvicorn app:app` works from the repository root."""
import importlib.util
import os
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent / "CrimeVision_AI"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
os.chdir(APP_DIR)

_spec = importlib.util.spec_from_file_location("crimevision_backend", APP_DIR / "app.py")
if _spec is None or _spec.loader is None:
    raise RuntimeError(f"Could not load backend module from {APP_DIR / 'app.py'}")
_mod = importlib.util.module_from_spec(_spec)
sys.modules["crimevision_backend"] = _mod
_spec.loader.exec_module(_mod)

app = _mod.app
