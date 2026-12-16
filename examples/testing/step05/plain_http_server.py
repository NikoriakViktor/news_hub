"""Спершу — простий Python: свій «сайт» на 127.0.0.1 стандартною бібліотекою. Розділ «Фейк замість моку».

    python plain_http_server.py
"""
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

PAGES = {"/good/": "<p>Новина</p>".encode(), "/broken/": "<p>Новина</p>".encode() + b"<p>\xff</p>"}


class Site(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = PAGES.get(self.path, b"")
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:      # без рядка журналу на кожен запит
        pass


server = HTTPServer(("127.0.0.1", 0), Site)          # порт 0 — будь-який вільний
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}"
print("сервер:", base)

for path in ("/good/", "/broken/"):
    raw = urllib.request.urlopen(base + path).read()
    print(f"{path:9} {len(raw)} байтів", end="  ")
    try:
        print("decode():", raw.decode("utf-8"))
    except UnicodeDecodeError as error:
        print(f"decode(): {type(error).__name__}; decode(errors='replace'): {raw.decode('utf-8', errors='replace')}")
server.shutdown()
