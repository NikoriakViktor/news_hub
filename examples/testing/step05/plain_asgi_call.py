"""Спершу — простий Python: ASGI-застосунок — це просто async-функція. Розділ «API асинхронно» кроку 5.

Викликаємо FastAPI-застосунок вручну, без HTTP і без httpx: словник scope, функції receive і send.

    cd steps/05_api_testing
    PYTHONPATH=. python ../../examples/testing/step05/plain_asgi_call.py
"""
import asyncio
from typing import Any

from news_hub.api import app


async def call(path: str) -> None:
    scope = {"type": "http", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": b"",
             "headers": [(b"host", b"test")], "client": ("127.0.0.1", 5000), "server": ("test", 80),
             "scheme": "http", "http_version": "1.1", "root_path": "", "asgi": {"version": "3.0"}}
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await app(scope, receive, send)
    status = sent[0]["status"]
    body = b"".join(m.get("body", b"") for m in sent[1:])
    print(f"GET {path} → {status} {body.decode()}")


async def main() -> None:
    await call("/health")
    try:
        await call("/api/news")
    except Exception as error:
        print(f"GET /api/news → {type(error).__name__}: {error}")

asyncio.run(main())
