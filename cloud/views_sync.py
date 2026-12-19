"""Synchronisation API used by the Windows sync agent.

Every endpoint requires the long random SYNC_TOKEN. The API is idempotent:
re-sending the same PDF does not create duplicates, and a renamed/moved file
keeps its document id (so public links stay stable).
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import func, select

from shared.curriculum import parse_rel_path, title_from_filename

from .auth import sync_required
from .db import Document, add_log, get_db, get_setting, iso, set_setting, utcnow
from .docx_store import DocxError, active_job_for, source_map, start_conversion

sync_bp = Blueprint("sync", __name__)

_SHA_RE = re.compile(r"^[a-f0-9]{64}$")


def _clean_text(value, max_length=300, fallback=""):
    if value is None:
        value = fallback
    text = str(value)
    text = "".join(ch for ch in text if ord(ch) >= 32).strip()
    return text[:max_length] or fallback


def _bad(message, status=400):
    return jsonify(ok=False, error=message), status


@sync_bp.get("/api/sync/health")
@sync_required
def sync_health():
    return jsonify(ok=True, service="sync", time=iso(utcnow()))


@sync_bp.get("/api/sync/manifest")
@sync_required
def manifest():
    session = get_db()
    sources = source_map()
    docs = session.execute(select(Document).order_by(Document.rel_path)).scalars().all()
    items = [
        {
            "id": d.id,
            "sha256": d.sha256,
            "source_sha256": sources.get(d.rel_path, ""),
            "rel_path": d.rel_path,
            "subject": d.subject,
            "category": d.category,
            "chapter": d.chapter,
            "filename": d.filename,
            "size": d.size,
            "updated_at": iso(d.updated_at),
        }
        for d in docs
    ]
    revision = iso(max((d.updated_at for d in docs), default=utcnow()))
    return jsonify(ok=True, revision=revision, count=len(items), items=items)


@sync_bp.post("/api/sync/publish")
@sync_required
def publish():
    settings = current_app.extensions["settings"]
    storage = current_app.extensions["storage"]

    raw_meta = request.form.get("meta")
    if not raw_meta:
        return _bad("Métadonnées manquantes.")
    try:
        meta = json.loads(raw_meta)
        if not isinstance(meta, dict):
            raise ValueError()
    except (ValueError, TypeError):
        return _bad("Métadonnées invalides.")

    rel_path = _clean_text(meta.get("rel_path"), 1200)
    location = parse_rel_path(rel_path)
    if not location:
        return _bad("Chemin invalide : utilisez Matière/Catégorie/Chapitre/fichier.pdf.")

    declared_sha = str(meta.get("sha256") or "").strip().lower()
    if not _SHA_RE.match(declared_sha):
        return _bad("Empreinte SHA-256 invalide.")

    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return _bad("Fichier PDF manquant.")

    move_from = _clean_text(meta.get("move_from"), 1200) or None
    if move_from:
        old_location = parse_rel_path(move_from)
        if not old_location:
            move_from = None

    max_bytes = settings.max_upload_mb * 1024 * 1024
    digest = hashlib.sha256()
    total = 0
    head = b""
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(prefix="ml-upload-", suffix=".pdf", delete=False) as tmp:
            tmp_path = tmp.name
            while True:
                chunk = upload.stream.read(256 * 1024)
                if not chunk:
                    break
                if len(head) < 1024:
                    head += chunk[: 1024 - len(head)]
                total += len(chunk)
                if total > max_bytes:
                    return _bad(f"Fichier trop volumineux (max {settings.max_upload_mb} Mo).", 413)
                digest.update(chunk)
                tmp.write(chunk)
            tmp.flush()
            os.fsync(tmp.fileno())

        if total <= 0:
            return _bad("Le fichier est vide.")
        if not head.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"%PDF-"):
            return _bad("Le fichier n'est pas un PDF valide (en-tête %PDF- absent).")
        actual_sha = digest.hexdigest()
        if actual_sha != declared_sha:
            return _bad("L'empreinte du fichier ne correspond pas aux métadonnées.", 422)

        storage_key = f"pdfs/{actual_sha}.pdf"
        existing_size = storage.size(storage_key)
        if existing_size != total:
            with open(tmp_path, "rb") as fh:
                stored = storage.save_stream(fh, storage_key)
            if stored != total:
                return _bad("Échec du stockage du fichier.", 500)
    except Exception as exc:
        return _bad(f"Échec de lecture du fichier : {exc}", 500)
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    session = get_db()
    old_keys: set[str] = set()
    action = "created"
    title = _clean_text(meta.get("title"), 300, title_from_filename(location["filename"]))
    try:
        by_rel = session.execute(
            select(Document).where(Document.rel_path == rel_path)
        ).scalar_one_or_none()

        target = None
        if move_from and move_from != rel_path:
            candidate = session.execute(
                select(Document).where(Document.rel_path == move_from)
            ).scalar_one_or_none()
            if candidate and candidate.sha256 == actual_sha:
                target = candidate
                action = "moved"

        if target is None and by_rel is not None:
            target = by_rel
            action = "unchanged" if by_rel.sha256 == actual_sha else "updated"

        level = str(meta.get("level") or "tronc-commun").strip() or "tronc-commun"
        if level not in ("tronc-commun", "1ere-bac", "2eme-bac"):
            level = "tronc-commun"
        if target is not None:
            conflict = by_rel if (by_rel is not None and by_rel.id != target.id) else None
            if conflict is not None:
                if conflict.storage_key:
                    old_keys.add(conflict.storage_key)
                session.delete(conflict)
                session.flush()
            if target.storage_key and target.storage_key != storage_key:
                old_keys.add(target.storage_key)
            target.sha256 = actual_sha
            target.subject = location["subject"]
            target.category = location["category"]
            target.chapter = location["chapter"]
            target.filename = location["filename"]
            target.rel_path = rel_path
            target.size = total
            target.mtime = float(meta.get("mtime") or 0.0)
            target.storage_key = storage_key
            target.level = level
            target.updated_at = utcnow()
            if not target.title:
                target.title = title
        else:
            target = Document(
                sha256=actual_sha,
                subject=location["subject"],
                category=location["category"],
                chapter=location["chapter"],
                title=title,
                filename=location["filename"],
                rel_path=rel_path,
                size=total,
                mtime=float(meta.get("mtime") or 0.0),
                storage_key=storage_key,
                level=level,
            )
            session.add(target)
            session.flush()
            action = "created"

        now = iso(utcnow())
        set_setting(session, "last_publish_at", now)
        add_log(
            session,
            "info",
            f"{action}: {rel_path} ({target.size // 1024} Ko)",
            retention=settings.log_retention,
        )
        session.commit()
        doc_id = target.id
    except Exception as exc:
        session.rollback()
        return _bad(f"Échec de l'enregistrement : {exc}", 500)

    for key in old_keys:
        try:
            remaining = session.scalar(
                select(func.count(Document.id)).where(Document.storage_key == key)
            )
            if not remaining:
                storage.delete(key)
        except Exception:
            pass

    return jsonify(ok=True, id=doc_id, action=action, sha256=actual_sha, size=total)


@sync_bp.post("/api/sync/docx")
@sync_required
def publish_docx():
    """Accept a Word master from the local library and convert it on the server.

    The Windows agent treats a .docx exactly like a .pdf in the folder tree;
    only the published target is the generated .pdf. The DOCX hash is kept in
    the manifest as ``source_sha256`` so repeated scans stay idempotent.
    """
    settings = current_app.extensions["settings"]
    storage = current_app.extensions["storage"]

    raw_meta = request.form.get("meta")
    if not raw_meta:
        return _bad("Métadonnées manquantes.")
    try:
        meta = json.loads(raw_meta)
        if not isinstance(meta, dict):
            raise ValueError()
    except (ValueError, TypeError):
        return _bad("Métadonnées invalides.")

    rel_path = _clean_text(meta.get("rel_path"), 1200)
    if not rel_path.lower().endswith(".docx"):
        return _bad("Chemin DOCX invalide.")
    pdf_rel_path = rel_path[:-5] + ".pdf"
    location = parse_rel_path(pdf_rel_path)
    if not location:
        return _bad("Chemin invalide : utilisez Matière/Catégorie/Chapitre/fichier.docx.")

    declared_sha = str(meta.get("sha256") or "").strip().lower()
    if not _SHA_RE.match(declared_sha):
        return _bad("Empreinte SHA-256 invalide.")
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return _bad("Fichier DOCX manquant.")

    max_bytes = settings.max_upload_mb * 1024 * 1024
    buffer = io.BytesIO()
    digest = hashlib.sha256()
    total = 0
    head = b""
    try:
        while True:
            chunk = upload.stream.read(256 * 1024)
            if not chunk:
                break
            if len(head) < 1024:
                head += chunk[: 1024 - len(head)]
            total += len(chunk)
            if total > max_bytes:
                return _bad(f"Fichier trop volumineux (max {settings.max_upload_mb} Mo).", 413)
            digest.update(chunk)
            buffer.write(chunk)
    except Exception as exc:
        return _bad(f"Échec de lecture du fichier : {exc}", 500)

    if total <= 0:
        return _bad("Le fichier DOCX est vide.")
    if head.lstrip(b"\xef\xbb\xbf \t\r\n")[:2] != b"PK":
        return _bad("Le fichier n'est pas un DOCX valide.")
    actual_sha = digest.hexdigest()
    if actual_sha != declared_sha:
        return _bad("L'empreinte du fichier ne correspond pas aux métadonnées.", 422)

    session = get_db()
    existing = session.execute(
        select(Document).where(Document.rel_path == pdf_rel_path)
    ).scalar_one_or_none()
    sources = source_map()
    if existing is not None and sources.get(pdf_rel_path) == actual_sha:
        return jsonify(
            ok=True, id=existing.id, action="unchanged", job_id=None,
            sha256=actual_sha, rel_path=pdf_rel_path,
        )

    job = active_job_for(actual_sha, pdf_rel_path)
    if job and job.get("state") in ("queued", "running"):
        return jsonify(
            ok=True, id=(existing.id if existing else None), action="queued",
            job_id=job.get("id"), sha256=actual_sha, rel_path=pdf_rel_path,
        )
    if job and job.get("state") == "done" and existing is not None:
        return jsonify(
            ok=True, id=existing.id, action="unchanged", job_id=job.get("id"),
            sha256=actual_sha, rel_path=pdf_rel_path,
        )

    doc_id = existing.id if existing is not None else None
    move_from = _clean_text(meta.get("move_from"), 1200) or None
    if move_from and move_from.lower().endswith(".pdf"):
        old = session.execute(
            select(Document).where(Document.rel_path == move_from)
        ).scalar_one_or_none()
        if old is not None and sources.get(move_from) == actual_sha:
            doc_id = old.id
            action = "moved"
        else:
            move_from = None

    pdf_filename = location["filename"]
    title = _clean_text(meta.get("title"), 300, title_from_filename(pdf_filename))
    try:
        job_id = start_conversion(
            io.BytesIO(buffer.getvalue()),
            Path(rel_path).name,
            title,
            location["subject"],
            location["category"],
            location["chapter"],
            pdf_rel_path,
            doc_id,
            storage,
            pdf_filename=pdf_filename,
        )
    except DocxError as exc:
        return _bad(str(exc), 500)

    return jsonify(
        ok=True,
        id=doc_id,
        action=action if move_from else ("updated" if existing is not None else "created"),
        job_id=job_id,
        sha256=actual_sha,
        rel_path=pdf_rel_path,
    )


@sync_bp.post("/api/sync/delete")
@sync_required
def delete_docs():
    settings = current_app.extensions["settings"]
    storage = current_app.extensions["storage"]
    data = request.get_json(silent=True) or {}
    rel_paths = data.get("rel_paths") or []
    shas = [str(s).lower() for s in (data.get("sha256") or [])]
    if not isinstance(rel_paths, list) or not isinstance(shas, list):
        return _bad("Format invalide.")
    rel_paths = [str(p)[:1200] for p in rel_paths][:5000]
    shas = [s for s in shas if _SHA_RE.match(s)][:5000]
    if not rel_paths and not shas:
        return jsonify(ok=True, deleted=0)

    session = get_db()
    docs = []
    if rel_paths:
        docs.extend(
            session.execute(select(Document).where(Document.rel_path.in_(rel_paths))).scalars().all()
        )
    if shas:
        docs.extend(
            session.execute(select(Document).where(Document.sha256.in_(shas))).scalars().all()
        )
    unique = {d.id: d for d in docs}
    keys = {d.storage_key for d in unique.values() if d.storage_key}
    deleted_paths = []
    for doc in unique.values():
        deleted_paths.append(doc.rel_path)
        session.delete(doc)
    if unique:
        add_log(session, "info", f"Suppression de {len(unique)} document(s).", retention=settings.log_retention)
        set_setting(session, "last_publish_at", iso(utcnow()))
    session.commit()

    for key in keys:
        try:
            remaining = session.scalar(
                select(func.count(Document.id)).where(Document.storage_key == key)
            )
            if not remaining:
                storage.delete(key)
        except Exception:
            pass

    return jsonify(ok=True, deleted=len(unique), paths=deleted_paths)


@sync_bp.post("/api/sync/agent-status")
@sync_required
def agent_status():
    data = request.get_json(silent=True) or {}
    allowed = {
        "status",
        "last_sync_at",
        "last_success_at",
        "last_change_at",
        "pending",
        "errors",
        "documents_local",
        "documents_server",
        "unclassified",
        "hostname",
        "version",
        "library_root",
        "last_error",
        "interval_seconds",
    }
    payload = {}
    for key in allowed:
        if key in data:
            value = data[key]
            if isinstance(value, (str, int, float, bool)) or value is None:
                payload[key] = value
    payload["updated_at"] = iso(utcnow())
    payload["readable_updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    if len(json.dumps(payload)) > 8192:
        return _bad("Statut trop volumineux.")
    session = get_db()
    set_setting(session, "agent_status", json.dumps(payload, ensure_ascii=False))
    session.commit()
    return jsonify(ok=True, received_at=payload["updated_at"])


@sync_bp.get("/api/sync/status")
@sync_required
def sync_status():
    from .db import get_setting

    session = get_db()
    raw = get_setting(session, "agent_status", "")
    try:
        status = json.loads(raw) if raw else {}
    except ValueError:
        status = {}
    total = session.scalar(select(func.count(Document.id))) or 0
    return jsonify(ok=True, agent=status, documents=total, last_publish_at=get_setting(session, "last_publish_at"))
