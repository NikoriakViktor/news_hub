"""Deep Dive: один справжній запуск фінальної версії (steps/12_ci_cd) і журнал усіх запитів.

    docker run -d --rm --name trace-redis -p 127.0.0.1:6391:6379 redis:7-alpine
    cd steps/12_ci_cd
    pip install -r requirements-dev.txt
    python ../../examples/deep_dive/trace_run.py            # REDIS_URL=redis://127.0.0.1:6391/0 за замовчуванням

Що робить:
1. чиста SQLite-база у тимчасовій папці + `alembic upgrade head`;
2. uvicorn з фінальним застосунком в окремому процесі, з журналом SQL (логер sqlalchemy.engine);
3. запити t00…t27 — по одному на кожну гілку, яку варто побачити (кеш, 404, 422, 409, LLM, фонові задачі,
   401/429, підписаний webhook, бот як клієнт API, WebSocket);
4. ключі Redis з TTL після всіх запитів і журнал сервера.
LLM — FakeLLM (`LLM_PROVIDER=fake`), пошук у мережі вимкнено (`WEB_SEARCH=off`): мережа не потрібна.
"""
import asyncio
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import websockets
from redis.asyncio import Redis

STEP = Path.cwd()                      # steps/12_ci_cd
sys.path.insert(0, str(STEP))

from news_hub.bot.client import NewsHubClient                      # noqa: E402
from news_hub.security import TokenSigner, hash_password, load_admin_settings   # noqa: E402
from news_hub.webhooks import sign                                 # noqa: E402

PORT = 8763
BASE = f"http://127.0.0.1:{PORT}"
PASSWORD = "trace-password"
RUNNER = """
import logging, sys
import uvicorn
handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S"))
sql = logging.getLogger("sqlalchemy.engine.Engine")
sql.addHandler(handler); sql.setLevel(logging.INFO); sql.propagate = False
uvicorn.run("news_hub.api:app", host="127.0.0.1", port=PORT)
"""


def show(rid: str, response: httpx.Response, *headers: str, body: int = 160) -> None:
    picked = " ".join(f"{h}={response.headers[h]}" for h in headers if h in response.headers)
    text = response.text.replace("\n", " ")
    print(f"{rid:6} {response.request.method:6} {response.request.url.raw_path.decode():40} "
          f"→ {response.status_code} {picked}\n       {text[:body]}")


async def requests(env: dict[str, str]) -> None:
    async with httpx.AsyncClient(base_url=BASE, timeout=10) as c:
        def h(rid: str, token: str | None = None) -> dict[str, str]:
            return {"X-Request-ID": rid} | ({"Authorization": f"Bearer {token}"} if token else {})

        show("t00", await c.get("/health/ready", headers=h("t00")))
        show("t01", await c.get("/api/news?limit=2", headers=h("t01")), "x-cache")
        r = await c.post("/api/admin/token", headers=h("t02"), json={"username": "admin", "password": PASSWORD})
        show("t02", r, "cache-control", body=40)
        token = r.json()["access_token"]

        live: list[str] = []
        async def listen() -> None:
            async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws/news") as ws:
                while len(live) < 1:
                    message = json.loads(await ws.recv())
                    if message["type"] == "news":
                        live.append(f"type=news items={len(message['items'])} "
                                    f"first={json.dumps(message['items'][0], ensure_ascii=False)[:120]}")
        listener = asyncio.create_task(listen())
        await asyncio.sleep(0.5)

        show("t03", await c.post("/api/scrape", headers=h("t03", token), json={"source": "snapshot"}),
             "x-ratelimit-remaining")
        await asyncio.wait_for(listener, 10)
        print("ws     /ws/news —", live[0])
        show("t04", await c.get("/api/news?limit=2", headers=h("t04")), "x-cache", "x-process-time")
        show("t05", await c.get("/api/news?limit=2", headers=h("t05")), "x-cache", "x-process-time")
        r = await c.patch("/api/news/1", headers=h("t06", token), json={"category": "Політика"})
        print("t06 headers:", {k: v for k, v in r.headers.items()})
        show("t06", r)
        show("t07", await c.get("/api/news?limit=2", headers=h("t07")), "x-cache")
        show("t08", await c.get("/api/news/99999", headers=h("t08")))
        show("t09", await c.get("/api/news?limit=0", headers=h("t09")), body=300)
        first = (await c.get("/api/news/1")).json()
        show("t10", await c.post("/api/news", headers=h("t10", token),
                                 json={k: first[k] for k in ("url", "title", "source", "lang", "category")}))
        show("t11", await c.post("/api/news/2/analyze", headers=h("t11", token)), "x-ratelimit-remaining",
             body=400)
        show("t12", await c.post("/api/news/2/analyze", headers=h("t12", token)), body=60)
        r = await c.post("/api/scrape/jobs", headers=h("t13", token), json={"source": "snapshot"})
        show("t13", r)
        await asyncio.sleep(1.5)
        show("t14", await c.get(f"/api/scrape/jobs/{r.json()['job_id']}", headers=h("t14", token)), body=300)
        show("t15", await c.post("/api/scrape", headers=h("t15"), json={"source": "snapshot"}),
             "x-ratelimit-remaining")
        show("t16", await c.post("/api/scrape", headers=h("t16", "abc.def.ghi"), json={"source": "snapshot"}),
             "x-ratelimit-remaining")
        show("t17", await c.post("/api/scrape", headers=h("t17", token), json={"source": "snapshot"}),
             "x-ratelimit-remaining")
        show("t18", await c.post("/api/scrape", headers=h("t18", token), json={"source": "snapshot"}),
             "retry-after")

        secret = env["WEBHOOK_SECRET"].encode()
        body = json.dumps({"source": "snapshot"}).encode()
        def signed(rid: str, ts: int) -> dict[str, str]:
            return h(rid) | {"Content-Type": "application/json", "X-Webhook-Timestamp": str(ts),
                             "X-Webhook-Delivery": "dd0123456789abcd",
                             "X-Webhook-Signature": sign(secret, ts, "dd0123456789abcd", body)}
        ts = int(time.time())
        show("t19", await c.post("/api/webhooks/scrape", headers=signed("t19", ts), content=body))
        show("t20", await c.post("/api/webhooks/scrape", headers=signed("t20", ts), content=body))
        await asyncio.sleep(3)
        show("t21", await c.post("/api/webhooks/scrape", headers=signed("t21", int(time.time())), content=body))
        for n in (1, 2):
            show(f"t22-{n}", await c.post("/api/admin/token", headers=h(f"t22-{n}"),
                                          json={"username": "admin", "password": "wrong"}))

        show("t23", await c.get("/api/features", headers=h("t23")))
        show("t24", await c.get("/api/events/top?limit=2", headers=h("t24")), body=260)
        show("t25", await c.get("/api/subscriptions/1001", headers=h("t25", token)))

    # бот — клієнт API: той самий NewsHubClient, що в боті (polling — по HTTP, webhook — через ASGITransport)
    admin = load_admin_settings(env)
    assert admin is not None
    bot_api = NewsHubClient(BASE, TokenSigner(admin))
    user = bot_api.for_user(1001)
    print("t26    бот: subscribe(1001, 'бюджет') →", await user.subscribe(1001, "бюджет"))
    print("t27    бот: subscriptions(1001) →", await user.subscriptions(1001))
    await bot_api.aclose()


async def redis_keys(url: str) -> None:
    redis = Redis.from_url(url, decode_responses=True)
    for key in sorted([k async for k in redis.scan_iter("*")]):
        kind, ttl = await redis.type(key), await redis.ttl(key)
        print(f"{key} type={kind} ttl={ttl}")
    for key in sorted([k async for k in redis.scan_iter("job:*")])[:1]:
        print(f"HGETALL {key}:", await redis.hgetall(key))
    print("GET news:version:", await redis.get("news:version"))
    await redis.aclose()


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="trace_"))
    env = os.environ | {
        "DATABASE_URL": f"sqlite+aiosqlite:///{tmp / 'trace.db'}", "LLM_PROVIDER": "fake",
        "REDIS_URL": os.getenv("REDIS_URL", "redis://127.0.0.1:6391/0"), "WEB_SEARCH": "off",
        "ADMIN_PASSWORD_HASH": hash_password(PASSWORD), "JWT_SECRET": secrets.token_urlsafe(48),
        "WEBHOOK_SECRET": secrets.token_urlsafe(48), "SCRAPE_INTERVAL_MINUTES": "0", "PYTHONPATH": str(STEP),
    }
    asyncio.run(_flush(env["REDIS_URL"]))
    print(subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, cwd=STEP,
                         capture_output=True, text=True).stderr)
    log = (tmp / "server.log").open("w")
    server = subprocess.Popen([sys.executable, "-c", RUNNER.replace("PORT", str(PORT))], env=env, cwd=STEP,
                              stdout=log, stderr=subprocess.STDOUT)
    try:
        for _ in range(50):
            try:
                httpx.get(f"{BASE}/health", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        asyncio.run(requests(env))
        time.sleep(1)
        print("\n--- Redis ---")
        asyncio.run(redis_keys(env["REDIS_URL"]))
    finally:
        server.terminate()
        server.wait(10)
        log.close()
    print("\n--- журнал сервера ---")
    print((tmp / "server.log").read_text())


async def _flush(url: str) -> None:
    redis = Redis.from_url(url)
    await redis.flushdb()
    await redis.aclose()


if __name__ == "__main__":
    main()
