import time
import threading
from pathlib import Path
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
from .config import LIBRARY_ROOT, SUBJECTS, CATEGORIES
from .library import (
    is_pdf, upsert_document, remove_document_if_missing, parse_pdf_location,
    ensure_library_structure, ensure_chapter_across_categories, scan_and_sync
)
from .db import log_event

class DebouncedHandler(FileSystemEventHandler):
    def __init__(self, callback, delay=1.0):
        super().__init__()
        self.callback = callback
        self.delay = delay
        self._lock = threading.Lock()
        self._pending = {}

    def _schedule(self, key, action, path):
        with self._lock:
            old = self._pending.get(key)
            if old:
                old['timer'].cancel()
            timer = threading.Timer(self.delay, self._fire, args=(key,))
            self._pending[key] = {'timer': timer, 'action': action, 'path': path}
            timer.start()

    def _fire(self, key):
        with self._lock:
            item = self._pending.pop(key, None)
        if item:
            try:
                self.callback(item['action'], item['path'])
            except Exception as e:
                log_event('error', f'Watcher callback error: {e}')

    def on_created(self, event):
        p = Path(event.src_path)
        if event.is_directory:
            # if a chapter folder was created, mirror it across categories
            self._schedule(('dir_created', str(p)), 'dir_created', p)
            return
        if is_pdf(p):
            self._schedule(('file', str(p).lower()), 'upsert', p)

    def on_modified(self, event):
        if event.is_directory:
            return
        p = Path(event.src_path)
        if is_pdf(p):
            self._schedule(('file', str(p).lower()), 'upsert', p)

    def on_moved(self, event):
        if event.is_directory:
            # treat as create at dest
            dest = Path(event.dest_path)
            self._schedule(('dir_created', str(dest)), 'dir_created', dest)
            return
        src = Path(event.src_path)
        dest = Path(event.dest_path)
        if src.suffix.lower() == '.pdf':
            self._schedule(('file_del', str(src).lower()), 'delete', src)
        if dest.suffix.lower() == '.pdf':
            self._schedule(('file', str(dest).lower()), 'upsert', dest)

    def on_deleted(self, event):
        if event.is_directory:
            return
        p = Path(event.src_path)
        if p.suffix.lower() == '.pdf':
            self._schedule(('file_del', str(p).lower()), 'delete', p)

class LibraryWatcher:
    def __init__(self):
        self.observer = None
        self._started = False
        self._lock = threading.Lock()

    def _handle(self, action, path: Path):
        if action == 'dir_created':
            self._maybe_mirror_chapter(path)
            return
        if action == 'delete':
            removed = remove_document_if_missing(path)
            if removed:
                log_event('info', f'Removed from index (deleted/moved): {path.name}')
            return
        if action == 'upsert':
            # wait a bit for copy to finish
            for _ in range(5):
                if path.exists():
                    break
                time.sleep(0.3)
            if not path.exists():
                return
            doc_id, result = upsert_document(path)
            if result == 'added':
                log_event('info', f'Indexed new PDF: {path.name}')
            elif result == 'updated':
                log_event('info', f'Updated PDF: {path.name}')
            elif result == 'unclassified':
                log_event('warn', f'Unclassified PDF (wrong location): {path}')
            # not_ready: ignore silently; a later modify event or rescan will catch it

    def _maybe_mirror_chapter(self, path: Path):
        """If a new chapter folder is created under Subject/Category, create same chapter in other categories."""
        try:
            rel = path.resolve().relative_to(LIBRARY_ROOT.resolve())
        except Exception:
            return
        parts = rel.parts
        # Expect Subject/Category/Chapter
        if len(parts) == 3:
            subject, category, chapter = parts
            if subject in SUBJECTS and category in CATEGORIES:
                ensure_chapter_across_categories(subject, chapter)
                log_event('info', f'Chapter folder detected and mirrored: {subject} / {chapter}')

    def start(self):
        with self._lock:
            if self._started:
                return
            ensure_library_structure()
            handler = DebouncedHandler(self._handle, delay=1.0)
            self.observer = Observer()
            self.observer.schedule(handler, str(LIBRARY_ROOT), recursive=True)
            self.observer.daemon = True
            self.observer.start()
            self._started = True
            log_event('info', f'Watching library: {LIBRARY_ROOT}')

    def stop(self):
        with self._lock:
            if self.observer:
                self.observer.stop()
                self.observer.join(timeout=3)
                self.observer = None
            self._started = False

watcher = LibraryWatcher()
