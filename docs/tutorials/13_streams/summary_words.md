# Підсумок слово за словом

> **Навіщо ця сторінка.** Ти віддаси відповідь моделі, поки вона ще пишеться, і розв'яжеш те, що робить це складним: перевірку тексту, який уже показано, і збій після коду `200`.

## Історія { #story }

Повертаємося до Олени й порожнього екрана. Модель пише слово за словом, тож Дмитро просто передає слова далі. За пів години все працює, і він показує Тарасові.

— Гарно, — каже Тарас. — А що це за «тривожних заголовків стало більше на 47 відсотків»?

Дмитро холоне. Числа «47» у даних немає, модель його вигадала. У звичайному підсумку такі речення викидає перевірка з [кроку 9](../09_telegram_bot/index.md): вона порівнює кожне число з даними. Але перевіряє вона **готовий** текст. А тут речення вже на екрані в мами.

??? question "Подумай: можна перевіряти кожне слово перед показом. Чому це не допоможе?"
    Бо окреме слово нічого не означає. «47» може бути й правдою, і вигадкою: це видно з речення і з даних. Можна тримати речення до крапки й показувати вже перевіреним, тоді текст з'являтиметься реченнями, а не словами. Дмитро обирає інше: чесно назвати показане чернеткою.

## Чернетка і чистовик { #draft }

```python
yield ServerSentEvent(data={}, event="start")
async with aclosing(llm.stream(prompt, system=DAY_TEXT_SYSTEM)) as pieces:
    async for piece in pieces:
        parts.append(piece)
        yield ServerSentEvent(data=SummaryDelta(text=piece), event="delta")
text, dropped = assist.keep_known_numbers("".join(parts), assist._numbers(data))
...
yield ServerSentEvent(data=DayText(text=text, dropped=dropped), event="done")
```

Події розповідають історію: `start` — очисти екран, `delta` — наступний шматок **чернетки**, `done` — перевірений текст, заміни ним чернетку.

```text
$ python examples/streams_client.py summary <токен>
  0.06 с  200 text/event-stream; charset=utf-8
  0.06 с  start: {}
  0.21 с  delta: {"text": "За "}
  0.36 с  delta: {"text": "сьогодні "}
  0.51 с  delta: {"text": "зібрано "}
  …
  7.89 с  delta: {"text": "завтра."}
  7.89 с  done: {"text": "За сьогодні зібрано 168 новин, …", "dropped": 1}
```

`dropped: 1` — те саме речення про 47 відсотків. Воно побуло на екрані кілька секунд і зникло. Це ціна потоку, і Дмитро платить її свідомо: у застосунку чернетка сіра, а чистовик чорний.

У кеш іде лише чистовик. Наступний, хто відкриє підсумок, отримає його однією подією `done` за 0,05 с, без моделі.

## Помилка після `200` { #late-error }

Перша версія перевіряла, чи ввімкнено модель, на початку генератора:

```python
async def late_error() -> AsyncIterable[ServerSentEvent]:
    if not model_is_on():
        raise HTTPException(503, "модель вимкнено")
```

```text
$ curl -i localhost:8010/late-error
HTTP/1.1 200 OK
content-type: text/event-stream; charset=utf-8
```

Код `200`, порожнє тіло. `503` не дійшов до нікого: коли генератор почав працювати, відповідь уже вирушила. Та сама перевірка в залежності:

```text
$ curl -i localhost:8010/early-error
HTTP/1.1 503 Service Unavailable
{"detail":"модель вимкнено"}
```

Тому перед потоком стоїть залежність `plan_summary`. Вона збирає все, що може не вдатися: чи є модель, чи не спрацював запобіжник, чи є новини. І аж тоді віддає генератору готовий план.

```python
@app.post("/api/analytics/summary/stream", response_class=EventSourceResponse, dependencies=[ReaderDep], ...)
async def stream_summary(plan: Annotated[SummaryPlan, Depends(plan_summary)], redis: RedisDep
                         ) -> AsyncIterable[ServerSentEvent]:
```

А якщо модель зламалась на десятому слові? Код уже `200`, тож лишається сказати про це подією:

```python
except LLMError as error:
    yield ServerSentEvent(data=StreamError(detail=str(error)), event="error")
```

Тепер правило з [огляду](index.md#rule) повне: **відомі помилки — до потоку, несподівані — подією, а потік без останньої події вважаємо обірваним**.

## Олена закрила застосунок { #client-left }

??? question "Подумай: Олена закрила екран на другій секунді. Хто платить за решту тексту?"
    Дмитро, якщо модель пише далі. Тому обрив з'єднання має дійти до самої моделі.

Коли клієнт іде, генератор закривають, а `aclosing(...)` закриває і вкладений потік від моделі. Рядок у `finally` лишає слід:

```text
20:55:34 INFO news_hub: fd653dde POST /api/analytics/summary/stream → 200 38.6 ms
20:55:36 INFO news_hub: підсумок потоком: обірвано, шматків 16, 2.5 с
```

Порівняй два рядки. Middleware з [кроку 4](../04_middleware_redis/middleware.md) каже «200, 38.6 ms»: він міряє час до **початку** відповіді. Скільки тривав сам потік і чим закінчився, знає лише другий рядок. Без нього обірваний підсумок у журналі виглядав би як ідеальний запит.

## Глибше: інша модель посеред речення { #fallback }

У [кроці 7](../07_llm_api/gemini_pool.md) збій однієї моделі Gemini означав «спробуй наступну». У потоці це працює лише **до першого слова**. Після нього Олена вже читає початок, і нова модель написала б зовсім інший текст з середини чужого речення. Тому далі — чесна помилка й кнопка «Ще раз».

Далі — [Контрольна точка](checkpoint.md).

**Офіційна документація:** [Server-Sent Events](https://fastapi.tiangolo.com/uk/tutorial/server-sent-events/) — події через `POST`; [Claude: Streaming Messages](https://platform.claude.com/docs/en/build-with-claude/streaming) — як текст частинами віддає модель; [`contextlib.aclosing`](https://docs.python.org/3/library/contextlib.html#contextlib.aclosing) — закрити генератор навіть після обриву.
