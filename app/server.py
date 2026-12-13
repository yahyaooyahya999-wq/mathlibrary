import json
import os
import mimetypes
import subprocess
import sys
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from datetime import datetime

from .config import PROJECT_ROOT, LIBRARY_ROOT, SUBJECTS, CATEGORIES, HOST, PORT, BASE_URL, APP_NAME
from .db import get_conn, get_setting, init_db, log_event
from .network import get_lan_ipv4_addresses, get_hostname
from .library import (
    ensure_library_structure, scan_and_sync, list_unclassified,
    get_all_chapters, get_chapters_for_subject_category, ensure_chapter_across_categories,
    parse_pdf_location, upsert_document, get_chapters_for_subject_category as _gcsc
)

STATIC_DIR = PROJECT_ROOT / "static"

def json_bytes(data):
    return json.dumps(data, ensure_ascii=False).encode("utf-8")

def read_body(handler):
    length = int(handler.headers.get("Content-Length", 0) or 0)
    if length <= 0:
        return b""
    return handler.rfile.read(length)

def safe_join(base: Path, rel: str) -> Path:
    rel = (rel or "").replace("\\", "/").lstrip("/")
    candidate = (base / rel).resolve()
    base_res = base.resolve()
    if candidate != base_res and base_res not in candidate.parents:
        raise ValueError("Invalid path")
    return candidate

def fmt_size(n):
    try:
        n = float(n)
    except Exception:
        return ""
    for unit in ["B", "KB", "MB", "GB"]:
        if n < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(n)} {unit}"
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"

def fmt_date(ts):
    if ts is None:
        return ""
    if isinstance(ts, (int, float)):
        try:
            return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
        except Exception:
            return ""
    if isinstance(ts, str):
        return ts[:16].replace("T", " ")
    return str(ts)

def row_to_doc(row):
    d = dict(row)
    d['size_label'] = fmt_size(d.get('size', 0))
    d['added_label'] = fmt_date(d.get('added_at'))
    d['updated_label'] = fmt_date(d.get('updated_at'))
    return d

def get_doc_counts():
    conn = get_conn()
    try:
        total = conn.execute("SELECT COUNT(*) as c FROM documents WHERE missing=0").fetchone()["c"]
        chapters = conn.execute("SELECT COUNT(DISTINCT subject || '|' || chapter) as c FROM documents WHERE missing=0").fetchone()["c"]
        return total, chapters
    finally:
        conn.close()

def recent_documents(limit=12):
    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT id, subject, category, chapter, title, filename, rel_path, size, added_at, updated_at
               FROM documents WHERE missing=0 ORDER BY datetime(added_at) DESC, id DESC LIMIT ?""", (limit,)
        ).fetchall()
        return [row_to_doc(r) for r in rows]
    finally:
        conn.close()

def recent_log(limit=30):
    conn = get_conn()
    try:
        rows = conn.execute("SELECT ts, level, message FROM sync_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()

def subject_counts():
    conn = get_conn()
    try:
        rows = conn.execute("""SELECT subject, COUNT(*) as c FROM documents WHERE missing=0 GROUP BY subject""").fetchall()
        out = {s: 0 for s in SUBJECTS}
        for r in rows:
            out[r["subject"]] = r["c"]
        return out
    finally:
        conn.close()

def category_counts(subject):
    conn = get_conn()
    try:
        rows = conn.execute("""SELECT category, COUNT(*) as c FROM documents WHERE missing=0 AND subject=? GROUP BY category""", (subject,)).fetchall()
        out = {c: 0 for c in CATEGORIES}
        for r in rows:
            out[r["category"]] = r["c"]
        return out
    finally:
        conn.close()

def chapter_doc_counts(subject, chapter):
    conn = get_conn()
    try:
        rows = conn.execute("""SELECT category, COUNT(*) as c FROM documents WHERE missing=0 AND subject=? AND chapter=? GROUP BY category""", (subject, chapter)).fetchall()
        return {r['category']: r['c'] for r in rows}
    finally:
        conn.close()

def get_docs(subject=None, category=None, chapter=None, q=None, limit=1000):
    conn = get_conn()
    try:
        sql = "SELECT * FROM documents WHERE missing=0"
        params = []
        if subject:
            sql += " AND subject=?"; params.append(subject)
        if category:
            sql += " AND category=?"; params.append(category)
        if chapter:
            sql += " AND chapter=?"; params.append(chapter)
        if q:
            like = f"%{q.lower()}%"
            sql += " AND (lower(title) LIKE ? OR lower(filename) LIKE ? OR lower(chapter) LIKE ? OR lower(subject) LIKE ? OR lower(category) LIKE ?)"
            params.extend([like, like, like, like, like])
        sql += " ORDER BY subject, category, chapter, lower(title), lower(filename) LIMIT ?"
        params.append(limit)
        rows = conn.execute(sql, params).fetchall()
        return [row_to_doc(r) for r in rows]
    finally:
        conn.close()

def get_doc(doc_id):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        return row_to_doc(row) if row else None
    finally:
        conn.close()

def update_doc(doc_id, data):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        if not row:
            return False, "Document not found"
        title = (data.get('title') or row['title']).strip() or row['title']
        subject = data.get('subject') or row['subject']
        category = data.get('category') or row['category']
        chapter = (data.get('chapter') or row['chapter']).strip() or row['chapter']
        if subject not in SUBJECTS:
            return False, "Invalid subject"
        if category not in CATEGORIES:
            return False, "Invalid category"
        conn.execute("""UPDATE documents SET title=?, subject=?, category=?, chapter=?, updated_at=? WHERE id=?""",
                     (title, subject, category, chapter, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), doc_id))
        conn.commit()
        return True, "Updated"
    finally:
        conn.close()

def stats_payload():
    total, chapters_count = get_doc_counts()
    unclassified = list_unclassified()
    return {
        'app_name': APP_NAME,
        'total_documents': total,
        'total_chapters': chapters_count,
        'last_scan_at': get_setting('last_scan_at'),
        'library_root': str(LIBRARY_ROOT),
        'subjects': subject_counts(),
        'recent': recent_documents(12),
        'log': recent_log(25),
        'unclassified_count': len(unclassified),
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "MathLibrary/1.0"

    def log_message(self, fmt, *args):
        # quieter console; errors still visible
        return

    def _send(self, status, body=b"", content_type="application/json; charset=utf-8", extra_headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _send_json(self, status, data):
        self._send(status, json_bytes(data), "application/json; charset=utf-8")

    def _send_error_json(self, status, message):
        self._send_json(status, {"ok": False, "error": message})

    def _serve_static(self, rel_path):
        if rel_path == "" or rel_path == "/":
            rel_path = "index.html"
        rel_path = rel_path.lstrip("/")
        try:
            path = safe_join(STATIC_DIR, rel_path)
        except Exception:
            self._send_error_json(400, "Bad path")
            return
        if path.is_dir():
            path = path / "index.html"
        if not path.exists() or not path.is_file():
            self._send_error_json(404, "Not found")
            return
        ctype, _ = mimetypes.guess_type(str(path))
        if not ctype:
            ctype = "application/octet-stream"
        data = path.read_bytes()
        self._send(200, data, ctype)

    def _serve_pdf(self, doc_id, download=False):
        doc = get_doc(doc_id)
        if not doc:
            self._send_error_json(404, "Document not found")
            return
        abs_path = Path(doc['abs_path'])
        # Security: must be inside library root
        try:
            abs_res = abs_path.resolve()
            lib_res = LIBRARY_ROOT.resolve()
            if abs_res != lib_res and lib_res not in abs_res.parents:
                self._send_error_json(403, "Forbidden")
                return
        except Exception:
            self._send_error_json(400, "Invalid file path")
            return
        if not abs_path.exists():
            # remove stale record
            conn = get_conn()
            try:
                conn.execute("DELETE FROM documents WHERE id=?", (doc_id,))
                conn.commit()
            finally:
                conn.close()
            self._send_error_json(404, "File missing from disk. Entry removed; rescan if needed.")
            return
        ctype = "application/pdf"
        size = abs_path.stat().st_size
        filename = doc.get('filename') or (doc.get('title','document') + '.pdf')
        dispo = 'attachment' if download else 'inline'
        # RFC 5987 filename*
        safe_name = filename.replace('"', '')
        quoted = urllib.parse.quote(safe_name)
        headers = {
            "Content-Disposition": f"{dispo}; filename=\"{safe_name}\"; filename*=UTF-8''{quoted}",
            "Accept-Ranges": "bytes",
        }
        # Support range requests for PDF viewers
        range_header = self.headers.get('Range')
        if range_header and range_header.startswith('bytes='):
            try:
                spec = range_header.replace('bytes=', '', 1).strip()
                start_s, end_s = spec.split('-', 1)
                start = int(start_s) if start_s else 0
                end = int(end_s) if end_s else size - 1
                end = min(end, size - 1)
                if start > end or start < 0:
                    raise ValueError()
                length = end - start + 1
                with open(abs_path, 'rb') as f:
                    f.seek(start)
                    data = f.read(length)
                headers["Content-Range"] = f"bytes {start}-{end}/{size}"
                self.send_response(206)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(length))
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
                return
            except Exception:
                pass
        with open(abs_path, 'rb') as f:
            data = f.read()
        self._send(200, data, ctype, headers)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == '/api/health':
            return self._send_json(200, {"ok": True, "app": APP_NAME})

        if path == '/api/config':
            return self._send_json(200, {
                "ok": True,
                "app_name": APP_NAME,
                "subjects": SUBJECTS,
                "categories": CATEGORIES,
                "library_root": str(LIBRARY_ROOT),
                "port": PORT,
                "local_url": BASE_URL,
                "hostname": get_hostname(),
                "lan_urls": [f"http://{ip}:{PORT}" for ip in get_lan_ipv4_addresses()],
            })

        if path == '/api/network':
            ips = get_lan_ipv4_addresses()
            return self._send_json(200, {
                "ok": True,
                "port": PORT,
                "local_url": BASE_URL,
                "hostname": get_hostname(),
                "lan_ips": ips,
                "lan_urls": [f"http://{ip}:{PORT}" for ip in ips],
            })

        if path == '/api/stats':
            return self._send_json(200, {"ok": True, **stats_payload()})

        if path == '/api/recent':
            limit = int(qs.get('limit', ['12'])[0])
            return self._send_json(200, {"ok": True, "items": recent_documents(max(1, min(limit, 50)))})

        if path == '/api/subjects':
            data = []
            for s in SUBJECTS:
                data.append({
                    'name': s,
                    'counts': category_counts(s),
                    'total': sum(category_counts(s).values()),
                    'chapters': get_all_chapters(s),
                })
            return self._send_json(200, {"ok": True, "items": data})

        if path.startswith('/api/subject/'):
            name = urllib.parse.unquote(path[len('/api/subject/'):])
            if name not in SUBJECTS:
                return self._send_error_json(404, "Unknown subject")
            chapters = get_all_chapters(name)
            chapter_details = []
            for ch in chapters:
                chapter_details.append({
                    'name': ch,
                    'counts': chapter_doc_counts(name, ch),
                })
            return self._send_json(200, {
                "ok": True,
                "subject": name,
                "categories": CATEGORIES,
                "category_counts": category_counts(name),
                "chapters": chapter_details,
            })

        if path == '/api/chapter':
            subject = qs.get('subject', [''])[0]
            chapter = qs.get('chapter', [''])[0]
            if subject not in SUBJECTS or not chapter:
                return self._send_error_json(400, "subject and chapter required")
            docs = get_docs(subject=subject, chapter=chapter)
            grouped = {c: [] for c in CATEGORIES}
            for d in docs:
                grouped.setdefault(d['category'], []).append(d)
            return self._send_json(200, {
                "ok": True,
                "subject": subject,
                "chapter": chapter,
                "categories": CATEGORIES,
                "grouped": grouped,
                "total": len(docs),
            })

        if path == '/api/documents':
            subject = qs.get('subject', [None])[0]
            category = qs.get('category', [None])[0]
            chapter = qs.get('chapter', [None])[0]
            q = qs.get('q', [None])[0]
            items = get_docs(subject=subject, category=category, chapter=chapter, q=q)
            return self._send_json(200, {"ok": True, "items": items})

        if path == '/api/search':
            q = (qs.get('q', [''])[0] or '').strip()
            if not q:
                return self._send_json(200, {"ok": True, "items": [], "chapters": [], "subjects": []})
            items = get_docs(q=q, limit=50)
            # also match chapters and subjects by name
            ql = q.lower()
            chapters = []
            subjects = []
            for s in SUBJECTS:
                if ql in s.lower():
                    subjects.append({"subject": s})
                for ch in get_all_chapters(s):
                    if ql in ch.lower() or ql in s.lower():
                        chapters.append({"subject": s, "chapter": ch})
            return self._send_json(200, {"ok": True, "items": items, "chapters": chapters[:20], "subjects": subjects})

        if path == '/api/unclassified':
            items = list_unclassified()
            # enrich with size label/date
            for it in items:
                it['size_label'] = fmt_size(it.get('size', 0))
                it['mtime_label'] = fmt_date(it.get('mtime'))
            return self._send_json(200, {"ok": True, "items": items})

        if path.startswith('/api/doc/'):
            # /api/doc/{id} or /api/doc/{id}/file
            parts = path.strip('/').split('/')
            if len(parts) >= 3:
                try:
                    doc_id = int(parts[2])
                except Exception:
                    return self._send_error_json(400, "Invalid document id")
                if len(parts) == 4 and parts[3] == 'file':
                    download = qs.get('download', ['0'])[0] in ('1', 'true', 'yes')
                    return self._serve_pdf(doc_id, download=download)
                doc = get_doc(doc_id)
                if not doc:
                    return self._send_error_json(404, "Not found")
                return self._send_json(200, {"ok": True, "item": doc})

        # static files
        if path == '/':
            return self._serve_static('index.html')
        # serve from /static/* or direct
        if path.startswith('/static/'):
            return self._serve_static(path[len('/static/'):])
        # also allow /vendor/...
        if path.startswith('/vendor/'):
            return self._serve_static(path.lstrip('/'))
        # fallback to static
        return self._serve_static(path.lstrip('/'))

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        body = read_body(self)
        data = {}
        if body:
            try:
                data = json.loads(body.decode('utf-8'))
            except Exception:
                data = {}

        if path == '/api/rescan':
            try:
                summary = scan_and_sync()
                return self._send_json(200, {"ok": True, "summary": summary})
            except Exception as e:
                log_event('error', f'Rescan failed: {e}')
                return self._send_error_json(500, f"Rescan failed: {e}")

        if path == '/api/open-folder':
            target = str(LIBRARY_ROOT)
            # optional subpath (must be within library)
            sub = data.get('subpath')
            if sub:
                try:
                    p = safe_join(LIBRARY_ROOT, sub)
                    target = str(p)
                except Exception:
                    return self._send_error_json(400, "Invalid folder path")
            try:
                if not Path(target).exists():
                    # create it if it's a chapter path inside library
                    Path(target).mkdir(parents=True, exist_ok=True)
                if os.name == 'nt':
                    os.startfile(target)  # type: ignore[attr-defined]
                elif sys.platform == 'darwin':
                    subprocess.Popen(['open', target])
                else:
                    subprocess.Popen(['xdg-open', target])
                return self._send_json(200, {"ok": True, "opened": target})
            except Exception as e:
                return self._send_error_json(500, f"Could not open folder: {e}")

        if path == '/api/doc/update':
            doc_id = data.get('id')
            try:
                doc_id = int(doc_id)
            except Exception:
                return self._send_error_json(400, "Invalid id")
            ok, msg = update_doc(doc_id, data)
            if not ok:
                return self._send_error_json(400, msg)
            return self._send_json(200, {"ok": True, "message": msg})

        if path == '/api/chapters/ensure':
            subject = data.get('subject')
            chapter = (data.get('chapter') or '').strip()
            if subject not in SUBJECTS or not chapter:
                return self._send_error_json(400, "subject and chapter required")
            # sanitize chapter name (no path traversal)
            if any(x in chapter for x in ['..', '\\', ':']):
                return self._send_error_json(400, "Invalid chapter name")
            ensure_chapter_across_categories(subject, chapter)
            log_event('info', f'Chapter ensured across categories: {subject} / {chapter}')
            return self._send_json(200, {"ok": True})

        return self._send_error_json(404, "Not found")


def run_server():
    ensure_library_structure()
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"{APP_NAME} running at http://{HOST}:{PORT}")
    print(f"Library: {LIBRARY_ROOT}")
    return server
