"""Persistent master DOCX storage and conversion jobs.

The master Word file is stored through the very same storage backend as PDFs
(local disk, database blobs or S3), so it works on hosts without a persistent
disk (Railway/Render free). Existing documents, files and public URLs are never
recreated: every update writes a new immutable, content-addressed PDF object
and only then switches the existing Document row to it, which makes publishing
atomic. If generation fails, the previous published PDF stays untouched.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import threading
import uuid
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import select

from .db import Document, add_log, get_setting, iso, session_scope, set_setting, utcnow
from .docx_pdf import ConversionError, convert_docx_stream

DOCX_KEY_PREFIX = "docx/"
JOBS_KEY = "docx_jobs"
SOURCES_KEY = "docx_sources"
ACTIVE_STATES = ("queued", "running")


class DocxError(RuntimeError):
    pass


def sha256_stream(fileobj: BinaryIO) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    fileobj.seek(0)
    while True:
        chunk = fileobj.read(256 * 1024)
        if not chunk:
            break
        digest.update(chunk)
        total += len(chunk)
    fileobj.seek(0)
    return digest.hexdigest(), total


def pdf_filename_for(filename: str) -> str:
    return Path(filename or "lesson.docx").stem + ".pdf"


def _save_bytes(storage, key: str, data: bytes) -> None:
    if storage.size(key) is None:
        storage.save_stream(io.BytesIO(data), key)


def _read_bytes(storage, key: str) -> bytes:
    size = storage.size(key)
    if size is None:
        raise DocxError("الملف الأصلي غير موجود في التخزين.")
    if size == 0:
        return b""
    return b"".join(storage.open_range(key, 0, size - 1))


def _load_jobs(session) -> dict:
    raw = get_setting(session, JOBS_KEY, "")
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}


def _save_jobs(session, jobs: dict) -> None:
    set_setting(session, JOBS_KEY, json.dumps(jobs, ensure_ascii=False))


def _load_sources(session) -> dict:
    """Map published PDF rel_path -> SHA-256 of its DOCX master.

    This lets the Windows sync agent recognise a lesson generated from a local
    Word file as unchanged (the PDF hash differs from the DOCX hash).
    """
    raw = get_setting(session, SOURCES_KEY, "")
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}


def _save_sources(session, sources: dict) -> None:
    set_setting(session, SOURCES_KEY, json.dumps(sources, ensure_ascii=False))


def source_map() -> dict[str, str]:
    with session_scope() as session:
        return {str(k): str(v) for k, v in _load_sources(session).items()}


def active_job_for(source_sha: str, rel_path: str) -> dict | None:
    """Return the queued/running/done job for this master and target path."""
    with session_scope() as session:
        for job in _load_jobs(session).values():
            if (
                job.get("docx_sha256") == source_sha
                and job.get("rel_path") == rel_path
                and job.get("state") in ("queued", "running", "done")
            ):
                return _public_job(job)
    return None


def _public_job(job: dict) -> dict:
    keys = (
        "id", "state", "step", "doc_id", "title", "filename", "pdf_filename",
        "docx_sha256", "pdf_sha256", "error", "created_at", "updated_at",
    )
    return {key: job.get(key) for key in keys if key in job}


def get_job(job_id: str) -> dict | None:
    with session_scope() as session:
        job = _load_jobs(session).get(str(job_id))
        return _public_job(job) if job else None


def recent_jobs(limit: int = 12) -> list[dict]:
    with session_scope() as session:
        jobs = _load_jobs(session).values()
        ordered = sorted(jobs, key=lambda j: j.get("created_at", ""), reverse=True)[:limit]
        return [_public_job(job) for job in ordered]


def master_for_doc(doc_id: int, storage) -> tuple[bytes, str] | None:
    """Return (DOCX bytes, filename) of the newest master for a lesson."""
    with session_scope() as session:
        jobs = [
            job for job in _load_jobs(session).values()
            if job.get("doc_id") == int(doc_id) and job.get("source_key")
        ]
        if not jobs:
            return None
        job = max(jobs, key=lambda j: j.get("created_at", ""))
        try:
            return _read_bytes(storage, job["source_key"]), job.get("filename") or "lesson.docx"
        except (DocxError, OSError, ValueError):
            return None


def _queue_worker(job_id: str, storage) -> None:
    threading.Thread(
        target=_worker,
        args=(job_id, storage),
        name=f"docx-{job_id[:8]}",
        daemon=True,
    ).start()


def start_conversion(
    upload: BinaryIO,
    filename: str,
    title: str,
    subject: str,
    category: str,
    chapter: str,
    rel_path: str,
    doc_id: int | None,
    storage,
    pdf_filename: str | None = None,
    level: str = "tronc-commun",
) -> str:
    """Store the DOCX master durably, then convert in a background thread.

    Returns the job id immediately. The HTTP request never waits for the
    conversion, so slow Word files cannot time out on free hosting.
    """
    try:
        source_sha, source_size = sha256_stream(upload)
    except Exception as exc:
        raise DocxError(f"Impossible de lire le fichier DOCX : {exc}") from exc
    if source_size <= 0:
        raise DocxError("Le fichier DOCX est vide.")
    source_key = f"{DOCX_KEY_PREFIX}{source_sha}.docx"
    try:
        data = upload.read()
    except Exception as exc:
        raise DocxError(f"Impossible de lire le fichier DOCX : {exc}") from exc

    _save_bytes(storage, source_key, data)
    job_id = uuid.uuid4().hex
    now = iso(utcnow())
    with session_scope() as session:
        jobs = _load_jobs(session)
        # Bound the job history (each status row stays tiny).
        if len(jobs) >= 40:
            for old in sorted(jobs, key=lambda k: jobs[k].get("created_at", ""))[:len(jobs) - 39]:
                jobs.pop(old, None)
        jobs[job_id] = {
            "id": job_id,
            "state": "queued",
            "step": "En attente de conversion",
            "doc_id": doc_id,
            "title": title,
            "filename": filename,
            "pdf_filename": pdf_filename or pdf_filename_for(filename),
            "subject": subject,
            "category": category,
            "chapter": chapter,
            "rel_path": rel_path,
            "level": level or "tronc-commun",
            "source_key": source_key,
            "docx_sha256": source_sha,
            "error": "",
            "created_at": now,
            "updated_at": now,
        }
        _save_jobs(session, jobs)
        add_log(session, "info", f"DOCX reçu : {title} ({source_size // 1024} Ko). Conversion en cours.")
    _queue_worker(job_id, storage)
    return job_id


def retry_conversion(job_id: str, storage) -> None:
    """Re-run a failed job from its stored master (no re-upload needed)."""
    with session_scope() as session:
        jobs = _load_jobs(session)
        job = jobs.get(str(job_id))
        if not job:
            raise DocxError("Tâche de conversion introuvable.")
        if job.get("state") in ACTIVE_STATES:
            raise DocxError("Cette conversion est déjà en cours.")
        job.update(
            state="queued",
            step="Nouvelle tentative de conversion",
            error="",
            updated_at=iso(utcnow()),
        )
        _save_jobs(session, jobs)
        add_log(session, "info", f"Nouvelle tentative de conversion DOCX : {job.get('title', '?')}")
    _queue_worker(str(job_id), storage)


def _fail_job(job_id: str, message: str) -> None:
    with session_scope() as session:
        jobs = _load_jobs(session)
        job = jobs.get(job_id)
        if job:
            job.update(
                state="error",
                step="Échec de la conversion",
                error=message[:1200],
                updated_at=iso(utcnow()),
            )
            _save_jobs(session, jobs)
            add_log(
                session,
                "error",
                f"Conversion DOCX échouée ({job.get('title', '?')}) : {message[:500]}",
            )


def _worker(job_id: str, storage) -> None:
    try:
        with session_scope() as session:
            jobs = _load_jobs(session)
            job = jobs.get(job_id)
            if not job:
                return
            job.update(
                state="running",
                step="Conversion du DOCX en PDF",
                updated_at=iso(utcnow()),
            )
            _save_jobs(session, jobs)
            master = _read_bytes(storage, job["source_key"])

        try:
            pdf_bytes = convert_docx_stream(io.BytesIO(master), job.get("title") or "")
        except ConversionError as exc:
            _fail_job(job_id, str(exc))
            return
        if not pdf_bytes.startswith(b"%PDF-"):
            _fail_job(job_id, "Le convertisseur n'a pas produit un PDF valide.")
            return

        pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()
        pdf_key = f"pdfs/{pdf_sha}.pdf"
        old_key = None
        _save_bytes(storage, pdf_key, pdf_bytes)

        with session_scope() as session:
            jobs = _load_jobs(session)
            job = jobs.get(job_id)
            if not job:
                return
            job.update(step="Publication de la version générée", updated_at=iso(utcnow()))
            _save_jobs(session, jobs)

            pdf_filename = job.get("pdf_filename") or pdf_filename_for(job.get("filename", ""))
            doc_id = job.get("doc_id")
            existing = session.get(Document, int(doc_id)) if doc_id else None
            if existing is None and job.get("rel_path"):
                existing = session.execute(
                    select(Document).where(Document.rel_path == job["rel_path"])
                ).scalar_one_or_none()
            if existing is None and pdf_filename:
                existing = session.execute(
                    select(Document).where(Document.filename == pdf_filename)
                ).scalar_one_or_none()

            now = utcnow()
            level = str(job.get("level") or "tronc-commun")
            if existing is not None:
                old_key = existing.storage_key
                for field, value in (
                    ("sha256", pdf_sha),
                    ("subject", job["subject"]),
                    ("category", job["category"]),
                    ("chapter", job["chapter"]),
                    ("title", job["title"]),
                    ("filename", pdf_filename),
                    ("rel_path", job["rel_path"]),
                    ("size", len(pdf_bytes)),
                    ("storage_key", pdf_key),
                    ("level", level),
                    ("updated_at", now),
                ):
                    setattr(existing, field, value)
                doc_id = existing.id
            else:
                new_doc = Document(
                    sha256=pdf_sha,
                    subject=job["subject"],
                    category=job["category"],
                    chapter=job["chapter"],
                    title=job["title"],
                    filename=pdf_filename,
                    rel_path=job["rel_path"],
                    size=len(pdf_bytes),
                    mtime=now.timestamp(),
                    storage_key=pdf_key,
                    level=level,
                )
                session.add(new_doc)
                session.flush()
                doc_id = new_doc.id

            # The version hash is part of every file URL and ETag: no stale
            # browser/proxy cache can show an older lesson after an update.
            set_setting(session, "last_publish_at", iso(now))
            sources = _load_sources(session)
            if job.get("rel_path") and job.get("docx_sha256"):
                sources[job["rel_path"]] = job["docx_sha256"]
                _save_sources(session, sources)
            add_log(
                session,
                "info",
                f"PDF généré depuis DOCX : {job['title']} → {pdf_filename} (v{pdf_sha[:8]}).",
            )
            jobs = _load_jobs(session)
            job = jobs.get(job_id)
            if job:
                job.update(
                    state="done",
                    step="PDF publié",
                    doc_id=doc_id,
                    pdf_sha256=pdf_sha,
                    error="",
                    updated_at=iso(now),
                )
                _save_jobs(session, jobs)
            # The master DOCX is intentionally kept forever: single source of truth.

        if old_key and old_key != pdf_key:
            with session_scope() as session:
                still_used = session.scalar(
                    select(Document.id).where(Document.storage_key == old_key).limit(1)
                )
                if not still_used:
                    try:
                        storage.delete(old_key)
                    except Exception:
                        logging.getLogger(__name__).exception(
                            "Could not remove superseded PDF %s", old_key
                        )
    except Exception as exc:
        logging.getLogger(__name__).exception("DOCX conversion job %s failed", job_id)
        _fail_job(job_id, f"Erreur inattendue : {exc}")
