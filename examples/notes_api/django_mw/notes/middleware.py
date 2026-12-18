"""Ті самі три middleware, що у FastAPI (mw_01_middleware), — у стилі Django: клас з __init__ і __call__.

    FastAPI                                   Django
    async def mw(request, call_next):         class Mw:
                                                  def __init__(self, get_response): ...   один раз під час старту
        ... ДО                                    def __call__(self, request):            на кожен запит
        response = await call_next(request)          ... ДО
        ... ПІСЛЯ                                    response = self.get_response(request)
        return response                              ... ПІСЛЯ
                                                     return response

Чого у FastAPI немає: process_view — Django викликає його, коли вже знає, яка view обробить запит
(у FastAPI middleware маршрут ще невідомий — його шукають уже всередині call_next).
"""
import time
import uuid


def log(line: str) -> None:
    print(line, flush=True)


class RequestLogMiddleware:
    """──► що прийшло, ◄── що пішло назад; process_view — яку view викличе Django."""

    def __init__(self, get_response):
        self.get_response = get_response
        log("  middleware RequestLogMiddleware: __init__ — один раз під час старту")

    def __call__(self, request):
        body = request.body.decode() if request.body else ""
        log(f"\n──► {request.method} {request.get_full_path()}" + (f"   тіло: {body}" if body else ""))
        start = time.perf_counter()
        response = self.get_response(request)
        ms = (time.perf_counter() - start) * 1000
        log(f"◄── {response.status_code} {request.method} {request.get_full_path()} · {ms:.1f} мс")
        return response

    def process_view(self, request, view_func, view_args, view_kwargs):
        """Викликається ПІСЛЯ всіх __call__-ДО, перед самою view. None — продовжити як звичайно."""
        log(f"  middleware RequestLogMiddleware.process_view: далі буде view {view_func.__name__}{view_kwargs or ''}")
        return None


class RequestIdMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:8]
        request.request_id = request_id               # у FastAPI: request.state.request_id
        log(f"  middleware RequestIdMiddleware: ДО — номер запиту {request_id}")
        response = self.get_response(request)
        response["X-Request-ID"] = request_id         # у FastAPI: response.headers["X-Request-ID"]
        log("  middleware RequestIdMiddleware: ПІСЛЯ — дописали X-Request-ID")
        return response


class ProcessTimeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        log("  middleware ProcessTimeMiddleware: ДО — запускаємо секундомір")
        start = time.perf_counter()
        response = self.get_response(request)
        ms = (time.perf_counter() - start) * 1000
        response["X-Process-Time"] = f"{ms:.1f}ms"
        log(f"  middleware ProcessTimeMiddleware: ПІСЛЯ — {ms:.1f} мс, дописали X-Process-Time")
        return response


