"""Settings. Every value can be overridden with an environment variable or .env file."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("PLANNER_DATA_DIR", BASE_DIR / "data"))

# MySQL is the intended database. Without DATABASE_URL the app falls back to a
# local SQLite file so it can be tried before MySQL is set up.
DATABASE_URL = os.getenv("DATABASE_URL") or f"sqlite:///{(DATA_DIR / 'planner.db').as_posix()}"

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
if GEMINI_API_KEY.startswith("your-"):
    GEMINI_API_KEY = ""
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")
GEMINI_TIMEOUT = int(os.getenv("GEMINI_TIMEOUT", "40"))

MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "10"))
