---
title: "Django to FastAPI: What Maps to What for DRF Developers"
description: "Tables for moving from Django and DRF to FastAPI: urls.py, serializers, the ORM, migrations, permissions, middleware, background tasks, tests, deployment."
---

# Django to FastAPI: What Maps to What for DRF Developers

**In short.** In FastAPI a Pydantic model replaces a DRF serializer, the `@app.get` decorator replaces `urls.py`, SQLAlchemy replaces the Django ORM, and Alembic replaces `makemigrations`. FastAPI has no built-in admin, login or settings, you add them yourself. Below is the mapping for every part of a project.

A table of correspondences for those who know Django and DRF. On the right is how it is done in News Hub
(`steps/12_ci_cd`). The same notes API on both frameworks and a discussion of the differences:
[FastAPI vs Django REST Framework: One API Built Twice](../03_fastapi_core/fastapi_vs_drf.md); Django topics are in the
[Django book](https://nikoriak.dev/notes_chat_app/en/).

The main difference: Django gives you ready parts (ORM, admin, login, settings), FastAPI gives only the HTTP layer, data
validation and dependency injection. You choose the rest yourself: in News Hub it is SQLAlchemy 2 + Alembic, PyJWT + bcrypt, Redis,
pytest.

## Project and startup { #project }

| Django / DRF | FastAPI / News Hub | In detail |
|---|---|---|
| `django-admin startproject`, `startapp` | a Python package: `news_hub/api.py` (the application), `db.py`, `tables.py`, `repository.py`, … | [the structure of step 3](../tutorials/03_sqlalchemy_alembic/index.md) |
| `manage.py runserver` | `fastapi dev` | [FastAPI Commands: fastapi dev, pytest, Alembic, Docker](commands.md#run) |
| WSGI (`wsgi.py`), Gunicorn | ASGI, uvicorn | [Architecture](architecture.md#asgi-wsgi) |
| `INSTALLED_APPS` | imports and `app.include_router(...)` | [FastAPI Cheat Sheet: Routes, Depends, Responses, Tests](fastapi_cheatsheet.md#router) |
| `AppConfig.ready()`, a startup signal | `lifespan` | [`lifespan`](../03_fastapi_core/dependencies_lifecycle.md#lifespan) |
| `manage.py <command>` | a module with `if __name__ == "__main__"`: `python -m news_hub.security`, `python -m news_hub.bot` | [FastAPI Commands: fastapi dev, pytest, Alembic, Docker](commands.md#scripts) |
| `manage.py shell` | `python`, then `from news_hub... import ...` | — |

Django book: [project structure](https://nikoriak.dev/notes_chat_app/en/02_django_core/project_structure_full/),
[management commands](https://nikoriak.dev/notes_chat_app/en/02_django_core/management_commands_full/).

## URLs and handlers { #urls-views }

| Django / DRF | FastAPI | In detail |
|---|---|---|
| `urls.py`: `path("api/news/<int:pk>/", view)` | `@app.get("/api/news/{news_id}")` above the function; the type comes from the annotation `news_id: int` | [Parameters](../03_fastapi_core/path_and_query.md) |
| `include("app.urls")` with a prefix | `APIRouter(prefix="/api/news")` + `app.include_router(router)` | [FastAPI Cheat Sheet: Routes, Depends, Responses, Tests](fastapi_cheatsheet.md#router) |
| function view / `APIView` | an endpoint function (`def` or `async def`) | [What Is FastAPI Used For? Explained in Simple Words](../03_fastapi_core/what_is_fastapi.md) |
| `ViewSet` + `DefaultRouter` | a separate function for each method and path | [FastAPI and DRF](../03_fastapi_core/fastapi_vs_drf.md#mapping) |
| `@action(detail=True)` | one more route: `POST /api/news/{news_id}/analyze` | — |
| `request.GET["q"]`, `request.query_params` | a function parameter `q: Annotated[str, Query(max_length=50)]` | [Parameters](fastapi_cheatsheet.md#params) |
| `request.data` | a Pydantic model in the signature: `body: NewsCreate` | [Request Body](../03_fastapi_core/request_body.md) |
| `get_object_or_404(News, pk=pk)` | the dependency `get_news_or_404` → `RowDep` | `news_hub/api.py` |
| `Response(data, status=201)` | `return obj` + `status_code=201` in the decorator | [Responses](fastapi_cheatsheet.md#responses) |
| `raise NotFound(...)` / `Http404` | `raise HTTPException(404, detail=...)` | [News Hub codes](http_status_codes.md) |
| `APPEND_SLASH` | a route without a trailing `/`; `/api/news/` → `307` | [FastAPI Cheat Sheet: Routes, Depends, Responses, Tests](fastapi_cheatsheet.md#routes) |

Django book: [routing](https://nikoriak.dev/notes_chat_app/en/02_django_core/url_routing_full/),
[views](https://nikoriak.dev/notes_chat_app/en/02_django_core/views_full/),
[DRF](https://nikoriak.dev/notes_chat_app/en/06_application_architecture/drf_rest_api_full/).

## Data and validation { #serializers }

| Django / DRF | FastAPI / Pydantic | In detail |
|---|---|---|
| a `Serializer` for input | a request model: `NewsCreate`, `NewsPatch`, `ScrapeRequest` | [Pydantic BaseModel: Field, model_validate and model_dump](../02_typing_and_pydantic/pydantic_models.md) |
| a `ModelSerializer` for output, `fields = [...]` | a response model `NewsOut` + `response_model`; `from_attributes=True` for a SQLAlchemy row | [`from_attributes`](../02_typing_and_pydantic/config_dict.md#from-attributes) |
| `serializer.is_valid(raise_exception=True)` | automatic, before the function is called | [Request Body](../03_fastapi_core/request_body.md) |
| validation errors: `400`, `{"field": ["…"]}` | `422`, `{"detail": [{"loc", "msg", "type"}]}` | [`400` or `422`](../01_http_and_rest/status_codes.md#400-vs-422) |
| `validate_<field>()` | `@field_validator("field")` | [Validators](../02_typing_and_pydantic/validators.md) |
| `validate()` (several fields) | `@model_validator(mode="after")` | [Validators](../02_typing_and_pydantic/validators.md) |
| `SerializerMethodField`, `source="…"` | `@computed_field` | [Validators](../02_typing_and_pydantic/validators.md) |
| `partial=True` | a separate model with everything `None` + `model_dump(exclude_unset=True)` | [`exclude_unset`](../02_typing_and_pydantic/pydantic_models.md#exclude-unset) |
| `read_only_fields` | fields that are not in the request model | [mass assignment](../02_typing_and_pydantic/config_dict.md#mass-assignment) |
| Django Forms | `Form()` in parameters (for HTML forms); the API accepts JSON | [Parameters](fastapi_cheatsheet.md#params) |

Django book: [serializers](https://nikoriak.dev/notes_chat_app/en/06_application_architecture/django_serializers_full/),
[forms](https://nikoriak.dev/notes_chat_app/en/04_forms_and_validation/django_forms_full/).

## ORM and migrations { #orm }

| Django ORM | SQLAlchemy 2 (async) / Alembic | In detail |
|---|---|---|
| `class News(models.Model)` | `class NewsRow(Base)` with `Mapped[...] = mapped_column(...)` in `news_hub/tables.py` | [Engine and table](../tutorials/03_sqlalchemy_alembic/engine_and_table.md) |
| `CharField(max_length=300)` | `mapped_column(String(300))` | — |
| `unique=True` → `IntegrityError` | the same; in News Hub `IntegrityError` → `409` | [CRUD](../tutorials/03_sqlalchemy_alembic/crud.md) |
| `News.objects.filter(lang="uk")[:50]` | `select(NewsRow).where(NewsRow.lang == "uk").limit(50)` + `await session.scalars(stmt)` | [Repository](../tutorials/03_sqlalchemy_alembic/repository.md) |
| `title__icontains=q` | `NewsRow.title.icontains(q, autoescape=True)` | `news_hub/repository.py` |
| `.values("lang").annotate(Count("id"))` | `select(column, func.count()).group_by(column)` | `NewsRepository.stats` |
| `.get(pk=1)` | `await session.get(NewsRow, 1)` | `BaseRepository.get` |
| `select_related` / `prefetch_related` | `joinedload` / `selectinload`; a lazy relationship in async → `MissingGreenlet` | [`from_attributes` and SQLAlchemy](../02_typing_and_pydantic/config_dict.md#from-attributes) |
| `transaction.atomic()`, `ATOMIC_REQUESTS` | a session per request `get_db`: `COMMIT` or `ROLLBACK` | [A session per request](../tutorials/03_sqlalchemy_alembic/session_per_request.md) |
| `save()` | `session.add(obj)`, `await session.flush()` (SQL now), `COMMIT` in `get_db` | [`flush`](../tutorials/03_sqlalchemy_alembic/session_per_request.md#flush) |
| `DATABASES` in `settings.py` | `DATABASE_URL` → `create_async_engine(...)` | [FastAPI Environment Variables: a Full List for a Project](env_vars.md) |
| `makemigrations` | `alembic revision --autogenerate -m "…"` (and **read** the migration) | [Alembic Migration Tutorial: upgrade, downgrade, PostgreSQL](../tutorials/03_sqlalchemy_alembic/alembic.md) |
| `migrate` | `alembic upgrade head` | [FastAPI Commands: fastapi dev, pytest, Alembic, Docker](commands.md#alembic) |
| `makemigrations --check` | `alembic check` (in CI) | [step 12](../tutorials/12_ci_cd/what_to_check.md) |

Django book: [ORM](https://nikoriak.dev/notes_chat_app/en/03_database_and_orm/django_orm_full/),
[migrations](https://nikoriak.dev/notes_chat_app/en/03_database_and_orm/django_migrations_full/),
[transactions](https://nikoriak.dev/notes_chat_app/en/03_database_and_orm/transactions_concurrency_full/).
The full story: [Part V](../05_databases/README.md).

## Login and permissions { #auth }

| Django / DRF | FastAPI / News Hub | In detail |
|---|---|---|
| `django.contrib.auth`, `User` | none; one admin with `ADMIN_USERNAME` and the bcrypt hash `ADMIN_PASSWORD_HASH` | [FastAPI Admin Login: JWT, bcrypt and Attempt Limits](../tutorials/08_security/admin_jwt.md) |
| a session in a cookie, `login()` | `POST /api/admin/token` → JWT, then `Authorization: Bearer …` | [FastAPI Admin Login: JWT, bcrypt and Attempt Limits](../tutorials/08_security/admin_jwt.md) |
| `request.user` | the value of a dependency: `require_admin` returns `sub` from the token | [Dependencies](../03_fastapi_core/dependencies.md) |
| `permission_classes = [IsAuthenticated]` | `dependencies=[AdminDep]` on an endpoint | `news_hub/security.py` |
| `@login_required`, `IsAdminUser` | the same dependency: `401` without a token, `403` without the `admin` role | [News Hub codes](http_status_codes.md) |
| `make_password`, `PASSWORD_HASHERS` | `bcrypt` directly (`hash_password`, `authenticate`) | `news_hub/security.py` |
| CSRF protection | not needed for a `Bearer` token; for cookies, `SameSite` and a CSRF token | [FastAPI CORS Error: What It Means and How to Fix It](../06_middleware_cache_jobs/cors.md#credentials) |
| `django-cors-headers` | `CORSMiddleware` | [FastAPI CORS Error: What It Means and How to Fix It](../06_middleware_cache_jobs/cors.md) |
| DRF throttling | the `rate_limit` middleware on Redis: `429` + `Retry-After` | [Rate limit](../tutorials/04_middleware_redis/rate_limit.md) |

Django book: [login, sessions, permissions](https://nikoriak.dev/notes_chat_app/en/07_auth_and_security/auth_sessions_permissions/),
[DRF permissions](https://nikoriak.dev/notes_chat_app/en/07_auth_and_security/permissions_full/).
The full story: [Part VIII](../08_security/README.md).

## Settings { #settings }

| Django | FastAPI / News Hub | In detail |
|---|---|---|
| `settings.py` with constants | environment variables: `os.getenv(...)` in modules and `load_*_settings()` | [FastAPI Environment Variables: a Full List for a Project](env_vars.md) |
| `django-environ`, `.env` | `pydantic-settings` (`BaseSettings`), or `os.getenv` as in News Hub | [Settings](../02_typing_and_pydantic/settings.md) |
| `DEBUG = True` | `uvicorn --reload` only in development; `/docs` is open until you turn it off (`DOCS_ENABLED=false`, step 8) | — |
| `ImproperlyConfigured` at startup | `RuntimeError` from `load_admin_settings()` in `lifespan`: the application does not start | [step 8](../tutorials/08_security/checkpoint.md#mistakes) |

Django book: [environment variables and secrets](https://nikoriak.dev/notes_chat_app/en/10_linux_and_devops/linux_08_environment_variables_and_secrets_full/).

## Admin, templates, static files { #admin }

| Django | FastAPI | In News Hub |
|---|---|---|
| `django.contrib.admin` | none; separate packages (SQLAdmin and others) or your own endpoints | endpoints with `AdminDep`, Swagger UI as the interface |
| templates (`render`) | `Jinja2Templates` from Starlette | none: a JSON API only |
| `staticfiles` | `StaticFiles` from Starlette, in production nginx | none |
| Browsable API | `/docs` (Swagger UI), `/redoc` | `/docs` |
| `drf-spectacular` | `/openapi.json` out of the box | [OpenAPI](../03_fastapi_core/openapi.md) |

Django book: [the admin](https://nikoriak.dev/notes_chat_app/en/05_frontend_and_templates/django_admin_full/).

## Middleware, cache, background tasks { #middleware }

| Django | FastAPI / News Hub | In detail |
|---|---|---|
| `MIDDLEWARE = [...]` (top is outermost) | `app.middleware("http")(fn)`: the **last** one registered is outermost | [Request Log and Request ID](../tutorials/04_middleware_redis/middleware.md) |
| cache framework, `cache_page` | `NewsCache` on Redis: cache-aside, a version for invalidation | [Cache](../tutorials/04_middleware_redis/cache.md) |
| Celery, `django-tasks` | `BackgroundTasks` + the job status in Redis (`JobStore`) | [Background scraping](../tutorials/04_middleware_redis/background_jobs.md) |
| signals (`post_save`) | an explicit call after the action: `background.add_task(notifier, new)` | [Telegram Bot Broadcast Message: Handle 429 and 403](../tutorials/09_telegram_bot/subscriptions_notify.md) |

Django book: [background tasks](https://nikoriak.dev/notes_chat_app/en/06_application_architecture/django_tasks_full/).
The full story: [Part VI](../06_middleware_cache_jobs/README.md).

## Async and real time { #channels }

| Django | FastAPI | In detail |
|---|---|---|
| async views, `sync_to_async` | `async def` is an ordinary endpoint; blocking code goes into `def` or `run_in_threadpool` | [Architecture](architecture.md#blocking) |
| Channels, consumers, `channel_layers` | `@app.websocket(...)`; between processes, Redis Pub/Sub | [WebSocket](../01_http_and_rest/api_styles.md#websocket) |
| SSE through `StreamingHttpResponse` | `fastapi.sse.EventSourceResponse` (FastAPI ≥ 0.135) | [SSE](../01_http_and_rest/api_styles.md#sse) |

Django book: [Channels and WebSocket](https://nikoriak.dev/notes_chat_app/en/09_async_and_realtime/channels_websocket/),
[ASGI](https://nikoriak.dev/notes_chat_app/en/09_async_and_realtime/async_03_asgi_full/).

## Tests { #tests }

| Django / DRF | FastAPI / News Hub | In detail |
|---|---|---|
| `manage.py test`, `TestCase` | `pytest`, fixtures in `conftest.py` | [Unit and Integration Tests](../tutorials/05_api_testing/test_layers.md) |
| the test database is created by itself | `TEST_DATABASE_URL` (in-memory SQLite by default) + `dependency_overrides[get_db]` | [the test database](../tutorials/03_sqlalchemy_alembic/session_per_request.md#test-db) |
| `APIClient`, `force_authenticate` | `TestClient(app)` + a real token from `/api/admin/token` or a replaced dependency | [API Security Testing in Python: Attacks as pytest Tests](../tutorials/08_security/security_tests.md) |
| `mock.patch` of external APIs | fakes: `FakeLLM`, fakeredis, a local HTTP server, the Telegram stand-in | [Local HTTP Server](../tutorials/05_api_testing/fake_server.md) |

Django book: [testing Django](https://nikoriak.dev/notes_chat_app/en/08_testing_and_quality/django_testing_full/),
[pytest](https://nikoriak.dev/notes_chat_app/en/08_testing_and_quality/pytest_basics_full/).

## Deployment { #deploy }

| Django | FastAPI / News Hub | In detail |
|---|---|---|
| Gunicorn + nginx | uvicorn + nginx | [Deployment](../tutorials/11_compose_deploy/deploy.md) |
| `collectstatic` | no static files | — |
| `migrate` at deployment | a separate `migrate` service in Compose before `api` starts | [depends_on and Migrations](../tutorials/11_compose_deploy/startup_order.md) |
| `SECURE_PROXY_SSL_HEADER`, `USE_X_FORWARDED_HOST` | `FORWARDED_ALLOW_IPS` for uvicorn | [nginx and the Real IP](../tutorials/11_compose_deploy/nginx_real_ip.md) |

Django book: [nginx, Gunicorn, uvicorn](https://nikoriak.dev/notes_chat_app/en/11_deployment/deploy_12_nginx_gunicorn_uvicorn_full/).

## What to choose { #choose }

The choice diagram and an example: [FastAPI and DRF: how to choose](../03_fastapi_core/fastapi_vs_drf.md#how-to-choose). In short:
a site, an admin and users over one database means Django + DRF; a separate API service with a lot of network
I/O (like News Hub: websites, LLM, Telegram) means FastAPI.

**Official documentation:** [Alternatives, Inspiration and Comparisons](https://fastapi.tiangolo.com/alternatives/): comparison with Django, Flask and others; [Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/): `Depends` and `Annotated` aliases; [Django: Queries](https://docs.djangoproject.com/en/5.2/topics/db/queries/): for comparison.
