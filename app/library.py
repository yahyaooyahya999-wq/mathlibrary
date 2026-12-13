import os
import shutil
import time
from pathlib import Path
from .config import (
    LIBRARY_ROOT, SUBJECTS, CATEGORIES, MATH_CHAPTERS_ALL, INITIAL_CHAPTERS
)
from .db import get_conn, now_iso, log_event, set_setting, get_setting

PDF_EXT = ".pdf"

def ensure_library_structure():
    LIBRARY_ROOT.mkdir(parents=True, exist_ok=True)
    for subject in SUBJECTS:
        for cat in CATEGORIES:
            (LIBRARY_ROOT / subject / cat).mkdir(parents=True, exist_ok=True)
    # seed initial math chapters across all categories for convenience
    for cat in CATEGORIES:
        for ch in MATH_CHAPTERS_ALL:
            (LIBRARY_ROOT / "Mathematics" / cat / ch).mkdir(parents=True, exist_ok=True)
    # also seed any explicit initial chapters (covers non-math if added later)
    for subject, cats in INITIAL_CHAPTERS.items():
        for cat, chapters in cats.items():
            for ch in chapters:
                (LIBRARY_ROOT / subject / cat / ch).mkdir(parents=True, exist_ok=True)
    try:
        set_setting("library_root", str(LIBRARY_ROOT))
    except Exception:
        pass
    return LIBRARY_ROOT

def is_pdf(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() == PDF_EXT

def safe_rel(path: Path) -> str:
    return path.resolve().relative_to(LIBRARY_ROOT.resolve()).as_posix()

def parse_pdf_location(path: Path):
    """Return (subject, category, chapter, title) or None if unclassified.
    Expected: <LIBRARY_ROOT>/<Subject>/<Category>/<Chapter>/<file>.pdf
    Also tolerates extra nesting by taking first 3 parts as subject/category/chapter
    and joining the rest of parent parts into chapter if needed.
    """
    try:
        rel = path.resolve().relative_to(LIBRARY_ROOT.resolve())
    except Exception:
        return None
    parts = rel.parts
    if len(parts) < 4:
        # not deep enough to classify (needs subject/category/chapter/file)
        return None
    subject, category = parts[0], parts[1]
    if subject not in SUBJECTS or category not in CATEGORIES:
        return None
    # chapter is the folder directly under category; if deeper nesting, join middle parts
    if len(parts) == 4:
        chapter = parts[2]
    else:
        # e.g. Subject/Category/Chapter/Subfolder/file.pdf -> chapter becomes "Chapter/Subfolder"
        chapter = "/".join(parts[2:-1])
    chapter = chapter.strip()
    if not chapter:
        return None
    title = path.stem.replace("_", " ").replace("-", " ").strip() or path.stem
    return {
        "subject": subject,
        "category": category,
        "chapter": chapter,
        "title": title,
        "filename": path.name,
        "rel_path": rel.as_posix(),
        "abs_path": str(path.resolve()),
    }

def file_ready(path: Path, stable_checks=2, interval=0.4) -> bool:
    """Ensure file is not still being copied (size stable)."""
    try:
        if not path.exists() or not path.is_file():
            return False
        prev = -1
        same = 0
        for _ in range(8):
            try:
                st = path.stat()
            except OSError:
                return False
            size = st.st_size
            # also try to open for read
            try:
                with open(path, "rb") as f:
                    f.read(1024)
            except OSError:
                time.sleep(interval)
                continue
            if size == prev and size > 0:
                same += 1
                if same >= stable_checks:
                    return True
            else:
                same = 0
                prev = size
            time.sleep(interval)
        # accept non-empty even if not perfectly stable after retries
        return prev > 0
    except Exception:
        return False

def upsert_document(path: Path):
    info = parse_pdf_location(path)
    if not info:
        return None, "unclassified"
    if not file_ready(path):
        return None, "not_ready"
    st = path.stat()
    conn = get_conn()
    try:
        existing = conn.execute("SELECT id FROM documents WHERE rel_path=?", (info["rel_path"],)).fetchone()
        ts = now_iso()
        if existing:
            conn.execute(
                """UPDATE documents SET subject=?,category=?,chapter=?,title=?,filename=?,abs_path=?,size=?,mtime=?,updated_at=?,missing=0
                   WHERE rel_path=?""",
                (info["subject"], info["category"], info["chapter"], info["title"], info["filename"], info["abs_path"], st.st_size, st.st_mtime, ts, info["rel_path"])
            )
            doc_id = existing["id"]
            action = "updated"
        else:
            cur = conn.execute(
                """INSERT INTO documents(subject,category,chapter,title,filename,rel_path,abs_path,size,mtime,added_at,updated_at,missing)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,0)""",
                (info["subject"], info["category"], info["chapter"], info["title"], info["filename"], info["rel_path"], info["abs_path"], st.st_size, st.st_mtime, ts, ts)
            )
            doc_id = cur.lastrowid
            action = "added"
        conn.commit()
        return doc_id, action
    finally:
        conn.close()

def mark_missing_by_rel_path(rel_path: str):
    conn = get_conn()
    try:
        cur = conn.execute("DELETE FROM documents WHERE rel_path=?", (rel_path,))
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()

def remove_document_if_missing(abs_path: Path):
    # remove any doc whose abs_path matches or whose rel_path matches
    try:
        rel = safe_rel(abs_path)
    except Exception:
        rel = None
    conn = get_conn()
    try:
        if rel:
            cur = conn.execute("DELETE FROM documents WHERE rel_path=?", (rel,))
        else:
            cur = conn.execute("DELETE FROM documents WHERE abs_path=?", (str(abs_path),))
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()

def scan_and_sync():
    """Full rescan: index all PDFs and prune missing ones. Never deletes original files."""
    ensure_library_structure()
    found_rel = set()
    added = updated = unchanged = errors = 0
    unclassified = []

    for root, dirs, files in os.walk(LIBRARY_ROOT):
        # skip nothing; but ignore hidden dirs
        dirs[:] = [d for d in dirs if not d.startswith('.')]
        for name in files:
            if not name.lower().endswith('.pdf'):
                continue
            p = Path(root) / name
            info = parse_pdf_location(p)
            if not info:
                try:
                    unclassified.append(safe_rel(p))
                except Exception:
                    unclassified.append(str(p))
                continue
            rel = info['rel_path']
            found_rel.add(rel)
            try:
                st = p.stat()
                conn = get_conn()
                try:
                    row = conn.execute("SELECT id, size, mtime FROM documents WHERE rel_path=?", (rel,)).fetchone()
                finally:
                    conn.close()
                if row and int(row['size']) == int(st.st_size) and abs(float(row['mtime']) - float(st.st_mtime)) < 1:
                    unchanged += 1
                    continue
                _, action = upsert_document(p)
                if action == 'added':
                    added += 1
                elif action == 'updated':
                    updated += 1
                elif action == 'not_ready':
                    # try once more later; skip counting as error
                    pass
            except Exception as e:
                errors += 1
                log_event('error', f'Index error for {p}: {e}')

    # prune missing
    conn = get_conn()
    try:
        rows = conn.execute("SELECT rel_path FROM documents").fetchall()
        to_delete = [r['rel_path'] for r in rows if r['rel_path'] not in found_rel]
        for rel in to_delete:
            conn.execute("DELETE FROM documents WHERE rel_path=?", (rel,))
        pruned = len(to_delete)
        conn.commit()
    finally:
        conn.close()

    summary = {
        'added': added, 'updated': updated, 'unchanged': unchanged,
        'pruned': pruned, 'errors': errors, 'unclassified': unclassified,
        'total_indexed': added + updated + unchanged,
        'scanned_at': now_iso(),
    }
    set_setting('last_scan_at', summary['scanned_at'])
    set_setting('last_scan_summary', str(summary))
    set_setting('unclassified_count', str(len(unclassified)))
    # store unclassified list in a simple tableless way via log/setting not necessary; compute on demand
    log_event('info', f"Scan: +{added} ~{updated} ={unchanged} -{pruned} !{errors} unclassified={len(unclassified)}")
    return summary

def list_unclassified():
    """Return PDF files under library root that cannot be classified."""
    items = []
    if not LIBRARY_ROOT.exists():
        return items
    for root, dirs, files in os.walk(LIBRARY_ROOT):
        dirs[:] = [d for d in dirs if not d.startswith('.')]
        for name in files:
            if not name.lower().endswith('.pdf'):
                continue
            p = Path(root) / name
            if parse_pdf_location(p) is None:
                try:
                    st = p.stat()
                    items.append({
                        'filename': name,
                        'rel_path': safe_rel(p),
                        'abs_path': str(p.resolve()),
                        'size': st.st_size,
                        'mtime': st.st_mtime,
                    })
                except Exception:
                    pass
    items.sort(key=lambda x: x['rel_path'].lower())
    return items

def get_chapters_for_subject_category(subject: str, category: str):
    """Chapters = folders present on disk union chapters present in DB."""
    chapters = set()
    base = LIBRARY_ROOT / subject / category
    if base.exists():
        for p in base.iterdir():
            if p.is_dir() and not p.name.startswith('.'):
                chapters.add(p.name)
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT DISTINCT chapter FROM documents WHERE subject=? AND category=? AND missing=0",
            (subject, category)
        ).fetchall()
        for r in rows:
            # only top-level chapter name for listing; but we store nested as A/B
            chapters.add(r['chapter'].split('/')[0] if '/' in r['chapter'] else r['chapter'])
    finally:
        conn.close()
    # natural-ish sort
    return sorted(chapters, key=lambda s: s.lower())

def get_all_chapters(subject: str):
    """Return chapter names across all categories for a subject (union)."""
    chapters = set()
    for cat in CATEGORIES:
        for ch in get_chapters_for_subject_category(subject, cat):
            chapters.add(ch)
    return sorted(chapters, key=lambda s: s.lower())

def ensure_chapter_across_categories(subject: str, chapter: str):
    """When a chapter folder is created in one category, make it available in others."""
    for cat in CATEGORIES:
        p = LIBRARY_ROOT / subject / cat / chapter
        p.mkdir(parents=True, exist_ok=True)
