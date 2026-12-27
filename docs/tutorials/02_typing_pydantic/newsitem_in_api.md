---
title: "FastAPI і Pydantic: як замінити dict моделлю в API"
description: "Як перевести ендпоінти FastAPI зі словників на моделі Pydantic: response_model, перевірка перед збереженням, HttpUrl у тілі запиту, опис полів у /docs."
---

# FastAPI і Pydantic: як замінити dict моделлю в API

**Коротко.** Щоб перейти зі словників на модель, перевіряй дані перед збереженням, а в ендпоінті вкажи `response_model=list[NewsItem]`. Тоді `/docs` покаже поля, відповідь міститиме лише описане, а адреси в запиті перевірить `HttpUrl`. Адреси самих ендпоінтів при цьому не змінюються.

> Крок 2 · розділ 4 з 4. Код: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/api.py), [`news_hub/store.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/store.py).
> Теорія: [FastAPI response_model, статус коди й HTTPException](../../03_fastapi_core/responses_and_errors.md), [Тіло запиту](../../03_fastapi_core/request_body.md).

> **Що ти винесеш з цього розділу.** Ти підключиш модель `NewsItem` до сервісу з кроку 1 і побачиш, як закривається кожен з п'яти болів: брак відхилено з причиною, `KeyError` неможливий, `/docs` знає поля, мова береться з розібраного URL, а помилки тіла мають один формат. Ендпоінти й адреси при цьому не зміняться — зміниться лише те, що між ними тече.

## Задача { #task }

Пригадай п'ять скарг Тараса з [кроку 1](../01_fastapi_basics/pains.md). У нас уже є все, щоб їх закрити: модель `NewsItem` ([розділ 2](newsitem_model.md)) і `validate_news` ([розділ 3](trust_boundary.md)). Але поки що вони живуть окремо від сервісу: `GET /api/news` віддає ті самі словники.

??? question "Подумай: у яких місцях сервісу з кроку 1 мають з'явитися моделі? Назви хоча б три."
    1. **Між скрапером і сховищем** — `validate_news`: у сховище потрапляють лише `NewsItem`.
    2. **На виході `GET /api/news`** — `response_model=list[NewsItem]`: FastAPI знає форму відповіді.
    3. **У тілі `POST /api/scrape`** — `pages: list[HttpUrl]` з валідатором замість ручної перевірки.

    І ще дві дрібніші: звіт збору й статистика стають моделями `ScrapeReport` і `Stats` — щоб `/docs` описав і їх.

## Ідея: опис страви на тарілці { #idea }

У кроці 1 офіціант (FastAPI) бездоганно перевіряв **бланк замовлення**, але що кухар кладе на тарілку, не дивився. Тепер у кухні з'являється **опис страви**: які складники, у яких межах, що робити з браком.

- Брак не йде на тарілку, а відкладається з актом: «заголовок закороткий», «час 25:99». Це `validate_news` і `rejected`.
- Опис страви вивішено в меню: клієнт знає, що отримає, ще до замовлення. Це схема `NewsItem` у `/docs`.
- Офіціант звіряє тарілку з описом перед подачею. Це `response_model`: FastAPI перевіряє й фільтрує відповідь моделлю.

## Зміна 1: сховище тримає `NewsItem`, збір перевіряє { #store }

!!! tip "Інтерактивна схема"
    [Від HTML до NewsItem: перевірені новини і rejected](../../interactive/parser_validation_flow.html){ target=_blank }

Сховище тепер приймає лише моделі. Вгадувати нічого не треба: мова, джерело й категорія — поля моделі, виведені з розібраного URL ([`derive_from_url`](newsitem_model.md)).

```diff title="news_hub/store.py: крок 1 → крок 2"
-        self._items: dict[str, dict] = {}
+        self._items: dict[str, NewsItem] = {}
 ...
-                 if (not category or item["category"] == category)
-                 and (not source or guess_source(item) == source)
-                 and (not lang or guess_lang(item) == lang)]
+                 if (not category or item.category == category)
+                 and (not source or item.source == source)
+                 and (not lang or item.lang == lang)]
```

`guess_lang` і `guess_source` зникли. `item.category` замість `item["category"]` — це не лише інший запис: mypy знає, що поле є, і `KeyError` тут неможливий у принципі.

А в `scrape` між скрапером і сховищем стає межа довіри:

```python title="news_hub/api.py (фрагмент)"
    valid, rejected = validate_news(outcome.news)
    saved = store.add_many(valid)
    return ScrapeReport(
        source=request.source, mode=request.mode, total_time=outcome.total_time, pages=outcome.pages,
        news_found=len(outcome.news), news_valid=len(valid), news_saved=saved, news_total=store.count(),
        rejected=[f"{r.raw['url']}: {'; '.join(r.errors)}" for r in rejected[:5]],
    )
```

??? question "Подумай: той самий скрапер-підробка, що в кроці 1, «знайшов» бюджет, «Коротко» і новину з часом `25:99`. Що тепер скаже звіт і що побачить Тарас?"
    ```text
    {'news_found': 3, 'news_valid': 1, 'news_saved': 1, 'news_total': 1}
    https://www.rbc.ua/ukr/news/short-2.html: title: String should have at least 10 characters
    https://www.rbc.ua/ukr/news/bad-time-3.html: published_time: Input should be in a valid time format, hour value is outside expected range of 0-23
    {'title': 'Уряд затвердив новий бюджет на рік', 'url': 'https://www.rbc.ua/ukr/news/budget-1.html', 'source': 'rbc.ua', 'lang': 'uk', 'category': 'Новини', 'published_time': '10:30:00'}
    ```

    Знайдено три, перевірку пройшла одна. Дві відхилені — у звіті, кожна з адресою і точною причиною. Тарас отримав одну новину, і в неї є `source`, `lang`, `category` та справжній час `10:30:00`.

Звіт рахує окремо `news_found` і `news_valid`. Якщо завтра rbc.ua змінить верстку і парсер почне тягнути сміття, це буде видно одразу: `news_valid` різко менший за `news_found`, а в `rejected` — причина. Нічого не губиться мовчки.

## Зміна 2: `response_model` — відповідь з описом { #docs }

```diff title="news_hub/api.py: GET /api/news"
-@app.get("/api/news", tags=["news"], summary="Список новин", description=LIST_NEWS_DOC)
+@app.get("/api/news", response_model=list[NewsItem], tags=["news"], summary="Список новин", description=LIST_NEWS_DOC)
 async def list_news(
     ...
-) -> list[dict]:
+) -> list[NewsItem]:
```

Один рядок, а наслідків три:

1. **`/docs` знає поля.** Схема відповіді — посилання на `NewsItem`, а не «об'єкт з будь-якими полями».
2. **JSON будується за моделлю.** `HttpUrl` стає рядком, `time` — рядком `"HH:MM:SS"`, `None` — `null`.
3. **Відповідь перевіряється й фільтрується.** Якщо функція поверне щось, що не відповідає моделі, FastAPI не віддасть це клієнтові, а впаде з помилкою на сервері. Зайві поля, яких немає в моделі, у відповідь не потраплять.

??? question "Подумай: що тепер каже `/openapi.json` про відповідь `GET /api/news`? Порівняй з кроком 1: `{'type': 'array', 'items': {'type': 'object', 'additionalProperties': True}}`."
    ```text
    {'type': 'array', 'items': {'$ref': '#/components/schemas/NewsItem'}, 'title': 'Response List News Api News Get'}
    ['title', 'url', 'source', 'lang', 'category', 'published_time'] ['title', 'url', 'source', 'lang', 'category']
    ```

    Елемент масиву — посилання на схему `NewsItem`. У неї шість полів, з них п'ять обов'язкові: `published_time` може бути `null`. Тарас тепер знає з опису, що `category` є завжди, — і в кроці 1 саме цього знання йому бракувало.

У `/docs` це видно одразу. У розділі **Schemas** з'явилися `NewsItem`, `ScrapeReport`, `Stats` і `PageResult`:

![Swagger UI кроку 2: у Schemas — NewsItem, PageResult, ScrapeReport, ScrapeRequest, Stats](img/swagger_models.png)

А приклад відповіді `200` будується з моделі: замість `"additionalProp1": {}` з кроку 1 — новина з усіма полями.

![GET /api/news у Swagger UI кроку 2: відповідь з source, lang, category, published_time і приклад відповіді за моделлю NewsItem](img/swagger_models_try.png)

## Зміна 3: звіт і статистика — моделі { #report }

`POST /api/scrape` і `GET /api/news/stats` у кроці 1 повертали `dict`. Тепер у кожного своя модель з описами полів:

```python title="news_hub/api.py (фрагмент)"
class ScrapeReport(BaseModel):
    source: str = Field(description="live — сайт; snapshot — знімок")
    mode: str = Field(description="async — сторінки одночасно; sequential — по черзі")
    total_time: float = Field(description="скільки секунд тривав збір")
    pages: list[PageResult] = Field(description="кожна сторінка: час, кількість новин, помилка; для snapshot — []")
    news_found: int = Field(description="усього новин на сторінках (без дублікатів)")
    news_valid: int = Field(description="пройшли перевірку NewsItem")
    news_saved: int = Field(description="нових у сховищі")
    news_total: int = Field(description="у сховищі після збору")
    rejected: list[str] = Field(description="перші 5 причин відхилення")


class Stats(BaseModel):
    total: int = Field(description="усього новин", examples=[168])
    category: dict[str, int] = Field(description="категорія → кількість новин")
    lang: dict[str, int] = Field(description="мова → кількість новин")
    source: dict[str, int] = Field(description="джерело (домен) → кількість новин")
```

`Field(description=...)` потрапляє в `/docs` поруч з кожним полем. Тепер Тарасові не треба питати, що таке `news_valid`: опис стоїть у схемі.

??? question "Подумай: статистика знімка в кроці 1 казала `category: {'': 168}`. Що скаже тепер?"
    ```text
    {'total': 168, 'category': {'Новини': 168}, 'lang': {'ru': 138, 'uk': 30}, 'source': {'rbc.ua': 167, 'auto.rbc.ua': 1}}
    ```

    Категорія виведена з розділу в шляху (`/ukr/news/…` → «Новини»). У знімку всі новини з одного розділу, тож і категорія одна — але тепер вона справжня, а не порожній рядок.

??? question "Подумай: чому `rejected` у звіті — лише перші 5 причин, а не всі відхилені новини?"
    Звіт — відповідь на одну дію, і вона має лишатися маленькою. Якщо rbc.ua змінить верстку, відхиленими можуть стати всі 168 новин, і звіт перетвориться на мегабайт повторів однієї причини. П'яти досить, щоб побачити проблему; лічильники `news_found` і `news_valid` показують її масштаб.

## Зміна 4: `HttpUrl` у тілі замість ручної перевірки { #pages }

У кроці 1 адреси в `pages` перевіряв цикл з `urlsplit` і `HTTPException`. Тепер правило живе в моделі тіла:

```python title="news_hub/api.py (фрагмент)"
class ScrapeRequest(BaseModel):
    source: Literal["live", "snapshot"] = Field("live", description="live — сайт; snapshot — збережений знімок")
    mode: Literal["async", "sequential"] = Field("async", description="сторінки одночасно чи по черзі")
    pages: list[HttpUrl] | None = Field(None, max_length=20, description="порожньо — стандартний список сторінок")

    @field_validator("pages")
    @classmethod
    def only_rbc(cls, pages: list[HttpUrl] | None) -> list[HttpUrl] | None:
        for url in pages or []:
            if not (url.host or "").endswith("rbc.ua"):
                raise ValueError(f"сервер завантажує лише сторінки rbc.ua, а не {url.host}")
        return pages
```

- `list[HttpUrl]` — кожен елемент має бути справжньою адресою `http(s)://…`.
- `@field_validator("pages")` — наше правило для поля. Pydantic викликає його **після** перевірки типів; `ValueError` стає звичайною помилкою `422` з `loc`.

??? question "Подумай: ті самі три запити, що в кроці 1: `not a url`, `ftp://www.rbc.ua/x`, `https://example.com/admin`. Що відповість сервер тепер?"
    ```text
    422 ['body', 'pages', 0] Input should be a valid URL, relative URL without a base
    422 ['body', 'pages', 0] URL scheme should be 'http' or 'https'
    422 ['body', 'pages'] Value error, сервер завантажує лише сторінки rbc.ua, а не example.com
    ```

    Усі три — `422` в одному форматі, з `loc` аж до номера елемента списку. `ftp://` більше не доходить до скрапера: схему перевіряє тип `HttpUrl`. А `not a url` отримав правильне пояснення — «не адреса», а не «не rbc.ua». До валідатора `only_rbc` справа доходить лише для справжніх адрес.

## Болі кроку 1 — закрито { #closed }

| Біль кроку 1 | Що його закрило | Вивід зараз |
|---|---|---|
| сміття доходить до клієнта | `validate_news` між скрапером і сховищем | `news_valid: 1` з 3; дві причини в `rejected` |
| `KeyError` на відсутньому ключі | сховище тримає `NewsItem`; `RawNews` — mypy бачить пропущений ключ до запуску | фільтр `?category=Економіка` → `200` |
| `/docs` не знає полів | `response_model=list[NewsItem]`, `ScrapeReport`, `Stats` | `{'$ref': '#/components/schemas/NewsItem'}` |
| мова з шматка рядка | `derive_from_url`: `urlsplit` і перший сегмент шляху | `/rus/news/ukr/1.html` → `ru rbc.ua Новини` |
| ручна перевірка тіла | `list[HttpUrl]` + `@field_validator` | три помилки — один формат з `loc` |

Тести кроку 1 з назвою `test_pain_*` тут перевернуто: `test_docs_know_news_fields` перевіряє, що в схемі `NewsItem` є всі поля, а `test_lang_from_parsed_url_not_substring` — що адреса `/rus/news/ukr/1.html` дає `ru`.

## Правило { #rule }

!!! tip "Правило"
    Дані ззовні перевіряй моделлю один раз — на межі, до сховища. Відповідь описуй моделлю (`response_model`), тіло — моделлю з типами й валідаторами. Тоді `/docs`, перевірка і формат помилок береться з одного місця й не розходиться.

## Підсумок { #summary }

1. **`validate_news` між скрапером і сховищем** — у сховище потрапляють лише `NewsItem`; брак — у звіт з причиною.
2. **`response_model=list[NewsItem]`** — схема новини в `/docs`, JSON за моделлю, відповідь перевірена й відфільтрована.
3. **Звіт і статистика — моделі з `Field(description=...)`**: їх поля описано в `/docs`.
4. **`list[HttpUrl]` і `@field_validator` у тілі** замінюють ручну перевірку: один формат `422`, схема адреси перевірена.
5. **Ендпоінти й адреси не змінилися.** Змінилося те, що між ними тече: словники стали моделями.

## Перевір себе { #self-check }

1. Ти прибрав `response_model=list[NewsItem]`, але лишив анотацію `-> list[NewsItem]`. Що зміниться в `/docs`?
2. Звіт каже `news_found: 168, news_valid: 0`. Що сталося і де шукати причину?
3. Чому `ftp://www.rbc.ua/x` у кроці 1 доходив до скрапера, а тепер ні?
4. Чим `item.category` у сховищі кроку 2 надійніший за `item["category"]` у кроці 1, якщо значення однакове?

??? success "Відповіді"

    1. Нічого: якщо `response_model` не задано, FastAPI бере форму відповіді з анотації результату. Тут вони кажуть те саме.
    2. Усі новини відхилено — найімовірніше, сайт змінив верстку, і парсер тягне не те. Причини — у `rejected` звіту: перші п'ять скажуть, яке поле не проходить.
    3. У кроці 1 перевіряли лише домен, а схему — ні. Тип `HttpUrl` перевіряє і схему: дозволено лише `http` і `https`.
    4. `NewsItem` гарантує, що поле є, а mypy знає його тип. `item["category"]` на словнику без цього ключа — `KeyError` і `500` під час роботи.

**Далі:** [Контрольна точка](checkpoint.md) — перевір, що крок робочий, практика і чесний перелік того, чого Pydantic не вирішить.

**Офіційна документація:** [Response Model](https://fastapi.tiangolo.com/uk/tutorial/response-model/) — тип відповіді й фільтрація полів; [Pydantic: Models](https://pydantic.dev/docs/validation/latest/concepts/models/) — перевірка й серіалізація.
