"""Walk the local MathLibrary folders and compute content fingerprints.

Only PDF files following ``Matière / Catégorie / Chapitre / fichier.pdf``
are eligible for publication. Word files (.doc/.docx) are ignored and never
published. Anything else is reported as "non classé" and never uploaded. Hashing is
cached by (size, mtime) so repeated scans are cheap.
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from shared.curriculum import parse_rel_path

CHUNK = 256 * 1024
IGNORED_NAMES = {"thumbs.db", "desktop.ini", ".ds_store"}
TEMP_PREFIXES = ("~$", ".", "~")


@dataclass
class LocalFile:
    rel_path: str
    path: Path
    size: int
    mtime: float
    sha256: str
    subject: str = ""
    category: str = ""
    chapter: str = ""
    filename: str = ""
    source_rel_path: str = ""
    is_docx: bool = False


@dataclass
class ScanResult:
    files: dict[str, LocalFile] = field(default_factory=dict)
    present: set[str] = field(default_factory=set)
    unclassified: list[str] = field(default_factory=list)
    oversized: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(CHUNK)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


class Scanner:
    def __init__(self, root: Path, state, max_file_mb: int = 60):
        self.root = Path(root)
        self.state = state
        self.max_bytes = max(1, int(max_file_mb)) * 1024 * 1024

    def _iter_files(self):
        if not self.root.is_dir():
            return
        for dirpath, dirnames, filenames in os.walk(self.root):
            # Never follow junctions/symlinks, skip hidden work folders.
            dirnames[:] = sorted(
                d for d in dirnames
                if not d.startswith(".") and not os.path.islink(os.path.join(dirpath, d))
            )
            for name in sorted(filenames):
                lower = name.lower()
                # Only PDFs are published to the site. Word files are ignored.
                if not lower.endswith(".pdf"):
                    continue
                if lower in IGNORED_NAMES or name.startswith(TEMP_PREFIXES):
                    continue
                full = Path(dirpath) / name
                try:
                    if full.is_symlink() or not full.is_file():
                        continue
                except OSError:
                    continue
                yield full

    def scan(self, compute_hashes: bool = True) -> ScanResult:
        result = ScanResult()
        if not self.root.is_dir():
            result.errors.append(f"Dossier introuvable : {self.root}")
            return result

        seen: set[str] = set()
        candidates = list(self._iter_files())

        for full in candidates:
            try:
                rel_path = full.relative_to(self.root).as_posix()
            except ValueError:
                continue
            seen.add(rel_path)
            result.present.add(rel_path)

            location = parse_rel_path(rel_path)
            if not location:
                result.unclassified.append(rel_path)
                continue

            try:
                stat = full.stat()
            except OSError as exc:
                result.errors.append(f"{rel_path} : {exc}")
                continue

            if stat.st_size > self.max_bytes:
                result.oversized.append(rel_path)
                continue
            if stat.st_size <= 0:
                result.errors.append(f"{rel_path} : fichier vide")
                continue
            if not compute_hashes:
                continue

            cached = self.state.get_cached_sha(rel_path, stat.st_size, stat.st_mtime)
            if cached:
                sha = cached
            else:
                try:
                    sha = sha256_file(full)
                    # File changed while hashing: retry on the next scan.
                    after = full.stat()
                    if after.st_size != stat.st_size or abs(after.st_mtime - stat.st_mtime) > 0.000001:
                        result.errors.append(f"{rel_path} : modifié pendant la lecture, reporté")
                        continue
                    self.state.set_file(rel_path, stat.st_size, stat.st_mtime, sha)
                except OSError as exc:
                    result.errors.append(f"{rel_path} : {exc}")
                    continue

            result.files[rel_path] = LocalFile(
                rel_path=rel_path,
                path=full,
                size=stat.st_size,
                mtime=stat.st_mtime,
                sha256=sha,
                subject=location["subject"],
                category=location["category"],
                chapter=location["chapter"],
                filename=location["filename"],
                source_rel_path=rel_path,
                is_docx=False,
            )

        # Forget cache entries for files that no longer exist.
        for rel_path in self.state.all_files():
            if rel_path not in seen:
                self.state.remove_file(rel_path)

        return result
