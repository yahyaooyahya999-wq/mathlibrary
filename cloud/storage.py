"""PDF object storage for the public site.

Two backends are supported:
- ``local``: files on the server disk (Docker volume) - simplest, fully offline
  from third-party services.
- ``s3``: any S3-compatible object storage (Cloudflare R2, Backblaze B2,
  MinIO, AWS S3). The bucket stays private: PDFs are always streamed through
  the web app, never linked directly.
"""
from __future__ import annotations

import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import BinaryIO, Iterator

_KEY_RE = re.compile(r"^(?:pdfs/[a-f0-9]{64}\.pdf|docx/[a-f0-9]{64}\.docx)$")
CHUNK = 64 * 1024


class StorageError(RuntimeError):
    pass


def safe_key(key: str) -> str:
    if not key or not _KEY_RE.match(key):
        raise StorageError("Invalid storage key")
    return key


class LocalStorage:
    backend = "local"

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        key = safe_key(key)
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise StorageError("Invalid storage path")
        return path

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def size(self, key: str):
        path = self._path(key)
        try:
            return path.stat().st_size
        except OSError:
            return None

    def save_stream(self, fileobj: BinaryIO, key: str) -> int:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".upload-", dir=str(path.parent))
        total = 0
        try:
            with os.fdopen(fd, "wb") as tmp:
                while True:
                    chunk = fileobj.read(CHUNK)
                    if not chunk:
                        break
                    tmp.write(chunk)
                    total += len(chunk)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp_name, path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return total

    def open_range(self, key: str, start: int, end: int) -> Iterator[bytes]:
        path = self._path(key)
        if not path.is_file():
            raise StorageError("Object not found")

        def iterator():
            with open(path, "rb") as f:
                f.seek(start)
                remaining = end - start + 1
                while remaining > 0:
                    data = f.read(min(CHUNK, remaining))
                    if not data:
                        break
                    remaining -= len(data)
                    yield data

        return iterator()

    def delete(self, key: str) -> None:
        try:
            self._path(key).unlink()
        except FileNotFoundError:
            pass

    def usage_bytes(self) -> int:
        total = 0
        for path in (self.root / "pdfs").glob("*.pdf"):
            try:
                total += path.stat().st_size
            except OSError:
                pass
        return total


class S3Storage:
    backend = "s3"
    chunk_size = CHUNK

    def __init__(self, settings):
        try:
            import boto3
            from botocore.config import Config
        except ImportError as exc:  # pragma: no cover - depends on deployment
            raise StorageError(
                "boto3 is required for S3 storage (pip install boto3)."
            ) from exc

        self.bucket = settings.s3_bucket
        self.prefix = settings.s3_prefix.strip("/")
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint or None,
            region_name=settings.s3_region or None,
            aws_access_key_id=settings.s3_access_key or None,
            aws_secret_access_key=settings.s3_secret_key or None,
            config=Config(
                signature_version="s3v4",
                retries={"max_attempts": 5, "mode": "standard"},
                s3={"addressing_style": "auto"},
            ),
        )

    def _key(self, key: str) -> str:
        key = safe_key(key)
        return f"{self.prefix}/{key}" if self.prefix else key

    def exists(self, key: str) -> bool:
        return self.size(key) is not None

    def size(self, key: str):
        from botocore.exceptions import ClientError

        try:
            head = self.client.head_object(Bucket=self.bucket, Key=self._key(key))
            return int(head["ContentLength"])
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            if code in ("404", "NoSuchKey", "NotFound"):
                return None
            raise

    def save_stream(self, fileobj: BinaryIO, key: str) -> int:
        # Content-addressed key: if it is already there, the bytes are identical.
        existing = self.size(key)
        if existing is not None:
            return existing
        position = fileobj.tell() if hasattr(fileobj, "tell") else 0
        content_type = (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            if key.startswith("docx/") else "application/pdf"
        )
        self.client.upload_fileobj(
            fileobj,
            self.bucket,
            self._key(key),
            ExtraArgs={"ContentType": content_type},
        )
        fileobj.seek(position)
        return int(self.size(key) or 0)

    def open_range(self, key: str, start: int, end: int) -> Iterator[bytes]:
        response = self.client.get_object(
            Bucket=self.bucket,
            Key=self._key(key),
            Range=f"bytes={start}-{end}",
        )
        body = response["Body"]

        def iterator():
            try:
                for chunk in body.iter_chunks(self.chunk_size):
                    if chunk:
                        yield chunk
            finally:
                body.close()

        return iterator()

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=self._key(key))

    def usage_bytes(self) -> int:
        total = 0
        paginator = self.client.get_paginator("list_objects_v2")
        prefix = f"{self.prefix}/" if self.prefix else ""
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            for item in page.get("Contents", []):
                total += int(item.get("Size", 0))
        return total


class DbStorage:
    """PDF bytes stored in the SQL database (chunked rows).

    Useful on free hosting without a persistent disk and without a third-party
    object-storage account: the only external service is the database. Reads
    are chunk-based, so HTTP Range requests only touch the needed 1 MiB rows.
    """

    backend = "db"
    CHUNK = 1024 * 1024

    def __init__(self, _settings=None):
        from . import db as dbmod

        self._db = dbmod

    def _session(self):
        if self._db.SessionLocal is None:
            raise StorageError("Database is not initialised")
        return self._db.SessionLocal()

    def exists(self, key: str) -> bool:
        return self.size(key) is not None

    def size(self, key: str):
        from sqlalchemy import select

        key = safe_key(key)
        session = self._session()
        try:
            row = session.get(self._db.PdfObject, key)
            return int(row.size) if row else None
        finally:
            session.close()

    def save_stream(self, fileobj: BinaryIO, key: str) -> int:
        from sqlalchemy import delete

        key = safe_key(key)
        existing = self.size(key)
        if existing is not None:
            return existing

        session = self._session()
        total = 0
        idx = 0
        try:
            # A failed upload leaves no half object: the metadata row is only
            # written once every chunk is stored (same transaction).
            while True:
                chunk = fileobj.read(self.CHUNK)
                if not chunk:
                    break
                session.add(self._db.PdfChunk(key=key, idx=idx, data=chunk))
                total += len(chunk)
                idx += 1
                session.flush()
            session.add(self._db.PdfObject(key=key, size=total))
            session.commit()
        except Exception:
            session.rollback()
            session.execute(delete(self._db.PdfChunk).where(self._db.PdfChunk.key == key))
            session.commit()
            raise
        finally:
            session.close()
        return total

    def open_range(self, key: str, start: int, end: int) -> Iterator[bytes]:
        key = safe_key(key)
        chunk = self.CHUNK

        def iterator():
            from sqlalchemy import select

            first = start // chunk
            last = end // chunk
            session = self._session()
            try:
                for idx in range(first, last + 1):
                    row = session.execute(
                        select(self._db.PdfChunk.data).where(
                            self._db.PdfChunk.key == key, self._db.PdfChunk.idx == idx
                        )
                    ).scalar()
                    if row is None:
                        break
                    data = bytes(row)
                    base = idx * chunk
                    lo = max(start - base, 0)
                    hi = min(end - base + 1, len(data))
                    if hi > lo:
                        yield data[lo:hi]
            finally:
                session.close()

        return iterator()

    def delete(self, key: str) -> None:
        from sqlalchemy import delete

        key = safe_key(key)
        session = self._session()
        try:
            session.execute(delete(self._db.PdfChunk).where(self._db.PdfChunk.key == key))
            session.execute(delete(self._db.PdfObject).where(self._db.PdfObject.key == key))
            session.commit()
        finally:
            session.close()

    def usage_bytes(self) -> int:
        from sqlalchemy import func, select

        session = self._session()
        try:
            total = session.execute(select(func.coalesce(func.sum(self._db.PdfObject.size), 0))).scalar()
            return int(total or 0)
        finally:
            session.close()


def build_storage(settings):
    if settings.storage_backend == "s3":
        return S3Storage(settings)
    if settings.storage_backend == "db":
        return DbStorage(settings)
    return LocalStorage(settings.storage_dir)


def copy_stream_to_path(fileobj: BinaryIO, path: Path) -> int:
    """Utility used by tests/backups."""
    path.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    with open(path, "wb") as out:
        while True:
            chunk = fileobj.read(CHUNK)
            if not chunk:
                break
            out.write(chunk)
            total += len(chunk)
    return total


def free_space(path: Path) -> int:
    try:
        return shutil.disk_usage(str(path)).free
    except OSError:
        return 0
