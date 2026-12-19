"""Read-only public API consumed by the EduNex single-page app."""
from __future__ import annotations

import json
import urllib.parse
from datetime import datetime, timezone
from email.utils import format_datetime

from flask import Blueprint, Response, current_app, jsonify, request
from sqlalchemy import func, or_, select

from shared.curriculum import CATEGORIES as SYNC_CATEGORIES, SUBJECTS as SYNC_SUBJECTS

from .db import Document, get_db, get_setting, iso
from .helpers import (
    LEVELS,
    UI_CATEGORIES,
    category_label,
    category_slug,
    doc_to_dict,
    normalize_level,
    parse_range_header,
    subject_label,
    subject_slug,
)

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


def _all_docs(session, *, level=None, category=None, subject=None, q=None, chapter=None):
    query = select(Document)
    if level:
        query = query.where(Document.level == normalize_level(level))
    if category:
        # match by stored category name or slug label
        cslug = category_slug(category)
        # stored names are curriculum names; match either exact or mapped
        names = {category, category_label(cslug)}
        # also include common stored forms
        inv = {
            "cours": ["Cours"],
            "exercices": ["Exercices"],
            "series": ["Séries", "Séries de révision"],
            "controles": ["Contrôles"],
            "corrections": ["Corrections"],
            "devoirs": ["Devoirs", "Devoirs à la maison"],
            "diagnostics": ["Tests diagnostiques"],
            "examens-blancs": ["Examens blancs"],
        }
        names.update(inv.get(cslug, []))
        query = query.where(Document.category.in_(sorted(n for n in names if n)))
    if subject:
        sslug = subject_slug(subject)
        names = {subject}
        inv = {
            "mathematiques": ["Mathematics", "Mathématiques"],
            "physique-chimie": ["Physics-Chemistry", "Physique-Chimie"],
            "svt": ["SVT"],
            "informatique": ["Informatique"],
            "education-islamique": ["Éducation Islamique", "Education Islamique"],
            "histoire-geographie": ["Histoire", "Histoire-Géographie"],
            "francais": ["Français", "Francais"],
            "anglais": ["English", "Anglais"],
            "philosophie": ["Philosophie"],
            "sciences-sociales": ["Sciences Sociales", "Sciences sociales", "الاجتماعيات"],
            "arabe": ["Arabe", "Arabic", "اللغة العربية"],
        }
        names.update(inv.get(sslug, []))
        query = query.where(Document.subject.in_(sorted(n for n in names if n)))
    if chapter:
        like = f"%{chapter.lower()}%"
        query = query.where(func.lower(Document.chapter).like(like))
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
    rows = session.execute(
        query.order_by(Document.updated_at.desc(), Document.id.desc())
    ).scalars().all()
    return [doc_to_dict(d) for d in rows]


def _chapter_groups(docs):
    groups = {}
    for d in docs:
        key = (d.get("subject_slug") or "autres", d.get("chapter") or "Sans chapitre")
        g = groups.setdefault(key, {
            "chapter": d.get("chapter") or "Sans chapitre",
            "subject": d.get("subject_label") or subject_label(d.get("subject_slug")),
            "subject_slug": d.get("subject_slug") or "autres",
            "docs": [],
        })
        g["docs"].append(d)
    return list(groups.values())


def _subject_list(counts):
    items = []
    for slug, count in counts.items():
        if count:
            items.append({"slug": slug, "label": subject_label(slug), "count": count})
    items.sort(key=lambda x: (-x["count"], x["label"].lower()))
    return items


def _stats_payload() -> dict:
    session = get_db()
    docs = _all_docs(session)
    chapters = {(d["level"], d.get("subject_slug"), d.get("chapter")) for d in docs}
    subjects = {d.get("subject_slug") for d in docs if d.get("subject_slug")}
    counts = {s: 0 for s in SYNC_SUBJECTS}
    for d in docs:
        # keep legacy shape too
        name = d.get("subject")
        if name in counts:
            counts[name] += 1
    return {
        "app_name": current_app.extensions["settings"].app_name,
        "mode": "cloud",
        "public_url": current_app.extensions["settings"].public_url,
        "total_documents": len(docs),
        "total_chapters": len(chapters),
        "subjects": counts,
        "recent": docs[:12],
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
        subjects=SYNC_SUBJECTS,
        categories=SYNC_CATEGORIES,
        levels=LEVELS,
        library_root=None,
        public_url=settings.public_url,
        max_upload_mb=settings.max_upload_mb,
        supports_sync=True,
    )


@public.get("/api/home")
def home():
    session = get_db()
    docs = _all_docs(session)
    counts = {}
    subjects = {}
    for d in docs:
        counts[d["level"]] = counts.get(d["level"], 0) + 1
        slug = d.get("subject_slug") or "autres"
        entry = subjects.setdefault(slug, {"count": 0, "levels": {}})
        entry["count"] += 1
        entry["levels"][d["level"]] = entry["levels"].get(d["level"], 0) + 1
    chapters = {(d["level"], d.get("subject_slug"), d.get("chapter")) for d in docs}
    subject_list = []
    known = {s["slug"] for s in LEVELS}  # not used, build from labels
    # stable order by known subjects
    ordered_slugs = [
        "mathematiques", "physique-chimie", "svt", "informatique",
        "education-islamique", "histoire-geographie", "francais", "anglais",
        "philosophie", "sciences-sociales", "arabe",
    ]
    for slug in ordered_slugs:
        e = subjects.get(slug) or {"count": 0, "levels": {}}
        subject_list.append({
            "slug": slug, "label": subject_label(slug),
            "count": e["count"], "levels": e["levels"],
        })
    for slug, e in sorted(subjects.items()):
        if slug not in ordered_slugs:
            subject_list.append({
                "slug": slug, "label": subject_label(slug),
                "count": e["count"], "levels": e["levels"],
            })
    return jsonify(
        ok=True,
        stats={
            "documents": len(docs),
            "chapters": len(chapters),
            "subjects": len(subjects),
            "levels": len(counts),
        },
        levels=[dict(lv, count=counts.get(lv["slug"], 0)) for lv in LEVELS],
        subjects=subject_list,
        recent=docs[:8],
    )


@public.get("/api/stats")
def stats():
    return jsonify(ok=True, **_stats_payload())


@public.get("/api/level/<path:level>")
def level_detail(level: str):
    session = get_db()
    level = normalize_level(urllib.parse.unquote(level))
    docs = _all_docs(session, level=level)
    cats = {}
    sub_counts = {}
    for d in docs:
        cats[d["category_slug"]] = cats.get(d["category_slug"], 0) + 1
        slug = d.get("subject_slug") or "autres"
        sub_counts[slug] = sub_counts.get(slug, 0) + 1
    return jsonify(
        ok=True,
        level=level,
        total=len(docs),
        categories=[dict(c, count=cats.get(c["slug"], 0)) for c in UI_CATEGORIES],
        subjects=_subject_list(sub_counts),
        chapters=_chapter_groups(docs),
        recent=docs[:6],
    )


@public.get("/api/category/<path:level>/<path:cat>")
def category_detail(level: str, cat: str):
    session = get_db()
    level = normalize_level(urllib.parse.unquote(level))
    cat = category_slug(urllib.parse.unquote(cat))
    docs = _all_docs(session, level=level, category=cat)
    sub_counts = {}
    for d in docs:
        slug = d.get("subject_slug") or "autres"
        sub_counts[slug] = sub_counts.get(slug, 0) + 1
    return jsonify(
        ok=True,
        level=level,
        category=cat,
        total=len(docs),
        subjects=_subject_list(sub_counts),
        chapters=_chapter_groups(docs),
    )


@public.get("/api/matiere/<path:level>/<path:subject>")
@public.get("/api/matiere/<path:level>/<path:subject>/<path:cat>")
def matiere_detail(level: str, subject: str, cat: str = ""):
    session = get_db()
    level = normalize_level(urllib.parse.unquote(level))
    subject = subject_slug(urllib.parse.unquote(subject))
    cat = category_slug(urllib.parse.unquote(cat)) if cat else ""
    docs = _all_docs(session, level=level, subject=subject)
    counts = {}
    for d in docs:
        counts[d["category_slug"]] = counts.get(d["category_slug"], 0) + 1
    # subjects present at this level (for chips)
    level_docs = _all_docs(session, level=level)
    level_subjects = {}
    for d in level_docs:
        slug = d.get("subject_slug") or "autres"
        level_subjects[slug] = level_subjects.get(slug, 0) + 1
    shown = [d for d in docs if not cat or d["category_slug"] == cat]
    return jsonify(
        ok=True,
        level=level,
        subject=subject,
        subject_label=subject_label(subject),
        category=cat,
        total=len(shown),
        categories=[dict(c, count=counts.get(c["slug"], 0)) for c in UI_CATEGORIES],
        subjects=_subject_list(level_subjects),
        chapters=_chapter_groups(shown),
        recent=docs[:6],
    )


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


# Legacy endpoint kept for old clients
@public.get("/api/subject/<path:name>")
def subject_detail(name: str):
    if name not in SYNC_SUBJECTS:
        return jsonify(ok=False, error="Mati?re inconnue."), 404
    session = get_db()
    docs = _all_docs(session, subject=name)
    counts = {}
    for d in docs:
        counts[d["category_slug"]] = counts.get(d["category_slug"], 0) + 1
    return jsonify(
        ok=True,
        subject=name,
        categories=SYNC_CATEGORIES,
        category_counts={k: counts.get(category_slug(k), 0) for k in SYNC_CATEGORIES},
        chapters=_chapter_groups(docs),
        total=len(docs),
    )


@public.get("/api/chapter")
def chapter():
    subject = request.args.get("subject", "")
    chapter_name = request.args.get("chapter", "")
    session = get_db()
    docs = _all_docs(session, subject=subject or None, chapter=chapter_name or None)
    grouped = {c: [] for c in SYNC_CATEGORIES}
    for doc in docs:
        # group by stored category name
        grouped.setdefault(doc.get("category"), []).append(doc)
    return jsonify(ok=True, subject=subject, chapter=chapter_name, categories=SYNC_CATEGORIES, grouped=grouped, total=len(docs))


@public.get("/api/documents")
def documents():
    subject = request.args.get("subject") or None
    category = request.args.get("category") or None
    chapter_name = request.args.get("chapter") or None
    level = request.args.get("level") or None
    q = (request.args.get("q") or "").strip() or None
    session = get_db()
    docs = _all_docs(session, level=level, subject=subject, category=category, chapter=chapter_name, q=q)
    return jsonify(ok=True, items=docs)


@public.get("/api/search")
def search():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify(ok=True, items=[], chapters=[], subjects=[])
    session = get_db()
    docs = _all_docs(session, q=q)[:50]
    ql = q.lower()
    chapter_rows = session.execute(select(Document.subject, Document.chapter).distinct()).all()
    chapters = [
        {"subject": s, "chapter": c}
        for s, c in chapter_rows
        if c and (ql in c.lower() or ql in (s or "").lower())
    ]
    chapters.sort(key=lambda c: ((c["subject"] or "").lower(), (c["chapter"] or "").lower()))
    matched_subjects = [{"subject": s} for s in SYNC_SUBJECTS if ql in s.lower()]
    return jsonify(ok=True, items=docs, chapters=chapters[:20], subjects=matched_subjects)


@public.get("/api/network")
def network():
    settings = current_app.extensions["settings"]
    return jsonify(ok=True, public_url=settings.public_url, lan_urls=[], hostname="")


def _content_disposition(filename: str, inline: bool) -> str:
    safe_ascii = "".join(ch if 32 <= ord(ch) < 127 and ch not in '\\\"' else "_" for ch in (filename or "document.pdf"))
    safe_ascii = safe_ascii.strip("._ ") or "document.pdf"
    quoted = urllib.parse.quote(filename or "document.pdf")
    kind = "inline" if inline else "attachment"
    return f"{kind}; filename=\"{safe_ascii}\"; filename*=UTF-8''{quoted}"


def _serve_doc_file(doc_id: int):
    session = get_db()
    doc = session.get(Document, doc_id)
    if not doc:
        return jsonify(ok=False, error="Document introuvable."), 404

    storage = current_app.extensions["storage"]
    total = storage.size(doc.storage_key)
    if total is None:
        return jsonify(ok=False, error="Fichier indisponible. Il sera resynchronis?."), 404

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
        "Content-Disposition": _content_disposition(doc.filename, inline=not download),
        "ETag": etag,
        "Cache-Control": revalidate,
        "X-Content-Type-Options": "nosniff",
    }
    if last_modified:
        common_headers["Last-Modified"] = last_modified

    rng = parse_range_header(request.headers.get("Range"), total)
    if rng == "invalid":
        return Response(status=416, headers={**common_headers, "Content-Range": f"bytes */{total}"})
    if rng is None:
        return Response(storage.open_range(doc.storage_key, 0, total - 1), headers={**common_headers, "Content-Length": str(total)})

    start, end = rng
    headers = {**common_headers, "Content-Length": str(end - start + 1), "Content-Range": f"bytes {start}-{end}/{total}"}
    return Response(storage.open_range(doc.storage_key, start, end), status=206, headers=headers)


# New frontend expects /api/doc/<id>/file
@public.get("/api/doc/<int:doc_id>/file")
def serve_doc_file(doc_id: int):
    return _serve_doc_file(doc_id)

# Backward compat
@public.get("/api/pdf/<int:doc_id>")
def serve_pdf(doc_id: int):
    return _serve_doc_file(doc_id)


@public.get("/api/doc/<int:doc_id>")
def document_detail(doc_id: int):
    session = get_db()
    doc = session.get(Document, doc_id)
    if not doc:
        return jsonify(ok=False, error="Document introuvable."), 404
    item = doc_to_dict(doc)
    return jsonify(ok=True, item=item, doc=item, file_url=item["file_url"], download_url=item["download_url"])


# Article/image endpoints: the cloud version does not extract article text (no PyMuPDF dependency
# in the lightweight cloud image), but we return a safe fallback so the frontend can use PDF view.
@public.get("/api/doc/<int:doc_id>/article")
def document_article(doc_id: int):
    session = get_db()
    doc = session.get(Document, doc_id)
    if not doc:
        return jsonify(ok=False, error="Document introuvable."), 404
    item = doc_to_dict(doc)
    return jsonify(ok=True, available=False, item=item, doc=item, title=item["title"], blocks=[], toc=[], pages=0, images=0, read_minutes=1)
