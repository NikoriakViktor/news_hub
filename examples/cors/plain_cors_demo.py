"""CORS простим Python: сервер на http.server і заголовки Access-Control-* вручну.

    python plain_cors_demo.py

Без FastAPI і без сторонніх пакетів. browser_reads() — та сама перевірка, що в cors_demo.py:
чи віддасть браузер відповідь скрипту зі сторінки іншого джерела.
"""
import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UI = "https://ui.example.com"
EVIL = "https://evil.example"
ALLOWED = {UI}


def browser_reads(headers: dict[str, str], origin: str) -> bool:
    return headers.get("access-control-allow-origin") in ("*", origin)


class NoCors(BaseHTTPRequestHandler):
    """Звичайний JSON-сервер: про CORS не знає нічого."""

    def log_message(self, *args: object) -> None:      # без рядків журналу в демо
        pass

    def send_json(self, status: int, data: object, extra: dict[str, str] | None = None) -> None:
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/api/boom":
            self.send_error(500, "database is down")    # гілка помилки: send_error про CORS не знає
            return
        self.send_json(200, {"user": "olena"}, self.cors_headers())

    def cors_headers(self) -> dict[str, str]:
        return {}


class ManualCors(NoCors):
    """CORS вручну: дозвіл для відомого джерела і відповідь на preflight OPTIONS."""

    def cors_headers(self) -> dict[str, str]:
        origin = self.headers.get("Origin", "")
        return {"Access-Control-Allow-Origin": origin, "Vary": "Origin"} if origin in ALLOWED else {}

    def do_OPTIONS(self) -> None:
        headers = self.cors_headers()
        if headers:
            headers |= {"Access-Control-Allow-Methods": "GET, DELETE",
                        "Access-Control-Allow-Headers": "Authorization"}
        self.send_json(200, {}, headers)


def request(port: int, method: str, path: str, headers: dict[str, str]) -> tuple[int, dict[str, str]]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, headers=headers)
    try:
        with urllib.request.urlopen(req) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}
    except urllib.error.HTTPError as error:
        return error.code, {k.lower(): v for k, v in error.headers.items()}


def serve(handler: type[BaseHTTPRequestHandler]) -> tuple[ThreadingHTTPServer, int]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


def cors_only(headers: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in headers.items() if k.startswith("access-control")}


if __name__ == "__main__":
    print("--- 1. сервер без CORS: запит з іншого джерела")
    server, port = serve(NoCors)
    status, headers = request(port, "GET", "/api/me", {"Origin": UI})
    print(f"{status} заголовки CORS: {cors_only(headers)} | браузер віддасть скрипту: {browser_reads(headers, UI)}")
    server.shutdown()

    print("--- 2. CORS вручну: своє джерело, чуже джерело, preflight")
    server, port = serve(ManualCors)
    for origin in (UI, EVIL):
        status, headers = request(port, "GET", "/api/me", {"Origin": origin})
        print(f"{origin}: {status} браузер віддасть скрипту: {browser_reads(headers, origin)}")
    status, headers = request(port, "OPTIONS", "/api/me", {"Origin": UI, "Access-Control-Request-Method": "DELETE"})
    print(f"OPTIONS з {UI}: {status} {cors_only(headers)}")

    print("--- 3. гілка помилки (send_error): заголовок CORS забули")
    status, headers = request(port, "GET", "/api/boom", {"Origin": UI})
    print(f"{status} браузер віддасть скрипту: {browser_reads(headers, UI)}")
    server.shutdown()
