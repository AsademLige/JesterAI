#!/usr/bin/env python3
"""Три мини-игры и API через один туннель без изменения фронтендов."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import urllib.error
import urllib.parse
import urllib.request
import os

DOCROOT = os.environ.get("DOCROOT", "/app")
API_URL = os.environ.get("API_URL", "http://api:8000").rstrip("/")
PORT = int(os.environ.get("PORT", "5173"))
API_PATH_PREFIX = os.environ.get("API_PATH_PREFIX", "/api").rstrip("/")
APP_PATHS = ("/gladiators", "/hunting", "/fishing")
HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade", "content-length",
    "content-encoding",
}


class DevHandler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=DOCROOT, **kwargs)

    def do_POST(self):
        self.route(write_body=True)

    def do_PUT(self):
        self.route(write_body=True)

    def do_PATCH(self):
        self.route(write_body=True)

    def do_DELETE(self):
        self.route(write_body=True)

    def do_OPTIONS(self):
        self.route(write_body=True)

    def do_GET(self):
        self.route(write_body=False)

    def do_HEAD(self):
        self.route(write_body=False)

    @property
    def public_origin(self) -> str:
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""
        if not host:
            return ""
        plain_host = host.split(":")[0]
        scheme = self.headers.get("X-Forwarded-Proto") or \
                 ("http" if plain_host in ("localhost", "127.0.0.1") else "https")
        return f"{scheme}://{host}"

    @property
    def public_api_url(self) -> str:
        return self.public_origin + API_PATH_PREFIX

    def route(self, write_body: bool):
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        if path == API_PATH_PREFIX or path.startswith(API_PATH_PREFIX + "/"):
            return self.proxy_to_api(write_body)

        if write_body:
            return self.send_error(405, "Method Not Allowed")

        if path == "/.env":
            return self.send_env()

        if path == "/" or path in APP_PATHS:
            location = "/gladiators/" if path == "/" else path + "/"
            return self.redirect(location, parsed.query)

        local = self.static_file(path)
        if local is None:
            return self.send_error(404, "File not found")

        if Path(self.translate_path(path)).is_dir() and not path.endswith("/"):
            return self.redirect(path + "/", parsed.query)

        if self.stamped_html(local):
            return

        if self.command == "HEAD":
            return super().do_HEAD()
        return super().do_GET()

    def redirect(self, path: str, query: str):
        location = path + ("?" + query if query else "")
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def static_file(self, path: str):
        if not any(path.startswith(app + "/") for app in APP_PATHS):
            return None
        if any(part.startswith(".") for part in urllib.parse.unquote(path).split("/")):
            return None
        local = Path(self.translate_path(path)).resolve()
        if local.is_dir():
            local = (local / "index.html").resolve()
        try:
            relative = local.relative_to(Path(DOCROOT).resolve())
        except ValueError:
            return None
        if any(part.startswith(".") for part in relative.parts):
            return None
        return local if local.is_file() else None

    def stamped_html(self, local: Path):
        if local.suffix.lower() not in (".html", ".htm"):
            return False
        body = local.read_bytes()
        marker = b"<head>"
        if marker not in body:
            return False
        api_url = json.dumps(self.public_api_url).replace("<", "\\u003c")
        script = f'<script>window.API_URL=window.BATTLE_API_URL={api_url};</script>'.encode("utf-8")
        body = body.replace(marker, marker + script, 1)
        self.send_response(200)
        self.send_header("Content-Type", self.guess_type(str(local)) or "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        return True

    def send_env(self):
        body = f"API_URL={self.public_api_url}\nBATTLE_API_URL={self.public_api_url}\n".encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def proxy_to_api(self, write_body: bool):
        path = self.path[len(API_PATH_PREFIX):]
        if not path.startswith("/"):
            path = "/" + path
        target = API_URL + path
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) if write_body else None

        request = urllib.request.Request(target, data=body, method=self.command)
        for header in ("Content-Type", "Accept", "X-Init-Data"):
            if self.headers.get(header):
                request.add_header(header, self.headers[header])

        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                self.forward(response.status, response.headers, response.read())
        except urllib.error.HTTPError as error:
            self.forward(error.code, error.headers, error.read())
        except Exception as error:
            payload = json.dumps({"detail": f"dev proxy: api unreachable: {error}"}).encode("utf-8")
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)

    def forward(self, status: int, headers, payload: bytes):
        self.send_response(status)
        for header, value in headers.items():
            if header.lower() not in HOP_BY_HOP:
                self.send_header(header, value)
        content_length = headers.get("Content-Length", "0") if self.command == "HEAD" else str(len(payload))
        self.send_header("Content-Length", content_length)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)


if __name__ == "__main__":
    print(f"dev proxy: docroot={DOCROOT} api={API_URL} prefix={API_PATH_PREFIX} port={PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), DevHandler).serve_forever()
