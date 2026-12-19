"""Private administration API and document management."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from flask import Blueprint, Response, current_app, jsonify, request
from sqlalchemy import func, select

from shared.curriculum import (
    CATEGORIES,
    SUBJECTS,
    is_safe_chapter,
    is_safe_segment,
    parse_rel_path,
    title_from_filename,
)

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
from .docx_store import (
    DocxError,
    get_job,
    master_for_doc,
    recent_jobs,
    retry_conversion,
    start_conversion,
)
from .helpers import doc_to_dict, fmt_date
from .views_public import _content_disposition, _stats_payload

admin_bp = Blueprint("admin", __name__)


@admin_bp.get("/api/admin/session")
def session_state():
    return jsonify(ok=True, authenticated=is_authenticated())



@admin_bp.get("/api/admin/state")
@admin_required
def admin_state_compat():
    """Compat endpoint for the local SPA admin page."""
    session = get_db()
    jobs = recent_jobs(limit=20)
    items = []
    for j in jobs:
        items.append({
            "id": j.get("id"),
            "filename": j.get("filename"),
            "subject": j.get("subject"),
            "category": j.get("category"),
            "chapter": j.get("chapter"),
            "level": j.get("level") or "tronc-commun",
            "status": j.get("state") or j.get("status"),
            "error": j.get("error"),
            "created_at": j.get("created_at"),
            "updated_at": j.get("updated_at"),
            "doc_id": j.get("doc_id"),
        })
    return jsonify(ok=True, sync_status="Synchronisation automatique active", jobs=items, docs=session.scalar(select(func.count(Document.id))) or 0)


@admin_bp.post("/api/admin/docx/retry")
@admin_required
def admin_docx_retry_compat():
    data = request.get_json(silent=True) or {}
    job_id = str(data.get("id") or "").strip()
    if not job_id:
        return jsonify(ok=False, error="Identifiant de tache invalide."), 400
    try:
        retry_conversion(job_id, current_app.extensions["storage"])
    except DocxError as exc:
        return jsonify(ok=False, error=str(exc)), 400
    return jsonify(ok=True, queued=job_id)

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
        docx_jobs=recent_jobs(),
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


def _docx_bad(message: str, status: int = 400):
    return jsonify(ok=False, error=message), status


@admin_bp.post("/api/admin/docx/upload")
@admin_required
def upload_docx():
    """Accept a DOCX master, store it, and convert it in the background."""
    settings = current_app.extensions["settings"]
    storage = current_app.extensions["storage"]
    if not same_origin_ok():
        return _docx_bad("Origine de la requête refusée.", 403)
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return _docx_bad("Fichier DOCX manquant.")
    filename = Path(upload.filename).name.strip()
    if not filename.lower().endswith(".docx") or not is_safe_segment(filename, 300):
        return _docx_bad("Seuls les fichiers .docx sont acceptés.")

    max_bytes = settings.max_upload_mb * 1024 * 1024
    buffer = BytesIO()
    total = 0
    while True:
        chunk = upload.stream.read(256 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            return _docx_bad(f"Fichier trop volumineux (max {settings.max_upload_mb} Mo).", 413)
        buffer.write(chunk)
    if total <= 0:
        return _docx_bad("Le fichier DOCX est vide.")
    if buffer.getvalue()[:2] != b"PK":
        return _docx_bad("Le fichier n'est pas un DOCX valide.")

    session = get_db()
    raw_id = str(request.form.get("doc_id") or "").strip()
    doc = None
    if raw_id:
        try:
            doc_id = int(raw_id)
        except ValueError:
            return _docx_bad("Identifiant de leçon invalide.")
        doc = session.get(Document, doc_id)
        if doc is None:
            return _docx_bad("Leçon introuvable.", 404)

    if doc is not None:
        # Replacing a lesson keeps its public identity (id and path), so all
        # existing links stay valid and the old PDF is swapped atomically.
        subject = str(request.form.get("subject") or doc.subject).strip() or doc.subject
        category = str(request.form.get("category") or doc.category).strip() or doc.category
        chapter = str(request.form.get("chapter") or doc.chapter).strip().strip("/") or doc.chapter
        rel_path = doc.rel_path
        pdf_filename = doc.filename or Path(filename).stem + ".pdf"
    else:
        subject = str(request.form.get("subject") or "").strip()
        category = str(request.form.get("category") or "").strip()
        chapter = str(request.form.get("chapter") or "").strip().strip("/")
        if not (subject and category and chapter):
            return _docx_bad(
                "Matière, catégorie et chapitre sont requis pour une nouvelle leçon."
            )
        stem = Path(filename).stem
        if not is_safe_segment(stem, 300):
            return _docx_bad("Nom de fichier invalide.")
        pdf_filename = stem + ".pdf"
        rel_path = f"{subject}/{category}/{chapter}/{pdf_filename}"
        if not parse_rel_path(rel_path):
            return _docx_bad("Matière, catégorie ou chapitre invalide.")

    if subject not in SUBJECTS:
        return _docx_bad("Matière invalide.")
    if category not in CATEGORIES:
        return _docx_bad("Catégorie invalide.")
    if not is_safe_chapter(chapter):
        return _docx_bad("Nom de chapitre invalide.")

    title = str(request.form.get("title") or "").strip()[:300]
    if not title:
        title = (doc.title if doc is not None else "") or title_from_filename(pdf_filename)

    level = str(request.form.get("level") or (getattr(doc, "level", None) if doc is not None else None) or "tronc-commun").strip() or "tronc-commun"
    if level not in ("tronc-commun", "1ere-bac", "2eme-bac"):
        level = "tronc-commun"
    try:
        job_id = start_conversion(
            buffer,
            filename,
            title,
            subject,
            category,
            chapter,
            rel_path,
            doc.id if doc is not None else None,
            storage,
            pdf_filename=pdf_filename,
            level=level,
        )
    except DocxError as exc:
        return _docx_bad(str(exc), 500)
    return jsonify(
        ok=True,
        job_id=job_id,
        state="queued",
        doc_id=doc.id if doc is not None else None,
    )


@admin_bp.get("/api/admin/docx/jobs")
@admin_required
def docx_jobs():
    return jsonify(ok=True, items=recent_jobs())


@admin_bp.get("/api/admin/docx/job/<job_id>")
@admin_required
def docx_job_status(job_id: str):
    job = get_job(job_id)
    if job is None:
        return _docx_bad("Tâche de conversion introuvable.", 404)
    return jsonify(ok=True, item=job)


@admin_bp.post("/api/admin/docx/job/<job_id>/retry")
@admin_required
def docx_job_retry(job_id: str):
    if not same_origin_ok():
        return _docx_bad("Origine de la requête refusée.", 403)
    try:
        retry_conversion(job_id, current_app.extensions["storage"])
    except DocxError as exc:
        return _docx_bad(str(exc), 400)
    return jsonify(ok=True, job_id=job_id, state="queued")


@admin_bp.get("/api/admin/doc/<int:doc_id>/docx")
@admin_required
def docx_master(doc_id: int):
    found = master_for_doc(doc_id, current_app.extensions["storage"])
    if found is None:
        return _docx_bad("Aucun DOCX source pour cette leçon.", 404)
    data, filename = found
    return Response(
        data,
        headers={
            "Content-Type": (
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            ),
            "Content-Disposition": _content_disposition(filename, inline=False),
            "Content-Length": str(len(data)),
            "Cache-Control": "no-store",
        },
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
