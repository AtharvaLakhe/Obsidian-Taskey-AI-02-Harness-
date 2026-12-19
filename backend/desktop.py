"""Start one local API and open the bundled frontend in an isolated Edge window."""
import ctypes
import multiprocessing
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from uuid import UUID
from datetime import datetime

import uvicorn
from fastapi.responses import HTMLResponse
from services.credentials import child_env
from services.window_lifetime import TITLE, WindowLifetime, Windows
from fastapi.staticfiles import StaticFiles

from main import app, SESSION_TOKEN
from services import credentials, updates
from services.local_session import ADDRESS, PORT
from browser_launch import edge_executable
from paths import DATA

# An older cached "/" can bypass index() entirely, including its no-store
# header, Windows title and page heartbeat. Keep the same storage origin.
LAUNCH_URL = f"{ADDRESS}/?v={app.version}"
# The frozen build bundles dist as web/; a source run uses the frontend build.
WEB = (Path(sys._MEIPASS) / "web" if hasattr(sys, "_MEIPASS")
       else Path(__file__).resolve().parents[1] / "frontend" / "dist")
TITLE_TAG = re.compile(r"<title>.*?</title>", re.I | re.S)
lifetime = WindowLifetime()


def record(event: str):
    """Small diagnostic trail without search data, credentials or URLs."""
    try:
        path = DATA / "desktop.log"
        mode = "w" if path.exists() and path.stat().st_size > 65536 else "a"
        with path.open(mode, encoding="utf8") as out:
            print(datetime.now().isoformat(timespec="seconds"), app.version, event, file=out)
    except OSError:
        pass


@app.get("/", response_class=HTMLResponse)
@app.get("/index.html", response_class=HTMLResponse)
async def index():
    html = (WEB / "index.html").read_text(encoding="utf8")
    if TITLE_TAG.search(html):
        html = TITLE_TAG.sub(f"<title>{TITLE}</title>", html, count=1)
    else:
        html = html.replace("</head>", f"<title>{TITLE}</title></head>", 1)
    html = html.replace("</head>", '<meta name="taskey-desktop" content="1">'
                        f'<meta name="taskey-token" content="{SESSION_TOKEN}"></head>', 1)
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


@app.post("/api/desktop/{page_id}")
async def page_status(page_id: UUID, closed: bool = False):
    lifetime.page(page_id.hex, not closed, time.monotonic())
    return {"ok": True}


app.mount("/", StaticFiles(directory=WEB, html=True))


def self_test():
    # No external requests, browser, installer or credentials required.
    import asyncio
    import httpx
    from providers.travel import airport
    from services.updates import verify, VERSION
    import json

    async def test():
        assert "/api/goal/{goal_id}/continue" in app.openapi()["paths"]
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url=ADDRESS) as client:
                assert (await client.post("/api/goal")).status_code == 403
                assert (await client.get("/api/goals", headers={"X-Taskey-Token": SESSION_TOKEN})).is_success
                assert (await client.get("/openapi.json")).status_code == 404
                assert (await client.get("/api/health")).json()["desktop"]
                response = await client.get(LAUNCH_URL)
                assert TITLE in response.text and 'name="taskey-desktop"' in response.text
                assert f'<meta name="taskey-token" content="{SESSION_TOKEN}">' in response.text
                assert response.headers["Cache-Control"] == "no-store"
                assert (await client.get("/art/coast.webp")).is_success
                assert airport("Delhi")[1] == "DEL"
                if len(sys.argv) > 2:
                    assert verify(json.loads(Path(sys.argv[2]).read_text()))["version"] == VERSION
    asyncio.run(test())


def launch():
    subprocess.Popen([str(edge_executable()), f"--app={LAUNCH_URL}", f"--user-data-dir={DATA / 'app-profile'}",
                      "--no-first-run", "--no-default-browser-check", "--disable-background-mode", "--window-size=1370,920"], env=child_env())


def run():
    DATA.mkdir(exist_ok=True)
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        sock.bind(("127.0.0.1", PORT))
    except OSError:
        sock.close()
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(ADDRESS + "/api/health", timeout=3) as response:
            if b'"desktop":true' not in response.read():
                raise RuntimeError("Local port is already in use.")
        launch()
        return
    credentials.migrate_env()
    updates.cleanup()
    config = uvicorn.Config(app, log_config=None, access_log=False, loop="asyncio",
                            timeout_graceful_shutdown=2, ws_ping_interval=10, ws_ping_timeout=10)
    server = uvicorn.Server(config)

    def monitor():
        while not server.started:
            time.sleep(.1)
        try:
            launch()
        except OSError as exc:
            ctypes.windll.user32.MessageBoxW(None, str(exc), "Cannot start Microsoft Edge", 16)
            server.should_exit = True
            return
        started = time.monotonic()
        native = Windows()
        present = None
        record("Desktop service started")
        while not server.should_exit:
            present = native.present()
            if present and lifetime.last_native is None:
                record("Windows detected the Taskey window")
            if lifetime.should_exit(present, started, time.monotonic()):
                break
            time.sleep(.35)
        if lifetime.last_native is None and lifetime.last_signal is None:
            record("Startup timed out without a window or page signal")
        else:
            record("Shutdown requested after last window closed" if present is False
                   else "Shutdown requested after losing window signals")
        server.should_exit = True
        # An in-flight SDK call on an executor thread can outlive asyncio
        # cancellation. Bound the wait for this desktop process only.
        time.sleep(6)
        record("Shutdown deadline reached")
        os._exit(0)

    threading.Thread(target=monitor, daemon=True).start()
    server.run(sockets=[sock])
    record("Desktop service stopped")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if sys.argv[1:2] == ["--self-test"]:
        try:
            self_test()
        except Exception:
            import traceback
            Path("taskey-self-test.log").write_text(traceback.format_exc(), encoding="utf8")
            sys.exit(1)
        sys.exit(0)
    try:
        run()
    except Exception as exc:
        record("Service exception " + type(exc).__name__)
        ctypes.windll.user32.MessageBoxW(None, str(exc), "Taskey could not start", 16)
