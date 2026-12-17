"""Minimal local Git Smart-HTTP server wrapping git-http-backend for Flux testing."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
import subprocess
from urllib.parse import urlparse

GIT_PROJECT_ROOT = os.getenv("GIT_PROJECT_ROOT", "/repos")
GIT_HTTP_BACKEND = "/usr/lib/git-core/git-http-backend"


class GitHttpHandler(BaseHTTPRequestHandler):
    def _handle(self) -> None:
        parsed = urlparse(self.path)
        content_len = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(content_len) if content_len > 0 else b""
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "GIT_PROJECT_ROOT": GIT_PROJECT_ROOT,
            "GIT_HTTP_EXPORT_ALL": "1",
            "REQUEST_METHOD": self.command,
            "PATH_INFO": parsed.path,
            "QUERY_STRING": parsed.query,
            "CONTENT_TYPE": self.headers.get("Content-Type", ""),
            "CONTENT_LENGTH": str(len(body)),
            "REMOTE_ADDR": self.client_address[0],
        }
        proc = subprocess.run(
            [GIT_HTTP_BACKEND], input=body, env=env, capture_output=True, check=False
        )
        raw = proc.stdout
        header_bytes, _, payload = raw.partition(b"\r\n\r\n")
        if not payload and b"\n\n" in raw:
            header_bytes, _, payload = raw.partition(b"\n\n")
        status = 200
        headers = []
        for line in header_bytes.decode("utf-8", errors="replace").splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                if k.strip().lower() == "status":
                    status = int(v.strip().split()[0])
                else:
                    headers.append((k.strip(), v.strip()))
        self.send_response(status)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        self._handle()

    def do_POST(self):
        self._handle()


if __name__ == "__main__":
    os.makedirs(GIT_PROJECT_ROOT, exist_ok=True)
    ThreadingHTTPServer(("0.0.0.0", 8080), GitHttpHandler).serve_forever()
