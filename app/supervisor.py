"""Keep MathLibrary running permanently.

Runs the local server in a supervised loop:
- if the server is already healthy, it just waits;
- if the server stops (crash, reboot mid-way, etc.), it restarts it automatically;
- it never opens a browser window.

Use it via MathLibrary-Background.vbs (hidden) or Install-AutoStart.bat.
"""
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import BASE_URL, PORT, APP_NAME

HEALTH_URL = f"http://127.0.0.1:{PORT}/api/health"
CHECK_INTERVAL = 20  # seconds between checks when healthy
RESTART_DELAY = 5    # seconds before restarting after a stop


def server_is_healthy(timeout=2.0):
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def start_server():
    env = dict(os.environ)
    env["MATHLIBRARY_NO_BROWSER"] = "1"
    print(f"[supervisor] starting {APP_NAME}...", flush=True)
    try:
        proc = subprocess.Popen(
            [sys.executable, "-m", "app.main"],
            cwd=str(PROJECT_ROOT),
            env=env,
        )
        return proc
    except Exception as e:
        print(f"[supervisor] could not start server: {e}", flush=True)
        return None


def main():
    print(f"[supervisor] watching {APP_NAME} on port {PORT}", flush=True)
    while True:
        try:
            if server_is_healthy():
                time.sleep(CHECK_INTERVAL)
                continue
            proc = start_server()
            if proc is None:
                time.sleep(RESTART_DELAY)
                continue
            # Wait for this instance to end, then decide
            proc.wait()
        except KeyboardInterrupt:
            print("[supervisor] stopped", flush=True)
            return
        except Exception as e:
            print(f"[supervisor] error: {e}", flush=True)
            time.sleep(RESTART_DELAY)
            continue
        time.sleep(RESTART_DELAY)


if __name__ == "__main__":
    main()
