"""STORAGE_BACKEND=db: PDF bytes live in the SQL database.

This backend makes the free deployment possible without any object-storage
account (no credit card, no extra signup): the only external service is the
PostgreSQL database. The tests below exercise chunk boundaries because HTTP
Range requests must never return shifted bytes.
"""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path

from werkzeug.security import generate_password_hash

from cloud.app import create_app
from cloud.settings import Settings
from cloud.storage import build_storage


def make_pdf(size: int, seed: int = 0) -> bytes:
    head = b"%PDF-1.4\n% db-storage test\n"
    body = bytes((i * 37 + seed) % 251 for i in range(max(size - len(head), 0)))
    return head + body


class DbStorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ml-dbstore-"))
        settings = Settings()
        settings.env = "test"
        settings.public_url = "http://localhost"
        settings.secret_key = "s" * 64
        settings.admin_password_hash = generate_password_hash("pw", method="scrypt")
        settings.admin_password = ""
        settings.sync_token = "t" * 48
        settings.database_url = f"sqlite:///{(self.tmp / 'dbstorage.db').as_posix()}"
        settings.storage_backend = "db"
        settings.cookie_secure = False
        settings.behind_proxy = False
        settings.trusted_hosts = []
        settings.max_upload_mb = 8
        settings.session_hours = 1
        settings.log_retention = 50
        self.settings = settings
        self.app = create_app(settings)
        self.client = self.app.test_client()
        self.storage = build_storage(settings)
        self.auth = {"Authorization": f"Bearer {settings.sync_token}"}

    def test_chunked_roundtrip_and_ranges(self):
        payload = make_pdf(2 * 1024 * 1024 + 12345)  # spans 3 chunks
        key = "pdfs/" + "a" * 64 + ".pdf"

        stored = self.storage.save_stream(io.BytesIO(payload), key)
        self.assertEqual(stored, len(payload))
        self.assertEqual(self.storage.size(key), len(payload))
        self.assertTrue(self.storage.exists(key))
        self.assertEqual(self.storage.usage_bytes(), len(payload))

        # Whole file, then ranges that cross chunk boundaries.
        self.assertEqual(b"".join(self.storage.open_range(key, 0, len(payload) - 1)), payload)
        for start, end in [
            (0, 3),
            (1024 * 1024 - 2, 1024 * 1024 + 2),
            (2 * 1024 * 1024 - 1, len(payload) - 1),
        ]:
            self.assertEqual(
                b"".join(self.storage.open_range(key, start, end)),
                payload[start : end + 1],
            )

        # Content-addressed save is idempotent (same key, same bytes).
        self.assertEqual(self.storage.save_stream(io.BytesIO(payload[:10]), key), len(payload))

        self.storage.delete(key)
        self.assertIsNone(self.storage.size(key))
        self.assertEqual(self.storage.usage_bytes(), 0)

    def test_sync_and_public_download_use_db_storage(self):
        payload = make_pdf(1024 * 1024 + 999)
        meta = {"rel_path": "Mathematics/Cours/Limites/cours.pdf", "sha256": __import__("hashlib").sha256(payload).hexdigest(), "mtime": 1.0}
        created = self.client.post(
            "/api/sync/publish",
            data={"meta": json.dumps(meta), "file": (io.BytesIO(payload), "cours.pdf")},
            headers=self.auth,
            content_type="multipart/form-data",
        )
        self.assertEqual(created.status_code, 200, created.get_data(as_text=True))
        doc_id = created.get_json()["id"]

        full = self.client.get(f"/api/doc/{doc_id}/file")
        self.assertEqual(full.status_code, 200)
        self.assertEqual(full.data, payload)

        ranged = self.client.get(
            f"/api/doc/{doc_id}/file", headers={"Range": "bytes=1000000-1000099"}
        )
        self.assertEqual(ranged.status_code, 206)
        self.assertEqual(ranged.data, payload[1000000:1000100])

        cached = self.client.get(
            f"/api/doc/{doc_id}/file", headers={"If-None-Match": full.headers["ETag"]}
        )
        self.assertEqual(cached.status_code, 304)


if __name__ == "__main__":
    unittest.main()
