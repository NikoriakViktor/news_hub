"""Підміна lifespan-залежності (FastAPI ≥ 0.166): лише ДО старту застосунку.
Сторінка «Тестування FastAPI», розділ «Lifespan-залежності».

python demos/lifespan_deps_override.py
"""
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient


class SmtpPool:
    def __init__(self, name: str) -> None:
        self.name = name


def get_smtp_pool() -> Iterator[SmtpPool]:
    pool = SmtpPool("справжній SMTP")
    print(f"    [старт] відкрито пул: {pool.name}")
    yield pool
    print(f"    [зупинка] закрито пул: {pool.name}")


PoolDep = Annotated[SmtpPool, Depends(get_smtp_pool, scope="lifespan")]
app = FastAPI()


@app.get("/pool")
def which_pool(pool: PoolDep) -> dict[str, str]:
    return {"pool": pool.name}


def fake_pool() -> SmtpPool:
    print("    [старт] фейковий пул")
    return SmtpPool("фейк")


print("1. підміна ДО with TestClient(app)")
app.dependency_overrides[get_smtp_pool] = fake_pool
try:
    with TestClient(app) as client:
        print("   ", client.get("/pool").json())
        print("   ", client.get("/pool").json(), "— другий запит, пул той самий, нового старту немає")
finally:
    app.dependency_overrides.clear()

print("2. підміна ПІСЛЯ старту — усередині with")
with TestClient(app) as client:
    app.dependency_overrides[get_smtp_pool] = fake_pool
    print("   ", client.get("/pool").json())
print("3. наступний старт — підміна, що лишилась у словнику, уже діє")
with TestClient(app) as client:
    print("   ", client.get("/pool").json())
app.dependency_overrides.clear()

print("4. TestClient без with — lifespan не запущено")
try:
    TestClient(app).get("/pool")
except Exception as error:
    print(f"    {type(error).__name__}: {error}")
