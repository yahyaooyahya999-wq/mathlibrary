"""Local EduNex server.

Serves the French library UI and JSON API. The document database and the
folder-sync process live outside this module and are left untouched.
"""
import hashlib
import io
import json
import mimetypes
import re
import sqlite3
import threading
import time
import unicodedata
import urllib.parse
from email.parser import BytesParser
from email.policy import default as email_policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / 'mathlibrary.db'
STATIC_DIR = ROOT / 'static'
LIBRARY_ROOT = Path(__import__('os').environ.get(
    'MATHLIBRARY_ROOT',
    str(Path.home() / 'Documents' / 'MathLibrary')
)).resolve()
MASTERS_DIR = LIBRARY_ROOT / '_docx_masters'

LEVELS = [
    {'slug': 'tronc-commun', 'label': 'Tronc Commun', 'note': 'Les bases du programme, chapitre par chapitre.'},
    {'slug': '1ere-bac', 'label': '1ère Bac', 'note': 'Approfondissement et préparation au bac.'},
    {'slug': '2eme-bac', 'label': '2ème Bac', 'note': 'Révision, contrôles et examens blancs.'},
]

CATEGORIES = [
    {'slug': 'cours', 'label': 'Cours'},
    {'slug': 'exercices', 'label': 'Exercices corrigés'},
    {'slug': 'series', 'label': 'Séries de révision'},
    {'slug': 'diagnostics', 'label': 'Tests diagnostiques'},
    {'slug': 'controles', 'label': 'Contrôles'},
    {'slug': 'devoirs', 'label': 'Devoirs à la maison'},
    {'slug': 'examens-blancs', 'label': 'Examens blancs'},
]

CAT_ALIASES = {
    'cours': 'cours', 'course': 'cours',
    'exercices': 'exercices', 'exercice': 'exercices', 'corrections': 'exercices',
    'corriges': 'exercices', 'corrigés': 'exercices', 'td': 'exercices',
    'series': 'series', 'séries': 'series', 'serie': 'series', 'série': 'series',
    'diagnostics': 'diagnostics', 'diagnostic': 'diagnostics',
    'tests diagnostiques': 'diagnostics',
    'controles': 'controles', 'contrôles': 'controles', 'contrôle': 'controles',
    'devoirs': 'devoirs', 'devoir': 'devoirs', 'devoirs maison': 'devoirs',
    'devoirs à la maison': 'devoirs', 'homework': 'devoirs',
    'examens blancs': 'examens-blancs', 'examen blanc': 'examens-blancs',
    'examens-blancs': 'examens-blancs',
}

FOLDER_CATEGORY = {
    'cours': 'Cours', 'exercices': 'Exercices', 'series': 'Séries',
    'diagnostics': 'Cours', 'controles': 'Contrôles',
    'devoirs': 'Cours', 'examens-blancs': 'Contrôles',
}

SUBJECT_LABELS = {
    'Mathematics': 'Mathématiques',
    'Mathématiques': 'Mathématiques',
    'Maths': 'Mathématiques',
    'Physics-Chemistry': 'Physique-Chimie',
    'Physique-Chimie': 'Physique-Chimie',
    'SVT': 'SVT',
    'Informatique': 'Informatique',
    'Éducation Islamique': 'Éducation islamique',
    'Education Islamique': 'Éducation islamique',
    'Histoire': 'Histoire-Géographie',
    'Histoire-Géographie': 'Histoire-Géographie',
    'Français': 'Français',
    'Francais': 'Français',
    'English': 'Anglais',
    'Philosophie': 'Philosophie',
    'Sciences Sociales': 'Sciences Sociales',
    'Sciences sociales': 'Sciences Sociales',
    'الاجتماعيات': 'Sciences Sociales',
    'الرياضيات': 'Mathématiques',
    'الفيزياء والكيمياء': 'Physique-Chimie',
    'علوم الحياة والأرض': 'SVT',
    'الإعلاميات': 'Informatique',
    'التربية الإسلامية': 'Éducation islamique',
    'التاريخ والجغرافيا': 'Histoire-Géographie',
    'الفرنسية': 'Français',
    'الإنجليزية': 'Anglais',
    'Arabe': 'Arabe',
    'Arabic': 'Arabe',
    'العربية': 'Arabe',
    'اللغة العربية': 'Arabe',
}

# Canonical subject sections used by the navigation. Existing documents keep
# their original `subject` value; it is only mapped to a slug for browsing.
SUBJECTS = [
    {'slug': 'mathematiques', 'label': 'Mathématiques', 'key': 'Mathematics',
     'color': '#0f766e', 'keys': ['Mathematics', 'Mathématiques', 'Maths', 'Math', 'الرياضيات']},
    {'slug': 'physique-chimie', 'label': 'Physique-Chimie', 'key': 'Physics-Chemistry',
     'color': '#2563eb', 'keys': ['Physics-Chemistry', 'Physique-Chimie', 'Physique', 'Chimie', 'الفيزياء والكيمياء']},
    {'slug': 'svt', 'label': 'SVT', 'key': 'SVT',
     'color': '#059669', 'keys': ['SVT', 'Sciences de la Vie et de la Terre', 'Sciences de la vie', 'علوم الحياة والأرض']},
    {'slug': 'informatique', 'label': 'Informatique', 'key': 'Informatique',
     'color': '#7c3aed', 'keys': ['Informatique', 'الإعلاميات', 'إعلاميات']},
    {'slug': 'education-islamique', 'label': 'Éducation islamique', 'key': 'Éducation Islamique',
     'color': '#b45309', 'keys': ['Éducation Islamique', 'Education Islamique', 'Islamique', 'التربية الإسلامية']},
    {'slug': 'histoire-geographie', 'label': 'Histoire-Géographie', 'key': 'Histoire',
     'color': '#b91c1c', 'keys': ['Histoire', 'Histoire-Géographie', 'Histoire Geo', 'Géographie', 'التاريخ والجغرافيا']},
    {'slug': 'francais', 'label': 'Français', 'key': 'Français',
     'color': '#c026d3', 'keys': ['Français', 'Francais', 'Lettres', 'الفرنسية']},
    {'slug': 'anglais', 'label': 'Anglais', 'key': 'English',
     'color': '#0891b2', 'keys': ['English', 'Anglais', 'Literature', 'الإنجليزية']},
    {'slug': 'philosophie', 'label': 'Philosophie', 'key': 'Philosophie',
     'color': '#4f46e5', 'keys': ['Philosophie', 'Philo', 'الفلسفة']},
    {'slug': 'sciences-sociales', 'label': 'Sciences Sociales', 'key': 'Sciences Sociales',
     'color': '#0e7490', 'keys': ['Sciences Sociales', 'Sciences sociales',
                                  'الاجتماعيات', 'العلوم الاجتماعية', 'Social Studies']},
    {'slug': 'arabe', 'label': 'Arabe', 'key': 'Arabe',
     'color': '#d97706', 'keys': ['Arabe', 'Arabic', 'اللغة العربية', 'العربية']},
]


def slugify(value):
    txt = unicodedata.normalize('NFKD', str(value or '')).encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'[^a-z0-9]+', '-', txt.lower()).strip('-')


SUBJECT_ALIASES = {}
for _subject in SUBJECTS:
    SUBJECT_ALIASES[_subject['slug']] = _subject['slug']
    for _key in _subject['keys']:
        SUBJECT_ALIASES[slugify(_key)] = _subject['slug']


def subject_slug(value):
    raw = str(value or '').strip()
    if not raw:
        return 'autres'
    # Match the stored value directly first (Arabic names, canonical keys,
    # and all aliases) before falling back to ASCII slugification.
    for _subject in SUBJECTS:
        if raw == _subject['key'] or raw in _subject['keys']:
            return _subject['slug']
    if raw in SUBJECT_LABELS:
        label = SUBJECT_LABELS[raw]
        for _subject in SUBJECTS:
            if _subject['label'] == label:
                return _subject['slug']
    key = slugify(raw)
    if key in SUBJECT_ALIASES:
        return SUBJECT_ALIASES[key]
    for alias, slug in SUBJECT_ALIASES.items():
        if len(alias) >= 5 and (alias in key or key in alias):
            return slug
    return key or 'autres'


def subject_label(value):
    slugs = {s['slug'] for s in SUBJECTS}
    slug = value if value in slugs else subject_slug(value)
    for s in SUBJECTS:
        if s['slug'] == slug:
            return s['label']
    return str(value or 'Matière')


def _subject_list(counts):
    out = []
    for s in SUBJECTS:
        if counts.get(s['slug']):
            out.append(dict(s, count=counts[s['slug']]))
    known = {s['slug'] for s in out}
    for slug, count in sorted(counts.items()):
        if count and slug not in known:
            out.append({'slug': slug, 'label': subject_label(slug),
                        'key': slug, 'color': '#6b7280', 'count': count})
    return out


def connect():
    conn = sqlite3.connect(str(DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    # Level metadata is additive: old databases keep every existing document.
    cols = [r[1] for r in conn.execute('PRAGMA table_info(documents)')]
    if 'level' not in cols:
        conn.execute("ALTER TABLE documents ADD COLUMN level TEXT NOT NULL DEFAULT 'tronc-commun'")
        conn.commit()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS docx_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            subject TEXT NOT NULL,
            category TEXT NOT NULL,
            chapter TEXT NOT NULL,
            level TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued',
            error TEXT,
            doc_id INTEGER,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    conn.commit()
    return conn


def category_slug(value):
    key = str(value or '').strip().lower()
    if key in CAT_ALIASES:
        return CAT_ALIASES[key]
    for alias, slug in CAT_ALIASES.items():
        if alias in key:
            return slug
    return 'cours'


def category_label(slug):
    for c in CATEGORIES:
        if c['slug'] == slug:
            return c['label']
    return slug or 'Ressources'


def level_label(slug):
    for l in LEVELS:
        if l['slug'] == slug:
            return l['label']
    return slug or 'Tronc Commun'


def infer_level(row):
    raw = str(row['level'] or '').strip()
    if raw in ('tronc-commun', '1ere-bac', '2eme-bac'):
        return raw
    # Sidecar written by the admin uploader when a level is chosen.
    try:
        sidecar = Path(str(row['abs_path'] or '') + '.level')
        if sidecar.is_file():
            value = sidecar.read_text(encoding='utf-8').strip()
            if value in ('tronc-commun', '1ere-bac', '2eme-bac'):
                return value
    except Exception:
        pass
    path = (str(row['rel_path'] or '') + ' ' + str(row['abs_path'] or '')).lower()
    if '2eme' in path or '2ème' in path or '2nd' in path:
        return '2eme-bac'
    if '1ere' in path or '1ère' in path or '1st' in path:
        return '1ere-bac'
    return 'tronc-commun'


def fmt_size(n):
    n = float(n or 0)
    if n < 1024:
        return str(int(n)) + ' B'
    if n < 1024 * 1024:
        return str(round(n / 1024, 1)) + ' KB'
    return str(round(n / 1024 / 1024, 1)) + ' MB'


def clean_date(v):
    return str(v or '')[:16]


def doc_dict(row):
    d = dict(row)
    slug = category_slug(d.get('category'))
    level = infer_level(d)
    d['category_slug'] = slug
    d['category_label'] = category_label(slug)
    d['level'] = level
    d['level_label'] = level_label(level)
    d['subject_slug'] = subject_slug(d.get('subject'))
    d['subject_label'] = subject_label(d.get('subject'))
    d['size_label'] = fmt_size(d.get('size'))
    d['added_label'] = clean_date(d.get('added_at'))
    d['updated_label'] = clean_date(d.get('updated_at'))
    d['ext'] = Path(d.get('filename') or '').suffix.lower().lstrip('.')
    return d


def all_docs():
    conn = connect()
    try:
        rows = conn.execute('SELECT * FROM documents WHERE missing=0 ORDER BY updated_at DESC, id DESC').fetchall()
        return [doc_dict(r) for r in rows]
    finally:
        conn.close()


def groups_for(docs):
    groups = {}
    for d in docs:
        level = d['level']
        cat = d['category_slug']
        subject = d.get('subject_label') or d.get('subject') or 'Matière'
        chapter = d.get('chapter') or 'Chapitre non classé'
        key = (level, cat, subject, chapter)
        groups.setdefault(key, []).append(d)
    return groups


def chunk_groups(docs):
    out = []
    for (level, cat, subject, chapter), items in sorted(groups_for(docs).items(), key=lambda kv: kv[0][3].lower()):
        out.append({
            'level': level,
            'category': cat,
            'subject': subject,
            'chapter': chapter,
            'docs': items,
        })
    return out


def now_stamp():
    return time.strftime('%Y-%m-%d %H:%M:%S')


# ---------------------------------------------------------------------------
# Article view: turn a lesson PDF into a readable HTML article with a table of
# contents. Extraction is cached because it is relatively expensive.
# ---------------------------------------------------------------------------
_ARTICLE_CACHE = {}
_ARTICLE_CACHE_MAX = 40
_CALLOUT_RE = re.compile(
    r'^(d[ée]finition|propri[ée]t[ée]|th[ée]or[èe]me|remarque|exemple|corollaire)\s*(\d*)\b[\s:.]*',
    re.I,
)
_HEADING_RE = re.compile(
    r'^(?:\d+(?:\.\d+)*[.)]?\s+\S|(?:chapitre|section|activit[ée]|introduction|conclusion|bibliographie|annexe)\b[\s:.])',
    re.I,
)
_FURNITURE_RE = re.compile(r'^(?:page\s*)?\d{1,3}\s*(?:/|sur|de)\s*\d{1,3}$', re.I)


def _norm_text(value):
    text = str(value or '').replace('\u00a0', ' ')
    return re.sub(r'\s+', ' ', text).strip()


def _image_color_stats(pdf, xref):
    """Approximate colour diversity of an embedded image.

    Solid colour bands and simple coloured blocks are layout furniture, not
    lesson figures. Sampling via PyMuPDF avoids any extra dependency.
    """
    try:
        import pymupdf
        pix = pymupdf.Pixmap(pdf, int(xref))
        if pix.alpha or pix.n > 3:
            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        data = pix.samples
        n = max(1, pix.n)
        step = max(1, (pix.width * pix.height) // 3600)
        counts = {}
        total = 0
        for i in range(0, len(data), n * step):
            key = tuple(data[i:i + 3])
            counts[key] = counts.get(key, 0) + 1
            total += 1
        return len(counts), max(counts.values()) / max(1, total)
    except Exception:
        return 999, 0.0


def extract_article(doc):
    """Return structured lesson content extracted from a PDF file."""
    empty = {'available': False, 'blocks': [], 'toc': [], 'read_minutes': 1, 'pages': 0}
    path = Path(str(doc.get('abs_path') or ''))
    try:
        path.relative_to(LIBRARY_ROOT)
    except ValueError:
        return empty
    if not path.is_file() or path.suffix.lower() != '.pdf':
        return empty
    key = (doc.get('id'), round(float(doc.get('mtime') or 0), 3), doc.get('size') or 0)
    if key in _ARTICLE_CACHE:
        return _ARTICLE_CACHE[key]
    try:
        import pymupdf
        pdf = pymupdf.open(str(path))
    except Exception:
        return empty
    pages = pdf.page_count
    raw = []
    for pno in range(min(pages, 40)):
        page = pdf[pno]
        try:
            data = page.get_text('dict')
        except Exception:
            data = {'blocks': []}
        page_items = []
        for block in data.get('blocks', []):
            if block.get('type') != 0:
                continue
            for line in block.get('lines', []):
                spans = line.get('spans', [])
                text = _norm_text(''.join(s.get('text', '') for s in spans))
                if not text or _FURNITURE_RE.match(text):
                    continue
                if 'http://' in text or 'https://' in text or 'www.' in text:
                    continue
                letters = sum(ch.isalpha() for ch in text)
                has_value = any(ch.isalnum() for ch in text)
                symbolic = any(op in text for op in '=√∫∑≤≥≈≠+*/^∆')
                if letters < 3 and not (has_value and symbolic and len(text) <= 160):
                    continue
                x0, y0, x1, y1 = (list(line.get('bbox', (0, 0, 0, 0))) + [0, 0, 0, 0])[:4]
                size = max([float(s.get('size') or 0) for s in spans] or [0])
                flags = max([int(s.get('flags') or 0) for s in spans] or [0])
                page_items.append({
                    'kind': 'text', 't': text, 's': round(size, 1),
                    'b': bool(flags & 16), 'p': pno + 1,
                    'x': float(x0), 'y': float(y0), 'x1': float(x1), 'y1': float(y1),
                    'math': bool(symbolic and (letters / max(len(text), 1) < 0.6)),
                })
        try:
            images = page.get_image_info(xrefs=True) or []
        except Exception:
            images = []
        seen = set()
        for img in images:
            xref = int(img.get('xref') or 0)
            if not xref or xref in seen or (img.get('width') or 0) < 80 or (img.get('height') or 0) < 60:
                continue
            seen.add(xref)
            x0, y0, x1, y1 = (list(img.get('bbox', (0, 0, 0, 0))) + [0, 0, 0, 0])[:4]
            # Wide banners at the very top are page headers, not lesson figures.
            if float(y0) < 160 and (float(x1) - float(x0)) > 400:
                continue
            disp_w = float(x1) - float(x0)
            disp_h = float(y1) - float(y0)
            # Skip decorative fragments, colour bars and solid rectangles.
            if (disp_w < 45 or disp_h < 28
                    or disp_w / max(disp_h, 1.0) > 9
                    or disp_h / max(disp_w, 1.0) > 8):
                continue
            colors, dominant = _image_color_stats(pdf, xref)
            if colors <= 12 or (dominant >= 0.92 and colors <= 40):
                continue
            page_items.append({
                'kind': 'image', 'xref': xref, 'p': pno + 1,
                'x': float(x0), 'y': float(y0), 'x1': float(x1), 'y1': float(y1),
                'w': img.get('width'), 'h': img.get('height'),
            })
        # Restore reading order: detect two columns, then sort by column / y / x.
        mid = float(page.rect.width) / 2 if hasattr(page, 'rect') else 297.0
        xs = [t['x'] for t in page_items if t['kind'] == 'text']
        two_cols = (sum(1 for x in xs if x < mid - 20) >= 3
                    and sum(1 for x in xs if x > mid + 20) >= 3)

        def order_key(item):
            center = (item['x'] + (item.get('x1') or item['x'])) / 2.0
            col = 0 if (not two_cols or center < mid) else 1
            return (item['p'], col, round(item['y'] / 3.0) * 3.0, item['x'])

        raw.extend(sorted(page_items, key=order_key))
    pdf.close()

    # A short line repeated on several pages is a header or a footer.
    freq = {}
    for item in raw:
        if item['kind'] == 'text' and len(item['t']) <= 45:
            freq[item['t']] = freq.get(item['t'], 0) + 1
    lines = [x for x in raw if not (
        x['kind'] == 'text' and len(x['t']) <= 45 and freq[x['t']] >= 3 and pages >= 3
    )]
    long_sizes = sorted(x['s'] for x in lines if x['kind'] == 'text' and len(x['t']) >= 45 and x['s'] > 0)
    body_size = long_sizes[len(long_sizes) // 2] if long_sizes else 11.0

    blocks = []
    toc = []
    pending = []
    pending_page = [1]

    def flush():
        if not pending:
            return
        text = ' '.join(pending).strip()
        if text:
            blocks.append({'type': 'p', 'text': text, 'page': pending_page[0]})
        pending.clear()

    figure_no = 0
    consumed = set()
    for pos in range(len(lines)):
        if pos in consumed:
            continue
        item = lines[pos]
        if pending and item.get('p') != pending_page[0]:
            flush()
        if item['kind'] == 'image':
            flush()
            figure_no += 1
            caption = ''
            symbols = []
            above = []
            below = []
            context = []
            for j in range(max(0, pos - 4), min(pos + 5, len(lines))):
                nxt = lines[j]
                if nxt['kind'] != 'text' or nxt['p'] != item['p']:
                    continue
                gap = (item['y'] - nxt['y1']) if j < pos else (nxt['y'] - item['y1'])
                if gap < -4 or gap > (130 if j < pos else 70):
                    continue
                value = nxt['t'].strip()
                if re.match(r'^(figure|fig\.?|schéma|image|illustration|الشكل|شكل)\b', value, re.I):
                    if not caption:
                        caption = value[:140]
                        consumed.add(j)
                    continue
                context.append(value)
                (above if j < pos else below).append(value)
            if not caption:
                lead = next((x for x in reversed(above) if len(x) >= 28), '') \
                    or next((x for x in below if len(x) >= 28), '')
                caption = ('Figure ' + str(figure_no) + ' — ' + lead[:90].rstrip(' ,;:')
                           + ('…' if len(lead) > 90 else '')) if lead \
                    else 'Figure ' + str(figure_no) + ' · page ' + str(item['p'])
            for value in context:
                for token in re.findall(r'(?<![\w])(?:[A-Z]|[∆Δ]\d*|\([a-zA-Z]\d?\))(?![\w’\'])', value):
                    if token not in symbols:
                        symbols.append(token)
            blocks.append({
                'type': 'image', 'xref': item['xref'], 'page': item['p'],
                'caption': caption, 'label': ' · '.join(symbols[:4]),
            })
            continue
        text = item['t']
        callout = _CALLOUT_RE.match(text)
        if callout and len(text) <= 240:
            remainder = text[callout.end():].strip()
            if not remainder:
                # The label sits on its own line: keep it with the next paragraph.
                pending.append(callout.group(1).upper() + ' :')
                pending_page[0] = item['p']
                continue
            flush()
            blocks.append({
                'type': 'callout',
                'label': callout.group(1).upper(),
                'text': remainder,
                'page': item['p'],
            })
            continue
        numbered = re.match(r'^(\d+(?:\.\d+)*)', text)
        letters = sum(ch.isalpha() for ch in text)
        is_heading = (
            len(text) <= 130
            and letters >= 3
            and not re.search(r'[.!?]$', text)
            and (
                _HEADING_RE.match(text)
                or (item['s'] >= body_size + 2.2 and len(text) <= 100)
            )
        )
        if is_heading:
            flush()
            sid = 'sec-' + str(len(toc) + 1)
            depth = min(numbered.group(1).count('.') + 1, 3) if numbered else 0
            toc.append({'id': sid, 'title': text, 'page': item['p'], 'level': depth})
            blocks.append({'type': 'h', 'id': sid, 'text': text, 'level': depth, 'page': item['p']})
            continue
        if item.get('math'):
            flush()
            blocks.append({'type': 'math', 'text': text, 'page': item['p']})
            continue
        if pending and pending[-1] == text:
            continue
        pending.append(text)
        pending_page[0] = item['p']
        if len(pending) >= 14:
            flush()
    flush()

    words = sum(len(b.get('text', '').split()) for b in blocks)
    result = {
        'available': bool(blocks),
        'blocks': blocks[:400],
        'toc': toc[:60],
        'read_minutes': max(1, round(words / 220.0)),
        'pages': pages,
        'images': sum(1 for b in blocks if b['type'] == 'image'),
    }
    if len(_ARTICLE_CACHE) >= _ARTICLE_CACHE_MAX:
        _ARTICLE_CACHE.pop(next(iter(_ARTICLE_CACHE)))
    _ARTICLE_CACHE[key] = result
    return result


def update_job(job_id, **fields):
    conn = connect()
    try:
        sets = ', '.join(k + '=?' for k in fields)
        params = list(fields.values()) + [now_stamp(), job_id]
        conn.execute('UPDATE docx_jobs SET ' + sets + ', updated_at=? WHERE id=?', params)
        conn.commit()
    finally:
        conn.close()


def convert_and_publish(job_id):
    """Convert a stored DOCX master and publish the PDF into the watched library."""
    conn = connect()
    try:
        row = conn.execute('SELECT * FROM docx_jobs WHERE id=?', (job_id,)).fetchone()
        job = dict(row) if row else None
    finally:
        conn.close()
    if not job:
        return
    update_job(job_id, status='running', error=None)
    try:
        from cloud.docx_pdf import convert_docx_stream
        master = MASTERS_DIR / (job['sha256'] + '.docx')
        title = Path(job['filename']).stem
        pdf_bytes = convert_docx_stream(io.BytesIO(master.read_bytes()), title=title)
        if not pdf_bytes or not pdf_bytes.startswith(b'%PDF-'):
            raise RuntimeError('Le convertisseur n’a pas produit de PDF valide.')
        slug = category_slug(job['category'])
        chapter = str(job['chapter'] or 'À classer').replace('\\', '/').strip('/')
        folder = LIBRARY_ROOT / (job['subject'] or 'Mathematics') / FOLDER_CATEGORY.get(slug, 'Cours') / chapter
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / (title + '.pdf')
        target.write_bytes(pdf_bytes)
        try:
            (target.with_name(target.name + '.level')).write_text(job['level'], encoding='utf-8')
        except Exception:
            pass
        try:
            from .library import scan_and_sync
            scan_and_sync()
        except Exception:
            pass
        conn = connect()
        try:
            found = conn.execute('SELECT id FROM documents WHERE abs_path=?', (str(target),)).fetchone()
            doc_id = found[0] if found else None
        finally:
            conn.close()
        update_job(job_id, status='done', doc_id=doc_id)
    except Exception as e:
        update_job(job_id, status='error', error=str(e)[:500])


def parse_multipart(handler):
    length = int(handler.headers.get('Content-Length', '0'))
    raw = handler.rfile.read(length)
    ctype = handler.headers.get('Content-Type', '')
    msg = BytesParser(policy=email_policy).parsebytes(
        ('Content-Type: ' + ctype + '\r\nMIME-Version: 1.0\r\n\r\n').encode('latin-1') + raw
    )
    fields = {}
    for part in msg.iter_parts():
        name = part.get_param('name', header='content-disposition')
        if not name:
            continue
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b''
        fields[name] = {'filename': filename, 'data': payload}
    return fields


class Handler(BaseHTTPRequestHandler):
    server_version = 'EduNexLocal/1.0'

    def log_message(self, fmt, *args):
        pass

    def json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        if not getattr(self, '_head_only', False):
            self.wfile.write(body)

    def err(self, status, msg):
        self.json(status, {'ok': False, 'error': msg})

    def static(self, rel):
        rel = rel.lstrip('/')
        if not rel:
            rel = 'index.html'
        target = (STATIC_DIR / rel).resolve()
        try:
            target.relative_to(STATIC_DIR.resolve())
        except ValueError:
            return self.err(403, 'Forbidden')
        if not target.is_file():
            return self.err(404, 'Not found')
        ctype = mimetypes.guess_type(str(target))[0] or 'application/octet-stream'
        body = target.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', ctype + ('; charset=utf-8' if ctype.startswith('text/') or ctype in ('application/javascript', 'application/json') else ''))
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        if not getattr(self, '_head_only', False):
            self.wfile.write(body)

    def serve_file(self, doc_id, download=False):
        docs = all_docs()
        doc = next((d for d in docs if str(d['id']) == str(doc_id)), None)
        if not doc:
            return self.err(404, 'Document introuvable')
        path = Path(doc['abs_path'])
        if not path.exists():
            return self.err(404, 'Fichier introuvable')
        size = path.stat().st_size
        filename = doc.get('filename') or 'document.pdf'
        quoted = urllib.parse.quote(filename)
        ascii_name = filename.encode('ascii', 'ignore').decode('ascii').strip()
        stem = ascii_name.rsplit('.', 1)[0] if '.' in ascii_name else ascii_name
        if not any(c.isalnum() for c in stem):
            ascii_name = 'document.pdf'
        dispo = 'attachment' if download else 'inline'
        headers = {
            'Content-Disposition': dispo + '; filename="' + ascii_name + '"; filename*=UTF-8\'\'' + quoted,
            'Accept-Ranges': 'bytes',
        }
        range_header = self.headers.get('Range')
        if range_header and range_header.startswith('bytes='):
            try:
                spec = range_header.replace('bytes=', '', 1).strip()
                start_s, end_s = spec.split('-', 1)
                start = int(start_s) if start_s else 0
                end = int(end_s) if end_s else size - 1
                end = min(end, size - 1)
                if start < 0 or start > end:
                    raise ValueError()
                length = end - start + 1
                with open(path, 'rb') as f:
                    f.seek(start)
                    data = f.read(length)
                self.send_response(206)
                self.send_header('Content-Type', 'application/pdf')
                self.send_header('Content-Length', str(length))
                self.send_header('Content-Range', 'bytes %d-%d/%d' % (start, end, size))
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                if not getattr(self, '_head_only', False):
                    self.wfile.write(data)
                return
            except Exception:
                pass
        body = path.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', 'application/pdf')
        self.send_header('Content-Length', str(len(body)))
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        if not getattr(self, '_head_only', False):
            self.wfile.write(body)

    def serve_image(self, doc_id, xref):
        docs = all_docs()
        doc = next((d for d in docs if str(d['id']) == str(doc_id)), None)
        if not doc:
            return self.err(404, 'Document introuvable')
        path = Path(str(doc.get('abs_path') or ''))
        if not path.is_file():
            return self.err(404, 'Fichier introuvable')
        try:
            import pymupdf
            pdf = pymupdf.open(str(path))
            info = pdf.extract_image(int(xref))
            pdf.close()
            data = info['image']
            ext = str(info.get('ext') or 'png').lower()
        except Exception:
            return self.err(404, 'Image introuvable')
        ctype = {
            'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png',
            'gif': 'image/gif', 'webp': 'image/webp', 'bmp': 'image/bmp',
            'tif': 'image/tiff', 'tiff': 'image/tiff',
        }.get(ext, 'application/octet-stream')
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        if not getattr(self, '_head_only', False):
            self.wfile.write(data)

    def do_HEAD(self):
        self._head_only = True
        try:
            self.do_GET()
        finally:
            self._head_only = False

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        if path == '/api/health':
            return self.json(200, {'ok': True, 'app': 'EduNex'})
        if path == '/api/config':
            return self.json(200, {
                'ok': True,
                'levels': LEVELS,
                'categories': CATEGORIES,
                'subjects': [{k: s[k] for k in ('slug', 'label', 'key', 'color')} for s in SUBJECTS],
                'library_root': str(LIBRARY_ROOT),
            })
        if path == '/api/home':
            docs = all_docs()
            counts = {}
            subjects = {}
            for d in docs:
                counts[d['level']] = counts.get(d['level'], 0) + 1
                slug = d.get('subject_slug') or 'autres'
                entry = subjects.setdefault(slug, {'count': 0, 'levels': {}})
                entry['count'] += 1
                entry['levels'][d['level']] = entry['levels'].get(d['level'], 0) + 1
            chapters = set((d['level'], d.get('subject'), d.get('chapter')) for d in docs)
            subject_list = []
            present = set()
            for s in SUBJECTS:
                e = subjects.get(s['slug'])
                if e:
                    present.add(s['slug'])
                    subject_list.append(dict(s, count=e['count'], levels=e['levels']))
            # Show every configured subject (even with 0 documents) so newly
            # added subjects are immediately visible in the library.
            for s in SUBJECTS:
                if s['slug'] not in present:
                    subject_list.append(dict(s, count=0, levels={}))
            for slug, e in sorted(subjects.items()):
                if slug not in {s['slug'] for s in subject_list}:
                    subject_list.append({'slug': slug, 'label': subject_label(slug),
                                         'key': slug, 'color': '#6b7280',
                                         'count': e['count'], 'levels': e['levels']})
            return self.json(200, {
                'ok': True,
                'stats': {'documents': len(docs), 'chapters': len(chapters),
                          'subjects': len(subjects), 'levels': len(counts)},
                'levels': [dict(l, count=counts.get(l['slug'], 0)) for l in LEVELS],
                'subjects': subject_list,
                'recent': docs[:8],
            })
        if path == '/api/stats':
            docs = all_docs()
            return self.json(200, {'ok': True, 'documents': len(docs)})
        if path.startswith('/api/level/'):
            level = urllib.parse.unquote(path[len('/api/level/'):]).strip('/')
            docs = [d for d in all_docs() if d['level'] == level]
            cats = {}
            sub_counts = {}
            for d in docs:
                cats[d['category_slug']] = cats.get(d['category_slug'], 0) + 1
                slug = d.get('subject_slug') or 'autres'
                sub_counts[slug] = sub_counts.get(slug, 0) + 1
            sub_list = []
            for s in SUBJECTS:
                if sub_counts.get(s['slug']):
                    sub_list.append(dict(s, count=sub_counts[s['slug']]))
            for slug, count in sorted(sub_counts.items()):
                if slug not in {s['slug'] for s in sub_list}:
                    sub_list.append({'slug': slug, 'label': subject_label(slug),
                                     'key': slug, 'color': '#6b7280', 'count': count})
            return self.json(200, {
                'ok': True,
                'level': level,
                'total': len(docs),
                'categories': [dict(c, count=cats.get(c['slug'], 0)) for c in CATEGORIES],
                'subjects': sub_list,
                'chapters': chunk_groups(docs),
                'recent': docs[:6],
            })
        if path.startswith('/api/category/'):
            parts = path.strip('/').split('/')
            if len(parts) < 4:
                return self.err(400, 'Invalid category path')
            level = urllib.parse.unquote(parts[2])
            cat = urllib.parse.unquote(parts[3])
            docs = [d for d in all_docs() if d['level'] == level and d['category_slug'] == cat]
            counts = {}
            for d in docs:
                slug = d.get('subject_slug') or 'autres'
                counts[slug] = counts.get(slug, 0) + 1
            sub_list = _subject_list(counts)
            return self.json(200, {
                'ok': True,
                'level': level,
                'category': cat,
                'total': len(docs),
                'subjects': sub_list,
                'chapters': chunk_groups(docs),
            })
        if path.startswith('/api/matiere/'):
            parts = path.strip('/').split('/')
            if len(parts) < 4:
                return self.err(400, 'Invalid subject path')
            level = urllib.parse.unquote(parts[2])
            subject = subject_slug(urllib.parse.unquote(parts[3]))
            cat = urllib.parse.unquote(parts[4]) if len(parts) >= 5 else ''
            docs = [d for d in all_docs()
                    if d['level'] == level and (d.get('subject_slug') or 'autres') == subject]
            counts = {}
            for d in docs:
                counts[d['category_slug']] = counts.get(d['category_slug'], 0) + 1
            level_subjects = {}
            for d in all_docs():
                if d['level'] == level:
                    slug = d.get('subject_slug') or 'autres'
                    level_subjects[slug] = level_subjects.get(slug, 0) + 1
            shown = [d for d in docs if not cat or d['category_slug'] == category_slug(cat)]
            return self.json(200, {
                'ok': True,
                'level': level,
                'subject': subject,
                'subject_label': subject_label(subject),
                'category': category_slug(cat) if cat else '',
                'total': len(shown),
                'categories': [dict(c, count=counts.get(c['slug'], 0)) for c in CATEGORIES],
                'subjects': _subject_list(level_subjects),
                'chapters': chunk_groups(shown),
                'recent': docs[:6],
            })
        if path in ('/api/documents', '/api/search'):
            docs = all_docs()
            q = (qs.get('q', [''])[0] or '').strip().lower()
            level = qs.get('level', [''])[0]
            cat = qs.get('category', [''])[0]
            subject = qs.get('subject', [''])[0]
            chapter = qs.get('chapter', [''])[0]
            out = []
            for d in docs:
                if level and d['level'] != level:
                    continue
                if cat and d['category_slug'] != category_slug(cat):
                    continue
                if subject and (d.get('subject_slug') or 'autres') != subject_slug(subject):
                    continue
                if chapter and chapter.lower() not in str(d.get('chapter', '')).lower():
                    continue
                if q and q not in ' '.join(str(d.get(k, '') or '') for k in ('title', 'filename', 'chapter', 'subject', 'category', 'level')).lower():
                    continue
                out.append(d)
            return self.json(200, {'ok': True, 'items': out})
        if path == '/api/recent':
            try:
                limit = max(1, min(50, int(qs.get('limit', ['8'])[0])))
            except ValueError:
                limit = 8
            return self.json(200, {'ok': True, 'items': all_docs()[:limit]})
        if path.startswith('/api/doc/'):
            parts = path.strip('/').split('/')
            if len(parts) < 3:
                return self.err(400, 'Invalid document id')
            doc_id = parts[2]
            if len(parts) >= 4 and parts[3] == 'file':
                return self.serve_file(doc_id, download=qs.get('download', ['0'])[0] in ('1', 'true', 'yes'))
            if len(parts) >= 5 and parts[3] == 'image':
                return self.serve_image(doc_id, parts[4])
            doc = next((d for d in all_docs() if str(d['id']) == str(doc_id)), None)
            if not doc:
                return self.err(404, 'Document introuvable')
            if len(parts) >= 4 and parts[3] == 'article':
                payload = extract_article(doc)
                payload['ok'] = True
                payload['item'] = doc
                return self.json(200, payload)
            return self.json(200, {'ok': True, 'item': doc})
        if path == '/api/admin/state':
            return self.json(200, {
                'ok': True,
                'sync_status': 'Synchronisation automatique active',
                'jobs': self.admin_jobs(),
                'docs': len(all_docs()),
            })
        if path.startswith('/api/'):
            return self.err(404, 'Not found')
        if path.startswith('/static/'):
            return self.static(path[len('/static/'):])
        return self.static(path)

    def admin_jobs(self):
        conn = connect()
        try:
            tables = [r[0] for r in conn.execute("select name from sqlite_master where type='table'")]
            if 'docx_jobs' in tables:
                rows = conn.execute('select * from docx_jobs order by id desc limit 20').fetchall()
                return [dict(r) for r in rows]
            if 'sync_log' in tables:
                rows = conn.execute('select * from sync_log order by rowid desc limit 20').fetchall()
                return [dict(r) for r in rows]
            return []
        except Exception:
            return []
        finally:
            conn.close()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == '/api/admin/docx/upload':
            try:
                fields = parse_multipart(self)
                upload = fields.get('file')
                if not upload or not upload.get('filename', '').lower().endswith('.docx'):
                    return self.err(400, 'Fichier .docx requis')
                subject = fields.get('subject', {}).get('data', b'').decode('utf-8', 'ignore').strip()
                category = fields.get('category', {}).get('data', b'cours').decode('utf-8', 'ignore').strip()
                chapter = fields.get('chapter', {}).get('data', b'').decode('utf-8', 'ignore').strip()
                level = fields.get('level', {}).get('data', b'tronc-commun').decode('utf-8', 'ignore').strip()
                filename = Path(upload['filename']).name
                chosen_level = level if level in ('tronc-commun', '1ere-bac', '2eme-bac') else 'tronc-commun'
                slug = category_slug(category)
                digest = hashlib.sha256(upload['data']).hexdigest()
                MASTERS_DIR.mkdir(parents=True, exist_ok=True)
                (MASTERS_DIR / (digest + '.docx')).write_bytes(upload['data'])
                conn = connect()
                try:
                    cur = conn.execute(
                        'INSERT INTO docx_jobs (filename,sha256,subject,category,chapter,level,status,created_at,updated_at) '
                        'VALUES (?,?,?,?,?,?,?,?,?)',
                        (filename, digest, subject or 'Mathematics', slug, chapter or 'À classer',
                         chosen_level, 'queued', now_stamp(), now_stamp())
                    )
                    job_id = cur.lastrowid
                    conn.commit()
                finally:
                    conn.close()
                threading.Thread(target=convert_and_publish, args=(job_id,), daemon=True).start()
                return self.json(200, {'ok': True, 'job_id': job_id, 'message': 'DOCX reçu. La conversion va démarrer automatiquement.'})
            except Exception as e:
                return self.err(500, str(e))
        if path == '/api/admin/docx/retry':
            length = int(self.headers.get('Content-Length', '0'))
            try:
                data = json.loads(self.rfile.read(length).decode('utf-8')) if length else {}
                job_id = int(data.get('id'))
            except Exception:
                return self.err(400, 'Identifiant de tâche invalide')
            conn = connect()
            try:
                row = conn.execute('SELECT 1 FROM docx_jobs WHERE id=?', (job_id,)).fetchone()
            finally:
                conn.close()
            if not row:
                return self.err(404, 'Tâche introuvable')
            update_job(job_id, status='queued', error=None)
            threading.Thread(target=convert_and_publish, args=(job_id,), daemon=True).start()
            return self.json(200, {'ok': True, 'queued': job_id})
        if path == '/api/rescan':
            try:
                from .library import scan_and_sync
                scan_and_sync()
                return self.json(200, {'ok': True, 'message': 'Analyse terminée.'})
            except Exception as e:
                return self.err(500, str(e))
        return self.err(404, 'Not found')


def run_server():
    """Return the HTTP server; app.main owns startup, watcher and shutdown."""
    connect()
    try:
        from .config import HOST, PORT
    except Exception:
        HOST, PORT = '0.0.0.0', 8765
    return ThreadingHTTPServer((HOST, PORT), Handler)


if __name__ == '__main__':
    run_server().serve_forever()
