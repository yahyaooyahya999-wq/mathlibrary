"""Server-side maintenance & setup commands.

Usage:
    py -3 -m cloud.manage init-env --domain library.example.com
    py -3 -m cloud.manage hash-password
    py -3 -m cloud.manage token
    py -3 -m cloud.manage check
    py -3 -m cloud.manage stats
    py -3 -m cloud.manage prune-orphans
"""
from __future__ import annotations

import argparse
import getpass
import os
import secrets
import string
import sys
from pathlib import Path

from werkzeug.security import generate_password_hash

from .settings import BASE_DIR, Settings, get_settings


def _random_password(length: int = 20) -> str:
    alphabet = string.ascii_letters + string.digits + "-_.!@#%"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _write_env(path: Path, values: dict[str, str], force: bool) -> None:
    if path.exists() and not force:
        raise SystemExit(f"{path} existe déjà (utilisez --force pour l'écraser).")
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# MathLibrary - configuration serveur (NE PAS COMMITTER)",
        "# Généré automatiquement. Conservez une copie en lieu sûr.",
        "",
    ]
    for key, value in values.items():
        if key.startswith("#"):
            lines.append(value)
        else:
            # Docker Compose performs "$" interpolation inside .env files.
            # Doubling the character keeps hashes/tokens byte-for-byte intact.
            lines.append(f"{key}={value.replace('$', '$$')}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def cmd_init_env(args) -> int:
    env_path = Path(args.output) if args.output else BASE_DIR / "deploy" / ".env"
    domain = (args.domain or "").strip().rstrip("/")
    public_url = args.public_url or (f"https://{domain}" if domain else "http://127.0.0.1:9000")

    password = args.admin_password
    if not password:
        if args.non_interactive:
            password = _random_password(24)
        else:
            password = getpass.getpass("Mot de passe administrateur (laisser vide = générer) : ")
            if not password:
                password = _random_password(24)
    if len(password) < 10:
        raise SystemExit("Le mot de passe administrateur doit contenir au moins 10 caractères.")

    values = {
        "ENV": "production" if public_url.startswith("https://") else "development",
        "PUBLIC_URL": public_url,
        "DOMAIN": domain,
        "ACME_EMAIL": args.email or "",
        "SECRET_KEY": secrets.token_urlsafe(48),
        "SYNC_TOKEN": secrets.token_urlsafe(48),
        "ADMIN_PASSWORD_HASH": generate_password_hash(password, method="scrypt"),
        "DATABASE_URL": args.database_url or "sqlite:////data/cloud.db",
        "POSTGRES_PASSWORD": secrets.token_urlsafe(32),
        "STORAGE_BACKEND": "local",
        "STORAGE_DIR": "/data/pdfs",
        "SESSION_COOKIE_SECURE": "1" if public_url.startswith("https://") else "0",
        "BEHIND_PROXY": "1",
        "MAX_UPLOAD_MB": "60",
        "SESSION_HOURS": "12",
        "LOG_RETENTION": "5000",
        "TRUSTED_HOSTS": domain,
        "CONTACT_EMAIL": args.email or "",
        "": "",
        "# Stockage S3 optionnel (Cloudflare R2, Backblaze B2, MinIO...)": "",
        "# STORAGE_BACKEND=s3": "",
        "# S3_BUCKET=": "",
        "# S3_ENDPOINT=": "",
        "# S3_REGION=auto": "",
        "# S3_ACCESS_KEY_ID=": "",
        "# S3_SECRET_ACCESS_KEY=": "",
        "# S3_PREFIX=mathlibrary": "",
    }
    values = {k: v for k, v in values.items() if k}
    _write_env(env_path, values, args.force)

    print(f"Configuration écrite dans : {env_path}")
    print()
    print("=== IDENTIFIANTS À CONSERVER ===")
    print(f"URL publique       : {public_url}")
    print(f"Administration     : {public_url}/#/admin")
    print(f"Mot de passe admin : {password}")
    print(f"SYNC_TOKEN         : {values['SYNC_TOKEN']}")
    print()
    print("Placez le SYNC_TOKEN dans sync/sync_config.json sur le PC Windows.")
    print("Ne partagez jamais ce fichier ni deploy/.env.")
    return 0


def cmd_hash_password(args) -> int:
    password = args.password or getpass.getpass("Nouveau mot de passe administrateur : ")
    if len(password) < 10:
        raise SystemExit("10 caractères minimum.")
    if not args.password:
        confirm = getpass.getpass("Confirmez : ")
        if confirm != password:
            raise SystemExit("Les deux saisies diffèrent.")
    print(generate_password_hash(password, method="scrypt"))
    print()
    print("Si vous collez cette empreinte dans un fichier .env lu par Docker Compose,")
    print("remplacez chaque $ par $$ (sinon le hash serait corrompu).")
    print("Pour init-env, aucune action manuelle : le fichier est déjà protégé.")
    return 0


def cmd_token(_args) -> int:
    print(secrets.token_urlsafe(48))
    return 0


def cmd_check(_args) -> int:
    settings = get_settings()
    problems = settings.validate()
    print(f"ENV                : {settings.env}")
    print(f"PUBLIC_URL         : {settings.public_url}")
    print(f"DATABASE_URL       : {settings.database_url.split('@')[-1]}")
    print(f"STORAGE_BACKEND    : {settings.storage_backend}")
    if settings.storage_backend == "local":
        print(f"STORAGE_DIR        : {settings.storage_dir}")
    print(f"Trusted hosts      : {', '.join(settings.trusted_hosts) or '(tous)'}")
    if problems:
        print("\nProblèmes de configuration :")
        for problem in problems:
            print(f" - {problem}")
        return 1
    print("\nConfiguration valide.")
    return 0


def cmd_stats(_args) -> int:
    from sqlalchemy import func, select

    from .db import Document, init_engine, session_scope
    from .storage import build_storage

    settings = get_settings()
    init_engine(settings.database_url)
    with session_scope() as session:
        total = session.scalar(select(func.count(Document.id))) or 0
        rows = session.execute(
            select(Document.subject, func.count(Document.id)).group_by(Document.subject)
        ).all()
    storage = build_storage(settings)
    print(f"Documents : {total}")
    for subject, count in rows:
        print(f"  {subject:24s} {count}")
    try:
        print(f"Stockage  : {storage.usage_bytes() / (1024 * 1024):.1f} Mo")
    except Exception as exc:
        print(f"Stockage  : indisponible ({exc})")
    return 0


def cmd_prune_orphans(args) -> int:
    from sqlalchemy import select

    from .db import Document, init_engine, session_scope
    from .storage import build_storage

    settings = get_settings()
    init_engine(settings.database_url)
    with session_scope() as session:
        used = {key for (key,) in session.execute(select(Document.storage_key)).all() if key}
    storage = build_storage(settings)
    removed = 0
    if settings.storage_backend == "local":
        root = settings.storage_dir / "pdfs"
        for path in root.glob("*.pdf"):
            key = f"pdfs/{path.name}"
            if key not in used:
                if not args.dry_run:
                    path.unlink(missing_ok=True)
                removed += 1
        print(f"{'À supprimer' if args.dry_run else 'Supprimés'} : {removed} objet(s).")
    else:
        print("Le nettoyage S3 doit être fait via la console du fournisseur (cycle de vie).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="py -3 -m cloud.manage")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init-env", help="Générer deploy/.env avec secrets")
    init.add_argument("--domain", help="Nom de domaine (ex. library.example.com)")
    init.add_argument("--public-url", help="URL publique complète")
    init.add_argument("--output", help="Chemin du fichier .env")
    init.add_argument("--admin-password", help="Mot de passe admin (sinon demandé/généré)")
    init.add_argument("--database-url", help="DATABASE_URL (PostgreSQL ou SQLite)")
    init.add_argument("--email", help="Adresse de contact affichée")
    init.add_argument("--force", action="store_true")
    init.add_argument("--non-interactive", action="store_true")
    init.set_defaults(func=cmd_init_env)

    hashed = sub.add_parser("hash-password", help="Générer ADMIN_PASSWORD_HASH")
    hashed.add_argument("--password")
    hashed.set_defaults(func=cmd_hash_password)

    token = sub.add_parser("token", help="Générer un SYNC_TOKEN")
    token.set_defaults(func=cmd_token)

    check = sub.add_parser("check", help="Vérifier la configuration")
    check.set_defaults(func=cmd_check)

    stats = sub.add_parser("stats", help="Statistiques de la base")
    stats.set_defaults(func=cmd_stats)

    prune = sub.add_parser("prune-orphans", help="Supprimer les PDF stockés non référencés")
    prune.add_argument("--dry-run", action="store_true")
    prune.set_defaults(func=cmd_prune_orphans)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except SystemExit:
        raise
    except Exception as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
