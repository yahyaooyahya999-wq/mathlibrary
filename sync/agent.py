"""Reconciliation engine: local Windows folders -> public website.

Semantics:
- new PDF/DOCX       -> publish (DOCX is converted to PDF on the server)
- changed file       -> replace (document id kept, public link stays valid)
- renamed/moved file -> publish with ``move_from`` (id kept, no duplicate)
- deleted file       -> delete from the public site
- failures           -> persisted queue with exponential backoff, retried later
- safety             -> refuse a mass deletion if the local library looks
                        empty/broken unless ``allow_mass_delete`` is enabled

The same content is stored only once on the server (SHA-256 addressing), so
duplicating a file locally never duplicates storage.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from . import __version__
from .client import SyncClient, SyncError
from .config import SyncConfig
from .scanner import Scanner, ScanResult
from .state import State
from .watcher import start_watcher, stop_watcher

logger = logging.getLogger("mathlibrary.sync")

DELETE_BATCH = 100
MAX_REPORTED_ERRORS = 5


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class SyncSummary:
    created: int = 0
    updated: int = 0
    moved: int = 0
    unchanged: int = 0
    deleted: int = 0
    failed: int = 0
    skipped: int = 0
    pending: int = 0
    local_docs: int = 0
    server_docs: int = 0
    unclassified: int = 0
    manifest_ok: bool = False
    mass_delete_blocked: bool = False
    blocked_reason: str = ""
    errors: list[str] = field(default_factory=list)

    @property
    def changed(self) -> int:
        return self.created + self.updated + self.moved + self.deleted


class SyncAgent:
    def __init__(
        self,
        config: SyncConfig,
        client: Optional[SyncClient] = None,
        state: Optional[State] = None,
        log: Optional[logging.Logger] = None,
    ):
        self.config = config
        self.client = client or SyncClient(config.api_base, config.token)
        self.state = state or State(config.state_db)
        self.scanner = Scanner(config.library_root, self.state, config.max_file_mb)
        self.log = log or logger
        self._lock = threading.Lock()
        self._last_scan: ScanResult = ScanResult()

    def close(self) -> None:
        try:
            self.state.close()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # One reconciliation pass
    # ------------------------------------------------------------------
    def run_once(self) -> Optional[SyncSummary]:
        if not self._lock.acquire(blocking=False):
            self.log.debug("Passe précédente encore en cours, ignorée.")
            return None
        summary = SyncSummary()
        started = time.time()
        try:
            local = self.scanner.scan()
            self._last_scan = local
            summary.local_docs = len(local.files)
            summary.unclassified = len(local.unclassified)
            for err in local.errors[:MAX_REPORTED_ERRORS]:
                summary.errors.append(err)
            for rel in local.oversized[:MAX_REPORTED_ERRORS]:
                self.log.warning("%s : fichier trop volumineux, ignoré.", rel)

            server: dict[str, dict] = {}
            try:
                manifest = self.client.manifest()
                summary.manifest_ok = True
                for item in manifest.get("items") or []:
                    rel = str(item.get("rel_path") or "")
                    if rel:
                        server[rel] = item
            except SyncError as exc:
                summary.errors.append(f"Manifeste indisponible : {exc}")
                self.log.error("Manifeste indisponible : %s", exc)

            summary.server_docs = len(server)

            if summary.manifest_ok:
                keep_old = self._sync_uploads(local, server, summary)
                self._sync_deletes(local, server, summary, keep_old)
            else:
                summary.skipped += len(local.files)

            self._prune_pending(local)
            summary.pending = self.state.pending_count()
            elapsed = time.time() - started
            if summary.changed or summary.failed:
                self.log.info(
                    "Sync terminée en %.1fs : +%d ~%d ->%d -%d | erreurs %d | en attente %d",
                    elapsed, summary.created, summary.updated, summary.moved,
                    summary.deleted, summary.failed, summary.pending,
                )
            else:
                self.log.debug("Rien à synchroniser (%d documents en ligne).", summary.server_docs)
        except Exception as exc:  # never let the loop die
            self.log.exception("Erreur inattendue pendant la synchronisation")
            summary.errors.append(f"Erreur interne : {exc}")
            summary.failed += 1
        finally:
            try:
                self._write_status(summary)
            except Exception:
                self.log.exception("Impossible d'écrire le statut de synchronisation")
            self._lock.release()
        return summary

    # ------------------------------------------------------------------
    # Uploads / moves
    # ------------------------------------------------------------------
    def _sync_uploads(self, local: ScanResult, server: dict[str, dict], summary: SyncSummary) -> set[str]:
        server_by_sha: dict[str, list[str]] = {}
        for rel, item in server.items():
            # For DOCX-generated lessons the manifest carries the Word hash;
            # the PDF hash alone cannot identify a changed source file.
            sha = str(item.get("source_sha256") or item.get("sha256") or "")
            if sha:
                server_by_sha.setdefault(sha, []).append(rel)
        for rels in server_by_sha.values():
            rels.sort()

        claimed_old: set[str] = set()
        protected_old: set[str] = set()

        for rel in sorted(local.files):
            lf = local.files[rel]
            current = server.get(rel)
            current_sha = str(
                (current or {}).get("source_sha256") or (current or {}).get("sha256") or ""
            )
            if current is not None and current_sha == lf.sha256:
                summary.unchanged += 1
                self.state.clear_pending(f"up:{rel}")
                continue

            move_from: Optional[str] = None
            if current is None:
                for candidate in server_by_sha.get(lf.sha256, []):
                    if candidate == rel or candidate in local.present or candidate in claimed_old:
                        continue
                    move_from = candidate
                    claimed_old.add(candidate)
                    protected_old.add(candidate)
                    break

            key = f"up:{rel}"
            if not self.state.can_attempt(key):
                summary.skipped += 1
                if move_from:
                    protected_old.add(move_from)
                continue

            try:
                stat = lf.path.stat()
            except OSError as exc:
                summary.failed += 1
                summary.errors.append(f"{rel} : {exc}")
                self.state.record_failure(key, "upload", rel, str(exc), sha256=lf.sha256, move_from=move_from)
                continue
            if stat.st_size != lf.size or abs(stat.st_mtime - lf.mtime) > 0.000001:
                summary.skipped += 1
                summary.errors.append(f"{rel} : modifié pendant le scan, reporté")
                if move_from:
                    protected_old.add(move_from)
                continue

            try:
                if lf.is_docx:
                    response = self.client.publish_docx(
                        lf.path,
                        rel_path=lf.source_rel_path,
                        sha256=lf.sha256,
                        mtime=lf.mtime,
                        move_from=move_from,
                    )
                else:
                    response = self.client.publish(
                        lf.path,
                        rel_path=rel,
                        sha256=lf.sha256,
                        mtime=lf.mtime,
                        move_from=move_from,
                    )
            except SyncError as exc:
                summary.failed += 1
                summary.errors.append(f"{rel} : {exc}")
                self.state.record_failure(
                    key, "upload", rel, str(exc), sha256=lf.sha256, move_from=move_from
                )
                if move_from:
                    protected_old.add(move_from)
                self.log.warning("Échec publication %s : %s", rel, exc)
                continue

            action = str(response.get("action") or ("updated" if current else "created"))
            if action == "moved":
                summary.moved += 1
            elif action == "updated":
                summary.updated += 1
            elif action == "unchanged":
                summary.unchanged += 1
            elif action == "queued":
                summary.created += 1
            else:
                summary.created += 1

            self.state.set_file(rel, lf.size, lf.mtime, lf.sha256)
            self.state.clear_pending(key)
            if move_from:
                self.state.clear_pending(f"up:{move_from}")
                self.state.clear_pending(f"del:{move_from}")
                self.state.remove_file(move_from)
                self.log.info("Déplacé : %s -> %s", move_from, rel)
            elif action == "updated":
                self.log.info("Mis à jour : %s", rel)
            elif action == "queued":
                self.log.info("Conversion DOCX lancée : %s", rel)
            else:
                suffix = " (DOCX)" if lf.is_docx else ""
                self.log.info("Publié : %s%s", rel, suffix)

        return protected_old

    # ------------------------------------------------------------------
    # Deletions
    # ------------------------------------------------------------------
    def _sync_deletes(
        self,
        local: ScanResult,
        server: dict[str, dict],
        summary: SyncSummary,
        keep_old: set[str],
    ) -> None:
        if not server:
            return
        candidates = sorted(
            rel for rel in server
            if rel not in local.present and rel not in keep_old
        )
        if not candidates:
            return

        # Safety net: an empty/renamed library root or a broken scan must never
        # wipe the public site. The owner can opt in explicitly.
        if not self.config.allow_mass_delete:
            reason = ""
            if not local.present:
                reason = "Bibliothèque locale vide ou dossier introuvable."
            elif not summary.manifest_ok:
                reason = "Manifeste serveur indisponible."
            elif len(candidates) > max(20, int(len(server) * 0.25)):
                reason = (
                    f"{len(candidates)} suppressions sur {len(server)} documents "
                    "(seuil de sécurité dépassé)."
                )
            if reason:
                summary.mass_delete_blocked = True
                summary.blocked_reason = reason
                summary.skipped += len(candidates)
                msg = f"Suppression de masse bloquée : {reason}"
                self.log.warning(msg)
                summary.errors.append(
                    msg + " Activez allow_mass_delete dans sync_config.json pour confirmer."
                )
                return

        for start in range(0, len(candidates), DELETE_BATCH):
            batch = candidates[start:start + DELETE_BATCH]
            due = [rel for rel in batch if self.state.can_attempt(f"del:{rel}")]
            summary.skipped += len(batch) - len(due)
            if not due:
                continue
            try:
                response = self.client.delete(rel_paths=due)
            except SyncError as exc:
                summary.failed += len(due)
                summary.errors.append(f"Suppression : {exc}")
                for rel in due:
                    self.state.record_failure(f"del:{rel}", "delete", rel, str(exc))
                self.log.warning("Échec suppression de %d document(s) : %s", len(due), exc)
                continue

            removed = set(str(p) for p in (response.get("paths") or due))
            summary.deleted += len(due)
            for rel in due:
                self.state.clear_pending(f"del:{rel}")
                self.state.remove_file(rel)
            missing = [rel for rel in due if rel not in removed]
            if missing:
                self.log.debug("%d document(s) déjà absents du serveur.", len(missing))
            self.log.info("Supprimés du site : %d document(s).", len(due))

    # ------------------------------------------------------------------
    # Status reporting
    # ------------------------------------------------------------------
    def _prune_pending(self, local: ScanResult) -> None:
        for row in self.state.pending_items():
            key = row["key"]
            if key.startswith("up:") and key[3:] not in local.present:
                self.state.clear_pending(key)
            elif key.startswith("del:") and key[4:] in local.present:
                self.state.clear_pending(key)

    def _write_status(self, summary: SyncSummary) -> None:
        now = _now_iso()
        pending = self.state.pending_count()
        ok = summary.manifest_ok and summary.failed == 0 and pending == 0
        if ok:
            self.state.set_meta("last_success_at", now)
        if summary.changed:
            self.state.set_meta("last_change_at", now)
        last_success = self.state.get_meta("last_success_at") or ""
        last_change = self.state.get_meta("last_change_at") or ""
        status = "ok"
        if not summary.manifest_ok:
            status = "offline"
        elif summary.failed or pending or summary.mass_delete_blocked:
            status = "warning"

        scan = self._last_scan
        payload = {
            "status": status,
            "last_sync_at": now,
            "last_success_at": last_success,
            "last_change_at": last_change,
            "pending": pending,
            "errors": len(summary.errors),
            "documents_local": summary.local_docs,
            "documents_server": summary.server_docs,
            "unclassified": summary.unclassified,
            "unclassified_items": scan.unclassified[:20],
            "hostname": self.config.hostname,
            "version": __version__,
            "library_root": str(self.config.library_root),
            "last_error": (summary.errors[-1][:500] if summary.errors else ""),
            "interval_seconds": self.config.interval_seconds,
            "changed_last_run": summary.changed,
            "mass_delete_blocked": summary.mass_delete_blocked,
            "updated_at": now,
        }

        target = Path(self.config.status_file)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, target)

        # The server only needs small scalar fields; sending is best effort.
        try:
            self.client.push_status(
                {
                    "status": status,
                    "last_sync_at": now,
                    "last_success_at": last_success,
                    "last_change_at": last_change,
                    "pending": pending,
                    "errors": len(summary.errors),
                    "documents_local": summary.local_docs,
                    "documents_server": summary.server_docs,
                    "unclassified": summary.unclassified,
                    "hostname": self.config.hostname,
                    "version": __version__,
                    "library_root": str(self.config.library_root),
                    "last_error": payload["last_error"],
                    "interval_seconds": self.config.interval_seconds,
                }
            )
        except SyncError as exc:
            self.log.debug("Statut non transmis au serveur : %s", exc)

    # ------------------------------------------------------------------
    # Foreground loop with realtime watcher + periodic fallback
    # ------------------------------------------------------------------
    def run_forever(self, stop_event: Optional[threading.Event] = None) -> None:
        stop_event = stop_event or threading.Event()
        trigger = threading.Event()

        def changed():
            trigger.set()

        observer = start_watcher(self.config.library_root, changed, self.log)
        self.log.info(
            "Agent démarré : %s -> %s (toutes les %ds)",
            self.config.library_root, self.config.api_base, self.config.interval_seconds,
        )
        try:
            self.run_once()
            while not stop_event.is_set():
                triggered = trigger.wait(timeout=self.config.interval_seconds)
                if stop_event.is_set():
                    break
                if triggered:
                    # Debounce: let the file copy/rename finish.
                    time.sleep(1.5)
                    trigger.clear()
                self.run_once()
        finally:
            stop_watcher(observer)
            self.close()
            self.log.info("Agent arrêté.")
