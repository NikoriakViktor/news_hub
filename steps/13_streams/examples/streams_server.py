"""Сервер для дослідів з потоками: справжній застосунок, але модель — FakeLLM, що «пише» по слову.

    DATABASE_URL=sqlite+aiosqlite:///demo.db alembic upgrade head
    DATABASE_URL=sqlite+aiosqlite:///demo.db REDIS_URL=fakeredis:// python examples/streams_server.py

Без ключа, без мережі й без оплати. Токен адміна сервер друкує під час старту.
"""
import json
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("JWT_SECRET", secrets.token_urlsafe(32))
from news_hub.security import create_access_token, hash_password, load_admin_settings

os.environ.setdefault("ADMIN_PASSWORD_HASH", hash_password(secrets.token_urlsafe(16)))
import uvicorn

from news_hub.api import app, get_llm_client, get_llm_optional
from news_hub.llm import FakeLLM

EVENING = ("За сьогодні зібрано 168 новин, і більшість із них про одне й те саме. Найбільше сайти пишуть про рішення "
           "уряду та економіку. Світові видання переказують ті самі події, лише коротше. Частка тривожних заголовків "
           "зросла на 47 відсотків. Нічого, що вимагало б твоїх дій просто зараз, у стрічці немає. Решту можна "
           "прочитати завтра.")


class SlowLLM(FakeLLM):
    """0.15 с на слово; analyze — 0.3 с на новину. Не «fake»: інакше API чесно відповів би, що моделі немає."""

    async def generate(self, prompt: str, **options):                  # type: ignore[no-untyped-def]
        import asyncio
        await asyncio.sleep(0.3)
        return await super().generate(prompt, **options)

    async def stream(self, prompt: str, *, system: str):               # type: ignore[no-untyped-def, override]
        self.replies.appendleft(EVENING)
        async for word in super().stream(prompt, system=system):
            yield word


llm = SlowLLM(word_delay=float(os.getenv("WORD_DELAY", "0.15")))
llm.name = "slow-demo"
app.dependency_overrides[get_llm_client] = app.dependency_overrides[get_llm_optional] = lambda: llm

if __name__ == "__main__":
    settings = load_admin_settings()
    assert settings is not None
    print(json.dumps({"token": create_access_token(settings, "admin")}), flush=True)
    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")), access_log=False)
