"""Lifespan-залежності (FastAPI 0.166+): ресурс створюється один раз при старті й живе до зупинки.

Задача: у застосунку є «пул з'єднань» — дорогий ресурс, який має бути один на весь застосунок,
а кожен запит бере з нього свою «сесію». Раніше пул клали в app.state з функції lifespan,
а залежність діставала його з request.app.state. Тепер достатньо Depends(..., scope="lifespan").

Запуск:  python lifespan_deps_demo.py
"""
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient


class Pool:
    """Імітація пулу з'єднань: рахує, скільки сесій видав."""

    def __init__(self, url: str) -> None:
        self.url, self.sessions, self.closed = url, 0, False
        print(f"  [pool] відкрито пул до {url}")

    def session(self) -> str:
        self.sessions += 1
        return f"сесія №{self.sessions}"

    def close(self) -> None:
        self.closed = True
        print(f"  [pool] пул закрито, видано сесій: {self.sessions}")


# --- 1. Ланцюжок lifespan-залежностей: налаштування → пул ------------------------------------
def database_url() -> str:
    print("  [lifespan] database_url()")
    return "postgresql://db/notes"


def get_pool(url: Annotated[str, Depends(database_url, scope="lifespan")]) -> Iterator[Pool]:
    pool = Pool(url)            # до yield — при старті застосунку
    yield pool
    pool.close()                # після yield — при зупинці


PoolDep = Annotated[Pool, Depends(get_pool, scope="lifespan")]


# --- 2. Звичайна (request) залежність бере сесію зі спільного пулу на кожен запит -------------
def get_session(pool: PoolDep) -> Iterator[str]:
    session = pool.session()
    print(f"  [request] видано {session}")
    yield session


SessionDep = Annotated[str, Depends(get_session)]


# --- 3. Залежність застосунку: виконати при старті, навіть якщо значення нікому не потрібне ----
def create_tables(pool: PoolDep) -> None:
    print(f"  [lifespan] create_tables() через пул {pool.url}")


app = FastAPI(dependencies=[Depends(create_tables, scope="lifespan")])


@app.get("/notes")
def list_notes(session: SessionDep, pool: PoolDep) -> dict[str, str | int]:
    return {"session": session, "pool_id": id(pool) % 10_000}


print("1) Старт застосунку: with TestClient(app) запускає lifespan")
with TestClient(app) as client:
    print("   — старт завершено, далі три запити")
    answers = [client.get("/notes").json() for _ in range(3)]
    for a in answers:
        print("  ", a)
    print("   той самий пул у всіх запитах:", len({a["pool_id"] for a in answers}) == 1)
print("   — вийшли з with: зупинка")


print("\n2) Підміна в тесті: override ставиться ДО входу в with (lifespan-залежності шукаються при старті)")


class FakePool(Pool):
    def session(self) -> str:
        return "фейкова сесія"


app.dependency_overrides[get_pool] = lambda: FakePool("memory://")
try:
    with TestClient(app) as client:
        print("  ", client.get("/notes").json()["session"])
finally:
    app.dependency_overrides.clear()


print("\n3) Помилка: lifespan-залежність не може залежати від запиту — FastAPI скаже це ще при оголошенні маршруту")
from fastapi import Request  # noqa: E402
from fastapi.exceptions import DependencyScopeError  # noqa: E402


def request_path(request: Request) -> str:
    return request.url.path


broken = FastAPI()
try:
    @broken.get("/x")
    def x(value: Annotated[str, Depends(request_path, scope="lifespan")]) -> str:
        return value
except DependencyScopeError as error:
    print(f"   DependencyScopeError: {error}")
