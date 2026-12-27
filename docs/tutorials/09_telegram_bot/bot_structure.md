---
title: "Структура бота на aiogram 3: router і middleware"
description: "Як побудувати бота на aiogram 3: Bot, Dispatcher, Router, фільтри, middleware для ліміту, порядок обробників, FSM і чому бот ходить в API, а не в базу."
---

# Структура бота на aiogram 3: router і middleware

**Коротко.** У aiogram 3 `Bot` надсилає повідомлення, `Dispatcher` приймає події, а `Router` зберігає функції-обробники з фільтрами. Спрацьовує перший обробник, чий фільтр підійшов, тому діалоги став вище за загальний текст. Спільні перевірки, як-от ліміт запитів, винеси в middleware.

> Крок 9 · розділ 1 з 5. Код: [`news_hub/bot/factory.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/factory.py), [`client.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/client.py), [`handlers.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/handlers.py), [`parsing.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/parsing.py), [`middlewares.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/middlewares.py), [`tests/telegram_twin.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/tests/telegram_twin.py).
> Приклади: [`examples/telegram_bot/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/telegram_bot) — `plain_bot.py`, `parsing_demo.py`, `bot_demo.py`.
> Теорія: [Частина IX. Інтеграції](../../09_integrations/README.md), [Що таке Dependency Injection: Depends у FastAPI](../../03_fastapi_core/dependencies.md).

> **Що ти винесеш з цього розділу.** Ти напишеш найпростішого бота на голому Python і побачиш, де він ламається. Потім розбереш, з чого складається бот на aiogram 3: `Bot`, `Dispatcher`, `Router`, middleware. Головне — ти зрозумієш, чому бот News Hub не відкриває базу, а ходить у наш власний API, як будь-який інший клієнт. І ти перевіриш усе це без мережі й без справжнього токена — проти «двійника» Telegram.

## Задача { #task }

Мама Дмитра, Олена, хоче бачити новини в Telegram, де вона й так проводить день, — а не в Swagger. Дмитро хоче дати їй бота, який:

- показує свіжі новини, дайджест, пошук, підписки — кнопками й командами;
- бере дані з тієї самої бази, що й API, **і за тими самими правилами**: ті самі ліміти, ті самі права адміна, ті самі помилки;
- збирається однією фабрикою для трьох випадків: webhook у FastAPI, polling з консолі й тести;
- тестується без мережі й без справжнього токена.

## Як Telegram говорить з ботом { #bot-api }

Бот — це звичайна програма. Вона отримує від Telegram **update** — JSON з тим, що зробила людина (написала повідомлення чи натиснула кнопку), — і відповідає викликами HTTP API Telegram: `https://api.telegram.org/bot<TOKEN>/sendMessage`. Відповідь Bot API завжди одного формату — як помилки HTTP API з [Частини I](../../01_http_and_rest/README.md): чи вдалося, і що саме.

```json
{"ok": true, "result": {...}}
{"ok": false, "error_code": 403, "description": "Forbidden: bot was blocked by the user"}
```

Update з командою виглядає так (саме такий будує двійник у `make_update`):

```json
{"update_id": 9, "message": {"message_id": 9, "date": 1794431595, "text": "/news 1",
  "chat": {"id": 2002, "type": "private", "first_name": "Tom & Jerry"},
  "from": {"id": 2002, "is_bot": false, "first_name": "Tom & Jerry", "username": "olena"},
  "entities": [{"type": "bot_command", "offset": 0, "length": 5}]}}
```

Як update потрапляє до бота — Telegram сам його надсилає (webhook) чи бот питає «є нові?» (polling) — у [розділі 5](polling_webhook.md). Тут нам досить знати: update **якось** приходить, і бот має на нього відповісти.

## «Telegram» без Telegram: двійник Bot API { #twin }

Тестам не можна ходити в мережу (правило проєкту з кроку 5), а справжнього токена в CI немає. Тому всі тести бота й усі приклади цього кроку працюють проти **двійника**: `tests/telegram_twin.py`. Це aiohttp-сервер, як локальні сервери кроку 5: він відповідає у форматі Bot API і записує кожен виклик.

??? question "Подумай: бот надсилає повідомлення на `https://api.telegram.org/...`. Як змусити його ходити на наш локальний сервер, не змінюючи коду бота?"
    Зробити адресу сервера **параметром**. aiogram уміє ходити на інший сервер Bot API — так працює й офіційний локальний Bot API server. Фабрика бота приймає цю адресу, а бере її зі змінної `TELEGRAM_API_URL`:

    ```python title="news_hub/bot/factory.py"
    def create_bot(token: str, api_url: str | None = None) -> Bot:
        session = AiohttpSession(api=TelegramAPIServer.from_base(api_url)) if api_url else None
        return Bot(token=token, session=session, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    ```

    Без `api_url` — `session=None`, і aiogram ходить на api.telegram.org. Код бота той самий; міняється лише адреса.

`parse_mode=HTML` — для всіх повідомлень бота: про це [розділ 2](html_replies.md).

Двійник — **не** Telegram. Він відтворює лише задокументовані правила, потрібні тестам:

- неправильний токен → `401 Unauthorized`;
- чат у `twin.blocked` → `403 Forbidden: bot was blocked by the user`;
- `twin.retry_after = N` → наступні N `sendMessage` отримають `429` з `parameters.retry_after`;
- `parse_mode=HTML`: лише дозволені теги, а `<`, `>`, `&` поза тегом — `400 Bad Request: can't parse entities: …`;
- текст понад 4096 символів → `400 Bad Request: message is too long`;
- `getUpdates`, коли webhook увімкнено → `409 Conflict: can't use getUpdates method while webhook is active`;
- `setWebhook` запам'ятовує `url`, `secret_token` і `allowed_updates`; потім двійник надсилає update туди з заголовком `X-Telegram-Bot-Api-Secret-Token`;
- кнопки: кожне повідомлення зберігається разом з клавіатурою; `editMessageText` з тим самим текстом і кнопками → `400 message is not modified`; `answerCallbackQuery` записується.

Плюс «службові» маршрути, яких у Telegram немає: `POST /_twin/say` — «користувач пише боту», `GET /_twin/sent?chat_id=…` — що бот надіслав, `POST /_twin/press` — «користувач натиснув кнопку».

```text
$ python -m tests.telegram_twin --port 8081
Двійник Telegram Bot API: http://127.0.0.1:8081  (TELEGRAM_API_URL=http://127.0.0.1:8081, BOT_TOKEN=123456:TEST-TOKEN)
$ curl -s localhost:8081/botWRONG/getMe
{"ok": false, "error_code": 401, "description": "Unauthorized"}
```

## Спершу — простий Python { #plain-python }

Перш ніж брати бібліотеку, напишемо бота на стандартній бібліотеці: `urllib` і цикл. Так видно, що бібліотека робить за нас. Повний файл — [`examples/telegram_bot/plain_bot.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/plain_bot.py); він сам запускає двійник на порту 18091.

```python title="examples/telegram_bot/plain_bot.py (фрагмент)"
def call(method: str, **params: object) -> dict:
    """Один виклик Bot API: POST з параметрами форми → JSON {"ok": ..., "result" | "description": ...}."""
    data = urllib.parse.urlencode({key: str(value) for key, value in params.items()}).encode()
    request = urllib.request.Request(f"{API}/{method}", data=data)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:                 # 4xx: Telegram теж відповідає JSON
        return json.load(error)


def handle(update: dict) -> None:
    """Уся «логіка» бота: if/elif на тексті."""
    message = update["message"]
    chat_id, text, name = message["chat"]["id"], message.get("text", ""), message["from"]["first_name"]
    if text == "/start":
        reply = f"Привіт, <b>{name}</b>!"
    elif text.startswith("/news"):
        reply = "Новин поки немає."                      # звідки брати новини? свій SQL? запит до API?
    else:
        reply = "Не знаю такої команди"
    result = call("sendMessage", chat_id=chat_id, text=reply, parse_mode="HTML")
    ...

offset = 0
for _ in range(2):                                      # справжній бот крутить цей цикл вічно
    updates = call("getUpdates", offset=offset, timeout=0)["result"]
    for update in updates:
        handle(update)
        offset = update["update_id"] + 1                # «ці я вже бачив»
```

Олена (1001) пише `/start` і `/news 3`, а користувач з іменем `Tom & Jerry` (2002) — `/start` і `привіт`. Вивід:

```text
$ python ../../examples/telegram_bot/plain_bot.py
getMe → news_hub_bot
цикл polling:
  '/start'     від 'Олена'         → ok=True 
  '/news 3'    від 'Олена'         → ok=True 
  '/start'     від 'Tom & Jerry'   → ok=False Bad Request: can't parse entities: unsupported entity at byte offset 15
  'привіт'     від 'Tom & Jerry'   → ok=True 
що отримала 2002: ['Не знаю такої команди']
```

Працює! Тридцять рядків — і бот відповідає. Але подивись уважно на третій рядок.

??? question "Подумай: що болить у цьому боті? Назви хоча б чотири речі, які доведеться дописати, щоб випустити його до людей."
    1. **Ім'я `Tom & Jerry` зламало привітання.** Telegram відхилив повідомлення, і людина не отримала нічого. Цьому присвячено [розділ 2](html_replies.md).
    2. **Звідки брати новини?** Якщо писати SQL прямо в `handle`, у нас з'являться дві копії логіки: одна в API, друга в боті. Ліміти, права адміна, кеш доведеться повторити.
    3. **`if/elif` росте з кожною командою.** Десять команд, кнопки, діалоги «напиши слово» — і `handle` стає стіною умов. Немає місця, куди покласти спільне: ліміт повідомлень, перевірку адміна, «дістань дані».
    4. **Немає стану розмови.** Бот питає «яке слово?», людина відповідає «бюджет». Як бот дізнається, що «бюджет» — це відповідь на його питання, а не нова команда?
    5. **Немає тестів.** Щоб перевірити відповідь, треба запускати двійник і дивитися очима.

## Проблема { #problem }

Простий бот показав п'ять болячок: чужий текст ламає HTML; дані треба брати так, щоб не дублювати логіку API; ланцюжок `if/elif` не має місця для спільних перевірок; немає стану розмови; немає зручних тестів.

Бібліотека aiogram 3 закриває третю, четверту й п'яту: маршрутизація, middleware, стани (FSM) і подача update напряму в тестах. HTML — справа нашого коду ([розділ 2](html_replies.md)). А друга болячка — найважливіша архітектурна: про неї зміна 2.

## Ідея: диспетчерська таксі { #idea }

Уяви диспетчерську таксі. Дзвінок (update) приходить на пульт. **Диспетчер** (`Dispatcher`) не їде сам — він дивиться, що за замовлення, і передає його тому водієві, чиє правило підходить: «аеропорт — водій мінівена, вокзал — водій седана, решта — хто вільний». Список таких правил — **маршрутна книга** (`Router`). На вході в диспетчерську стоїть **охоронець** (outer-middleware): «ти сьогодні дзвонив уже двадцять разів — зачекай». А перед тим, як водій рушить, **механік** (inner-middleware) видає йому ключі від машини і путівку (дані, потрібні для поїздки).

І найважливіше: водій не має свого бензину. Він заправляється на **спільній заправці** компанії — нашому API. Так у всіх машин однаковий бензин, однакові ціни й однаковий облік.

| Диспетчерська | Бот News Hub |
|---|---|
| дзвінок | update від Telegram |
| телефонна лінія | `Bot`: HTTP-клієнт Telegram (`send_message`, `edit_message_text`) |
| диспетчер | `Dispatcher`: приймає update і веде його крізь middleware до потрібного handler |
| маршрутна книга | `Router`: handlers з фільтрами |
| охоронець на вході | `RateLimitMiddleware` (outer): 20 повідомлень за 60 с |
| механік з ключами | `InjectMiddleware` (inner): дає handler-у `api` — клієнта нашого API від імені цієї людини |
| спільна заправка | наш HTTP API: `NewsHubClient` / `UserApi` |

## Зміна 1: `Bot`, `Dispatcher`, `Router` { #parts }

Бот з aiogram 3 складається з трьох частин, і в кожної є аналог у FastAPI:

- **`Bot`** — HTTP-клієнт Bot API: `send_message`, `edit_message_text`, `set_webhook`, `set_my_commands`. Аналог — клієнт `httpx`, тільки для Telegram.
- **`Dispatcher`** — отримує update і веде його крізь middleware до потрібного handler. Аналог — застосунок `app` з middleware.
- **`Router`** — набір handlers з фільтрами (`F.text`, `StateFilter(...)`, наш `Act("news")`). Аналог — `APIRouter` з маршрутами.

Фабрика диспетчера отримує **всі** залежності параметрами — клієнт API, Redis, адмінів, адресу Mini App:

```python title="news_hub/bot/factory.py"
BOT_RATE_LIMIT, BOT_RATE_WINDOW = 20, 60           # повідомлень і натискань від одного користувача за хвилину
FSM_TTL = 3600                                     # недописана форма (чекаємо слово) живе годину


def create_dispatcher(client: NewsHubClient, redis: Redis, admin_ids: frozenset[int] = frozenset(),
                      webapp_url: str | None = None) -> Dispatcher:
    dp = Dispatcher(storage=RedisStorage(redis, state_ttl=FSM_TTL, data_ttl=FSM_TTL))
    limiter = RateLimitMiddleware(redis, BOT_RATE_LIMIT, BOT_RATE_WINDOW)
    inject = InjectMiddleware(client, admin_ids, webapp_url)
    for observer in (dp.message, dp.callback_query):
        observer.outer_middleware(limiter)
        observer.middleware(inject)
    dp.include_router(handlers.build_router())
    return dp
```

Прочитаймо по рядках:

- `Dispatcher(storage=RedisStorage(...))` — де зберігати стан розмови («бот чекає слово для підписки»). У Redis стан переживає перезапуск бота і однаковий для всіх процесів; живе годину (`FSM_TTL`).
- `observer.outer_middleware(limiter)` і `observer.middleware(inject)` — для двох видів update: повідомлень (`dp.message`) і натискань кнопок (`dp.callback_query`).
- `dp.include_router(handlers.build_router())` — маршрутна книга, щоразу нова (чому — у зміні 4).

??? question "Подумай: навіщо передавати `client` і `redis` параметрами, а не взяти їх із глобальних змінних модуля?"
    Бо ту саму фабрику викликають три різні місця, і кожне має свої залежності:

    - `start_bot` у `lifespan` FastAPI (webhook): клієнт API ходить у **той самий процес** через `httpx.ASGITransport(app)`, Redis — `app.state.redis`;
    - `python -m news_hub.bot` (polling): клієнт ходить справжнім HTTP на `API_URL`, Redis — `make_redis()`;
    - тести (`BotHarness` у `tests/integration/conftest.py`): клієнт — `ASGITransport` над тестовою базою, Redis — `fakeredis`.

    З глобальними змінними тест не зміг би підставити своє, а webhook і polling ділили б одне й те саме. Це той самий принцип, що й `Depends` у FastAPI: **функція оголошує, що їй треба, а хтось ззовні це дає**.

## Зміна 2: бот — клієнт нашого API { #client }

Це головне рішення кроку. У простому боті ми спіткнулися на питанні «звідки брати новини?». Є два шляхи:

1. Бот сам відкриває базу: `NewsRepository(session).latest(5)`.
2. Бот питає наш API: `GET /api/events?limit=5`.

??? question "Подумай: перший шлях коротший і швидший — без HTTP. Що ми втратимо, якщо бот ходитиме в базу напряму?"
    Усе, що API робить **навколо** бази:

    - **ліміти** (`rate_limit` з кроку 4): `/scrape` у боті можна було б натискати скільки завгодно;
    - **права** (`AdminDep` з кроку 8): перевірку «хто адмін» довелося б писати вдруге;
    - **кеш** (крок 4) і його інвалідацію;
    - **однакові помилки**: `404`, `409`, `503 LLM не налаштовано` — бот мав би свої тексти для тих самих ситуацій;
    - **один контракт**: поле новини перейменували в API — Swagger, Postman і Mini App побачили б зміну, а бот тихо зламався б.

    Кожне правило існувало б у двох копіях, і рано чи пізно копії розійшлися б. Тому бот News Hub — **клієнт** API, як Swagger чи Postman.

Клієнт — `NewsHubClient`: один `httpx.AsyncClient` на процес бота. А «від чийого імені» йде запит, вирішує `UserApi`:

```python title="news_hub/bot/client.py (фрагмент)"
class NewsHubClient:
    """Один httpx.AsyncClient на процес бота; `for_user` — «сесія» від імені конкретної людини."""

    def __init__(self, base_url: str = DEFAULT_API_URL, signer: TokenSigner | None = None,
                 transport: httpx.AsyncBaseTransport | None = None, timeout: float = 30.0) -> None:
        self._http = httpx.AsyncClient(base_url=base_url, transport=transport, timeout=timeout)
        self._signer = signer

    def for_user(self, user_id: int, admin: bool = False) -> "UserApi":
        return UserApi(self, user_id, admin)

    def _headers(self, access: Access, user_id: int) -> dict[str, str]:
        if access == "public":
            return {}
        if self._signer is None:
            raise ApiError(503, "бот не може підписати запит: на сервері не задано JWT_SECRET і ADMIN_PASSWORD_HASH")
        role: Role = "admin" if access == "admin" else "bot"
        subject = f"tg{user_id}" if access == "admin" else "bot"
        return {"Authorization": f"Bearer {self._signer.token(subject, role)}", BOT_USER_HEADER: str(user_id)}
```

Розберемо три слова: `access`, `TokenSigner`, `X-Bot-User`.

**`access` — які двері відчиняємо.** Кожен метод `UserApi` знає, чи він публічний, службовий чи адмінський:

```python title="news_hub/bot/client.py (фрагмент UserApi)"
    async def news(self, offset: int, limit: int, topic: str = "", group: str = "") -> list[NewsCard]:
        ...
        return [NewsCard.model_validate(item) for item in await self._call("GET", "/api/events", params=params)]

    async def subscribe(self, chat_id: int, keyword: str) -> SubscribeOut:
        data = await self._call("POST", f"/api/subscriptions/{chat_id}", "bot", json={"keyword": keyword})
        return SubscribeOut.model_validate(data)

    async def scrape(self, source: Literal["live", "snapshot"] = "live") -> ScrapeOut:
        return ScrapeOut.model_validate(await self._call("POST", "/api/scrape", "admin", json={"source": source}))
```

- читати новини може будь-хто (`"public"`) — без токена;
- підписки чату — лише бот (`"bot"`): ці ендпоінти в API позначені `dependencies=[BotDep]`;
- збір — лише адмін (`"admin"`), і `UserApi._call` відмовить ще до запиту, якщо людина не в `BOT_ADMIN_IDS`: `ApiError(403, "ця дія — лише для адміністратора")`.

**`TokenSigner` — бот підписує токени сам.** Пароля адміна бот не знає. Натомість він має той самий `JWT_SECRET`, що й API, і підписує короткі токени (10 хвилин) з роллю `bot` або `admin`. API перевіряє їх тими самими `require_bot` / `require_admin` з кроку 8. Готовий токен кешується в пам'яті й оновлюється за хвилину до кінця.

**`X-Bot-User` — від імені якої людини.** Без цього заголовка всі запити бота мали б одну адресу, і ліміт API (10 аналізів моделлю, 10 пошуків у мережі за хвилину) поділили б усі користувачі бота разом. Middleware API (`rate_client`) спершу перевіряє токен і лише для ролі `bot` рахує ліміт на `tg<id людини>`:

```python title="news_hub/middleware.py (фрагмент rate_client)"
    try:
        payload = decode_token(settings, authorization.removeprefix("Bearer "))
    except jwt.InvalidTokenError:
        return address                               # недійсний токен відхилить ендпоінт; тут — просто адреса
    user = request.headers.get(BOT_USER_HEADER, "")
    if payload["role"] == "bot" and user.isascii() and user.lstrip("-").isdecimal():
        return f"tg{user}"
```

Заголовку без перевіреного токена бота API не вірить: хтось ззовні не підставить собі чужий id. А запити з токеном ролі `admin` (збір) рахуються за адресою, як у кроці 8.

Відповідь API бот читає своїми маленькими моделями Pydantic з `extra="ignore"`: `NewsCard`, `Stats`, `SubscribeOut`… Бот описує лише ті поля, які читає. API додав нове поле — бот не зламається.

??? question "Подумай: у режимі webhook бот живе в тому самому процесі, що й API. Невже він робить HTTP-запит «сам до себе» через мережу?"
    Ні. У `start_bot` клієнт створюється з `transport=httpx.ASGITransport(app=app)`:

    ```python title="news_hub/api.py (фрагмент start_bot)"
    app.state.bot_client = client = NewsHubClient("http://news_hub", signer, transport=httpx.ASGITransport(app=app))
    ```

    `ASGITransport` викликає застосунок FastAPI прямо в пам'яті — так само, як `httpx.AsyncClient` у тестах кроку 5. Запит проходить усі middleware (ліміти, журнал, заголовки безпеки), але без мережі, без DNS і без nginx. У режимі polling той самий клієнт ходить справжнім HTTP на `API_URL`. Код бота однаковий в обох випадках.

Бот, клієнт і Redis бот отримує з `lifespan` і тримає в `app.state` — а не як lifespan-залежність `Depends(..., scope="lifespan")` з [кроку 1](../01_fastapi_basics/depends_and_lifespan.md). Причина: ними користуються не лише ендпоінти, а й код поза запитом — цикл розкладу, розсилка у фоновій задачі, обробка update після відповіді webhook. Туди `Depends` не дотягується.

## Зміна 3: одна дія — команда, кнопка або слово { #parsing }

Простий бот розумів лише точний текст `/start`. Люди так не пишуть: хтось натисне кнопку «📰 Новини», хтось напише «новини 5», хтось — `/news/3`. Усе це — одне бажання.

Тому між текстом і handler-ом стоїть чиста функція `parse_input` (без aiogram, тестується напряму):

```python title="news_hub/bot/parsing.py (фрагмент)"
def parse_input(text: str) -> tuple[str, str]:
    """Текст повідомлення → (дія, аргумент). Емодзі кнопок і регістр не важать."""
    clean = LEADING_SYMBOLS.sub("", text.strip())
    if match := NEWS.match(clean):
        ...
    if match := COMMAND.match(clean):
        key = (match.group(1) + match.group(2)).casefold()
        ...
        if key in ALIASES:
            ...
    if clean.startswith("/"):
        return "unknown", text.strip()
    if text.strip().endswith("?"):
        return "ask", text.strip()
    return "unknown", text.strip()
```

Новини мають свій регулярний вираз `NEWS`: він розуміє `/news 3`, `/news/3`, `/news3`, «новини 5». Решта — словник `ALIASES` «слово чи команда → (дія, чи бере аргумент)»: `"/search"`, `"пошук"`, `"знайти"` → `("search", True)`; `"/stats"`, `"статистика"` → `("stats", False)`; і так далі. `LEADING_SYMBOLS` прибирає емодзі на початку, тож кнопка «📰 Новини» — це просто «Новини».

??? question "Подумай: що поверне `parse_input` для «newsletter»? А для «Що з бюджетом?»"
    Перевіримо ([`parsing_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/parsing_demo.py)):

    ```text
    '/news 3'                → ('news', '3')
    '/news/3'                → ('news', '3')
    '/news3'                 → ('news', '3')
    '/news@news_hub_bot 3'   → ('news', '3')
    'новини 5'               → ('news', '5')
    '📰 Новини'               → ('news', '')
    'newsletter'             → ('unknown', 'newsletter')
    'пошук бюджет'           → ('search', 'бюджет')
    '🔔 Підписки'             → ('subs', '')
    '/subscribe Бюджет'      → ('subscribe', 'Бюджет')
    '/START'                 → ('start', '')
    'Що з бюджетом?'         → ('ask', 'Що з бюджетом?')
    'привіт'                 → ('unknown', 'привіт')
    '/foo'                   → ('unknown', '/foo')
    ```

    «newsletter» починається з «news», але це **не** команда: регулярний вираз `NEWS` вимагає, щоб після слова не було літери. А текст зі знаком питання в кінці — питання до новин (`ask`).

У роутері `parse_input` використовує фільтр `Act`: handler `cmd_news` спрацює на будь-який текст, який `parse_input` розпізнав як `news`, а аргумент отримає в параметрі `args`:

```python title="news_hub/bot/handlers.py (фрагмент)"
class Act(Filter):
    """Фільтр «людина хоче цю дію»: команда, кнопка меню чи слово (parse_input). Аргумент — у `args`."""

    def __init__(self, *actions: str) -> None:
        self.actions = actions

    async def __call__(self, message: Message) -> bool | dict[str, Any]:
        if message.text is None:
            return False
        action, args = parse_input(message.text)
        return {"args": args} if action in self.actions else False
```

Фільтр в aiogram може повернути не лише `True`/`False`, а й словник. Тоді ці значення стають параметрами handler-а — так само, як FastAPI передає в ендпоінт значення з `Query` чи `Depends`.

Скільки новин показати, вирішує `news_count`: порожньо — 5, `0` — 1, `99` — 10, а `²` чи «три» — `None` (підказка):

```text
''     → 5
'3'    → 3
'0'    → 1
'99'   → 10
'²'    → None
'три'  → None
```

`"²".isdigit()` у Python — `True`, а `int("²")` падає з `ValueError`. Тому `news_count` перевіряє `isascii() and isdecimal()`. Та сама пастка трапилась у часі webhook у [кроці 8](../08_security/webhooks.md#change).

## Зміна 4: роутер — новий на кожен диспетчер { #router }

Handler — звичайна async-функція. Реєструє їх функція `build_router()`, а не декоратор над змінною модуля:

```python title="news_hub/bot/handlers.py (фрагмент build_router)"
def build_router() -> Router:
    """Новий Router з усіма handlers. Порядок реєстрації = порядок перевірки."""
    router = Router(name="news_hub")
    # 1. стани FSM: бот чекає відповідь на своє питання
    router.message(StateFilter(SearchForm.query), F.text)(search_input)
    router.message(StateFilter(SubscribeForm.keyword), F.text)(subscribe_input)
    ...
    # 2. дії: команда, кнопка меню чи слово — одне й те саме
    router.message(Act("start"))(cmd_start)
    router.message(Act("news"))(cmd_news)
    router.message(Act("subscribe"))(cmd_subscribe)
    router.message(Act("scrape"))(cmd_scrape)
    ...
    router.message(F.text.endswith("?"))(ask_text)
    # 3. решта — підказка й меню
    router.message(F.text)(unknown)
    router.message()(not_text)
    # кнопки під повідомленнями
    router.callback_query(Nav.filter())(on_nav)
    router.callback_query(NewsPage.filter())(on_page)
    ...
    router.callback_query()(stale_button)
    # помилки будь-якого handler вище
    router.errors(ExceptionTypeFilter(ApiError))(on_api_error)
    router.errors()(on_unexpected_error)
    return router
```

??? question "Подумай: чому не звичний з документації aiogram запис `router = Router()` на рівні модуля і `@router.message(...)` над кожною функцією?"
    Бо aiogram прив'язує Router лише до **одного** Dispatcher, а в одному процесі диспетчерів буває кілька: API і кожен тест. Вивід ([`parsing_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/parsing_demo.py)):

    ```text
    --- той самий Router у двох диспетчерах
    RuntimeError: Router is already attached to <Dispatcher …>
    --- build_router(): новий роутер на кожен диспетчер
    два диспетчери — без помилки
    ```

    Функція щоразу будує новий роутер, тож кожен диспетчер отримує свій.

**Порядок має значення.** aiogram перевіряє handlers згори донизу і зупиняється на першому, чий фільтр підійшов. Тому:

- **спершу стани FSM.** Бот спитав «яке слово?», людина відповіла «бюджет». Якби першими стояли дії, «бюджет» пішов би в `unknown`, і бот сказав би «🤔 Не зрозумів»;
- **потім дії** — їхні фільтри не перетинаються, тож порядок між ними не важливий;
- **`F.text` («будь-який текст») — останнім.** Він пропускає й команди. Що буде, якщо поставити його першим, — [практика](checkpoint.md#modify).

## Зміна 5: middleware — «`Depends` для бота» { #middlewares }

Залежності доходять до handler-а через **параметри**. aiogram «впорскує» значення зі словника `data` за іменем параметра — так FastAPI передає значення `Depends`:

```python title="news_hub/bot/handlers.py (фрагмент)"
async def cmd_news(message: Message, args: str, api: UserApi) -> None:
    count = news_count(args, NEWS_DEFAULT, NEWS_MAX)
    if count is None:
        await message.answer(f"Напиши, скільки новин показати: /news 5 (від 1 до {NEWS_MAX}).")
        return
    await show(message, await news_screen(api, 0, count))
```

`message` дає сам aiogram, `args` — фільтр `Act`, а `api` кладе в `data` middleware:

```python title="news_hub/bot/middlewares.py"
class InjectMiddleware(BaseMiddleware):
    def __init__(self, client: NewsHubClient, admin_ids: frozenset[int], webapp_url: str | None) -> None:
        self._client, self._admin_ids, self._webapp_url = client, admin_ids, webapp_url

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        user = event.from_user if isinstance(event, (Message, CallbackQuery)) else None
        user_id = user.id if user is not None else 0
        is_admin = user_id in self._admin_ids
        data["api"] = self._client.for_user(user_id, admin=is_admin)
        data["is_admin"] = is_admin
        data["admin_ids"] = self._admin_ids
        data["webapp_url"] = self._webapp_url
        return await handler(event, data)
```

На кожен update — свій `UserApi` від імені саме цієї людини. Handler не думає про токени, заголовки чи адмінів: він просто каже `api.news(...)` або `api.scrape(...)`.

Поруч — **outer**-middleware ліміту. Outer виконується **до** маршрутизації, для кожного update; inner (`observer.middleware`) — лише коли handler знайдено, безпосередньо перед ним:

```python title="news_hub/bot/middlewares.py"
class RateLimitMiddleware(BaseMiddleware):
    def __init__(self, redis: Redis, limit: int, window: int) -> None:
        self._limiter = RateLimiter(redis, limit=limit, window=window)

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        if not isinstance(event, (Message, CallbackQuery)) or event.from_user is None:
            return await handler(event, data)
        allowed, count, ttl = await self._limiter.hit(f"tg{event.from_user.id}", "bot")
        if allowed:
            return await handler(event, data)
        text = f"⏳ Забагато запитів: {self._limiter.limit} за {self._limiter.window} с. Спробуй через {ttl} с."
        if isinstance(event, CallbackQuery):
            await event.answer(text if count == self._limiter.limit + 1 else None)
        elif count == self._limiter.limit + 1:             # лише перше перевищення — далі мовчимо
            await event.answer(text)
        return None
```

`RateLimiter` — той самий, що обмежує API в кроці 4 (Redis `INCR` + `EXPIRE NX`); ключ — `rate:bot:tg<user_id>`.

??? question "Подумай: чому на повідомлення про ліміт бот відповідає лише один раз за вікно, а на натискання кнопки — завжди?"
    Повідомлення: якби бот відповідав «забагато запитів» на кожне з сотні повідомлень, він сам засипав би чат і витратив би свій ліміт Telegram. Одного попередження досить.

    Кнопка: на кожне натискання Telegram чекає `answerCallbackQuery`. Без відповіді в Telegram крутиться «годинник» на кнопці. Тому бот відповідає завжди, просто після першого разу — без тексту (`event.answer(None)`).

## Зміна 6: екрани, кнопки й розмова в кілька кроків { #buttons }

Бот відповідає не лише текстом, а **екранами**: текст HTML плюс кнопки. Екран — це `Screen(text, markup)` з `views.py`: чиста функція «дані з API → текст і кнопки», без мережі. Handler або надсилає екран новим повідомленням, або, якщо натиснули кнопку, **змінює те саме повідомлення** (`editMessageText`) — функція `show`:

```python title="news_hub/bot/handlers.py (фрагмент)"
async def show(event: Message | CallbackQuery, screen: Screen, toast: str | None = None) -> None:
    """Повідомлення → нове повідомлення; кнопка → змінити те саме повідомлення і відповісти на натискання."""
    if isinstance(event, Message):
        await answer_lines(event, screen.text.split("\n"), screen.markup)
        return
    message = event.message
    if isinstance(message, Message) and len(screen.text) <= MAX_MESSAGE:
        try:
            await message.edit_text(screen.text, reply_markup=screen.markup, disable_web_page_preview=True)
        except TelegramBadRequest as error:
            if "message is not modified" not in error.message:
                raise
            toast = toast or "Нового поки немає"           # той самий текст і кнопки — Telegram відмовляє (400)
    ...
    await event.answer(toast)
```

Кнопки бувають двох видів (`keyboards.py`):

- **reply-клавіатура** (`ReplyKeyboardMarkup`) — головне меню внизу екрана замість звичайної клавіатури телефона. Натискання = звичайне текстове повідомлення «📰 Новини», тож його ловить той самий `Act("news")`;
- **inline-кнопки** під конкретним повідомленням. Натискання приходить як update `callback_query` з рядком `callback_data` до 64 байтів.

`callback_data` — не довільний рядок, а `CallbackData` aiogram: `NewsPage(offset=5, size=5).pack()` дає `"pg:5:5::"`, а в handler приходить уже розібраний об'єкт з типами. У даних — лише id і числа: слово з 40 кириличних літер займає 80 байтів, більше за ліміт Telegram.

**Розмова в кілька кроків** — стани FSM (*finite state machine*, «скінченний автомат»). Людина натискає «➕ Додати» у підписках, бот ставить стан `SubscribeForm.keyword` і пише «напиши одне слово». Наступне повідомлення ловить handler зі `StateFilter(SubscribeForm.keyword)` — він стоїть у роутері першим. Стан лежить у Redis (`RedisStorage`), тож переживає перезапуск бота.

??? question "Подумай: бот чекає слово для підписки, а людина передумала й натиснула «📰 Новини». Що має статися?"
    Людина не повинна застрягнути у формі. Кожен handler стану спершу викликає `leave_state_on_menu`: якщо текст — кнопка меню чи команда (`is_menu_input`), стан очищується, а повідомлення віддається звичайним handlers (`raise SkipHandler()`). «📰 Новини» покаже стрічку, а не «Це не схоже на одне слово». Тест — `test_menu_button_leaves_the_form`.

## Помилки API — одна ввічлива відповідь { #errors }

Бот ходить у мережу, а мережа іноді не відповідає. API іноді каже `429`, `404` чи `503`. Писати `try/except` у кожному handler-і — це той самий ланцюжок `if/elif`, тільки з винятками.

Натомість `UserApi` перетворює будь-яку відповідь ≥ 400 на `ApiError(status, detail, retry_after)`, а недоступний API — на `ApiError(0, "API недоступний: …")`. У роутері є handler помилок `router.errors(ExceptionTypeFilter(ApiError))(on_api_error)`, який перекладає статус людською мовою (`api_error_text`):

- `429` → «⏳ Забагато запитів — спробуй через 60 с.»;
- `0` → «😕 Сервер новин зараз недоступний. Спробуй трохи пізніше.»;
- `401`/`403` → «🔒 …» з поясненням від API;
- `404` → «🤷 Не знайшов: …»;
- `503` → «⏸ Тимчасово недоступно — спробуй за хвилину.», `502` → «😕 Сервіс зараз не відповідає — спробуй за хвилину.»: внутрішні причини (провайдер моделі, коди) лишаються в журналі.

Будь-який інший виняток ловить `on_unexpected_error`: у журнал — повний traceback, людині — «😕 Щось пішло не так. Спробуй ще раз трохи пізніше.».

Наживо: бот у режимі polling, а API вимкнений. Людина пише `/news 1`, бот відповідає ([розділ 5](polling_webhook.md#webhook-run)):

```text
INFO news_hub: API відповів 0: API недоступний: ConnectError
'😕 Сервер новин зараз недоступний. Спробуй трохи пізніше.'
```

## Шлях одного update { #trace }

Два повідомлення від чату 2002 крізь диспетчер, покроково:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph U1 ["update 1: «/subscribe Бюджет» від 2002"]
        direction LR
        a1{"RateLimit<br>rate:bot:tg2002 = 1 ≤ 20?"} -- так --> a2["стани FSM — ні<br>Act: subscribe"]
        a2 --> a3["Inject:<br>api = UserApi(2002)"]
        a3 --> a4["cmd_subscribe<br>POST /api/subscriptions/2002"] --> a5["API: BotDep,<br>INSERT, COMMIT"] --> a6["✅ Підписка<br>на «бюджет»"]
    end
    subgraph U2 ["update 2: «привіт» від 2002"]
        direction LR
        b1{"RateLimit<br>2 ≤ 20?"} -- так --> b2["жодна дія<br>не підійшла"] --> b3{"F.text?"} -- так --> b4["unknown()<br>Не зрозумів + меню"]
    end
    U1 --> U2

    class a1,b1,b3 decision
    class a2,b2 step
    class a3,a4,a5 warning
    class a6,b4 success
```

## Результат: бот проти двійника { #result }

[`bot_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/bot_demo.py) збирає бота так само, як фікстура `telegram` у тестах: двійник, API над SQLite у пам'яті, `fakeredis`, `FakeLLM`. `BotHarness.say` подає update через `dp.feed_update`, як це роблять webhook і polling; `press` — натискання кнопки. Адмін — 1001. Вивід:

```text
$ python ../../examples/telegram_bot/bot_demo.py
--- 1. стрічка порожня, збір — лише адміну
/news (1001)            → ['📰 <b>Свіжі новини</b>\n\nНовин поки немає — зазирни трохи згодом.']
/scrape snapshot (2002) → ['Ця команда — лише для адміністратора.']
/scrape snapshot (1001) → ['Зібрано: 168, нових: 168, відхилено: 0']
--- 2. той самий екран — командою, словом, кнопкою
'/news 2'    → ['📰 <b>Свіжі новини</b> · 1–2']
'/news/2'    → ['📰 <b>Свіжі новини</b> · 1–2']
'новини 2'   → ['📰 <b>Свіжі новини</b> · 1–2']
'📰 Новини'   → ['📰 <b>Свіжі новини</b> · 1–5']
--- 3. кнопки під стрічкою «📰 Новини»
['1', '2', '3', '4', '5', 'Старіші ➡️', '🇺🇦 Україна', '🌍 Світ', '₿ Крипто', '🔄 Оновити', '⬅️ Меню']
Старіші ➡️ → нових повідомлень: 0 | те саме повідомлення: 📰 <b>Свіжі новини</b> · 6–10
'/news багато' → ['Напиши, скільки новин показати: /news 5 (від 1 до 10).']
--- 4. незнайомий текст
'привіт' → ['🤔 Не зрозумів «привіт».']
--- 4а. перша картка стрічки повністю
📰 <b>Свіжі новини</b> · 1–1

<b>1.</b> <b><a href="https://www.rbc.ua/rus/news/skilki-koshtue-gurtozhitok-2025-tsini-universitetah-1753704354.html">Скільки коштує гуртожиток у 2025: ціни в університетах Києва, Львова та Харкова</a></b>
<i>rbc.ua · щойно</i>
--- 5. виклики, які бот зробив у «Telegram»
{'sendMessage': 10, 'editMessageText': 1, 'answerCallbackQuery': 1}
--- 6. ліміт: 22 повідомлення поспіль від 4004
1 ['<b>Що я вмію</b>']
20 ['<b>Що я вмію</b>']
21 ['⏳ Забагато запитів: 20 за 60 с. Спробуй через 60 с.']
22 []
інший користувач (3003) у той самий час → ['<b>Що я вмію</b>']
```

(Для коротшого виводу частина відповідей обрізана до першого рядка функцією `short`.)

Що тут видно:

- **«Старіші ➡️» не надсилає нового повідомлення** — `editMessageText` змінює те саме, а `answerCallbackQuery` відповідає на натискання. У чаті не з'являється стіна з десяти сторінок.
- **Ліміт — на людину.** 4004 вичерпав свої 20, а 3003 у ту саму секунду отримує відповідь.
- **Кожен екран — запити до API.** У журналі прикладу на кожне `/news` — два рядки: `GET /api/events → 200` і `GET /api/news/stats → 200` (теми для кнопок-фільтрів).

## `/scrape` — лише адміну { #admin }

Бот — ще один вхід у застосунок, і правило кроку 8 «змінювати може лише адмін» діє й тут. JWT у Telegram немає, тому адміни — це список `user_id` у `BOT_ADMIN_IDS`. Список читає не бот, а `load_admin_settings` (`AdminSettings.telegram_ids`): без адмін-доступу API адмінів немає й у боті ([Polling і webhook](polling_webhook.md#bot-admins)).

```python title="news_hub/bot/handlers.py (фрагмент)"
async def cmd_scrape(message: Message, args: str, api: UserApi, is_admin: bool) -> None:
    """Адмін-команда: зібрати новини (`/scrape snapshot` — зі знімка) через `POST /api/scrape`.

    Сповіщення підписникам надсилає API після збору — так само, як для будь-якого іншого клієнта.
    """
    if not is_admin:
        logger.warning("/scrape від не-адміна %s", message.from_user.id if message.from_user else None)
        await message.answer("Ця команда — лише для адміністратора.")
        return
    report = await api.scrape("snapshot" if args.strip() == "snapshot" else "live")
    await message.answer(f"Зібрано: {report.news_found}, нових: {report.news_saved}, "
                         f"відхилено: {report.news_found - report.news_valid}")
```

Перевірка тут подвійна. Бот перевіряє `is_admin`, щоб одразу відповісти людині зрозуміло. А API ще раз перевіряє токен ролі `admin`, який бот підписує лише для людей з `BOT_ADMIN_IDS`. Спроба не-адміна потрапляє в журнал: `/scrape від не-адміна 2002` — як невдалий вхід в API.

??? question "Подумай: адмін (або той, хто вкрав його телефон) натискає `/scrape` десять разів за хвилину. Хто його зупинить?"
    API. `/scrape` у боті — це `POST /api/scrape`, а middleware `rate_limit` з кроку 4 обмежує його `LIMITS["scrape"]` (5 за 60 с). Бот отримує `429` і показує «⏳ Забагато запитів — спробуй через 60 с.».

    Тест `test_scrape_uses_the_same_rate_limit_as_api` знижує ліміт до 1 і перевіряє, що другий `/scrape` уже отримує цю відповідь:

    ```text
    $ pytest -q tests/integration/test_bot.py -k scrape_uses
    1 passed, 40 deselected in 1.56s
    ```

    Окремого ліміту для бота писати не довелося: одна таблиця лімітів — одне місце, де змінюють «скільки зборів можна».

## Звідки взялося { #origin }

Бот не писали з нуля. Основа — стартовий шаблон бота на aiogram 3 (`app/bot.py`, `app/handlers/commands.py`, `app/middlewares/`): фабрики, роутер, outer- і inner-middleware. Що змінилося, переносячи його в `news_hub`:

- **`create_dispatcher(redis)` читав глобальний `config`** → залежності параметрами: клієнт API, Redis, адміни. Ті самі фабрики збирають бота для webhook, polling і тестів.
- **`router = Router(...)` — змінна модуля** → `build_router()`: aiogram прив'язує Router лише до одного Dispatcher.
- **`InjectMiddleware` клав у `data` спільний репозиторій над Redis** → клав би сесію бази, але бот узагалі не відкриває базу: на кожен update — `UserApi` від імені людини.
- **`RateLimitMiddleware` на своєму репозиторії лімітів** → той самий `RateLimiter` (`INCR` + `EXPIRE NX`), що й у API; про ліміт — одна відповідь за вікно.
- **точні команди `Command("news")`** → `parse_input` і фільтр `Act`: команда, кнопка й слово — одна дія.
- **`Bot(token=...)` лише на api.telegram.org** → `TelegramAPIServer.from_base(api_url)`: двійник у тестах, локальний Bot API server на сервері.

Профіль бота ставить `setup_bot_profile(bot, webapp_url)`: меню команд (кнопка ☰), опис «Що вміє цей бот?» до `/start`, короткий опис і кнопка меню (команди або Mini App). На обробку команд меню не впливає: `/unsubscribe` і `/scrape` працюють, хоч їх у меню немає.

Поглиблено: aiogram — [Router](https://docs.aiogram.dev/en/latest/dispatcher/router.html), [Middlewares](https://docs.aiogram.dev/en/latest/dispatcher/middlewares.html), [Dependency injection](https://docs.aiogram.dev/en/latest/dispatcher/dependency_injection.html), [Finite State Machine](https://docs.aiogram.dev/en/latest/dispatcher/finite_state_machine/index.html).

## Правило { #rule }

!!! tip "Правило"
    Бот — ще один **клієнт** твого API, а не окремий застосунок зі своїм SQL. Залежності (клієнт API, Redis, адміни) передавай у фабрику параметрами, від чийого імені запит — вирішуй у middleware на кожен update, роутер будуй функцією, стани FSM став першими, а «будь-який текст» — останнім. Тоді webhook, polling і тести збирають одного й того самого бота, а правила API діють для всіх.

## Підсумок { #summary }

1. **Простий бот на `urllib`** працює, але ламається на `&` в імені, не має місця для спільних перевірок, стану розмови й тестів.
2. **aiogram 3:** `Bot` — клієнт Telegram, `Dispatcher` — маршрутизація з middleware, `Router` — handlers з фільтрами.
3. **Бот — клієнт API.** `NewsHubClient`/`UserApi`, токени ролей `bot` і `admin` підписує `TokenSigner`, людину називає `X-Bot-User`. У webhook — `ASGITransport` без мережі.
4. **`parse_input` + `Act`**: команда, кнопка й слово — одна дія.
5. **Порядок у роутері**: стани FSM → дії → `F.text`; роутер — новий на кожен диспетчер.
6. **Middleware**: outer — ліміт 20 за 60 с на людину, inner — `api` від імені людини.
7. **Помилки API** — один handler помилок з людськими текстами.

## Довідка { #reference }

| Частина | Що робить | Аналог у FastAPI |
|---|---|---|
| `Bot` | HTTP-клієнт Bot API | клієнт `httpx` |
| `Dispatcher` | приймає update, веде крізь middleware до handler | `app` з middleware |
| `Router` | handlers з фільтрами | `APIRouter` |
| outer-middleware | до маршрутизації, для кожного update | middleware застосунку |
| inner-middleware | після вибору handler, перед ним | `Depends` |
| `data["api"]` | параметр `api: UserApi` у handler | значення `Depends` |
| `CallbackData` | типізовані дані кнопки, ≤ 64 байти | модель `Path`/`Query` |
| FSM у Redis | стан розмови між повідомленнями | — |

| Хто викликає `create_dispatcher` | клієнт API | Redis |
|---|---|---|
| `start_bot` у `lifespan` (webhook) | `ASGITransport(app)` | `app.state.redis` |
| `python -m news_hub.bot` (polling) | HTTP на `API_URL` | `make_redis()` |
| тести (`BotHarness`) | `ASGITransport(app)` над тестовою базою | `fakeredis` |

## Перевір себе { #check }

1. Чому бот не відкриває базу, хоча це швидше?
2. Що таке `X-Bot-User` і чому API довіряє йому лише разом з токеном бота?
3. Чому стани FSM реєструють у роутері першими?
4. Навіщо `BotHarness.say` подає update через `dp.feed_update`, а не викликає `cmd_news` напряму?

??? success "Відповіді"

    1. Щоб правила були в одному місці: ліміти, права, кеш, помилки й формат даних живуть в API. Бот, що ходить у базу, мав би їхні копії, і вони розійшлися б.
    2. Id людини в Telegram, від імені якої бот робить запит. За ним API рахує ліміт на людину. Без перевіреного токена ролі `bot` будь-хто міг би підставити чужий id і з'їсти чужий ліміт, тому `rate_client` дивиться на заголовок лише після `decode_token`.
    3. aiogram бере перший handler, чий фільтр підійшов. Відповідь на питання бота («бюджет») інакше перехопили б дії або `F.text`.
    4. Так update проходить увесь шлях, як у роботі: outer-middleware ліміту, роутер з фільтрами, inner-middleware, handler, обробку помилок. Виклик функції напряму пропустив би все, крім самого handler-а.

**Далі:** [Telegram бот HTML: екранування тексту і межа 4096](html_replies.md) — чому `esc(name)` і `link(url, title)`, а не просто f-рядок.
