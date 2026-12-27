---
title: "Довідник FastAPI: шпаргалки, команди, коди й помилки"
description: "Довідник з FastAPI українською: шпаргалки FastAPI і Pydantic, команди запуску, коди відповідей, змінні середовища, типові помилки, словник термінів."
---

# Довідник FastAPI: шпаргалки, команди, коди й помилки

**Коротко.** Тут зібрано те, що зручно мати під рукою під час роботи з FastAPI. Забув синтаксис – відкрий шпаргалку, бачиш помилку – шукай її текст у списку помилок, не пам'ятаєш, як запустити, – дивися команди. Читати все по черзі не потрібно.

Сторінки для швидкого пошуку: таблиці, короткі фрагменти коду, що запускаються, і посилання на розділ, де тему
розібрано повністю. Читати довідник по черзі не треба: відкривай, коли потрібно згадати синтаксис, код відповіді,
змінну середовища чи причину помилки.

## Розділи { #pages }

| Сторінка | Що там | Звідки дані |
|---|---|---|
| [FastAPI шпаргалка: маршрути, Depends, відповіді, тести](fastapi_cheatsheet.md) | маршрути, параметри, відповіді, `Depends`, `lifespan`, middleware, обробники винятків, `APIRouter`, `BackgroundTasks`, тести | [`examples/reference/cheatsheet_check.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/reference/cheatsheet_check.py) |
| [Pydantic шпаргалка: Field, валідатори, ConfigDict](pydantic_cheatsheet.md) | `Field`, валідатори, `ConfigDict`, серіалізація, типи, налаштування | той самий скрипт |
| [Чекліст production](architecture.md) | ASGI і WSGI, три типи ендпоінтів, блокуючий код, пул з'єднань, Repository, Unit of Work, мікросервіси, чекліст перед деплоєм | виміри на FastAPI 0.162 і PostgreSQL 16 |
| [З Django на FastAPI: що чому відповідає, таблиці](django_to_fastapi.md) | що в Django/DRF відповідає чому у FastAPI, SQLAlchemy і Pydantic | код `steps/12_ci_cd`, `examples/fastapi_vs_drf` |
| [Коди відповідей News Hub](http_status_codes.md) | кожен код, який повертає API, і коли саме | `steps/12_ci_cd/news_hub/api.py`, OpenAPI-схема, запуск |
| [Змінні середовища FastAPI: повний список проєкту](env_vars.md) | усі змінні фінальної версії: значення за замовчуванням, хто читає, з якого кроку | `grep` по `steps/` |
| [Команди FastAPI: fastapi dev, pytest, Alembic, Docker](commands.md) | запуск, тести, маркери, mypy, Alembic, Docker, Compose, скрипти | README кроків, CI |
| [Словник термінів бекенду: API, ASGI, JWT, CI/CD](glossary.md) | терміни книги з посиланнями | — |
| [Помилки FastAPI: текст, причина і як виправити](troubleshooting.md) | повідомлення → причина → що зробити → де розібрано | розділи «Типові помилки» кроків і частин |
| [Claude Code](claude_code.md) | що для чого, команди й клавіші, де лежать файли, дозволи, hooks, skills, MCP, стартовий набір | документація Claude Code (грудень 2026), `steps/12_ci_cd/.claude/` |
| [Що нового у версіях](whats_new.md) | Python 3.11+, FastAPI 0.163–0.166, Pydantic 2.14, SQLAlchemy 2.1.10, httpx2, google-genai 3: що змінилось, що взято в News Hub | `examples/versions`, `examples/fastapi_limits`, release notes |


## Версії { #versions }

Фрагменти шпаргалок перевірено 2026-12-09 на FastAPI 0.166, Starlette 1.10, Pydantic 2.14, pydantic-settings 2.16;
кроки News Hub — ще й на SQLAlchemy 2.1.10 і uvicorn 0.56 (Python 3.11 і 3.13). Найнижчі версії, з якими працює сам News Hub, — у
[`steps/12_ci_cd/requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/requirements.txt);
їх перевіряє CI ([мінімальні версії, крок 5](../tutorials/05_api_testing/min_versions.md)).

## Зовнішня документація { #external }

- [FastAPI](https://fastapi.tiangolo.com/) · [Starlette](https://starlette.dev/) · [Pydantic](https://docs.pydantic.dev/latest/) · [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)
- [SQLAlchemy 2](https://docs.sqlalchemy.org/en/20/) · [Alembic](https://alembic.sqlalchemy.org/) · [uvicorn](https://uvicorn.dev/)
- [Redis](https://redis.io/docs/latest/) · [aiogram](https://docs.aiogram.dev/) · [pytest](https://docs.pytest.org/) · [HTTPX](https://www.python-httpx.org/)
- [Docker](https://docs.docker.com/) · [GitHub Actions](https://docs.github.com/en/actions)
- Django-книга [Notes Chat App](https://nikoriak.dev/notes_chat_app/) — ті самі теми на Django і DRF
