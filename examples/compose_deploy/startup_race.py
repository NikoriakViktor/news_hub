"""«Запущено» ≠ «готово» — лише стандартна бібліотека.

    python examples/compose_deploy/startup_race.py

Сервер-«база» стартує одразу, але приймати з'єднання починає через 2 с (як PostgreSQL у контейнері).
Клієнт-«API» підключається:
  1) одразу після старту — як `depends_on: [db]` (service_started);
  2) після того, як перевірка готовності пройшла, — як `condition: service_healthy`.
"""
import socket
import threading
import time

PORT = 54329
START = time.perf_counter()


def t() -> str:
    return f"t={time.perf_counter() - START:4.1f} с"


def database(delay: float) -> None:
    print(f"{t()}  база: процес запущено, готуюсь…")
    time.sleep(delay)                                     # ініціалізація: файли, журнал, конфіг
    server = socket.create_server(("127.0.0.1", PORT))
    print(f"{t()}  база: приймаю з'єднання")
    for _ in range(2):
        conn, _ = server.accept()
        conn.sendall(b"ok")
        conn.close()
    server.close()


def connect() -> str:
    with socket.create_connection(("127.0.0.1", PORT), timeout=1) as conn:
        return conn.recv(2).decode()


def healthy(retries: int = 10, interval: float = 0.5) -> bool:
    """Як healthcheck: пробувати з'єднатися кожні interval секунд, не більше retries разів."""
    for attempt in range(1, retries + 1):
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=1).close()
            print(f"{t()}  healthcheck: спроба {attempt} — healthy")
            return True
        except ConnectionRefusedError:
            print(f"{t()}  healthcheck: спроба {attempt} — ще ні")
            time.sleep(interval)
    return False


threading.Thread(target=database, args=(2.0,), daemon=True).start()
time.sleep(0.1)

print("--- 1. service_started: API стартує, щойно процес бази існує")
try:
    print(f"{t()}  api: база відповіла {connect()!r}")
except ConnectionRefusedError as error:
    print(f"{t()}  api: {type(error).__name__}: {error}")

print("--- 2. service_healthy: спершу дочекатися перевірки готовності")
if healthy():
    print(f"{t()}  api: база відповіла {connect()!r}")
