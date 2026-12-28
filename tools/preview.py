"""Render the widget the way Tesserae's composer would, in headless Chrome.

Starts a small local server that serves a harness page and the widget files
under ``/plugins/fact_card/``, and everything else under ``/static/`` and
``/plugins/`` from a Tesserae server (its real tokens, fonts and widget
stylesheet, cached under ``preview/static-cache/``). The harness builds the
same cell markup as ``compose.html``, calls the widget's ``render()`` with a
``ctx`` like the composer's, and Chrome takes a screenshot.

Usage:
    python3 tools/preview.py --out preview/sheet.png [--theme light] [--style standard]
                            [--cells 1200x800,640x400] [--options '{"source": "mix"}']
                            [--fixtures cards.json] [--server http://127.0.0.1:8765]
                            [--solo] [--report]

Without ``--fixtures`` the cards come from the widget's own ``fetch()``, with
``--options`` and a temporary data directory. ``--solo`` renders only the
cell, without a label or a margin, as a screenshot for the catalog needs it.
``--report`` also prints, for each cell, how the card was fitted: the
fact's type size, its box and text heights, and how much of the passage
and which panels are shown.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "preview" / "static-cache"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PROFILE = ROOT / "preview" / "chrome-profile"
SIZES = {"xs": 180, "sm": 400, "md": 700}  # longer side -> size token, as composer.js

sys.path.insert(0, str(ROOT))
import server as widget_server  # noqa: E402


def size_token(w: int, h: int) -> str:
    longest = max(w, h)
    for name, limit in SIZES.items():
        if longest <= limit:
            return name
    return "lg"


def harness(cells: list[dict], theme: str, style: str, solo: bool) -> str:
    body_css = "margin:0" if solo else "display:flex;flex-wrap:wrap;align-items:flex-start;gap:20px;padding:20px"
    label = "false" if solo else "true"
    return f"""<!doctype html>
<html><head><meta charset="utf-8">
<link rel="stylesheet" href="/static/icons/phosphor/bold/style.css">
<link rel="stylesheet" href="/static/style/spectra-tokens.css">
<link rel="stylesheet" href="/static/style/spectra-styles.css">
<style>
  @font-face {{ font-family: "Inter"; font-weight: 400; src: url("/plugins/fonts_core/static/inter/400.woff2") format("woff2"); }}
  @font-face {{ font-family: "Inter"; font-weight: 700; src: url("/plugins/fonts_core/static/inter/700.woff2") format("woff2"); }}
  @font-face {{ font-family: "Inter"; font-weight: 800; src: url("/plugins/fonts_core/static/inter/800.woff2") format("woff2"); }}
  html, body {{ margin: 0; padding: 0; }}
  body {{
    --font-family: "Inter", system-ui, sans-serif;
    font-family: "Inter", system-ui, sans-serif;
    background: {"var(--bg)" if solo else "#777"};
  }}
  .sheet {{ {body_css}; }}
  .cell {{
    position: relative; box-sizing: border-box; overflow: hidden;
    background: var(--bg); --cell-corner-radius: {"0px" if solo else "8px"};
  }}
  .cell-content {{ position: absolute; top: 0; left: 0; width: 100%; height: 100%; container-type: size; }}
  .tag {{
    position: absolute; left: 0; bottom: 0; z-index: 3; padding: 2px 5px;
    font: 11px/1.3 Menlo, monospace; background: #000; color: #fff;
  }}
</style></head>
<body data-theme="{theme}" data-style="{style}">
<div class="sheet" id="sheet"></div>
<script type="module">
  const cells = {json.dumps(cells)};
  const sheet = document.getElementById("sheet");
  // A picture in a fixture may be a file of this folder (served like the widget's files)
  for (const spec of cells) {{
    const src = spec.ctx.data?.image?.src;
    if (src && !/^(?:https?:|data:)/.test(src) && src[0] !== "/") spec.ctx.data.image.src = "/plugins/fact_card/" + src;
  }}
  // Like the composer: no waiting for fonts before a widget renders.
  const mod = await import("/plugins/fact_card/client.js");
  for (const spec of cells) {{
    const frame = document.createElement("div");
    frame.className = "frame";
    const cell = document.createElement("div");
    cell.className = "cell";
    cell.style.width = spec.ctx.cell.w + "px";
    cell.style.height = spec.ctx.cell.h + "px";
    const content = document.createElement("div");
    content.className = "cell-content";
    cell.appendChild(content);
    frame.appendChild(cell);
    if ({label}) {{
      const tag = document.createElement("span");
      tag.className = "tag";
      tag.textContent = spec.label;
      frame.appendChild(tag);
    }}
    sheet.appendChild(frame);
    const strings = spec.ctx.strings;
    spec.ctx.t = (key, fallback) => strings[key] ?? fallback ?? key;
    try {{
      await mod.default(content.attachShadow({{ mode: "open" }}), spec.ctx);
    }} catch (err) {{
      content.textContent = "render failed: " + err;
      console.error(err);
    }}
  }}
  await document.fonts.ready;
  // How the card was fitted, for --report
  const report = [...sheet.querySelectorAll(".cell")].map((cell) => {{
    const root = cell.querySelector(".cell-content").shadowRoot;
    const box = (selector) => {{ const e = root?.querySelector(selector); if (!e) return null;
      const r = e.getBoundingClientRect(); return {{ font: getComputedStyle(e).fontSize, h: Math.round(r.height * 10) / 10 }}; }};
    const shown = (selector) => [...(root?.querySelectorAll(selector) || [])].filter((e) => getComputedStyle(e).display !== "none").length;
    return {{ cell: cell.style.width + "x" + cell.style.height, fact: box(".fc-fact"), text: box(".fc-fact-text"),
      passageLines: box(".fc-passage.is-on")?.h || 0, passageShown: shown(".fc-passage .fc-s"),
      passageHidden: root?.querySelectorAll(".fc-passage .fc-s").length - shown(".fc-passage .fc-s"),
      panels: shown(".fc-mini"), box: box(".fc-fact")?.h, text: box(".fc-fact-text")?.h }};
  }});
  const pre = document.createElement("pre");
  pre.id = "fit-report";
  pre.textContent = JSON.stringify(report);
  pre.style.display = "none";
  document.body.appendChild(pre);
  window.__done = true;
</script>
</body></html>
"""


class Handler(BaseHTTPRequestHandler):
    origin = ""
    page = ""

    def log_message(self, *args: object) -> None:  # quiet
        pass

    def _send(self, body: bytes, ctype: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        path = unquote(urlparse(self.path).path)
        if path in ("/", "/index.html"):
            return self._send(self.page.encode("utf-8"), "text/html; charset=utf-8")
        if path.startswith("/plugins/fact_card/"):
            local = ROOT / path[len("/plugins/fact_card/"):]
            if local.is_file():
                ctype = {".js": "text/javascript; charset=utf-8", ".json": "application/json",
                         ".svg": "image/svg+xml"}.get(local.suffix, "application/octet-stream")
                return self._send(local.read_bytes(), ctype)
            self.send_error(404)
            return
        if path.startswith("/static/") or path.startswith("/plugins/"):
            cached = CACHE / path.lstrip("/")
            if not cached.is_file():
                try:
                    with urllib.request.urlopen(self.origin + path, timeout=20) as resp:
                        body = resp.read()
                except Exception as err:  # noqa: BLE001
                    self.send_error(502, str(err))
                    return
                cached.parent.mkdir(parents=True, exist_ok=True)
                cached.write_bytes(body)
            ctype = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                     ".woff2": "font/woff2", ".woff": "font/woff", ".json": "application/json",
                     ".svg": "image/svg+xml"}.get(cached.suffix, "application/octet-stream")
            return self._send(cached.read_bytes(), ctype)
        self.send_error(404)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="preview/sheet.png")
    ap.add_argument("--theme", default="light")
    ap.add_argument("--style", default="standard")
    ap.add_argument("--locale", default="de")
    ap.add_argument("--server", default="http://127.0.0.1:8765",
                    help="the Tesserae server whose styles and fonts are used")
    ap.add_argument("--cells", default="1200x800,640x400,380x240,180x180")
    ap.add_argument("--options", default="{}", help="the cell options, as JSON")
    ap.add_argument("--fixtures", default="", help="JSON list of fetch() results, one per cell (cycled)")
    ap.add_argument("--solo", action="store_true", help="only the cell: no label, no margin")
    ap.add_argument("--report", action="store_true", help="print how each card was fitted")
    ap.add_argument("--width", type=int, default=2000)
    ap.add_argument("--height", type=int, default=1500)
    args = ap.parse_args()

    cells = [tuple(int(n) for n in c.split("x")) for c in args.cells.split(",")]
    options = json.loads(args.options)
    fixtures = json.loads(Path(args.fixtures).read_text(encoding="utf-8")) if args.fixtures else None
    if fixtures is None:
        folder = Path(tempfile.mkdtemp(prefix="fact_card_preview_"))
        settings = {}
        fixtures = [widget_server.fetch(options, settings, ctx={"data_dir": str(folder)})]
    strings = json.loads((ROOT / "strings" / f"{args.locale.split('-')[0]}.json").read_text(encoding="utf-8"))

    specs = []
    for index, (w, h) in enumerate(cells):
        data = fixtures[index % len(fixtures)]
        specs.append({
            "ctx": {
                "cell": {"w": w, "h": h, "size": size_token(w, h), "plugin": "fact_card",
                         "plugin_id": "fact_card", "options": options},
                "panel": {"w": w, "h": h, "portrait": h > w},
                "font": {"family": "Inter", "weight": 400},
                "data": data,
                "locale": args.locale,
                "strings": strings,
                "preview": False,
            },
            "label": f"{w}x{h}",
        })

    if args.solo and len(specs) == 1:
        args.width, args.height = specs[0]["ctx"]["cell"]["w"], specs[0]["ctx"]["cell"]["h"]

    Handler.origin = args.server
    Handler.page = harness(specs, args.theme, args.style, args.solo)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]

    out = (ROOT / args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--enable-logging=stderr",
        f"--user-data-dir={PROFILE}", f"--window-size={args.width},{args.height}",
        "--virtual-time-budget=20000", f"--screenshot={out}", f"http://127.0.0.1:{port}/",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if args.report:
        dumped = subprocess.run(cmd[:1] + ["--headless=new", "--disable-gpu", "--hide-scrollbars",
                                            f"--user-data-dir={PROFILE}", "--virtual-time-budget=20000",
                                            "--dump-dom", f"http://127.0.0.1:{port}/"],
                                capture_output=True, text=True).stdout
        start = dumped.find('<pre id="fit-report"')
        start = dumped.find(">", start)
        end = dumped.find("</pre>", start)
        import html
        print(html.unescape(dumped[start + 1:end]))
    httpd.shutdown()
    for line in result.stderr.splitlines():
        if "CONSOLE" in line and ("render failed" in line or "Error" in line):
            print(line[:300], file=sys.stderr)
    print(f"{out} ({out.stat().st_size if out.exists() else 0} bytes)")


if __name__ == "__main__":
    main()
