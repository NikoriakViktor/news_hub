---
title: "Віртуальне середовище Python для FastAPI: налаштування"
description: "Як підготувати комп'ютер до FastAPI: клонувати проєкт, створити venv у Windows, macOS і Linux, встановити залежності, запустити тести, API, PostgreSQL і Redis."
---

# Віртуальне середовище Python для FastAPI: налаштування { #setup }

**Коротко.** Склонуй репозиторій, створи середовище командою `python3 -m venv .venv` (у Windows `py -m venv .venv`), увімкни його й виконай `pip install -r requirements.txt` у папці кроку. Потім `pytest -q` покаже, що все працює, а `fastapi dev` запустить API на `http://127.0.0.1:8000/docs`.

## 1. Клонуй репозиторій

```bash
git clone https://github.com/NikoriakViktor/news_hub.git
cd news_hub
```

## 2. Окреме середовище на крок { #venv }

Кожен крок має свій `requirements.txt` (з кроку 10 — ще й `requirements-dev.txt` для тестів і mypy).
Найпростіше — один venv у корені й перевстановлення залежностей при переході на новий крок:

=== "Linux / macOS"

    ```bash
    python3 -m venv .venv
    source .venv/bin/activate
    cd steps/01_fastapi_basics
    pip install -r requirements.txt
    ```

=== "Windows"

    ```bat
    py -m venv .venv
    .venv\Scripts\activate
    cd steps\01_fastapi_basics
    pip install -r requirements.txt
    ```

Маєш [`uv`](../notes_tutorial/07b_uv_project.md)? Тоді середовище створювати й вмикати не треба: `uv run --with-requirements requirements.txt fastapi dev` у папці кроку.

Кроки 10–15: `pip install -r requirements-dev.txt` (він сам підтягує `requirements.txt`).

## 3. Перевір, що крок робочий { #check }

```bash
pytest -q
```

Тести не потребують ні PostgreSQL, ні Redis, ні мережі: база — SQLite у пам'яті, Redis — `fakeredis`,
LLM — `FakeLLM`, Telegram — двійник API. Скільки тестів очікувати — у README кроку і на сторінці кроку.

## 4. Запуск API { #run }

```bash
fastapi dev                             # → http://127.0.0.1:8000/docs
```

| Кроки | Що потрібно для запуску |
|---|---|
| 1–2 | нічого: новини — у пам'яті процесу |
| 3 | нічого: без `DATABASE_URL` — файл SQLite `news_hub.db`; спершу `alembic upgrade head` |
| 4–9 | + Redis; без нього — `REDIS_URL=fakeredis://` |
| 10–15 | Docker; з кроку 11 — увесь стек через `docker compose up` (README кроку) |

## 5. PostgreSQL і Redis у Docker (за бажанням) { #services }

З кроку 3 у папці кроку є `docker-compose.yml`. Для кроків 3–9 він піднімає лише сервіси, а API ти запускаєш сам:

```bash
docker compose up -d db redis          # крок 3 — лише db
export DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub   # Windows: set DATABASE_URL=...
export REDIS_URL=redis://localhost:6379/0
alembic upgrade head
fastapi dev
```

Точні команди кожного кроку — у розділі «Запуск» на його сторінці.

**Офіційна документація:** [Virtual Environments](https://fastapi.tiangolo.com/uk/virtual-environments/) — окреме середовище для проєкту; [FastAPI CLI](https://fastapi.tiangolo.com/fastapi-cli/) — `fastapi dev` і `fastapi run`.
