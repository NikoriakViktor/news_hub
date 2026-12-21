"""Alembic для FastAPI-застосунку: env.py бере ТІ САМІ Base і моделі, що й застосунок. Справжні запуски `alembic` і застосунку.

Історія: Минуло пів року: у проєкті Дмитра Base живе в database.py, моделі — у models.py, застосунок перейшов
на asyncpg. І міграції раптом ламаються там, де раніше все працювало (розділ 11).

Біль: у FastAPI-проєкті моделі лежать у models.py, Base — у database.py, а застосунок — у main.py;
Alembic живе поза запитами (окрема команда перед стартом сервера), і якщо його env.py бачить не ті моделі
або не той драйвер, міграції або не створюються, або тихо ВИДАЛЯЮТЬ таблицю — а дізнаєшся про це, коли
GET /notes повертає 500. У Django makemigrations сам знаходить models.py кожного застосунку з INSTALLED_APPS.
Alembic: target_metadata = Base.metadata у env.py — той самий об'єкт, що в застосунку, але таблиці
потрапляють у нього лише після `from models import …`; autogenerate порівнює його з базою.
Межа: забутий імпорт не дає помилки — autogenerate пише op.drop_table('notes'), upgrade її виконує, і
падає вже застосунок (блок 1); звичайний env.py синхронний — async-адреса застосунку (+asyncpg / +aiosqlite)
дає MissingGreenlet; ?async_fallback=True у SQLAlchemy 2.1 прибрали; пароль з '%' ламає set_main_option.

Скрипт сам створює маленькі проєкти в тимчасовій папці (database.py з Base і engine, models.py з Note,
main.py з FastAPI-застосунком), робить `alembic init`, запускає команди, а потім — застосунок (TestClient):
так видно точні помилки, а не переказ.

    1. env.py не імпортує models          → autogenerate пише op.drop_table('notes'), застосунок → 500
    2. звичайний env.py + async-адреса     → MissingGreenlet, таблиці немає, застосунок → 500
    3. + ?async_fallback=True              → у SQLAlchemy 2.1 параметр ігнорується, та сама помилка
    4. alembic init -t async               → працює з async-адресою, застосунок → 200
    5. звичайний env.py + синхронна адреса → працює (міграціям async не потрібен), застосунок → 200
    6. set_main_option і пароль з '%'      → ValueError; ліки — '%' → '%%'

Запуск:  python 19_alembic_env.py                                        (SQLite: sqlite+aiosqlite / sqlite)
         DATABASE_URL=postgresql+psycopg://… python 19_alembic_env.py   (PostgreSQL: asyncpg / psycopg)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import alembic
import sqlalchemy

ALEMBIC = str(Path(sys.executable).parent / "alembic")
PG = os.environ.get("DATABASE_URL", "").startswith("postgresql")
if PG:
    SYNC_URL = os.environ["DATABASE_URL"]                                    # postgresql+psycopg://…
    ASYNC_URL = SYNC_URL.replace("+psycopg", "+asyncpg")                     # postgresql+asyncpg://…
else:
    SYNC_URL, ASYNC_URL = "sqlite:///notes.db", "sqlite+aiosqlite:///notes.db"

DATABASE_PY = '''import os

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase

engine = create_engine(os.environ["APP_DATABASE_URL"])     # engine застосунку


class Base(DeclarativeBase):
    pass
'''
MODELS_PY = '''from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(100))
'''
MAIN_PY = '''from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session

from database import engine
from models import Note

app = FastAPI()


@app.get("/notes")
def list_notes() -> list[dict]:
    with Session(engine) as session:
        return [{"id": n.id, "title": n.title} for n in session.scalars(select(Note))]
'''
CHECK_APP_PY = '''import database

print("    Base.metadata до import models:", sorted(database.Base.metadata.tables))
from main import app                                       # main.py імпортує models
print("    Base.metadata у застосунку:    ", sorted(database.Base.metadata.tables))

from fastapi.testclient import TestClient

with TestClient(app) as client:
    try:
        r = client.get("/notes")
        print(f"    GET /notes → {r.status_code} {r.json()}")
    except Exception as e:
        print(f"    GET /notes → 500  {type(e).__name__}: {str(e).splitlines()[0]}")
'''
IMPORT_MODELS = "from models import Note  # noqa: F401 — імпорт лише для того, щоб Base.metadata знала таблицю\n"

WORK = Path(tempfile.mkdtemp(prefix="alembic_env_"))
ENV = {**os.environ, "APP_DATABASE_URL": SYNC_URL}                         # застосунок — синхронний engine


def project(name: str, *, template: str = "generic", url_line: str, import_models: bool = True) -> Path:
    """Папка з database.py, models.py, main.py і migrations/ від `alembic init`; у env.py — три рядки, як у розділі 11."""
    d = WORK / name
    d.mkdir()
    for file, text in (("database.py", DATABASE_PY), ("models.py", MODELS_PY), ("main.py", MAIN_PY),
                       ("check_app.py", CHECK_APP_PY)):
        (d / file).write_text(text)
    subprocess.run([ALEMBIC, "init", *(["-t", template] if template != "generic" else []), "migrations"],
                   cwd=d, capture_output=True, check=True)
    env = d / "migrations" / "env.py"
    added = "from database import Base\n" + (IMPORT_MODELS if import_models else "") + url_line + "\n"
    env.write_text(env.read_text().replace("target_metadata = None", added + "target_metadata = Base.metadata", 1))
    return d


def clean(line: str) -> str:
    line = line.replace(str(WORK) + "/", "").replace(SYNC_URL, "<SYNC_URL>").replace(ASYNC_URL, "<ASYNC_URL>")
    return re.sub(r"\(Background on this error.*", "", line).rstrip()[:200]


def alembic_cmd(d: Path, *args: str, keep: str, show_deprecations: bool = False) -> int:
    """Запустити `alembic ...` у папці проєкту і показати лише важливі рядки виводу.

    show_deprecations: Python за замовчуванням ховає DeprecationWarning з бібліотек — увімкнути їх (-W default).
    """
    env = {**ENV, "PYTHONPATH": str(d)}
    if show_deprecations:
        env["PYTHONWARNINGS"] = "default::DeprecationWarning"
    p = subprocess.run([ALEMBIC, *args], cwd=d, capture_output=True, text=True, env=env)
    print(f"$ alembic {' '.join(args)}   → код виходу {p.returncode}")
    for line in (p.stdout + p.stderr).splitlines():
        if re.search(keep, line):
            print("   ", clean(line))
    return p.returncode


def run_app(d: Path) -> None:
    """Запустити застосунок main.py проти тієї ж бази і зробити GET /notes."""
    print("$ застосунок (main.py, TestClient)")
    p = subprocess.run([sys.executable, "check_app.py"], cwd=d, capture_output=True, text=True,
                       env={**ENV, "PYTHONPATH": str(d)})
    for line in p.stdout.splitlines():
        print(clean(line))
    if p.returncode:
        print("    код виходу", p.returncode, p.stderr.splitlines()[-1:] if p.stderr else "")


def reset_db() -> None:
    """Порожня база перед кожним випадком: прибрати notes і alembic_version."""
    if PG:
        engine = sqlalchemy.create_engine(SYNC_URL)
        with engine.begin() as conn:
            conn.execute(sqlalchemy.text("DROP TABLE IF EXISTS notes, alembic_version"))
        engine.dispose()


def set_url(url: str) -> str:
    return f'config.set_main_option("sqlalchemy.url", "{url}")'


ERR = r"Error|error:|Greenlet|SAWarning|SADeprecationWarning"
OK = r"Detected|Generating|Running upgrade"

print(f"SQLAlchemy {sqlalchemy.__version__}, Alembic {alembic.__version__}, база: {'PostgreSQL' if PG else 'SQLite'}")
print(f"async-адреса: {ASYNC_URL.split('://')[0]}://…   синхронна: {SYNC_URL.split('://')[0]}://…")
print("застосунок (main.py) завжди ходить у базу синхронним engine з database.py; env.py бере Base звідти ж")

print("\n=== 1. env.py без `from models import …` (таблиця notes у базі вже є)")
reset_db()
d = project("no_models_import", url_line=set_url(SYNC_URL))
alembic_cmd(d, "revision", "--autogenerate", "-m", "create notes", keep=OK)
alembic_cmd(d, "upgrade", "head", keep=OK)
run_app(d)
env = d / "migrations" / "env.py"
env.write_text(env.read_text().replace(IMPORT_MODELS, ""))             # «забули» імпорт
alembic_cmd(d, "revision", "--autogenerate", "-m", "oops", keep=OK)
oops = next((d / "migrations" / "versions").glob("*oops*.py")).read_text()
print("    upgrade() у новій міграції:")
for line in oops.split("def upgrade() -> None:")[1].split("def downgrade")[0].strip().splitlines():
    if line.strip() and '"""' not in line:
        print("       ", line.strip())
alembic_cmd(d, "upgrade", "head", keep=OK)
run_app(d)

print("\n=== 2. Звичайний env.py (`alembic init`) + async-адреса")
reset_db()
d = project("sync_env_async_url", url_line=set_url(ASYNC_URL))
alembic_cmd(d, "revision", "--autogenerate", "-m", "create notes", keep=ERR)
run_app(d)

print("\n=== 3. Те саме + ?async_fallback=True (з увімкненими DeprecationWarning)")
reset_db()
d = project("sync_env_fallback", url_line=set_url(ASYNC_URL + "?async_fallback=True"))
alembic_cmd(d, "revision", "--autogenerate", "-m", "create notes", keep=ERR + "|" + OK, show_deprecations=True)

print("\n=== 4. `alembic init -t async` + async-адреса")
reset_db()
d = project("async_env", template="async", url_line=set_url(ASYNC_URL))
alembic_cmd(d, "revision", "--autogenerate", "-m", "create notes", keep=ERR + "|" + OK)
alembic_cmd(d, "upgrade", "head", keep=ERR + "|" + OK)
run_app(d)

print("\n=== 5. Звичайний env.py + синхронна адреса тієї ж бази")
reset_db()
d = project("sync_env_sync_url", url_line=set_url(SYNC_URL))
alembic_cmd(d, "revision", "--autogenerate", "-m", "create notes", keep=ERR + "|" + OK)
alembic_cmd(d, "upgrade", "head", keep=ERR + "|" + OK)
run_app(d)

print("\n=== 6. set_main_option і пароль з '%': user:p%40ss — це закодоване p@ss")
url = "postgresql+psycopg://user:p%40ss@127.0.0.1:1/notes"                 # порт 1: бази там немає, і це добре видно
d = project("percent", url_line=set_url(url))
alembic_cmd(d, "current", keep=r"ValueError|interpolation|OperationalError|refused")
d = project("percent_fixed", url_line=f'config.set_main_option("sqlalchemy.url", "{url}".replace("%", "%%"))')
alembic_cmd(d, "current", keep=r"ValueError|interpolation|OperationalError|refused")

reset_db()
shutil.rmtree(WORK)
