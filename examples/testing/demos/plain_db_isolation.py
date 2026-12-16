"""Ізоляція тестів з базою на чистому sqlite3. Сторінка «Тести з базою даних», розділ «Спершу — простий Python».

python demos/plain_db_isolation.py
"""
import sqlite3

db = sqlite3.connect(":memory:", isolation_level=None)   # транзакціями керуємо самі: BEGIN / COMMIT / ROLLBACK
db.execute("CREATE TABLE articles (slug TEXT UNIQUE, source VARCHAR(5))")


def count() -> int:
    return db.execute("SELECT count(*) FROM articles").fetchone()[0]


def check_add(name: str) -> None:
    """«Тест»: таблиця на старті порожня, після вставки — один рядок."""
    print(f"   {name}: на старті рядків {count()}", end="")
    try:
        db.execute("INSERT INTO articles VALUES ('уряд-ухвалив-бюджет', 'rbc.ua')")
        print(", вставили, рядків", count())
    except sqlite3.IntegrityError as error:
        print(f", IntegrityError: {error}")


def code_that_commits() -> None:
    """Код застосунку, як get_db: вставка і COMMIT."""
    db.execute("INSERT INTO articles VALUES ('уряд-ухвалив-бюджет', 'rbc.ua')")
    db.execute("COMMIT")


print("1. дві перевірки на спільній базі")
check_add("перша")
check_add("друга")
db.execute("DELETE FROM articles")

print("2. кожна — у своїй транзакції з ROLLBACK")
for name in ("перша", "друга"):
    db.execute("BEGIN")
    check_add(name)
    db.execute("ROLLBACK")

print("3. код усередині сам робить COMMIT")
db.execute("BEGIN")
code_that_commits()
try:
    db.execute("ROLLBACK")
except sqlite3.OperationalError as error:
    print(f"   ROLLBACK після тесту: {error}")
print(f"   рядків після «відкату»: {count()}")
db.execute("DELETE FROM articles")

print("4. SAVEPOINT: COMMIT коду закриває лише точку збереження")
db.execute("BEGIN")                            # зовнішня транзакція — її відкотить «фікстура»
db.execute("SAVEPOINT test")                   # код застосунку працює всередині точки збереження
db.execute("INSERT INTO articles VALUES ('уряд-ухвалив-бюджет', 'rbc.ua')")
db.execute("RELEASE SAVEPOINT test")           # це й робить «COMMIT» коду
print(f"   після RELEASE рядків: {count()}")
db.execute("ROLLBACK")
print(f"   після ROLLBACK зовнішньої: {count()}")

print("5. що SQLite пропускає")
db.execute("INSERT INTO articles VALUES ('задовгий', 'rbc.ua.com')")
print("   VARCHAR(5) ←", db.execute("SELECT source FROM articles WHERE slug = 'задовгий'").fetchone()[0])
print("   lower('УРЯД') =", db.execute("SELECT lower('УРЯД')").fetchone()[0])
