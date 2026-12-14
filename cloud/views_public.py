"""Read-only public API consumed by the MathLibrary single-page app."""
from __future__ import annotations

import json
import urllib.parse
from datetime import datetime, timezone
from email.utils import format_datetime

from flask import Blueprint, Response, current_app, jsonify, request
from sqlalchemy import func, or_, select

from shared.curriculum import CATEGORIES, SUBJECTS, parse_rel_path

from .db import Document, LogEntry, Setting, get_db, get_setting, iso
from .helpers import doc_to_dict, parse_range_header

public = Blueprint("public", __name__)


def _agent_status(session) -> dict:
    raw = get_setting(session, "agent_status", "")
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}


def _last_sync_at(session) -> str | None:
    status = _agent_status(session)
    return (
        status.get("last_change_at")
        or get_setting(session, "last_publish_at")
        or status.get("last_sync_at")
        or status.get("updated_at")
        or None
    )


def _stats_payload() -> dict:
    session = get_db()
    total = session.scalar(select(func.count(Document.id))) or 0
    chapters = session.scalar(select(func.count(func.distinct(Document.subject + "|" + Document.chapter)))) or 0
    rows = session.execute(select(Document.subject, func.count(Document.id)).group_by(Document.subject)).all()
    counts = {s: 0 for s in SUBJECTS}
    for subject, count in rows:
        counts[subject] = int(count)
    recent = session.execute(
        select(Document).order_by(Document.created_at.desc(), Document.id.desc()).limit(12)
    ).scalars().all()
    return {
        "app_name": current_app.extensions["settings"].app_name,
        "mode": "cloud",
        "public_url": current_app.extensions["settings"].public_url,
        "total_documents": int(total),
        "total_chapters": int(chapters),
        "subjects": counts,
        "recent": [doc_to_dict(d) for d in recent],
        "last_scan_at": _last_sync_at(session),
        "unclassified_count": 0,
        "library_root": None,
        "storage_backend": current_app.extensions["storage"].backend,
    }


@public.get("/api/health")
def health():
    return jsonify(ok=True, app=current_app.extensions["settings"].app_name, mode="cloud")


@public.get("/api/config")
def config():
    settings = current_app.extensions["settings"]
    return jsonify(
        ok=True,
        app_name=settings.app_name,
        mode="cloud",
        subjects=SUBJECTS,
        categories=CATEGORIES,
        library_root=None,
        public_url=settings.public_url,
        max_upload_mb=settings.max_upload_mb,
        supports_sync=True,
    )


@public.get("/api/stats")
def stats():
    return jsonify(ok=True, **_stats_payload())


@public.get("/api/recent")
def recent():
    try:
        limit = int(request.args.get("limit", "12"))
    except ValueError:
        limit = 12
    limit = max(1, min(limit, 50))
    session = get_db()
    rows = session.execute(
        select(Document).order_by(Document.created_at.desc(), Document.id.desc()).limit(limit)
    ).scalars().all()
    return jsonify(ok=True, items=[doc_to_dict(d) for d in rows])


def _category_counts(session, subject: str) -> dict:
    rows = session.execute(
        select(Document.category, func.count(Document.id))
        .where(Document.subject == subject)
        .group_by(Document.category)
    ).all()
    out = {c: 0 for c in CATEGORIES}
    for category, count in rows:
        out[category] = int(count)
    return out


def _chapter_counts(session, subject: str) -> list[dict]:
    rows = session.execute(
        select(Document.chapter, Document.category, func.count(Document.id))
        .where(Document.subject == subject)
        .group_by(Document.chapter, Document.category)
    ).all()
    grouped: dict[str, dict[str, int]] = {}
    for chapter, category, count in rows:
        grouped.setdefault(chapter, {})[category] = int(count)
    return [
        {"name": name, "counts": grouped[name]}
        for name in sorted(grouped, key=lambda s: s.lower())
    ]


@public.get("/api/subjects")
def subjects():
    session = get_db()
    items = []
    for subject in SUBJECTS:
        counts = _category_counts(session, subject)
        items.append(
            {
                "name": subject,
                "counts": counts,
                "total": sum(counts.values()),
                "chapters": [c["name"] for c in _chapter_counts(session, subject)],
            }
        )
    return jsonify(ok=True, items=items)


@public.get("/api/subject/<path:name>")
def subject_detail(name: str):
    if name not in SUBJECTS:
        return jsonify(ok=False, error="Matière inconnue."), 404
    session = get_db()
    counts = _category_counts(session, name)
    return jsonify(
        ok=True,
        subject=name,
        categories=CATEGORIES,
        category_counts=counts,
        chapters=_chapter_counts(session, name),
        total=sum(counts.values()),
    )


def _docs_query(session, subject=None, category=None, chapter=None, q=None, limit=1000):
    query = select(Document)
    if subject:
        query = query.where(Document.subject == subject)
    if category:
        query = query.where(Document.category == category)
    if chapter:
        query = query.where(Document.chapter == chapter)
    if q:
        like = f"%{q.lower()}%"
        query = query.where(
            or_(
                func.lower(Document.title).like(like),
                func.lower(Document.filename).like(like),
                func.lower(Document.chapter).like(like),
                func.lower(Document.subject).like(like),
                func.lower(Document.category).like(like),
            )
        )
    query = (
        query.order_by(
            Document.subject,
            Document.category,
            Document.chapter,
            func.lower(Document.title),
            func.lower(Document.filename),
        )
        .limit(limit)
    )
    return session.execute(query).scalars().all()


@public.get("/api/chapter")
def chapter():
    subject = request.args.get("subject", "")
    chapter_name = request.args.get("chapter", "")
    if subject not in SUBJECTS or not chapter_name:
        return jsonify(ok=False, error="subject et chapter sont requis."), 400
    session = get_db()
    docs = _docs_query(session, subject=subject, chapter=chapter_name)
    grouped = {c: [] for c in CATEGORIES}
    for doc in docs:
        grouped.setdefault(doc.category, []).append(doc_to_dict(doc))
    return jsonify(
        ok=True,
        subject=subject,
        chapter=chapter_name,
        categories=CATEGORIES,
        grouped=grouped,
        total=len(docs),
    )


@public.get("/api/documents")
def documents():
    subject = request.args.get("subject") or None
    category = request.args.get("category") or None
    chapter_name = request.args.get("chapter") or None
    q = (request.args.get("q") or "").strip() or None
    session = get_db()
    docs = _docs_query(session, subject, category, chapter_name, q)
    return jsonify(ok=True, items=[doc_to_dict(d) for d in docs])


@public.get("/api/search")
def search():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify(ok=True, items=[], chapters=[], subjects=[])
    session = get_db()
    docs = _docs_query(session, q=q, limit=50)
    ql = q.lower()
    chapter_rows = session.execute(select(Document.subject, Document.chapter).distinct()).all()
    chapters = [
        {"subject": subject, "chapter": chapter_name}
        for subject, chapter_name in chapter_rows
        if ql in chapter_name.lower() or ql in subject.lower()
    ]
    chapters.sort(key=lambda c: (c["subject"].lower(), c["chapter"].lower()))
    matched_subjects = [{"subject": s} for s in SUBJECTS if ql in s.lower()]
    return jsonify(
        ok=True,
        items=[doc_to_dict(d) for d in docs],
        chapters=chapters[:20],
        subjects=matched_subjects,
    )


@public.get("/api/network")
def network():
    settings = current_app.extensions["settings"]
    return jsonify(ok=True, public_url=settings.public_url, lan_urls=[], hostname="")


@public.get("/api/unclassified")
def unclassified():
    # The cloud library only contains validated, classified PDFs.
    return jsonify(ok=True, items=[])


@public.get("/api/doc/<int:doc_id>")
def doc_detail(doc_id: int):
    session = get_db()
    doc = session.get(Document, doc_id)
    if not doc:
        return jsonify(ok=False, error="Document introuvable."), 404
    return jsonify(ok=True, item=doc_to_dict(doc))


def _content_disposition(filename: str, inline: bool) -> str:
    disposition = "inline" if inline else "attachment"
    fallback = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\' else "_" for ch in filename)
    fallback = fallback[:180] or "document.pdf"
    quoted = urllib.parse.quote(filename, safe="")
    return f'{disposition}; filename="{fallback}"; filename*=UTF-8\'\'{quoted}'


@public.get("/api/doc/<int:doc_id>/file")
def doc_file(doc_id: int):
    session = get_db()
    doc = session.get(Document, doc_id)
    if not doc:
        return jsonify(ok=False, error="Document introuvable."), 404
    storage = current_app.extensions["storage"]
    total = storage.size(doc.storage_key)
    if total is None:
        return jsonify(ok=False, error="Fichier indisponible. Il sera resynchronisé."), 404

    # A replaced DOCX generates a new content hash, so both the ETag and the
    # versioned URL change. Revalidate on every request to guarantee that no
    # browser/proxy can keep serving an older lesson from its cache.
    etag = f'"{doc.sha256}"'
    revalidate = "no-cache, max-age=0, must-revalidate"
    updated = doc.updated_at
    if updated is not None:
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        last_modified = format_datetime(updated, usegmt=True)
    else:
        last_modified = None
    if request.headers.get("If-None-Match") == etag and not request.headers.get("Range"):
        headers = {"ETag": etag, "Cache-Control": revalidate}
        if last_modified:
            headers["Last-Modified"] = last_modified
        return Response(status=304, headers=headers)

    download = (request.args.get("download") or "").lower() in ("1", "true", "yes")
    common_headers = {
        "Content-Type": "application/pdf",
        "Accept-Ranges": "bytes",
        "Content-Disposition": _content_disposition(doc.filename or "document.pdf", inline=not download),
        "ETag": etag,
        "Cache-Control": revalidate,
        "X-Content-Type-Options": "nosniff",
    }
    if last_modified:
        common_headers["Last-Modified"] = last_modified

    if total == 0:
        return Response(b"", status=200, headers=common_headers)

    byte_range = parse_range_header(request.headers.get("Range"), total)
    if byte_range == "invalid":
        return Response(
            b"",
            status=416,
            headers={**common_headers, "Content-Range": f"bytes */{total}"},
        )

    if byte_range:
        start, end = byte_range
        status = 206
        common_headers["Content-Range"] = f"bytes {start}-{end}/{total}"
    else:
        start, end = 0, total - 1
        status = 200
    common_headers["Content-Length"] = str(end - start + 1)

    iterator = storage.open_range(doc.storage_key, start, end)
    return Response(iterator, status=status, headers=common_headers, direct_passthrough=True)
