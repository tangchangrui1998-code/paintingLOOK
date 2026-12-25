"""Local-only HTTP entry, with an explicit list of deliverable assets."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import sqlite3
import threading
import time
import webbrowser
from urllib.request import urlopen

import validation
from ..common import ROOT
from .. import dsh, pipeline
from ..reports import research_library
from . import api

STATS_LOCK = threading.Lock()
PORT = 8789
HEALTH = {"app": "domestic-radar", "api": 9}
ASSET = re.compile(r"/app/assets/([a-zA-Z0-9_-]+\.(js|css))")


class Dashboard(BaseHTTPRequestHandler):
    timeout = 15

    @property
    def root(self):
        return getattr(self.server, "root", ROOT)

    def log_request(self, code="-", size="-"):
        # Search phrases and review notes do not belong in terminal logs.
        pass

    def send(self, code, data, ctype="application/json"):
        if isinstance(data, dict):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        if ctype not in ("image/jpeg", "application/zip"):
            ctype += "; charset=utf-8"
        self.send_header("Content-Type", ctype)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        policy = "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; "
        if self.path.startswith(("/app", "/api/")):
            policy += "style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' data:; connect-src 'self'"
        else:
            policy += "style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
            policy += "img-src 'self'" if self.path.startswith("/research/") else "connect-src 'self'"
        self.send_header("Content-Security-Policy", policy)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.local():
            return self.send(403, {})
        if self.path == "/health":
            return self.send(200, HEALTH)
        if self.path.startswith("/api/"):
            return self.send(*api.get(self.root, self.path))
        if self.path == "/validation":
            return self.send(200, {"snapshot": validation.cached(self.root / "data/validation.json")})
        dist = self.root / "frontend/dist"
        if self.path in ("/app", "/app/", "/app/index.html"):
            if not (dist / "index.html").is_file():
                return self.send(503, {"error": "请先在 frontend 目录运行 npm run build，或使用打开雷达.command"})
            return self.send(200, (dist / "index.html").read_bytes(), "text/html")
        match = ASSET.fullmatch(self.path)
        if match:
            asset = dist / "assets" / match[1]
            if asset.is_file() and not asset.is_symlink():
                mime = "text/javascript" if match[2] == "js" else "text/css"
                return self.send(200, asset.read_bytes(), mime)
        if self.path == "/followup.html":
            return self.send(200, (self.root / "followup.html").read_bytes(), "text/html")
        if self.path.startswith("/research/"):
            asset = research_library.resource(self.root, self.path)
            if asset:
                return self.send(200, *asset)
        if self.path in ("/", "/index.html"):
            return self.send(200, (self.root / "reports/index.html").read_bytes(), "text/html")
        return self.send(404, {})

    def do_POST(self):
        if (not self.local() or self.headers.get("X-Radar") != "collect"
                or self.headers.get("Origin") != "http://" + self.headers["Host"]
                or self.headers.get("Transfer-Encoding") is not None):
            return self.send(403, {"error": "仅支持本机工作台操作"})
        if self.path.startswith("/api/"):
            return self.send(*api.post(self, self.root))
        if self.path not in ("/refresh", "/validation") or self.headers.get("Content-Length", "0") != "0":
            return self.send(403, {})
        if self.path == "/validation":
            return self.validation_refresh()
        try:
            with api.START_LOCK:
                if time.monotonic() < getattr(self.server, "next_run", 0):
                    return self.send(429, dict(error="刚刚拉取过，请等 30 秒再试。"))
                indexed = pipeline.start("collect", self.root, wait_for_index=True)
                self.server.next_run = time.monotonic() + 30
            return self.send(200, indexed.result())
        except BlockingIOError:
            return self.send(409, dict(error="采集进行中，请稍后再试。"))
        except Exception:
            return self.send(500, dict(error="刷新失败，保留上次看板。请检查任务记录。"))

    def validation_refresh(self):
        if not STATS_LOCK.acquire(False):
            return self.send(409, dict(error="正在同步，请稍后再试。"))
        try:
            if time.monotonic() < getattr(self.server, "next_stats", 0):
                return self.send(429, dict(error="请间隔 30 秒再同步。"))
            self.server.next_stats = time.monotonic() + 30
            return self.send(200, {"snapshot": validation.sync()})
        except Exception:
            return self.send(503, dict(error="同步失败，保留上次快照。请检查网络与 Wrangler 登录状态。"))
        finally:
            STATS_LOCK.release()


def _schedule(root, stopped):
    while not stopped.is_set():
        try:
            dsh.tick(root)
        except (sqlite3.Error, OSError, ValueError):
            print("国内任务单读取失败，将在一分钟后重试。", flush=True)
        stopped.wait(60)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--open", action="store_true")
    cli.add_argument("--port", type=int, default=PORT, help="本机工作台端口，默认 8789")
    args = cli.parse_args()
    if not 1 <= args.port <= 65535:
        cli.error("端口范围为 1–65535")
    url = f"http://127.0.0.1:{args.port}/"
    home = url + "app/#dsh" if (ROOT / "frontend/dist/index.html").is_file() else url
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Dashboard)
    except OSError:
        if not args.open:
            raise
        with urlopen(url + "health", timeout=2) as reply:
            if json.load(reply) != HEALTH:
                raise SystemExit("端口已占用，请先停止旧版本的本地服务。")
        webbrowser.open(home)
        return
    with server:
        try:
            pipeline.initialize()
        except BlockingIOError:
            # An active CLI job can coexist with a read-only dashboard.
            if not (ROOT / "reports/index.html").is_file():
                raise SystemExit("首次建库期间请稍后启动。")
        print("Domestic Radar", home, "· Ctrl+C 停止", flush=True)
        if args.open:
            threading.Timer(.3, lambda: webbrowser.open(home)).start()
        stopped = threading.Event()
        scheduler = threading.Thread(target=_schedule, args=(ROOT, stopped), daemon=True)
        scheduler.start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stopped.set()
            scheduler.join(timeout=2)
