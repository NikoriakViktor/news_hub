"""Чотири види зв'язків на таблицях нотаток: один до одного, багато до одного, один до багатьох, багато до багатьох.

    User 1 ── 1 UserProfile      OneToOneField     FK + unique=True, relationship без list
    Note N ── 1 Notebook         ForeignKey        FK у «багатьох», relationship на один об'єкт
    Notebook 1 ── N Note         related_name      та сама FK, з іншого боку — list[...]
    Note N ── N Tag              ManyToManyField   таблиця-зв'язка + relationship(secondary=...)

Запуск:  python 10_relationships.py
"""
import warnings

from sqlalchemy import Column, ForeignKey, String, Table, create_engine, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, selectinload
from sqlalchemy.schema import CreateTable


class Base(DeclarativeBase):
    pass


note_tags = Table(                                        # M:N — таблиця-зв'язка
    "note_tags", Base.metadata,
    Column("note_id", ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    profile: Mapped["UserProfile | None"] = relationship(back_populates="user")       # 1:1 — один об'єкт
    notebooks: Mapped[list["Notebook"]] = relationship(back_populates="user")         # 1:N — список


class UserProfile(Base):
    __tablename__ = "user_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)  # unique → 1:1
    bio: Mapped[str] = mapped_column(String(200), default="")
    user: Mapped[User] = relationship(back_populates="profile")


class Notebook(Base):
    __tablename__ = "notebooks"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(100))
    user: Mapped[User] = relationship(back_populates="notebooks")                     # N:1 — один об'єкт
    notes: Mapped[list["Note"]] = relationship(back_populates="notebook")             # 1:N — список


class Tag(Base):
    __tablename__ = "tags"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    notes: Mapped[list["Note"]] = relationship(secondary=note_tags, back_populates="tags")


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    notebook_id: Mapped[int | None] = mapped_column(ForeignKey("notebooks.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    notebook: Mapped[Notebook | None] = relationship(back_populates="notes")          # N:1
    tags: Mapped[list[Tag]] = relationship(secondary=note_tags, back_populates="notes")  # M:N


print("=== DDL (PostgreSQL)")
for t in (UserProfile.__table__, Note.__table__, note_tags):
    print(str(CreateTable(t).compile(dialect=postgresql.psycopg.dialect())).strip(), "\n")

engine = create_engine("sqlite:///:memory:")
Base.metadata.create_all(engine)

with Session(engine) as s:
    olena = User(username="olena", profile=UserProfile(bio="люблю списки"))
    work = Notebook(title="Робота", user=olena)
    home, buy = Tag(name="дім"), Tag(name="покупки")
    milk = Note(title="Купити молоко", notebook=work, tags=[home, buy])
    report = Note(title="Звіт", notebook=work, tags=[home])
    s.add_all([olena, milk, report])
    s.commit()

    print("=== 1:1  olena.profile →", repr(olena.profile.bio), "| profile.user →", olena.profile.user.username)
    print("=== N:1  milk.notebook →", milk.notebook.title)
    print("=== 1:N  work.notes →", [n.title for n in work.notes])
    print("=== M:N  milk.tags →", [t.name for t in milk.tags], "| home.notes →", [n.title for n in home.notes])
    print("=== back_populates: додали нотатку з одного боку — видно з іншого")
    draft = Note(title="Чернетка")
    work.notes.append(draft)
    print("    draft.notebook →", draft.notebook.title, "(ще до commit)")
    s.commit()

    print("\n=== 1:1: другий профіль для olena — unique=True не пускає")
    s.add(UserProfile(user_id=olena.id, bio="другий"))
    try:
        s.commit()
    except IntegrityError as e:
        s.rollback()
        print("    IntegrityError:", str(e.orig))

    print("\n=== M:N: таблиця-зв'язка у базі")
    print("   ", s.execute(select(note_tags)).all())


# Що буде, якщо забути unique=True на 1:1
class Base2(DeclarativeBase):
    pass


class U2(Base2):
    __tablename__ = "u2"
    id: Mapped[int] = mapped_column(primary_key=True)
    profile: Mapped["P2 | None"] = relationship()


class P2(Base2):
    __tablename__ = "p2"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("u2.id"))             # без unique=True


e2 = create_engine("sqlite:///:memory:")
Base2.metadata.create_all(e2)
print("\n=== 1:1 БЕЗ unique=True: база приймає два профілі")
with Session(e2) as s:
    s.add(U2(id=1))
    s.add_all([P2(user_id=1), P2(user_id=1)])
    s.commit()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        p = s.get(U2, 1).profile
    print("    profile →", p.id, "(з двох)")
    for w in caught:
        print("   ", type(w.message).__name__ + ":", str(w.message)[:140])
