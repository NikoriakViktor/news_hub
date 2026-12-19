"""П'ять підмов SQL через SQLAlchemy — на тих самих таблицях. Друкує кожен SQL, який пішов у базу.

Запуск (PostgreSQL, бо SQLite не має DCL):
    alembic upgrade head
    python five_sqlalchemy.py
"""
import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, delete, func, select, text, update
from sqlalchemy.orm import Session, joinedload, selectinload

from notes_app.tables import Note, Notebook, Reminder, Tag, User, note_tags

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes_sa")
engine = create_engine(DATABASE_URL)
LOG: list[str] = []


class Collect(logging.Handler):
    """Журнал SQLAlchemy (як echo=True): кожен рядок, що пішов у базу, разом з BEGIN/COMMIT/SAVEPOINT."""

    def emit(self, record: logging.LogRecord) -> None:
        msg = " ".join(record.getMessage().split())
        if msg.startswith("["):                      # «[generated in 0.0001s] {...}» — параметри до попереднього
            params = msg.split("] ", 1)[1]
            if params not in ("{}", "()") and LOG:
                LOG[-1] += f"   {params}"
        else:
            LOG.append(msg.replace(" (implicit)", ""))


log = logging.getLogger("sqlalchemy.engine.Engine")
log.addHandler(Collect())
log.setLevel(logging.INFO)


def show(title: str) -> None:
    n = sum(1 for s in LOG if s.split()[0] not in ("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE"))
    print(f"--- {title}: запитів {n}")
    for sql in LOG:
        print("   ", sql)
    LOG.clear()


with Session(engine) as session:                      # чистий старт; не друкуємо
    session.execute(delete(User).where(User.username == "olena"))
    session.execute(text("""DO $$ BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'analyst_sa') THEN
    EXECUTE 'REVOKE ALL ON notes FROM analyst_sa'; DROP ROLE analyst_sa;
  END IF;
END $$"""))
    session.commit()
LOG.clear()

# expire_on_commit=False — як зазвичай у FastAPI: після commit() об'єкти не перечитуються з бази
with Session(engine, expire_on_commit=False) as session:
    print("=== DML: INSERT / UPDATE / DELETE")
    olena = User(username="olena", password_hash="pbkdf2_sha256$...")   # хешування — твій код, Django робить це сам
    session.add(olena)
    session.commit()
    uid = olena.id
    LOG.clear()
    work = Notebook(user=olena, title="Робота")
    session.add(work)
    session.commit()
    show("session.add(Notebook) + commit")
    home, buy = Tag(user_id=olena.id, name="дім"), Tag(user_id=olena.id, name="покупки")
    session.add_all([home, buy])
    session.commit()
    show("два Tag, один commit")
    milk = Note(user=olena, title="Купити молоко", tags=[home, buy])
    session.add(milk)
    session.commit()
    show("Note з tags=[...] (M:N) — один commit")
    report = Note(user=olena, notebook=work, title="Звіт", priority=3,
                  reminders=[Reminder(remind_at=datetime(2026, 12, 20, 9, tzinfo=timezone(timedelta(hours=2))),
                                      message="здати звіт")])
    session.add(report)
    session.commit()
    show("нотатка в записнику + нагадування — один commit")
    report.is_pinned = True
    session.commit()
    show("report.is_pinned = True + commit")
    session.execute(update(Note).where(Note.user_id == olena.id, Note.notebook_id.is_(None)).values(priority=2))
    session.commit()
    show("update(...) — одним UPDATE")

    print("\n=== DQL: SELECT")
    pinned = session.scalars(select(Note.title).where(Note.user_id == olena.id, Note.is_pinned)).all()
    show(f"select().where() → {pinned}")
    notes = session.scalars(
        select(Note).where(Note.user_id == olena.id)
        .options(joinedload(Note.notebook), selectinload(Note.tags)).order_by(Note.id)
    ).all()
    print("   ", [(n.title, n.notebook.title if n.notebook else None, [t.name for t in n.tags]) for n in notes])
    show("joinedload (JOIN) + selectinload (M:N)")
    per_tag = session.execute(
        select(Tag.name, func.count(note_tags.c.note_id)).outerjoin(note_tags)
        .where(Tag.user_id == olena.id).group_by(Tag.id).order_by(Tag.name)
    ).all()
    show(f"group_by + func.count → {[tuple(r) for r in per_tag]}")
    session.commit()
    LOG.clear()

    print("\n=== TCL: транзакції")
    session.add_all([Note(user_id=uid, title="Замовлення"), Note(user_id=uid, title="Оплата")])
    try:
        session.flush()                                # INSERT пішли, але транзакція ще відкрита
        raise RuntimeError("доставка не вдалася")
    except RuntimeError:
        session.rollback()
    count = session.scalar(select(func.count()).select_from(Note).where(Note.title == "Замовлення"))
    show(f"flush + помилка + rollback → нотаток «Замовлення»: {count}")
    session.add(Note(user_id=uid, title="Головна"))
    try:
        with session.begin_nested():                   # SAVEPOINT
            session.add(Note(user_id=uid, title="Чернетка"))
            session.flush()
            raise RuntimeError("чернетку скасовано")
    except RuntimeError:
        pass
    session.commit()
    show("begin_nested() = SAVEPOINT")
    print("   ", sorted(session.scalars(select(Note.title).where(Note.user_id == uid))))
    session.commit()
    LOG.clear()

    print("\n=== DML: DELETE з каскадом")
    session.delete(report)                              # SELECT: після rollback() сесія перечитує об'єкти
    session.commit()
    show("session.delete(note) + commit — reminders і note_tags стирає база")

    print("\n=== DCL: GRANT / REVOKE — ORM цього не вміє, лише сирий SQL")
    session.execute(text("CREATE ROLE analyst_sa LOGIN PASSWORD 'analyst'"))
    session.execute(text("GRANT SELECT ON notes TO analyst_sa"))
    session.commit()
    show("session.execute(text(...))")

analyst = create_engine(DATABASE_URL.replace("postgres:postgres@", "analyst_sa:analyst@"))
with Session(analyst) as other:
    print("    analyst_sa читає:", other.scalar(select(func.count()).select_from(Note)), "нотатки")
    try:
        other.execute(delete(Note))
    except Exception as exc:                            # sqlalchemy.exc.ProgrammingError
        print("    analyst_sa видаляє:", type(exc.orig).__name__, "—", str(exc.orig).splitlines()[0])
analyst.dispose()
LOG.clear()                                             # журнал підключення analyst_sa не показуємо

with Session(engine) as session:
    session.execute(text("REVOKE SELECT ON notes FROM analyst_sa"))
    session.commit()
    show("REVOKE")
