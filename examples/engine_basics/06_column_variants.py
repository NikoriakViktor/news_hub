"""Варіанти колонок у FastAPI: обмежений набір значень (Enum / choices), час створення, NULL — і хто зупиняє погане значення.

Історія: Друге питання Тараса: хто в новій версії API не пустить у нагадування Олени repeat_pattern «yearly»,
якого немає в choices? І як записати час створення і NULL (розділ 11+).

Біль: POST /reminders приймає repeat_pattern="yearly", якого немає в списку; у Django choices
перевіряє лише форма / full_clean(), а в базі обмеження немає — і сирий SQL або інша програма пише що
завгодно. З часом те саме: клієнт отримує created_at то з поясом, то без. SQLAlchemy дає кілька варіантів
колонки: рядок + CheckConstraint, Mapped[Enum] (у базі ІМ'Я члена), Enum зі значеннями, Enum як VARCHAR + CHECK;
для часу — server_default=func.now(), DateTime(timezone=True), default= у Python, onupdate=.
Тут видно три шари захисту: Pydantic-схема з Enum → 422, INSERT до бази не йде (на PostgreSQL сесія встигає
надіслати лише службовий SET TIME ZONE); CHECK / тип ENUM у базі → IntegrityError / DataError (застосунок
перетворює на 422); і випадки, коли SQLite мовчки приймає погане значення, а читання потім падає з LookupError (500).
Межа: Alembic autogenerate не бачить нового значення Enum і зміненого CHECK (блок 6: compare_metadata, міграцію
пишуть руками); TIMEZONE('utc', now()) є лише в PostgreSQL; now() у PostgreSQL — час початку транзакції, а не
«зараз» (PATCH /t5/1 чекає 1,1 с усередині транзакції, і updated_at цього не бачить; SQLite бачить).

Найцікавіше — на PostgreSQL:

    DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 06_column_variants.py
"""
import datetime
import enum
import time
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated, Literal, Optional

import sqlalchemy as sa
from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import CheckConstraint, DateTime, Enum, String, create_engine, func, text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.schema import CreateTable

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from http_trace import DB_NAME, IS_PG, URL, install, memory_sqlite, quiet, send, watch

engine = create_engine(URL, echo=True, **memory_sqlite(URL))
watch(engine)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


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
    """Як у поширених прикладах: TIMESTAMP без поясу, база ставить час UTC."""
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
    a: Mapped[Optional[int]]                              # як у поширених прикладах
    b: Mapped[int | None]                                 # новий запис, Python 3.10+
    c: Mapped[int] = mapped_column(nullable=True)         # явно в mapped_column
    d: Mapped[int]                                        # NOT NULL


R = {"r1": R1String, "r2": R2Enum, "r3": R3EnumValues, "r4": R4EnumVarchar}
T = {"t1": T1, "t2": T2, "t3": T3, "t4": T4}


@asynccontextmanager
async def lifespan(app: FastAPI):
    with quiet():
        Base.metadata.drop_all(engine)
    print("--- старт (lifespan): create_all надсилає такий DDL")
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
    with quiet():
        Base.metadata.create_all(engine)
    yield
    with quiet():
        Base.metadata.drop_all(engine)
    engine.dispose()


app = FastAPI(lifespan=lifespan)
install(app)


@app.exception_handler(IntegrityError)
@app.exception_handler(DataError)
async def db_rejected(request, exc):
    """База відмовила (CHECK, тип ENUM) → 422 з причиною, а не 500."""
    return JSONResponse(status_code=422, content={"detail": "база відмовила",
                                                  "error": f"{type(exc.orig).__name__}: {str(exc.orig).splitlines()[0]}"})


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        if IS_PG:
            session.execute(text("SET TIME ZONE 'Europe/Kyiv'"))     # часовий пояс сесії бази
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


class ReminderIn(BaseModel):
    repeat_pattern: RepeatPattern          # Pydantic перевіряє значення ДО бази


class ReminderLooseIn(BaseModel):
    repeat_pattern: str                    # будь-який рядок — перевіряти буде лише база


def row_out(session: Session, model, obj) -> dict:
    raw = session.execute(text(f"SELECT repeat_pattern FROM {model.__tablename__} WHERE id = :id"), {"id": obj.id}).scalar_one()
    return {"id": obj.id, "у базі": raw, "у Python": repr(obj.repeat_pattern)}


@app.post("/reminders/{variant}", status_code=201)
def create_reminder(variant: Literal["r1", "r2", "r3", "r4"], data: ReminderIn, session: SessionDep) -> dict:
    """Django: Reminder.objects.create(repeat_pattern=...). R1 — рядок, тому в нього кладемо .value."""
    model = R[variant]
    obj = model(repeat_pattern=data.repeat_pattern.value if model is R1String else data.repeat_pattern)
    session.add(obj)
    session.commit()
    return row_out(session, model, obj)


@app.post("/reminders/{variant}/loose", status_code=201)
def create_reminder_loose(variant: Literal["r1", "r2", "r3", "r4"], data: ReminderLooseIn, session: SessionDep) -> dict:
    """Схема без Enum: рядок 'yearly' доходить до ORM і бази."""
    session.add(R[variant](repeat_pattern=data.repeat_pattern))
    session.commit()
    return {"записано": data.repeat_pattern}


@app.post("/reminders/{variant}/raw-sql", status_code=201)
def create_reminder_raw(variant: Literal["r1", "r2", "r3", "r4"], session: SessionDep) -> dict:
    """Сирий SQL в обхід Python — як інша програма або ручний INSERT у psql."""
    session.execute(text(f"INSERT INTO {R[variant].__tablename__} (repeat_pattern) VALUES ('yearly')"))
    session.commit()
    return {"записано": "yearly"}


@app.get("/reminders/{variant}")
def list_reminders(variant: Literal["r1", "r2", "r3", "r4"], session: SessionDep) -> list:
    model = R[variant]
    return [o.repeat_pattern if model is R1String else o.repeat_pattern.value
            for o in session.scalars(sa.select(model).order_by(model.id))]


@app.post("/times/{variant}", status_code=201)
def create_time(variant: Literal["t1", "t2", "t3", "t4"], session: SessionDep) -> dict:
    obj = T[variant]()
    session.add(obj)
    session.commit()
    return {"created_at": obj.created_at, "repr": repr(obj.created_at)}


@app.post("/t5", status_code=201)
def create_t5(session: SessionDep) -> dict:
    obj = T5()
    session.add(obj)
    session.commit()
    return {"id": obj.id, "updated_at": obj.updated_at}


@app.patch("/t5/{t5_id}")
def update_t5(t5_id: int, session: SessionDep) -> dict:
    obj = session.get(T5, t5_id)           # транзакція вже почалась (BEGIN)
    before = obj.updated_at
    obj.title = "змінено"
    time.sleep(1.1)                        # повільна робота всередині транзакції (SQLite рахує час до секунди)
    clock = None
    if IS_PG:                              # справжній «зараз»; autoflush спершу надішле UPDATE
        clock = session.execute(text("SELECT clock_timestamp()")).scalar_one()
    session.commit()                       # onupdate=func.now() → UPDATE … updated_at=now()
    session.refresh(obj)
    out = {"до": f"{before:%H:%M:%S.%f}", "після UPDATE": f"{obj.updated_at:%H:%M:%S.%f}"}
    if clock is not None:
        out["clock_timestamp() одразу після UPDATE"] = f"{clock:%H:%M:%S.%f}"
    return out


# ── 4. Через пів року: «щомісяця» — у класах з'явився MONTHLY, у CHECK — 'monthly' ──────────
class RepeatPatternLater(enum.Enum):
    NONE = "none"
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"                    # нове значення


class Later(DeclarativeBase):              # ті самі таблиці, як вони виглядають у коді через пів року
    pass


class R1Later(Later):
    __tablename__ = "r1_string_check"
    __table_args__ = (CheckConstraint("repeat_pattern IN ('none', 'daily', 'weekly', 'monthly')", name="r1_valid"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    repeat_pattern: Mapped[str] = mapped_column(String(10), default="none")


class R2Later(Later):
    __tablename__ = "r2_enum"
    id: Mapped[int] = mapped_column(primary_key=True)
    repeat_pattern: Mapped[RepeatPatternLater] = mapped_column(Enum(RepeatPatternLater, name="repeatpattern"))


class R3Later(Later):
    __tablename__ = "r3_enum_values"
    id: Mapped[int] = mapped_column(primary_key=True)
    repeat_pattern: Mapped[RepeatPatternLater] = mapped_column(
        Enum(RepeatPatternLater, values_callable=lambda e: [m.value for m in e], name="repeat_pattern_v"))


class R4Later(Later):
    __tablename__ = "r4_enum_varchar"
    id: Mapped[int] = mapped_column(primary_key=True)
    repeat_pattern: Mapped[RepeatPatternLater] = mapped_column(
        Enum(RepeatPatternLater, native_enum=False, create_constraint=True, length=10,
             values_callable=lambda e: [m.value for m in e], name="r4_valid"))


def autogenerate_diff() -> list:
    """Те саме порівняння, яке робить `alembic revision --autogenerate`: класи (Later) ↔ жива база."""
    tables = set(Later.metadata.tables)
    with quiet(), engine.connect() as conn:
        context = MigrationContext.configure(conn, opts={
            "include_name": lambda name, type_, parent: type_ != "table" or name in tables})
        return compare_metadata(context, Later.metadata)


print(f"=== база: {DB_NAME}\n")
with TestClient(app, raise_server_exceptions=False) as client:
    print("=== 1. Enum: що лежить у базі і що повертається (POST з правильним значенням)")
    for v in R:
        send(client, "POST", f"/reminders/{v}", json={"repeat_pattern": "daily"})

    print("\n=== 2. Шар 1 — Pydantic: схема з Enum не пускає 'yearly' (422, INSERT не відправлено)")
    send(client, "POST", "/reminders/r2", json={"repeat_pattern": "yearly"})

    print("\n=== 3. Шар 2 — база: схема без Enum, рядок 'yearly' доходить до INSERT")
    for v in R:
        send(client, "POST", f"/reminders/{v}/loose", json={"repeat_pattern": "yearly"})

    print("\n=== 4. Сирий SQL пише 'yearly' в обхід Python, потім GET читає таблицю")
    for v in R:
        send(client, "POST", f"/reminders/{v}/raw-sql")
        send(client, "GET", f"/reminders/{v}")

    print("\n=== 5. Час створення" + (" (часовий пояс сесії бази — Europe/Kyiv)" if IS_PG else " (у SQLite часових поясів немає)"))
    for v in T:
        send(client, "POST", f"/times/{v}")
    send(client, "POST", "/t5")
    send(client, "PATCH", "/t5/1")

    print("\n=== 6. Через пів року: MONTHLY у класах, 'monthly' у CHECK — що бачить alembic revision --autogenerate")
    diff = autogenerate_diff()
    print(f"compare_metadata (класи ↔ база): змін {len(diff)} → {diff}")
