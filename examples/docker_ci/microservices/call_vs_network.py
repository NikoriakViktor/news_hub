"""Виклик функції проти виклику по мережі — лише стандартна бібліотека.

    python microservices/call_vs_network.py

Та сама функція «підсумуй новину» викликається двічі: як звичайна функція в процесі
і як «мікросервіс» — HTTP-сервер (http.server) у сусідньому потоці, до якого ходимо urllib.
Мережа тут лише локальна (127.0.0.1), тобто найшвидша з можливих.
Далі — три речі, яких у виклику функції не буває: сервіс не запущено, сервіс завис,
і доступність, що множиться.
"""
import json
import socket
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HANG_SECONDS = 0.0                          # сценарій «сервіс завис» змінює це значення


def summarize(title: str) -> dict[str, object]:
    """Бізнес-логіка: та сама в обох варіантах."""
    return {"title": title, "words": len(title.split())}


class SummaryHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        time.sleep(HANG_SECONDS)
        body = json.dumps(summarize("Курс гривні стабільний")).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:   # не засмічувати вивід
        pass


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call_service(port: int, timeout: float = 2.0) -> dict[str, object]:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/summary", timeout=timeout) as response:
        return json.loads(response.read())


def measure(label: str, fn, n: int) -> None:  # type: ignore[no-untyped-def]
    start = time.perf_counter()
    for _ in range(n):
        result = fn()
    per_call = (time.perf_counter() - start) / n
    print(f"{label:<34} {per_call * 1e6:>10.1f} мкс на виклик   → {result}")


def main() -> None:
    global HANG_SECONDS
    port = free_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), SummaryHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    print("--- 1. той самий результат, різна ціна")
    measure("виклик функції", lambda: summarize("Курс гривні стабільний"), 10_000)
    measure("HTTP до сервісу на 127.0.0.1", lambda: call_service(port), 200)

    print("--- 2. сервіс не запущено")
    dead_port = free_port()
    try:
        call_service(dead_port)
    except urllib.error.URLError as exc:
        print("   URLError:", exc.reason)

    print("--- 3. сервіс завис (відповідає за 3 с), тайм-аут клієнта 0.5 с")
    HANG_SECONDS = 3.0
    start = time.perf_counter()
    try:
        call_service(port, timeout=0.5)
    except TimeoutError as exc:
        print(f"   TimeoutError: {exc} — через {time.perf_counter() - start:.2f} с")
    HANG_SECONDS = 0.0

    print("--- 4. доступність ланцюга: кожен сервіс 99.9 %")
    for n in (1, 3, 5, 10):
        ok = 0.999**n
        print(f"   {n:>2} сервісів поспіль: {ok * 100:.2f} %, простою на рік ≈ {(1 - ok) * 365 * 24:.0f} год")

    server.shutdown()


if __name__ == "__main__":
    main()
