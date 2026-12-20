"""Допоміжний файл для скриптів 01–19: показати запит → SQL → відповідь у консолі.

Його не треба розуміти, щоб читати скрипти. Він робить три речі — як request_log.py у examples/notes_api (db_02…db_04):

    URL, ASYNC_URL, IS_PG     адреса бази: DATABASE_URL або SQLite в пам'яті; async-варіант тієї ж адреси
    shared_urls(), cleanup()  sync і async адреси ОДНІЄЇ бази (для SQLite — тимчасовий файл)
    memory_sqlite(url)        налаштування engine для SQLite в пам'яті (див. 03_layers.py, блок 4)
    send(client, "GET", ...)  виконати HTTP-запит через TestClient і надрукувати:

        ──► GET /notes                                 запит, який прийшов у FastAPI
            SQL  BEGIN (implicit)                      кожен рядок журналу echo=True (без дати)
            SQL  SELECT notes.id, notes.title ...
        ◄── 200 · SQL-запитів: 1                       статус і скільки SQL пішло в базу
            [{"id": 1, "title": "Купити молоко"}]       тіло відповіді (JSON)

Журнал — справжній журнал SQLAlchemy (логер sqlalchemy.engine.Engine, який вмикає echo=True).
Тут лише прибрано дату на початку рядка, щоб вивід можна було порівняти з expected_output/.
"""
import json
import logging
import os
import re
import shutil
import sys
import tempfile
from contextlib import contextmanager

from sqlalchemy import event
from sqlalchemy.pool import StaticPool

URL = os.environ.get("DATABASE_URL", "sqlite://")                       # sqlite:// — база в пам'яті
IS_PG = URL.startswith("postgresql")
ASYNC_URL = (URL.replace("+psycopg", "+asyncpg") if IS_PG                # той самий сервер, async-драйвер
             else URL.replace("sqlite://", "sqlite+aiosqlite://", 1))
DB_NAME = "PostgreSQL" if IS_PG else "SQLite"


def shared_urls() -> tuple[str, str]:
    """Адреси для sync і async engine, які бачать ОДНУ базу. SQLite в пам'яті в кожного engine своя,
    тому для SQLite — тимчасовий файл (його прибирає cleanup())."""
    if IS_PG:
        return URL, ASYNC_URL
    path = os.path.join(_tmp_dir(), "notes.db")
    return f"sqlite:///{path}", f"sqlite+aiosqlite:///{path}"


_tmp: list[str] = []


def _tmp_dir() -> str:
    _tmp.append(tempfile.mkdtemp())
    return _tmp[-1]


def cleanup() -> None:
    for d in _tmp:
        shutil.rmtree(d, ignore_errors=True)


def memory_sqlite(url: str) -> dict:
    """SQLite в пам'яті: одна база = одне з'єднання. FastAPI виконує def-ендпоінти в інших потоках,
    тому всім потокам — те саме з'єднання (StaticPool). Для файлу і PostgreSQL — нічого не змінюємо."""
    if url.startswith("sqlite") and (url.endswith("://") or ":memory:" in url):
        return {"poolclass": StaticPool, "connect_args": {"check_same_thread": False}}
    return {}


# ── журнал SQL: той, що вмикає echo=True, але без дати й часу ────────────────────────────────────
_muted = False


class _SqlFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        lines = record.getMessage().splitlines() or [""]
        return "\n".join(["    SQL  " + lines[0]] + ["         " + line for line in lines[1:]])


_handler = logging.StreamHandler(sys.stdout)                             # туди ж, куди print()
_handler.setFormatter(_SqlFormatter())
_handler.addFilter(lambda record: not _muted)
_sql_logger = logging.getLogger("sqlalchemy.engine.Engine")             # саме цей логер вмикає echo=True
_sql_logger.addHandler(_handler)                                        # є свій обробник → SQLAlchemy не додає
_sql_logger.propagate = False                                           # стандартний (з датою)


@contextmanager
def quiet():
    """Не друкувати SQL усередині блоку: створення таблиць і перші дані, щоб не заважали."""
    global _muted
    _muted = True
    try:
        yield
    finally:
        _muted = False


# ── лічильник SQL на один HTTP-запит ───────────────────────────────────────────────────────────
_count = 0


def watch(engine) -> None:
    """Рахувати кожен SQL, який engine надсилає в базу (для async engine — через його sync_engine)."""
    sync_engine = getattr(engine, "sync_engine", engine)

    @event.listens_for(sync_engine, "before_cursor_execute")
    def _tick(conn, cursor, statement, parameters, context, executemany):
        global _count
        _count += 1


def install(app) -> None:
    """Помилка в ендпоінті → 500, як у справжньому сервері; у «консоль сервера» — тип і текст помилки."""
    from fastapi.responses import PlainTextResponse

    @app.exception_handler(Exception)
    async def _server_error(request, exc):
        first = str(exc).split("\n")[0].split(" (Background on this error")[0]
        first = re.sub(r"0x[0-9a-f]+", "0x…", first)                     # адреса в пам'яті щоразу інша
        print(f"    помилка в ендпоінті: {type(exc).__name__}: {first}")
        if hasattr(exc, "errors"):                                       # помилки перевірки Pydantic
            err = exc.errors()[0]
            msg = re.sub(r"0x[0-9a-f]+", "0x…", err["msg"].split("\n")[0].split(" (Background on this error")[0])
            print(f"        перша: {err['type']} {tuple(err['loc'])} — {msg}")
        return PlainTextResponse("Internal Server Error", status_code=500)


def _pretty(data, level: int = 0) -> str:
    """Короткий JSON — одним рядком; довгий список / словник — по елементу на рядок (і так само вглиб)."""
    text = json.dumps(data, ensure_ascii=False)
    if len(text) + 2 * level <= 110 or not isinstance(data, (list, dict)) or not data:
        return text
    pad, end = "  " * (level + 1), "  " * level
    if isinstance(data, list):
        return "[\n" + ",\n".join(pad + _pretty(i, level + 1) for i in data) + "\n" + end + "]"
    return "{\n" + ",\n".join(f"{pad}{json.dumps(k, ensure_ascii=False)}: {_pretty(v, level + 1)}"
                               for k, v in data.items()) + "\n" + end + "}"


def send(client, method: str, url: str, **kwargs):
    """HTTP-запит до застосунку + друк: запит, SQL (з echo), статус, кількість SQL, тіло відповіді."""
    global _count
    body = kwargs.get("json")
    print(f"\n──► {method} {url}" + (f"   тіло: {json.dumps(body, ensure_ascii=False)}" if body is not None else ""))
    _count = 0
    response = client.request(method, url, **kwargs)
    print(f"◄── {response.status_code} · SQL-запитів: {_count}")
    if response.headers.get("content-type", "").startswith("application/json"):
        print("    " + _pretty(response.json()).replace("\n", "\n    "))
    else:
        print("    " + response.text)
    return response
