# Збір через API: `POST /api/scrape`

> Крок 2 · розділ 3 з 5. Код: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_fastapi_basics/news_hub/api.py), [`news_hub/scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_fastapi_basics/news_hub/scraper.py).
> Теорія: [Маршрути, параметри і валідація → як перевіряється тіло](../../03_fastapi_core/routes_and_validation.md#inside).

> **Що ти винесеш з цього розділу.** Ти побачиш, як дані для дії приходять у **тілі** запиту і як Pydantic-модель перевіряє їх так само, як параметри рядка запиту. Ти напишеш власне правило перевірки (валідатор) і побачиш, чому воно — питання безпеки, а не лише зручності. А ще виміряєш, наскільки швидше завантажувати сторінки одночасно, а не по черзі.

## Задача { #task }

Після старту сервера сховище порожнє. Андрій хоче кнопку «оновити»: натиснув — агрегатор зібрав свіжі новини. Отже, агрегатор має збирати новини **за HTTP-запитом**, і з різними налаштуваннями:

- **звідки**: з живого сайту або зі збереженого знімка (сайт доступний не з кожної мережі);
- **як**: сторінки одночасно або по черзі;
- **що**: стандартний список сторінок або свій.

І звітувати, що вийшло: скільки знайдено, скільки пройшло перевірку, скільки нових, чому щось відхилено.

??? question "Подумай: це має бути `GET` чи `POST`? І куди класти налаштування: у рядок запиту (`?mode=async`) чи кудись інше?"
    `POST`. Запит **змінює** стан сервера: після нього в сховищі з'являються новини. `GET` за домовленістю лише читає, і браузер чи проксі можуть повторити його або закешувати.

    Налаштування — у **тіло** запиту, як JSON. Їх кілька, серед них список адрес. У рядку запиту це було б незручно (`?pages=...&pages=...`), і адреса з такими даними осідає в журналах. Тіло — природне місце для «бланка» з даними для дії.

## Ідея: бланк замовлення на окремому аркуші { #idea }

У [розділі 1](fastapi_app.md#idea) Андрій писав замовлення прямо на конверті: `?lang=uk&limit=2`. Для простих фільтрів цього досить.

Тепер замовлення складніше: «зберіть зі сайту, одночасно, ось ці сторінки». Таке пишуть на **окремому аркуші всередині конверта** — у тілі запиту. А офіціант (FastAPI) перевіряє аркуш за **шаблоном** — Pydantic-моделлю: які поля є, які значення допустимі, що за замовчуванням.

Одне поле шаблону потребує особливої уваги — `pages`, список адрес. Сервер піде за цими адресами сам. Це як дозволити гостеві написати в бланку адресу будь-якого складу, і кухар поїде туди по продукти. Ми повернемось до цього в розділі [Безпека](#ssrf).

## Зміна: тіло запиту — Pydantic-модель { #change }

Спершу дві моделі: що приходить (`ScrapeRequest`) і що повертаємо (`ScrapeReport`). Потім сам ендпоінт.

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


@app.post("/api/scrape", response_model=ScrapeReport, tags=["scrape"], summary="Зібрати новини", description=SCRAPE_DOC)
async def scrape(
    request: ScrapeRequest,
    store: StoreDep,
    scrapers: Annotated[dict[str, Scraper], Depends(get_scrapers)],
) -> ScrapeReport:
    """Завантажує сторінки (або знімок), перевіряє кожну новину моделлю `NewsItem`, зберігає нові."""
    if request.source == "snapshot":
        outcome = ScrapeOutcome(pages=[], news=load_snapshot(), total_time=0.0)
    else:
        pages = [str(url) for url in request.pages] if request.pages else None
        outcome = await scrapers[request.mode](pages)

    valid, rejected = validate_news(outcome.news)       # крок 1: нічого не губиться мовчки
    saved = store.add_many(valid)
    return ScrapeReport(
        source=request.source, mode=request.mode, total_time=outcome.total_time, pages=outcome.pages,
        news_found=len(outcome.news), news_valid=len(valid), news_saved=saved, news_total=store.count(),
        rejected=[f"{r.raw['url']}: {'; '.join(r.errors)}" for r in rejected[:5]],
    )
```

Розберемо `ScrapeRequest` поле за полем:

- `source: Literal["live", "snapshot"] = "live"` — лише два значення; не передав — збираємо з сайту.
- `mode: Literal["async", "sequential"] = "async"` — одночасно чи по черзі.
- `pages: list[HttpUrl] | None` — список адрес або нічого. `HttpUrl` перевіряє, що кожен елемент — справжня адреса `http(s)://…`. `max_length=20` — не більше 20 адрес: один запит не змусить сервер завантажувати тисячу сторінок.
- `description=...` — підказки, які потраплять у `/docs`.
- `@field_validator("pages")` — **валідатор**: наша власна перевірка поля `pages`. Pydantic викликає її після перевірки типів. Якщо функція кидає `ValueError`, поле вважається неправильним, а текст помилки потрапляє у відповідь `422`. `@classmethod` потрібен, бо валідатор працює ще до того, як об'єкт створено.

Тіло `scrape` читається як рецепт:

1. Якщо `source == "snapshot"` — беремо новини зі знімка, мережа не потрібна.
2. Інакше — перетворюємо адреси на рядки й викликаємо потрібний скрапер: `scrapers[request.mode]`. `await` — бо завантаження сторінок займає час, і поки воно йде, сервер обслуговує інших ([розділ 5](async_measurements.md)).
3. `validate_news` з кроку 1 ділить новини на перевірені й відхилені: нічого не губиться мовчки.
4. `store.add_many` зберігає перевірені й каже, скільки з них нових.
5. Повертаємо звіт `ScrapeReport`, а в `rejected` — перші 5 причин відхилення.

Як FastAPI розрізняє, звідки брати кожен параметр функції `scrape`:

| Параметр | Тип | Звідки |
|---|---|---|
| `request: ScrapeRequest` | Pydantic-модель | з **тіла** запиту (JSON) |
| `store: StoreDep` | `Annotated[..., Depends(...)]` | із залежності |
| `scrapers: Annotated[..., Depends(get_scrapers)]` | залежність | із залежності — тому тест її підміняє |
| `limit: int` у `list_news` | простий тип | з **рядка запиту** `?limit=5` |

Скрапер — теж залежність (`get_scrapers`), а не прямий виклик `scrape_all_async`. Саме тому тест з [попереднього розділу](depends_and_lifespan.md#tests) підміняє його й не ходить у мережу.

??? question "Подумай: у `ScrapeRequest` усі поля мають значення за замовчуванням. Що станеться, якщо надіслати `POST /api/scrape` зовсім без тіла?"
    `422`. Справжня відповідь:

    ```text
    422 {"detail":[{"type":"missing","loc":["body"],"msg":"Field required","input":null}]}
    ```

    Значення за замовчуванням мають **поля** моделі, а не саме тіло. Параметр `request: ScrapeRequest` не має значення за замовчуванням, тож тіло обов'язкове. Мінімальне тіло — порожній об'єкт `{}`: тоді всі поля беруть значення за замовчуванням (`live`, `async`, стандартні сторінки), і починається живий збір.

??? question "Подумай: клієнт надіслав ті самі дані, але як форму (`source=snapshot`), а не як JSON. Чи зрозуміє FastAPI?"
    Ні:

    ```text
    form: 422 {"detail":[{"type":"model_attributes_type","loc":["body"],"msg":"Input should be a valid dictionary or object to extract fields from","input":"source=snapshot"}]}
    ```

    Pydantic-модель у параметрі означає «тіло — JSON-об'єкт». Рядок `source=snapshot` — не об'єкт. У `httpx` JSON надсилають через `json=...`, а не `data=...`.

## Що відбувається під час запиту { #flow }

Простежимо один запит `POST /api/scrape {"mode": "async"}` від клієнта до звіту:

```mermaid
sequenceDiagram
    participant C as Клієнт (Postman, httpx)
    participant F as FastAPI
    participant S as scrape_all_async
    participant R as rbc.ua
    participant V as validate_news
    participant DB as NewsStore

    C->>F: POST /api/scrape {"mode": "async"}
    F->>F: JSON → ScrapeRequest (інакше 422)
    F->>S: pages = None → 7 стандартних сторінок
    par одночасно, asyncio.gather
        S->>R: GET /ukr/news/
        S->>R: GET /rus/news/
        S->>R: … ще 5 сторінок
    end
    R-->>S: HTML або помилка
    S-->>F: ScrapeOutcome: сирі новини + час кожної сторінки
    F->>V: list[RawNews]
    V-->>F: перевірені NewsItem + відхилені з причинами
    F->>DB: add_many(перевірені)
    DB-->>F: скільки нових
    F-->>C: 200 ScrapeReport
```

Зверни увагу на дві межі перевірки. Перша — на вході: JSON → `ScrapeRequest`. Тут FastAPI перевіряє **запит клієнта**. Друга — після скрапера: `validate_news`. Тут перевіряються **дані з чужого сайту**. Обом джерелам ми не довіряємо, і кожне проходить свою модель.

## Результат: знімок, повторний збір, чужий сайт { #result }

Спершу передбач, потім дивись. Чотири запити:

1. зібрати знімок двічі поспіль;
2. попросити сторінку з чужого сайту;
3. надіслати `"mode": "fast"`.

??? question "Подумай: що буде в `news_saved` удруге? І де — у `loc` — буде помилка для `mode`?"
    ```python
    api.post("/api/scrape", json={"source": "snapshot"})                 # перший збір: 168 нових
    again = api.post("/api/scrape", json={"source": "snapshot"}).json()
    print("вдруге:", {key: again[key] for key in ("news_found", "news_saved", "news_total")})

    response = api.post("/api/scrape", json={"pages": ["https://example.com/admin"]})
    print(response.status_code, response.json()["detail"][0]["msg"])

    response = api.post("/api/scrape", json={"mode": "fast"})
    print(response.status_code, response.json()["detail"][0]["loc"], response.json()["detail"][0]["msg"])
    ```

    ```text
    вдруге: {'news_found': 168, 'news_saved': 0, 'news_total': 168}
    422 Value error, сервер завантажує лише сторінки rbc.ua, а не example.com
    422 ['body', 'mode'] Input should be 'async' or 'sequential'
    ```

Що ми бачимо:

- Повторний збір не дублює новин (`news_saved: 0`): ключ сховища — `url`.
- Помилка валідатора `only_rbc` приходить у тому самому форматі `422`, що й помилки типів; `msg` починається з `Value error, …`.
- `loc` тепер `["body", "mode"]`: помилка в тілі запиту, а не в рядку запиту.

Повна відповідь на чужий сайт показує ще й `type` і `input`:

```json
{"detail":[{"type":"value_error","loc":["body","pages"],"msg":"Value error, сервер завантажує лише сторінки rbc.ua, а не example.com","input":["https://example.com/admin"],"ctx":{"error":{}}}]}
```

??? question "Подумай: у `pages` надіслали `['not a url']`. Де буде `loc` — `['body', 'pages']` чи точніше? І чи дійде справа до валідатора `only_rbc`?"
    Точніше: до номера елемента списку.

    ```text
    bad url: 422 ['body', 'pages', 0] Input should be a valid URL, relative URL without a base
    ```

    `0` — це індекс елемента в списку. До `only_rbc` справа не дійде: спершу Pydantic перевіряє тип `HttpUrl`, і рядок `not a url` падає вже на ньому. Валідатор отримує лише те, що пройшло перевірку типів.

??? question "Подумай: 21 адреса rbc.ua в `pages`. Усі правильні. Що відповість сервер?"
    ```text
    21 pages: 422 ['body', 'pages'] List should have at most 20 items after validation, not 21
    ```

    Спрацювало `max_length=20`. Кожна адреса окремо правильна, але список задовгий. Це захист від запиту, який змусив би сервер завантажувати сотні сторінок.

??? question "Подумай: Андрій перевіряє ендпоінт у браузері, вводячи адресу `/api/scrape`. Браузер надсилає `GET`. Що він побачить?"
    ```text
    GET scrape: 405 POST {"detail":"Method Not Allowed"}
    ```

    `405`: адреса є, але для `GET` маршруту немає. Заголовок `allow: POST` підказує, яким методом треба. `POST` з тілом зручно надіслати з `/docs`, Postman або `httpx` ([розділ 4](openapi_and_postman.md)).

## Живий збір { #live }

До цього ми збирали зі знімка. Тепер — з живого сайту.

`scraper.py` завантажує сторінки через `aiohttp` — асинхронну HTTP-бібліотеку: поки одна сторінка вантажиться, програма може чекати й на інші. У файлі дві функції:

- `scrape_all_async` — усі сторінки одночасно через `asyncio.gather`;
- `scrape_sequential` — по черзі, для порівняння.

Для кожної сторінки скрапер записує, коли почали й закінчили (секунди від старту), скільки новин і чи була помилка:

```python
report = api.post("/api/scrape", json={"pages": ["https://www.rbc.ua/ukr/news/"]}).json()
for page in report["pages"]:
    print(page["url"], "→ новин:", page["count"], "| помилка:", page["error"])
```

```text
https://www.rbc.ua/ukr/news/ → новин: 32 | помилка: None
```

Стрічка живе, тож число змінюється від запуску до запуску: 2026-12-09 той самий запит дав `новин: 28`.

??? question "Подумай: 7 сторінок, кожна вантажиться приблизно 0.15–0.3 с. Скільки займе збір одночасно (`async`) і по черзі (`sequential`)?"
    Одночасно — приблизно час **найповільнішої** сторінки. По черзі — **сума** всіх. Справжні запуски (час залежить від мережі):

    | Режим | `total_time` | Як ідуть сторінки |
    |---|---:|---|
    | `{"mode": "async"}` | 0.405 с | усі стартують у 0.0 с, найдовша закінчується в 0.405 с |
    | `{"mode": "sequential"}` | 1.582 с | кожна стартує, коли закінчилась попередня: 0.0 → 0.167 → 0.375 → … → 1.582 |

    Це запуск 2026-11-11. Повторний запуск 2026-12-09 дав те саме співвідношення: `async` — 0.304 с (усі сторінки стартували в 0.0 с), `sequential` — 1.003 с (0.0 → 0.142 → 0.319 → … → 1.002).

Разом — це час **найповільнішої** сторінки, по черзі — **сума** всіх. Чому так і де межа — [Частина IV. Async](../../04_async/README.md).

??? question "Подумай: rbc.ua відповів `403 Forbidden` — сторінкою з текстом «доступ заборонено». Що побачить у звіті Андрій: «0 новин» чи помилку?"
    Помилку. Сторінка з кодом помилки (`403`, `503`) — це помилка, а не «0 новин»: `fetch_one` викликає `resp.raise_for_status()`. Так звіт виглядав у середовищі, де rbc.ua відповідав `403`:

    ```text
    https://www.rbc.ua/ukr/news/ → новин: 0 | помилка: ClientResponseError: 403, message='Forbidden', url='https://www.rbc.ua/ukr/news/'
    ```

    У прототипі статус не перевірявся, і сторінку «403 Forbidden» він розбирав як стрічку без новин. Звіт казав би «0 новин», і ніхто б не здогадався чому. З перевіркою причину видно у звіті.

## Безпека: чому лише rbc.ua { #ssrf }

Обмеження `pages` сайтом rbc.ua — не формальність. Старий `ScrapeRequest` приймав будь-які URL: хто завгодно міг змусити сервер завантажити довільну адресу.

??? question "Подумай: чим небезпечно, що сервер завантажує будь-яку адресу, яку йому надіслали? Адже клієнт міг би завантажити її й сам."
    Не міг би. Сервер стоїть **в іншій мережі**, ніж клієнт. Він бачить адреси, недоступні ззовні: `http://localhost:…` (служби на тій самій машині), внутрішні сервіси компанії, службові адреси хмари з ключами доступу. Попросивши сервер «завантаж `http://localhost:…`», зловмисник руками сервера дістається туди, куди сам не має доступу.

Це **SSRF** (Server-Side Request Forgery, «підробка запиту від імені сервера»): атакувальник змушує сервер надіслати запит, який вигідний атакувальнику. Тому `only_rbc` пропускає лише сторінки rbc.ua.

!!! warning "Перевірка тут ще неповна"
    `host.endswith("rbc.ua")` пропускає й чужий домен `fakerbc.ua`:

    ```python
    >>> ScrapeRequest(pages=["https://fakerbc.ua/x"]).pages
    [HttpUrl('https://fakerbc.ua/x')]
    ```

    Цю діру знайдуть тести в [кроці 5](../05_api_testing/index.md), а повний захист від SSRF з'явиться в [кроці 8](../08_security/index.md). Спробуй до того часу сам сформулювати правильну перевірку.

## Правило { #rule }

!!! tip "Правило"
    Дані для дії — у тілі запиту як Pydantic-модель з `Literal`, обмеженнями й валідаторами. Ресурси й зовнішні сервіси (сховище, скрапер) — залежностями. Відповідь — модель-звіт: клієнт бачить, що зроблено і що відхилено.

## Підсумок { #summary }

1. **Параметр-модель Pydantic береться з тіла запиту (JSON)**, простий тип — з рядка запиту, `Depends` — із залежності.
2. **Помилки тіла мають `loc`, що починається з `"body"`**, аж до індексу елемента списку: `["body", "pages", 0]`.
3. **Валідатор (`@field_validator`) додає власне правило**; його `ValueError` приходить у тому самому форматі `422`.
4. **Одночасне завантаження триває як найповільніша сторінка, послідовне — як сума всіх.**
5. **Адреса, за якою піде сервер, — питання безпеки (SSRF).** Перевіряй домен, і перевіряй правильно.

## Перевір себе { #self-check }

1. Яким буде мінімальне тіло запиту, щоб зібрати новини з живого сайту з усіма налаштуваннями за замовчуванням?
2. `POST /api/scrape` з `{"source": "Snapshot"}` (з великої літери). Що поверне сервер?
3. Чому скрапер — залежність, а не прямий виклик `scrape_all_async`?
4. Запропонуй перевірку домену, яка пропускає `rbc.ua` і `www.rbc.ua`, але не `fakerbc.ua`.

??? success "Відповіді"

    1. `{}` — порожній JSON-об'єкт. Без тіла взагалі буде `422` з `loc: ["body"]`.
    2. `422`, `loc: ["body", "source"]`: `Literal` порівнює точно, `"Snapshot"` ≠ `"snapshot"`.
    3. Щоб тест міг підмінити його через `dependency_overrides` і не ходити в мережу.
    4. Наприклад: `host == "rbc.ua" or host.endswith(".rbc.ua")` — з крапкою перед піддоменом. Повну перевірку (зокрема куди насправді веде адреса) розбирає крок 8.

**Далі:** [OpenAPI, `/docs` і Postman](openapi_and_postman.md). Ендпоінтів уже шість, і в кожного свої параметри та тіло. Андрієві потрібен спосіб дізнатися про все це, не читаючи наш код.
