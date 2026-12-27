---
title: "Завдання з OpenTelemetry: знайди повільний запит"
description: "Практика OpenTelemetry у FastAPI: навмисно зламати Redis, знайти причину повільного запиту в трасуванні, типові помилки і власні відрізки без зайвих даних."
---

# Завдання з OpenTelemetry: знайди повільний запит

**Коротко.** Щоб закріпити трасування, навмисно зроби Redis недоступним, відправ запит і знайди в дереві відрізків, хто забрав дві секунди. Docker для цього не потрібен. Потім додай власні відрізки для обмеження частоти й завантаження сторінок і виріши, що в них можна записати.

> **Навіщо ця сторінка.** Ти сам влаштуєш повільний запит, знайдеш його причину в трасуванні й перевіриш, що чужих даних там немає.

## Перевір, що крок робочий { #check }

З папки `steps/14_telemetry`:

```text
$ pytest -q
651 passed, 8 deselected
$ mypy --strict news_hub
Success: no issues found in 45 source files
```

Тепер злам Redis навмисно. Потрібні три термінали, Docker не потрібен:

```bash
# 1. приймач трасувань
python examples/print_trace.py
```

```bash
# 2. застосунок, у якого Redis «десь пропав»
export DATABASE_URL=sqlite+aiosqlite:///demo.db
alembic upgrade head
export REDIS_URL=redis://192.0.2.1:6379/0 REDIS_PAUSE=0
export FASTAPI_OTEL_AUTO_CONFIGURE=true OTEL_SERVICE_NAME=news-hub OTEL_METRICS_EXPORTER=none
export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
python examples/streams_server.py
```

```bash
# 3. запити
curl -s -o /dev/null -w '%{time_total}\n' "localhost:8000/api/news?limit=5"
```

- [ ] `curl` показує трохи більше ніж 2 секунди.
- [ ] За кілька секунд у першому терміналі є дерево, а в ньому `redis GET … ✗ TimeoutError`.
- [ ] Номер `trace=` у журналі другого термінала той самий.
- [ ] Перезапусти застосунок без `REDIS_PAUSE=0`: повільний лише перший запит.

З Docker те саме видно в Jaeger: `docker compose --profile tracing up -d --wait`, потім `docker compose pause redis`. Не забудь `docker compose unpause redis`.

## Типові помилки { #mistakes }

| Що видно | Причина | Що робити |
|---|---|---|
| трасувань немає, помилок теж | не задано `FASTAPI_OTEL_AUTO_CONFIGURE=true` | без неї FastAPI нічого не надсилає |
| `Automatic OpenTelemetry export requires fastapi[opentelemetry]` у журналі | встановлено голий `fastapi` | додай extra в `requirements.txt` |
| у Jaeger порожньо, у журналі помилки `/v1/metrics` | Jaeger не приймає метрик | `OTEL_METRICS_EXPORTER=none` |
| повільний запит є, а причини не видно | порожнє місце між відрізками | додай там відрізок |
| трасувань забагато | записується кожен запит | `OTEL_TRACES_SAMPLER_ARG=0.1` — кожен десятий |

Останній рядок має ціну: рідкісний повільний запит може не потрапити у вибірку.

## Практика { #practice }

**1.** Закрий діру зі [збору новин](own_spans.md#gap): додай відрізок навколо звернення до Redis в обмеженні частоти (`news_hub/middleware.py`).

??? success "Підказка"

    Знайди `pipe.incr(key)` і загорни виконання всього набору команд: `with outside("redis INCR", **{"db.system.name": "redis"}):`. Адреси клієнта в назві й атрибутах бути не повинно: ключ містить IP.

**2.** Додай відрізок навколо завантаження сторінки в `safe_fetch.py`. Що записати, а що ні?

??? success "Відповідь"

    Записати варто хост і код відповіді. Повну адресу — ні: у чужих адресах бувають токени в параметрах.

## Самоперевірка { #self-check }

1. Чому п'ять `print` із секундоміром не допомогли?
2. Стрічка працювала без помилок. Чому це все одно була проблема?
3. Чому не досить зменшити тайм-аут Redis?
4. Чому `invalidate()` не зважає на паузу?
5. Де в телеметрії може опинитися номер чату, якщо ніхто його не записував?

??? success "Відповіді"

    1. Запити йдуть одночасно, рядки перемішуються, а вкладеності не видно.
    2. Кожен запит платив дві секунди за кеш, якого немає. Помилки не було, тож ніхто не шукав.
    3. Чекав би однаково кожен запит, а короткий тайм-аут спрацьовує й на живому, але завантаженому Redis.
    4. Redis міг уже ожити зі старою стрічкою, і інший процес віддав би її як свіжу.
    5. В адресі запиту, у повідомленні помилки та в її трасі.

## Що далі { #next }

Тепер на питання «чому повільно?» Дмитро відповідає не здогадом, а рядком із часом.

- [Крок 15. Хмара](../15_cloud/index.md) — Дмитро закриває кришку ноутбука, і в Тараса порожньо.
- [News Hub Deep Dive](../../deep_dive/README.md) — як влаштована вся система (розібрано версію кроку 12).
- [Практика](../../labs/README.md) — лабораторні до кроків.

Попередній крок — [Крок 13. Потоки](../13_streams/index.md).

**Офіційна документація:** [FastAPI: OpenTelemetry](https://fastapi.tiangolo.com/advanced/opentelemetry/) — усі налаштування `telemetry`; [OpenTelemetry: змінні SDK](https://opentelemetry.io/docs/languages/sdk-configuration/general/) — `OTEL_SERVICE_NAME`, вибірка.
