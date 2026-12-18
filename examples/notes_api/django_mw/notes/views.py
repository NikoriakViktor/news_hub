"""View нотаток: список з кешем (як CachedNoteStorage у FastAPI, mw_03_redis_cache), одна нотатка, створення.

Кеш — вбудований у Django: from django.core.cache import cache.
    cache.get(key) / cache.set(key, value, timeout=60) / cache.incr(key)
Скидаємо так само: номер версії в ключі, після запису — +1.
"""
import json
from urllib.parse import urlencode

from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from .middleware import log

NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
    3: {"id": 3, "title": "Подзвонити мамі", "done": True},
}
CACHE_TTL = 60
UTF8 = {"ensure_ascii": False}                   # без цього кирилиця в JSON — \u041a…; FastAPI так не робить


def list_key(search: str, limit: int) -> str:
    version = cache.get_or_set("notes:version", 0)
    return f"notes:list:v{version}:" + urlencode(sorted({"limit": limit, "search": search}.items()))


@require_GET
def health(request):
    log("    view health")
    return JsonResponse({"status": "ok"}, json_dumps_params=UTF8)


@csrf_exempt                                     # API без форм і cookies; у FastAPI CSRF-перевірки немає взагалі
@require_http_methods(["GET", "POST"])
def notes(request):
    if request.method == "POST":
        data = json.loads(request.body)              # у FastAPI: модель NoteCreate перевірила б тіло сама
        if not data.get("title"):
            return JsonResponse({"detail": "title обов'язковий"}, status=422, json_dumps_params=UTF8)
        note_id = max(NOTES) + 1
        NOTES[note_id] = {"id": note_id, "title": data["title"], "done": bool(data.get("done", False))}
        cache.get_or_set("notes:version", 0)          # incr потребує, щоб ключ уже був
        version = cache.incr("notes:version")
        log(f"    view notes (POST): створили {note_id}; cache.incr notes:version → {version}")
        return JsonResponse(NOTES[note_id], status=201, json_dumps_params=UTF8)

    search = request.GET.get("search", "")
    limit = int(request.GET.get("limit", 10))        # у FastAPI: Query(ge=1, le=100) перевірив би сам
    key = list_key(search, limit)
    cached = cache.get(key)
    log(f"    view notes (GET): cache.get {key} → {'є (HIT)' if cached is not None else 'немає (MISS)'}")
    if cached is None:
        cached = [n for n in NOTES.values() if search.lower() in n["title"].lower()][:limit]
        cache.set(key, cached, timeout=CACHE_TTL)
        log(f"    view notes (GET): cache.set {key} timeout={CACHE_TTL}")
    return JsonResponse(cached, safe=False, json_dumps_params=UTF8)


@require_GET
def note_detail(request, note_id: int):
    log(f"    view note_detail(note_id={note_id})")
    if note_id not in NOTES:
        return JsonResponse({"detail": f"Нотатку {note_id} не знайдено"}, status=404, json_dumps_params=UTF8)
    return JsonResponse(NOTES[note_id], json_dumps_params=UTF8)


