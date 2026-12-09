"""Vercel Serverless entrypoint exposing the FastAPI application."""

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
backend_str = str(BACKEND_DIR)

if backend_str not in sys.path:
    sys.path.insert(0, backend_str)

# Prevent root `api/` namespace from shadowing `backend/api/`
sys.modules.pop("api", None)

from main import app  # noqa: E402, F401
