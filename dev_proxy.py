#!/usr/bin/env python3
"""Дев-стенд: статика mini app и API с одного origin, поэтому CORS не участвует.

Отвечает за:
  /.env      — API_URL = публичный origin этого же туннеля;
  HTML       — туда же вставляется window.API_URL, потому что бесплатные туннели
               подменяют ответные запросы фронтенда своей страницей-предупреждением,
               и fetch('/.env') до конфигурации не доходит;
  /api/...   — прокси в контейнер api;
  остальное  — файлы из DOCROOT, а если файла нет — прокси в api.
"""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import urllib.error
import urllib.request
import os

DOCROOT = os.environ.get("DOCROOT", "/app")
API_URL = os.environ.get("API_URL", "http://api:8000").rstrip("/")
PORT = int(os.environ.get("PORT", "5173"))
API_PATH_PREFIX = os.environ.get("API_PATH_PREFIX", "/api")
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

    def route(self, write_body: bool):
        path = self.path.split("?", 1)[0]

        if path == "/.env":
            return self.send_env()

        if path.startswith(API_PATH_PREFIX) or not self.static_file(path):
            return self.proxy_to_api(write_body)

        if write_body:
            return self.send_error(405, "Method Not Allowed")

        if self.command == "HEAD":
            return super().do_HEAD()

        origin = self.public_origin
        if origin and self.stamped_html(path, origin) is not None:
            return

        return super().do_GET()

    def static_file(self, path: str):
        local = Path(self.translate_path(path))
        if local.is_dir():
            local = local / "index.html"
        return local if local.is_file() else None

    def stamped_html(self, path: str, origin: str):
        """Отдаёт HTML с уже проставленным origin: запрос /.env из WebView ненадёжен."""
        local = self.static_file(path)
        if local is None or local.suffix.lower() not in (".html", ".htm"):
            return None
        body = local.read_bytes()
        marker = b"<head>"
        if marker not in body:
            return None
        script = f'<script>window.API_URL={json.dumps(origin)};</script>'.encode("utf-8")
        body = body.replace(marker, marker + script, 1)
        self.send_response(200)
        self.send_header("Content-Type", self.guess_type(str(local))[0] or "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return body

    def send_env(self):
        body = f"API_URL={self.public_origin}\n".encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def proxy_to_api(self, write_body: bool):
        target = API_URL + self.path[len(API_PATH_PREFIX):] if self.path.startswith(API_PATH_PREFIX) else API_URL + self.path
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
            payload = f'{{"detail":"dev proxy: api unreachable: {error}"}}'.encode("utf-8")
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
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)


if __name__ == "__main__":
    print(f"dev proxy: docroot={DOCROOT} api={API_URL} prefix={API_PATH_PREFIX} port={PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), DevHandler).serve_forever()
