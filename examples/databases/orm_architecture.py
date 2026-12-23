"""Compare the same publication rule on two independent in-memory SQLite databases.

Run as a standalone script. No project settings, files or external services required.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Protocol

import django
from django.conf import settings
from django.db import connection, models, transaction
from sqlalchemy import Column, Integer, String, Table, create_engine, event, func, select
from sqlalchemy.orm import Session, registry


class Rejected(Exception):
    pass


class Publications(Protocol):
    def add(self, title: str) -> int: ...
    def record(self, story_id: int) -> None: ...


def publish(repo: Publications, title: str) -> int:
    story_id = repo.add(title)
    repo.record(story_id)
    # Deliberately fail AFTER both writes, as in news_app/services.py.
    moderate(title)
    return story_id


def moderate(title: str) -> None:
    if "казино" in title.lower():
        raise Rejected(title)


@dataclass
class Story:
    title: str
    id: int | None = None


@dataclass
class Entry:
    story_id: int
    id: int | None = None


class SessionPublications:
    def __init__(self, session: Session):
        self.session = session

    def add(self, title):
        story = Story(title)
        self.session.add(story)
        self.session.flush()
        assert story.id is not None
        return story.id

    def record(self, story_id):
        self.session.add(Entry(story_id))
        self.session.flush()


@contextmanager
def sqlalchemy_backend():
    mapper = registry()
    stories = Table("stories", mapper.metadata, Column("id", Integer, primary_key=True),
                    Column("title", String(200), nullable=False))
    entries = Table("entries", mapper.metadata, Column("id", Integer, primary_key=True),
                    Column("story_id", Integer, nullable=False))
    mapper.map_imperatively(Story, stories)
    mapper.map_imperatively(Entry, entries)
    engine = create_engine("sqlite://")
    mapper.metadata.create_all(engine)
    writes = []

    @event.listens_for(engine, "before_cursor_execute")
    def log_insert(conn, cursor, statement, params, context, many):
        if statement.startswith("INSERT"):
            writes.append(statement)

    @contextmanager
    def unit():
        with Session(engine) as session, session.begin():
            yield SessionPublications(session)

    def counts():
        with Session(engine) as reader:
            return tuple(reader.scalar(select(func.count()).select_from(t)) for t in (stories, entries))

    try:
        yield unit, counts, writes
    finally:
        mapper.dispose()
        engine.dispose()


@contextmanager
def django_backend():
    settings.configure(
        DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
        INSTALLED_APPS=[],
    )
    django.setup()

    class DjangoStory(models.Model):
        title = models.CharField(max_length=200)

        class Meta:
            app_label = "lab"
            db_table = "stories"

    class DjangoEntry(models.Model):
        story_id = models.IntegerField()

        class Meta:
            app_label = "lab"
            db_table = "entries"

    with connection.schema_editor() as schema:
        schema.create_model(DjangoStory)
        schema.create_model(DjangoEntry)

    class DjangoPublications:
        def add(self, title):
            story = DjangoStory(title=title)
            story.save()
            return story.pk

        def record(self, story_id):
            DjangoEntry.objects.create(story_id=story_id)

    writes = []

    def log_insert(execute, sql, params, many, context):
        if sql.startswith("INSERT"):
            writes.append(sql)
        return execute(sql, params, many, context)

    @contextmanager
    def unit():
        with transaction.atomic():
            yield DjangoPublications()

    def counts():
        return DjangoStory.objects.count(), DjangoEntry.objects.count()

    with connection.execute_wrapper(log_insert):
        yield unit, counts, writes


def compare(label, backend):
    with backend() as (unit, counts, writes):
        assert counts() == (0, 0)
        try:
            with unit() as repo:
                publish(repo, "Казино")
        except Rejected:
            pass
        else:
            raise AssertionError("The moderation rule did not run")
        assert len(writes) == 2 and counts() == (0, 0)
        print(label, "rollback", len(writes), counts())

        writes.clear()
        with unit() as repo:
            publish(repo, "Рівень води")
        assert len(writes) == 2 and counts() == (1, 1)
        print(label, "commit", len(writes), counts())

        # Counterexample: each operation owns a separate transaction.
        writes.clear()
        with unit() as repo:
            story_id = repo.add("Казино")
        try:
            with unit() as repo:
                repo.record(story_id)
                moderate("Казино")
        except Rejected:
            pass
        assert len(writes) == 2 and counts() == (2, 1)
        print(label, "split", len(writes), counts())


if __name__ == "__main__":
    compare("Django", django_backend)
    compare("SQLAlchemy", sqlalchemy_backend)
