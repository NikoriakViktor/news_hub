---
title: "FastAPI middleware, Redis, кеш і фонові задачі: огляд"
description: "Що додати до API на FastAPI після бази даних: middleware, CORS, Redis, кеш, обмеження запитів і фонові задачі. Коротко про кожне й приклади за розділами."
---

# FastAPI middleware, Redis, кеш і фонові задачі: огляд

**Коротко.** Middleware виконує код навколо кожного запиту, CORS дозволяє браузеру читати відповідь з іншої адреси, Redis тримає спільні дані в пам'яті, кеш прискорює повторні запити, rate limit зупиняє надмірні, а фонові задачі виконують довгу роботу після відповіді.

Код навколо кожного запиту, CORS для браузера, Redis як спільна пам'ять процесів, кеш у Redis (cache-aside з версією), обмеження частоти запитів і фонові задачі зі статусом.

## Один запит крізь усю частину { #request-path }

Дмитро пише бекенд News Hub, Тарас — мобільний застосунок і сторінку в браузері. Поки API працює в одному процесі й ним користуються двоє, усе просто. Ця частина — про те, що з'являється, коли користувачів тисячі, процесів чотири, а деякі запити тривають хвилину.

Простежимо один запит Тараса від входу до відповіді. Кожна зупинка — окремий розділ частини:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    B["браузер /<br>застосунок"] --> M["middleware:<br>журнал, CORS"]
    M --> L{"rate limit:<br>не забагато?"}
    L -- ні --> E["429<br>Retry-After"]
    L -- так --> C{"кеш:<br>є готове?"}
    C -- так --> H["відповідь<br>з Redis"]
    C -- ні --> DB["база"] --> H2["відповідь<br>+ у кеш"]
    L -- "довга робота" --> J["202 + job_id<br>фонова задача"]
    R[("Redis<br>спільна пам'ять")] -.- L
    R -.- C
    R -.- J

    class B,M,DB step
    class L,C decision
    class E error
    class H,H2,J success
    class R warning
```

| Зупинка | Питання, на яке відповідає | Розділ |
|---|---|---|
| middleware | як виконати код для **кожного** запиту, навіть для `404`, і не забути його в новому ендпоінті? | [Middleware](middleware.md) |
| CORS | чому браузер не показує відповідь, яку сервер віддав з `200`? | [Помилка CORS у FastAPI: що це і як виправити](cors.md) |
| Redis | де тримати лічильники, кеш і статуси, щоб їх бачили всі процеси? | [Що таке Redis і як ним користуватися в Python](redis_basics.md) |
| кеш | як не рахувати те саме сотні разів — і не віддавати застаріле? | [Стратегії кешування: cache-aside, інвалідація, Redis](caching.md) |
| rate limit | як не дати одному клієнту зайняти весь сервер? | [Rate limit](rate_limiting.md) |
| фонові задачі | як відповісти одразу, коли робота триває хвилину, і не загубити її? | [FastAPI BackgroundTasks чи Celery: фонові задачі](background_jobs.md) |

??? question "Подумай: чому кеш, ліміт і фонові задачі тримаються на Redis, а не на словнику в пам'яті процесу?"
    Бо API працює в кількох процесах, і в кожного свій словник. Ліміт «5 за хвилину» в чотирьох процесах пропускає до двадцяти, кеш скидається лише в одному з чотирьох, а статус задачі бачить тільки той процес, що її запустив. Redis — одна пам'ять на всіх. Це перше, що показує [Що таке Redis і як ним користуватися в Python](redis_basics.md#plain-python), а кожен наступний розділ починає з того самого простого Python і того самого болю.

Кожен розділ частини іде за однією схемою: **історія** → **спершу простий Python** (стандартна бібліотека, запуск) → **проблема** → **як це вирішує** FastAPI чи Redis → деталі з питаннями «Подумай» і справжнім виводом → як це влаштовано в News Hub. Демо — у [`examples/cache_jobs/`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/README.md); більшість працює на `fakeredis` без жодного сервера, а гонитву й мережу видно лише на справжньому Redis.

Одна наскрізна деталь: клієнт Redis у News Hub створює `lifespan` і кладе в `app.state`, а не лише в залежність з `scope="lifespan"`, як сховище на кроці 1. Його потребують не тільки ендпоінти, а й middleware, фонові задачі та цикл розкладу, які працюють поза `Depends`. Кожен розділ показує це на своєму прикладі.

## Розділи

| Розділ | Код | Стан |
|---|---|---|
| [Middleware](middleware.md) | `steps/04_middleware_redis/news_hub/middleware.py` | готово |
| [Помилка CORS у FastAPI: що це і як виправити](cors.md) | `examples/cors/cors_app.py`, `cors_demo.py` | готово |
| [Що таке Redis і як ним користуватися в Python](redis_basics.md) | `examples/cache_jobs/redis_demo.py` | готово |
| [Стратегії кешування: cache-aside, інвалідація, Redis](caching.md) | `steps/04_middleware_redis/news_hub/cache.py`, `examples/cache_jobs/cache_demo.py` | готово |
| [Rate limit](rate_limiting.md) | `steps/04_middleware_redis/news_hub/middleware.py`, `examples/cache_jobs/rate_limit_demo.py` | готово |
| [FastAPI BackgroundTasks чи Celery: фонові задачі](background_jobs.md) | `steps/04_middleware_redis/news_hub/jobs.py`, `examples/cache_jobs/background_jobs_demo.py`, `background_deps_demo.py`, `arq_demo.py` | готово |

## На практиці — Zero to Hero

- [Крок 4. Middleware, кеш і Redis](../tutorials/04_middleware_redis/index.md) — `steps/04_middleware_redis`
- Маршрут нотаток — [розділи 12–14](../notes_tutorial/12_middleware.md): middleware, кеш у Redis і rate limit на нотатках.

Далі: [Middleware](middleware.md) — перша зупинка запиту, з якої починається вся частина.

**Офіційна документація:** [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/) — код навколо кожного запиту; [Background Tasks](https://fastapi.tiangolo.com/uk/tutorial/background-tasks/) — робота після відповіді; [Redis: Commands](https://redis.io/docs/latest/commands/) — довідник команд.
