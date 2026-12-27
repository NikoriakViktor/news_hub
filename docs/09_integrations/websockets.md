---
title: "FastAPI WebSocket: приклад чату, вхід і кілька воркерів"
description: "Що таке WebSocket і як зробити чат на FastAPI: найпростіший приклад, автентифікація, перевірка Origin, розсилка всім, Redis Pub/Sub і тести."
---

# FastAPI WebSocket: приклад чату, вхід і кілька воркерів

**Коротко.** WebSocket – це з'єднання, яке лишається відкритим, тож сервер може писати клієнту сам, без нового запиту. У FastAPI його оголошує `@app.websocket("/ws")`: спершу `await websocket.accept()`, далі `receive_text()` і `send_text()` у циклі. Для кількох воркерів потрібен Redis Pub/Sub.

> **Що ти винесеш з цього розділу.** Ти побачиш, чому чат на звичайному HTTP змушує клієнта питати сервер знову й знову, і як WebSocket замінює ці питання одним довгим з'єднанням, у яке сервер пише сам. Почнемо з опитування на простому Python, потім — найпростіший WebSocket у FastAPI на десять рядків. Далі — те, що ламається, коли чат іде в продакшн: чужий сайт у браузері користувача, токен у журналах, права, які змінюються посеред розмови, повільний клієнт і два воркери, що не чують одне одного. Код: [`ws_basics_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/ws_basics_demo.py) (основи), [`ws_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/ws_app.py) (чат кімнат), [`ws_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/ws_demo.py) (два справжні сервери uvicorn), [`test_ws.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/test_ws.py). Версії: FastAPI 0.168.1, websockets 17.4, uvicorn 0.57.

## Історія: чат про новини { #story }

Дмитро пише бекенд News Hub. Олена й Тарас просять чат: вони живуть у різних містах і хочуть обговорювати новини в кімнаті `newsroom`, щойно ті з'являються. Тарас, який робить ще й мобільний клієнт, питає просте: «Як мій застосунок дізнається, що Олена щось написала?»

У звичайному HTTP розмову завжди починає клієнт: він надсилає запит, сервер відповідає — і на цьому все. Сервер не може сам «подзвонити» клієнту.

??? question "Подумай: як тоді Олена дізнається про нове повідомлення Тараса, якщо в неї є лише HTTP?"
    Лише одним способом: питати сервер самій, знову й знову — «є щось нове?». Це називається **опитування** (polling). Спробуймо, скільки воно коштує.

## Спершу — простий Python { #plain-python }

Без фреймворку і без мережі: «сервер» — це список повідомлень, а `get_messages(after)` робить те саме, що робив би `GET /messages?after=N`. Олена питає кожні 0.3 секунди, Тарас пише через 0.35 секунди після старту:

```python title="ws_basics_demo.py (простий Python)"
MESSAGES: list[str] = []          # «сервер»: список повідомлень чату


def get_messages(after: int) -> list[str]:
    """Те, що робив би GET /messages?after=N: повернути все, що з'явилось після N."""
    return MESSAGES[after:]


async def olena_polls(interval: float, duration: float) -> None:
    requests = empty = 0
    seen = 0
    while time.perf_counter() - START < duration:
        requests += 1
        new = get_messages(seen)
        if new:
            seen += len(new)
            print(f"   t={time.perf_counter() - START:.2f} с  Олена побачила {new}")
        else:
            empty += 1
        await asyncio.sleep(interval)
    print(f"   запитів: {requests}, з них порожніх: {empty}")
```

```text
--- 1. простий Python: Олена питає сервер кожні 0.3 с упродовж 1.5 с
   t=0.35 с  Тарас надіслав повідомлення
   t=0.60 с  Олена побачила ['Тарас: Привіт']
   запитів: 5, з них порожніх: 4
```

??? question "Подумай: що тут болить? Подивись на два числа — затримку і кількість порожніх запитів."
    **Затримка.** Тарас написав на 0.35 с, а Олена побачила на 0.60 с — коли настала її черга питати. У найгіршому разі запізнення дорівнює всьому інтервалу.

    **Порожня робота.** Чотири запити з п'яти не принесли нічого. Кожен — це з'єднання, заголовки, автентифікація, запит у базу. Тепер помнож: сто читачів у чаті, кожен питає щосекунди, — сто запитів на секунду, і майже всі порожні.

    Зменшиш інтервал — зменшиш затримку, але порожніх запитів стане ще більше. Збільшиш — навпаки. Опитування не може виграти обидва.

## Проблема { #problem }

Опитування — це компроміс, який нікого не влаштовує:

1. **Запізнення.** Повідомлення чекає, доки клієнт не спитає. Для чату секунда — вже помітно.
2. **Порожні запити.** Більшість відповідей — «нового немає», а сервер на кожну витрачає ресурси.
3. **Сервер не може почати першим.** Подія сталася на сервері (новина зібрана, учасника вилучили) — а повідомити клієнта нема як, доки той не спитає.

Потрібен канал, у який **сервер може писати сам**, коли щось сталося, — без нового запиту від клієнта.

## Ідея простими словами: HTTP проти WebSocket { #http-vs-ws }

HTTP — це **листування**: клієнт надсилає лист, сервер відповідає, і розмову закінчено. Щоб дізнатися новини, треба писати новий лист.

WebSocket — це **телефонний дзвінок**: клієнт один раз дзвонить, сервер бере слухавку, і далі обидва говорять, коли їм є що сказати, доки хтось не покладе слухавку.

Технічно дзвінок починається як звичайний HTTP-запит `GET` із заголовком `Upgrade: websocket` — «давай перейдемо на інший протокол». Це **рукостискання** (handshake). Сервер відповідає `101 Switching Protocols`, і з цієї миті те саме TCP-з'єднання — вже не HTTP, а канал WebSocket. Дані в ньому йдуть **кадрами** (frames): текстовими, бінарними і службовими (ping, close).

```mermaid
sequenceDiagram
    participant O as браузер Олени
    participant S as сервер
    participant A as браузер Тараса

    Note over O,S: HTTP: питати щосекунди
    O->>S: GET /messages?after=41
    S-->>O: [] — нового немає
    A->>S: POST /messages «Привіт»
    O->>S: GET /messages?after=41
    S-->>O: [42: «Привіт»] — із запізненням

    Note over O,A: WebSocket: одне з'єднання, сервер пише сам
    O->>S: GET /ws/rooms/newsroom + Upgrade: websocket
    S-->>O: 101 Switching Protocols
    A->>S: {"text": "Привіт"}
    S-->>O: {"type": "message", "text": "Привіт"} — одразу
    S-->>A: {"type": "message", "text": "Привіт"}
```

Опитування робить сотні порожніх запитів і однаково запізнюється. WebSocket тримає одне з'єднання на вкладку, і сервер пише, щойно є що сказати. Ціна — тисячі відкритих з'єднань: потік на кожне їх не витримає, потрібен цикл подій (ASGI, uvicorn). Якщо дані йдуть лише від сервера, SSE простіший — [порівняння](../01_http_and_rest/api_styles.md#sse).

??? question "Подумай: якщо WebSocket такий зручний, навіщо тоді звичайні HTTP-ендпоінти? Чому не зробити все через нього?"
    Бо HTTP-запит короткий і незалежний: його легко кешувати, повторити, балансувати між серверами, захистити middleware і rate limit. Довге з'єднання — це стан, який сервер мусить тримати годинами, і перевірки, які доводиться розкладати в часі (про це вся друга половина сторінки). WebSocket беруть лише там, де справді потрібні повідомлення в обидва боки й без затримки: чат, спільне редагування, ігри.

## Як це вирішує FastAPI { #solution }

У FastAPI маршрут WebSocket оголошується так само просто, як HTTP-маршрут, — лише декоратор інший: `@app.websocket` замість `@app.get`. Найменший можливий приклад — «ехо»: сервер повертає кожне повідомлення назад.

```python title="ws_basics_demo.py (фрагмент)"
@app.websocket("/ws/echo")
async def echo(websocket: WebSocket) -> None:
    await websocket.accept()                                   # відповісти на рукостискання: «так, переходимо»
    LOG.append("accept")
    try:
        while True:
            text = await websocket.receive_text()              # чекати наступного повідомлення клієнта
            LOG.append(f"отримав {text!r}")
            await websocket.send_text(f"ехо: {text}")          # відповісти в те саме з'єднання
    except WebSocketDisconnect as error:                       # клієнт закрив з'єднання
        LOG.append(f"клієнт пішов, код {error.code}")
```

Рядок за рядком:

- **`websocket: WebSocket`** — об'єкт з'єднання. FastAPI передає його за типом, як `Request` у звичайному маршруті.
- **`await websocket.accept()`** — сервер «бере слухавку»: відповідає `101` на рукостискання. До `accept()` ще можна відмовити — це знадобиться для перевірки `Origin` [нижче](#origin).
- **`while True`** — функція живе стільки, скільки з'єднання. Звичайний ендпоінт повертає відповідь і закінчується; WebSocket-ендпоінт — це цикл.
- **`receive_text()`** чекає наступного кадру від клієнта; `send_text()` пише в те саме з'єднання. Є й `receive_json()` / `send_json()` — те саме з JSON.
- **`WebSocketDisconnect`** — виняток, коли клієнт закрив з'єднання. У ньому є `code` — **код закриття** (про коди — [нижче](#auth)).

`TestClient` з FastAPI вміє відкрити WebSocket без сервера й мережі — через увесь стек FastAPI/Starlette:

```python title="ws_basics_demo.py (фрагмент)"
client = TestClient(app)
with client.websocket_connect("/ws/echo") as ws:
    for text in ["привіт", "як справи?"]:
        ws.send_text(text)
        print(f"   надіслали {text!r:<14} → отримали {ws.receive_text()!r}")
print(f"   журнал сервера: {LOG}")
```

??? question "Подумай: блок `with` закінчився — клієнт закрив з'єднання. Що буде в журналі сервера останнім рядком? І що відповість звичайний `GET /ws/echo`?"
    ```text
    --- 2. найпростіший WebSocket: ехо
       надіслали 'привіт'       → отримали 'ехо: привіт'
       надіслали 'як справи?'   → отримали 'ехо: як справи?'
       журнал сервера: ['accept', "отримав 'привіт'", "отримав 'як справи?'", 'клієнт пішов, код 1000']
       звичайний GET на /ws/echo → 404
    ```

    Вихід з `with` закрив з'єднання кодом `1000` («нормальне закриття»), `receive_text()` на сервері кинув `WebSocketDisconnect`, і цикл закінчився. А звичайний `GET` маршрут WebSocket не бачить: `@app.websocket` реєструє маршрут лише для рукостискань WebSocket, тож для HTTP це `404`.

### Сервер пише сам, параметри — як у HTTP { #server-push }

Тепер те, чого HTTP не вміє: клієнт нічого не просить, а сервер надсилає події. І параметри шляху та рядка запиту працюють так само, як у звичайних маршрутах — з `Annotated` і перевіркою:

```python title="ws_basics_demo.py (фрагмент)"
@app.websocket("/ws/rooms/{room}")
async def room_feed(websocket: WebSocket, room: str, limit: Annotated[int, Query(ge=1, le=10)] = 3) -> None:
    await websocket.accept()
    for number in range(1, limit + 1):                        # клієнт нічого не просить — сервер пише сам
        await websocket.send_json({"room": room, "event": number})
    await websocket.close(code=1000)                          # 1000 — нормальне закриття
```

??? question "Подумай: що отримає клієнт для `?limit=2`? А для `?limit=99` — адже `422` у WebSocket не буває?"
    ```text
    --- 3. сервер пише сам; шлях і Query перевіряються, як у HTTP
       отримали: {'room': 'newsroom', 'event': 1}
       отримали: {'room': 'newsroom', 'event': 2}
       далі: WebSocketDisconnect, код 1000
       limit=99 → WebSocketDisconnect, код 1008
    ```

    Дві події без жодного запиту клієнта, потім нормальне закриття `1000`. А `limit=99` не пройшов `le=10`: FastAPI перевірив параметр **до** виклику функції, як для HTTP, але відповісти `422` вже не може — замість цього він закриває з'єднання кодом `1008` («порушення правил»).

Залежності (`Depends`) у WebSocket-маршрутах теж працюють; помилку там кидають не `HTTPException`, а `WebSocketException` з кодом закриття. Приклад чату з токеном у `Depends` і чому наївна розсилка в циклі падає на першому зниклому клієнті — у [Які бувають API: WebSocket](../01_http_and_rest/api_styles.md#websocket).

## Що ламається в продакшні { #production }

Ехо працює. Але Дмитро запускає справжній чат — і з'ясовується, що найпростіший приклад мовчить про головне:

- з'єднання живе годинами, а права змінюються: учасника вилучили з кімнати, а його вкладка далі читає й пише;
- будь-який сайт, відкритий у браузері учасника, може під'єднатися до чату від його імені — cookie поїде разом із запитом;
- токен у URL потрапляє в журнали доступу;
- з двома воркерами uvicorn учасники на різних процесах одне одного не чують;
- один повільний клієнт гальмує розсилку всім;
- як усе це протестувати без браузера.

Далі — по одному, від з'єднання до кількох процесів.

## Ментальна модель: перевірки розкладені в часі { #mental-model }

HTTP-запит перевіряється один раз. WebSocket — це **одне рукостискання і потім довге життя**, тож перевірки розкладаються в часі:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph H["1. рукостискання: GET + Upgrade"]
        direction LR
        h1{"Origin у білому<br>списку?"} -- ні --> h2["close до accept<br>HTTP 403"]
    end
    subgraph A["2. перше повідомлення, 5 с"]
        direction LR
        a1{"токен<br>дійсний?"} -- ні --> a2["close 4401"]
    end
    subgraph M["3. доступ до кімнати"]
        direction LR
        m1{"учасник?"} -- ні --> m2["close 4403"]
    end
    subgraph L["4. кожне повідомлення і кожна подія"]
        direction LR
        l1{"ще учасник?"} -- ні --> l2["close 4403"]
        l1 -- так --> l3["Pydantic ChatIn"] --> l4["hub.publish"]
    end
    H -- так --> A
    A -- так --> M
    M -- так --> L

    class h1,a1,m1,l1 decision
    class h2,a2,m2,l2 error
    class l3 step
    class l4 success
```

Код — [`examples/integrations/ws_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/ws_app.py): чат кімнат на FastAPI. Демо [`ws_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/ws_demo.py) піднімає **справжні сервери uvicorn** на `127.0.0.1` і під'єднується клієнтом `websockets`; тести — [`test_ws.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/test_ws.py).

## Рукостискання і `Origin` { #origin }

Почнемо з першої перевірки. Браузер, відкриваючи WebSocket, сам додає до рукостискання заголовок **`Origin`** — адресу сторінки, з якої йде з'єднання (`https://news.example`).

??? question "Подумай: на сторінці `evil.example` скрипт робить `new WebSocket("wss://news.example/ws/…")`. Для `fetch` браузер застосував би CORS. А тут?"
    WebSocket **не підпадає під CORS**: браузер дозволяє сторінці `evil.example` відкрити з'єднання до чужого сайту, і cookie сесії `news.example` поїде разом із рукостисканням. Якщо сервер автентифікує за cookie, чужий сайт читає чат від імені користувача — це **Cross-Site WebSocket Hijacking** (CSWSH, «викрадення WebSocket з чужого сайту»). Заголовок `Origin` браузер ставить сам, і сторінка не може його підробити. Тож сервер має його перевірити.

```python title="ws_app.py (фрагмент)"
ALLOWED_ORIGINS = frozenset({"https://news.example", "http://localhost:8000", "http://127.0.0.1:8000"})


@app.websocket("/ws/rooms/{room}")
async def room_ws(websocket: WebSocket, room: str) -> None:
    # 1. Звідки. Браузер завжди ставить Origin сторінки, і сторінка його не підробить.
    origin = websocket.headers.get("origin")
    if origin not in ALLOWED_ORIGINS:
        logger.warning("відхилено Origin %r", origin)
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)   # до accept → HTTP 403
        return
    await websocket.accept()
```

Демо під'єднується до справжнього uvicorn з трьома різними `Origin`:

```text
--- 1. рукостискання: Upgrade → 101; чужий Origin → 403 ще до WebSocket
   https://news.example                 101 Switching Protocols, Upgrade: websocket
   перше повідомлення від сервера       {'type': 'hello', 'user': 'olena', 'room': 'newsroom'}
   https://evil.example                 HTTP 403
   https://news.example.evil.com        HTTP 403
```

??? question "Подумай: чому в коді `origin not in ALLOWED_ORIGINS`, а не коротше `origin.startswith("https://news.example")`?"
    Подивись на останній рядок виводу: `https://news.example.evil.com` **починається** з `https://news.example`, але це піддомен чужого домену `evil.com`, який атакувальник може купити. `startswith` пропустив би його; точний збіг з множиною — ні.

Правила для `Origin`:

- **Точний збіг з білим списком**, а не `startswith` чи `in`: `https://news.example.evil.com` починається з `https://news.example`. Та сама помилка, що `endswith` для доменів у [кроці 5](../tutorials/05_api_testing/index.md).
- **Без `Origin` — теж відмова** (тест з `None`). Браузер його надсилає завжди; відсутність означає не-браузерний клієнт.
- **`Origin` — захист браузера, а не автентифікація.** Скрипт на `websockets` надішле будь-який `Origin` (у демо так і зроблено). Він захищає користувача від чужої сторінки, а не сервер від атакувальника — від того захищає токен.
- **`close()` до `accept()`** — uvicorn відповідає на рукостискання `403`, з'єднання не відкривається. Браузер HTTP-коду не побачить: для `onclose` це `1006`, як обрив мережі.

## Автентифікація { #auth }

`Origin` каже, **звідки** прийшло з'єднання. Тепер — **хто** це. У HTTP-запиті токен іде в заголовку `Authorization`. Але браузерний `WebSocket` не вміє заголовок `Authorization`. Варіанти:

| Як | Плюси | Мінуси |
|---|---|---|
| cookie сесії | нічого не треба робити на клієнті | потрібна перевірка `Origin` (CSWSH) |
| токен у query (`?token=…`) | просто; приклад у [Які бувають API](../01_http_and_rest/api_styles.md#websocket) | URL пишеться в журнали доступу nginx і uvicorn |
| короткий одноразовий квиток у query | токен у журналі вже нічого не дає | окремий ендпоінт для видачі квитка |
| **перше повідомлення** | токен не в URL і не в журналі | з'єднання відкрито до перевірки — потрібен тайм-аут |

??? question "Подумай: «перше повідомлення» означає, що сервер уже виконав `accept()` і чекає. А якщо клієнт нічого не надішле?"
    Тоді з'єднання висить відкритим без автентифікації й тримає ресурси сервера. Тисяча таких «мовчунів» — і сервер зайнятий порожніми з'єднаннями. Тому чекання першого повідомлення обмежують **тайм-аутом**: `asyncio.wait_for(…, 5)` — п'ять секунд, і з'єднання закривається.

`ws_app.py` бере перше повідомлення з тайм-аутом:

```python title="ws_app.py (фрагмент)"
# 2. Хто. Токен — першим повідомленням, а не в URL: адреси пишуться в журнали доступу.
try:
    first = await asyncio.wait_for(websocket.receive_json(), AUTH_TIMEOUT)
    user = TOKENS[first["token"]]
except (asyncio.TimeoutError, KeyError, TypeError, ValueError):
    await websocket.close(code=CLOSE_UNAUTHORIZED, reason="unauthorized")
    return
# 3. Чи можна в цю кімнату.
if not is_member(room, user):
    await websocket.close(code=CLOSE_FORBIDDEN, reason="not a member")
    return
```

```text
   чужий токен                          закрито: 4401 unauthorized
   bob не в кімнаті                     закрито: 4403 not a member
```

**Коди закриття.** HTTP-статусу в WebSocket після рукостискання вже немає — замість нього кадр Close з числовим кодом і причиною. `1000`–`2999` визначає протокол (`1000` — нормальне, `1008` — порушення правил, `1006` — обрив без кадру Close); `4000`–`4999` — для застосунку ([RFC 6455, §7.4.2](https://www.rfc-editor.org/rfc/rfc6455#section-7.4.2)). Тут `4401` і `4403` повторюють HTTP-коди, щоб клієнт розрізняв «не той токен» і «немає доступу». Клієнт за ними вирішує, чи перепідключатися:

| Код | Що робити клієнту |
|---|---|
| `1000`, `1001` | нічого: закрито навмисно |
| `4000`–`4999` | **не** перепідключатися: застосунок відмовив; показати причину |
| `1006` та інші | перепідключитися з backoff і jitter, обмежити кількість спроб |

??? question "Подумай: мобільний клієнт Тараса при будь-якому закритті перепідключається через секунду. Що станеться з користувачем, якого не пускають у кімнату (`4403`)?"
    Без розрізнення кодів клієнт, якому відмовили, перепідключається безкінечно — і кожна спроба проходить рукостискання, автентифікацію й відмову. Тому `4000`–`4999` — «не повторюй», а `1006` (обрив мережі) — «повтори з паузою». **Backoff** — пауза, що росте з кожною спробою; **jitter** — випадкова частина паузи, щоб тисяча клієнтів не повернулися в ту саму мить. Ті самі механізми — для повторів LLM ([Помилки LLM: тайм-аут і повтори](llm_reliability.md#retry)).

## Права — на кожне повідомлення { #per-message }

Перевірка в момент підключення каже, що користувач **був** учасником. Через годину його можуть вилучити — а вкладка відкрита.

??? question "Подумай: Тараса вилучили з кімнати через HTTP-запит `DELETE`. Його вкладка відкрита. Що він ще може — писати, читати чи обидва?"
    Якщо права перевіряються лише при підключенні — обидва, годинами. Тому потрібні дві окремі речі: перевірка на кожне вхідне повідомлення (щоб не **писав**) і подія «вилучено» (щоб не **читав**).

```python title="ws_app.py (фрагмент)"
async def pump() -> None:
    """Хаб → цей сокет. Подія «вилучено мене» закриває з'єднання, не чекаючи мого повідомлення."""
    async for event in events:
        if event["type"] == "member.removed" and event["user"] == user:
            await websocket.close(code=CLOSE_FORBIDDEN, reason="removed")
            return
        await websocket.send_json(event)

...
while True:
    raw = await websocket.receive_text()
    # 4. Права — на КОЖНЕ повідомлення: з'єднання живе годинами, а членство змінюється.
    if not is_member(room, user):
        await websocket.close(code=CLOSE_FORBIDDEN, reason="not a member")
        return
```

1. **Перевірка на кожне вхідне повідомлення** — вилучений не напише.
2. **Подія «вилучено» від того, хто змінив права** — вилучений перестане **читати** одразу, а не тоді, коли щось напише. HTTP-ендпоінт, що вилучає учасника, публікує подію в той самий хаб:

```python title="ws_app.py (фрагмент)"
@app.delete("/rooms/{room}/members/{user}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(room: str, user: str) -> None:
    """HTTP змінює права — і відкриті WebSocket дізнаються про це одразу, через той самий хаб."""
    if not is_member(room, user):
        raise HTTPException(404, "немає такого учасника")
    app.state.members[room].discard(user)
    await hub.publish(room, {"type": "member.removed", "user": user})
```

Зверни увагу на будову: у кожного з'єднання **дві** паралельні роботи. Цикл `while True` читає те, що пише клієнт. Задача `pump()` (створена через `asyncio.create_task`) читає події з хабу (про хаб — [нижче](#hub)) і пересилає їх клієнту. Тому подія «вилучено» закриває з'єднання, навіть якщо клієнт мовчить.

Якщо права зберігаються в базі, подію публікують **після COMMIT**: інакше з'єднання, отримавши подію, може перечитати базу й побачити старе членство.

### Кожне повідомлення — через модель { #validation }

Повідомлення з WebSocket — такі самі вхідні дані від клієнта, як тіло `POST`. І перевіряються так само — Pydantic-моделлю:

```python title="ws_app.py (фрагмент)"
class ChatIn(BaseModel):
    """Кожне вхідне повідомлення — через Pydantic, як тіло POST."""
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=500)
```

??? question "Подумай: клієнт надіслав `{"text": "привіт", "admin": true}`. Закрити з'єднання чи відповісти помилкою?"
    Відповісти помилкою в той самий сокет. Тест `test_invalid_message_is_an_error_not_a_disconnect` (він проходить — див. [прогін тестів](#tests)) перевіряє саме це:

    ```python title="test_ws.py (фрагмент)"
    olena.send_text('{"text": "привіт", "admin": true}')   # одна помилка: порядок кількох Pydantic може змінити
    assert olena.receive_json() == {"type": "error", "detail": "extra_forbidden"}
    olena.send_text('{"text": ""}')
    assert olena.receive_json() == {"type": "error", "detail": "string_too_short"}
    ```

Невалідне повідомлення — відповідь `{"type": "error", …}` у той самий сокет, а не розрив з'єднання: одна помилка клієнта не повинна виганяти його з чату. Розмір кадру обмежує й сервер: uvicorn приймає повідомлення до `--ws-max-size` байтів, за замовчуванням 16 МіБ — для чату це забагато, і `max_length` у моделі спрацьовує вже після того, як 16 МіБ прочитано в пам'ять.

## Розсилка: хаб { #hub }

Олена написала — повідомлення має дійти до всіх у кімнаті. Маршрут не повинен знати, як повідомлення доходять до інших з'єднань. Між ними — **хаб** (англ. hub — вузол, куди сходяться дороги) з двома операціями: `publish` — «оголосити подію в кімнаті» і `subscribe` — «слухати кімнату».

Аналогія — радіостанція: ведучий говорить у мікрофон (`publish`), а кожен слухач має свій приймач (`subscribe`). Ведучий не ходить по квартирах.

```python title="ws_app.py (фрагмент)"
class Hub(Protocol):
    async def publish(self, room: str, event: dict[str, Any]) -> None: ...

    def subscribe(self, room: str) -> contextlib.AbstractAsyncContextManager[AsyncIterator[dict[str, Any]]]: ...


class MemoryHub:
    """Черга на кожне з'єднання — у пам'яті ОДНОГО процесу. Другий воркер про ці черги не знає."""

    async def publish(self, room: str, event: dict[str, Any]) -> None:
        for queue in list(self.rooms[room]):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:                     # повільний клієнт не зупиняє розсилку решті
                logger.warning("кімната %s: черга клієнта повна, подію пропущено", room)
```

`Hub` — це `Protocol`: опис «що вміє хаб», без реалізації. `MemoryHub` — одна реалізація (у пам'яті), `RedisHub` — друга ([нижче](#workers)). Маршрут працює з будь-якою.

??? question "Подумай: у кімнаті два клієнти. Черга першого заповнена до краю (100 подій) — він на повільному мобільному інтернеті. Що станеться з новою подією для другого?"
    Дійде. `put_nowait` у повну чергу кидає `QueueFull`, `publish` ловить його для **цього** клієнта, пише попередження в журнал і йде до наступної черги. Тест `test_full_queue_of_one_client_does_not_stop_broadcast` заповнює одну чергу і перевіряє розміри після `publish`: `[1, 100]` — швидкий клієнт отримав подію, повний лишився повним.

Покроково, ті самі дані, що в тесті:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph P1["1. publish у кімнату r"]
        direction LR
        a1["черги кімнати r:<br>slow (100), fast (0)"]
    end
    subgraph P2["2. черга slow"]
        direction LR
        b1{"put_nowait:<br>черга повна?"} -- так --> b2["QueueFull → журнал,<br>подію пропущено"]
    end
    subgraph P3["3. черга fast"]
        direction LR
        c1{"put_nowait:<br>черга повна?"} -- ні --> c2["подія в черзі"]
    end
    subgraph P4["4. результат"]
        direction LR
        d1["розміри черг<br>[1, 100]"]
    end
    P1 --> P2 --> P3 --> P4

    class a1 step
    class b1,c1 decision
    class b2 warning
    class c2,d1 success
```

Чим це краще за `ConnectionManager` зі списком сокетів:

- **Розсилка не пише в сокети сама.** Кожне з'єднання має свою чергу й свою задачу `pump()`, що з неї читає. Зниклий клієнт не кидає виняток у розсилку іншим — проблема наївного `broadcast` з [Які бувають API](../01_http_and_rest/api_styles.md#websocket) зникає за побудовою.
- **Повільний клієнт не гальмує інших.** Черга обмежена (`maxsize=100`); повна — подію для цього клієнта пропущено, решта отримують (тест `test_full_queue_of_one_client_does_not_stop_broadcast`). Альтернатива — закрити такого клієнта: хай перепідключиться й дочитає історію з бази.
- **Відписка гарантована.** `subscribe` — менеджер контексту (`async with`): черга зникає з кімнати в `finally`, хоч би як закінчилось з'єднання.

## Кілька воркерів: Redis Pub/Sub { #workers }

У продакшні uvicorn запускають з кількома **воркерами**: `uvicorn --workers 2` — два процеси, у кожного своя пам'ять і свій `MemoryHub`. Демо піднімає два сервери uvicorn на різних портах в одному процесі (спільний словник учасників грає роль бази), Олена — на воркері A, Тарас — на B.

??? question "Подумай: Олена на воркері A пише «привіт». Тарас на воркері B. Хаб — `MemoryHub`, у кожного воркера свій. Почує Тарас? А якщо після цього `DELETE taras` прийде на воркер A?"
    ```text
    --- 2. два воркери, MemoryHub у кожного свій
       olena (A) отримала                   {'type': 'message', 'user': 'olena', 'text': 'привіт з воркера A'}
       taras (B) отримав                    нічого за 1.5 с
       DELETE taras на воркері A            204
       з'єднання taras на воркері B         нічого за 1.5 с
       taras пише після вилучення           закрито: 4403 not a member
    ```

    Не почує: подія лягла в черги воркера A, а черга Тараса — у пам'яті воркера B. Подія «вилучено» теж не дійшла. Зате спрацювала перевірка на кожне повідомлення: права в спільній «базі», тож написати Тарас уже не зміг.

Потрібне місце, яке бачать **усі** процеси. Це Redis з механізмом **Pub/Sub** (publish/subscribe — «публікуй/підписуйся»): процес надсилає повідомлення в **канал** (`PUBLISH chat:newsroom …`), і Redis пересилає його всім, хто на цей канал підписаний, — у будь-якому процесі.

```python title="ws_app.py (фрагмент)"
class RedisHub:
    """Redis Pub/Sub: PUBLISH chat:<room> бачать підписники в усіх процесах. Лише JSON — об'єкти Python не пройдуть."""

    async def publish(self, room: str, event: dict[str, Any]) -> None:
        await self.redis.publish(f"chat:{room}", json.dumps(event, ensure_ascii=False))

    @contextlib.asynccontextmanager
    async def subscribe(self, room: str) -> AsyncIterator[AsyncIterator[dict[str, Any]]]:
        pubsub = self.redis.pubsub()
        await pubsub.subscribe(f"chat:{room}")
        ...
```

Той самий сценарій з `RedisHub`:

```text
--- 3. два воркери, RedisHub (справжній Redis redis://127.0.0.1:16399/0)
   olena (A) отримала                   {'type': 'message', 'user': 'olena', 'text': 'привіт з воркера A'}
   taras (B) отримав                    {'type': 'message', 'user': 'olena', 'text': 'привіт з воркера A'}
   DELETE taras на воркері A            204
   з'єднання taras на воркері B         закрито: 4403 removed
   taras пише після вилучення           ConnectionClosedError
```

(Цей блок — запуск з `REDIS_URL` і Redis 7 у контейнері; без `REDIS_URL` демо бере fakeredis, і результат той самий.)

- **`MemoryHub`**: Тарас не почув Олену, і подія «вилучено» до нього не дійшла. Зате спрацювала перевірка на кожне повідомлення: права в спільній «базі», тож написати Тарас уже не зміг. Перевірка прав і доставка подій — **різні** механізми, і потрібні обидва.
- **`RedisHub`**: `PUBLISH chat:newsroom` бачать підписники в усіх процесах — повідомлення дійшло, з'єднання Тараса закрито одразу після `DELETE` на іншому воркері.

Маршрут при цьому не змінився ні на рядок: змінилась лише реалізація `Hub`, яку передали в `create_app`. Саме для цього хаб — за інтерфейсом.

Що варто знати про Pub/Sub:

| Властивість | Наслідок |
|---|---|
| «вистрілив і забув»: повідомлення отримують лише ті, хто підписаний **зараз** | клієнт, що перепідключався, пропустив повідомлення → історія — з бази за `id` останнього отриманого |
| порядок — у межах одного каналу | канал на кімнату, а не один на всіх |
| у каналі — лише байти | події — JSON; жодних об'єктів ORM (тест на `MemoryHub` цього не перевірить — запускай тести й з Redis) |
| підписка — окреме з'єднання з Redis на кожен `pubsub()` | тисяча WebSocket — тисяча підписок; для великої кількості — одна підписка на процес і розподіл по чергах усередині |

Потрібна гарантована доставка й «дочитати пропущене» — Redis Streams (`XADD`/`XREAD` з id) замість Pub/Sub.

## Тести WebSocket { #tests }

`TestClient.websocket_connect` проходить увесь стек FastAPI/Starlette без сервера й мережі — ти вже бачив його в [ехо-прикладі](#solution). Тести чату:

```python title="test_ws.py (фрагмент)"
@pytest.mark.parametrize("origin", ["https://evil.example", "https://news.example.evil.com", None])
def test_foreign_origin_is_rejected_before_accept(client: TestClient, origin: str | None) -> None:
    headers = {"origin": origin} if origin else {}
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect("/ws/rooms/newsroom", headers=headers):
            pass
    assert error.value.code == 1008


def test_removed_member_is_disconnected_at_once(client: TestClient) -> None:
    olena, taras = join(client, "t-olena"), join(client, "t-taras")
    olena.receive_json()
    taras.receive_json()
    assert client.delete("/rooms/newsroom/members/taras").status_code == 204
    with pytest.raises(WebSocketDisconnect) as error:
        taras.receive_json()
    assert error.value.code == CLOSE_FORBIDDEN
    assert olena.receive_json() == {"type": "member.removed", "user": "taras"}     # решта дізнається, хто пішов
```

```text
test_ws.py::test_foreign_origin_is_rejected_before_accept[https://evil.example] PASSED [ 11%]
test_ws.py::test_foreign_origin_is_rejected_before_accept[https://news.example.evil.com] PASSED [ 22%]
test_ws.py::test_foreign_origin_is_rejected_before_accept[None] PASSED   [ 33%]
test_ws.py::test_bad_token_closes_with_4401 PASSED                       [ 44%]
test_ws.py::test_non_member_closes_with_4403 PASSED                      [ 55%]
test_ws.py::test_message_reaches_every_member PASSED                     [ 66%]
test_ws.py::test_invalid_message_is_an_error_not_a_disconnect PASSED     [ 77%]
test_ws.py::test_removed_member_is_disconnected_at_once PASSED           [ 88%]
test_ws.py::test_full_queue_of_one_client_does_not_stop_broadcast PASSED [100%]
============================== 9 passed in 0.42s ===============================
```

??? question "Подумай: тест відмови за `Origin` чекає код `1008`, а демо з uvicorn показало `HTTP 403`. Хто з них правий?"
    Обидва. Сервер викликав `close(1008)` **до** `accept()`. `TestClient` передає це тесту як `WebSocketDisconnect` з кодом із `close()` — `1008`. Справжній uvicorn на ту саму відмову відповідає на рукостискання HTTP `403`, як у демо. А браузер побачить у `onclose` лише `1006`.

- **Кілька клієнтів в одному тесті** — два `websocket_connect` з одним `TestClient`.
- **Відмова до `accept`** у `TestClient` — `WebSocketDisconnect` з кодом із `close()` (`1008`); справжній uvicorn на ту саму відмову відповідає HTTP `403`, як у демо.
- **Чого `TestClient` не перевіряє:** кілька процесів, проксі, справжню мережу. Для цього — `ws_demo.py` з двома серверами uvicorn, а з Redis — `REDIS_URL`.
- **`receive_json()` без відповіді чекає вічно.** Перевірити «нічого не прийшло» в `TestClient` важко; у демо з `websockets` — `asyncio.wait_for(ws.recv(), timeout)`.

## У News Hub { #news-hub }

WebSocket у News Hub немає, і це свідоме рішення: новини з'являються раз на збір, а клієнту досить запитати стрічку ([Які бувають API: У News Hub](../01_http_and_rest/api_styles.md#news-hub)). Якби з'явилась «жива» стрічка, News Hub узяв би **SSE** — дані йдуть лише від сервера. Що з цієї сторінки знадобилося б і там:

| Ідея | У News Hub уже є | Для «живої» стрічки |
|---|---|---|
| подія після COMMIT | інвалідація кешу `news:version` після COMMIT ([крок 4](../tutorials/04_middleware_redis/index.md)) | `PUBLISH news` після збору |
| Redis між процесами | rate limit і breaker у Redis — спільні для воркерів | Pub/Sub для подій |
| сповіщення лише про нове | `RETURNING` вставлених рядків для розсилки в Telegram ([крок 9](../tutorials/09_telegram_bot/subscriptions_notify.md#when)) | ті самі рядки — подія в стрічку |
| перевірка `Origin` | CORS для браузерних запитів ([Помилка CORS у FastAPI: що це і як виправити](../06_middleware_cache_jobs/cors.md)) | `Origin` при підключенні |

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| автентифікація cookie без перевірки `Origin` | чужий сайт читає чат від імені користувача | білий список `Origin`, точний збіг |
| `origin.startswith(ALLOWED)` | `news.example.evil.com` проходить | точний збіг з множиною |
| права лише в момент підключення | вилучений читає й пише годинами | перевірка на кожне повідомлення + подія «вилучено» |
| токен у query з довгим терміном | токен у журналах доступу | перше повідомлення або короткий квиток |
| чекати першого повідомлення без тайм-ауту | відкриті неавтентифіковані з'єднання тримають ресурси | `asyncio.wait_for(…, 5)` |
| розсилка пише в усі сокети в одному циклі | зниклий чи повільний клієнт зупиняє розсилку | черга на з'єднання, обмежений розмір |
| `MemoryHub` з `--workers 2` | клієнти різних процесів не чують одне одного | Redis Pub/Sub |
| подія про зміну прав до COMMIT | з'єднання бачить старі права в базі | публікувати після COMMIT |
| об'єкт ORM у події | працює з пам'яттю, ламається з Redis | лише JSON-сумісні значення |
| клієнт перепідключається на `4403` | безкінечні спроби | `4000`–`4999` — не перепідключатися |
| невалідне повідомлення → `close()` | одна помилка виганяє з чату | `{"type": "error"}` у той самий сокет |

## Налагодження { #debugging }

- **DevTools → Network → WS → Messages** — кадри в обидва боки й код закриття.
- **`403` на рукостисканні?** Дивись журнал сервера: `відхилено Origin '…'`. Локально сторінка з `http://localhost:5173` — це інший `Origin`, ніж `http://localhost:8000`.
- **`1006` у браузері** — з'єднання не відкрилось або обірвалось без кадру Close: відмова в рукостисканні, проксі без `Upgrade`, тайм-аут простою на проксі.
- **`404` на `/ws/...`** — звичайний `GET` (адреса в браузері, `curl` без `Upgrade`) маршрут WebSocket не бачить, як в [ехо-прикладі](#solution). Підключайся клієнтом WebSocket.
- **За nginx** — `proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade";` ([Які бувають API: налагодження](../01_http_and_rest/api_styles.md#debugging)) і `proxy_read_timeout` більший за інтервал ping (у uvicorn `--ws-ping-interval` за замовчуванням 20 с).
- **Повідомлення не доходять на інший воркер?** `redis-cli PUBSUB CHANNELS 'chat:*'` і `PUBSUB NUMSUB chat:newsroom` — скільки підписників бачить Redis; `redis-cli SUBSCRIBE chat:newsroom` — що публікується.

## Безпека { #security }

- **Порядок перевірок:** звідки (`Origin`) → хто (токен) → чи можна сюди (кімната) → чи ще можна (кожне повідомлення, подія вилучення) → що бачить інший клієнт (екранування на стороні браузера: `<b>` у тексті — текст, а не тег).
- **Обмеження ресурсів:** розмір повідомлення (`--ws-max-size`, `max_length`), кількість з'єднань на користувача, тайм-аут автентифікації, закриття неактивних.
- **Rate limit на повідомлення** — WebSocket обходить HTTP-middleware rate limit: після рукостискання запитів більше немає, лише кадри.
- **`wss://`** у продакшні: токен у першому повідомленні так само видно в мережі, як і в URL, якщо з'єднання без TLS.

## Перевір себе { #questions }

1. Чому WebSocket з автентифікацією через cookie вразливий до чужого сайту і як це закриває перевірка `Origin`?
2. Чому `Origin` не замінює токен?
3. Що отримає клієнт, якщо сервер викликав `close()` до `accept()`: справжній uvicorn, `TestClient`, браузер?
4. Навіщо перевіряти права на кожне повідомлення, якщо їх перевірено при підключенні? І чому одного цього мало?
5. Чим погана розсилка, що в одному циклі пише в усі сокети, і що змінює черга на з'єднання?
6. Що побачать клієнти на двох воркерах з `MemoryHub` і з `RedisHub`?
7. Чому клієнт не повинен перепідключатися після коду `4403`, а після `1006` — повинен?
8. Що Pub/Sub не гарантує і як клієнт дочитує пропущене?

??? success "Відповіді"

    1. Браузер надсилає cookie на наш сайт з будь-якої сторінки, а CORS на WebSocket не діє — чужа сторінка відкриє з'єднання від імені користувача. `Origin` ставить браузер, сторінка його не підробить; сервер пускає лише свої адреси.
    2. Не-браузерний клієнт надсилає будь-який `Origin`. Це захист користувача від чужої сторінки, а не сервера від атакувальника.
    3. uvicorn — HTTP `403` на рукостискання; `TestClient` — `WebSocketDisconnect` з кодом із `close()` (`1008`); браузер — `onclose` з `1006`.
    4. З'єднання живе годинами, права змінюються. Але перевірка на повідомлення не зупиняє **читання** — для цього потрібна подія «вилучено», що закриває з'єднання.
    5. Зниклий клієнт кидає виняток і зупиняє розсилку решті, повільний — гальмує всіх. З чергою розсилка лише кладе подію в черги, а пише кожне з'єднання саме; повна черга — пропуск лише для цього клієнта.
    6. `MemoryHub` — лише клієнти свого процесу; подія «вилучено» не доходить на інший воркер. `RedisHub` — усі клієнти кімнати в усіх процесах.
    7. `4000`–`4999` — відмова застосунку: повтор дасть ту саму відмову. `1006` — обрив, мережа могла відновитись; повтор з backoff і jitter.
    8. Доставку тим, хто не підписаний у момент `PUBLISH`. Клієнт після перепідключення просить історію з бази після `id` останнього отриманого повідомлення (або Redis Streams).

## Що далі { #next }

[LLM API на Python: запит, промпт і відповідь у JSON](llm_api.md) — наступна зовнішня система: твій застосунок сам викликає мовну модель і перевіряє, що вона відповіла. Як запустити кілька воркерів і Redis поруч — [Частина X. Docker, Compose і CI/CD](../10_docker_and_ci/README.md).

**Джерела:** FastAPI — [WebSockets](https://fastapi.tiangolo.com/advanced/websockets/), [Testing WebSockets](https://fastapi.tiangolo.com/advanced/testing-websockets/); [Starlette — WebSockets](https://starlette.dev/websockets/); [uvicorn — Settings](https://uvicorn.dev/settings/); [websockets — asyncio client](https://websockets.readthedocs.io/en/stable/reference/asyncio/client.html); [RFC 6455 — The WebSocket Protocol](https://www.rfc-editor.org/rfc/rfc6455) (§10.2 Origin, §7.4 коди закриття); [OWASP WebSocket Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/WebSocket_Security_Cheat_Sheet.html); Redis — [Pub/Sub](https://redis.io/docs/latest/develop/interact/pubsub/), [Streams](https://redis.io/docs/latest/develop/data-types/streams/).
