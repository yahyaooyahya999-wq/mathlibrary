"""Filesystem watcher used to trigger an immediate sync after a change.

The periodic scan remains the source of truth: watchdog only makes the agent
react in a couple of seconds instead of waiting for the next interval. If
watchdog is unavailable the agent still works (interval mode only).
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional


def start_watcher(root: Path, on_change, logger=None) -> Optional[object]:
    try:
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer
    except ImportError:
        if logger:
            logger.warning("watchdog indisponible : synchronisation par intervalle uniquement.")
        return None

    class Handler(FileSystemEventHandler):
        def _hit(self, event):
            path = getattr(event, "src_path", "") or ""
            dest = getattr(event, "dest_path", "") or ""
            if event.is_directory:
                # Folder creation/deletion/rename changes the layout.
                if event.event_type in ("created", "deleted", "moved", "modified"):
                    on_change()
                return
            if str(path).lower().endswith(".pdf") or str(dest).lower().endswith(".pdf"):
                on_change()

        def on_created(self, event):
            self._hit(event)

        def on_modified(self, event):
            self._hit(event)

        def on_deleted(self, event):
            self._hit(event)

        def on_moved(self, event):
            if event.is_directory or str(getattr(event, "src_path", "")).lower().endswith(".pdf") \
                    or str(getattr(event, "dest_path", "")).lower().endswith(".pdf"):
                on_change()

    observer = Observer()
    try:
        observer.schedule(Handler(), str(root), recursive=True)
        observer.daemon = True
        observer.start()
    except Exception as exc:  # pragma: no cover - depends on OS permissions
        if logger:
            logger.warning("Surveillance temps réel indisponible (%s) : mode intervalle.", exc)
        return None
    return observer


def stop_watcher(observer) -> None:
    if observer is None:
        return
    try:
        observer.stop()
        observer.join(timeout=5)
    except Exception:
        pass
