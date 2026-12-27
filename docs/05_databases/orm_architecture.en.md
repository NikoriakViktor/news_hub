---
title: "Active Record vs Data Mapper: Django ORM and SQLAlchemy"
description: "How Django ORM and SQLAlchemy differ by design: Active Record vs Data Mapper, who saves an object, and why a rollback did not undo a record. With a test."
---

# Active Record vs Data Mapper: Django ORM and SQLAlchemy

**In short.** In Django an object saves itself: `story.save()`, which is Active Record. In SQLAlchemy a class describes the data and the session saves it, which is Data Mapper. Without an explicit transaction Django commits every `save()` separately, while a SQLAlchemy session gathers changes until `commit()`, so they can be undone together.

Dmytro is moving news publishing from Django to FastAPI. Taras brings a bug report. Moderation rejected an item, but readers already see it in the feed. The publication log is empty.

"But I moved to SQLAlchemy. Wasn't the session supposed to roll everything back?"

"Show me the place where the first write became final."

**The problem conditions.** The log here holds only successful publications. The news item and the log entry about it must appear together. A moderation rejection must leave both tables unchanged. A log of attempts would be a different task.

## Predict the result

Imagine that the database has already run both `INSERT`s. At that moment a `Rejected` exception is raised. How many **new** rows will a reader see after the operation ends?

| Variant | Where the first transaction ended | Your prediction for news and log |
|---|---|---|
| Django, two ordinary writes with autocommit | Each write is committed separately | ? |
| Django, both writes in one `atomic()` | The exception leaves the block | ? |
| SQLAlchemy, two `flush()` calls in one `session.begin()` | The exception leaves the block | ? |
| SQLAlchemy, a first `commit()` before the log | The second transaction ends with an error | ? |

??? success "Open after your own prediction"
    In the first case **both** records stay. In the second and third, **neither** does. In the fourth **only the news item** stays. The fourth result is exactly what Taras saw. To explain it, it is enough to find out which writes still belonged to an open transaction at the moment of the rejection.

## Four questions before the code

| Question | Pattern | Sign in the code |
|---|---|---|
| Can an object ask to be saved by itself? | Active Record | `story.save()` |
| Where is the correspondence between class and table described? | Data Mapper | `mapper.map_imperatively(Story, stories)` |
| What does the service call the operations on the storage? | Repository | `repo.add(title)`, `repo.latest(10)` |
| Who coordinates the changes of one scenario? | Unit of Work | The session tracks objects and applies the changes. The service sets the boundary at which they are committed |

The first two approaches divide the responsibility for saving in different ways. The other questions come up in both designs. In Django you can also single out a repository, and in SQLAlchemy you can work without a repository class of your own.

## One object in two implementations

### Django and Active Record

The title `Рівень води` in the code means "Water level".

```python
story = DjangoStory(title="Рівень води")
story.save()
story_id = story.pk
```

An instance of a Django model has a `save()` method. In this example it does an insert. Search is available through the class manager, for example `DjangoStory.objects.filter(title="Рівень води")`. This expression builds a `QuerySet`. Building it does not read any rows yet.

"If `save()` has already returned the key, can the write still be undone?"

"Look at the outer block. Inside `transaction.atomic()` that key is already usable for the second write. Both changes can still be rolled back. A nested `atomic()` usually creates a savepoint, so leaving it successfully does not guarantee a final commit either."

### SQLAlchemy and Data Mapper

Dmytro simplifies the class to two fields. Where do you give the table name now?

```python
@dataclass
class Story:
    title: str
    id: int | None = None

mapper = registry()
stories = Table(
    "stories", mapper.metadata,
    Column("id", Integer, primary_key=True),
    Column("title", String(200), nullable=False),
)
mapper.map_imperatively(Story, stories)
```

You can read the class without knowing anything about SQL. At configuration time the mapper connects it with the table. SQLAlchemy equips the attributes with a change tracking mechanism. The class itself does not declare `save()`.

```python
story = Story("Рівень води")
session.add(story)
session.flush()
story_id = story.id
```

In the [previous lab](session_lab.md) the class inherited from `Base` and declared `Mapped`. That is **declarative mapping**. Here we deliberately used **imperative mapping**, to physically separate the table description from the class. Both ways create a mapper. For the main project of the book we keep the declarative variant.

**A trap.** Add a `rename(new_title)` method to `Story`. Will it stop being an object mapped through Data Mapper? No. Checking the rules for a title can belong to the object, even when the session runs the SQL.

## Where Repository ends and Unit of Work begins

Dmytro wants to check the publishing rule without FastAPI, a router or an HTTP client. In the service he keeps only the sequence of actions.

```python
def publish(repo: Publications, title: str) -> int:
    story_id = repo.add(title)
    repo.record(story_id)
    moderate(title)
    return story_id
```

For the experiment, moderation is put last on purpose. That way you can see how the system behaves when part of the work has already been done. A simple title check in an ordinary service is better done earlier.

`Publications` is a small protocol for both operations. In the [fuller News Hub example](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/news_app/services.py) they are split between `uow.news.add(...)` and `uow.audit.record(...)`. The news repository hides the search, the insert and the conversion of `NewsRow` into `News`. That conversion is a separate decision of the application. The ORM mapper itself has already connected `NewsRow` with the table.

```mermaid
flowchart TD
    P["Publishing service"] --> U["One unit of work"]
    U --> N["News repository"]
    U --> A["Publication log"]
    N --> S["Shared session"]
    A --> S
```

**Why is one session not enough?** If `add` calls `commit()`, it also commits all the other changes already accumulated in this session. The next operation can start a new transaction on the same `Session` object. One session instance can live through several transactions one after another.

In SQLAlchemy the session already implements the **Unit of Work** mechanism. It tracks new, changed and deleted objects, and during `flush` it arranges the matching SQL commands. Your own [SqlUnitOfWork](transactions_and_uow.md#uow) adds the application's rules: which repositories work together, who is allowed to call `commit` and what to do on exit. In Django, `atomic()` sets the transaction boundaries. It does not collect changes of arbitrary Python objects to write them automatically.

## Run the same scenario twice

From the repository root, in a virtual environment with Python 3.12, run

```bash
python -m pip install "Django>=5.2,<6.1" "SQLAlchemy>=2.0,<2.2"
python examples/databases/orm_architecture.py
```

The [experiment code with checks](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/orm_architecture.py) creates two independent in-memory SQLite databases. The schemas are the same in meaning. The `story_id` field here is a plain integer. The foreign key constraint is covered [separately](session_lab.md). Synchronous code helps you see the transaction boundary without switching between tasks.

In both implementations the service is called inside `with unit() as repo`. Here is what each context manager opens.

### Django

```python
@contextmanager
def unit():
    with transaction.atomic():
        yield DjangoPublications()
```

### SQLAlchemy

```python
@contextmanager
def unit():
    with Session(engine) as session, session.begin():
        yield SessionPublications(session)
```

### How to read the result

Each line holds the ORM name, the scenario, the number of `INSERT`s run and the final pair `(news, log entries)`. Between the scenarios of one ORM the tables keep the previous result.

```text
Django rollback 2 (0, 0)
Django commit 2 (1, 1)
Django split 2 (2, 1)
SQLAlchemy rollback 2 (0, 0)
SQLAlchemy commit 2 (1, 1)
SQLAlchemy split 2 (2, 1)
```

1. **rollback**. Both writes ran in one transaction. The moderation rejection leaves the block. Not a single row stayed.
2. **commit**. The allowed news item and its log entry were saved. Now each table has one row.
3. **split**. The separate block for the news item finished successfully. The error in the second block cancelled only the new log entry. One rejected news item was added to the previous pair.

"Taras, is it enough to count two `INSERT`s in the SQL log to confirm a publication?"

"All six lines have two of them. What you have to check is what is visible after the transaction is over."

## Carry the decision over to FastAPI

The book has two variants of transaction control. Decide who the owner is before you add a new repository.

| Example | Where the decision is made | What to check in a code review |
|---|---|---|
| [Step 3, the get_db dependency](../tutorials/03_sqlalchemy_alembic/session_per_request.md#scope) | After `yield` the dependency does `commit` or `rollback` | The repository uses the session it was given. For an identifier, `flush` is enough |
| [The publish service and your own UoW](transactions_and_uow.md#uow) | The service calls `await uow.commit()` after the checks | Both repositories got the same `AsyncSession`. Leaving without an explicit commit cancels the changes |

In the synchronous experiment `session.begin()` commits the changes on a normal exit. The `SqlUnitOfWork` in the book has a different contract. There, leaving without `commit()` means a rollback. Don't add a second independent session just because the log has a separate class.

### Check yourself

Move the handling of `Rejected` inside `with unit()` and swallow the exception. What will the context manager see? Before running it, try to change the first check of the row count after a rejection.

??? success "Why the test has to fail"
    `Rejected` here is an ordinary Python exception. Both SQL statements have already succeeded. If you hide the exception, both context managers will finish normally and commit both records. For this example, catch the rejection outside. An error of the database itself, such as `IntegrityError`, has other consequences for the state of the transaction.

**A design task.** Dmytro now wants to count rejected attempts, even when the publication is cancelled. Which rule has changed? Which record has to survive the rollback? First write down the expected row counts in three tables, and then choose the transaction boundaries.

Next: [when to introduce a Repository and how to test its contract](repository_pattern.md#when). To compare with a bigger project, open [the two implementations of notes](../notes_tutorial/orm_compare.html#tcl).

### Primary sources

- Martin Fowler: [Active Record](https://martinfowler.com/eaaCatalog/activeRecord.html), [Data Mapper](https://martinfowler.com/eaaCatalog/dataMapper.html), [Repository](https://martinfowler.com/eaaCatalog/repository.html), [Unit of Work](https://martinfowler.com/eaaCatalog/unitOfWork.html).
- Django: [managing transactions](https://docs.djangoproject.com/en/6.0/topics/db/transactions/).
- SQLAlchemy: [class mapping styles](https://docs.sqlalchemy.org/en/20/orm/mapping_styles.html) and [transaction management](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html).
