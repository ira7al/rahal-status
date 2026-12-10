#!/usr/bin/env python3
"""Rahal site status page - server-side checks of the live sites."""
import json
import os
import time
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SITES = [
    ("Studio", "https://studio.irahal.online/"),
    ("Share", "https://share.irahal.online/"),
    ("Games", "https://games.irahal.online/"),
    ("Giza", "https://giza.irahal.online/"),
    ("Portfolio", "https://irahal.online/"),
]

CACHE_SECONDS = 60
TIMEOUT = 10
_cache = {"at": 0, "rows": None}
KHARTOUM = timezone(timedelta(hours=2))


def check(name, url):
    started = time.time()
    code = None
    ok = False
    note = ""
    req = urllib.request.Request(url, method="GET", headers={
        "User-Agent": "rahal-status/1.0 (+render free instance)",
        "Accept": "text/html,*/*",
    })
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            code = resp.status
            resp.read(2048)
            ok = 200 <= code < 400
    except urllib.error.HTTPError as exc:
        code = exc.code
        note = exc.reason or ""
        ok = 200 <= code < 400
    except Exception as exc:  # timeout, DNS, refused
        note = type(exc).__name__
    ms = int((time.time() - started) * 1000)
    return {"name": name, "url": url, "ok": ok, "code": code, "ms": ms, "note": note}


def snapshot(force=False):
    now = time.time()
    if not force and _cache["rows"] is not None and now - _cache["at"] < CACHE_SECONDS:
        return _cache["rows"], _cache["at"]
    with ThreadPoolExecutor(max_workers=len(SITES)) as pool:
        rows = list(pool.map(lambda s: check(*s), SITES))
    _cache["rows"] = rows
    _cache["at"] = now
    return rows, now


def render_page(rows, at):
    stamp = datetime.fromtimestamp(at, KHARTOUM).strftime("%Y-%m-%d %H:%M:%S")
    up = sum(1 for r in rows if r["ok"])
    cards = []
    for r in rows:
        cls = "up" if r["ok"] else "down"
        label = "up" if r["ok"] else "down"
        code = r["code"] if r["code"] is not None else (r["note"] or "-")
        cards.append(
            '<div class="row ' + cls + '"><div class="site"><span class="dot"></span>' + r["name"] +
            '<div class="url">' + r["url"] + '</div></div>'
            '<div class="meta"><b>' + label + '</b><span>' + str(code) + '</span><span>' +
            str(r["ms"]) + ' ms</span></div></div>'
        )
    html = TEMPLATE
    html = html.replace("{{UP}}", str(up))
    html = html.replace("{{TOTAL}}", str(len(rows)))
    html = html.replace("{{STAMP}}", stamp)
    html = html.replace("{{CARDS}}", "\n".join(cards))
    html = html.replace("{{CACHE}}", str(CACHE_SECONDS))
    return html


TEMPLATE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rahal sites - status</title>
<style>
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;background:#0b0f16;color:#e8eef7;
 font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
 display:flex;align-items:center;justify-content:center;padding:24px}
.wrap{width:100%;max-width:620px}
h1{font-size:20px;margin:0 0 4px;font-weight:600;letter-spacing:.2px}
.sub{color:#8a99ad;font-size:13px;margin-bottom:22px}
.row{display:flex;justify-content:space-between;align-items:center;gap:12px;
 background:#131a24;border:1px solid #1f2a38;border-radius:12px;padding:14px 16px;margin-bottom:10px}
.site{font-weight:600;font-size:15px}
.url{font-weight:400;font-size:12px;color:#7c8b9f;margin-top:2px;word-break:break-all}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:8px;vertical-align:middle}
.up .dot{background:#2fd07a;box-shadow:0 0 8px #2fd07a88}
.down .dot{background:#ff5a5a;box-shadow:0 0 8px #ff5a5a88}
.meta{display:flex;gap:10px;align-items:baseline;font-size:12px;color:#8a99ad;white-space:nowrap}
.meta b{font-size:13px}
.up .meta b{color:#2fd07a}
.down .meta b{color:#ff5a5a}
.foot{margin-top:18px;color:#65748a;font-size:12px;line-height:1.7}
a{color:#6ea8ff;text-decoration:none}
</style></head><body><div class="wrap">
<h1>Rahal sites</h1>
<div class="sub">{{UP}} of {{TOTAL}} answering &middot; checked {{STAMP}} Khartoum time</div>
{{CARDS}}
<div class="foot">Checked by this server, not by your browser. Results are reused for {{CACHE}} seconds.
Free Render instance: it sleeps after 15 minutes without visitors and takes about a minute to wake,
so the first check after a quiet spell is slower. Machine-readable copy at <a href="/api/status">/api/status</a>.</div>
</div></body></html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "rahal-status/1.0"

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/status":
            rows, at = snapshot()
            body = json.dumps({
                "checked_at": datetime.fromtimestamp(at, KHARTOUM).isoformat(),
                "sites": rows,
            }, indent=2).encode()
            self._send(200, "application/json", body)
        elif path in ("/", "/index.html"):
            rows, at = snapshot()
            self._send(200, "text/html; charset=utf-8", render_page(rows, at).encode())
        elif path == "/healthz":
            self._send(200, "text/plain", b"ok")
        else:
            self._send(404, "text/plain", b"not found")

    def _send(self, code, ctype, body):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args), flush=True)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "10000"))
    print("listening on %s" % port, flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
