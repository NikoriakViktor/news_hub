"""Ті самі таблиці, що в hello_app/models.py Django-проєкту нотаток, — на SQLAlchemy 2.

Зв'язки (як у Django):
    User ──1:1──► UserProfile
    User ──1:N──► Notebook, Note, Tag, TodoList, ShoppingList
    Notebook ──1:N──► Note         (SET NULL)
    Note ──M:N──► Tag              (таблиця-зв'язка note_tags — тут пишемо її самі)
    Note ──1:N──► Reminder         (CASCADE)
    TodoList ──1:N──► TodoItem     (CASCADE)
    ShoppingList ──1:N──► ShopItem (CASCADE)

Чого Django дає готовим, а тут пишемо самі:
    User           — у Django це django.contrib.auth; тут — своя таблиця users
    id             — у Django додається сам; тут — явно
    M:N            — у Django ManyToManyField створює таблицю сам; тут — Table(...)
    choices        — у Django перевіряє форма/серіалізатор; тут — CheckConstraint у базі (або Pydantic)
    Meta.ordering  — у SQLAlchemy порядку за замовчуванням немає: .order_by(...) у кожному запиті
"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint, Column, DateTime, ForeignKey, Index, Numeric, String, Table, Text,
    UniqueConstraint, func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Спільний предок: Base.metadata знає всі таблиці."""

    # Час — з часовим поясом, як у Django з USE_TZ = True
    type_annotation_map = {datetime: DateTime(timezone=True)}


# ── M:N — таблиці-зв'язки. У Django їх створює ManyToManyField. ─────────────
note_tags = Table(
    "note_tags", Base.metadata,
    Column("note_id", ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)
todo_list_shared_with = Table(
    "todo_list_shared_with", Base.metadata,
    Column("todo_list_id", ForeignKey("todo_lists.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
)
shopping_list_shared_with = Table(
    "shopping_list_shared_with", Base.metadata,
    Column("shopping_list_id", ForeignKey("shopping_lists.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
)


class User(Base):
    """У Django — django.contrib.auth.models.User (таблиця auth_user). Тут — своя, мінімальна."""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(150), unique=True)
    email: Mapped[str] = mapped_column(String(254), default="")
    password_hash: Mapped[str] = mapped_column(String(128))
    is_active: Mapped[bool] = mapped_column(default=True)
    date_joined: Mapped[datetime] = mapped_column(server_default=func.now())

    profile: Mapped["UserProfile | None"] = relationship(back_populates="user")
    notes: Mapped[list["Note"]] = relationship(back_populates="user")
    notebooks: Mapped[list["Notebook"]] = relationship(back_populates="user")


class UserProfile(Base):
    __tablename__ = "user_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)  # 1:1
    display_name: Mapped[str] = mapped_column(String(100), default="")
    avatar_url: Mapped[str] = mapped_column(String(200), default="")
    timezone: Mapped[str] = mapped_column(String(50), default="UTC")
    bio: Mapped[str] = mapped_column(Text, default="")

    user: Mapped[User] = relationship(back_populates="profile")


class Tag(Base):
    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("user_id", "name"),)          # Meta.unique_together

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(50))
    color: Mapped[str] = mapped_column(String(7), default="#808080")

    notes: Mapped[list["Note"]] = relationship(secondary=note_tags, back_populates="tags")


class Notebook(Base):
    __tablename__ = "notebooks"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text, default="")
    color: Mapped[str] = mapped_column(String(7), default="#4A90E2")
    is_default: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())    # auto_now_add

    user: Mapped[User] = relationship(back_populates="notebooks")
    notes: Mapped[list["Note"]] = relationship(back_populates="notebook")


class Note(Base):
    __tablename__ = "notes"
    __table_args__ = (
        Index("cnote_user_pinned_idx", "user_id", "is_pinned"),
        CheckConstraint("priority >= 1 AND priority <= 4", name="cnote_priority_valid_range"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    notebook_id: Mapped[int | None] = mapped_column(ForeignKey("notebooks.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[int] = mapped_column(default=1)
    is_pinned: Mapped[bool] = mapped_column(default=False)
    is_archived: Mapped[bool] = mapped_column(default=False)
    due_date: Mapped[date | None]                                     # НОВЕ: міграція 0002
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())                      # auto_now_add
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())  # auto_now

    user: Mapped[User] = relationship(back_populates="notes")
    notebook: Mapped[Notebook | None] = relationship(back_populates="notes")
    # passive_deletes=True: рядки note_tags і reminders при видаленні нотатки стирає сама база (ON DELETE CASCADE)
    tags: Mapped[list[Tag]] = relationship(secondary=note_tags, back_populates="notes", passive_deletes=True)
    reminders: Mapped[list["Reminder"]] = relationship(back_populates="note", cascade="all, delete-orphan",
                                                       passive_deletes=True)


# Індекс зі спадним порядком (Django: fields=['user', '-updated_at']) — після класу, бо потрібна колонка Note.updated_at
Index("cnote_user_updated_idx", Note.user_id, Note.updated_at.desc())


class Reminder(Base):
    __tablename__ = "reminders"
    __table_args__ = (
        CheckConstraint("repeat_pattern IN ('none', 'daily', 'weekly', 'monthly')", name="reminder_repeat_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    note_id: Mapped[int] = mapped_column(ForeignKey("notes.id", ondelete="CASCADE"))
    remind_at: Mapped[datetime]
    message: Mapped[str] = mapped_column(String(500), default="")
    is_sent: Mapped[bool] = mapped_column(default=False)
    repeat_pattern: Mapped[str] = mapped_column(String(20), default="none")

    note: Mapped[Note] = relationship(back_populates="reminders")


class TodoList(Base):
    __tablename__ = "todo_lists"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    is_completed: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    items: Mapped[list["TodoItem"]] = relationship(back_populates="todo_list", cascade="all, delete-orphan")
    shared_with: Mapped[list[User]] = relationship(secondary=todo_list_shared_with)


class TodoItem(Base):
    __tablename__ = "todo_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    todo_list_id: Mapped[int] = mapped_column(ForeignKey("todo_lists.id", ondelete="CASCADE"))
    text: Mapped[str] = mapped_column(String(500))
    is_done: Mapped[bool] = mapped_column(default=False)
    order_position: Mapped[int] = mapped_column(default=0)
    due_date: Mapped[date | None]

    todo_list: Mapped[TodoList] = relationship(back_populates="items")


class ShoppingList(Base):
    __tablename__ = "shopping_lists"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    store_name: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    items: Mapped[list["ShopItem"]] = relationship(back_populates="shopping_list", cascade="all, delete-orphan")
    shared_with: Mapped[list[User]] = relationship(secondary=shopping_list_shared_with)


class ShopItem(Base):
    __tablename__ = "shop_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="cshop_item_positive_qty"),
        CheckConstraint("unit IN ('шт', 'кг', 'л', 'г')", name="shop_item_unit_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    shopping_list_id: Mapped[int] = mapped_column(ForeignKey("shopping_lists.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=1)
    unit: Mapped[str] = mapped_column(String(5), default="шт")
    is_purchased: Mapped[bool] = mapped_column(default=False)
    estimated_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))

    shopping_list: Mapped[ShoppingList] = relationship(back_populates="items")
