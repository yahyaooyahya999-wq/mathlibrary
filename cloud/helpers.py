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


# Category/subject slug mapping shared with the new frontend.
CATEGORY_SLUG = {
    "Cours": "cours",
    "Exercices": "exercices",
    "Séries": "series",
    "Séries de révision": "series",
    "Contrôles": "controles",
    "Corrections": "corrections",
    "Devoirs": "devoirs",
    "Devoirs à la maison": "devoirs",
    "Examens blancs": "examens-blancs",
    "Tests diagnostiques": "diagnostics",
}
CATEGORY_LABEL = {
    "cours": "Cours",
    "exercices": "Exercices corrigés",
    "series": "Séries de révision",
    "diagnostics": "Tests diagnostiques",
    "controles": "Contrôles",
    "devoirs": "Devoirs à la maison",
    "examens-blancs": "Examens blancs",
    "corrections": "Corrections",
}

SUBJECT_SLUG = {
    "Mathematics": "mathematiques",
    "Mathématiques": "mathematiques",
    "Physics-Chemistry": "physique-chimie",
    "Physique-Chimie": "physique-chimie",
    "SVT": "svt",
    "Informatique": "informatique",
    "Éducation Islamique": "education-islamique",
    "Education Islamique": "education-islamique",
    "Histoire": "histoire-geographie",
    "Histoire-Géographie": "histoire-geographie",
    "Français": "francais",
    "Francais": "francais",
    "English": "anglais",
    "Anglais": "anglais",
    "Philosophie": "philosophie",
    "Sciences Sociales": "sciences-sociales",
    "Sciences sociales": "sciences-sociales",
    "الاجتماعيات": "sciences-sociales",
    "العلوم الاجتماعية": "sciences-sociales",
    "الرياضيات": "mathematiques",
    "الفيزياء والكيمياء": "physique-chimie",
    "علوم الحياة والأرض": "svt",
    "الإعلاميات": "informatique",
    "التربية الإسلامية": "education-islamique",
    "التاريخ والجغرافيا": "histoire-geographie",
    "الفرنسية": "francais",
    "الإنجليزية": "anglais",
    "الفلسفة": "philosophie",
    "Arabe": "arabe",
    "Arabic": "arabe",
    "اللغة العربية": "arabe",
    "العربية": "arabe",
}
SUBJECT_LABEL = {
    "mathematiques": "Mathématiques",
    "physique-chimie": "Physique-Chimie",
    "svt": "SVT",
    "informatique": "Informatique",
    "education-islamique": "Éducation islamique",
    "histoire-geographie": "Histoire-Géographie",
    "francais": "Français",
    "anglais": "Anglais",
    "philosophie": "Philosophie",
    "sciences-sociales": "Sciences Sociales",
    "arabe": "Arabe",
}

LEVELS = [
    {"slug": "tronc-commun", "label": "Tronc Commun"},
    {"slug": "1ere-bac", "label": "1ère Bac"},
    {"slug": "2eme-bac", "label": "2ème Bac"},
]
UI_CATEGORIES = [
    {"slug": "cours", "label": "Cours"},
    {"slug": "exercices", "label": "Exercices corrigés"},
    {"slug": "series", "label": "Séries de révision"},
    {"slug": "diagnostics", "label": "Tests diagnostiques"},
    {"slug": "controles", "label": "Contrôles"},
    {"slug": "devoirs", "label": "Devoirs à la maison"},
    {"slug": "examens-blancs", "label": "Examens blancs"},
]


def subject_slug(name: str) -> str:
    if not name:
        return "autres"
    if name in SUBJECT_SLUG:
        return SUBJECT_SLUG[name]
    low = str(name).lower().strip()
    return SUBJECT_SLUG.get(str(name), low.replace(" ", "-"))


def subject_label(slug: str) -> str:
    return SUBJECT_LABEL.get(slug, (slug or "Autres").replace("-", " ").title())


def category_slug(name: str) -> str:
    if not name:
        return "cours"
    if name in CATEGORY_SLUG:
        return CATEGORY_SLUG[name]
    low = str(name).lower().strip()
    return CATEGORY_SLUG.get(low, low.replace(" ", "-"))


def category_label(slug: str) -> str:
    return CATEGORY_LABEL.get(slug, (slug or "Ressource").replace("-", " ").title())


def normalize_level(value: str | None) -> str:
    v = (value or "").strip().lower()
    if v in {"tronc-commun", "tronc commun", "tc"}:
        return "tronc-commun"
    if v in {"1ere-bac", "1ère bac", "1bac", "premiere bac", "1ere bac", "1ère-bac"}:
        return "1ere-bac"
    if v in {"2eme-bac", "2ème bac", "2bac", "deuxieme bac", "2eme bac", "2ème-bac"}:
        return "2eme-bac"
    return "tronc-commun"


def doc_to_dict(doc: Document) -> dict:
    sslug = subject_slug(doc.subject)
    cslug = category_slug(doc.category)
    level = normalize_level(getattr(doc, "level", None) or "tronc-commun")
    return {
        "id": doc.id,
        "sha256": doc.sha256,
        "subject": doc.subject,
        "subject_slug": sslug,
        "subject_label": subject_label(sslug),
        "category": doc.category,
        "category_slug": cslug,
        "category_label": category_label(cslug),
        "chapter": doc.chapter,
        "title": doc.title,
        "filename": doc.filename,
        "rel_path": doc.rel_path,
        "level": level,
        "size": doc.size,
        "size_label": fmt_size(doc.size),
        "mtime": doc.mtime,
        "added_at": iso(doc.created_at),
        "updated_at": iso(doc.updated_at),
        "added_label": fmt_date(doc.created_at),
        "updated_label": fmt_date(doc.updated_at),
        "file_url": f"/api/doc/{doc.id}/file",
        "download_url": f"/api/doc/{doc.id}/file?download=1",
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
