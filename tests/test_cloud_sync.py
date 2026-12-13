from __future__ import annotations

import hashlib
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import quote

from werkzeug.security import generate_password_hash
from werkzeug.serving import make_server

from cloud.app import create_app
from cloud.db import normalize_database_url
from cloud.settings import Settings
from sync.agent import SyncAgent
from sync.client import SyncClient, SyncError
from sync.config import SyncConfig
from sync.state import State


def make_pdf(tag: str) -> bytes:
    return (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [] /Count 0 >> endobj\n"
        + f"% unique-content: {tag}\n".encode("utf-8")
        + b"trailer << /Root 1 0 R >>\n%%EOF\n"
    )


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_settings(tmp: Path) -> Settings:
    settings = Settings()
    settings.env = "test"
    settings.public_url = "http://localhost"
    settings.secret_key = "s" * 64
    settings.admin_password_hash = generate_password_hash("correct-horse-battery", method="scrypt")
    settings.admin_password = ""
    settings.sync_token = "t" * 48
    settings.database_url = f"sqlite:///{(tmp / 'test.db').as_posix()}"
    settings.storage_backend = "local"
    settings.storage_dir = tmp / "pdfs"
    settings.cookie_secure = False
    settings.behind_proxy = False
    settings.trusted_hosts = []
    settings.max_upload_mb = 5
    settings.session_hours = 1
    settings.log_retention = 200
    return settings


class CloudApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ml-cloud-"))
        self.settings = make_settings(self.tmp)
        self.app = create_app(self.settings)
        self.client = self.app.test_client()
        self.auth = {"Authorization": f"Bearer {self.settings.sync_token}"}

    def tearDown(self):
        self.client = None

    # -- public ------------------------------------------------------
    def test_public_browsing_is_open(self):
        self.assertEqual(self.client.get("/api/health").status_code, 200)
        config = self.client.get("/api/config").get_json()
        self.assertEqual(config["mode"], "cloud")
        self.assertEqual(len(config["subjects"]), 8)
        self.assertTrue(config["supports_sync"])

        stats = self.client.get("/api/stats").get_json()
        self.assertEqual(stats["total_documents"], 0)
        self.assertEqual(stats["mode"], "cloud")

        subjects = self.client.get("/api/subjects").get_json()["items"]
        self.assertEqual(len(subjects), 8)
        self.assertEqual(subjects[0]["total"], 0)

        self.assertEqual(self.client.get("/api/documents").get_json()["items"], [])
        self.assertEqual(self.client.get("/api/unclassified").get_json()["items"], [])
        self.assertEqual(self.client.get("/api/search?q=math").status_code, 200)
        self.assertEqual(self.client.get("/api/doc/9999").status_code, 404)

    # -- admin -------------------------------------------------------
    def test_admin_requires_login(self):
        self.assertEqual(self.client.get("/api/admin/overview").status_code, 401)
        self.assertFalse(self.client.get("/api/admin/session").get_json()["authenticated"])

        bad = self.client.post("/api/admin/login", json={"password": "wrong"})
        self.assertEqual(bad.status_code, 401)

        evil = self.client.post(
            "/api/admin/login",
            json={"password": "correct-horse-battery"},
            headers={"Origin": "https://evil.example"},
        )
        self.assertEqual(evil.status_code, 403)

        good = self.client.post("/api/admin/login", json={"password": "correct-horse-battery"})
        self.assertEqual(good.status_code, 200)
        self.assertTrue(self.client.get("/api/admin/session").get_json()["authenticated"])

        overview = self.client.get("/api/admin/overview")
        self.assertEqual(overview.status_code, 200)
        payload = overview.get_json()
        self.assertIn("stats", payload)
        self.assertIn("sync", payload)

        self.client.post("/api/admin/logout")
        self.assertEqual(self.client.get("/api/admin/overview").status_code, 401)

    # -- sync API ----------------------------------------------------
    def _publish(self, body: bytes, rel_path: str, *, move_from=None, token=None):
        meta = {"rel_path": rel_path, "sha256": sha(body), "mtime": 1.0}
        if move_from:
            meta["move_from"] = move_from
        headers = {"Authorization": f"Bearer {token}"} if token else self.auth
        return self.client.post(
            "/api/sync/publish",
            data={"meta": json.dumps(meta), "file": (io.BytesIO(body), Path(rel_path).name)},
            headers=headers,
            content_type="multipart/form-data",
        )

    def test_sync_lifecycle(self):
        body = make_pdf("v1")
        old_path = "Mathematics/Cours/Polynômes/cours-1.pdf"
        new_path = "Mathematics/Cours/Valeur absolue/cours-1.pdf"

        self.assertEqual(self._publish(body, old_path, token="bad").status_code, 401)

        first = self._publish(body, old_path)
        self.assertEqual(first.status_code, 200, first.get_data(as_text=True))
        doc_id = first.get_json()["id"]
        self.assertEqual(first.get_json()["action"], "created")
        self.assertNotEqual(doc_id, None)

        manifest = self.client.get("/api/sync/manifest", headers=self.auth).get_json()
        self.assertEqual(manifest["count"], 1)
        self.assertEqual(manifest["items"][0]["rel_path"], old_path)

        same = self._publish(body, old_path)
        self.assertEqual(same.get_json()["action"], "unchanged")
        self.assertEqual(same.get_json()["id"], doc_id)

        # Range requests for PDF.js / download resume.
        ranged = self.client.get(f"/api/doc/{doc_id}/file", headers={"Range": "bytes=0-3"})
        self.assertEqual(ranged.status_code, 206)
        self.assertEqual(ranged.data, b"%PDF")
        self.assertEqual(ranged.headers["Content-Range"], f"bytes 0-3/{len(body)}")
        full = self.client.get(f"/api/doc/{doc_id}/file")
        self.assertEqual(full.status_code, 200)
        self.assertEqual(full.data, body)
        etag = full.headers["ETag"]
        cached = self.client.get(f"/api/doc/{doc_id}/file", headers={"If-None-Match": etag})
        self.assertEqual(cached.status_code, 304)

        # Rename/move keeps the same document id and public link.
        moved = self._publish(body, new_path, move_from=old_path)
        self.assertEqual(moved.status_code, 200)
        self.assertEqual(moved.get_json()["action"], "moved")
        self.assertEqual(moved.get_json()["id"], doc_id)
        manifest = self.client.get("/api/sync/manifest", headers=self.auth).get_json()
        self.assertEqual(manifest["count"], 1)
        self.assertEqual(manifest["items"][0]["rel_path"], new_path)

        # Replacing the content updates the same document (no duplicate).
        body2 = make_pdf("v2")
        updated = self._publish(body2, new_path)
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["action"], "updated")
        self.assertEqual(updated.get_json()["id"], doc_id)
        self.assertEqual(self.client.get(f"/api/doc/{doc_id}/file").data, body2)

        # Validation: traversal, wrong hash, missing file header.
        self.assertEqual(
            self._publish(body2, "Mathematics/Cours/../../evil.pdf").status_code, 400
        )
        bad_hash = self.client.post(
            "/api/sync/publish",
            data={
                "meta": json.dumps({"rel_path": new_path, "sha256": "0" * 64}),
                "file": (io.BytesIO(body2), "x.pdf"),
            },
            headers=self.auth,
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_hash.status_code, 422)
        not_pdf = self._publish(b"<html>nope</html>", "SVT/Cours/Cellule/x.pdf")
        self.assertEqual(not_pdf.status_code, 400)

        # Admin edits are protected.
        forced = self.client.post(
            "/api/doc/update", json={"id": doc_id, "chapter": "Autre"}
        )
        self.assertEqual(forced.status_code, 401)
        self.client.post("/api/admin/login", json={"password": "correct-horse-battery"})
        edited = self.client.post(
            "/api/doc/update",
            json={
                "id": doc_id,
                "title": "Titre corrigé",
                "subject": "Mathematics",
                "category": "Cours",
                "chapter": "Valeur absolue",
            },
        )
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(edited.get_json()["item"]["title"], "Titre corrigé")

        # Delete removes the DB row and the stored object.
        deleted = self.client.post(
            "/api/sync/delete", json={"rel_paths": [new_path]}, headers=self.auth
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(deleted.get_json()["deleted"], 1)
        self.assertEqual(self.client.get(f"/api/doc/{doc_id}/file").status_code, 404)
        stored = list((self.tmp / "pdfs" / "pdfs").glob("*.pdf"))
        # body and body2 had different hashes; both must be garbage-collected.
        self.assertEqual(stored, [])


class SyncAgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ml-agent-"))
        self.settings = make_settings(self.tmp / "server")
        self.settings.storage_dir.mkdir(parents=True, exist_ok=True)
        self.app = create_app(self.settings)

        self.server = make_server("127.0.0.1", 0, self.app, threaded=True)
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

        self.library = self.tmp / "library"
        self.library.mkdir(parents=True)
        self.client = SyncClient(
            f"http://127.0.0.1:{self.port}", self.settings.sync_token, max_retries=1
        )
        self.config = SyncConfig(
            api_base=f"http://127.0.0.1:{self.port}",
            token=self.settings.sync_token,
            library_root=self.library,
            interval_seconds=5,
            max_file_mb=5,
            state_db=self.tmp / "state" / "sync_state.db",
            status_file=self.tmp / "state" / "status.json",
            log_file=self.tmp / "state" / "sync.log",
            allow_mass_delete=False,
            hostname="TEST-PC",
        )
        self.state = State(self.config.state_db)
        self.agent = SyncAgent(self.config, client=self.client, state=self.state)

    def tearDown(self):
        self.agent.close()
        self.server.shutdown()
        self.thread.join(timeout=5)

    def _write(self, rel_path: str, body: bytes) -> Path:
        path = self.library / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        return path

    def test_end_to_end_reconciliation(self):
        rel = "Mathematics/Cours/Polynômes/cours.pdf"
        self._write(rel, make_pdf("v1"))
        summary = self.agent.run_once()
        self.assertEqual(summary.created, 1, summary.errors)
        self.assertEqual(summary.failed, 0, summary.errors)

        manifest = self.client.manifest()
        self.assertEqual(manifest["count"], 1)
        doc_id = manifest["items"][0]["id"]

        # Unclassified PDF never leaves the PC.
        self._write("brouillon.pdf", make_pdf("draft"))
        summary = self.agent.run_once()
        self.assertEqual(summary.unclassified, 1)
        self.assertEqual(self.client.manifest()["count"], 1)
        status = json.loads(self.config.status_file.read_text(encoding="utf-8"))
        self.assertEqual(status["status"], "ok")
        self.assertEqual(status["documents_server"], 1)
        self.assertEqual(status["unclassified"], 1)
        self.assertEqual(status["hostname"], "TEST-PC")

        # Rename/move: same id, no duplicate.
        moved_rel = "Mathematics/Cours/Valeur absolue/cours.pdf"
        target = self.library / moved_rel
        target.parent.mkdir(parents=True, exist_ok=True)
        (self.library / rel).rename(target)
        summary = self.agent.run_once()
        self.assertEqual(summary.moved, 1, summary.errors)
        manifest = self.client.manifest()
        self.assertEqual(manifest["count"], 1)
        self.assertEqual(manifest["items"][0]["id"], doc_id)
        self.assertEqual(manifest["items"][0]["rel_path"], moved_rel)

        # Replace: same id, new content.
        self._write(moved_rel, make_pdf("v2"))
        summary = self.agent.run_once()
        self.assertEqual(summary.updated, 1, summary.errors)
        manifest = self.client.manifest()
        self.assertEqual(manifest["count"], 1)
        self.assertEqual(manifest["items"][0]["id"], doc_id)
        self.assertEqual(manifest["items"][0]["sha256"], sha(make_pdf("v2")))

        # Second document.
        self._write("SVT/Exercices/Cellule/exo.pdf", make_pdf("svt"))
        summary = self.agent.run_once()
        self.assertEqual(summary.created, 1, summary.errors)
        self.assertEqual(self.client.manifest()["count"], 2)

        # Safety: an accidentally empty local library must not wipe the site.
        (self.library / moved_rel).unlink()
        (self.library / "SVT/Exercices/Cellule/exo.pdf").unlink()
        (self.library / "brouillon.pdf").unlink()
        summary = self.agent.run_once()
        self.assertTrue(summary.mass_delete_blocked)
        self.assertEqual(summary.deleted, 0)
        self.assertEqual(self.client.manifest()["count"], 2)

        # Explicit opt-in allows the (intentional) mass deletion.
        self.config.allow_mass_delete = True
        summary = self.agent.run_once()
        self.assertEqual(summary.deleted, 2, summary.errors)
        self.assertEqual(self.client.manifest()["count"], 0)


class ConfigHelpersTests(unittest.TestCase):
    def test_database_urls_use_psycopg3(self):
        self.assertEqual(
            normalize_database_url("postgres://u:p@host:5432/db"),
            "postgresql+psycopg://u:p@host:5432/db",
        )
        self.assertEqual(
            normalize_database_url("postgresql://u:p@host/db"),
            "postgresql+psycopg://u:p@host/db",
        )
        already = "postgresql+psycopg://u:p@host/db"
        self.assertEqual(normalize_database_url(already), already)
        self.assertEqual(normalize_database_url("sqlite:///x.db"), "sqlite:///x.db")

    def test_docker_compose_dollar_escaping(self):
        import os

        saved = {k: os.environ.get(k) for k in ("ADMIN_PASSWORD_HASH", "ENV_FILE")}
        try:
            os.environ["ADMIN_PASSWORD_HASH"] = "scrypt:1:2:3$$salt$$digest"
            os.environ["ENV_FILE"] = str(Path(tempfile.gettempdir()) / "ml-nonexistent.env")
            settings = Settings()
            self.assertEqual(settings.admin_password_hash, "scrypt:1:2:3$salt$digest")
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


class StateQueueTests(unittest.TestCase):
    def test_backoff_queue(self):
        tmp = Path(tempfile.mkdtemp(prefix="ml-state-"))
        state = State(tmp / "state.db")
        try:
            key = "up:Mathematics/Cours/X/y.pdf"
            self.assertTrue(state.can_attempt(key))
            state.record_failure(key, "upload", "Mathematics/Cours/X/y.pdf", "boom")
            self.assertFalse(state.can_attempt(key))
            self.assertEqual(state.pending_count(), 1)
            # Simulate the backoff elapsing.
            state._conn.execute("UPDATE pending SET next_at=0 WHERE key=?", (key,))
            state._conn.commit()
            self.assertTrue(state.can_attempt(key))
            state.clear_pending(key)
            self.assertEqual(state.pending_count(), 0)
        finally:
            state.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
