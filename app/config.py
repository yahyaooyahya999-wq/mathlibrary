from pathlib import Path
import os
import sys

APP_NAME = "MathLibrary"
# Bind on all interfaces so the library is reachable from the local network (iPad, phone...)
HOST = "0.0.0.0"
PORT = 8765
LOCAL_HOST = "127.0.0.1"
BASE_URL = f"http://{LOCAL_HOST}:{PORT}"

# Project root (where the code lives)
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Default library location: inside user's Documents/MathLibrary (easy to find in Explorer)
# Can be overridden by env var MATHLIBRARY_ROOT
_default_library = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Documents" / APP_NAME
LIBRARY_ROOT = Path(os.environ.get("MATHLIBRARY_ROOT", str(_default_library))).resolve()

DB_PATH = PROJECT_ROOT / "mathlibrary.db"
LOG_PATH = PROJECT_ROOT / "mathlibrary.log"
LOCK_PATH = PROJECT_ROOT / "server.lock"

# Curriculum lives in shared/ so the public cloud app uses the same layout.
from shared.curriculum import (  # noqa: E402  (import after path setup above)
    SUBJECTS,
    CATEGORIES,
    INITIAL_CHAPTERS,
    MATH_CHAPTERS_ALL,
)
