"""Локальний сервер демо-стрічки: віддає папку site/ на 127.0.0.1.

Як `python -m http.server`, плюс дві речі, які видно в DevTools → Network:
- сторінка ставить cookie демо-сесії (щоб було видно, що «Copy as cURL» її копіює);
- JSON має `Cache-Control: max-age=60`.

Запуск вручну: python demo_server.py  →  http://127.0.0.1:8765/
"""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SITE = Path(__file__).parent / "site"


class DemoHandler(SimpleHTTPRequestHandler):
    def end_headers(self) -> None:
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self.send_header("Set-Cookie", "demo_session=dmytro-demo-123; Path=/; HttpOnly; SameSite=Lax")
            self.send_header("Cache-Control", "no-cache")
        elif path.endswith(".json"):
            self.send_header("Cache-Control", "max-age=60")
        super().end_headers()

    def log_message(self, format: str, *args: object) -> None:  # тихо в прикладах
        pass


@contextlib.contextmanager
def serve(port: int = 8765) -> Iterator[str]:
    """Запускає сервер у фоновому потоці; повертає базову адресу. port=0 — будь-який вільний (для тестів)."""
    handler = partial(DemoHandler, directory=str(SITE))
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    with serve() as url:
        print("Демо-стрічка:", url, "(Ctrl+C — зупинити)")
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
