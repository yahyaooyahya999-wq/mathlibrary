"""Local Word files are published by the sync agent like PDFs."""
from __future__ import annotations

import hashlib
import io
import json
import tempfile
import time
import unittest
from pathlib import Path

from docx import Document
from werkzeug.security import generate_password_hash

from cloud.app import create_app
from cloud.settings import Settings
from sync.scanner import Scanner
from sync.state import State


def make_docx(text: str) -> bytes:
    doc = Document()
    doc.add_heading("Leçon", 0)
    doc.add_paragraph(text)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def make_settings(tmp: Path) -> Settings:
    settings = Settings()
    settings.env = "test"
    settings.public_url = "http://localhost"
    settings.secret_key = "s" * 64
    settings.admin_password_hash = generate_password_hash("pw", method="scrypt")
    settings.admin_password = ""
    settings.sync_token = "t" * 48
    settings.database_url = f"sqlite:///{(tmp / 'sync.docx.db').as_posix()}"
    settings.storage_backend = "local"
    settings.storage_dir = tmp / "storage"
    settings.cookie_secure = False
    settings.behind_proxy = False
    settings.trusted_hosts = []
    settings.max_upload_mb = 5
    settings.session_hours = 1
    settings.log_retention = 200
    return settings


class DocxSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ml-docx-sync-"))
        self.root = self.tmp / "MathLibrary"
        self.rel = "Physics-Chemistry/Cours/principe d'inircie/lecon.docx"
        self.file = self.root / self.rel
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.data = make_docx("Contenu de la leçon.")
        self.file.write_bytes(self.data)
        self.app = create_app(make_settings(self.tmp))
        self.client = self.app.test_client()
        self.auth = {"Authorization": "Bearer " + "t" * 48}

    def _post(self, sha: str):
        meta = {
            "rel_path": self.rel,
            "sha256": sha,
            "mtime": self.file.stat().st_mtime,
        }
        return self.client.post(
            "/api/sync/docx",
            data={
                "meta": json.dumps(meta, ensure_ascii=False),
                "file": (io.BytesIO(self.data), "lecon.docx"),
            },
            headers=self.auth,
            content_type="multipart/form-data",
        )

    def test_scanner_treats_docx_as_generated_pdf(self):
        state = State(self.tmp / "state.db")
        scanned = Scanner(self.root, state, 5).scan()
        try:
            target = "Physics-Chemistry/Cours/principe d'inircie/lecon.pdf"
            self.assertIn(target, scanned.files)
            self.assertEqual(
                scanned.files[target].sha256,
                hashlib.sha256(self.data).hexdigest(),
            )
            self.assertTrue(scanned.files[target].is_docx)
            self.assertEqual(scanned.files[target].source_rel_path, self.rel)
        finally:
            state.close()

    def test_sync_endpoint_converts_and_is_idempotent(self):
        sha = hashlib.sha256(self.data).hexdigest()
        response = self._post(sha)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        payload = response.get_json()
        self.assertEqual(payload["action"], "created")
        self.assertEqual(
            payload["rel_path"], "Physics-Chemistry/Cours/principe d'inircie/lecon.pdf"
        )
        job_id = payload["job_id"]

        deadline = time.time() + 15
        while time.time() < deadline:
            manifest = self.client.get("/api/sync/manifest", headers=self.auth).get_json()
            if manifest["items"] and manifest["items"][0].get("source_sha256") == sha:
                break
            time.sleep(0.05)
        item = manifest["items"][0]
        self.assertEqual(item["source_sha256"], sha)
        self.assertEqual(item["filename"], "lecon.pdf")

        pdf = self.client.get(f"/api/doc/{item['id']}/file")
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.data.startswith(b"%PDF-"))

        # A repeated scan with the same Word file must not create a new job.
        again = self._post(sha)
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.get_json()["action"], "unchanged")

        # Changing the Word file produces a new conversion, same lesson id.
        self.data = make_docx("Version modifiée.")
        self.file.write_bytes(self.data)
        changed = self._post(hashlib.sha256(self.data).hexdigest())
        self.assertEqual(changed.status_code, 200, changed.get_data(as_text=True))
        self.assertEqual(changed.get_json()["action"], "updated")
        self.assertEqual(changed.get_json()["id"], item["id"])
        self.assertNotEqual(changed.get_json()["job_id"], job_id)


if __name__ == "__main__":
    unittest.main(verbosity=2)
