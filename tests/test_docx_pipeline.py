"""DOCX is the master source: upload -> background conversion -> public PDF."""
from __future__ import annotations

import hashlib
import io
import tempfile
import time
import unittest
from pathlib import Path

from docx import Document
from werkzeug.security import generate_password_hash

from cloud.app import create_app
from cloud.settings import Settings


PASSWORD = "docx-test-password"


def make_docx(text: str, title: str = "Cours") -> bytes:
    doc = Document()
    doc.add_heading(title, 0)
    doc.add_paragraph(text)
    table = doc.add_table(rows=2, cols=2)
    for idx, value in enumerate(["A", "B", "C", "D"]):
        table.cell(idx // 2, idx % 2).text = value
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def make_settings(tmp: Path) -> Settings:
    settings = Settings()
    settings.env = "test"
    settings.public_url = "http://localhost"
    settings.secret_key = "x" * 64
    settings.admin_password_hash = generate_password_hash(PASSWORD, method="scrypt")
    settings.admin_password = ""
    settings.sync_token = "t" * 48
    settings.database_url = f"sqlite:///{(tmp / 'docx.db').as_posix()}"
    settings.storage_backend = "local"
    settings.storage_dir = tmp / "storage"
    settings.cookie_secure = False
    settings.behind_proxy = False
    settings.trusted_hosts = []
    settings.max_upload_mb = 5
    settings.session_hours = 1
    settings.log_retention = 100
    return settings


class DocxPipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ml-docx-"))
        self.settings = make_settings(self.tmp)
        self.app = create_app(self.settings)
        self.client = self.app.test_client()
        self.assertEqual(
            self.client.post("/api/admin/login", json={"password": PASSWORD}).status_code,
            200,
        )

    def _upload(self, body: bytes, **fields):
        data = {"file": (io.BytesIO(body), fields.pop("upload_name", "cours.docx"))}
        data.update(fields)
        return self.client.post(
            "/api/admin/docx/upload",
            data=data,
            content_type="multipart/form-data",
        )

    def _wait_job(self, job_id: str) -> dict:
        deadline = time.time() + 15
        while time.time() < deadline:
            response = self.client.get(f"/api/admin/docx/job/{job_id}")
            self.assertEqual(response.status_code, 200)
            job = response.get_json()["item"]
            if job["state"] in ("done", "error"):
                return job
            time.sleep(0.05)
        self.fail(f"Conversion job {job_id} did not finish")

    def test_upload_converts_publishes_and_replaces_same_lesson(self):
        first = self._upload(
            make_docx("Première version", "Polynômes"),
            subject="Mathematics",
            category="Cours",
            chapter="Polynômes",
            title="Cours de polynômes",
        )
        self.assertEqual(first.status_code, 200, first.get_data(as_text=True))
        job = self._wait_job(first.get_json()["job_id"])
        self.assertEqual(job["state"], "done", job)
        doc_id = job["doc_id"]

        detail = self.client.get(f"/api/doc/{doc_id}").get_json()["item"]
        self.assertEqual(detail["filename"], "cours.pdf")
        self.assertEqual(detail["rel_path"], "Mathematics/Cours/Polynômes/cours.pdf")
        self.assertEqual(detail["title"], "Cours de polynômes")

        pdf = self.client.get(f"/api/doc/{doc_id}/file")
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.data.startswith(b"%PDF-"))
        self.assertEqual(pdf.headers["ETag"], f'"{detail["sha256"]}"')
        self.assertIn("no-cache", pdf.headers["Cache-Control"])
        self.assertIn("Last-Modified", pdf.headers)
        self.assertEqual(
            self.client.get(f"/api/doc/{doc_id}/file", headers={"If-None-Match": pdf.headers["ETag"]}).status_code,
            304,
        )

        master = self.client.get(f"/api/admin/doc/{doc_id}/docx")
        self.assertEqual(master.status_code, 200)
        self.assertTrue(master.data.startswith(b"PK"))

        jobs = self.client.get("/api/admin/docx/jobs").get_json()["items"]
        self.assertEqual(jobs[0]["state"], "done")

        # Replacing keeps the id and the public link, but publishes new bytes.
        second = self._upload(
            make_docx("Deuxième version", "Polynômes v2"),
            doc_id=str(doc_id),
        )
        self.assertEqual(second.status_code, 200, second.get_data(as_text=True))
        job2 = self._wait_job(second.get_json()["job_id"])
        self.assertEqual(job2["state"], "done", job2)
        self.assertEqual(job2["doc_id"], doc_id)

        detail2 = self.client.get(f"/api/doc/{doc_id}").get_json()["item"]
        self.assertNotEqual(detail2["sha256"], detail["sha256"])
        pdf2 = self.client.get(f"/api/doc/{doc_id}/file")
        self.assertTrue(pdf2.data.startswith(b"%PDF-"))
        self.assertNotEqual(pdf2.headers["ETag"], pdf.headers["ETag"])
        self.assertEqual(
            self.client.get("/api/documents").get_json()["items"][0]["id"], doc_id
        )

    def test_failed_conversion_keeps_previous_pdf_and_reports_error(self):
        first = self._upload(
            make_docx("Version publiée"),
            subject="SVT",
            category="Cours",
            chapter="Cellule",
            title="La cellule",
        )
        job = self._wait_job(first.get_json()["job_id"])
        self.assertEqual(job["state"], "done", job)
        doc_id = job["doc_id"]
        before = self.client.get(f"/api/doc/{doc_id}/file").data

        broken = self._upload(b"PK" + b"\x00\x01 not a real docx", doc_id=str(doc_id))
        self.assertEqual(broken.status_code, 200)
        failed = self._wait_job(broken.get_json()["job_id"])
        self.assertEqual(failed["state"], "error")
        self.assertTrue(failed["error"])

        self.assertEqual(self.client.get(f"/api/doc/{doc_id}/file").data, before)
        logs = self.client.get("/api/admin/logs").get_json()["items"]
        self.assertTrue(any("DOCX" in item["message"] for item in logs))

    def test_db_storage_backend(self):
        # Railway/Render use STORAGE_BACKEND=db: no persistent disk available.
        dbtmp = self.tmp / "dbrun"
        dbtmp.mkdir(parents=True, exist_ok=True)
        settings = make_settings(dbtmp)
        settings.storage_backend = "db"
        client = create_app(settings).test_client()
        self.assertEqual(
            client.post("/api/admin/login", json={"password": PASSWORD}).status_code, 200
        )
        response = client.post(
            "/api/admin/docx/upload",
            data={
                "file": (io.BytesIO(make_docx(" stockage base ")), "lecon.docx"),
                "subject": "Mathematics",
                "category": "Cours",
                "chapter": "Limites",
                "title": "Limites",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        deadline = time.time() + 15
        while time.time() < deadline:
            job = client.get(f"/api/admin/docx/job/{response.get_json()['job_id']}").get_json()["item"]
            if job["state"] in ("done", "error"):
                break
            time.sleep(0.05)
        self.assertEqual(job["state"], "done", job)
        pdf = client.get(f"/api/doc/{job['doc_id']}/file")
        self.assertTrue(pdf.data.startswith(b"%PDF-"))
        self.assertEqual(pdf.status_code, 200)
        master = client.get(f"/api/admin/doc/{job['doc_id']}/docx")
        self.assertTrue(master.data.startswith(b"PK"))

    def test_upload_validation(self):
        self.assertEqual(self.client.post("/api/admin/docx/upload").status_code, 400)
        bad_type = self._upload(b"%PDF-1.4 nope", subject="SVT", category="Cours", chapter="X")
        self.assertEqual(bad_type.status_code, 400)
        missing_meta = self._upload(make_docx("x"))
        self.assertEqual(missing_meta.status_code, 400)
        bad_subject = self._upload(
            make_docx("x"), subject="Inconnu", category="Cours", chapter="X"
        )
        self.assertEqual(bad_subject.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
