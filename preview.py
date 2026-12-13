"""Local-only preview. Uses no HA installation, tokens, or thermostat connections."""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from pathlib import Path
from urllib.parse import urlsplit

from custom_components.climate_schedule.engine import example, load_document, snapshot, update

ROOT = Path(__file__).resolve().parent
UI = ROOT / "custom_components/climate_schedule/frontend"
STATE = ROOT / ".preview" / (os.environ.get("PREVIEW_NAME", "schedule") + ".json")
PAGE = b"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Climate schedule | Local preview</title>
<style>body{margin:0;background:#e9efef;font-family:-apple-system,BlinkMacSystemFont,Roboto,Arial,sans-serif}
@media(max-width:600px){body{background:#fafafa}}</style></head>
<body><climate-schedule-card preview></climate-schedule-card>
<script type="module" src="/card.js"></script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    save_lock = Lock()

    def send_data(self, content, mime="application/json", code=200):
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def state(self):
        return load_document(json.loads(STATE.read_text())) if STATE.exists() else example()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/":
            self.send_data(PAGE, "text/html")
        elif path in ("/card.js", "/style.css"):
            self.send_data((UI / path[1:]).read_bytes(), "text/javascript" if path.endswith("js") else "text/css")
        elif path == "/api":
            self.send_data(json.dumps(snapshot(self.state())).encode())
        elif path == "/favicon.ico":
            self.send_data(b"", code=204)
        else:
            self.send_error(404)

    def do_POST(self):
        if (self.path != "/api" or self.headers.get_content_type() != "application/json"
                or self.headers.get("Origin") not in (None, f"http://127.0.0.1:{self.server.server_port}",
                                                      f"http://localhost:{self.server.server_port}")):
            return self.send_error(403)
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 1000000:
                return self.send_error(413)
            action = json.loads(self.rfile.read(size))
            with self.save_lock:
                doc = update(self.state(), action)
                STATE.parent.mkdir(exist_ok=True)
                tmp = STATE.with_suffix(".tmp")
                tmp.write_text(json.dumps(doc, indent=2, allow_nan=False))
                tmp.replace(STATE)
            self.send_data(json.dumps(snapshot(doc)).encode())
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            self.send_data(json.dumps({"error": str(exc)}).encode(), code=400)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT", 8787))), Handler) as server:
        print(f"Climate preview at http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
