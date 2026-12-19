"""Alembic: env.py, коли моделі в окремому файлі, а драйвер async. Справжні запуски `alembic`.

Скрипт сам створює маленькі проєкти в тимчасовій папці (database.py з Base, models.py з Note),
робить `alembic init` і запускає команди — так видно точні помилки, а не переказ.

    1. env.py не імпортує models          → autogenerate пише op.drop_table('notes')
    2. звичайний env.py + async-адреса     → MissingGreenlet
    3. + ?async_fallback=True              → у SQLAlchemy 2.1 параметр ігнорується, та сама помилка
    4. alembic init -t async               → працює з async-адресою
    5. звичайний env.py + синхронна адреса → працює (міграціям async не потрібен)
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

DATABASE_PY = '''from sqlalchemy.orm import DeclarativeBase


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
IMPORT_MODELS = "from models import Note  # noqa: F401 — імпорт лише для того, щоб Base.metadata знала таблицю\n"

WORK = Path(tempfile.mkdtemp(prefix="alembic_env_"))


def project(name: str, *, template: str = "generic", url_line: str, import_models: bool = True) -> Path:
    """Папка з database.py, models.py і migrations/ від `alembic init`; у env.py — три рядки, як на відео."""
    d = WORK / name
    d.mkdir()
    (d / "database.py").write_text(DATABASE_PY)
    (d / "models.py").write_text(MODELS_PY)
    subprocess.run([ALEMBIC, "init", *(["-t", template] if template != "generic" else []), "migrations"],
                   cwd=d, capture_output=True, check=True)
    env = d / "migrations" / "env.py"
    added = "from database import Base\n" + (IMPORT_MODELS if import_models else "") + url_line + "\n"
    env.write_text(env.read_text().replace("target_metadata = None", added + "target_metadata = Base.metadata", 1))
    return d


def alembic_cmd(d: Path, *args: str, keep: str) -> int:
    """Запустити `alembic ...` у папці проєкту і показати лише важливі рядки виводу."""
    p = subprocess.run([ALEMBIC, *args], cwd=d, capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(d)})
    print(f"$ alembic {' '.join(args)}   → код виходу {p.returncode}")
    for line in (p.stdout + p.stderr).splitlines():
        if re.search(keep, line):
            line = line.replace(str(WORK) + "/", "").replace(SYNC_URL, "<SYNC_URL>").replace(ASYNC_URL, "<ASYNC_URL>")
            print("   ", re.sub(r"\(Background on this error.*", "", line).rstrip()[:200])
    return p.returncode


def reset_db() -> None:
    """Порожня база перед кожним випадком: прибрати notes і alembic_version."""
    if PG:
        engine = sqlalchemy.create_engine(SYNC_URL)
        with engine.begin() as conn:
            conn.execute(sqlalchemy.text("DROP TABLE IF EXISTS notes, alembic_version"))
        engine.dispose()


def set_url(url: str) -> str:
    return f'config.set_main_option("sqlalchemy.url", "{url}")'


ERR = r"Error|error:|Greenlet|SAWarning"
OK = r"Detected|Generating|Running upgrade"

print(f"SQLAlchemy {sqlalchemy.__version__}, Alembic {alembic.__version__}, база: {'PostgreSQL' if PG else 'SQLite'}")
print(f"async-адреса: {ASYNC_URL.split('://')[0]}://…   синхронна: {SYNC_URL.split('://')[0]}://…")

print("\n=== 1. env.py без `from models import …` (таблиця notes у базі вже є)")
reset_db()
d = project("no_models_import", url_line=set_url(SYNC_URL))
alembic_cmd(d, "revision", "--autogenerate", "-m", "create notes", keep=OK)
alembic_cmd(d, "upgrade", "head", keep=OK)
env = d / "migrations" / "env.py"
env.write_text(env.read_text().replace(IMPORT_MODELS, ""))             # «забули» імпорт
alembic_cmd(d, "revision", "--autogenerate", "-m", "oops", keep=OK)
oops = next((d / "migrations" / "versions").glob("*oops*.py")).read_text()
print("    upgrade() у новій міграції:")
for line in oops.split("def upgrade() -> None:")[1].split("def downgrade")[0].strip().splitlines():
    if line.strip() and '"""' not in line:
        print("       ", line.strip())

print("\n=== 2. Звичайний env.py (`alembic init`) + async-адреса")
reset_db()
d = project("sync_env_async_url", url_line=set_url(ASYNC_URL))
alembic_cmd(d, "revision", "--autogenerate", "-m", "create notes", keep=ERR)

print("\n=== 3. Те саме + ?async_fallback=True")
reset_db()
d = project("sync_env_fallback", url_line=set_url(ASYNC_URL + "?async_fallback=True"))
alembic_cmd(d, "revision", "--autogenerate", "-m", "create notes", keep=ERR + "|" + OK)

print("\n=== 4. `alembic init -t async` + async-адреса")
reset_db()
d = project("async_env", template="async", url_line=set_url(ASYNC_URL))
alembic_cmd(d, "revision", "--autogenerate", "-m", "create notes", keep=ERR + "|" + OK)
alembic_cmd(d, "upgrade", "head", keep=ERR + "|" + OK)

print("\n=== 5. Звичайний env.py + синхронна адреса тієї ж бази")
reset_db()
d = project("sync_env_sync_url", url_line=set_url(SYNC_URL))
alembic_cmd(d, "revision", "--autogenerate", "-m", "create notes", keep=ERR + "|" + OK)
alembic_cmd(d, "upgrade", "head", keep=ERR + "|" + OK)

print("\n=== 6. set_main_option і пароль з '%': user:p%40ss — це закодоване p@ss")
url = "postgresql+psycopg://user:p%40ss@127.0.0.1:1/notes"                 # порт 1: бази там немає, і це добре видно
d = project("percent", url_line=set_url(url))
alembic_cmd(d, "current", keep=r"ValueError|interpolation|OperationalError|refused")
d = project("percent_fixed", url_line=f'config.set_main_option("sqlalchemy.url", "{url}".replace("%", "%%"))')
alembic_cmd(d, "current", keep=r"ValueError|interpolation|OperationalError|refused")

reset_db()
shutil.rmtree(WORK)
