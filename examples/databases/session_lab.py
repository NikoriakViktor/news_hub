"""Run with python session_lab.py. Only a fresh, temporary SQLite file is used."""
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import ForeignKey, String, URL, event, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, selectinload


class Base(DeclarativeBase):
    pass


class Source(Base):
    __tablename__ = "sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    stories: Mapped[list["Story"]] = relationship(back_populates="source", lazy="raise")


class Story(Base):
    __tablename__ = "stories"
    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(500), unique=True)
    title: Mapped[str]
    summary: Mapped[str | None]
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    source: Mapped[Source] = relationship(back_populates="stories", lazy="raise")


async def run(mode):
    if mode not in {"commit", "rollback", "duplicate"}:
        raise ValueError(mode)
    with TemporaryDirectory() as tmp:
        url = URL.create("sqlite+aiosqlite", database=str(Path(tmp) / "lab.db"))
        engine = create_async_engine(url)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        statements, trace = [], []

        @event.listens_for(engine.sync_engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        @event.listens_for(engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, params, context, many):
            statements.append(" ".join(statement.split()))

        def snapshot(action, note):
            state = inspect(story)
            status = next(s for s in ("transient", "pending", "persistent", "detached")
                          if getattr(state, s))
            trace.append(dict(action=action, status=status, sql=statements.copy(), note=note))
            statements.clear()

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with factory.begin() as seed:
                seed.add(Source(id=1, name="Редакція"))
            statements.clear()
            async with factory() as session:
                story = Story(url="/river", title="Рівень води", source_id=1)
                snapshot("Story(...)", "Є об’єкт у пам’яті. База ще не отримала запиту.")
                session.add(story)
                snapshot("session.add(story)", "Сесія запланувала вставку.")
                await session.flush()
                snapshot("await session.flush()", f"Отримали id = {story.id}. Транзакцію ще можна скасувати.")
                assert await session.get(Story, story.id) is story
                assert not statements
                snapshot("await session.get(Story, story.id)", "Сесія знайшла цей самий об’єкт за первинним ключем.")
                if mode == "duplicate":
                    session.add(Story(url="/river", title="Друга версія", source_id=1))
                    try:
                        await session.flush()
                    except IntegrityError:
                        assert not session.is_active
                        snapshot("IntegrityError", "Другий INSERT порушив UNIQUE. Обидві вставки відкочено. Сесію треба відновити.")
                    else:
                        raise AssertionError("Expected UNIQUE violation")
                if mode == "commit":
                    await session.commit()
                    snapshot("await session.commit()", "Зміни зафіксовано. Об’єкт і далі належить сесії.")
                else:
                    await session.rollback()
                    assert session.is_active and inspect(story).transient
                    snapshot("await session.rollback()", "Нова історія знову поза сесією. Значення id в Python не доводить, що рядок існує.")
            async with factory() as reader:
                stmt = select(Source).options(selectinload(Source.stories))
                source = (await reader.scalars(stmt)).one()
                count = len(source.stories)
                assert count == (1 if mode == "commit" else 0)
                if count:
                    assert source.stories[0] is not story
                snapshot("select(Source).options(selectinload(Source.stories))",
                         f"Нова сесія. Кількість новин — {count}. Відстежуємо стан початкового об’єкта.")
            return trace
        finally:
            await engine.dispose()


async def main():
    traces = {mode: await run(mode) for mode in ("commit", "rollback", "duplicate")}
    print(json.dumps(traces, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
