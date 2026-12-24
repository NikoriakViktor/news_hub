"""Сховище нотаток на ORM: замість тексту SQL — об'єкти NoteRow і запити select().

Що змінилось порівняно з кроком 2 (метод → що було → що стало):
    list    SELECT ... WHERE title LIKE :pattern     select(NoteRow).where(NoteRow.title.contains(search))
    get     SELECT ... WHERE id = :id                session.get(NoteRow, note_id)
    create  INSERT ... RETURNING                     session.add(NoteRow(...)) + commit()
    update  UPDATE notes SET ...                     змінити атрибути об'єкта + commit()
    delete  DELETE FROM notes WHERE id = :id         session.delete(row) + commit()

Значення в SQL і далі йдуть параметрами — тепер їх підставляє SQLAlchemy.

Django ORM — те саме іншими словами:
    Note.objects.filter(title__contains=search)      select(NoteRow).where(NoteRow.title.contains(search))
    Note.objects.get(pk=note_id)                      session.get(NoteRow, note_id)
    Note.objects.create(...) / note.save()            session.add(row); session.commit()
    note.delete()                                     session.delete(row); session.commit()
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .schemas import Note, NoteCreate, NoteStats, User, UserCreate
from .security import hash_password
from .tables import NoteRow, UserRow


class NoteStorage:
    """Нотатки ОДНОГО користувача (owner_id). Чужих нотаток це сховище не бачить узагалі.

    Крок 3 auth: кожен запит фільтрується за owner_id. Тому чужа нотатка — «немає» (None → 404),
    а не «є, але не можна» (403): не підказуємо, що нотатка з таким id існує.
    Django + DRF: Note.objects.filter(owner=request.user) у selectors.py — той самий фільтр.
    """

    def __init__(self, session: Session, owner_id: int) -> None:
        self.session = session
        self.owner_id = owner_id

    def list(self, search: str = "", done: bool | None = None, skip: int = 0, limit: int = 10) -> list[Note]:
        """Запит складаємо по шматку, як у кроках 1–2, але з методів, а не з рядків."""
        query = select(NoteRow).where(NoteRow.owner_id == self.owner_id, NoteRow.title.contains(search))
        if done is not None:
            query = query.where(NoteRow.done == done)
        query = query.order_by(NoteRow.id).offset(skip).limit(limit)
        return [Note.model_validate(row) for row in self.session.scalars(query)]

    def stats(self) -> NoteStats:
        """Скільки нотаток у власника: усього і виконаних — одним запитом COUNT, без читання рядків."""
        query = select(func.count(), func.count().filter(NoteRow.done)).where(NoteRow.owner_id == self.owner_id)
        total, done = self.session.execute(query).one()
        return NoteStats(total=total, done=done, open=total - done)

    def get(self, note_id: int) -> Note | None:
        """Нотатка за id або None. session.get шукає за первинним ключем."""
        row = self._own_row(note_id)
        return Note.model_validate(row) if row else None

    def create(self, data: NoteCreate) -> Note:
        """Новий об'єкт → add → commit. Після commit база вже видала id, а refresh перечитує рядок."""
        row = NoteRow(**data.model_dump(), owner_id=self.owner_id)      # власник — з токена, не з тіла
        self.session.add(row)
        self.session.commit()
        self.session.refresh(row)
        return Note.model_validate(row)

    def update(self, note_id: int, changes: dict) -> Note:
        """Змінюємо атрибути об'єкта — SQLAlchemy сам складе UPDATE лише для змінених колонок."""
        row = self._own_row(note_id)
        for field, value in changes.items():
            setattr(row, field, value)
        self.session.commit()
        self.session.refresh(row)
        return Note.model_validate(row)

    def _own_row(self, note_id: int) -> NoteRow | None:
        """Рядок за id, лише якщо він належить owner_id. session.get шукає лише за id — тому окремий select."""
        return self.session.scalar(select(NoteRow).where(NoteRow.id == note_id, NoteRow.owner_id == self.owner_id))

    def delete(self, note_id: int) -> None:
        """Знайти і видалити об'єкт."""
        self.session.delete(self._own_row(note_id))
        self.session.commit()


class UserStorage:
    """Користувачі в таблиці users. Пароль одразу перетворюємо на хеш — сам пароль ніде не зберігається."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_by_username(self, username: str) -> UserRow | None:
        """Рядок таблиці (з хешем) — потрібен для перевірки пароля; назовні його не віддаємо."""
        return self.session.scalar(select(UserRow).where(UserRow.username == username))

    def create(self, data: UserCreate) -> User:
        row = UserRow(username=data.username, password_hash=hash_password(data.password))
        self.session.add(row)
        self.session.commit()
        self.session.refresh(row)
        return User.model_validate(row)
