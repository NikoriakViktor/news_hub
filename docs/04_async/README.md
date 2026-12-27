---
title: "Async у FastAPI і Python: asyncio простими словами"
description: "Асинхронність у Python і FastAPI простими словами: asyncio, потоки й процеси, async def і def, блокуючий код, багато запитів одночасно. З вимірами."
---

# Async у FastAPI і Python: asyncio простими словами

**Коротко.** Асинхронність дає змогу одному процесу обслуговувати багато запитів: поки один чекає базу чи мережу, сервер виконує інші. Для цього в коді ставлять `await` біля кожного очікування. Обчислення так не прискорити, а один блокуючий виклик в `async def` зупиняє всі запити.

> **Що ти винесеш з цієї частини.** Ти зрозумієш, як один процес FastAPI обслуговує сотні запитів одночасно — і чому один невдалий рядок може зупинити їх усі. Почнемо з чистого Python: два види роботи («чекати» і «рахувати»), потоки, процеси, GIL і `asyncio`. Потім — хто запускає цикл подій у вебзастосунку (ASGI і uvicorn), де FastAPI виконує `async def` і `def`, як блокуючий виклик розкручується в падіння сервера і як його знайти. Наостанок — як робити багато запитів разом і не губити результати: `gather`, `TaskGroup`, `Semaphore`, тайм-аути, скасування. Кожен розділ починається з простого Python, показує, що болить, і лише тоді — інструмент. Приклади — у [`examples/async_concurrency/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/async_concurrency).

## Історія: «чому оновлення триває секунду?» { #story }

Дмитро пише News Hub — агрегатор новин. Тарас, який робить мобільний клієнт, скаржиться: «Сайти-джерела відповідають за 0.2 с, а оновлення стрічки — ціла секунда». Згодом скарги стають гіршими: «поки хтось оновлює сторінки, у мене не відкривається навіть стрічка», «зранку стрічка порожня, хоча на сайті новини є».

??? question "Подумай: усі три скарги — про те, що сервер робить кілька справ разом. Що треба знати, щоб їх розібрати?"
    Три речі, і саме в такому порядку. **Чим** зайнятий сервер, коли «працює», — чекає чи рахує, і що з цим роблять потоки, процеси й `asyncio`. **Де** FastAPI виконує твій код — у циклі подій чи в пулі потоків, і що буде, якщо цикл подій заблокувати. **Як** організувати багато одночасних запитів, щоб збій, повільність чи кількість одного джерела не зіпсували решту. Розділи частини йдуть так само.

## Розділи { #chapters }

| # | Розділ | Що всередині | Код |
|---|---|---|---|
| 1 | [Python async, потоки чи процеси: що коли обрати](concurrency_basics.md) | I/O-bound і CPU-bound, конкурентність і паралелізм, GIL, корутини й цикл подій, стан гонитви, ціна потоку і задачі | `basics_demo.py`, `coroutine_demo.py` |
| 2 | [ASGI і WSGI: у чому різниця і навіщо uvicorn](asgi_vs_wsgi.md) | інтерфейси WSGI і ASGI без фреймворку, що робить uvicorn, одночасні запити, `--workers` | `wsgi_app.py`, `asgi_app.py`, `asgi_wsgi_demo.py` |
| 3 | [FastAPI async def чи def: різниця і що обрати](endpoint_types.md) | де FastAPI виконує кожну функцію, пул потоків на 40, `run_in_threadpool` і `asyncio.to_thread`, розмір пулу | `endpoint_types_app.py`, `endpoint_types_demo.py` |
| 4 | [Чому FastAPI зависає: блокуючий код в async def](blocking_code.md) | блокування на чистому asyncio, мережа → `httpx`, процесор → `ProcessPoolExecutor`, `bcrypt` → потік, debug-режим asyncio, датчик лагу циклу | `blocking_plain_demo.py`, `blocking_app.py`, `blocking_demo.py` |
| 5 | [asyncio gather, TaskGroup і Semaphore: приклади](concurrency_patterns.md) | саморобна одночасність і її межі, «що вдалось» проти «все або нічого», ліміт одночасності, тайм-аути, скасування, `as_completed`, фонові задачі | `patterns_plain_demo.py`, `patterns_demo.py`; `steps/12/news_hub/scraper.py`, `lead.py` |

```bash
cd examples/async_concurrency
pip install -r requirements.txt
python basics_demo.py           # почни звідси: чекати чи рахувати, на чистому Python
```

Інтернет не потрібен: демо самі запускають локальні сервери uvicorn і зупиняють їх. Потрібен Python 3.11+ (`patterns_demo.py` використовує `asyncio.TaskGroup` і `asyncio.timeout`).

## На практиці — Zero to Hero { #practice }

- [Крок 1. Перший API на FastAPI](../tutorials/01_fastapi_basics/index.md) — `steps/01_fastapi_basics`: збір сторінок через `asyncio.gather` і [виміри «async чи blocking»](../tutorials/01_fastapi_basics/async_measurements.md) на демо-застосунку.
- [Крок 4. Middleware, кеш і Redis](../tutorials/04_middleware_redis/index.md) — `steps/04_middleware_redis`: асинхронний Redis, фонові задачі й ресурси, створені в `lifespan`.
- [Крок 8. Безпека](../tutorials/08_security/index.md) — `steps/08_security`: [`bcrypt` у пулі потоків](../tutorials/08_security/admin_jwt.md#threadpool), щоб вхід адміна не зупиняв цикл подій.

Далі: [Async, потоки чи процеси](concurrency_basics.md) — два види роботи сервера, від яких залежить усе інше в частині.

**Офіційна документація:** [Concurrency and async / await](https://fastapi.tiangolo.com/uk/async/) — коли `def`, а коли `async def`; [asyncio](https://docs.python.org/3/library/asyncio-task.html) — корутини й задачі.
