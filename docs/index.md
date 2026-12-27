---
title: "FastAPI українською: безкоштовний підручник з нуля"
description: "Безкоштовний підручник FastAPI українською: від першого ендпоінта до Pydantic, SQLAlchemy, JWT, тестів, Docker і деплою. Два застосунки крок за кроком."
---

# FastAPI українською: безкоштовний підручник з нуля

**Коротко.** News Hub – безкоштовна книга про FastAPI українською та англійською. Спершу ти робиш простий API нотаток, потім новинний агрегатор за 15 кроків: база даних, вхід, тести, Docker і деплой. Для початку досить знати Python: функції, словники, класи.

![Логотипи Python і FastAPI, підпис Modern APIs, built fast](assets/img/fastapi-modern-apis.webp){ width="1536" height="1024" style="height:auto;border-radius:12px" }

**Автор:** Viktor Nikoriak · текст — [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.uk), код — MIT

Новинний агрегатор на FastAPI, зібраний за 15 кроків: від парсера з анотаціями типів до стеку
nginx → API → PostgreSQL + Redis у Docker Compose і CI/CD на GitHub Actions.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;

    subgraph G1["Перший API і база"]
        direction LR
        S1["1 · FastAPI"] --> S2["2 · типи<br>і Pydantic"] --> S3["3 · SQLAlchemy<br>і Alembic"] --> S4["4 · middleware<br>і Redis"]
    end
    subgraph G2["Тести, AI і безпека"]
        direction LR
        S5["5 · тести"] --> S6["6 · AI-інструменти"] --> S7["7 · LLM API"] --> S8["8 · безпека"]
    end
    subgraph G3["Бот, Docker і деплой"]
        direction LR
        S9["9 · Telegram-бот"] --> S10["10 · Docker"] --> S11["11 · Compose<br>і деплой"] --> S12["12 · CI/CD"]
    end
    subgraph G4["Хмара і спостереження"]
        direction LR
        S13["13 · потоки"] --> S14["14 · телеметрія"] --> S15["15 · хмара"]
    end
    G1 --> G2 --> G3 --> G4

    class S1,S2,S3,S4,S5,S6,S7,S8,S9,S10,S11,S12,S13,S14 step
    class S15 success
```

## Історія книги { #story }

Кінець 2021-го. Дмитро знає Django і вчить FastAPI на найпростішому, що є під рукою, — на API нотаток для мобільного застосунку свого друга Тараса ([Zero to Hero: нотатки](notes_tutorial/index.md)). Новини він щодня читає з десятка сайтів і каналів, тож між ділом з'являється ідея: Telegram-бот, який збирає їх в одне місце. Наприкінці нотаток він сідає продумувати архітектуру такого сервісу. А потім настає 24 лютого 2022-го. Новин стає нескінченно: ті самі тривожні заголовки по колу з різних джерел, нічна стрічка, яку оновлюєш знову і знову, — думскролінг рве його на шматки, а знає він від цього не більше. Тоді Дмитро розуміє, що йому потрібно не більше новин, а **фільтр**: без дублів, з перевіреними джерелами, з коротким підсумком замість стіни заголовків і в той час, який він обирає сам. Бот з «агрегатора» стає фільтром — і його мама Олена, яка теж читає новини вночі, стає його першою користувачкою ([Zero to Hero: новинний агрегатор](tutorials/README.md)). Згодом з бази фільтра Дмитро бачить, як змінюється тон новин за темами, — своєрідний барометр. Але книга чесно показує його межу: тон новин — це вимір медіапростору, а не настрою людей.

## Що ти збудуєш

- **Парсер і перевірку даних** — HTML rbc.ua ([BeautifulSoup](01_http_and_rest/html_parsing.md)) та RSS → `NewsItem` (Pydantic); некоректне — у `rejected`.
- **REST API** — стрічка, статистика, повний CRUD, фоновий збір, документація `/docs`.
- **Базу й кеш** — SQLAlchemy 2 async, Alembic, Redis: кеш, rate limit, статус задач.
- **Аналіз LLM** — підсумок, тема, тональність від Gemini або Anthropic, з перевіркою відповіді й circuit breaker.
- **Безпеку** — JWT адміна, bcrypt, захист від SSRF, підписані webhook.
- **Telegram-бота** — команди, підписки на слова, сповіщення.
- **Production** — образ Docker, Compose з nginx, бекап, CI на кожен PR, образ у ghcr.io.

## З чого почати

| Хто ти | Маршрут |
|---|---|
| Ніколи не писав API | [Крок 0. Що таке API](tutorials/00_first_api/index.md): клієнт і сервер, перший API на 13 рядків, перевірка знань |
| Починаєш FastAPI, хочеш найпростіший старт | [Zero to Hero: нотатки](notes_tutorial/index.md): API нотаток з нуля — від «Привіт» до бази даних з міграціями, по одній новій ідеї на крок |
| Починаєш FastAPI | [Як користуватися](00_getting_started/README.md) → [Zero to Hero](tutorials/README.md), крок за кроком; теорію — з частин книги, на які посилається крок |
| Знаєш Django | [Zero to Hero: нотатки](notes_tutorial/index.md) — ті самі нотатки, що в Django, з порівнянням на кожному кроці; або [Основи FastAPI: ендпоінти, параметри, Pydantic і Depends](03_fastapi_core/README.md) → [Zero to Hero](tutorials/README.md) з кроку 2 |
| Шукаєш конкретну тему | [Книга FastAPI](01_http_and_rest/README.md) — частини I–X |
| Потрібна довідка | [Довідник](reference/README.md) |

## Структура

| Розділ | Що там |
|---|---|
| [Як користуватися](00_getting_started/README.md) | передумови, налаштування, структура репозиторію |
| [Zero to Hero: нотатки](notes_tutorial/index.md) | **простий старт**: 35 кроків API нотаток — 13 у пам'яті, 4 з базою (сирий SQL → SQLAlchemy → Alembic), 4 навколо запиту (middleware, кеш Redis, rate limit), 4 про вхід (паролі, JWT, свої нотатки), 4 про тести (шари, підміна залежностей, покриття, CI), 2 про AI-агента (`CLAUDE.md`, дозволи, hook; специфікація і рецензія коду агента), 2 про LLM у застосунку (Claude за інтерфейсом; сім варіантів промпту й eval), 2 про сторінку для браузера (`app.frontend()`; згенерований клієнт); код — `examples/notes_api` |
| [Zero to Hero](tutorials/README.md) | **головний маршрут**: покроковий туторіал, 15 кроків — по одному на папку `steps/NN` |
| Книга FastAPI | теорія до кроків: HTTP і REST → типи → FastAPI → async → бази → middleware і кеш → тести → безпека → інтеграції → Docker і CI. Читай частину, на яку посилається крок |
| [News Hub Deep Dive](deep_dive/README.md) | фінальна версія: архітектура, модулі, запит від початку до кінця |
| [Практика](labs/README.md) | лабораторні до кроків і фінальна лаба |
| [Довідник](reference/README.md) | FastAPI-довідник, «Від Django до FastAPI», Claude Code |

Код — у репозиторії [NikoriakViktor/news_hub](https://github.com/NikoriakViktor/news_hub).
Django-версія тієї самої ідеї — книга [Notes Chat App](https://nikoriak.dev/notes_chat_app/).

Офіційний підручник, з яким звіряється книга: [FastAPI Tutorial — User Guide](https://fastapi.tiangolo.com/uk/tutorial/). Посилання на документацію інших бібліотек стоять наприкінці сторінок.

## Ліцензія і цитування

Текст — за ліцензією [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.uk): можна використовувати з посиланням на автора (Viktor Nikoriak) і книгу. Код — MIT.

```text
Nikoriak, V. (2026). News Hub — книга про FastAPI. https://nikoriak.dev/news_hub/
```
