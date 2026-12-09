"""SQLAlchemy 2.1.10: виправлення безпеки (#13830) і класи помилок asyncpg (#13636).

Запуск:  python sqlalchemy_2110_demo.py
         DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/db python sqlalchemy_2110_demo.py   # + частина 2
"""
import asyncio
import os

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

print("SQLAlchemy", sa.__version__)

# 1. Мітка (label) з чужого вводу, що містить службовий маркер __[POSTCOMPILE_…] -------------------
# До 2.1.10 SQLAlchemy підставляв значення параметрів і всередину назви — у лапках ідентифікатора.
news = sa.table("news", sa.column("title"))
label = "t __[POSTCOMPILE_title_1] t"
stmt = sa.select(news.c.title.label(label)).where(news.c.title.in_(["a", "b"]))
try:
    sql = str(stmt.compile(dialect=postgresql.dialect(),  # type: ignore[no-untyped-call]
                            compile_kwargs={"render_postcompile": True}))
    print("1)", " ".join(sql.split()))
except sa.exc.CompileError as error:
    print("1) CompileError:", error)


# 2. asyncpg: помилки за класом SQLSTATE, як у psycopg ----------------------------------------------
async def errors(url: str) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine
    engine = create_async_engine(url)
    for query in ("SELECT 'abc'::int", "SELECT 1/0"):
        try:
            async with engine.connect() as conn:
                await conn.execute(sa.text(query))
        except sa.exc.DBAPIError as error:
            print(f"2) {query:<18} → {type(error).__name__} (SQLSTATE {getattr(error.orig, "sqlstate", "?")})")
    await engine.dispose()


if url := os.getenv("DATABASE_URL"):
    asyncio.run(errors(url))
else:
    print("2) пропущено: задай DATABASE_URL=postgresql+asyncpg://…")
