"""Settings, read from environment variables (see .env.example)."""
import os
from pathlib import Path

APP_ENV = os.environ.get("APP_ENV", "development")  # "production" enforces a real secret

# Everything the app writes lives under DATA_DIR: database, uploads, markdown, vectors.
DATA_DIR = Path(os.environ.get("DATA_DIR", "data"))
RAW_DIR = DATA_DIR / "raw"
KB_DIR = DATA_DIR / "kb"
CHROMA_DIR = DATA_DIR / "chroma"
DATABASE_URL = os.environ.get(
    "DATABASE_URL", f"sqlite:///{(DATA_DIR / 'app.db').as_posix()}"
)

# Models served by Ollama (host is taken from OLLAMA_HOST by the ollama client).
# Changing EMBED_MODEL means every document must be re-indexed.
CHAT_MODEL = os.environ.get("CHAT_MODEL", "llama3.2:3b")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "nomic-embed-text")

_DEV_JWT_SECRET = "dev-only-change-me"
JWT_SECRET = os.environ.get("JWT_SECRET", _DEV_JWT_SECRET)
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = 60 * 8

if APP_ENV == "production" and (
    JWT_SECRET == _DEV_JWT_SECRET or len(JWT_SECRET.encode()) < 32
):
    raise RuntimeError(
        "APP_ENV=production needs JWT_SECRET set to a random value of at least "
        "32 bytes, e.g. python -c \"import secrets; print(secrets.token_urlsafe(48))\""
    )

MIN_MARKDOWN_CHARS = 50
MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_MB", "25")) * 1024 * 1024
