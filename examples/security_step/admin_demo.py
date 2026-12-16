"""Адмін і JWT кроку 8: bcrypt, три стани налаштувань, токен, require_admin, ліміти входу, заголовки.

python admin_demo.py — пароль і JWT_SECRET генеруються тут; застосунок — TestClient, база в пам'яті.
"""
import base64
import json
import secrets
import time
import warnings
from datetime import datetime, timedelta, timezone

import jwt

from _step import open_api, title
from news_hub import middleware
from news_hub.security import (AdminSettings, create_access_token, decode_token, hash_password,
                               load_admin_settings, verify_password)

title("bcrypt")
h = hash_password("пароль", rounds=12)
print(h[:7], len(h))
t = time.perf_counter(); verify_password("пароль", h); print(f"verify rounds=12: {time.perf_counter() - t:.3f} s")
h4 = hash_password("пароль", rounds=4)
t = time.perf_counter(); verify_password("пароль", h4); print(f"verify rounds=4: {time.perf_counter() - t:.4f} s")
print("same password, different hashes:", hash_password("пароль", rounds=4) != h4)
print("100 × 'я':", verify_password("я" * 100, h4))
try:
    hash_password("я" * 37)
except ValueError as error:
    print("ValueError:", error)

title("секрет за замовчуванням зі шаблону")
DEFAULT = "change-me-in-production"
print("validate() пропускає:", bool(DEFAULT))
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    exp = datetime.now(timezone.utc) + timedelta(minutes=5)
    forged = jwt.encode({"sub": "admin", "role": "admin", "exp": exp}, DEFAULT, algorithm="HS256")
    payload = jwt.decode(forged, DEFAULT, algorithms=["HS256"])
print("підроблений токен приймається:", {k: payload[k] for k in ("sub", "role")})
for w in caught:
    print(f"{w.category.__name__}: {w.message}")

title("load_admin_settings: три стани")
PASSWORD = secrets.token_urlsafe(12)
HASH = hash_password(PASSWORD, rounds=4)
SECRET = secrets.token_urlsafe(48)
for label, env in [("нічого не задано", {}),
                   ("секрет зі шаблону", {"JWT_SECRET": DEFAULT, "ADMIN_PASSWORD_HASH": HASH}),
                   ("пароль замість хешу", {"JWT_SECRET": SECRET, "ADMIN_PASSWORD_HASH": PASSWORD}),
                   ("усе добре", {"JWT_SECRET": SECRET, "ADMIN_PASSWORD_HASH": HASH})]:
    try:
        result = load_admin_settings(env)
        print(f"{label:22} → {None if result is None else type(result).__name__}")
    except RuntimeError as error:
        print(f"{label:22} → RuntimeError: {error}")

title("анатомія токена")
settings = AdminSettings(jwt_secret=SECRET, username="admin", password_hash=HASH)
token = create_access_token(settings, "admin")
head, body, sig = token.split(".")
pad = lambda s: s + "=" * (-len(s) % 4)  # noqa: E731
claims = json.loads(base64.urlsafe_b64decode(pad(body)))
print("header :", json.loads(base64.urlsafe_b64decode(pad(head))))
print("payload keys:", list(claims), "exp-iat =", claims["exp"] - claims["iat"])
print("signature length:", len(sig))

title("годинники розходяться: leeway 10 с")
for shift in (timedelta(seconds=3), timedelta(minutes=5)):
    future = create_access_token(settings, "admin", now=datetime.now(timezone.utc) + shift)
    try:
        print(f"токен «з майбутнього» +{shift}: прийнято, sub =", decode_token(settings, future)["sub"])
    except jwt.InvalidTokenError as error:
        print(f"токен «з майбутнього» +{shift}: {type(error).__name__}: {error}")

ENV = {"JWT_SECRET": SECRET, "ADMIN_USERNAME": "admin", "ADMIN_PASSWORD_HASH": HASH}

title("без налаштувань адміна")
with open_api(clear=("JWT_SECRET", "ADMIN_PASSWORD_HASH")) as api:
    r = api.delete("/api/news")
    print(r.status_code, r.json())
    print("GET /api/news:", api.get("/api/news").status_code)
    from news_hub.api import MAX_BODY_SIZE
    big = {"title": "Гривня " + "x" * MAX_BODY_SIZE, "url": "https://www.rbc.ua/ukr/news/hryvnia-1.html"}
    r = api.post("/api/news", json=big)
    print("POST /api/news, тіло > 1 МіБ, без токена ->", r.status_code, repr(r.text))
    r = api.post("/api/news", json={"title": "Гривня зміцнилась", "url": "https://www.rbc.ua/ukr/news/hryvnia-1.html"})
    print("POST /api/news, мале тіло, без токена    ->", r.status_code, r.json())

with open_api(ENV) as api:
    title("1. без токена")
    r = api.delete("/api/news")
    print(r.status_code, r.headers.get("www-authenticate"), r.json())
    title("2. неправильний пароль / чуже ім'я")
    for u, p in (("admin", "guess"), ("root", PASSWORD)):
        r = api.post("/api/admin/token", json={"username": u, "password": p})
        print(r.status_code, r.json())
    title("3. вхід")
    r = api.post("/api/admin/token", json={"username": "admin", "password": PASSWORD})
    body_json = r.json()
    print(r.status_code, {**body_json, "access_token": body_json["access_token"][:16] + "…"},
          "Cache-Control:", r.headers.get("cache-control"))
    H = {"Authorization": f"Bearer {body_json['access_token']}"}
    title("4. з токеном")
    r = api.post("/api/scrape", json={"source": "snapshot"}, headers=H)
    print(r.status_code, {k: r.json()[k] for k in ("news_saved", "news_total")})
    r = api.delete("/api/news", headers=H)
    print(r.status_code, r.json())

    title("підробки й чужі ролі на DELETE /api/news")
    now = datetime.now(timezone.utc)
    claims = {"sub": "admin", "role": "admin", "exp": now + timedelta(minutes=5)}
    b64 = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    h0, _, s0 = body_json["access_token"].split(".")
    cases = {
        "alg none": f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64({'sub': 'admin', 'role': 'admin', 'exp': int(claims['exp'].timestamp())})}.",
        "expired": create_access_token(settings, "admin", now=now - timedelta(hours=1)),
        "changed payload": f"{h0}.{b64({'sub': 'hacker', 'role': 'admin', 'exp': int(claims['exp'].timestamp())})}.{s0}",
        "role user": jwt.encode({**claims, "role": "user"}, SECRET, algorithm="HS256"),
        "no exp": jwt.encode({"sub": "admin", "role": "admin"}, SECRET, algorithm="HS256"),
    }
    for label, tok in cases.items():
        r = api.delete("/api/news", headers={"Authorization": f"Bearer {tok}"})
        print(f"{label}: {r.status_code} {r.json()}")

    title("закриті операції в /openapi.json")
    spec = api.get("/openapi.json").json()
    print(spec["components"]["securitySchemes"])
    locked = sorted(f"{m.upper()} {p}" for p, ops in spec["paths"].items() for m, op in ops.items()
                    if op.get("security"))
    print("закритих операцій:", len(locked))
    for op in locked:
        print("  ", op)

    title("заголовки безпеки")
    for method, path in (("GET", "/api/news"), ("GET", "/api/news/999999"), ("DELETE", "/api/news"), ("GET", "/docs")):
        r = api.request(method, path)
        print(f"{method} {path} → {r.status_code}")
        for name in ("x-content-type-options", "x-frame-options", "referrer-policy",
                     "cross-origin-opener-policy", "content-security-policy"):
            print(f"    {name}: {r.headers.get(name, '—')}")

with open_api(ENV) as api:
    title("ліміт входу: одна адреса")
    codes = [api.post("/api/admin/token", json={"username": "admin", "password": "guess"}) for _ in range(7)]
    print([r.status_code for r in codes])
    last = codes[5]
    print(last.status_code, last.json(), "Retry-After:", last.headers.get("retry-after"),
          "X-RateLimit-Limit:", last.headers.get("x-ratelimit-limit"))

with open_api(ENV) as api:
    title("«тисяча адрес»: ліміт на адресу знято, лишається лічильник на ім'я")
    middleware.LIMITS["login"] = (1000, 300)
    fails = [api.post("/api/admin/token", json={"username": "admin", "password": f"guess{i}"}).status_code
             for i in range(20)]
    print("20 невдалих:", sorted(set(fails)), "×", len(fails))
    r = api.post("/api/admin/token", json={"username": "admin", "password": PASSWORD})
    print(r.status_code, r.json(), "Retry-After:", r.headers.get("retry-after"))
    print("ADMIN:", api.post("/api/admin/token", json={"username": "ADMIN", "password": PASSWORD}).status_code)
    r = api.post("/api/admin/token", json={"username": "editor", "password": "guess"})
    print("editor:", r.status_code, r.json())
    from news_hub.api import app
    keys = api.portal.call(app.state.redis.keys, "login:fail:*")
    print("ключі в Redis:", sorted(keys))
