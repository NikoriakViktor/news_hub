"""SELECT для кожного виду зв'язку — з SQL, який іде в базу, і аналогом у Django.

Таблиці й дані — ті самі, що в 10_relationships.py:
    olena: профіль; записники «Робота» (Купити молоко, Звіт, Чернетка) і «Дім» (Полити квіти)
    taras: профіль; записники «Спорт» (Біг) і «Ідеї» (порожній)
    теги olena: «дім» → Купити молоко, Звіт, Полити квіти;  «покупки» → Купити молоко

Запуск:  python 11_relationship_selects.py
"""
from sqlalchemy import Column, ForeignKey, String, Table, create_engine, event, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, joinedload, mapped_column, relationship, selectinload


class Base(DeclarativeBase):
    pass


note_tags = Table(
    "note_tags", Base.metadata,
    Column("note_id", ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    profile: Mapped["UserProfile | None"] = relationship(back_populates="user")
    notebooks: Mapped[list["Notebook"]] = relationship(back_populates="user")


class UserProfile(Base):
    __tablename__ = "user_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    city: Mapped[str] = mapped_column(String(50), default="")
    user: Mapped[User] = relationship(back_populates="profile")


class Notebook(Base):
    __tablename__ = "notebooks"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(100))
    user: Mapped[User] = relationship(back_populates="notebooks")
    notes: Mapped[list["Note"]] = relationship(back_populates="notebook", order_by="Note.id")


class Tag(Base):
    __tablename__ = "tags"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    notes: Mapped[list["Note"]] = relationship(secondary=note_tags, back_populates="tags", order_by="Note.id")


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    notebook_id: Mapped[int | None] = mapped_column(ForeignKey("notebooks.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    notebook: Mapped[Notebook | None] = relationship(back_populates="notes")
    tags: Mapped[list[Tag]] = relationship(secondary=note_tags, back_populates="notes", order_by="Tag.id")


engine = create_engine("sqlite:///:memory:")
Base.metadata.create_all(engine)

with Session(engine) as s:
    olena = User(username="olena", profile=UserProfile(city="Київ"))
    taras = User(username="taras", profile=UserProfile(city="Львів"))
    work = Notebook(title="Робота", user=olena)
    garden = Notebook(title="Дім", user=olena)
    sport = Notebook(title="Спорт", user=taras)
    ideas = Notebook(title="Ідеї", user=taras)                # порожній записник
    home, buy = Tag(name="дім"), Tag(name="покупки")
    s.add_all([ideas,
        Note(title="Купити молоко", notebook=work, tags=[home, buy]),
        Note(title="Звіт", notebook=work, tags=[home]),
        Note(title="Чернетка", notebook=work),
        Note(title="Полити квіти", notebook=garden, tags=[home]),
        Note(title="Біг", notebook=sport),
    ])
    s.commit()

SQL: list[str] = []


@event.listens_for(engine, "before_cursor_execute")
def _log(conn, cursor, statement, parameters, context, executemany):
    SQL.append(" ".join(statement.split()) + (f"   {parameters}" if parameters else ""))


def show(label, django, fn):
    SQL.clear()
    with Session(engine) as s:
        result = fn(s)
    print(f"--- {label}")
    print(f"    Django: {django}")
    for q in SQL:
        print("    SQL:", q)
    print("    →", result, "\n")


titles = lambda notes: [n.title for n in notes]

print("=================== 1:1  User ── UserProfile")
show("користувачі з Києва (фільтр через профіль)",
     'User.objects.filter(profile__city="Київ")',
     lambda s: [u.username for u in s.scalars(select(User).join(User.profile).where(UserProfile.city == "Київ"))])
show("користувач разом з профілем — один запит",
     'User.objects.select_related("profile")',
     lambda s: [(u.username, u.profile.city) for u in s.scalars(select(User).options(joinedload(User.profile)))])

print("=================== N:1  Note → Notebook")
show("нотатки із записника «Робота»",
     'Note.objects.filter(notebook__title="Робота")',
     lambda s: titles(s.scalars(select(Note).join(Note.notebook).where(Notebook.title == "Робота"))))
show("те саме через has() — EXISTS замість JOIN",
     'Note.objects.filter(notebook__title="Робота")',
     lambda s: titles(s.scalars(select(Note).where(Note.notebook.has(Notebook.title == "Робота")))))
show("нотатки Олени — через два зв'язки: Note → Notebook → User",
     'Note.objects.filter(notebook__user__username="olena")',
     lambda s: titles(s.scalars(select(Note).join(Note.notebook).join(Notebook.user)
                                .where(User.username == "olena").order_by(Note.id))))

print("=================== 1:N  Notebook → notes")
show("записники, де є нотатка зі словом «молоко» — any()",
     'Notebook.objects.filter(notes__title__contains="молоко").distinct()',
     lambda s: [nb.title for nb in s.scalars(select(Notebook).where(Notebook.notes.any(Note.title.contains("молоко"))))])
show("скільки нотаток у кожному записнику — outerjoin + group_by",
     'Notebook.objects.annotate(n=Count("notes")).values_list("title", "n")',
     lambda s: s.execute(select(Notebook.title, func.count(Note.id)).outerjoin(Notebook.notes)
                         .group_by(Notebook.id).order_by(Notebook.id)).all())
show("записники без жодної нотатки — ~any()",
     'Notebook.objects.filter(notes__isnull=True)',
     lambda s: [nb.title for nb in s.scalars(select(Notebook).where(~Notebook.notes.any()))])

print("=================== M:N  Note ── Tag")
show("нотатки з тегом «дім» — JOIN через таблицю-зв'язку",
     'Note.objects.filter(tags__name="дім")',
     lambda s: titles(s.scalars(select(Note).join(Note.tags).where(Tag.name == "дім").order_by(Note.id))))
show("нотатки з тегом «покупки» — any()",
     'Note.objects.filter(tags__name="покупки")',
     lambda s: titles(s.scalars(select(Note).where(Note.tags.any(Tag.name == "покупки")))))
show("нотатки з ОБОМА тегами «дім» і «покупки» — group_by + having",
     'Note.objects.filter(tags__name="дім").filter(tags__name="покупки")',
     lambda s: titles(s.scalars(select(Note).join(Note.tags).where(Tag.name.in_(["дім", "покупки"]))
                                .group_by(Note.id).having(func.count(Tag.id) == 2))))
show("нотатки без тегів",
     'Note.objects.filter(tags__isnull=True)',
     lambda s: titles(s.scalars(select(Note).where(~Note.tags.any()).order_by(Note.id))))
show("скільки нотаток на тег",
     'Tag.objects.annotate(n=Count("notes")).values_list("name", "n")',
     lambda s: s.execute(select(Tag.name, func.count(note_tags.c.note_id)).outerjoin(note_tags)
                         .group_by(Tag.id).order_by(Tag.id)).all())
show("нотатки з тегами — selectinload, без N+1",
     'Note.objects.prefetch_related("tags")',
     lambda s: [(n.title, [t.name for t in n.tags])
                for n in s.scalars(select(Note).options(selectinload(Note.tags)).order_by(Note.id))])

print("=================== M:N: додати й прибрати тег")
SQL.clear()
with Session(engine) as s:
    milk = s.scalars(select(Note).where(Note.title == "Купити молоко")).one()
    buy = s.scalars(select(Tag).where(Tag.name == "покупки")).one()
    report = s.scalars(select(Note).where(Note.title == "Звіт")).one()
    SQL.clear()
    milk.tags.remove(buy)                                   # Django: milk.tags.remove(buy)
    report.tags.append(buy)                                 # Django: report.tags.add(buy)
    s.commit()
print("    Django: milk.tags.remove(buy); report.tags.add(buy)")
for q in SQL:
    print("    SQL:", q)
with Session(engine) as s:
    print("    →", s.execute(select(Note.title, Tag.name).join(Note.tags).order_by(Note.id, Tag.id)).all())
