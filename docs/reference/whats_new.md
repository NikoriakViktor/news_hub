---
title: "FastAPI 0.166, Pydantic 2.14, SQLAlchemy 2.1: що нового"
description: "Що змінилося у FastAPI 0.163–0.166, Pydantic 2.14 і SQLAlchemy 2.1.10: Python 3.11+, max_body_size, залежності lifespan, max_concurrency."
---

# FastAPI 0.166, Pydantic 2.14, SQLAlchemy 2.1: що нового

**Коротко.** Головне за осінь 2026 року: FastAPI, uvicorn і SQLAlchemy 2.1 вимагають Python 3.11 або новіший. У FastAPI з'явилися ліміт тіла запиту `max_body_size`, ліміт одночасності `max_concurrency` і залежності на весь час роботи застосунку `Depends(scope="lifespan")`.

Що змінилося в бібліотеках книги восени 2026 року, що з цього взято в News Hub і де це розібрано. Зміни йдуть від простих
(підняти межу версії) до складних (нова модель ресурсів застосунку). Стан на
2026-12-09; джерела — офіційні release notes і документація бібліотек.

| Бібліотека | Була (крок 12) | Стала | Що це дало книзі |
|---|---|---|---|
| Python | 3.10+ | **3.11+** | FastAPI, uvicorn і SQLAlchemy 2.1 більше не підтримують 3.10 |
| FastAPI | 0.162 | **0.166** | `max_body_size` у кроці 8; lifespan-залежності, `max_concurrency`, `form_limits` — у розділах |
| Pydantic | 2.13 | **2.14** | однакова перевірка JSON і Python; `MISSING` стабільний |
| SQLAlchemy | 2.1.8 | **2.1.10** | виправлення безпеки; точніші класи помилок asyncpg |
| uvicorn | 0.54 | 0.56 | без змін у коді |
| google-genai | 2.x | 3.x | `api_version="v1beta"` явно; `httpx2` серед мережевих винятків |

## 1. Python 3.11+ і нові нижні межі { #python }

**Що сталося.** FastAPI з 0.162.6, uvicorn з 0.55 і SQLAlchemy 2.1 вимагають Python ≥ 3.11. Поки CI перевіряв 3.10, на
ньому тихо ставились старші гілки (SQLAlchemy 2.0), і нові можливості були недоступні.

**Що змінено в кроках** (`requirements.txt` усіх кроків, CI кроку 12):

```text
pydantic>=2.14
fastapi>=0.166          # max_body_size (0.164), Depends(scope="lifespan") (0.166); Python 3.11+
sqlalchemy[asyncio]>=2.1.10  # 2.1.10: закрито SQL-ін'єкцію через назви колонок і мітки
typing-extensions>=4.16  # Pydantic 2.14 вимагає 4.16
aiogram>=3.32           # крок 9: Telegram-бот; 3.32 — перша з підтримкою Pydantic 2.14
```

Дві межі (`typing-extensions`, `aiogram`) знайшов прогін на мінімальних версіях: з `pydantic>=2.14` нижчих версій
просто не поставити, тож стара межа у файлі була б неправдою. Матриця CI тепер `["3.11", "3.13"]`, lock —
`--python-version 3.11`. Результат на обох краях — [крок 12: що перевіряти](../tutorials/12_ci_cd/what_to_check.md#matrix).

## 2. Pydantic 2.14 { #pydantic }

Код — [`examples/versions/pydantic_214_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/versions/pydantic_214_demo.py).

**JSON і Python тепер однаково трактують зайві ключі** (2.14.2). Модель з `extra="forbid"` і генератором аліасів
(`newsId` у JSON) отримує ключ `news_id`, тобто Python-ім'я, а не аліас:

```text
Pydantic 2.13.5
1) JSON   {"news_id": 1} → [('missing', ('newsId',))]
1) Python {"news_id": 1} → [('missing', ('newsId',)), ('extra_forbidden', ('news_id',))]

Pydantic 2.14.4
1) JSON   {"news_id": 1} → [('missing', ('newsId',)), ('extra_forbidden', ('news_id',))]
1) Python {"news_id": 1} → [('missing', ('newsId',)), ('extra_forbidden', ('news_id',))]
```

FastAPI розбирає тіло запиту з JSON, тож тепер клієнт бачить у `422` і другу помилку — ту саму, що й у тестах на
`model_validate`. Код News Hub від цього не залежить: моделі запиту без генератора аліасів.

**`MISSING` — «не надіслано», окремо від `null`.** Sentinel вийшов з `pydantic.experimental`; старий імпорт дає
попередження. Поле зі значенням `MISSING` не потрапляє в `model_dump()`:

```text
2) {}                   → model_dump() = {}
2) {"title": null}      → model_dump() = {'title': None}
2) {"title": "Новий"}   → model_dump() = {'title': 'Новий'}
   старий імпорт → PydanticDeprecatedSince214
```

Для `PATCH` News Hub використовує `model_dump(exclude_unset=True)` ([Моделі Pydantic](../02_typing_and_pydantic/pydantic_models.md)) —
він працює з будь-якою версією 2.x. `MISSING` — альтернатива, коли «не надіслано» треба мати в самій моделі.

**`multiple_of` має бути додатним.** `Field(multiple_of=0)` у 2.14 — `SchemaError` ще при оголошенні класу. У 2.13.5
клас оголошувався, а перевірка значення падала з `PanicException: attempt to calculate the remainder with a divisor of zero`.

Інші зміни 2.14 з release notes, які не потребували змін у книзі: `SecretStr` порівнюється за сталий час;
Pydantic більше не змінює словник `model_config`, заданий у класі; підтримку Python 3.9 прибрано.

## 3. SQLAlchemy 2.1.10 { #sqlalchemy }

Код — [`examples/versions/sqlalchemy_2110_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/versions/sqlalchemy_2110_demo.py).

**Безпека (#13830).** SQLAlchemy вставляє в текст запиту службові маркери на кшталт `__[POSTCOMPILE_name]` і замінює їх
перед виконанням. До 2.1.10 заміна відбувалась **і всередині назв**: мітки, колонки, таблиці у лапках. Якщо назва
приходила від користувача (наприклад, поле для сортування чи підпис колонки звіту), у SQL можна було підставити своє:

```text
SQLAlchemy 2.1.8
1) SELECT news.title AS "t %(title_1_1)s::VARCHAR, %(title_1_2)s::VARCHAR t" FROM news WHERE news.title IN (%(title_1_1)s::VARCHAR, %(title_1_2)s::VARCHAR)

SQLAlchemy 2.1.10
1) CompileError: Identifier 't __[POSTCOMPILE_title_1] t' contains '__[POSTCOMPILE_', which is reserved for SQLAlchemy placeholder tokens
```

Значення, передані як параметри (так за замовчуванням), це не зачіпало. News Hub назв з вводу не будує, але межа
`>=2.1.10` гарантує, що й майбутній код не матиме цієї діри. Виправлення є і в гілці 2.0 (2.0.59).

**asyncpg: помилки за класом SQLSTATE (#13636).** Раніше більшість помилок PostgreSQL через asyncpg приходили як
загальний `DBAPIError`. Тепер клас SQLSTATE визначає виняток, як у psycopg: клас 22 — `DataError`, клас 40 (deadlock,
serialization failure) — `OperationalError`. PostgreSQL 16:

```text
SQLAlchemy 2.1.8
2) SELECT 'abc'::int  → DBAPIError (SQLSTATE 22P02)
2) SELECT 1/0         → DBAPIError (SQLSTATE 22012)

SQLAlchemy 2.1.10
2) SELECT 'abc'::int  → DataError (SQLSTATE 22P02)
2) SELECT 1/0         → DataError (SQLSTATE 22012)
```

`IntegrityError` (порушення `UNIQUE` → `409` у News Hub) був і лишився `IntegrityError` — перевірено на обох версіях.
Але код, що ловить `OperationalError`, тепер отримає там і deadlock, і тайм-аут запиту.

## 4. Ліміт тіла запиту: `max_body_size` (FastAPI 0.164) { #body-limit }

Ліміт розміру всього тіла на застосунку, роутері чи ендпоінті; `413` ще до розбору JSON. З 0.165 — `form_limits` для
форм (`400`). News Hub: 1 МіБ на весь застосунок з **кроку 8**.

Розібрано: [Тести безпеки: завелике тіло](../tutorials/08_security/security_tests.md#body-limit) (News Hub),
[Middleware: ліміт тіла запиту](../06_middleware_cache_jobs/middleware.md#body-limit) (успадкування, форми, пастка з middleware).

## 5. Lifespan-залежності: `Depends(scope="lifespan")` (FastAPI 0.166) { #lifespan-deps }

Залежність, яку FastAPI викликає один раз при старті, а код після `yield` — при зупинці. Документація FastAPI тепер
радить її замість `app.state`; `@app.on_event` застарів і підказує саме її:
`DeprecationWarning: on_event is deprecated, use lifespan dependencies instead.`

News Hub лишається на `lifespan` + `app.state` (крок 1): так працює і далі. Розібрано —
[Залежності: lifespan-залежності](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps).

## 6. Ліміт одночасності: `Depends(max_concurrency=N)` (FastAPI 0.163) { #max-concurrency }

Не більше N одночасних викликів залежності; решта чекає, не займаючи потік. Ліміт належить об'єкту `Depends`, а не
функції. Розібрано — [Залежності: ліміт одночасності](../03_fastapi_core/dependencies_lifecycle.md#max-concurrency).

## 7. Клієнти HTTP і LLM { #clients }

- **`httpx2`.** Starlette 1.x хоче для `TestClient` пакет `httpx2` (форк `httpx`) і з одним `httpx` пише
  `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.`
  Тому `httpx2` є в `requirements.txt` (з кроку 10 — `requirements-dev.txt`) кроків 2–12 і прикладів.
- **google-genai 3.0** змінив типову версію API з `v1beta` на `v1` і ходить через `httpx2`. `GeminiClient` у кроках 7–12
  задає `api_version="v1beta"` явно і ловить `httpx2.TransportError` поруч з `httpx.TransportError`
  ([Пул моделей Gemini](../tutorials/07_llm_api/gemini_pool.md#network)).
- **anthropic 2.x** (API-версія 2026-10-21) відхиляє `temperature`/`top_p`/`top_k` з `400`. `AnthropicClient` News Hub їх
  не передає, тож змін не потребував.

**Офіційна документація:** [Release Notes](https://fastapi.tiangolo.com/release-notes/) — зміни у версіях.
