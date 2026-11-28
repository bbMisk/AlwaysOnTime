#!/usr/bin/env python3
"""Local side-by-side comparison studio for AlwaysOnTime v2 (Flask) vs v3 (FastAPI + React).

Starts two localhost-only servers:
  - 127.0.0.1:5056 -> transparent reverse proxy to v2 (127.0.0.1:5055) that strips
                      X-Frame-Options ONLY on localhost so the untouched `v2-flask`
                      branch renders inside the left comparison pane without edits.
  - 127.0.0.1:8080 -> interactive split-screen comparison UI with draggable divider,
                      layout presets (50/50, Previous, New v3, Mobile 390px), and live
                      health badges for both servers.
"""

from __future__ import annotations

import http.client
import json
import os
import signal
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

V2_HOST = "127.0.0.1"
V2_PORT = int(os.environ.get("AOT_V2_PORT", "5055"))
V2_PROXY_PORT = int(os.environ.get("AOT_V2_PROXY_PORT", "5056"))
V3_PORT = int(os.environ.get("AOT_V3_PORT", "8000"))
COMPARE_PORT = int(os.environ.get("AOT_COMPARE_PORT", "8080"))

HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
    }
)


class V2FrameProxyHandler(BaseHTTPRequestHandler):
    """Forwards localhost requests to v2 (:5055) and removes framing locks locally."""

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _proxy(self) -> None:
        length = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(length) if length > 0 else None

        forward_headers: dict[str, str] = {}
        for k, v in self.headers.items():
            kl = k.lower()
            if kl in HOP_BY_HOP or kl == "host":
                continue
            forward_headers[k] = v
        forward_headers["Host"] = f"{V2_HOST}:{V2_PORT}"
        forward_headers["Connection"] = "close"

        conn = http.client.HTTPConnection(V2_HOST, V2_PORT, timeout=15)
        try:
            conn.request(self.command, self.path, body=body, headers=forward_headers)
            resp = conn.getresponse()
            payload = resp.read()

            self.send_response(resp.status, resp.reason)
            for k, v in resp.getheaders():
                kl = k.lower()
                if kl in HOP_BY_HOP or kl in {"x-frame-options", "content-length"}:
                    continue
                if kl == "location" and f":{V2_PORT}" in v:
                    v = v.replace(f":{V2_PORT}", f":{V2_PROXY_PORT}")
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)
        except Exception as exc:
            err = f"v2 server on {V2_HOST}:{V2_PORT} unreachable: {exc}".encode()
            self.send_response(502)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(err)))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(err)
        finally:
            conn.close()

    def do_GET(self) -> None:
        self._proxy()

    def do_HEAD(self) -> None:
        self._proxy()

    def do_POST(self) -> None:
        self._proxy()

    def do_PUT(self) -> None:
        self._proxy()

    def do_DELETE(self) -> None:
        self._proxy()

    def do_OPTIONS(self) -> None:
        self._proxy()


def _probe_health(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=1.5) as resp:
            return 200 <= resp.status < 400
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


COMPARE_HTML = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>AlwaysOnTime — Side-by-Side Comparison (v2 vs v3)</title>
  <style>
    :root {{
      --bg: #0b111b;
      --bar: #0f172a;
      --border: #1e293b;
      --text: #f1f5f9;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --ok: #22c55e;
      --down: #ef4444;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html, body {{
      height: 100%;
      width: 100%;
      overflow: hidden;
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif;
      font-size: 13px;
    }}
    .topbar {{
      height: 46px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 0 14px;
      background: var(--bar);
      border-bottom: 1px solid var(--border);
      user-select: none;
    }}
    .brand {{
      display: flex;
      align-items: center;
      gap: 8px;
      font-weight: 700;
      letter-spacing: -0.02em;
      white-space: nowrap;
    }}
    .brand .pill {{
      font-size: 10px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      padding: 2px 6px;
      border-radius: 999px;
      background: rgba(56, 189, 248, 0.16);
      color: var(--accent);
      border: 1px solid rgba(56, 189, 248, 0.35);
    }}
    .controls {{
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: nowrap;
    }}
    .seg {{
      display: inline-flex;
      background: #020617;
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 2px;
      gap: 2px;
    }}
    button.mode {{
      border: 0;
      background: transparent;
      color: var(--muted);
      padding: 5px 10px;
      border-radius: 6px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      transition: background 0.12s, color 0.12s;
    }}
    button.mode:hover {{ color: var(--text); }}
    button.mode.active {{
      background: #1e293b;
      color: #ffffff;
    }}
    button.action {{
      border: 1px solid var(--border);
      background: #111827;
      color: var(--text);
      padding: 5px 10px;
      border-radius: 7px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
    }}
    button.action:hover {{ background: #1e293b; }}
    .stage {{
      position: relative;
      height: calc(100vh - 46px);
      width: 100vw;
      display: flex;
      background: #020617;
    }}
    .pane {{
      display: flex;
      flex-direction: column;
      min-width: 0;
      height: 100%;
      background: #0b111b;
    }}
    .pane-head {{
      height: 34px;
      flex: 0 0 34px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 0 12px;
      background: #111827;
      border-bottom: 1px solid var(--border);
      font-size: 12px;
    }}
    .pane-title {{
      display: flex;
      align-items: center;
      gap: 8px;
      font-weight: 600;
      min-width: 0;
    }}
    .dot {{
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: #64748b;
      flex: 0 0 8px;
    }}
    .dot.ok {{ background: var(--ok); box-shadow: 0 0 8px rgba(34, 197, 94, 0.6); }}
    .dot.down {{ background: var(--down); }}
    .tag-old {{
      font-size: 10px;
      font-weight: 700;
      padding: 1px 6px;
      border-radius: 4px;
      background: rgba(148, 163, 184, 0.15);
      color: #cbd5e1;
      text-transform: uppercase;
    }}
    .tag-new {{
      font-size: 10px;
      font-weight: 700;
      padding: 1px 6px;
      border-radius: 4px;
      background: rgba(34, 197, 94, 0.18);
      color: #4ade80;
      text-transform: uppercase;
    }}
    .pane-link {{
      color: var(--accent);
      text-decoration: none;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 11px;
    }}
    .pane-link:hover {{ text-decoration: underline; }}
    .frame-wrap {{
      flex: 1;
      display: flex;
      justify-content: center;
      align-items: stretch;
      overflow: hidden;
      background: #020617;
    }}
    iframe {{
      border: 0;
      width: 100%;
      height: 100%;
      background: #ffffff;
    }}
    .stage.mobile-mode .frame-wrap {{
      padding: 12px 0;
    }}
    .stage.mobile-mode iframe {{
      width: 390px;
      border-radius: 16px;
      border: 1px solid #334155;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.55);
    }}
    .divider {{
      width: 6px;
      flex: 0 0 6px;
      background: #1e293b;
      cursor: col-resize;
      position: relative;
      transition: background 0.12s;
    }}
    .divider:hover, .divider.dragging {{ background: var(--accent); }}
    .divider::after {{
      content: "";
      position: absolute;
      top: 50%;
      left: 50%;
      transform: translate(-50%, -50%);
      width: 2px;
      height: 36px;
      border-radius: 2px;
      background: rgba(255, 255, 255, 0.35);
    }}
    .drag-shield {{
      position: fixed;
      inset: 0;
      z-index: 9999;
      cursor: col-resize;
      display: none;
    }}
    .drag-shield.active {{ display: block; }}
    .hidden {{ display: none !important; }}
  </style>
</head>
<body>
  <header class="topbar">
    <div class="brand">
      <span>AlwaysOnTime</span>
      <span class="pill">Side-by-Side Compare</span>
    </div>
    <div class="controls">
      <div class="seg" role="tablist" aria-label="Comparison Layout">
        <button class="mode active" data-mode="split">50 / 50 Split</button>
        <button class="mode" data-mode="mobile">Mobile 390px</button>
        <button class="mode" data-mode="v2">Previous Only</button>
        <button class="mode" data-mode="v3">New v3 Only</button>
      </div>
      <button class="action" id="reload-btn">Reload Both</button>
    </div>
  </header>

  <main class="stage" id="stage">
    <section class="pane" id="pane-v2" style="flex: 0 0 50%;">
      <div class="pane-head">
        <div class="pane-title">
          <span class="dot" id="dot-v2"></span>
          <span class="tag-old">Previous v2</span>
          <span>Flask + Jinja + Leaflet (branch: v2-flask)</span>
        </div>
        <a class="pane-link" href="http://127.0.0.1:{V2_PORT}/" target="_blank" rel="noopener">:{V2_PORT} &nearr;</a>
      </div>
      <div class="frame-wrap">
        <iframe id="frame-v2" title="Previous AlwaysOnTime v2" src="http://127.0.0.1:{V2_PROXY_PORT}/"></iframe>
      </div>
    </section>

    <div class="divider" id="divider" title="Drag to resize comparison panes"></div>

    <section class="pane" id="pane-v3" style="flex: 1 1 50%;">
      <div class="pane-head">
        <div class="pane-title">
          <span class="dot" id="dot-v3"></span>
          <span class="tag-new">New v3 Refactor</span>
          <span>FastAPI + React 19 + TypeScript + MapLibre GL (branch: main)</span>
        </div>
        <a class="pane-link" href="http://127.0.0.1:{V3_PORT}/" target="_blank" rel="noopener">:{V3_PORT} &nearr;</a>
      </div>
      <div class="frame-wrap">
        <iframe id="frame-v3" title="New AlwaysOnTime v3" src="http://127.0.0.1:{V3_PORT}/"></iframe>
      </div>
    </section>
  </main>

  <div class="drag-shield" id="drag-shield"></div>

  <script>
    const stage = document.getElementById("stage");
    const paneV2 = document.getElementById("pane-v2");
    const paneV3 = document.getElementById("pane-v3");
    const divider = document.getElementById("divider");
    const shield = document.getElementById("drag-shield");
    const frameV2 = document.getElementById("frame-v2");
    const frameV3 = document.getElementById("frame-v3");
    const dotV2 = document.getElementById("dot-v2");
    const dotV3 = document.getElementById("dot-v3");

    let splitPct = 50;

    function setMode(mode) {{
      document.querySelectorAll("button.mode").forEach((b) => {{
        b.classList.toggle("active", b.dataset.mode === mode);
      }});
      stage.classList.toggle("mobile-mode", mode === "mobile");
      paneV2.classList.toggle("hidden", mode === "v3");
      paneV3.classList.toggle("hidden", mode === "v2");
      divider.classList.toggle("hidden", mode === "v2" || mode === "v3");
      if (mode === "v2") {{
        paneV2.style.flex = "1 1 100%";
      }} else if (mode === "v3") {{
        paneV3.style.flex = "1 1 100%";
      }} else {{
        paneV2.style.flex = `0 0 ${{splitPct}}%`;
        paneV3.style.flex = "1 1 auto";
      }}
    }}

    document.querySelectorAll("button.mode").forEach((btn) => {{
      btn.addEventListener("click", () => setMode(btn.dataset.mode));
    }});

    document.getElementById("reload-btn").addEventListener("click", () => {{
      frameV2.src = frameV2.src;
      frameV3.src = frameV3.src;
    }});

    divider.addEventListener("mousedown", () => {{
      divider.classList.add("dragging");
      shield.classList.add("active");
    }});
    window.addEventListener("mousemove", (e) => {{
      if (!divider.classList.contains("dragging")) return;
      const pct = Math.max(20, Math.min(80, (e.clientX / window.innerWidth) * 100));
      splitPct = pct;
      paneV2.style.flex = `0 0 ${{pct.toFixed(2)}}%`;
    }});
    window.addEventListener("mouseup", () => {{
      divider.classList.remove("dragging");
      shield.classList.remove("active");
    }});

    async function pollHealth() {{
      try {{
        const res = await fetch("/compare-health");
        if (!res.ok) return;
        const data = await res.json();
        dotV2.className = "dot " + (data.v2 ? "ok" : "down");
        dotV3.className = "dot " + (data.v3 ? "ok" : "down");
      }} catch (_e) {{}}
    }}
    pollHealth();
    setInterval(pollHealth, 5000);
  </script>
</body>
</html>
"""


class CompareUIHandler(BaseHTTPRequestHandler):
    """Serves the split-screen comparison UI and local health check JSON."""

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def do_GET(self) -> None:
        if self.path == "/compare-health":
            payload = json.dumps(
                {
                    "v2": _probe_health(f"http://127.0.0.1:{V2_PORT}/health"),
                    "v3": _probe_health(f"http://127.0.0.1:{V3_PORT}/health"),
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        body = COMPARE_HTML.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    proxy_server = ThreadingHTTPServer(("127.0.0.1", V2_PROXY_PORT), V2FrameProxyHandler)
    ui_server = ThreadingHTTPServer(("127.0.0.1", COMPARE_PORT), CompareUIHandler)

    def _shutdown(_signum: int, _frame: object) -> None:
        threading.Thread(target=proxy_server.shutdown, daemon=True).start()
        threading.Thread(target=ui_server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    proxy_thread = threading.Thread(target=proxy_server.serve_forever, daemon=True)
    proxy_thread.start()

    print(f"[compare] v2 frame-proxy listening on http://127.0.0.1:{V2_PROXY_PORT} -> :{V2_PORT}")
    print(f"[compare] Side-by-side studio ready at  http://127.0.0.1:{COMPARE_PORT}")
    sys.stdout.flush()

    try:
        ui_server.serve_forever()
    finally:
        proxy_server.server_close()
        ui_server.server_close()


if __name__ == "__main__":
    main()
