---
title: "Як створити телеграм бота на Python: aiogram 3"
description: "Як створити телеграм бота на Python з aiogram 3: команди, кнопки, діалог FSM, помилки 429 і 403, polling чи webhook у FastAPI і тести без Telegram."
---

# Як створити телеграм бота на Python: aiogram 3

**Коротко.** Отримай токен у @BotFather, встанови `aiogram`, створи `Bot` і `Dispatcher`, а на кожну команду напиши функцію з фільтром. Для початку запускай бота через polling: публічна адреса не потрібна. Webhook у FastAPI бери, коли вже маєш адресу з `https`.

> **Що ти винесеш з цього розділу.** Ти побачиш, як бот отримує повідомлення від Telegram і як на них відповідає. Спершу — бот на чистому Python: словник-подія, `if` на кожну команду, ручне екранування й ручний захист від повторів. Потім ту саму роботу візьме бібліотека aiogram: роутер з фільтрами, middleware, діалог у кілька кроків (FSM), кнопки під повідомленням, винятки замість кодів помилок. Наостанок — webhook у FastAPI: секрет у заголовку, повторна доставка й обробка після відповіді, і тести бота без Telegram. Код: [`telegram_plain_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/telegram_plain_demo.py) (простий Python), [`telegram_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/telegram_demo.py) (aiogram і webhook), [`telegram_extra_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/telegram_extra_demo.py) (розбір команди й порядок перевірок webhook), тести — [`test_telegram.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/test_telegram.py). Версії: aiogram 3.34, FastAPI 0.168.1.

## Історія: новини в Telegram { #story }

Дмитро пише бекенд News Hub — агрегатора новин. Стрічку вже читають через API і браузер. Тепер мама Дмитра, Олена, просить інше: «Не хочу заходити на сайт. Хай новини про бюджет самі приходять мені в Telegram».

Для цього потрібен **бот** — обліковий запис Telegram, яким керує програма, а не людина. Користувач пише боту `/subscribe бюджет`, і програма Дмитра має це повідомлення отримати й відповісти.

У [попередніх розділах](websockets.md) клієнт сам приходив на адресу сервера: браузер відкривав з'єднання, мобільний застосунок робив `GET`. З ботом інакше.

??? question "Подумай: користувач пише не на сервер Дмитра, а в Telegram. Як повідомлення потрапить до його програми?"
    Через сервери Telegram. Користувач говорить лише з Telegram. Telegram — як **пошта**: приймає лист для бота, тримає його у своєму відділенні й доставляє програмі бота. Є два способи доставки:

    - програма сама приходить на пошту й питає «є листи для мене?» — це **polling** (опитування);
    - пошта приносить лист на адресу програми — це **webhook**: Telegram робить `POST` на сервер Дмитра.

    Відповідь іде тим самим шляхом навпаки: програма не пише користувачу напряму, а просить Telegram — викликає метод його API `sendMessage`. Тож у бота ролі перевернуті: **Telegram доставляє тобі події, а ти викликаєш його API**.

## Спершу — простий Python { #plain-python }

Спробуймо без бібліотек. Подія від Telegram — це JSON. Він називається **`Update`** (оновлення): номер `update_id` і, наприклад, поле `message` з текстом, чатом і автором. У Python це просто словник. Обробник читає текст, вибирає дію через `if` і «надсилає» відповідь — тут замість справжнього виклику Telegram функція лише записує його в список:

```python title="telegram_plain_demo.py (фрагмент)"
SENT: list[dict[str, object]] = []          # що бот «надіслав» у Telegram
SEEN: set[int] = set()                      # update_id, які вже обробили
SUBSCRIPTIONS: dict[int, set[str]] = {}


def send_message(chat_id: int, text: str) -> None:
    """Справжній бот зробив би POST https://api.telegram.org/bot<TOKEN>/sendMessage."""
    SENT.append({"method": "sendMessage", "chat_id": chat_id, "text": text, "parse_mode": "HTML"})


def handle(update: dict) -> str:
    """Один update → одна дія. Усе вручну: повтори, розбір команди, екранування."""
    update_id = update["update_id"]
    if update_id in SEEN:                                   # Telegram міг доставити той самий update двічі
        return "повтор — пропущено"
    SEEN.add(update_id)
    message = update.get("message")
    if message is None:                                     # натискання кнопки, редагування… — не вміємо
        return "не message — пропущено"
    chat_id, text = message["chat"]["id"], message.get("text", "")
    name = html.escape(message["from"]["first_name"], quote=False)
    if text == "/start":
        send_message(chat_id, f"Привіт, <b>{name}</b>!")
        return "start"
    if text.startswith("/subscribe"):
        word = text.removeprefix("/subscribe").strip()
        if not word:
            send_message(chat_id, "Яке слово? Напиши /subscribe бюджет")   # наступне повідомлення ми вже не пов'яжемо
            return "subscribe без слова"
        SUBSCRIPTIONS.setdefault(chat_id, set()).add(word.casefold())
        send_message(chat_id, f"Стежу за «{html.escape(word, quote=False)}»")
        return "subscribe"
    if text.startswith("/"):
        send_message(chat_id, "Невідома команда")
        return "невідома команда"
    return "текст — ніхто не обробив"
```

- `html.escape` — заміна `<`, `>` і `&` на `&lt;`, `&gt;`, `&amp;`. Відповідь іде з `parse_mode` `HTML`: Telegram читає теги на кшталт `<b>`, тож ім'я користувача з `<` зламало б розмітку. Детально — [нижче](#formatting).
- `SEEN` — множина вже оброблених `update_id`. Навіщо — теж [нижче](#polling-webhook): Telegram буває доставляє той самий update двічі.

Сім подій, які отримала програма Дмитра (`python telegram_plain_demo.py`):

```text
   41 '/start'                         → start
   42 '/subscribe бюджет'              → subscribe
   42 '/subscribe бюджет'              → повтор — пропущено
   43 '/subscribe'                     → subscribe без слова
   44 'ціни'                           → текст — ніхто не обробив
   45 '/subscribe@NewsHubBot ціни'     → subscribe
   46 'callback_query'                 → не message — пропущено
   надіслано:
     1001 'Привіт, <b>&lt;Олена &amp; Co&gt;</b>!'
     1001 'Стежу за «бюджет»'
     1001 'Яке слово? Напиши /subscribe бюджет'
     1001 'Стежу за «@NewsHubBot ціни»'
   підписки: {1001: {'бюджет', '@newshubbot ціни'}}
```

??? question "Подумай: бот працює. Що в цьому виводі вже болить — і що болітиме, коли команд стане двадцять?"
    - **Діалог не склеюється.** На `/subscribe` без слова бот спитав «Яке слово?», Олена відповіла «ціни» (update 44) — а програма не пам'ятає, що чекала відповіді: «текст — ніхто не обробив».
    - **Розбір команди вручну помиляється.** У групах команду пишуть з іменем бота: `/subscribe@NewsHubBot ціни`. `removeprefix` залишив `@NewsHubBot` у слові, і в підписках тепер `'@newshubbot ціни'`.
    - **Кнопка — не текст.** Натискання кнопки приходить окремим видом update (`callback_query`), і наш `if message is None` його просто викидає.
    - **Кожне правило — свій `if`.** Двадцять команд — двадцять гілок; спільні дії (журнал, ліміт повідомлень, сесія бази) доведеться вставляти в кожну.
    - **Екранування й повтори — на совісті автора.** Забув `html.escape` в одній гілці — Telegram відхилить повідомлення, і бот мовчки «зламається».
    - **Помилки Telegram не видно.** Справжній `sendMessage` може відповісти «забагато повідомлень» чи «користувач заблокував бота» — тут їх обробити нема де.

## Проблема { #problem }

Telegram-бот — ще один клієнт твого застосунку, але з незвичною схемою. Не користувач приходить на твою адресу, а **Telegram** доставляє тобі події (повідомлення, натискання кнопок), і ти відповідаєш викликами **його** API. Звідси питання, яких немає у звичайного REST:

- як отримувати події: питати Telegram самому (polling) чи приймати його `POST` (webhook);
- як не обробити ту саму подію двічі, коли Telegram повторює доставку;
- як відповісти текстом з розміткою, якщо ім'я користувача містить `<` чи `&`;
- що робити з `429` («забагато повідомлень») і `403` («користувач заблокував бота»);
- як бути певним, що `POST` на твій webhook надіслав Telegram, а не будь-хто.

А простий Python додав свої: діалог у кілька кроків, команди з іменем бота, кнопки, спільні дії для всіх команд.

[Крок 9](../tutorials/09_telegram_bot/index.md) будує бота News Hub на aiogram 3 з двійником Bot API для тестів. Ця сторінка — Bot API і aiogram загалом: що звідки береться і де межа між Telegram, бібліотекою й твоїм кодом.

## Ментальна модель { #mental-model }

Повернімося до пошти. Користувач кидає лист у скриньку Telegram. Telegram приносить його на адресу Дмитра (webhook). Поштар чекає розписки — відповіді `200`; без неї він прийде з тим самим листом ще раз. Далі лист розбирає **диспетчер**: дивиться на конверт і віддає листа тому, хто відповідає за такі листи (**handler**, обробник). Відповідь handler надсилає знову через пошту — викликом Bot API.

```mermaid
sequenceDiagram
    participant U as користувач
    participant T as Telegram
    participant F as FastAPI /telegram/webhook
    participant D as aiogram Dispatcher
    participant H as handler

    U->>T: «/subscribe бюджет»
    T->>F: POST Update (update_id 41)<br>X-Telegram-Bot-Api-Secret-Token
    F->>F: секрет? update_id уже був?
    F-->>T: 200 одразу
    F->>D: feed_update у фоні
    D->>D: outer middleware → фільтри → inner middleware
    D->>H: handler(message, ...)
    H->>T: sendMessage(chat_id, text, parse_mode=HTML)
    T-->>H: {"ok": true, "result": Message}
    T->>U: повідомлення від бота
```

Три частини, три відповідальності:

| Частина | Що робить | Що від неї залежить |
|---|---|---|
| **Bot API** (`api.telegram.org/bot<TOKEN>/<метод>`) | приймає виклики бота, доставляє `Update` | формат, ліміти, коди помилок |
| **aiogram** | `Bot` — виклики методів; `Dispatcher` і `Router` — доставка `Update` у handler | фільтри, middleware, FSM, винятки |
| **твій код** | handlers, перевірка webhook, форматування, розсилка | бізнес-правила, безпека |

### Як приклади обходяться без Telegram { #fake-telegram }

Приклади сторінки — [`examples/integrations/telegram_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/telegram_demo.py). Telegram там не викликається. aiogram надсилає кожен виклик через об'єкт-**сесію** (вона робить HTTP-запит). Ми підставили свою сесію `FakeTelegram`: замість HTTP-запиту вона записує виклик методу й повертає JSON у форматі Bot API. Перетворення цього JSON на результат чи виняток робить сам aiogram (`BaseSession.check_response`), тож поведінка бібліотеки справжня, а тексти помилок задає фейк.

```python title="telegram_demo.py (фрагмент)"
class FakeTelegram(BaseSession):
    async def make_request(self, bot: Bot, method: Any, timeout: int | None = None) -> Any:
        name = method.__api_method__
        # як справжня сесія: Default(parse_mode) → значення з DefaultBotProperties, None — не надсилається
        params = self.prepare_value(method.model_dump(warnings=False), bot=bot, files={}, _dumps_json=False)
        self.calls.append((name, params))
        if self.errors:
            body = {"ok": False, **self.errors.pop(0)}
            return self.check_response(bot, method, body["error_code"], json.dumps(body)).result
        ...
        return self.check_response(bot, method, 200, json.dumps({"ok": True, "result": result})).result
```

Локальний двійник Bot API як окремий HTTP-сервер (з правилами HTML і ліміту 4096) — у тестах News Hub, [крок 9](../tutorials/09_telegram_bot/bot_structure.md#twin).

## Bot API: виклики й події { #bot-api }

Bot API — звичайний HTTP API. Кожен виклик — `POST https://api.telegram.org/bot<TOKEN>/<метод>`; відповідь — завжди JSON:

```text
{"ok": true, "result": …}
{"ok": false, "error_code": 429, "description": "Too Many Requests: retry after 3", "parameters": {"retry_after": 3}}
```

`ok` каже, чи вдалось; при успіху відповідь — у `result`, при невдачі — код і опис помилки.

**`Update`** — подія для бота. У кожного є `update_id`, а з необов'язкових полів присутнє **рівно одне**: `message`, `edited_message`, `callback_query` тощо. Саме тому в простому Python ми питали `update.get("message")`: в update 46 його не було — там `callback_query`. `update_id` ростуть послідовно; документація прямо радить використовувати їх, щоб ігнорувати повторні доставки.

**Токен** — пароль бота, який видає @BotFather. Він стоїть у шляху запиту. Тому адреса з токеном — секрет: вона не повинна потрапити в журнал доступу проксі чи в текст винятку.

## Polling і webhook { #polling-webhook }

Два способи доставки з [історії](#story) — поруч:

| | Long polling (`getUpdates`) | Webhook (`setWebhook`) |
|---|---|---|
| хто починає | бот: «є нові?» | Telegram: `POST` на твою адресу |
| що потрібно | лише вихідний інтернет | публічна `https://`-адреса; порти 443, 80, 88 або 8443 |
| підтвердження | `offset` = останній `update_id` + 1 | відповідь `2xx` |
| якщо бот не відповів | update чекає наступного `getUpdates` | Telegram повторює запит і після кількох спроб здається |
| одночасно | ні: поки webhook встановлено, `getUpdates` не працює | |
| для чого | розробка; бот окремим процесом | бот — частина вебзастосунку |

Обидва способи зберігають непрочитані update на сервері Telegram **не довше 24 годин**.

??? question "Подумай: «звичайне» опитування питає щосекунди. Чим тоді «long» polling кращий?"
    Long polling тримає запит відкритим, доки не з'явиться update або не мине `timeout` секунд. Нового немає — Telegram просто не відповідає якийсь час, а не повертає порожнє «нічого» щосекунди. Update приходить одразу, коли з'являється, і запитів у рази менше.

**Як працює `offset`.** `getUpdates` повертає update, починаючи з найстарішого непідтвердженого. Update вважається підтвердженим, щойно `getUpdates` викликано з `offset`, більшим за його `update_id`. `timeout` — скільки секунд Telegram тримає запит, якщо нового немає (long polling); за замовчуванням `0` — звичайне опитування, лише для тестів. aiogram робить усе це сам: `dp.start_polling(bot)` (у 3.31 — `polling_timeout=10` секунд, повтори з backoff при збоях мережі).

**Webhook і повтори.** Telegram вважає доставку невдалою, якщо відповідь не `2xx` або не прийшла вчасно, — і надсилає той самий update ще раз. Це той самий update 42, який у простому Python прийшов двічі. Звідси два правила: відповідай `200` **одразу**, а обробляй після відповіді; і не обробляй той самий `update_id` двічі.

`allowed_updates` (у `setWebhook` і `getUpdates`) — які типи update надсилати. Не вказав `callback_query` — натискання кнопок не дійдуть до бота, хоч handler і написано.

Як News Hub вибирає режим за змінними середовища і чому `delete_webhook()` — перше, що робить polling, — [крок 9](../tutorials/09_telegram_bot/polling_webhook.md#modes).

## aiogram: `Bot`, `Dispatcher`, `Router` { #aiogram }

aiogram замінює наш `handle` з його `if`. Три об'єкти:

| Об'єкт | Що це | Скільки |
|---|---|---|
| `Bot` | клієнт Bot API: токен, HTTP-сесія, типові налаштування (`parse_mode`) | один на токен |
| `Dispatcher` | приймає `Update`, проганяє через middleware, шукає handler; кореневий `Router` | один на процес (на застосунок) |
| `Router` | група handlers з фільтрами; підключається до диспетчера чи іншого роутера | скільки завгодно |

**Handler** — функція, яка обробляє один вид подій. **Фільтр** — умова, коли її викликати; замість `if text == "/start"` пишемо `CommandStart()` у декораторі. aiogram перевіряє handlers **згори донизу** і викликає перший, чиї фільтри пройшли:

```python title="telegram_demo.py (фрагмент)"
def build_router() -> Router:
    """Новий Router на кожен виклик: один Router можна підключити лише до одного Dispatcher."""
    router = Router(name="demo")

    @router.message(CommandStart())
    async def start(message: Message) -> None: ...

    @router.message(Command("subscribe"))
    async def subscribe(message: Message, command: CommandObject, state: FSMContext) -> None: ...

    @router.message(Subscribe.waiting_word, F.text)
    async def got_word(message: Message, state: FSMContext) -> None: ...

    @router.callback_query(Unsubscribe.filter())
    async def unsubscribe(query: CallbackQuery, callback_data: Unsubscribe) -> None: ...

    @router.message(F.text.startswith("/"))
    async def unknown_command(message: Message) -> None: ...      # останнім: «будь-яка команда»

    return router
```

- **Фільтри** — `CommandStart()`, `Command("subscribe")`, стан FSM, «магічний» `F` (`F.text`, `F.text.startswith("/")`, `F.chat.type == "private"`).
- **Параметри handler** — не з позиції, а за назвою: `message`, `command` (аргументи команди), `state` (FSM), `callback_data` (розібраний `CallbackData`) і все, що middleware поклало в `data`. Те саме, що `Depends` у FastAPI, але за іменем.
- **«Будь-що» — останнім.** Handler `F.text` перед `Command(...)` перехопить і команди.

??? question "Подумай: у простому Python `/subscribe@NewsHubBot ціни` дав підписку на «@newshubbot ціни». Що отримає handler `subscribe` у `command`?"
    `CommandObject` — команду, розібрану на частини. Ім'я бота (`mention`) — окремо від аргументів (`args`). `python telegram_extra_demo.py`:

    ```text
    --- 1. команда з іменем бота: aiogram розбирає її на частини
       '/subscribe бюджет'            command='subscribe' mention=None args='бюджет'
       '/subscribe@NewsHubBot ціни'   command='subscribe' mention='NewsHubBot' args='ціни'
       '/subscribe'                   command='subscribe' mention=None args=None
    ```

    Тож handler бере слово з `command.args`, а `None` означає «слова немає». Сам фільтр `Command` ще й звіряє `mention` з іменем свого бота (`Command.validate_mention` у коді aiogram): команду, адресовану іншому боту в групі, він не пропустить.

## Текст: HTML, екранування, 4096 { #formatting }

`parse_mode=HTML` дозволяє лише теги з документації (`<b>`, `<i>`, `<a href>`, `<code>`, `<pre>`, `<blockquote>`…), а **всі** `<`, `>` і `&` поза тегом мають бути замінені на `&lt;`, `&gt;`, `&amp;`. Інакше Telegram відхиляє повідомлення з `400 can't parse entities` — і бот мовчить.

??? question "Подумай: Олена назвалась `<Олена & Co>`. Що побачить Telegram без `html.escape`?"
    Тег `<Олена`, якого немає в переліку, і голий `&`. Повідомлення не пройде: `400 can't parse entities`. Тому в простому Python ім'я йшло через `html.escape`.

Два способи — `html.escape` вручну або `aiogram.utils.formatting`, що взагалі не кладе розмітку в текст:

```text
--- 1. ім'я з < і &: html.escape або aiogram.utils.formatting
   sendMessage                        'Привіт, <b>&lt;Олена &amp; Co&gt;</b>!' parse_mode=HTML
   sendMessage                        'Привіт, <Олена & Co>!' entities=[('bold', 8, 12)]
```

У другому рядку текст чистий, а жирність задано окремо: **entities** — список «з якого символу, скільки символів, який стиль» (`bold`, з 8-го, 12 символів).

| | `html.escape` + `parse_mode=HTML` | `aiogram.utils.formatting` |
|---|---|---|
| як | `f"Привіт, <b>{html.escape(name, quote=False)}</b>!"` | `Text("Привіт, ", Bold(name), "!").as_kwargs()` |
| що йде в Telegram | розмітка в тексті | чистий текст + `entities` (зміщення й довжини) |
| ризик | забув `escape` в одному місці — `400` | розмітки в тексті немає, нічого екранувати |
| коли | шаблони, вже готовий HTML | текст, складений з чужих даних |

Обмеження тексту — **1–4096 символів після розбору розмітки**. Довгий список ріжуть на частини між рядками, а не кожні N символів: розріз посеред `<b>…</b>` чи `&amp;` дає дві невалідні частини. Як це зроблено в News Hub (`esc`, `link`, `split_message`) — [крок 9](../tutorials/09_telegram_bot/html_replies.md).

## Middleware: outer і inner { #middleware }

У простому Python спільну дію (журнал, ліміт) довелося б вставляти в кожну гілку `if`. **Middleware** — функція навколо handler, яка викликається для багатьох подій, як middleware у FastAPI. В aiogram їх два види, і різниця — **коли** вони спрацьовують. Демо ставить дві middleware `Trace`, що лише записують свою назву, і проганяє чотири повідомлення одного чату:

```text
--- 2. порядок: outer middleware → фільтри → inner middleware → handler
   'просто текст'                     ['outer']
   '/weather'                         ['outer', 'inner', 'handler unknown_command']
   '/subscribe'                       ['outer', 'inner', 'handler subscribe']
   'просто текст'                     ['outer', 'inner', 'handler got_word']
```

??? question "Подумай: перше й останнє повідомлення однакові — «просто текст». Чому перше не обробив ніхто, а останнє — `got_word`?"
    Між ними був `/subscribe` без слова: handler поставив чату стан «чекаю слово». Фільтр `Subscribe.waiting_word` у `got_word` пройшов лише тоді. Стан змінив, які фільтри проходять, — це FSM, [нижче](#fsm). Саме цього бракувало простому Python з update 44.

Покроково, ті самі чотири повідомлення:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph U1["1. «просто текст», стану немає"]
        direction LR
        a1["outer"] --> a2{"фільтри: жоден<br>handler не підійшов"} --> a3["inner не викликано<br>відповіді немає"]
    end
    subgraph U2["2. «/weather»"]
        direction LR
        b1["outer"] --> b2{"перший збіг:<br>F.text.startswith('/')"} --> b3["inner"] --> b4["unknown_command"]
    end
    subgraph U3["3. «/subscribe» без слова"]
        direction LR
        c1["outer → inner"] --> c2["subscribe: set_state<br>waiting_word"]
    end
    subgraph U4["4. «просто текст» у стані waiting_word"]
        direction LR
        d1["outer"] --> d2{"фільтр стану<br>пройшов"} --> d3["inner → got_word"]
    end
    U1 --> U2 --> U3 --> U4

    class a1,b1,c1,d1 step
    class a2,b2,d2 decision
    class a3 warning
    class b3,b4,c2,d3 success
```

| | `dp.message.outer_middleware(...)` | `dp.message.middleware(...)` |
|---|---|---|
| коли | для **кожного** повідомлення, до фільтрів | лише коли handler знайдено, перед ним |
| для чого | rate limit, журнал, відкинути все від заблокованих | сесія бази, залежності для handler |
| ціна | працює й для повідомлень, які ніхто не обробить | — |

Відповіді, які отримав чат за ці чотири повідомлення:

```text
   відповіді чату 2002                ['Невідома команда. /subscribe &lt;слово&gt;', 'Яке слово відстежувати?', 'Стежу за «просто текст»']
```

Те саме повідомлення «просто текст» спершу не обробив ніхто (лише `outer`), а після `/subscribe` — обробив `got_word`. Як News Hub кладе в `data` свою сесію бази на кожен update і чому rate limit — саме `outer` — [крок 9](../tutorials/09_telegram_bot/bot_structure.md#middlewares).

## FSM: діалог у кілька кроків { #fsm }

Команда без аргументу («/subscribe» — а яке слово?) — це діалог: бот питає, наступне повідомлення — відповідь. Але кожен update приходить окремо, і між двома update треба пам'ятати, на якому кроці користувач. Це **скінченний автомат** (FSM, finite state machine): у кожної пари «чат + користувач» є поточний стан, а handler може його змінити.

```python title="telegram_demo.py (фрагмент)"
class Subscribe(StatesGroup):
    waiting_word = State()


await state.set_state(Subscribe.waiting_word)       # у handler /subscribe
...
await state.clear()                                 # у got_word, після збереження
```

```text
--- 3. FSM: /subscribe без слова → стан → наступне повідомлення
   стан після /subscribe              Subscribe:waiting_word
   стан після «Бюджет»                None
   підписки 3003                      {'бюджет'}
   callback_data кнопки               unsub:бюджет
```

- **Сховище стану** — за замовчуванням `MemoryStorage`, у пам'яті процесу. Перезапуск — і всі діалоги забуто; два воркери — кожен зі своїм станом. На сервері — `RedisStorage` з `aiogram.fsm.storage.redis`.
- **Стан — на чат.** Тест `test_fsm_state_is_per_chat`: інший чат зі словом «ціни» не потрапляє в `got_word`.
- **Вихід з діалогу.** Користувач може передумати й надіслати `/news`. Без `state.clear()` на інших командах (або окремої `/cancel`) він застрягне.

У News Hub (з кроку 9) FSM є: «➕ Додати» в підписках, пошук, питання до AI, нова тема чи джерело — це діалоги `StatesGroup` з одним станом (`SubscribeForm.keyword`, `SearchForm.query` тощо в [`handlers.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/handlers.py)). Стани лежать у Redis (`RedisStorage` з `state_ttl`), тож переживають перезапуск і однакові для всіх процесів.

## Inline-кнопки і `callback_query` { #callbacks }

Після підписки бот показує під повідомленням кнопку «Відписатися» — це **inline-кнопка**. Кнопка не надсилає текст — натискання приходить окремим update `callback_query` з `callback_data`, яку задав бот (як update 46, який простий Python викинув). aiogram дає фабрику з префіксом і типізованими полями:

```python title="telegram_demo.py (фрагмент)"
class Unsubscribe(CallbackData, prefix="unsub"):
    word: str


InlineKeyboardButton(text="Відписатися", callback_data=Unsubscribe(word=word.casefold()).pack())

@router.callback_query(Unsubscribe.filter())
async def unsubscribe(query: CallbackQuery, callback_data: Unsubscribe) -> None:
    SUBSCRIPTIONS.get(query.from_user.id, set()).discard(callback_data.word)
    await query.answer(f"Відписано від «{callback_data.word}»")
```

`pack()` перетворює об'єкт на рядок `unsub:бюджет`, а фільтр `Unsubscribe.filter()` розбирає його назад в об'єкт `callback_data`.

```text
--- 4. натискання inline-кнопки → callback_query
   handler                            ['handler unsubscribe']
   виклик Bot API                     ('answerCallbackQuery', {'callback_query_id': 'cb9', 'text': 'Відписано від «бюджет»'})
   підписки 3003                      set()
   callback_data > 64 байтів          Resulted callback data is too long! len(…
```

??? question "Подумай: чому слово з 40 літер «б» не влазить у кнопку, якщо ліміт — 64?"
    Ліміт — 64 **байти**, а не символи. Кирилиця в UTF-8 — два байти на літеру: «unsub:» + 40 літер «б» — це 86 байтів, і `pack()` кидає `ValueError` ще до виклику Telegram.

- **`callback_data` — 1–64 байти.** Довгі дані — в базу, у кнопку — їхній id.
- **`callback_data` приходить від клієнта** — це вхідні дані, як тіло запиту. Перевіряй, що чат, з якого натиснули, має право на цю дію: `query.from_user.id`, а не id з `callback_data`.
- **`answer()` обов'язковий.** Без `answerCallbackQuery` клієнт Telegram показує на кнопці годинник.
- `callback_query` має бути в `allowed_updates`.

## Помилки Bot API: 429, 403, 400 { #errors }

У простому Python `send_message` нічого не повертав, і помилок Telegram ми б не побачили. aiogram перетворює відповідь `{"ok": false, …}` на виняток за кодом:

```text
--- 5. помилки Bot API → винятки aiogram
   429                                TelegramRetryAfter, retry_after=3
   403                                TelegramForbiddenError: Forbidden: bot was blocked by the user
   400                                TelegramBadRequest: Bad Request: can't parse entities
```

| Код | Виняток aiogram | Що означає | Дія |
|---|---|---|---|
| `429` | `TelegramRetryAfter` (`.retry_after`) | flood control | почекати `retry_after` секунд і повторити |
| `403` | `TelegramForbiddenError` | бот заблокований, вилучений з групи | більше не писати в цей чат: прибрати підписки |
| `400` | `TelegramBadRequest` | невірний запит: розмітка, довжина, чат | виправити код; повтор не допоможе |
| `401` | `TelegramUnauthorizedError` | невірний токен | зупинити бота, перевірити `BOT_TOKEN` |
| `409` | `TelegramConflictError` | `getUpdates` при встановленому webhook | `delete_webhook()` перед polling |
| `5xx` | `TelegramServerError` | збій Telegram | повтор з backoff |

Це та сама логіка, що й для LLM-провайдера: тимчасове (`429`, `5xx`) — повторити, слухаючись `retry_after`, як `Retry-After`; помилка нашого запиту (`400`, `401`) — не повторювати ([Помилки LLM: повтори](llm_reliability.md#retry)). `TelegramRetryAfter` перевіряється **першим**: aiogram дивиться на `parameters.retry_after` раніше за код. Ліміти, після яких приходить `429`, за [FAQ Telegram](https://core.telegram.org/bots/faq#my-bot-is-hitting-limits-how-do-i-avoid-this):

- в одному чаті — не частіше за одне повідомлення на секунду (короткі сплески можливі);
- у групі — не більше 20 повідомлень на хвилину;
- розсилка — не більше близько 30 повідомлень на секунду (більше — лише з платними розсилками).

??? question "Подумай: розсилка новини тисячі підписників. Що буде, якщо обгорнути `send_message` в `except Exception: pass`?"
    Чати, які заблокували бота (`403`), отримуватимуть спроби вічно, а повідомлення, на яке прийшов `429`, просто загубиться. Тому винятки ловлять окремо: `TelegramRetryAfter` — почекати й повторити, `TelegramForbiddenError` — прибрати підписки чату.

Розсилка підписникам з паузою, `retry_after` і прибиранням чатів після `403` — [крок 9](../tutorials/09_telegram_bot/subscriptions_notify.md#notify).

## Webhook у FastAPI: секрет і повтори { #webhook }

Тепер бот — частина вебзастосунку Дмитра: Telegram надсилає update на `POST /telegram/webhook`. Але адреса webhook публічна: `POST` на неї може надіслати будь-хто. `setWebhook(secret_token=…)` змушує Telegram додавати заголовок `X-Telegram-Bot-Api-Secret-Token` у кожен запит (1–256 символів `A-Z a-z 0-9 _ -`). Перевірка — перше, що робить endpoint:

```python title="telegram_demo.py (фрагмент)"
@app.post("/telegram/webhook")
async def webhook(request: Request, background: BackgroundTasks) -> dict[str, bool]:
    got = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(got.encode(), SECRET.encode()):        # порівняння за сталий час
        raise HTTPException(401, "неправильний секрет")
    try:
        update = Update.model_validate(await request.json(), context={"bot": bot})
    except ValueError as error:
        raise HTTPException(400, "це не update") from error
    if update.update_id in SEEN:                                     # Telegram повторює доставку
        return {"ok": True}
    SEEN.add(update.update_id)
    background.add_task(dp.feed_update, bot, update)                 # 200 одразу, обробка — після
    return {"ok": True}
```

```text
--- 6. webhook: секрет, повтор того самого update, обробка після відповіді
   без секрету                        401 {'detail': 'неправильний секрет'}
   чужий секрет                       401 {'detail': 'неправильний секрет'}
   правильний                         200 {'ok': True}
   той самий update_id                200 {'ok': True}
   не update                          400 {'detail': 'це не update'}
   sendMessage у чат 4004             1
```

??? question "Подумай: зазвичай у FastAPI тіло оголошують параметром з типом моделі, а секрет перевіряють залежністю. Чому тут `request.json()` вручну?"
    Бо FastAPI читає й розбирає тіло **до** виклику функції — і навіть до того, як дійде черга до залежності з перевіркою секрету. Перевірмо: endpoint `def webhook(update: UpdateIn)` з `dependencies=[Depends(check_secret)]`, а секрет — параметр `Annotated[str, Header()]` у `check_secret`. `python telegram_extra_demo.py`:

    ```text
    --- 2. секрет як залежність, update — параметр тіла: що FastAPI робить першим
       чужий секрет, тіло не JSON   422 [('json_invalid', 'JSON decode error')]; check_secret викликано: False
       чужий секрет, тіло JSON      401 неправильний секрет; check_secret викликано: True
    ```

    Чужий запит з поганим тілом отримав `422` з деталями розбору, а перевірку секрету навіть не викликано. Тому endpoint бере `Request`, спершу звіряє заголовок і лише потім розбирає тіло.

- **Порядок: секрет → розбір тіла.** Чужий запит не повинен навіть потрапити в парсер.
- **`hmac.compare_digest`**, а не `==`: час порівняння не підказує, скільки перших символів збіглося.
- **Повтор того самого `update_id` — `200`, а не помилка**: Telegram має перестати повторювати. Користувач отримав одну відповідь, а не дві (`sendMessage у чат 4004` — `1`).
- **`SEEN` у пам'яті — лише для прикладу.** З кількома воркерами чи після перезапуску — `SET NX` у Redis з TTL (update живуть на сервері Telegram до 24 годин).
- **`BackgroundTasks`** — обробка після відповіді. Якщо handler падає, Telegram про це не дізнається і не повторить — помилку видно лише в журналі.

Покроково, ті самі запити:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph W1["1. заголовок секрету"]
        direction LR
        a1{"compare_digest<br>збігся?"} -- ні --> a2["401<br>тіло не читаємо"]
    end
    subgraph W2["2. тіло → Update"]
        direction LR
        b1{"Update.model_validate<br>пройшов?"} -- ні --> b2["400 це не update"]
    end
    subgraph W3["3. повтор?"]
        direction LR
        c1{"update_id<br>у SEEN?"} -- так --> c2["200<br>нічого не робимо"]
    end
    subgraph W4["4. відповідь і обробка"]
        direction LR
        d1["200 одразу"] --> d2["feed_update у фоні<br>sendMessage 1 раз"]
    end
    W1 -- так --> W2
    W2 -- так --> W3
    W3 -- ні --> W4

    class a1,b1,c1 decision
    class a2,b2 error
    class c2 warning
    class d1 step
    class d2 success
```

Ця сама схема — секрет, `401`, `400`, обробка у фоні — у [кроці 9](../tutorials/09_telegram_bot/polling_webhook.md#webhook), а загальні правила для будь-якого webhook (підпис, захист від повтору, швидка відповідь) — у [Які бувають API: webhook](../01_http_and_rest/api_styles.md#webhook).

## Тести бота { #tests }

Update — це словник; відповідь бота — запис у `FakeTelegram.calls`. Тест проганяє update через справжній `Dispatcher`:

```python title="test_telegram.py (фрагмент)"
@pytest.mark.asyncio
async def test_user_name_is_escaped() -> None:
    bot, dp, session = build()
    await feed(dp, bot, message_update("/start", first_name="<script>"))
    assert session.calls[-1][1]["text"] == "Привіт, <b>&lt;script&gt;</b>!"


@pytest.mark.asyncio
async def test_forbidden_is_an_exception_not_a_silent_failure() -> None:
    bot, _, session = build()
    session.errors = [{"error_code": 403, "description": "Forbidden: bot was blocked by the user"}]
    with pytest.raises(TelegramForbiddenError):
        await bot.send_message(1, "x")
```

| Підхід | Що перевіряє | Чого не перевіряє |
|---|---|---|
| підмінена сесія (`FakeTelegram`) | handlers, фільтри, middleware, FSM, обробку винятків aiogram | HTTP-рівень: як aiogram кодує запит, тексти помилок Telegram |
| двійник Bot API як HTTP-сервер ([крок 9](../tutorials/09_telegram_bot/bot_structure.md#twin)) | ще й справжній HTTP aiogram, webhook наживо, правила HTML і 4096 | що Telegram поводиться так само, як двійник |
| справжній бот з тестовим токеном | усе | автоматично в CI — ні: мережа, ліміти, токен |

!!! tip "Інтерактивна схема"
    [Telegram-бот: підписка на слово і сповіщення про нову новину](../interactive/telegram_bot_flow.html){ target=_blank }

## У News Hub { #news-hub }

| Ідея сторінки | Де в коді | Розбір |
|---|---|---|
| `Bot`, `Dispatcher`, роутер з функції | `bot/factory.py`, `handlers.build_router()` | [крок 9](../tutorials/09_telegram_bot/bot_structure.md#parts) |
| outer — rate limit, inner — сесія бази | `bot/middlewares.py` | [крок 9](../tutorials/09_telegram_bot/bot_structure.md#middlewares) |
| адміни бота й ліміт `/scrape` | `security.py` (`AdminSettings.telegram_ids`), `handlers.cmd_scrape` (`LIMITS["scrape"]`) | [крок 9](../tutorials/09_telegram_bot/bot_structure.md#admin) |
| HTML: `esc`, `link`, розріз за рядками | `bot/formatting.py` | [крок 9](../tutorials/09_telegram_bot/html_replies.md) |
| `429` → `retry_after`, `403` → прибрати підписки | `notify.py` | [крок 9](../tutorials/09_telegram_bot/subscriptions_notify.md#notify) |
| polling для розробки, webhook у FastAPI | `bot/__main__.py`, `POST /api/telegram/webhook` | [крок 9](../tutorials/09_telegram_bot/polling_webhook.md) |
| секрет: 32–256 символів, `verify_secret_token` | `bot/settings.py`, `api.py` | [крок 9](../tutorials/09_telegram_bot/polling_webhook.md#settings) |
| двійник Bot API | `tests/telegram_twin.py` | [крок 9](../tutorials/09_telegram_bot/bot_structure.md#twin) |

FSM і inline-кнопки в News Hub є з кроку 9: діалоги на `StatesGroup` у `RedisStorage`, меню й гортання стрічки на `CallbackData` (`Nav`, `NewsPage`, `Unsub` та інші в [`keyboards.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/keyboards.py)). Чого немає і чому: журналу `update_id` — повторна доставка `/subscribe` нічого не зламає (`on_conflict_do_nothing` на парі чат + слово), а повторна `/news` лише надішле стрічку ще раз; реєстрація webhook передає `allowed_updates=allowed_updates(dp)` — лише ті види update, на які є handler (`message`, `callback_query`…).

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| ім'я чи заголовок у HTML без екранування | `400 can't parse entities`, бот мовчить | `html.escape` або `aiogram.utils.formatting` |
| розріз довгого тексту кожні 4096 символів | невалідний HTML у частинах | різати між рядками |
| `getUpdates` при встановленому webhook | `409 Conflict` | `delete_webhook()` перед polling |
| довга обробка до відповіді webhook | Telegram повторює update | `200` одразу, обробка у фоні |
| той самий `update_id` обробляється двічі | дві відповіді, подвійна підписка | журнал `update_id` або ідемпотентні handlers |
| webhook без `secret_token` | будь-хто надсилає «update» | секрет + `hmac.compare_digest` |
| update як параметр тіла, секрет — залежністю | чужий запит розбирається до перевірки секрету | спершу заголовок, потім `request.json()` |
| `except Exception` при розсилці | `403`-чати отримують спроби вічно, `429` губить повідомлення | `TelegramForbiddenError`, `TelegramRetryAfter` окремо |
| `F.text` вище за `Command(...)` | команди перехоплює «будь-який текст» | загальні handlers — останніми |
| аргумент команди через `removeprefix` | `/cmd@BotName слово` дає «@botname слово» | `CommandObject.args` |
| `MemoryStorage` FSM на сервері з кількома воркерами | стан діалогу губиться | `RedisStorage` |
| `callback_data` з довгим текстом | `ValueError` при `pack()` | у кнопку — id, дані — в базу |
| забули `callback_query` в `allowed_updates` | кнопки «не працюють» | перелічити всі потрібні типи |
| один `Router` у двох `Dispatcher` | помилка aiogram при підключенні | роутер з функції |

## Налагодження { #debugging }

- **Бот мовчить?** У журналі шукай `TelegramBadRequest`: найчастіше — розмітка (`can't parse entities`) або текст понад 4096 символів.
- **Webhook не доходить?** `getWebhookInfo` показує адресу, кількість update, що чекають (`pending_update_count`), і останню помилку доставки (`last_error_message`).
- **Чи дійшов update до handler?** Outer middleware з журналом показує кожне повідомлення; якщо outer бачить, а handler — ні, не підійшов жоден фільтр (або спрацював інший, вищий).
- **Стан FSM?** `dp.fsm.get_context(bot, chat_id=…, user_id=…).get_state()`.
- **Локально без публічної адреси** — polling; для webhook — тунель або двійник ([крок 9](../tutorials/09_telegram_bot/polling_webhook.md#webhook-run)).

## Безпека { #security }

- **Токен бота — секрет.** Він у шляху кожного запиту: стеж, щоб URL з токеном не потрапив у журнал. Витік — перевипусти токен у @BotFather.
- **Webhook — вхідні дані з інтернету:** секрет у заголовку, `hmac.compare_digest`, розбір через модель — і саме в такому порядку.
- **Усе від користувача — недовірене:** текст, ім'я, `callback_data`. Екранування на виході, перевірка прав на кожну дію.
- **Бот — ще один вхід у застосунок.** Правила «хто може змінювати» з API діють і тут — і записані в одному місці. У News Hub `/scrape` дозволено лише id з `BOT_ADMIN_IDS`. Цей список — частина тих самих `AdminSettings`, що й адмін API (`telegram_ids` у `security.py`): без `JWT_SECRET` і `ADMIN_PASSWORD_HASH` адміна немає й у боті. `BOT_ADMIN_IDS`, заданий без них, або нечисловий id зупиняють старт з `RuntimeError` ([крок 9](../tutorials/09_telegram_bot/bot_structure.md#admin), [було → стало](../08_security/authorization.md#news-hub-two-entries)).
- **Rate limit на користувача** — бот, що на кожне повідомлення викликає LLM, — це рахунок, який хтось інший може збільшити. Дорогі дії обмежують так само, як в API, а не лише загальним лімітом повідомлень. У News Hub загальний outer-ліміт — 20 повідомлень на хвилину, а `/scrape` додатково бере межу збору з `LIMITS["scrape"]` — ту саму, що й `POST /api/scrape*`. Лічильник — `rate:scrape:tg<id>`, понад межу бот відповідає «Забагато зборів: N за W с; спробуй через T с.».

## Питання { #questions }

1. Чим long polling відрізняється від звичайного опитування? Що задає `timeout` у `getUpdates`?
2. Як Telegram дізнається, що update оброблено, у polling і у webhook?
3. Чому webhook має відповідати `200` до обробки і що буде, якщо handler упаде після відповіді?
4. Чим outer middleware відрізняється від inner? Куди поставити rate limit і чому?
5. Чому `F.text` над `Command("news")` ламає команди?
6. Де зберігається стан FSM за замовчуванням і чим це погано на сервері?
7. Чому `callback_data` не можна довіряти і скільки в неї вміщається?
8. У чому різниця між `html.escape` + `parse_mode=HTML` і `aiogram.utils.formatting`?
9. Що робити з `TelegramRetryAfter`, а що — з `TelegramForbiddenError` під час розсилки?
10. Навіщо `hmac.compare_digest` для секрету webhook?
11. Чому webhook-endpoint не оголошує update параметром тіла?

??? success "Відповіді"

    1. Long polling тримає запит відкритим, доки не з'явиться update або не мине `timeout` секунд; звичайне опитування (`timeout=0`) відповідає одразу, і доводиться питати знову й знову.
    2. Polling — наступний `getUpdates` з `offset`, більшим за `update_id`. Webhook — відповідь `2xx`.
    3. Інакше Telegram вирішить, що доставка не вдалась, і повторить update. Падіння після відповіді Telegram не побачить і не повторить — помилку видно лише в журналі.
    4. Outer — для кожного update до фільтрів; inner — лише коли handler знайдено. Rate limit — в outer: рахувати треба й повідомлення, які ніхто не обробить.
    5. aiogram перевіряє handlers згори донизу; `/news` — теж текст, тож його перехопить перший handler.
    6. `MemoryStorage` — у пам'яті процесу: перезапуск усе забуває, кожен воркер має свій стан. На сервері — `RedisStorage`.
    7. Її надсилає клієнт — це вхідні дані, які можна підробити. 1–64 байти; кирилиця — два байти на літеру.
    8. Перше — розмітка в тексті, і кожне чуже значення треба екранувати. Друге — чистий текст і `entities` зі зміщеннями: екранувати нічого.
    9. `TelegramRetryAfter` — почекати `retry_after` секунд і повторити. `TelegramForbiddenError` — прибрати підписки чату й більше туди не писати.
    10. Звичайне `==` закінчується на першому розбіжному символі; за часом відповіді можна підбирати секрет посимвольно.
    11. FastAPI розбирає тіло до виклику функції й до залежності з перевіркою секрету: чужий запит з поганим JSON отримав би `422`, а секрет навіть не перевірено. Тому — спершу заголовок, потім `request.json()`.

## Що далі { #next }

[Claude Code у проєкті](ai_dev_tools.md) — останній розділ частини, і він про інше: не про те, що робить твій застосунок, а про інструмент розробника. Як AI-агент читає правила проєкту, що йому дозволено і як перевіряти його код тестами. На практиці — [крок 9](../tutorials/09_telegram_bot/index.md): бот News Hub з підписками, розсилкою й webhook.

**Джерела:** Telegram — [Bot API](https://core.telegram.org/bots/api) ([getUpdates](https://core.telegram.org/bots/api#getupdates), [setWebhook](https://core.telegram.org/bots/api#setwebhook), [Update](https://core.telegram.org/bots/api#update), [HTML style](https://core.telegram.org/bots/api#html-style), [Making requests](https://core.telegram.org/bots/api#making-requests)), [Bots FAQ](https://core.telegram.org/bots/faq), [Marvin's Marvellous Guide to All Things Webhook](https://core.telegram.org/bots/webhooks); aiogram 3 — [Dispatcher](https://docs.aiogram.dev/en/latest/dispatcher/dispatcher.html), [Router](https://docs.aiogram.dev/en/latest/dispatcher/router.html), [Middlewares](https://docs.aiogram.dev/en/latest/dispatcher/middlewares.html), [Finite State Machine](https://docs.aiogram.dev/en/latest/dispatcher/finite_state_machine/index.html), [Callback Data Factory](https://docs.aiogram.dev/en/latest/dispatcher/filters/callback_data.html), [Formatting](https://docs.aiogram.dev/en/latest/utils/formatting.html); FastAPI — [Using the Request Directly](https://fastapi.tiangolo.com/advanced/using-request-directly/); Python — [`hmac.compare_digest`](https://docs.python.org/3/library/hmac.html#hmac.compare_digest), [`html.escape`](https://docs.python.org/3/library/html.html#html.escape).
