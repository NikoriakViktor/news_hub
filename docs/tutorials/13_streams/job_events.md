---
title: "FastAPI SSE: показати перебіг фонової задачі"
description: "Приклад Server-Sent Events у FastAPI: EventSourceResponse, події progress і done, Last-Event-ID після обриву, пінг кожні 15 секунд, nginx і межі SSE."
---

# FastAPI SSE: показати перебіг фонової задачі

**Коротко.** Щоб клієнт не питав щосекунди, чи готова задача, віддай йому потік Server-Sent Events: ендпоінт з `EventSourceResponse` надсилає подію, коли стан змінився. Дай кожній події `id`: після обриву клієнт пришле його в `Last-Event-ID`. З'єднання під час тиші FastAPI тримає сам коротким `ping`.

> **Навіщо ця сторінка.** Ти заміниш опитування на Server-Sent Events, зрозумієш, навіщо події `id`, і побачиш, що тримає з'єднання живим, коли сказати нема чого.

## Історія { #story }

Уночі назбиралися новини, і Дмитро запускає їхній аналіз у фоні. З [кроку 4](../04_middleware_redis/background_jobs.md) це працює так: сервер одразу відповідає `202` і номером задачі, а клієнт питає про стан.

— Мій екран адміна схожий на дитину в машині, — каже Тарас. — «Вже приїхали? А тепер? А тепер?»

Щосекунди запит, і майже завжди та сама відповідь.

??? question "Подумай: якщо питати рідше, раз на десять секунд, запитів поменшає вдесятеро. Що стане гірше?"
    Стан на екрані відставатиме до десяти секунд. Опитування завжди змушує обирати між зайвими запитами і запізненням. Події прибирають цей вибір: говорить той, хто знає, що щось змінилося.

## Рішення { #solution }

Server-Sent Events — це відповідь, яка не закінчується, поки серверу є що сказати. Кожна подія має назву (`event`), дані (`data`) і, за бажання, `id`.

```python
async def job_events(job_id: str, redis: Redis, last_seen: str | None = None,
                     poll: float = JOB_POLL, limit: float = JOB_STREAM_LIMIT) -> AsyncGenerator[ServerSentEvent]:
    jobs, deadline = JobStore(redis), time.monotonic() + limit
    while time.monotonic() < deadline:
        job = await jobs.get(job_id)
        if job is None:
            yield ServerSentEvent(data=StreamError(detail=f"задачі {job_id} вже немає"), event="error")
            return
        if job.status in ("done", "failed"):
            yield ServerSentEvent(data=job, event="done", id=job_mark(job))
            return
        if (mark := job_mark(job)) != last_seen:
            last_seen = mark
            yield ServerSentEvent(data=job, event="progress", id=mark)
        await asyncio.sleep(poll)
```

Опитування нікуди не зникло. Воно переїхало з телефона в сервер: тепер Redis двічі на секунду читає сам сервер, поруч, без мережі. А клієнт чує лише зміни:

```text
$ python examples/streams_client.py job <токен>
  0.05 с  progress id=running:0: 0 з 0
  0.55 с  progress id=running:1: 1 з 5
  1.05 с  progress id=running:3: 3 з 5
  1.55 с  progress id=running:4: 4 з 5
  2.05 с  done id=done:5: 5 з 5
```

Новини «2 з 5» у виводі немає: за півсекунди задача встигла зробити дві. Це не втрата, бо кожна подія несе **повний** стан, а не «плюс одна».

Ендпоінт майже порожній:

```python
@app.get("/api/jobs/{job_id}/events", response_class=EventSourceResponse, dependencies=[AdminDep], ...)
async def stream_job(job_id: Annotated[str, Depends(get_job_or_404)], redis: RedisDep,
                     last_event_id: Annotated[str | None, Header()] = None) -> AsyncIterable[ServerSentEvent]:
    async for event in job_events(job_id, redis, last_event_id):
        yield event
```

`get_job_or_404` — залежність. Вона виконується до потоку, тож неіснуюча задача дає чесне `404`:

```text
HTTP/1.1 404 Not Found
{"detail":"задачі nope немає"}
```

## Навіщо `id` { #event-id }

Тарас заїжджає в тунель, з'єднання рветься. Застосунок під'єднується знову й передає в заголовку `Last-Event-ID` останній побачений `id`, наприклад `running:3`. Сервер бачить, що цей стан уже показано, і мовчить до наступної зміни.

Тут `id` — не номер по порядку, а **опис стану**: статус і скільки новин позаду. Тому сервер не зберігає історію подій. Йому досить порівняти два рядки.

## Коли нема чого сказати { #ping }

??? question "Подумай: nginx із кроку 11 закриває з'єднання після 65 секунд тиші. Аналіз однієї новини може тривати довше. Чому потік не обірветься?"
    Бо тиші немає. FastAPI сам надсилає в потік SSE коментар `: ping`, коли подій довго не було. Клієнт такі рядки пропускає, а nginx бачить, що з'єднання живе.

Дослід: ендпоінт мовчить 40 секунд.

```text
  0.0 'event: start\n'
 15.0 ': ping\n'
 32.7 ': ping\n'
 42.7 'event: done\n'
```

Пінг приходить приблизно раз на 15 секунд. А ще FastAPI додає до SSE два заголовки: `Cache-Control: no-cache` (не зберігай) і `X-Accel-Buffering: no` (nginx, не збирай шматки докупи). Для JSON Lines цих заголовків і пінгів **немає**: якщо між рядками бувають довгі паузи, бери SSE.

## Що робить застосунок по дорозі { #proxy }

Між сервером і Тарасом стоять nginx і, можливо, стиснення. Чи не зберуть вони потік назад у цілу відповідь? Дмитро поставив ендпоінт, що віддає рядок на секунду, за `nginx.conf` з кроку 11 і за `GZipMiddleware`:

| Шлях | Рядки приходили |
|---|---|
| напряму | на 0, 1, 2, 3, 4-й секунді |
| через nginx кроку 11 | на 0, 1, 2, 3, 4-й секунді |
| через `GZipMiddleware` | на 0, 1, 2, 3, 4-й секунді |

На цих налаштуваннях нічого не затримується. Інший проксі або CDN перевір так само, перш ніж довіряти йому потік.

## Чого це не вирішує { #limits }

- Кожен глядач тримає відкрите з'єднання. Для екрана адміна це дрібниця, для тисяч глядачів — окрема задача.
- Якщо процес, що виконував задачу, впав, стан назавжди лишиться `running`. Тому потік закривається сам через 15 хвилин.
- Браузерний `EventSource` не вміє надсилати заголовок `Authorization`. Застосунок Тараса читає потік звичайним HTTP-клієнтом, тож його це не стосується.

Далі — [LLM streaming у FastAPI: відповідь слово за словом](summary_words.md).

**Офіційна документація:** [Server-Sent Events](https://fastapi.tiangolo.com/uk/tutorial/server-sent-events/) — `ServerSentEvent`, `Last-Event-ID`, пінг; [MDN: Using server-sent events](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events) — формат подій і `EventSource`.
