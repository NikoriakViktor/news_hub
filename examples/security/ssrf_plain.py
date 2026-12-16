"""SSRF на простому Python: «завантажити за URL» без жодного фреймворку.

python ssrf_plain.py — лише стандартна бібліотека. «Внутрішній сервіс» — http.server на 127.0.0.1
(випадковий порт) замість адреси метаданих хмари; у інтернет запитів немає.
"""
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse


class Internal(BaseHTTPRequestHandler):
    """Сервіс «лише для своїх»: відповідає будь-кому, хто до нього дістався."""

    calls = 0

    def do_GET(self) -> None:
        Internal.calls += 1
        body = b"INTERNAL: aws_secret_access_key=..."
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        pass


server = HTTPServer(("127.0.0.1", 0), Internal)
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()


def fetch_preview(url: str) -> str:
    """Версія 1: сервер сам іде за адресою, яку дав користувач."""
    with urllib.request.urlopen(url, timeout=2) as response:
        return response.read(60).decode()


DENY = {"localhost", "127.0.0.1", "169.254.169.254"}


def fetch_preview_checked(url: str) -> str:
    """Версія 2: заборонений список рядків."""
    host = urlparse(url).hostname or ""
    if host in DENY:
        return "заборонено"
    return fetch_preview(url)


print("--- 1. версія 1: будь-який URL")
print("   http://127.0.0.1:<порт>/latest/meta-data/ →", repr(fetch_preview(f"http://127.0.0.1:{port}/latest/meta-data/")))

print("--- 2. версія 2: denylist рядків")
for url in (f"http://127.0.0.1:{port}/", f"http://2130706433:{port}/", f"http://LOCALHOST.:{port}/"):
    shown = url.replace(str(port), "<порт>")
    print(f"   {shown:28} → {fetch_preview_checked(url)!r}")
print("   звернень до внутрішнього сервісу:", Internal.calls)
server.shutdown()
