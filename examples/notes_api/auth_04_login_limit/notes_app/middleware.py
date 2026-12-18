"""Middleware: код, який FastAPI виконує для КОЖНОГО запиту — до ендпоінта і після нього.

Схема одного middleware:

    async def назва(request, call_next):
        ...                                   ДО: запит ще не дійшов до ендпоінта
        response = await call_next(request)   передати далі: наступний middleware → … → ендпоінт
        ...                                   ПІСЛЯ: відповідь уже є, можна дописати заголовки
        return response

Тут два middleware:
    add_process_time   скільки тривала обробка → заголовок X-Process-Time
    add_request_id     номер запиту → заголовок X-Request-ID (свій або від клієнта)

Django — те саме, але класом і списком MIDDLEWARE у settings.py:

    class ProcessTimeMiddleware:
        def __init__(self, get_response):        # один раз під час старту
            self.get_response = get_response
        def __call__(self, request):              # на кожен запит
            start = time.perf_counter()           # ДО
            response = self.get_response(request) # передати далі (як call_next)
            response["X-Process-Time"] = ...      # ПІСЛЯ
            return response
"""
import time
import uuid

from fastapi import Request, Response

from .request_log import log_layer


async def add_process_time(request: Request, call_next) -> Response:
    """Заголовок X-Process-Time: скільки мілісекунд сервер обробляв запит (без мережі)."""
    log_layer("middleware add_process_time: ДО — запускаємо секундомір")
    start = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - start) * 1000
    response.headers["X-Process-Time"] = f"{ms:.1f}ms"
    log_layer(f"middleware add_process_time: ПІСЛЯ — {ms:.1f} мс, дописали X-Process-Time")
    return response


async def add_request_id(request: Request, call_next) -> Response:
    """Заголовок X-Request-ID: номер запиту, щоб знайти його в логах. Якщо клієнт надіслав свій — беремо його."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:8]
    request.state.request_id = request_id         # ендпоінт і залежності можуть прочитати request.state.request_id
    log_layer(f"middleware add_request_id: ДО — номер запиту {request_id}")
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    log_layer("middleware add_request_id: ПІСЛЯ — дописали X-Request-ID")
    return response
