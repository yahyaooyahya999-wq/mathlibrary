"""Single source of truth for the school curriculum structure.

Used by both the local Windows app and the public cloud app so that the
folder layout, subject names and categories never drift apart.
"""

SUBJECTS = [
    "Mathematics",
    "Physics-Chemistry",
    "SVT",
    "Informatique",
    "Éducation Islamique",
    "Histoire",
    "Français",
    "English",
    "Sciences Sociales",
    "Arabe",
]

CATEGORIES = ["Cours", "Exercices", "Séries", "Contrôles", "Corrections"]

# Initial chapter seeds (created on first run). The system remains expandable.
INITIAL_CHAPTERS = {
    "Mathematics": {
        "Cours": [
            "Polynômes",
            "Valeur absolue",
            "Équations et inéquations",
            "Ordre dans R",
            "Géométrie",
            "Calcul vectoriel",
            "Géométrie analytique",
        ],
        "Exercices": [
            "Polynômes",
            "Valeur absolue",
            "Équations et inéquations",
            "Ordre dans R",
            "Géométrie",
            "Calcul vectoriel",
            "Géométrie analytique",
        ],
        "Séries": [],
        "Contrôles": [],
        "Corrections": [],
    },
    "Physics-Chemistry": {c: [] for c in CATEGORIES},
    "SVT": {c: [] for c in CATEGORIES},
    "Informatique": {c: [] for c in CATEGORIES},
    "Éducation Islamique": {c: [] for c in CATEGORIES},
    "Histoire": {c: [] for c in CATEGORIES},
    "Français": {c: [] for c in CATEGORIES},
    "English": {c: [] for c in CATEGORIES},
    "Sciences Sociales": {c: [] for c in CATEGORIES},
    "Arabe": {c: [] for c in CATEGORIES},
}

# Common chapter folders seeded across all Mathematics categories.
MATH_CHAPTERS_ALL = [
    "Polynômes",
    "Valeur absolue",
    "Équations et inéquations",
    "Ordre dans R",
    "Géométrie",
    "Calcul vectoriel",
    "Géométrie analytique",
]


def is_valid_subject(subject):
    return subject in SUBJECTS


def is_valid_category(category):
    return category in CATEGORIES


def is_safe_segment(segment, max_length=200):
    """A single folder/file name must not escape the library or break tools."""
    if not segment or not isinstance(segment, str):
        return False
    if len(segment) > max_length:
        return False
    if segment in (".", ".."):
        return False
    if any(ch in segment for ch in ("\\", "/", ":", "\x00")):
        return False
    if any(ord(ch) < 32 for ch in segment):
        return False
    return True


def is_safe_chapter(chapter, max_length=200):
    """Chapters may contain sub-folders separated by '/', but must stay inside."""
    if not chapter or not isinstance(chapter, str):
        return False
    chapter = chapter.strip().strip("/")
    if not chapter or len(chapter) > max_length:
        return False
    parts = chapter.split("/")
    return all(is_safe_segment(p) for p in parts)


def parse_rel_path(rel_posix):
    """Classify a POSIX relative path as Subject/Category/Chapter.../file.pdf.

    Returns a dict with subject/category/chapter/filename or None when the
    file does not follow the expected layout.
    """
    if not rel_posix or not isinstance(rel_posix, str):
        return None
    rel_posix = rel_posix.replace("\\", "/").strip("/")
    parts = [p for p in rel_posix.split("/") if p]
    if len(parts) < 4:
        return None
    subject, category = parts[0], parts[1]
    if not is_valid_subject(subject) or not is_valid_category(category):
        return None
    chapter = "/".join(parts[2:-1]).strip()
    filename = parts[-1]
    if not is_safe_chapter(chapter):
        return None
    if not is_safe_segment(filename) or not filename.lower().endswith(".pdf"):
        return None
    return {
        "subject": subject,
        "category": category,
        "chapter": chapter,
        "filename": filename,
        "rel_path": "/".join(parts),
    }


def title_from_filename(filename):
    stem = filename[:-4] if filename.lower().endswith(".pdf") else filename
    return stem.replace("_", " ").replace("-", " ").strip() or stem
