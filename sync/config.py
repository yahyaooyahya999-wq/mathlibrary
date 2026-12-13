"""Configuration of the Windows sync agent.

Reads ``sync/sync_config.json`` and allows environment overrides so the agent
can also run from a service manager:

    MATHLIBRARY_SYNC_API=https://library.example.com
    MATHLIBRARY_SYNC_TOKEN=...
    MATHLIBRARY_ROOT=C:\\Users\\me\\Documents\\MathLibrary

The token is a secret: keep this folder private. It grants write access to the
publishing API only (not to the administration panel).
"""
from __future__ import annotations

import json
import os
import socket
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "sync" / "sync_config.json"


def _default_library_root() -> Path:
    return Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Documents" / "MathLibrary"


@dataclass
class SyncConfig:
    api_base: str
    token: str
    library_root: Path
    interval_seconds: int = 15
    max_file_mb: int = 60
    state_db: Path = PROJECT_ROOT / "sync" / "sync_state.db"
    status_file: Path = PROJECT_ROOT / "sync" / "status.json"
    log_file: Path = PROJECT_ROOT / "sync" / "sync.log"
    allow_mass_delete: bool = False
    hostname: str = ""

    def validate(self) -> list[str]:
        problems = []
        if not self.api_base or not self.api_base.startswith(("http://", "https://")):
            problems.append("api_base doit être une URL http(s) valide.")
        if not self.token or len(self.token) < 20:
            problems.append("token manquant ou trop court.")
        if not str(self.library_root):
            problems.append("library_root manquant.")
        if self.interval_seconds < 3:
            problems.append("interval_seconds doit être >= 3.")
        if self.max_file_mb < 1:
            problems.append("max_file_mb doit être >= 1.")
        if self.api_base.startswith("http://") and not self.api_base.startswith("http://127.0.0.1") and not self.api_base.startswith("http://localhost"):
            problems.append("En production, utilisez une URL https:// (le jeton ne doit pas circuler en clair).")
        return problems

    @property
    def manifest_url(self) -> str:
        return self.api_base.rstrip("/")


def load_config(path: str | Path | None = None) -> SyncConfig:
    config_path = Path(path) if path else DEFAULT_CONFIG_PATH
    data: dict = {}
    if config_path.is_file():
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise SystemExit(f"Impossible de lire {config_path}: {exc}") from exc

    api_base = (os.environ.get("MATHLIBRARY_SYNC_API") or data.get("api_base") or "").strip().rstrip("/")
    token = (os.environ.get("MATHLIBRARY_SYNC_TOKEN") or data.get("token") or "").strip()
    library_root = Path(
        os.environ.get("MATHLIBRARY_ROOT") or data.get("library_root") or _default_library_root()
    )
    interval = int(os.environ.get("MATHLIBRARY_SYNC_INTERVAL") or data.get("interval_seconds") or 15)
    max_mb = int(data.get("max_file_mb") or 60)

    def _resolve(value, default):
        if not value:
            return default
        p = Path(str(value))
        return p if p.is_absolute() else (PROJECT_ROOT / p)

    return SyncConfig(
        api_base=api_base,
        token=token,
        library_root=library_root,
        interval_seconds=interval,
        max_file_mb=max_mb,
        state_db=_resolve(data.get("state_db"), PROJECT_ROOT / "sync" / "sync_state.db"),
        status_file=_resolve(data.get("status_file"), PROJECT_ROOT / "sync" / "status.json"),
        log_file=_resolve(data.get("log_file"), PROJECT_ROOT / "sync" / "sync.log"),
        allow_mass_delete=bool(data.get("allow_mass_delete", False)),
        hostname=socket.gethostname(),
    )


CONFIG_TEMPLATE = {
    "api_base": "https://votre-domaine.example",
    "token": "COLLEZ_ICI_LE_SYNC_TOKEN_GENERE_SUR_LE_SERVEUR",
    "library_root": str(_default_library_root()),
    "interval_seconds": 15,
    "max_file_mb": 60,
    "allow_mass_delete": False,
}
