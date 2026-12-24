"""WebSocket з нуля: опитування на простому Python, найпростіший WebSocket у FastAPI, сервер пише сам.

    pip install -r requirements.txt
    python ws_basics_demo.py

Мережі немає: частина 1 — лише стандартна бібліотека (asyncio), частини 2–3 — TestClient FastAPI,
який проганяє WebSocket через увесь стек FastAPI/Starlette без сервера.
Розбір — сторінка книги «WebSocket у FastAPI» (Частина IX), продовження — ws_app.py і ws_demo.py.
"""
import asyncio
import time
from typing import Annotated

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.testclient import TestClient

# --- 1. простий Python: клієнт питає сервер щоразу знову ---------------------------------------

MESSAGES: list[str] = []          # «сервер»: список повідомлень чату


async def taras_writes() -> None:
    await asyncio.sleep(0.35)     # Тарас пише через 0.35 с після старту
    MESSAGES.append("Тарас: Привіт")
    print(f"   t={time.perf_counter() - START:.2f} с  Тарас надіслав повідомлення")


def get_messages(after: int) -> list[str]:
    """Те, що робив би GET /messages?after=N: повернути все, що з'явилось після N."""
    return MESSAGES[after:]


async def olena_polls(interval: float, duration: float) -> None:
    requests = empty = 0
    seen = 0
    while time.perf_counter() - START < duration:
        requests += 1
        new = get_messages(seen)
        if new:
            seen += len(new)
            print(f"   t={time.perf_counter() - START:.2f} с  Олена побачила {new}")
        else:
            empty += 1
        await asyncio.sleep(interval)
    print(f"   запитів: {requests}, з них порожніх: {empty}")


async def plain_python() -> None:
    global START
    print("--- 1. простий Python: Олена питає сервер кожні 0.3 с упродовж 1.5 с")
    START = time.perf_counter()
    await asyncio.gather(taras_writes(), olena_polls(interval=0.3, duration=1.5))


START = 0.0

# --- 2. найпростіший WebSocket у FastAPI -----------------------------------------------------

app = FastAPI()
LOG: list[str] = []


@app.websocket("/ws/echo")
async def echo(websocket: WebSocket) -> None:
    await websocket.accept()                                   # відповісти на рукостискання: «так, переходимо»
    LOG.append("accept")
    try:
        while True:
            text = await websocket.receive_text()              # чекати наступного повідомлення клієнта
            LOG.append(f"отримав {text!r}")
            await websocket.send_text(f"ехо: {text}")          # відповісти в те саме з'єднання
    except WebSocketDisconnect as error:                       # клієнт закрив з'єднання
        LOG.append(f"клієнт пішов, код {error.code}")


# --- 3. сервер пише сам, а параметри — як у звичайному маршруті ------------------------------

@app.websocket("/ws/rooms/{room}")
async def room_feed(websocket: WebSocket, room: str, limit: Annotated[int, Query(ge=1, le=10)] = 3) -> None:
    await websocket.accept()
    for number in range(1, limit + 1):                        # клієнт нічого не просить — сервер пише сам
        await websocket.send_json({"room": room, "event": number})
    await websocket.close(code=1000)                          # 1000 — нормальне закриття


def fastapi_demo() -> None:
    client = TestClient(app)

    print("--- 2. найпростіший WebSocket: ехо")
    with client.websocket_connect("/ws/echo") as ws:
        for text in ["привіт", "як справи?"]:
            ws.send_text(text)
            print(f"   надіслали {text!r:<14} → отримали {ws.receive_text()!r}")
    print(f"   журнал сервера: {LOG}")

    response = client.get("/ws/echo")
    print(f"   звичайний GET на /ws/echo → {response.status_code}")

    print("--- 3. сервер пише сам; шлях і Query перевіряються, як у HTTP")
    with client.websocket_connect("/ws/rooms/newsroom?limit=2") as ws:
        print(f"   отримали: {ws.receive_json()}")
        print(f"   отримали: {ws.receive_json()}")
        try:
            ws.receive_json()
        except WebSocketDisconnect as error:
            print(f"   далі: WebSocketDisconnect, код {error.code}")
    try:
        with client.websocket_connect("/ws/rooms/newsroom?limit=99"):
            pass
    except WebSocketDisconnect as error:
        print(f"   limit=99 → WebSocketDisconnect, код {error.code}")


if __name__ == "__main__":
    asyncio.run(plain_python())
    fastapi_demo()
