import os
import sys
import time
import signal
import socket
import webbrowser
import threading
from pathlib import Path

# Ensure project root on sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import HOST, PORT, LOCAL_HOST, BASE_URL, LIBRARY_ROOT, LOCK_PATH, APP_NAME
from app.db import init_db, log_event, set_setting
from app.library import ensure_library_structure, scan_and_sync
from app.network import get_lan_ipv4_addresses, get_hostname
from app.watcher import watcher
from app.server import run_server

NO_BROWSER = str(os.environ.get("MATHLIBRARY_NO_BROWSER", "")).strip().lower() in ("1", "true", "yes", "on")

_shutdown_event = threading.Event()
_server = None


def is_port_open(host, port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def pid_alive(pid):
    if pid <= 0:
        return False
    if os.name == 'nt':
        # On Windows, os.kill(pid, 0) is unreliable; use tasklist via ctypes-less approach
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid)
            if handle:
                kernel32.CloseHandle(handle)
                return True
            return False
        except Exception:
            return False
    else:
        try:
            os.kill(pid, 0)
            return True
        except Exception:
            return False


def open_in_browser(url):
    if NO_BROWSER:
        return
    try:
        webbrowser.open(url)
    except Exception:
        pass


def acquire_lock():
    """Prevent duplicate server+watcher processes. If an existing server is healthy, just exit."""
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    if LOCK_PATH.exists():
        try:
            content = LOCK_PATH.read_text(encoding='utf-8').strip()
            old_pid = int(content.splitlines()[0].strip())
        except Exception:
            old_pid = 0
        if old_pid and pid_alive(old_pid) and is_port_open(LOCAL_HOST, PORT):
            # Already running
            print(f"{APP_NAME} is already running at {BASE_URL}")
            open_in_browser(BASE_URL)
            sys.exit(0)
        # stale lock
        try:
            LOCK_PATH.unlink()
        except Exception:
            pass
    # If port is open but lock missing, assume another instance is running
    if is_port_open(LOCAL_HOST, PORT):
        print(f"{APP_NAME} port {PORT} is already in use at {BASE_URL}. Opening browser.")
        open_in_browser(BASE_URL)
        sys.exit(0)
    LOCK_PATH.write_text(str(os.getpid()), encoding='utf-8')


def release_lock():
    try:
        if LOCK_PATH.exists():
            content = LOCK_PATH.read_text(encoding='utf-8').strip()
            if content.splitlines()[0].strip() == str(os.getpid()):
                LOCK_PATH.unlink()
    except Exception:
        pass


def handle_shutdown(signum=None, frame=None):
    _shutdown_event.set()
    global _server
    try:
        watcher.stop()
    except Exception:
        pass
    try:
        if _server:
            threading.Thread(target=_server.shutdown, daemon=True).start()
    except Exception:
        pass


def main():
    global _server
    acquire_lock()
    try:
        ensure_library_structure()
        init_db()
        set_setting('app_started_at', time.strftime('%Y-%m-%d %H:%M:%S'))
        log_event('info', f'{APP_NAME} starting')

        # Initial scan before serving so UI has data
        summary = scan_and_sync()
        print(f"Initial scan: +{summary['added']} ~{summary['updated']} ={summary['unchanged']} -{summary['pruned']} unclassified={len(summary['unclassified'])}")

        # Start watcher
        watcher.start()

        # Start server
        _server = run_server()

        # Signal handlers for clean shutdown
        signal.signal(signal.SIGINT, handle_shutdown)
        if hasattr(signal, 'SIGTERM'):
            signal.signal(signal.SIGTERM, handle_shutdown)

        # Open browser after slight delay (skipped in background/service mode)
        def open_browser():
            time.sleep(0.8)
            open_in_browser(BASE_URL)
        threading.Thread(target=open_browser, daemon=True).start()

        print(f"Local:  {BASE_URL}")
        ips = get_lan_ipv4_addresses()
        if ips:
            for ip in ips:
                print(f"Réseau: http://{ip}:{PORT}  (iPad / téléphone sur le même Wi-Fi)")
        else:
            print("Réseau: aucune adresse LAN détectée (vérifiez la connexion Wi-Fi).")
        print(f"Nom du PC: {get_hostname()}")
        print("Press Ctrl+C to stop.")
        try:
            _server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            handle_shutdown()
            try:
                _server.server_close()
            except Exception:
                pass
            log_event('info', f'{APP_NAME} stopped')
            print("Stopped.")
    finally:
        release_lock()


if __name__ == '__main__':
    main()
