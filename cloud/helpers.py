"""Small shared helpers for the cloud API and sync service."""
from __future__ import annotations

from datetime import datetime

from .db import Document, iso


def fmt_size(n) -> str:
    try:
        n = float(n)
    except (TypeError, ValueError):
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(n)} {unit}"
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def fmt_date(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value).strftime("%Y-%m-%d %H:%M")
        except (OverflowError, OSError, ValueError):
            return ""
    return str(value)[:16].replace("T", " ")


def doc_to_dict(doc: Document) -> dict:
    return {
        "id": doc.id,
        "sha256": doc.sha256,
        "subject": doc.subject,
        "category": doc.category,
        "chapter": doc.chapter,
        "title": doc.title,
        "filename": doc.filename,
        "rel_path": doc.rel_path,
        "size": doc.size,
        "size_label": fmt_size(doc.size),
        "mtime": doc.mtime,
        "added_at": iso(doc.created_at),
        "updated_at": iso(doc.updated_at),
        "added_label": fmt_date(doc.created_at),
        "updated_label": fmt_date(doc.updated_at),
    }


def parse_range_header(header: str | None, total: int):
    """Return (start, end), None when absent, or 'invalid'.

    Supports a single byte range, which is what PDF.js sends. Multi-range
    requests fall back to the full file.
    """
    if not header or not header.strip().lower().startswith("bytes="):
        return None
    spec = header.strip()[len("bytes="):].strip()
    if "," in spec:
        return None
    if "-" not in spec:
        return "invalid"
    start_s, end_s = spec.split("-", 1)
    try:
        if start_s == "":
            # suffix range: last N bytes
            length = int(end_s)
            if length <= 0:
                return "invalid"
            start = max(0, total - length)
            end = total - 1
        else:
            start = int(start_s)
            end = int(end_s) if end_s else total - 1
    except ValueError:
        return "invalid"
    if start < 0 or start >= total or end < start:
        return "invalid"
    return start, min(end, total - 1)
