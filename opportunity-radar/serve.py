"""Loopback only. Serve snapshots and two fixed refresh actions."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import threading
import time
import webbrowser
from urllib.request import urlopen

import radar
import validation

LOCK = threading.Lock()
STATS_LOCK = threading.Lock()
PORT = 8769


def refresh():
    with radar.run_lock():
        db = radar.connect(radar.ROOT/"data/radar.sqlite")
        try:
            before = db.execute('SELECT coalesce(max(id),0) FROM runs').fetchone()[0]
            radar.collect(db,radar.datetime.now(radar.UTC),7)
            discovery=radar.refresh_scout(radar.datetime.now(radar.UTC))
            radar.render(db,radar.datetime.now(radar.UTC))
            rows = db.execute("SELECT source,ok,added FROM runs WHERE id>?",(before,)).fetchall()
            return dict(added=sum(r["added"] for r in rows), discovery=discovery,
                        failed=[r["source"] for r in rows if not r["ok"]])
        finally:
            db.close()


class Dashboard(BaseHTTPRequestHandler):
    def send(self,code,data,ctype="application/json"):
        if isinstance(data,dict):
            data=json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type",ctype+"; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        return self.headers.get("Host")==f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.local():
            return self.send(403,{})
        if self.path=="/health":
            return self.send(200,{"app":"opportunity-radar"})
        if self.path=="/validation":
            return self.send(200,{"snapshot":validation.cached()})
        if self.path in ("/","/index.html"):
            return self.send(200,(radar.ROOT/"reports/index.html").read_bytes(),"text/html")
        return self.send(404,{})

    def do_POST(self):
        if (not self.local() or self.path not in ("/refresh","/validation") or self.headers.get("X-Radar")!="collect"
                or self.headers.get("Origin")!="http://"+self.headers["Host"]
                or self.headers.get("Content-Length","0")!="0" or self.headers.get("Transfer-Encoding")):
            return self.send(403,{})
        if self.path=="/validation":
            if not STATS_LOCK.acquire(False):
                return self.send(409,dict(error="正在同步，请稍后再试。"))
            try:
                if time.monotonic()<getattr(self.server,"next_stats",0):
                    return self.send(429,dict(error="请间隔 30 秒再同步。"))
                self.server.next_stats=time.monotonic()+30
                snapshot=validation.sync()
                return self.send(200,{"snapshot":snapshot})
            except Exception:
                return self.send(503,dict(error="同步失败，保留上次快照。请检查网络与 Wrangler 登录状态。"))
            finally:
                STATS_LOCK.release()
        if not LOCK.acquire(False):
            return self.send(409,dict(error="采集进行中，稍后刷新页面。"))
        try:
            if time.monotonic()<getattr(self.server,"next_run",0):
                return self.send(429,dict(error="刚刚拉取过，请等 30 秒再试。"))
            result=refresh()
            self.server.next_run=time.monotonic()+30
        except BlockingIOError:
            return self.send(409,dict(error="定时任务正在运行，请稍后再试。"))
        except Exception:
            logging.exception("Refresh failed")
            return self.send(500,dict(error="刷新失败，保留上次看板。请检查终端日志。"))
        finally:
            LOCK.release()
        self.send(200,result)


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("--open",action="store_true")
    args=cli.parse_args()
    url=f"http://127.0.0.1:{PORT}/"
    try:
        server=ThreadingHTTPServer(("127.0.0.1",PORT),Dashboard)
    except OSError:
        if not args.open or json.load(urlopen(url+"health",timeout=2)).get("app")!="opportunity-radar":
            raise
        webbrowser.open(url)
    else:
        print("Opportunity Radar",url,"· Ctrl+C 停止",flush=True)
        if args.open:
            threading.Timer(.3,lambda:webbrowser.open(url)).start()
        with server:
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
