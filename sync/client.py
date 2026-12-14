"""HTTP client for the MathLibrary synchronisation API.

Only the ``SYNC_TOKEN`` is used here: it can publish and delete documents but
cannot log in to the administration panel. All calls are retried on network
errors and 5xx/429 responses; validation errors (4xx) are reported immediately.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

import requests


class SyncError(RuntimeError):
    def __init__(self, message: str, status: int = 0, retriable: bool = False):
        super().__init__(message)
        self.status = status
        self.retriable = retriable


class SyncClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        timeout: tuple[float, float] = (15.0, 60.0),
        upload_timeout: tuple[float, float] = (15.0, 600.0),
        max_retries: int = 4,
        session: Optional[requests.Session] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout
        self.upload_timeout = upload_timeout
        self.max_retries = max(0, max_retries)
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "User-Agent": "MathLibrary-Sync/1.0",
            }
        )

    # ------------------------------------------------------------------
    # Low-level request with retry/backoff
    # ------------------------------------------------------------------
    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body=None,
        params=None,
        data=None,
        files=None,
        timeout=None,
        expected=(200,),
    ):
        url = f"{self.base_url}{path}"
        last_error: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                response = self.session.request(
                    method,
                    url,
                    json=json_body,
                    params=params,
                    data=data,
                    files=files,
                    timeout=timeout or self.timeout,
                )
            except requests.RequestException as exc:
                last_error = SyncError(f"Réseau indisponible : {exc}", retriable=True)
                if attempt < self.max_retries:
                    time.sleep(min(30.0, 2.0 * (2 ** attempt)))
                    continue
                raise last_error from exc

            if response.status_code in expected:
                if not response.content:
                    return {}
                try:
                    return response.json()
                except ValueError:
                    return {}

            message = self._error_message(response)
            retriable = response.status_code >= 500 or response.status_code == 429
            if retriable and attempt < self.max_retries:
                retry_after = response.headers.get("Retry-After")
                delay = min(30.0, 2.0 * (2 ** attempt))
                try:
                    if retry_after:
                        delay = max(delay, float(retry_after))
                except ValueError:
                    pass
                time.sleep(min(delay, 60.0))
                continue
            raise SyncError(message, status=response.status_code, retriable=retriable)

        raise last_error or SyncError("Échec de la requête.")

    @staticmethod
    def _error_message(response) -> str:
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if isinstance(payload, dict) and payload.get("error"):
            return str(payload["error"])
        text = (response.text or "").strip()
        if text and len(text) < 300:
            return f"HTTP {response.status_code} : {text}"
        return f"Erreur HTTP {response.status_code}"

    # ------------------------------------------------------------------
    # API
    # ------------------------------------------------------------------
    def health(self) -> dict:
        return self._request("GET", "/api/sync/health")

    def manifest(self) -> dict:
        return self._request("GET", "/api/sync/manifest")

    def status(self) -> dict:
        return self._request("GET", "/api/sync/status")

    def publish(
        self,
        path: Path,
        *,
        rel_path: str,
        sha256: str,
        mtime: float,
        move_from: Optional[str] = None,
    ) -> dict:
        meta = {
            "rel_path": rel_path,
            "sha256": sha256,
            "mtime": float(mtime),
        }
        if move_from:
            meta["move_from"] = move_from

        def send():
            with open(path, "rb") as handle:
                return self._request(
                    "POST",
                    "/api/sync/publish",
                    data={"meta": json.dumps(meta, ensure_ascii=False)},
                    files={"file": (path.name, handle, "application/pdf")},
                    timeout=self.upload_timeout,
                    expected=(200,),
                )

        return send()

    def publish_docx(
        self,
        path: Path,
        *,
        rel_path: str,
        sha256: str,
        mtime: float,
        move_from: Optional[str] = None,
    ) -> dict:
        """Send a Word master; the server converts and publishes the PDF."""
        meta = {
            "rel_path": rel_path,
            "sha256": sha256,
            "mtime": float(mtime),
        }
        if move_from:
            meta["move_from"] = move_from

        with open(path, "rb") as handle:
            return self._request(
                "POST",
                "/api/sync/docx",
                data={"meta": json.dumps(meta, ensure_ascii=False)},
                files={
                    "file": (
                        path.name,
                        handle,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
                timeout=self.upload_timeout,
                expected=(200,),
            )

    def delete(self, *, rel_paths=(), shas=()) -> dict:
        body = {"rel_paths": list(rel_paths), "sha256": list(shas)}
        return self._request("POST", "/api/sync/delete", json_body=body, expected=(200,))

    def push_status(self, payload: dict) -> dict:
        return self._request("POST", "/api/sync/agent-status", json_body=payload, expected=(200,))
