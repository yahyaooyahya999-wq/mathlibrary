"""Flask application factory for the public MathLibrary website."""
from __future__ import annotations

import os
import secrets
from datetime import timedelta
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix

from .db import close_db, init_db
from .settings import STATIC_DIR, Settings, get_settings
from .storage import build_storage
from .views_admin import admin_bp
from .views_public import public
from .views_sync import sync_bp

INDEX_HTML = STATIC_DIR / "index.html"


def create_app(settings: Settings | None = None) -> Flask:
    settings = settings or get_settings()
    problems = settings.validate()
    if problems:
        message = "Configuration invalide :\n- " + "\n- ".join(problems)
        if settings.is_production:
            raise RuntimeError(message)
        print("[MathLibrary] " + message)

    app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="/static")
    app.config.update(
        SECRET_KEY=settings.secret_key or secrets.token_urlsafe(48),
        MAX_CONTENT_LENGTH=(settings.max_upload_mb + 4) * 1024 * 1024,
        SESSION_COOKIE_NAME="mathlib_admin",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=settings.cookie_secure,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=settings.session_hours),
        SEND_FILE_MAX_AGE_DEFAULT=3600,
        JSON_SORT_KEYS=False,
        TRUSTED_HOSTS=settings.trusted_hosts or None,
    )
    if settings.behind_proxy:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)

    init_db(settings.database_url)
    app.extensions["settings"] = settings
    app.extensions["storage"] = build_storage(settings)

    app.register_blueprint(public)
    app.register_blueprint(admin_bp)
    app.register_blueprint(sync_bp)
    app.teardown_appcontext(close_db)

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(), microphone=(), camera=(), payment=()"
        )
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; "
            "font-src 'self' data:; "
            "media-src 'self' blob:; "
            "connect-src 'self'; "
            "worker-src 'self' blob:; "
            "frame-src 'self' blob:; "
            "frame-ancestors 'self'; "
            "base-uri 'none'; "
            "form-action 'self'",
        )
        if request.is_secure:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        if request.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.get("/")
    def index():
        try:
            html = INDEX_HTML.read_bytes()
        except OSError:
            return Response("index.html introuvable", status=500, mimetype="text/plain")
        response = Response(html, mimetype="text/html")
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/index.html")
    def index_alias():
        return index()

    @app.get("/vendor/<path:filename>")
    def vendor(filename):
        return send_from_directory(STATIC_DIR / "vendor", filename, max_age=3600)

    @app.get("/favicon.ico")
    def favicon():
        return Response(status=204)

    @app.errorhandler(404)
    def not_found(_err):
        if request.path.startswith("/api/"):
            return jsonify(ok=False, error="Ressource introuvable."), 404
        return Response("Page introuvable", status=404, mimetype="text/plain")

    @app.errorhandler(413)
    def too_large(_err):
        return jsonify(ok=False, error="Fichier ou requête trop volumineux."), 413

    @app.errorhandler(500)
    def server_error(_err):
        return jsonify(ok=False, error="Erreur interne du serveur."), 500

    return app
