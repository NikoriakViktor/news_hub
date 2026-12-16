# Крок 2. Перший API на FastAPI

> **Код кроку:** [`steps/02_fastapi_basics`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/02_fastapi_basics).
>
> **Передумови:** [Крок 1. Типи і Pydantic](../01_typing_pydantic/index.md) — є `parse_rbc_news` і модель `NewsItem`.

> **Що ти винесеш з цього кроку.** Ти перетвориш скрипт, який парсить новини, на сервіс. Будь-яка програма зможе попросити в нього новини по HTTP і отримати JSON. Ти побачиш, як FastAPI сам перевіряє запити, як ендпоінт отримує сховище, не створюючи його, і як API описує себе без жодного рядка документації, написаного вручну.
>
> **Як читати.** У кожному розділі є питання «Подумай». Спершу відповідай сам, хоч навмання, і лише потім розгортай відповідь. Відповіді підтверджені справжніми запусками коду кроку. Найкорисніше — помітити, де твоє передбачення розійшлося з запуском.

## Де ми зараз { #where }

Після кроку 1 агрегатор уміє **перевіряти** новини. `parse_rbc_news` перетворює HTML стрічки rbc.ua на сирі словники `RawNews`. `validate_news` пропускає їх через модель `NewsItem`: правильні йдуть далі, решта потрапляє в `rejected` разом з причинами.

Але все це живе всередині Python-процесу. Скористатися агрегатором може лише той, хто імпортує модуль `news_hub` у свій Python-код. Браузер, Postman, інша програма чи Telegram-бот (крок 9) до нього не дістануться.

## Історія: новини, яких ніхто не бачить { #problem }

Андрій пише мобільний застосунок і хоче показувати в ньому новини News Hub. Він питає: «Куди мені звертатися? Яка адреса?»

Адреси немає. Перевірені новини існують лише в пам'яті скрипта, поки той працює. Телефон Андрія не може «імпортувати модуль»: він уміє лише надсилати HTTP-запити.

??? question "Подумай: що саме має з'явитися, щоб Андрій отримав новини? Що мусить уміти ця річ, щоб нею можна було користуватися щодня?"
    Порівняй свій перелік з тим, що нижче. Якщо ти назвав лише «приймати запити й віддавати JSON» — це половина. Друга половина — те, що робить сервіс надійним і зручним для чужих людей.

Потрібен **сервіс**: програма, яка постійно працює, приймає HTTP-запити й відповідає JSON. І цей сервіс має:

- **перевіряти все, що приходить ззовні**, як `NewsItem` перевіряє дані з парсера. Андрій може надіслати `limit=0` чи `lang=en`, і це не повинно дійти до нашого коду;
- **описувати себе**: які адреси, які параметри, що повертає. Інакше клієнтам доведеться читати код;
- **не зупинятися, поки завантажує сторінки rbc.ua.** Якщо збір новин займає секунду, інші клієнти за цю секунду не повинні застигнути.

Ці три вимоги — план кроку. До кінця кроку ти виконаєш кожну і перевіриш запуском.

## Ідея на високому рівні: віконце видачі { #idea }

Уяви, що скрипт — це кухар, який готує вдома. Страви смачні, але скуштувати їх може лише той, хто зайде до нього на кухню.

API — це **ресторан з віконцем видачі**:

- є **меню** з адресами страв і правилами замовлення. У FastAPI це `/docs`, і воно друкується саме з коду;
- є **офіціант**, який перевіряє бланк замовлення, перш ніж нести його на кухню. «Порцій: 0» він поверне одразу, кухар цього навіть не побачить. У FastAPI це перевірка типів і код `422`;
- кухар **не бігає по продукти** під час кожного замовлення. Комора відкривається зранку, а кухар бере з неї, що треба. У FastAPI комору відкриває `lifespan`, а видає `Depends`;
- кухар **не стоїть над каструлею**, поки вода закипає: він ставить таймер і береться за інше замовлення. У FastAPI це `async def` і `await`.

Ця аналогія повернеться в кожному розділі кроку.

## Що додаємо { #what }

Кожна вимога з історії перетворюється на конкретну зміну в коді:

| Що | Де | Розділ |
|---|---|---|
| FastAPI-застосунок: `GET /api/news` з фільтрами, `/count`, `/stats`, `DELETE`, `/health` | `news_hub/api.py` | [FastAPI над `NewsItem`](fastapi_app.md) |
| сховище `NewsStore` і залежності `Depends`, `lifespan` | `news_hub/store.py`, `api.py` | [Сховище через `Depends`](depends_and_lifespan.md) |
| `POST /api/scrape` — збір новин за HTTP-запитом | `news_hub/api.py`, `scraper.py` | [Збір через API](scrape_endpoint.md) |
| опис API `/docs`, `/openapi.json`, колекція Postman | `postman/` | [OpenAPI і Postman](openapi_and_postman.md) |
| виміри: `async def` проти блокуючого коду | `examples/fastapi_demo` | [Async чи blocking](async_measurements.md) |

## Архітектура: було → стало { #architecture }

У кроці 1 News Hub був **бібліотекою**: твій код викликав його функції. У кроці 2 він стає **сервісом**: клієнт надсилає запит, а сервіс сам викликає потрібні функції.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px;

    subgraph OLD ["крок 1: бібліотека"]
        direction LR
        U0["твій код<br>import news_hub"] --> P0["parser.py<br>parse_rbc_news"] --> V0["models.py<br>validate_news"]
    end
    subgraph NEW ["крок 2: сервіс"]
        direction LR
        C["клієнт<br>браузер, Postman, httpx"] --> API["api.py<br>маршрути, ScrapeRequest"]
        API -- "Depends" --> ST["store.py<br>NewsStore"]
        API -- "Depends" --> SC["scraper.py<br>aiohttp, gather"]
        SC --> P["parser.py"]
        API --> V["models.py<br>NewsItem"]
        V --> ST
    end
    OLD --> NEW

    class U0,P0,V0 step
    class C,SC,P step
    class API warning
    class V decision
    class ST success
```

Три ідеї цієї схеми:

- **Шари.** Кожен файл знає лише своє. `api.py` знає HTTP (маршрути, коди, моделі запитів), `scraper.py` — мережу, `parser.py` — HTML, `models.py` — правила даних, `store.py` — зберігання. Крок 3 замінить лише `store.py`.
- **Залежності через `Depends`.** Ендпоінт не створює сховище і не вибирає скрапер, а отримує їх. Тому тест підмінює скрапер одним рядком.
- **Одна модель.** `NewsItem` перевіряє дані з парсера, описує відповідь API і схему в `/docs`.

??? question "Подумай: у кроці 3 новини переїдуть у базу даних. Які файли доведеться змінити, а які — ні?"
    Лише `store.py`. Ендпоінти в `api.py` не створюють сховище, а **отримують** його через `Depends` («дай мені сховище»). Їм байдуже, що це: словник у пам'яті чи база. Аби в нього були ті самі методи `find`, `add_many`, `count`.

    Та сама ідея дає ще одну перевагу вже зараз. Тест може підмінити скрапер одним рядком і не ходити в мережу. Як саме — у розділі [Сховище через `Depends`](depends_and_lifespan.md#tests).

??? question "Подумай: на схемі модель `NewsItem` стоїть посередині. Скільки різних ролей вона виконує в кроці 2?"
    Три, і всі — одна й та сама модель з кроку 1:

    1. перевіряє дані з парсера (`validate_news`);
    2. описує форму відповіді API (`response_model=list[NewsItem]`);
    3. стає схемою в `/docs`, яку бачить Андрій.

    Тому вони не можуть розійтися: змінив модель — змінилися всі три.

## Файли кроку { #files }

| Файл | Що в ньому | Новий? |
|---|---|---|
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_fastapi_basics/news_hub/api.py) | застосунок, залежності, `ScrapeRequest`, `ScrapeReport`, 6 ендпоінтів | новий |
| [`news_hub/store.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_fastapi_basics/news_hub/store.py) | `NewsStore` — новини в пам'яті, ключ — `url` | новий |
| [`news_hub/scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_fastapi_basics/news_hub/scraper.py) | `scrape_all_async`, `scrape_sequential` на aiohttp | новий |
| [`postman/news_hub.postman_collection.json`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_fastapi_basics/postman/news_hub.postman_collection.json) | 7 запитів з перевірками | новий |
| [`tests/test_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_fastapi_basics/tests/test_api.py) | 11 тестів API через `TestClient` | новий |
| `news_hub/models.py`, `parser.py`, `snapshot.py` | з кроку 1 | без змін |

## Порядок читання { #reading-order }

1. [FastAPI над `NewsItem`](fastapi_app.md) — перший застосунок, запуск, `422`.
2. [Сховище через `Depends` і `lifespan`](depends_and_lifespan.md) — звідки ендпоінт бере ресурси.
3. [Збір через API](scrape_endpoint.md) — тіло запиту, валідатор, живий збір.
4. [OpenAPI, `/docs` і Postman](openapi_and_postman.md) — опис API і перевірки запитів.
5. [Async чи blocking: виміри](async_measurements.md) — що блокує сервер і як це довести.
6. [Контрольна точка](checkpoint.md) — тести, практика, самоперевірка.

Теорія до кроку — [Частина III. Ядро FastAPI](../../03_fastapi_core/README.md) і [Частина IV. Async](../../04_async/README.md).

## Запуск { #run }

З папки кроку `steps/02_fastapi_basics`:

```bash
pip install -r requirements.txt
pytest -q                           # 23 passed
mypy --strict news_hub              # Success: no issues found in 7 source files
fastapi dev                          # → http://127.0.0.1:8000/docs
```

## Порівняння з кроком 1 { #diff }

```bash
git diff --no-index --stat steps/01_typing_pydantic steps/02_fastapi_basics
git diff --no-index steps/01_typing_pydantic/news_hub steps/02_fastapi_basics/news_hub
```

## Що далі { #next }

Наприкінці кроку в тебе буде робочий сервіс. Але в нього лишиться одна слабкість.

??? question "Подумай: ти зібрав 375 новин, а потім перезапустив сервер. Скільки новин покаже `GET /api/news/count`?"
    Нуль. Справжній запуск, до перезапуску і після:

    ```text
    {'count': 375}
    {'count': 0}
    ```

    `NewsStore` тримає новини у словнику в пам'яті процесу. Процес зупинився — пам'ять звільнилась.

Тому наступний крок — [Крок 3. База даних: SQLAlchemy і Alembic](../03_sqlalchemy_alembic/index.md): `NewsStore` у пам'яті зникає з кожним перезапуском сервера. Крок 3 замінить його на базу **з тими самими методами**, тож ендпоінти не зміняться.
