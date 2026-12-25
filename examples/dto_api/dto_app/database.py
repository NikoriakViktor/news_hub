"""Engine, сесія на запит і лічильник SQL-запитів (щоб бачити N+1 у консолі й на сторінці)."""
from contextvars import ContextVar

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

engine = create_engine("sqlite:///dto.db", connect_args={"check_same_thread": False})
# expire_on_commit=False: після commit() об'єкт не «протухає», і DTO не перечитує його з бази
session_factory = sessionmaker(engine, expire_on_commit=False)

# список SQL поточного HTTP-запиту; middleware кладе сюди порожній список, engine дописує
current_sql: ContextVar[list[str] | None] = ContextVar("current_sql", default=None)


def _foreign_keys(dbapi_connection, connection_record):
    """SQLite перевіряє зовнішні ключі, лише якщо попросити — на кожному новому з'єднанні."""
    dbapi_connection.execute("PRAGMA foreign_keys=ON")


event.listen(engine, "connect", _foreign_keys)


@event.listens_for(engine, "before_cursor_execute")
def _count_sql(conn, cursor, statement, parameters, context, executemany):
    sql = current_sql.get()
    if sql is not None:
        sql.append(" ".join(statement.split()))


def get_session():
    with session_factory() as session:
        yield session
