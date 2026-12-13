"""Environment-driven configuration for the public MathLibrary server.

Nothing here contains a real secret: values come from environment variables
(or a .env file that is never committed). See deploy/.env.example.
"""
from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "MathLibrary"
BASE_DIR = Path(__file__).resolve().parent.parent
CLOUD_DIR = BASE_DIR / "cloud"
STATIC_DIR = BASE_DIR / "static"


def _load_env_file(path: Path) -> None:
    """Tiny .env loader (KEY=VALUE) so local runs are convenient.

    Existing environment variables always win over the file.
    """
    if not path.is_file():
        return
    try:
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except OSError:
        pass


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def _env_bool(name: str, default: bool) -> bool:
    raw = _env(name, "1" if default else "0").lower()
    return raw in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


class Settings:
    def __init__(self) -> None:
        env_file = _env("ENV_FILE")
        if env_file:
            _load_env_file(Path(env_file))
        else:
            _load_env_file(BASE_DIR / "deploy" / ".env")
            _load_env_file(BASE_DIR / ".env")

        self.app_name = APP_NAME
        self.mode = "cloud"
        self.env = _env("ENV", "development").lower()
        # Render exposes the public URL automatically, so the first deploy
        # works before any variable is typed in the dashboard.
        self.public_url = (
            _env("PUBLIC_URL")
            or _env("RENDER_EXTERNAL_URL")
            or "http://127.0.0.1:9000"
        ).rstrip("/")
        self.contact_email = _env("CONTACT_EMAIL")

        self.secret_key = _env("SECRET_KEY")
        # Docker Compose interpolates "$" in .env files, so generated hashes
        # are written with "$$". Running without Compose (or from a dashboard
        # variable) leaves the value untouched; unescaping is idempotent.
        self.admin_password_hash = _env("ADMIN_PASSWORD_HASH").replace("$$", "$")
        self.admin_password = _env("ADMIN_PASSWORD").replace("$$", "$")
        self.sync_token = _env("SYNC_TOKEN")

        self.database_url = _env(
            "DATABASE_URL",
            f"sqlite:///{(BASE_DIR / 'cloud.db').as_posix()}",
        )

        self.storage_backend = _env("STORAGE_BACKEND", "local").lower()
        self.storage_dir = Path(_env("STORAGE_DIR", str(BASE_DIR / "cloud-data" / "pdfs"))).resolve()
        self.s3_bucket = _env("S3_BUCKET")
        self.s3_endpoint = _env("S3_ENDPOINT")
        self.s3_region = _env("S3_REGION", "auto")
        self.s3_access_key = _env("S3_ACCESS_KEY_ID")
        self.s3_secret_key = _env("S3_SECRET_ACCESS_KEY")
        self.s3_prefix = _env("S3_PREFIX", "mathlibrary").strip("/")

        self.max_upload_mb = _env_int("MAX_UPLOAD_MB", 60)
        self.session_hours = _env_int("SESSION_HOURS", 12)
        self.cookie_secure = _env_bool(
            "SESSION_COOKIE_SECURE", self.public_url.startswith("https://")
        )
        self.behind_proxy = _env_bool("BEHIND_PROXY", True)
        self.trusted_hosts = [h.strip() for h in _env("TRUSTED_HOSTS").split(",") if h.strip()]
        if not self.trusted_hosts and self.public_url:
            from urllib.parse import urlparse as _urlparse

            host = _urlparse(self.public_url).netloc
            if host:
                self.trusted_hosts = [host]
        self.log_retention = _env_int("LOG_RETENTION", 2000)

    @property
    def is_production(self) -> bool:
        return self.env in ("production", "prod")

    def validate(self) -> list[str]:
        """Return a list of fatal configuration problems."""
        problems: list[str] = []
        if not self.secret_key:
            problems.append("SECRET_KEY is not set (required to sign admin sessions).")
        if not (self.admin_password_hash or self.admin_password):
            problems.append(
                "ADMIN_PASSWORD_HASH (or ADMIN_PASSWORD) is not set: nobody could log in."
            )
        if not self.sync_token or len(self.sync_token) < 24:
            problems.append("SYNC_TOKEN is missing or too short (use at least 32 random characters).")
        if self.storage_backend == "s3":
            if not self.s3_bucket:
                problems.append("STORAGE_BACKEND=s3 requires S3_BUCKET.")
            if not (self.s3_access_key and self.s3_secret_key):
                problems.append("STORAGE_BACKEND=s3 requires S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY.")
        elif self.storage_backend not in ("local", "db"):
            problems.append("STORAGE_BACKEND must be 'local', 'db' or 's3'.")
        if self.is_production and not self.public_url.startswith("https://"):
            problems.append("PUBLIC_URL must use https:// in production.")
        return problems


_settings: Settings | None = None


def get_settings(force_reload: bool = False) -> Settings:
    global _settings
    if _settings is None or force_reload:
        _settings = Settings()
    return _settings
