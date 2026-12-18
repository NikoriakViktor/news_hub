"""SQL-ін'єкція: чому значення в SQL — лише через знаки ?, а не через f-рядок.

Запуск (з папки db_01_sqlite_raw):
    python sql_injection_demo.py

База — у пам'яті (":memory:"), файл notes.db не чіпаємо.
"""
import sqlite3


def fresh_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, title TEXT, done INTEGER)")
    conn.executemany("INSERT INTO notes (title, done) VALUES (?, ?)",
                     [("Купити молоко", 0), ("Вивчити FastAPI", 0), ("Подзвонити мамі", 1)])
    return conn


def delete_by_title_bad(conn: sqlite3.Connection, title: str) -> None:
    sql = f"DELETE FROM notes WHERE title = '{title}'"          # ❌ текст користувача став частиною команди
    print("   SQL:", sql)
    conn.execute(sql)


def delete_by_title_good(conn: sqlite3.Connection, title: str) -> None:
    sql = "DELETE FROM notes WHERE title = ?"                    # ✅ команда окремо, значення окремо
    print("   SQL:", sql, " значення:", (title,))
    conn.execute(sql, (title,))


def count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0]


title = "Купити молоко"
print(f"1. Звичайний текст: {title!r}")
for fn in (delete_by_title_bad, delete_by_title_good):
    conn = fresh_db()
    fn(conn, title)
    print(f"   {fn.__name__}: залишилось нотаток {count(conn)} з 3")

title = "x' OR '1'='1"
print(f"\n2. Хитрий текст: {title!r}")
for fn in (delete_by_title_bad, delete_by_title_good):
    conn = fresh_db()
    fn(conn, title)
    print(f"   {fn.__name__}: залишилось нотаток {count(conn)} з 3")
