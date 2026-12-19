"""Варіанти колонок: обмежений набір значень (Enum / choices), час створення, NULL.

Для кожного варіанта — DDL, яке отримує база, що повертається в Python і що буде
з неправильним значенням. Найцікавіше — на PostgreSQL:

    DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55440/notes python 06_column_variants.py
"""
import datetime
import enum
import os
import time
import sqlalchemy as sa
from typing import Optional

from sqlalchemy import CheckConstraint, DateTime, Enum, String, create_engine, func, text
from sqlalchemy.exc import DBAPIError, StatementError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.schema import CreateTable

url = os.environ.get("DATABASE_URL", "sqlite:///:memory:")
engine = create_engine(url)
IS_PG = engine.dialect.name == "postgresql"


class Base(DeclarativeBase):
    pass


class RepeatPattern(enum.Enum):            # як choices у Django-моделі Reminder
    NONE = "none"
    DAILY = "daily"
    WEEKLY = "weekly"


# ── 1. Обмежений набір значень: чотири варіанти ─────────────────────────────
class R1String(Base):
    """Рядок + CheckConstraint — як у tables.py проєкту."""
    __tablename__ = "r1_string_check"
    __table_args__ = (CheckConstraint("repeat_pattern IN ('none', 'daily', 'weekly')", name="r1_valid"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    repeat_pattern: Mapped[str] = mapped_column(String(10), default="none")


class R2Enum(Base):
    """Mapped[Enum] — як workload: Mapped[Workload]."""
    __tablename__ = "r2_enum"
    id: Mapped[int] = mapped_column(primary_key=True)
    repeat_pattern: Mapped[RepeatPattern] = mapped_column(default=RepeatPattern.NONE)


class R3EnumValues(Base):
    """Enum, але в базі — значення ('daily'), а не ім'я ('DAILY')."""
    __tablename__ = "r3_enum_values"
    id: Mapped[int] = mapped_column(primary_key=True)
    repeat_pattern: Mapped[RepeatPattern] = mapped_column(
        Enum(RepeatPattern, values_callable=lambda e: [m.value for m in e], name="repeat_pattern_v"),
        default=RepeatPattern.NONE,
    )


class R4EnumVarchar(Base):
    """Enum у Python, а в базі — VARCHAR + CHECK (без окремого типу PostgreSQL)."""
    __tablename__ = "r4_enum_varchar"
    id: Mapped[int] = mapped_column(primary_key=True)
    repeat_pattern: Mapped[RepeatPattern] = mapped_column(
        Enum(RepeatPattern, native_enum=False, create_constraint=True, length=10,
             values_callable=lambda e: [m.value for m in e], name="r4_valid"),
        default=RepeatPattern.NONE,
    )


# ── 2. Час створення: п'ять варіантів ───────────────────────────────────────
class T1(Base):
    """Відео: TIMESTAMP без поясу, база ставить час UTC."""
    __tablename__ = "t1_utc_naive"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime.datetime] = mapped_column(server_default=text("TIMEZONE('utc', now())"))


class T2(Base):
    """Без поясу, now() — локальний час сесії бази."""
    __tablename__ = "t2_naive_now"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime.datetime] = mapped_column(server_default=func.now())


class T3(Base):
    """З поясом, now() — як Django з USE_TZ = True і як у tables.py."""
    __tablename__ = "t3_tz_now"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class T4(Base):
    """Час ставить Python: default= — як auto_now_add у Django."""
    __tablename__ = "t4_python_default"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.datetime.now(datetime.UTC))


class T5(Base):
    """updated_at: onupdate — як auto_now у Django."""
    __tablename__ = "t5_updated_at"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(50), default="")
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# ── 3. NULL: три записи одного й того самого ────────────────────────────────
class N1(Base):
    __tablename__ = "n1_nullable"
    id: Mapped[int] = mapped_column(primary_key=True)
    a: Mapped[Optional[int]]                              # як compensation на відео
    b: Mapped[int | None]                                 # новий запис, Python 3.10+
    c: Mapped[int] = mapped_column(nullable=True)         # явно в mapped_column
    d: Mapped[int]                                        # NOT NULL


print(f"=== база: {engine.dialect.name}\n")
Base.metadata.drop_all(engine)
if IS_PG:
    from sqlalchemy.dialects.postgresql.named_types import CreateEnumType
    print("--- окремий тип у PostgreSQL для R2 і R3:")
    print(CreateEnumType(R2Enum.__table__.c.repeat_pattern.type).compile(engine))
    print(CreateEnumType(R3EnumValues.__table__.c.repeat_pattern.type).compile(engine))
    print()
for t in (R1String, R2Enum, R3EnumValues, R4EnumVarchar, T1, T2, T3, T4, T5, N1):
    ddl = str(CreateTable(t.__table__).compile(engine)).strip()
    print(f"--- {t.__name__}: {t.__doc__ or ''}".rstrip(": "))
    print(ddl, "\n")
Base.metadata.create_all(engine)

print("=== 1. Enum: що лежить у базі і що повертається")
with Session(engine) as s:
    s.add_all([R1String(repeat_pattern="daily"), R2Enum(repeat_pattern=RepeatPattern.DAILY),
               R3EnumValues(repeat_pattern=RepeatPattern.DAILY), R4EnumVarchar(repeat_pattern=RepeatPattern.DAILY)])
    s.commit()
    for t in (R1String, R2Enum, R3EnumValues, R4EnumVarchar):
        raw = s.execute(text(f"SELECT repeat_pattern FROM {t.__tablename__}")).scalar_one()
        obj = s.scalars(sa.select(t)).one()
        print(f"{t.__name__:14} у базі: {raw!r:9} у Python: {obj.repeat_pattern!r}")

print("\n=== 2. Сирий SQL пише 'yearly' в обхід Python")
for t in (R1String, R2Enum, R3EnumValues, R4EnumVarchar):
    with engine.connect() as conn:
        try:
            conn.execute(text(f"INSERT INTO {t.__tablename__} (repeat_pattern) VALUES ('yearly')"))
            conn.commit()
            verdict = "база ПРИЙНЯЛА"
        except DBAPIError as e:
            verdict = "база відмовила: " + str(e.orig).splitlines()[0]
    print(f"{t.__name__:14} {verdict}")
    if verdict == "база ПРИЙНЯЛА":
        with Session(engine) as s:
            try:
                rows = s.scalars(sa.select(t).order_by(t.id)).all()
                print(f"{'':14} читання: {[r.repeat_pattern for r in rows]}")
            except LookupError as e:
                print(f"{'':14} читання: LookupError — {str(e)[:70]}…")

print("\n=== 3. Python пише рядок 'yearly' замість члена Enum")
for t in (R2Enum, R3EnumValues, R4EnumVarchar):
    with Session(engine) as s:
        s.add(t(repeat_pattern="yearly"))
        try:
            s.commit()
            print(f"{t.__name__:14} записано без помилки")
        except StatementError as e:
            print(f"{t.__name__:14} {type(e.orig).__name__}: {str(e.orig).splitlines()[0][:90]}")

print("\n=== 4. Час створення" + (" (часовий пояс сесії бази — Europe/Kyiv)" if IS_PG else " (у SQLite часових поясів немає)"))
with Session(engine) as s:
    if IS_PG:
        s.execute(text("SET TIME ZONE 'Europe/Kyiv'"))
    s.add_all([T2(), T3(), T4(), T5()])
    s.commit()
    s.add(T1())
    try:
        s.commit()
    except DBAPIError as e:
        s.rollback()
        print("T1: TIMEZONE('utc', now()) —", type(e.orig).__name__ + ":", str(e.orig).splitlines()[0])
    if IS_PG:
        s.execute(text("SET TIME ZONE 'Europe/Kyiv'"))
    for t in (T1, T2, T3, T4):
        if s.get(t, 1) is None:
            continue
        print(f"{t.__name__}: {s.get(t, 1).created_at!r}")
    row = s.get(T5, 1)
    time.sleep(1.1)                    # SQLite рахує час до секунди
    before = row.updated_at
    row.title = "змінено"
    s.commit()
    print(f"T5: updated_at до {before:%H:%M:%S.%f}, після UPDATE {row.updated_at:%H:%M:%S.%f}")

Base.metadata.drop_all(engine)
