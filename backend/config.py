import os
import sys
from pathlib import Path
try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv(*_args, **_kwargs):
        return False

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

load_dotenv(REPO_ROOT / ".env")

CORPUS_DIR = REPO_ROOT / "corpus"
CORPUS_DIR.mkdir(parents=True, exist_ok=True)

APP_SECRET = os.getenv("APP_SECRET", "group4-emotion-qa-secret")
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "50")) * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md"}
BACKEND_MOCK_KB = os.getenv("BACKEND_MOCK_KB", "0").strip() == "1"
