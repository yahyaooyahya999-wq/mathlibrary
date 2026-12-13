"""Command line for the MathLibrary sync agent.

Examples
--------
    py -3 -m sync.main init-config
    py -3 -m sync.main check
    py -3 -m sync.main once
    py -3 -m sync.main run
"""
from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import __version__
from .agent import SyncAgent
from .client import SyncClient, SyncError
from .config import CONFIG_TEMPLATE, DEFAULT_CONFIG_PATH, SyncConfig, load_config
from .instance import acquire, release


def setup_logging(config: SyncConfig, verbose: bool = False) -> logging.Logger:
    logger = logging.getLogger("mathlibrary.sync")
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
    try:
        config.log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            config.log_file, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(fmt)
        logger.addHandler(file_handler)
    except OSError as exc:
        print(f"[sync] journal indisponible : {exc}", file=sys.stderr)

    if sys.stderr is not None:
        stream = logging.StreamHandler()
        stream.setFormatter(fmt)
        logger.addHandler(stream)

    return logger


def _load_or_explain(path: str | None) -> SyncConfig:
    try:
        config = load_config(path)
    except SystemExit as exc:
        raise SystemExit(str(exc))
    problems = config.validate()
    if problems:
        details = "\n- ".join(problems)
        raise SystemExit(
            "Configuration invalide :\n- " + details
            + f"\n\nFichier attendu : {DEFAULT_CONFIG_PATH}\n"
            "Lancez : py -3 -m sync.main init-config"
        )
    return config


def cmd_init_config(args) -> int:
    target = Path(args.path) if args.path else DEFAULT_CONFIG_PATH
    if target.exists() and not args.force:
        print(f"Le fichier existe déjà : {target}")
        print("Utilisez --force pour le remplacer.")
        return 1
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(CONFIG_TEMPLATE, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Modèle créé : {target}")
    print("Renseignez api_base et token (fournis par le serveur), puis lancez :")
    print("  py -3 -m sync.main check")
    return 0


def cmd_check(args) -> int:
    config = _load_or_explain(args.config)
    client = SyncClient(config.api_base, config.token)
    print(f"Serveur : {config.api_base}")
    print(f"Dossier : {config.library_root}")
    if not config.library_root.is_dir():
        print("ERREUR : le dossier local n'existe pas.")
        return 2
    try:
        health = client.health()
    except SyncError as exc:
        print(f"ERREUR : {exc}")
        return 2
    print(f"Connexion OK ({health.get('service', 'sync')}).")
    try:
        manifest = client.manifest()
        print(f"Documents en ligne : {manifest.get('count', 0)}")
    except SyncError as exc:
        print(f"ERREUR manifeste : {exc}")
        return 2
    return 0


def cmd_once(args) -> int:
    config = _load_or_explain(args.config)
    log = setup_logging(config, args.verbose)
    agent = SyncAgent(config, log=log)
    try:
        summary = agent.run_once()
    finally:
        agent.close()
    if summary is None:
        print("Une synchronisation est déjà en cours.")
        return 0
    print(
        f"Terminé : +{summary.created} ~{summary.updated} ->{summary.moved} "
        f"-{summary.deleted} | erreurs {summary.failed} | en attente {summary.pending}"
    )
    for err in summary.errors[:10]:
        print(f"  ! {err}")
    return 0 if summary.failed == 0 else 1


def cmd_run(args) -> int:
    config = _load_or_explain(args.config)
    log = setup_logging(config, args.verbose)
    lock = acquire(Path(config.state_db).with_suffix(".lock"))
    if lock is None:
        print("L'agent de synchronisation tourne déjà.")
        return 0
    stop = threading.Event()

    def _stop(signum, _frame):
        log.info("Signal %s reçu, arrêt...", signum)
        stop.set()

    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            try:
                signal.signal(getattr(signal, name), _stop)
            except (ValueError, OSError):
                pass

    agent = SyncAgent(config, log=log)
    try:
        agent.run_forever(stop)
    finally:
        agent.close()
        release(lock)
    return 0


def cmd_status(args) -> int:
    config = _load_or_explain(args.config)
    status_path = Path(config.status_file)
    if not status_path.is_file():
        print("Aucun statut : l'agent n'a pas encore tourné.")
        return 1
    data = json.loads(status_path.read_text(encoding="utf-8"))
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="py -3 -m sync.main",
        description=f"Agent de synchronisation MathLibrary v{__version__}",
    )
    parser.add_argument("--config", help="Chemin du fichier de configuration JSON")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command")

    init = sub.add_parser("init-config", help="Créer le fichier sync_config.json")
    init.add_argument("path", nargs="?")
    init.add_argument("--force", action="store_true")
    init.set_defaults(func=cmd_init_config)

    check = sub.add_parser("check", help="Vérifier la connexion et le dossier")
    check.set_defaults(func=cmd_check)

    once = sub.add_parser("once", help="Synchroniser une seule fois")
    once.set_defaults(func=cmd_once)

    run = sub.add_parser("run", help="Surveiller et synchroniser en continu")
    run.set_defaults(func=cmd_run)

    status = sub.add_parser("status", help="Afficher le dernier statut")
    status.set_defaults(func=cmd_status)
    return parser


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        args.func = cmd_run
    try:
        return args.func(args)
    except SystemExit as exc:
        message = str(exc)
        if message:
            print(message, file=sys.stderr)
        code = exc.code
        return int(code) if isinstance(code, int) else 1


if __name__ == "__main__":
    raise SystemExit(main())
