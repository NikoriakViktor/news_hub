---
title: "Django vs FastAPI: Which Is Better for a Backend?"
description: "Django vs FastAPI compared on the same notes project: what Django gives you ready-made, what you assemble yourself in FastAPI, the price of each and a rule."
---

# Django vs FastAPI: Which Is Better for a Backend? { #django-or-fastapi }

**In short.** Take Django if you need a site with pages, forms, login and an admin: all of that is ready. Take FastAPI if you need a separate API and want to choose the database, login and other parts yourself. Neither is better in general; the choice depends on the task.

> Route ["Zero to Hero: Notes"](index.md) · chapter 23 of 24 · [← 22. FastAPI Cloud: Deployment](22_cloud.md) · [24. What's Next: a News Aggregator →](next.md)
> There is no code in this chapter, only the conclusions from the whole route.
> Theory: [FastAPI vs Django vs Flask: Which Should You Use?](../03_fastapi_core/fastapi_flask_django.md), [FastAPI and DRF](../03_fastapi_core/fastapi_vs_drf.md), [Django to FastAPI: What Maps to What for DRF Developers](../reference/django_to_fastapi.md).

> **What you will take away from this chapter.** You will be able to explain what Django gives you "out of the box" and what you assemble yourself in FastAPI, and why that is neither a minus nor a plus but a **choice**. You will learn to look at a task and decide which framework fits it, not "which one is better".

## Where we are { #where-we-are }

Dmytro now has two versions of the same notes:

- **the Django site**: pages, forms, the admin, login;
- **the FastAPI API**: 21 chapters of this route, from `GET /` to notes in SQLite with migrations, a cache in Redis, a rate limit, users with tokens and the rule "everyone sees only their own". Tests in CI check all of it, part of the code was written by an AI agent under the eye of the tests, a language model turns free text into notes, and at the same address lives a page for the browser that talks to the API through a generated client.

Taras is happy: his app receives JSON. Olena is too: her notes open on the laptop. And Dmytro sits down and honestly counts what he wrote by hand.

## Story: what Dmytro wrote himself { #what-marta-wrote }

Here are the files of the database step, [`db_04_alembic`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/db_04_alembic), three files that were added in [`mw_04_rate_limit`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/mw_04_rate_limit), and three login files from [`auth_04_login_limit`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/auth_04_login_limit), with the number of lines in each (`wc -l`, comments included):

| File | Lines | What it does | In Django this is… |
|---|---|---|---|
| `routers/notes.py` | 54 | six endpoints | a ViewSet + router in DRF |
| `schemas.py` | 46 | what comes in and what goes out as JSON | DRF serializers |
| `storage.py` | 70 | all reading and writing through the ORM | `Note.objects`, already there |
| `tables.py` | 37 | a table as a class | `models.py` |
| `db.py` | 54 | the engine, a session per request | `DATABASES` in `settings.py`, already there |
| `dependencies.py` | 41 | what to do before an endpoint | `get_object_or_404`, `permission_classes` |
| `migrations/env.py`, `alembic.ini` | 90 | how Alembic finds the database and the tables | already there: `makemigrations` / `migrate` |
| `main.py` | 35 | puts the application together | `urls.py`, `INSTALLED_APPS` |
| `middleware.py` | 53 | request number, processing time | a class in `MIDDLEWARE`, you write it yourself too |
| `cache.py` | 111 | Redis, the list cache, clearing the cache | `CACHES` + `cache.get/set`, already there |
| `rate_limit.py` | 69 | no more than N changes per minute | not in Django; DRF `throttle_classes` |
| `security.py` | 58 | password hash (Argon2), issuing and checking JWT | `make_password` / `check_password`, already there; JWT is simplejwt |
| `routers/auth.py` | 35 | `POST /token`: password → token | `LoginView`, already there; for an API, `TokenObtainPairView` in simplejwt |
| `routers/users.py` | 32 | registration, `GET /users/me` | `UserCreationForm`, `request.user`, already there |

??? question "Think: Dmytro looks at the table and says, 'In Django you don't have to write half of this.' So Django is better?"
    For **this part of the work**, yes, Django saves code: the ORM, migrations and database settings are already decided for you. But look at the first two rows: endpoints and schemas. In Django an API needs one more library (DRF), and with it come serializers, a ViewSet, a router and a separate description for the documentation. In FastAPI an endpoint is a function with annotations, and validation and the `/docs` documentation come out of the types by themselves.

    So the question is not "which is better" but "which of them has already made **the** decisions you need".

## Idea: a finished kitchen or a set of tools { #idea }

Imagine that you have to cook.

- **Django** is a restaurant kitchen handed over "turnkey": the stove, the fridge, the dishes, the menu and even the staff at their places. Open the door and cook. But moving the stove to another corner or replacing the fridge with your own is hard: the kitchen is designed as a whole.
- **FastAPI** is a good set of tools and a fast stove. You choose the fridge, the dishes and the menu yourself. The first dinner will be a bit later, but the kitchen will be exactly the one you need.

Both options are right. It depends on what you are cooking.

## What each one gives { #what-each-gives }

| What you need | Django | FastAPI | Where it is in the route |
|---|---|---|---|
| HTML pages, templates, forms | ✅ built in | ⚠️ possible (Jinja2), but not its strength | — |
| admin | ✅ `admin.site.register(Note)` | ❌ none; third-party libraries | — |
| users, login, sessions | ✅ `django.contrib.auth`: the `User` model, password hashing, sessions, login forms, user admin | ⚠️ you assemble it yourself: a `users` table, `pwdlib`, PyJWT, `OAuth2PasswordBearer` | [chapter 15](15_auth.md), [Part VIII](../08_security/README.md) |
| "everyone sees only their own" | ⚠️ you write `filter(owner=request.user)` yourself; DRF `permission_classes` | ⚠️ you write the filter in the storage yourself; `CurrentUser` in dependencies | [chapter 16](16_owner.md) |
| database, ORM | ✅ built in, one solution | ⚠️ you choose: `sqlite3`, SQLAlchemy, SQLModel | [chapters 8–10](08_raw_sql.md) |
| migrations | ✅ `makemigrations` / `migrate` | ⚠️ you connect Alembic yourself | [chapter 11](11_migrations.md) |
| JSON API | ⚠️ a separate library, DRF | ✅ the main job | [chapters 1–7](01_first_api.md) |
| input validation | forms / serializers, separate code | ✅ from type annotations (Pydantic) | [chapters 3, 5](03_writing.md) |
| API documentation | ⚠️ DRF + `drf-spectacular` | ✅ `/docs` from types, automatically | [chapter 5](05_rules_docs.md) |
| async: thousands of connections, WebSocket | ⚠️ there, but the ORM is mostly synchronous | ✅ `async def` from the start | [Part IV](../04_async/README.md) |
| project structure | ✅ one, the same for everyone | ⚠️ you decide | [chapter 7](07_project.md) |
| middleware | ✅ 7 ready ones in `settings.MIDDLEWARE` of a new project; your own is a class | ⚠️ the list is empty; your own is a function, the ready CORS and GZip take one line | [chapter 12](12_middleware.md) |
| cache | ✅ built-in `django.core.cache`, the Redis backend in `CACHES` | ⚠️ you connect the Redis client and the cache yourself | [chapter 13](13_cache.md) |
| rate limit | ❌ none; ⚠️ in DRF, `throttle_classes`, `ScopedRateThrottle` for login | ❌ none; ⚠️ a 70-line dependency with Redis, and another 20 lines for login | [chapters 14](14_rate_limit.md), [16](16_owner.md#login-limit) |

## The price of freedom and the price of readiness { #trade-offs }

**What FastAPI's freedom costs.** Every "you decide" is a decision that someone on the team has to make, write down and maintain. What should the folders be called? Where do you open a session? When do you `COMMIT`? How do you check the input? In Django these questions were answered for you long ago, and any Django developer can open any Django project and find `models.py` where they expect it.

??? question "Think: in chapters 8–11 Dmytro rewrote only the storage, and the router did not change. Could he replace the ORM in Django just as easily?"
    No. In Django the ORM runs through everything: models, forms (`ModelForm`), the admin, serializers (`ModelSerializer`), `get_object_or_404`. Replacing it means giving up half of Django.

    In FastAPI the database is just one of the parts, hidden behind the `NoteStorage` class. That is why Dmytro went the way "dictionary → `sqlite3` → SQLAlchemy Core → ORM", and the endpoints did not even notice. This is the freedom you pay for with code.

**What Django's readiness costs.** Django decides for you, and it decides for a site with pages. When you need only an API, some of those decisions get in the way: templates are not needed, forms duplicate serializers, CSRF has to be worked around for a mobile client, and async was added later and is still not everywhere.

| Situation | What to choose | Why |
|---|---|---|
| a site with an admin, forms, a user account area | Django | most of what you need is already there |
| an API for a mobile app or a frontend (React, Vue) | FastAPI, or Django + DRF if the team knows Django | the API is the main task |
| a microservice, a bot, an ML model behind an API | FastAPI | little code, a quick start, types |
| many simultaneous connections: WebSocket, streaming, chats | FastAPI | async from the start |
| a learning project: "understand how everything works inside" | FastAPI | every layer is visible, because you wrote it |
| a team of ten, a project for years, many CRUD pages | Django | the same structure, ready solutions |

They are often **combined**: Django for the admin and the site, FastAPI for a fast API or a separate service next to it, with the same database.

## The same thing in code { #side-by-side }

One note by id. In Django + DRF, a serializer, a ViewSet and a router (simplified; the full notes API in DRF is in the [Django book](https://nikoriak.dev/notes_chat_app/en/06_application_architecture/drf_rest_api_full/)):

```python
class NoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Note
        fields = ["id", "title", "done"]


class NoteViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Note.objects.all()
    serializer_class = NoteSerializer


router = DefaultRouter()
router.register("notes", NoteViewSet)
```

In FastAPI (the [`api_12_project`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_12_project/notes_app/routers/notes.py) step), a function with annotations (the `summary` `Одна нотатка` means "One note"):

```python
@router.get("/{note_id}", summary="Одна нотатка")
def get_note(note: NoteDep) -> Note:
    return note
```

| What | Django + DRF | FastAPI |
|---|---|---|
| who looks for the note | `queryset` + `get_object()` inside the ViewSet | the `get_note_or_404` dependency (`NoteDep`) |
| what the client sees | `NoteSerializer.Meta.fields` | the `Note` model in the `-> Note` annotation |
| address | `router.register("notes", ...)` | `APIRouter(prefix="/notes")` + `@router.get("/{note_id}")` |
| documentation | a separate library, `@extend_schema` decorators | `/docs` from types, `summary=` |
| "magic" | a lot of hidden behavior in base classes | everything is visible in the function and its parameters |

DRF is shorter for typical CRUD over a model: `ModelViewSet` gives list, one, create, update and delete at once. FastAPI is longer, but every line does one visible thing, and that is handy when the behavior is not typical.

## The rule { #rule }

> Choose not a framework but the **set of decisions** it makes for you. If those decisions match your task, take Django. If the task is an API and you want to decide yourself, take FastAPI.

## Check yourself { #check }

??? question "Which of these does Django have out of the box, and which do you connect yourself in FastAPI: admin, ORM, migrations, request body validation, `/docs` documentation?"
    Django has the admin, the ORM and migrations out of the box. FastAPI has body validation (Pydantic, from annotations) and the `/docs` documentation out of the box. In FastAPI you connect the ORM and migrations yourself (SQLAlchemy + Alembic, chapters 9–11).

??? question "Your friend is making an online shop: a catalog, a cart, user accounts, an admin for managers. What do you advise and why?"
    Django: almost everything needed is already there, with models and an admin for the products, login for buyers, forms and templates. If a mobile app is needed later, an API can be added through DRF or a separate FastAPI service next to it.

??? question "A team is making a service that takes a photo and returns the result of an ML model. There are no pages. What to choose?"
    FastAPI: only an API is needed, the input data is easy to describe with Pydantic models, the `/docs` documentation appears by itself, and `async` helps to hold many simultaneous requests.

??? question "Why did the router `routers/notes.py` not change a single time in chapters 8–11?"
    Because the endpoints work only with `NoteStorage` and Pydantic models. How exactly the notes are stored (a dictionary, `sqlite3`, SQLAlchemy) is known only to the storage. This is separation of concerns; in Django the ORM itself plays the role of the storage, and you cannot replace it without touching the rest.

## What's next { #next }

[Chapter 24](next.md): Dmytro returns to the idea he put aside at the start of the route, the news bot. There you will see how to read the book's big project, the news aggregator, after the notes, and what will be new in it.

**Official documentation:** [Features](https://fastapi.tiangolo.com/features/) — what FastAPI gives out of the box; [Alternatives, Inspiration and Comparisons](https://fastapi.tiangolo.com/alternatives/) — comparison with Django, Flask and others; [Django](https://docs.djangoproject.com/en/5.2/) — for comparison.
