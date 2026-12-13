"""Private administration API and document management."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import func, select

from shared.curriculum import CATEGORIES, SUBJECTS, is_safe_chapter

from .auth import (
    admin_required,
    is_authenticated,
    login_session,
    logout_session,
    rate_limit_state,
    record_failure,
    reset_failures,
    same_origin_ok,
    verify_password,
)
from .db import Document, LogEntry, add_log, get_db, get_setting, iso, utcnow
from .helpers import doc_to_dict, fmt_date
from .views_public import _stats_payload

admin_bp = Blueprint("admin", __name__)


@admin_bp.get("/api/admin/session")
def session_state():
    return jsonify(ok=True, authenticated=is_authenticated())


@admin_bp.post("/api/admin/login")
def login():
    if not same_origin_ok():
        return jsonify(ok=False, error="Origine de la requête refusée."), 403
    locked, retry = rate_limit_state()
    if locked:
        return (
            jsonify(
                ok=False,
                error=f"Trop de tentatives. Réessayez dans {max(1, retry // 60)} minute(s).",
            ),
            429,
        )
    data = request.get_json(silent=True) or request.form
    password = str(data.get("password") or "")
    if not verify_password(password):
        record_failure()
        session = get_db()
        add_log(
            session,
            "warn",
            f"Échec de connexion administrateur depuis {request.remote_addr or '?'}.",
            retention=current_app.extensions["settings"].log_retention,
        )
        session.commit()
        return jsonify(ok=False, error="Mot de passe incorrect."), 401
    reset_failures()
    login_session()
    session = get_db()
    add_log(
        session,
        "info",
        f"Connexion administrateur depuis {request.remote_addr or '?'}.",
        retention=current_app.extensions["settings"].log_retention,
    )
    session.commit()
    return jsonify(ok=True, authenticated=True)


@admin_bp.post("/api/admin/logout")
def logout():
    logout_session()
    return jsonify(ok=True, authenticated=False)


def _agent_status(session) -> dict:
    raw = get_setting(session, "agent_status", "")
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}


@admin_bp.get("/api/admin/overview")
@admin_required
def overview():
    settings = current_app.extensions["settings"]
    storage = current_app.extensions["storage"]
    session = get_db()

    stats = _stats_payload()
    docs = session.execute(
        select(Document).order_by(Document.created_at.desc(), Document.id.desc()).limit(500)
    ).scalars().all()
    logs = session.execute(select(LogEntry).order_by(LogEntry.id.desc()).limit(120)).scalars().all()
    agent = _agent_status(session)

    online = False
    updated = agent.get("updated_at")
    if updated:
        try:
            parsed = datetime.fromisoformat(str(updated).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            online = (datetime.now(timezone.utc) - parsed).total_seconds() < 150
        except ValueError:
            online = False

    try:
        usage = storage.usage_bytes()
    except Exception:
        usage = 0

    return jsonify(
        ok=True,
        public_url=settings.public_url,
        stats=stats,
        documents=[doc_to_dict(d) for d in docs],
        logs=[
            {
                "ts": log.ts.strftime("%Y-%m-%d %H:%M:%S"),
                "level": log.level,
                "message": log.message,
            }
            for log in logs
        ],
        sync={
            "online": online,
            "backend": storage.backend,
            "storage_bytes": usage,
            "last_publish_at": get_setting(session, "last_publish_at"),
            "agent": agent,
        },
        limits={"max_upload_mb": settings.max_upload_mb},
    )


@admin_bp.get("/api/admin/logs")
@admin_required
def logs():
    session = get_db()
    rows = session.execute(select(LogEntry).order_by(LogEntry.id.desc()).limit(200)).scalars().all()
    return jsonify(
        ok=True,
        items=[
            {"ts": r.ts.strftime("%Y-%m-%d %H:%M:%S"), "level": r.level, "message": r.message}
            for r in rows
        ],
    )


@admin_bp.post("/api/doc/update")
@admin_required
def update_document():
    settings = current_app.extensions["settings"]
    data = request.get_json(silent=True) or {}
    try:
        doc_id = int(data.get("id"))
    except (TypeError, ValueError):
        return jsonify(ok=False, error="Identifiant invalide."), 400
    session = get_db()
    doc = session.get(Document, doc_id)
    if not doc:
        return jsonify(ok=False, error="Document introuvable."), 404

    title = str(data.get("title") or doc.title).strip()[:300] or doc.title
    subject = str(data.get("subject") or doc.subject)
    category = str(data.get("category") or doc.category)
    chapter = str(data.get("chapter") or doc.chapter).strip().strip("/")
    if subject not in SUBJECTS:
        return jsonify(ok=False, error="Matière invalide."), 400
    if category not in CATEGORIES:
        return jsonify(ok=False, error="Catégorie invalide."), 400
    if not is_safe_chapter(chapter):
        return jsonify(ok=False, error="Nom de chapitre invalide."), 400

    doc.title = title
    doc.subject = subject
    doc.category = category
    doc.chapter = chapter
    doc.updated_at = utcnow()
    add_log(
        session,
        "info",
        f"Document #{doc.id} modifié par l'administrateur.",
        retention=settings.log_retention,
    )
    session.commit()
    return jsonify(ok=True, item=doc_to_dict(doc))


@admin_bp.post("/api/admin/doc/<int:doc_id>/delete")
@admin_required
def delete_document(doc_id: int):
    settings = current_app.extensions["settings"]
    storage = current_app.extensions["storage"]
    session = get_db()
    doc = session.get(Document, doc_id)
    if not doc:
        return jsonify(ok=False, error="Document introuvable."), 404
    storage_key = doc.storage_key
    rel_path = doc.rel_path
    session.delete(doc)
    add_log(
        session,
        "info",
        f"Document supprimé par l'administrateur : {rel_path}",
        retention=settings.log_retention,
    )
    session.commit()
    try:
        remaining = session.scalar(
            select(func.count(Document.id)).where(Document.storage_key == storage_key)
        )
        if not remaining:
            storage.delete(storage_key)
    except Exception:
        pass
    return jsonify(ok=True, deleted=True)


@admin_bp.post("/api/admin/rescan")
@admin_required
def rescan():
    session = get_db()
    total = session.scalar(select(func.count(Document.id))) or 0
    return jsonify(
        ok=True,
        message="La bibliothèque en ligne est synchronisée automatiquement depuis le PC.",
        summary={"total_indexed": int(total), "scanned_at": iso(utcnow())},
    )


@admin_bp.post("/api/chapters/ensure")
@admin_required
def ensure_chapter():
    # Chapters are derived from published documents on the public site.
    return jsonify(ok=True, message="Les chapitres sont créés automatiquement lors de la publication.")
