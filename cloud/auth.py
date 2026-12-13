"""Authentication for the private administration area.

- One administrator account, password stored as a hash in the environment.
- Signed, HttpOnly session cookie (Flask session), SameSite=Lax.
- Brute-force throttling per client IP.
- Synchronisation endpoints use a separate long random bearer token.
"""
from __future__ import annotations

import hmac
import threading
import time
from functools import wraps
from urllib.parse import urlparse

from flask import current_app, jsonify, request, session
from werkzeug.security import check_password_hash

_FAIL_WINDOW = 15 * 60          # seconds
_MAX_FAILURES = 8
_LOCK_SECONDS = 15 * 60
_lock = threading.Lock()
_failures: dict[str, list[float]] = {}


def _settings():
    return current_app.extensions["settings"]


def _client_ip() -> str:
    return request.remote_addr or "unknown"


def is_authenticated() -> bool:
    if not session.get("admin"):
        return False
    exp = session.get("exp")
    try:
        if exp and float(exp) < time.time():
            session.clear()
            return False
    except (TypeError, ValueError):
        session.clear()
        return False
    return True


def login_session():
    settings = _settings()
    session.clear()
    session.permanent = True
    session["admin"] = True
    session["exp"] = time.time() + settings.session_hours * 3600


def logout_session():
    session.clear()


def verify_password(password: str) -> bool:
    settings = _settings()
    if not password:
        return False
    if settings.admin_password_hash:
        try:
            return check_password_hash(settings.admin_password_hash, password)
        except ValueError:
            return False
    if settings.admin_password:
        return hmac.compare_digest(password, settings.admin_password)
    return False


def rate_limit_state() -> tuple[bool, int]:
    """Return (locked, retry_after_seconds) for the current client."""
    ip = _client_ip()
    now = time.time()
    with _lock:
        attempts = [t for t in _failures.get(ip, []) if now - t < _FAIL_WINDOW]
        _failures[ip] = attempts
        if len(attempts) >= _MAX_FAILURES:
            retry = int(_LOCK_SECONDS - (now - attempts[-1]))
            return True, max(retry, 1)
    return False, 0


def record_failure():
    ip = _client_ip()
    now = time.time()
    with _lock:
        attempts = [t for t in _failures.get(ip, []) if now - t < _FAIL_WINDOW]
        attempts.append(now)
        _failures[ip] = attempts[-_MAX_FAILURES:]


def reset_failures():
    with _lock:
        _failures.pop(_client_ip(), None)


def same_origin_ok() -> bool:
    """Cheap CSRF guard for state-changing admin requests."""
    settings = _settings()
    allowed = {request.host}
    if settings.public_url:
        parsed = urlparse(settings.public_url)
        if parsed.netloc:
            allowed.add(parsed.netloc)
    for header in ("Origin", "Referer"):
        value = request.headers.get(header)
        if not value:
            continue
        try:
            netloc = urlparse(value).netloc
        except ValueError:
            return False
        if netloc and netloc not in allowed:
            return False
    return True


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not is_authenticated():
            return jsonify(ok=False, error="Authentification requise.", code="auth_required"), 401
        if request.method not in ("GET", "HEAD", "OPTIONS") and not same_origin_ok():
            return jsonify(ok=False, error="Origine de la requête refusée."), 403
        return fn(*args, **kwargs)

    return wrapper


def sync_token_ok() -> bool:
    settings = _settings()
    expected = settings.sync_token
    if not expected:
        return False
    provided = ""
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        provided = auth[7:].strip()
    if not provided:
        provided = request.headers.get("X-Sync-Token", "").strip()
    return bool(provided) and hmac.compare_digest(provided, expected)


def sync_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not sync_token_ok():
            return jsonify(ok=False, error="Jeton de synchronisation invalide.", code="sync_unauthorized"), 401
        return fn(*args, **kwargs)

    return wrapper
