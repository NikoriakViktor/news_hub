---
title: "FastAPI OpenTelemetry: приклад з Jaeger без змін у коді"
description: "Як увімкнути OpenTelemetry у FastAPI трьома змінними середовища, побачити перше трасування в терміналі або в Jaeger через Docker Compose і знайти запит за номером."
---

# FastAPI OpenTelemetry: приклад з Jaeger без змін у коді

**Коротко.** Встанови `fastapi[opentelemetry]` і задай три змінні: `FASTAPI_OTEL_AUTO_CONFIGURE=true`, `OTEL_SERVICE_NAME` та `OTEL_EXPORTER_OTLP_ENDPOINT`. Код міняти не треба: FastAPI сам запише запит, залежності й ендпоінт. Дивися їх у Jaeger на порту `16686`, але назовні цей порт не відкривай.

> **Навіщо ця сторінка.** Ти отримаєш трасування запиту, не змінивши жодного рядка коду, і навчишся його читати.

## Три змінні { #three }

FastAPI вміє записувати відрізки сам. Треба дві речі: пакети для надсилання й адреса, куди надсилати.

```text
# requirements.txt
fastapi[opentelemetry]>=0.166
```

```bash
export FASTAPI_OTEL_AUTO_CONFIGURE=true                       # дозволити надсилання
export OTEL_SERVICE_NAME=news-hub                             # як нас назвати
export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318      # куди
```

Для локальної розробки пакети вже є: `fastapi[standard]` включає те саме.

??? question "Подумай: чому адреса — у змінних середовища, а не в коді?"
    Той самий застосунок працює в тебе, у CI і на сервері. Удома трасування йде в термінал, на сервері — в Jaeger, у тестах — нікуди. Код однаковий, змінюється лише оточення. Так само з кроку 3 живе `DATABASE_URL`.

## Подивитися без Docker { #print }

`examples/print_trace.py` — приймач на кілька десятків рядків: слухає порт 4318 і друкує кожен запит деревом.

```bash
python examples/print_trace.py          # перший термінал
```

У другому — застосунок із трьома змінними вгорі. Ось повільний запит стрічки: лише ті три рядки, які FastAPI пише сам.

```text
GET /api/news                      +    0.0 мс    2010.9 мс  limit=50
  fastapi.dependencies             +    0.8 мс       2.0 мс
  fastapi.endpoint                 +    2.9 мс    2005.9 мс
```

Перше число — коли відрізок почався, друге — скільки тривав. Відступ показує, що всередині чого.

Уже без жодного рядка коду зрозуміло: токени й сесія бази, тобто залежності, ні до чого: 2 мілісекунди. Дві секунди зникли **всередині ендпоінта**. Але що саме там сталося, FastAPI не знає: для нього це просто наша функція.

## Переглядач Jaeger { #jaeger }

Для сервера зручніший Jaeger: список запитів, пошук за тривалістю, графік. У `docker-compose.yml` він за профілем, тож без потреби не запускається:

```yaml
  jaeger:
    image: jaegertracing/jaeger:2.23.0
    profiles: [tracing]
    ports:
      - "127.0.0.1:16686:16686"
```

```bash
# у .env: FASTAPI_OTEL_AUTO_CONFIGURE=true
docker compose --profile tracing up -d --wait
```

Відкрий `http://localhost:16686` і обери сервіс `news-hub`.

Порт відкрито лише для самої машини: у Jaeger немає входу з паролем. Щоб подивитися на трасування сервера, прокинь порт через SSH: `ssh -L 16686:localhost:16686 сервер`.

Ще одна змінна в Compose — `OTEL_METRICS_EXPORTER=none`. FastAPI вміє надсилати й метрики, але Jaeger приймає лише трасування.

## Від рядка журналу до трасування { #from-log }

Повільних запитів мало, а в списку їх сотні. Як знайти саме той, на який скаржиться Тарас? Middleware тепер дописує в журнал номер трасування:

```text
21:15:21 INFO news_hub: 8be23a02 GET /api/news → 200 2009.9 ms trace=4b9be405f0b48ec1b43a00c717cdbf3c
```

Копіюєш номер у пошук Jaeger і бачиш саме цей запит. Коли трасування вимкнено, рядок такий, як був.

## Потік із кроку 13 { #stream }

У [кроці 13](../13_streams/summary_words.md#client-left) журнал казав про підсумок лише час до **початку** відповіді. Трасування бачить увесь потік:

```text
21:26:28 INFO news_hub: 519b8fd1 POST /api/analytics/summary/stream → 200 54.3 ms trace=bb9d9b05…

POST /api/analytics/summary/stream +    0.0 мс   10613.9 мс
  fastapi.dependencies             +    3.6 мс      43.0 мс
    …
  llm stream                       +   47.7 мс   10563.8 мс  slow-demo
```

54 мілісекунди й десять секунд — той самий запит. Обидва числа правильні, просто про різне.

Далі — [OpenTelemetry span на Python: SQLAlchemy і Redis](own_spans.md).

**Офіційна документація:** [FastAPI: OpenTelemetry](https://fastapi.tiangolo.com/advanced/opentelemetry/) — змінні й параметр `telemetry`; [Jaeger: Getting Started](https://www.jaegertracing.io/docs/2.23/getting-started/) — запуск і порти.
