---
title: "Чому API повільний: трасування FastAPI з OpenTelemetry"
description: "Як знайти, де запит у FastAPI втрачає секунди: що таке трасування і відрізок, чому print з часом не допомагає і що дає OpenTelemetry з Jaeger."
---

# Чому API повільний: трасування FastAPI з OpenTelemetry

**Коротко.** Журнал каже, скільки тривав запит, але не каже, на що пішов час. Це показує трасування: запис одного запиту, розбитий на відрізки з початком і тривалістю – база, Redis, модель. FastAPI пише його сам у форматі OpenTelemetry, а переглянути можна в Jaeger.

> **Код кроку:** [`steps/14_telemetry`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/14_telemetry).
>
> **Передумови:** [Крок 13. Потоки](../13_streams/index.md). Пригодяться [крок 4](../04_middleware_redis/cache.md) (кеш у Redis) і [крок 11](../11_compose_deploy/index.md) (Compose).

## Де ми зараз { #where }

Підсумок з'являється одразу, стрічка їде з Тарасом у метро. Аж ось він пише:

— Стрічка іноді вантажиться дві секунди. Не завжди. Зараз от нормально.

Дмитро відкриває журнал. Middleware з [кроку 4](../04_middleware_redis/middleware.md) міряє кожен запит, і повільний там справді є:

```text
21:06:40 INFO news_hub: bd763201 GET /api/news → 200 2023.7 ms
```

Дві секунди. А на що вони пішли? Запит перевіряв токен, шукав у кеші, ходив у базу, складав JSON. Рядок каже лише **скільки**, а не **де**.

??? question "Подумай: який із кроків запиту ти підозрюєш першим? Чим доведеш?"
    Майже всі кажуть «база»: вона повільна за репутацією. Дмитро теж почав з неї й пів вечора думав над індексами. Репутація — не доказ. Щоб не вгадувати, треба знати час кожного кроку **саме повільного** запиту.

## Перша спроба: секундомір руками { #naive }

```python
start = time.perf_counter()
key = await cache.key("list", {...})
print("ключ", time.perf_counter() - start)

start = time.perf_counter()
cached = await cache.get(key)
print("кеш", time.perf_counter() - start)
...
```

П'ять таких пар, і в консолі каша. Одночасно йде десять запитів, їхні рядки перемішані, і вже не зрозуміло, чий це «кеш 0.002». Щоб розплутати, потрібен номер запиту в кожному рядку. Щоб побачити, що було всередині чого, потрібні відступи. А коли все знайдено, це треба звідусіль прибрати.

Дмитро зупиняється: він щойно почав писати власну систему трасування. Вона вже існує.

## Ідея: чек із часом на кожній страві { #idea }

Уяви чек, де біля кожної страви стоїть, коли її почали готувати й коли віддали. Гість чекав сорок хвилин, а з чека видно: салат 5 хвилин, суп 5, а качка пів години стояла в черзі до печі. Сперечатися нема про що.

- **Трасування** (trace) — увесь чек, один запит.
- **Відрізок** (span) — один рядок: назва, початок, тривалість. Відрізки вкладені один в одного.
- **OpenTelemetry** — спільний формат таких чеків. Його розуміють десятки переглядачів, і FastAPI пише в ньому сам.

## Що додаємо { #what }

| Що | Де | Розділ |
|---|---|---|
| трасування запитів без рядка коду | змінні середовища | [FastAPI OpenTelemetry: приклад з Jaeger без змін у коді](first_trace.md) |
| відрізки бази, Redis і моделі | `news_hub/telemetry.py` | [OpenTelemetry span на Python: SQLAlchemy і Redis](own_spans.md) |
| пауза після збою Redis | `news_hub/cache.py` | [Власні відрізки: база і Redis](own_spans.md#fix) |
| трасування без чужих даних | `hide_personal`, `logs=False` | [Персональні дані в логах і трасуванні: як прибрати](privacy.md) |
| переглядач Jaeger | `docker-compose.yml`, профіль `tracing` | [OpenTelemetry і Jaeger](first_trace.md#jaeger) |

## Було → стало { #architecture }

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph B["Було"]
        direction LR
        A1["запит"] --> A2["API"] --> A3["журнал:<br>2023.7 ms"]
    end
    subgraph C["Стало"]
        direction LR
        C1["запит"] --> C2["API"] --> C3["журнал:<br>2023.7 ms, trace=…"]
        C2 -. "у фоні" .-> C4["Jaeger: відрізки<br>цього запиту"]
        C3 -. "за trace" .-> C4
    end
    B --> C

    class A1,A2,C1,C2 step
    class A3 warning
    class C3,C4 success
```

Застосунок не чекає переглядача: відрізки йдуть пачками у фоні. Jaeger вимкнено — API працює, як працював.

Далі — [FastAPI OpenTelemetry: приклад з Jaeger без змін у коді](first_trace.md).

**Офіційна документація:** [FastAPI: OpenTelemetry](https://fastapi.tiangolo.com/advanced/opentelemetry/) — що записується саме і як увімкнути; [OpenTelemetry: Traces](https://opentelemetry.io/docs/concepts/signals/traces/) — трасування й відрізки.
