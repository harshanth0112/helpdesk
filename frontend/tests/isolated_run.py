"""Run browser tests against production assets, the real API and a fresh QA database."""

import contextlib
import functools
import http.server
import io
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

FRONTEND = Path(__file__).resolve().parents[1]
ROOT = FRONTEND.parent
HOST = "127.0.0.1"


def open_port():
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


def api_server(port):
    # The parent starts this process in an empty temporary directory, away from .env.
    sys.path.insert(0, str(ROOT / "backend"))
    import uvicorn
    from app.main import app
    from app.core.security import get_password_hash
    from app.db.base import Base
    from app.db.session import engine, SessionLocal
    from app.models import Category, Ticket, User

    Base.metadata.create_all(engine)
    with SessionLocal.begin() as db:
        password_hash = get_password_hash(os.environ["QA_FIXTURE_PASSWORD"])
        users = {}
        for role in ("employee", "technician", "admin"):
            users[role] = User(email=f"{role}@example.com", first_name="QA",
                               last_name=role.title(), role=role, password_hash=password_hash,
                               approval_status="approved", is_active=True)
            db.add(users[role])
        category = Category(name="Network support", is_active=True)
        db.add(category)
        db.flush()
        for index in range(14):
            db.add(Ticket(ticket_number=f"QA-{index:04d}", title=f"VPN access request {index:02d}",
                          category_id=category.id, requester_id=users["employee"].id,
                          description="Unable to connect to the office VPN from a test laptop.",
                          priority="high" if index % 2 else "medium"))
    uvicorn.run(app, host=HOST, port=port, log_level="warning", access_log=False)


class SPAHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if not Path(self.translate_path(self.path)).is_file():
            self.path = "/index.html"
        super().do_GET()

    def log_message(self, *_):
        pass


def build_and_serve(source, destination, env, stack):
    subprocess.run(["node", str(FRONTEND / "node_modules/vite/bin/vite.js"), "build",
                    "--outDir", str(destination)], cwd=source, env=env, check=True)
    handler = functools.partial(SPAHandler, directory=str(destination))
    server = http.server.ThreadingHTTPServer((HOST, 0), handler)
    stack.callback(server.server_close)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    stack.callback(server.shutdown)
    return f"http://{HOST}:{server.server_port}"


def main():
    cache = FRONTEND / ".cache"
    cache.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as tmp, contextlib.ExitStack() as stack:
        work = Path(tmp)
        api_port = open_port()
        api_url = f"http://{HOST}:{api_port}"
        # Only OS/runtime variables pass to child processes. Real provider/mail credentials
        # and database settings never enter the test API.
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "USERPROFILE",
            "LOCALAPPDATA", "APPDATA", "PATHEXT", "PROGRAMFILES", "PROGRAMFILES(X86)",
            "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "PLAYWRIGHT_BROWSERS_PATH",
            "CHROME_PATH",
        }}
        env.update(QA_FIXTURE_PASSWORD=secrets.token_urlsafe(27), JWT_SECRET_KEY=secrets.token_urlsafe(48),
                   DATABASE_URL="sqlite:///qa.sqlite", DEBUG="false", ENVIRONMENT="test",
                   VITE_API_URL=api_url + "/api/v1", QA_API=api_url)
        env["PLAYWRIGHT_BROWSERS_PATH"] = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "0")
        env["QA_BASE_URL"] = build_and_serve(FRONTEND, work / "current", env, stack)
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        print(f"Tracked desktop reference: {revision}", flush=True)
        archive = subprocess.check_output(["git", "archive", "--format=zip", revision,
                                          "frontend/src", "frontend/public", "frontend/package.json",
                                          "frontend/vite.config.js", "frontend/index.html"], cwd=ROOT)
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            bundle.extractall(work / "reference")
        env["QA_REFERENCE_URL"] = build_and_serve(work / "reference/frontend", work / "baseline", env, stack)
        import json
        env["ALLOWED_ORIGINS"] = json.dumps([env["QA_BASE_URL"], env["QA_REFERENCE_URL"]])
        api = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--api", str(api_port)],
                               cwd=work, env=env)
        try:
            for _ in range(120):
                if api.poll() is not None:
                    raise RuntimeError("QA API exited before becoming ready")
                try:
                    with urllib.request.urlopen(api_url + "/health/db", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(.25)
            else:
                raise TimeoutError("QA API readiness timed out")
            return subprocess.run(["node", "node_modules/@playwright/test/cli.js", "test", *sys.argv[1:]],
                                  cwd=FRONTEND, env=env).returncode
        finally:
            api.terminate()
            api.wait(timeout=15)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--api"]:
        api_server(int(sys.argv[2]))
    else:
        sys.exit(main())
