"""httpx.AsyncClient + ASGITransport без lifespan і з ним. Розділ «API асинхронно» кроку 5.

    cd steps/05_api_testing
    REDIS_URL=fakeredis:// PYTHONPATH=. python ../../examples/testing/step05/aclient_no_lifespan.py
"""
import asyncio

import httpx

from news_hub.api import app


async def main() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        print("без lifespan: /health →", (await c.get("/health")).status_code)
        try:
            await c.get("/api/news")
        except Exception as error:
            print(f"без lifespan: /api/news → {type(error).__name__}: {error}")

    async with app.router.lifespan_context(app):
        print("з lifespan: app.state.redis =", type(app.state.redis).__name__)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            await c.get("/health")
            r = await c.post("/api/scrape", json={"source": "ftp"})
            print("з lifespan: POST /api/scrape {source: ftp} →", r.status_code,
                  "X-RateLimit-Remaining:", r.headers.get("X-RateLimit-Remaining"))

asyncio.run(main())
