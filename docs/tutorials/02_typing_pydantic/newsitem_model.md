---
title: "Pydantic приклад: модель новини з валідаторами"
description: "Модель Pydantic на реальному прикладі: поля, Field, Literal, HttpUrl, field_validator, читання ValidationError, model_dump і JSON Schema для новини."
---

# Pydantic приклад: модель новини з валідаторами

**Коротко.** Опиши новину класом від `BaseModel`: тип кожного поля, межі через `Field`, дозволені значення через `Literal`, а складніші правила через `@field_validator`. Pydantic сам перетворить рядок `"14:19"` на час, а рядок адреси на `HttpUrl`. Якщо щось не так, одна помилка перелічить усі порушення.

> Крок 2 · розділ 2 з 4. Код: [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/models.py).
> Теорія: [Pydantic BaseModel: Field, model_validate і model_dump](../../02_typing_and_pydantic/pydantic_models.md), [Валідатори](../../02_typing_and_pydantic/validators.md), [URL і дати](../../02_typing_and_pydantic/special_types.md), [Pydantic ConfigDict](../../02_typing_and_pydantic/config_dict.md).

> **Що ти винесеш з цього розділу.** Ти побудуєш модель `NewsItem`: об'єкт новини, який **або перевірений, або не створений**. Ти знатимеш, як Pydantic перетворює рядок `"14:19"` на справжній час, як вивести мову й категорію з URL, як прочитати `ValidationError` і як перетворити модель на JSON.

## Історія: словник, який погоджується на все { #story }

У [попередньому розділі](type_hints_typeddict.md#runtime) ти побачив неприємну річ. Ось такий «`RawNews`» Python створює без жодного слова:

```text
<class 'dict'> 42 None
```

Заголовок — число `42`, адреса — `None`. `mypy` такого рядка не бачив, бо дані прийшли під час роботи. А далі по коду цей словник потрапить на дашборд, у базу, в Telegram-бот. І впаде десь там, далеко від місця, де з'явився.

Є й тихіші біди. Новина зі знімка має `"datetime": "14:19"` — це рядок, а не час: його не порівняєш з іншим часом і не візьмеш з нього годину без `int(...[:2])`. А `category` — порожня в усіх 168 новинах.

Потрібен об'єкт, у якого **не буває** поганого стану: або всі поля правильні, або об'єкта немає взагалі, і є пояснення чому. Наприкінці розділу ти перевіриш такий об'єкт на справжній новині й на навмисно зіпсованих даних — і [побачиш](#result), що він не пропускає жодної з трьох помилок.

## Ідея: бланк у віконці банку { #idea }

Уяви, що ти приносиш у банк заявку. Працівниця у віконці бере бланк і перевіряє його за правилами:

- **кожне поле на своєму місці** — прізвище в полі «прізвище», дата в полі «дата»;
- **значення має правильний вигляд** — дата справжня, а не «31 лютого», сума — число;
- **деякі поля вона заповнює сама** — наприклад, відділення, бо воно видно з печатки на конверті;
- якщо помилок кілька, вона **називає всі одразу**, а не відсилає тебе тричі по черзі;
- прийнятий бланк вона **запечатує**: після цього в ньому вже нічого не допишеш.

??? question "Подумай: що з цього списку вже вміє `RawNews` (`TypedDict`), а чого немає?"
    `RawNews` лише **описує** поля для `mypy`. Під час роботи він не робить нічого з цього списку: не перевіряє значення, нічого не заповнює, не збирає помилки, не «запечатує» об'єкт.

    Модель Pydantic робить усе п'ять. Тому наступний крок — перетворити опис на перевірку.

## Задача: що має гарантувати новина { #task }

`RawNews` описує форму новини для `mypy`, але під час роботи це звичайний словник: `{"title": 42, "url": None}` пройде без жодного слова. Потрібен об'єкт, який **або перевірений, або не створений**. Перекладемо «бланк» на мову полів новини:

- `title` — від 10 до 300 символів, без пробілів по краях;
- `url` — справжній URL і саме з rbc.ua;
- `source`, `lang`, `category` — заповнені, хоча в HTML їх немає (у знімку `category` порожня в усіх 168 новинах);
- `published_time` — справжній час або `None`, а не рядок `"14:19"` чи `""`;
- після перевірки об'єкт не можна випадково зіпсувати.

## Зміна: модель `NewsItem` { #change }

!!! tip "Інтерактивна схема"
    [Від HTML до NewsItem: перевірені новини і rejected](../../interactive/parser_validation_flow.html){ target=_blank }

**Pydantic** — бібліотека, яка перетворює анотації типів на **перевірку**. Ти пишеш клас-модель і описуєш у ньому поля та їхні типи. Коли ти створюєш об'єкт цього класу, Pydantic або перевіряє й приводить дані до потрібних типів, або кидає `ValidationError` з поясненням за полями.

«Приводить» — важливе слово. Pydantic не лише каже «так» чи «ні». Якщо поле має тип `time`, а прийшов рядок `"14:19"`, Pydantic розбере рядок і покладе в поле справжній `datetime.time(14, 19)`.

Будуватимемо модель по частинах. Кожен фрагмент нижче — дослівно з `news_hub/models.py`, а цілу модель ти побачиш [трохи далі](#full-model).

### Поля і їхні типи { #fields }

```python title="news_hub/models.py — поля NewsItem"
class NewsItem(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, frozen=True)

    title: str = Field(min_length=10, max_length=300)
    url: HttpUrl
    source: str                      # домен без www: rbc.ua, auto.rbc.ua
    lang: Literal["uk", "ru"]        # з першої частини шляху: /ukr/ або /rus/
    category: str                    # з розділу в шляху: /ukr/news/ → «Новини»
    published_time: time | None = None
```

Рядок за рядком:

1. **`class NewsItem(BaseModel)`** — модель Pydantic: звичайний клас, успадкований від `BaseModel`.
2. **`model_config = ConfigDict(...)`** — налаштування всієї моделі. `str_strip_whitespace=True` обрізає пробіли по краях **усіх** рядкових полів. `frozen=True` забороняє змінювати об'єкт після створення.
3. **`title: str = Field(min_length=10, max_length=300)`** — рядок, але з обмеженнями довжини. `Field(...)` — спосіб додати до поля правила, яких немає в самому типі.
4. **`url: HttpUrl`** — не просто рядок, а URL: Pydantic перевірить схему (`http`/`https`), домен і розбере адресу на частини.
5. **`source`, `category: str`** — звичайні рядки. Вони обов'язкові: значення за замовчуванням немає.
6. **`lang: Literal["uk", "ru"]`** — лише одне з двох значень.
7. **`published_time: time | None = None`** — час або `None`. `= None` робить поле необов'язковим: якщо його не передали, буде `None`.

??? question "Подумай: що Pydantic покладе в `published_time`, якщо передати рядок `"14:19"`? Рядок як є чи щось інше?"
    Справжній об'єкт часу:

    ```text
    datetime.time(14, 19)
    ```

    Pydantic **приводить** значення до типу поля. Тепер з нього можна взяти `.hour` без жодних `int(...[:2])`.

??? question "Подумай: заголовок `"   Коротко   "` має 13 символів разом з пробілами. Обмеження — щонайменше 10. Пройде він перевірку?"
    Ні:

    ```text
    title
      String should have at least 10 characters [type=string_too_short, input_value='   Коротко   ', input_type=str]
    ```

    `str_strip_whitespace=True` спершу обрізає пробіли, і лишається `"Коротко"` — 7 символів. Лише потім Pydantic перевіряє довжину. Зверни увагу: `input_value` у помилці показує те, що прийшло, з пробілами.

??? question "Подумай: що станеться, якщо передати `lang="en"`?"
    ```text
    1 validation error for NewsItem
    lang
      Input should be 'uk' or 'ru' [type=literal_error, input_value='en', input_type=str]
    ```

    `Literal` пропускає лише перелічені значення. Помилка ще й підказує, які саме дозволені.

### Словники `CATEGORIES` і `LANGS` { #dictionaries }

Мови й категорії в HTML немає, але вона є в URL: `/ukr/news/…`. Щоб перекласти частини шляху на зрозумілі значення, у модулі є два словники:

```python title="news_hub/models.py — словники"
# Розділ сайту в URL → назва категорії
CATEGORIES: dict[str, str] = {
    "news": "Новини", "economic": "Економіка", "economics": "Економіка",
    "politics": "Політика", "society": "Суспільство", "sport": "Спорт",
    "world": "Світ", "technology": "Технології",
}
LANGS: dict[str, Literal["uk", "ru"]] = {"ukr": "uk", "rus": "ru"}
```

Анотація `LANGS: dict[str, Literal["uk", "ru"]]` не випадкова. Вона каже `mypy`: значення в цьому словнику можуть бути лише `"uk"` або `"ru"` — ті самі, що в полі `lang`. Якщо хтось додасть сюди нову мову й забуде про поле, `mypy` помітить розбіжність (це завдання чекає на тебе в [Контрольній точці](checkpoint.md#modify)).

### Валідатор моделі: виводимо поля з URL { #derive }

Тепер найцікавіше. `source`, `lang`, `category` — обов'язкові поля. Але з HTML вони не приходять. Хтось має їх заповнити, як працівниця банку дописує відділення з печатки.

У Pydantic для цього є **валідатори** — твої функції, які Pydantic викликає під час перевірки. Валідатор моделі (`model_validator`) бачить усі дані разом. Режим `mode="before"` означає: виклич мене **до** того, як перевірятимеш поля, і дай мені сирі дані.

```python title="news_hub/models.py — derive_from_url"
    @model_validator(mode="before")
    @classmethod
    def derive_from_url(cls, data: Any) -> Any:
        """source, lang і category, яких немає в HTML, беремо з URL — розбираючи його, а не рядком."""
        if not isinstance(data, dict) or not isinstance(data.get("url"), str):
            return data
        parts = urlsplit(data["url"])
        path = [segment for segment in parts.path.split("/") if segment]
        derived: dict[str, Any] = {"source": (parts.hostname or "").removeprefix("www.")}
        if path and path[0] in LANGS:
            derived["lang"] = LANGS[path[0]]
        if len(path) > 1:
            derived["category"] = CATEGORIES.get(path[1], path[1].capitalize())
        return derived | {key: value for key, value in data.items() if value not in (None, "")}
```

Що відбувається, рядок за рядком:

1. **`if not isinstance(data, dict) ...: return data`** — якщо прийшло щось незвичне (не словник або без рядкового `url`), валідатор нічого не робить. Тоді звичайна перевірка полів сама скаже, що не так.
2. **`urlsplit(data["url"])`** — розбирає URL **за стандартом**: окремо домен (`hostname`) і шлях (`path`).
3. **`path = [...]`** — шлях `/rus/news/x.html` стає списком `['rus', 'news', 'x.html']`; порожні шматки між косими рисками відкидаються.
4. **`source`** — домен без `www.`: `www.rbc.ua` → `rbc.ua`, а `auto.rbc.ua` лишається `auto.rbc.ua`.
5. **`lang`** — перша частина шляху через `LANGS`: `rus` → `ru`, `ukr` → `uk`. Якщо мови немає в словнику, `lang` не виводиться.
6. **`category`** — друга частина шляху через `CATEGORIES`. Невідомий розділ — сам розділ з великої літери.
7. **`derived | {...}`** — об'єднання двох словників. Праворуч — те, що прийшло, але лише непорожні значення. Оператор `|` бере значення з правого словника, якщо ключ є в обох.

??? question "Подумай: чому `mode="before"`, а не `mode="after"` — тобто після перевірки полів?"
    На етапі перевірки полів `source`, `lang` і `category` ще немає. А вони обов'язкові. Тож перевірка полів зупинилася б з помилкою «Field required», і до валідатора `mode="after"` справа просто не дійшла б: модель без обов'язкових полів не створюється. Отже, виводити їх треба **раніше**.

??? question "Подумай: з HTML приходить `category=""`, а з URL виведено «Новини». Хто переможе? А якщо прийде непорожнє `category="Спорт"`?"
    Порожній рядок `""` відкидається ще до об'єднання (`value not in (None, "")`). Тож `category=""` з HTML не перекриває «Новини». З тієї ж причини `published_time=""` не потрапляє в модель, і поле отримує значення за замовчуванням `None`.

    А непорожнє значення має **пріоритет** над виведеним:

    ```text
    'Спорт'
    ```

    Те, що передали явно, перемагає. Але воно проходить ту саму перевірку типу: явне `lang="en"` дасть `literal_error`, як ти бачив вище.

??? question "Подумай: адреса `https://www.rbc.ua/ukr/kyiv/x.html`. Розділу `kyiv` немає в `CATEGORIES`. Яку категорію отримає новина?"
    ```text
    'Kyiv'
    ```

    `CATEGORIES.get(path[1], path[1].capitalize())`: відомий розділ — українська назва, невідомий — сам розділ з великої літери. Словник категорій узято з першого прототипу агрегатора.

### Валідатор поля: лише rbc.ua { #only-rbc }

Другий валідатор перевіряє одне поле — `url`:

```python title="news_hub/models.py — only_rbc"
    @field_validator("url")
    @classmethod
    def only_rbc(cls, url: HttpUrl) -> HttpUrl:
        if not (url.host or "").endswith("rbc.ua"):
            raise ValueError("очікуємо новину з rbc.ua")
        return url
```

`field_validator` без `mode` працює **після** перевірки типу поля. Щоб відхилити значення, валідатор кидає `ValueError` з поясненням. Щоб прийняти — повертає значення.

??? question "Подумай: у `only_rbc` параметр `url` — це ще рядок чи вже `HttpUrl`? Звідки в нього `.host`?"
    Уже `HttpUrl`. Валідатор поля за замовчуванням працює **після** перевірки типу. Тому рядок встиг стати об'єктом `HttpUrl`, а в нього є готовий атрибут `url.host`. Різати рядок руками не треба.

    А якщо рядок узагалі не URL, до `only_rbc` справа не дійде: помилку дасть сам тип `HttpUrl`. Наприклад, для `ftp://…`:

    ```text
    url
      URL scheme should be 'http' or 'https' [type=url_scheme, input_value='ftp://www.rbc.ua/ukr/news/x.html', input_type=str]
    ```

### Альтернативний конструктор `from_raw` { #from-raw }

Останній шматок — міст від `RawNews` до моделі:

```python title="news_hub/models.py — from_raw"
    @classmethod
    def from_raw(cls, raw: RawNews) -> "NewsItem":
        """Сирий рядок парсера → модель. Поле datetime зі стрічки — це лише «HH:MM»."""
        return cls.model_validate({"title": raw["title"], "url": raw["url"],
                                   "category": raw["category"], "published_time": raw["datetime"]})
```

`model_validate(словник)` — стандартний спосіб створити модель зі словника з перевіркою. `from_raw` — «альтернативний конструктор»: метод класу, який готує дані у формі, потрібній моделі.

??? question "Подумай: що `from_raw` робить з ключами `datetime` і `description` з `RawNews`?"
    `datetime` перейменовує на `published_time`: у моделі поле називається інакше, бо в ньому вже справжній час. `description` відкидає: у моделі такого поля немає, а в стрічці воно все одно завжди порожнє.

### Модель цілком { #full-model }

Тепер, коли ти знаєш кожну частину, ось модель повністю — так, як вона лежить у файлі:

```python title="news_hub/models.py — NewsItem"
# Розділ сайту в URL → назва категорії
CATEGORIES: dict[str, str] = {
    "news": "Новини", "economic": "Економіка", "economics": "Економіка",
    "politics": "Політика", "society": "Суспільство", "sport": "Спорт",
    "world": "Світ", "technology": "Технології",
}
LANGS: dict[str, Literal["uk", "ru"]] = {"ukr": "uk", "rus": "ru"}


class NewsItem(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, frozen=True)

    title: str = Field(min_length=10, max_length=300)
    url: HttpUrl
    source: str                      # домен без www: rbc.ua, auto.rbc.ua
    lang: Literal["uk", "ru"]        # з першої частини шляху: /ukr/ або /rus/
    category: str                    # з розділу в шляху: /ukr/news/ → «Новини»
    published_time: time | None = None

    @model_validator(mode="before")
    @classmethod
    def derive_from_url(cls, data: Any) -> Any:
        """source, lang і category, яких немає в HTML, беремо з URL — розбираючи його, а не рядком."""
        if not isinstance(data, dict) or not isinstance(data.get("url"), str):
            return data
        parts = urlsplit(data["url"])
        path = [segment for segment in parts.path.split("/") if segment]
        derived: dict[str, Any] = {"source": (parts.hostname or "").removeprefix("www.")}
        if path and path[0] in LANGS:
            derived["lang"] = LANGS[path[0]]
        if len(path) > 1:
            derived["category"] = CATEGORIES.get(path[1], path[1].capitalize())
        return derived | {key: value for key, value in data.items() if value not in (None, "")}

    @field_validator("url")
    @classmethod
    def only_rbc(cls, url: HttpUrl) -> HttpUrl:
        if not (url.host or "").endswith("rbc.ua"):
            raise ValueError("очікуємо новину з rbc.ua")
        return url

    @classmethod
    def from_raw(cls, raw: RawNews) -> "NewsItem":
        """Сирий рядок парсера → модель. Поле datetime зі стрічки — це лише «HH:MM»."""
        return cls.model_validate({"title": raw["title"], "url": raw["url"],
                                   "category": raw["category"], "published_time": raw["datetime"]})
```

Кожен інструмент і його роль у моделі:

| Інструмент | Що робить у `NewsItem` |
|---|---|
| анотація поля | тип і приведення: `"14:19"` → `time(14, 19)`, рядок → `HttpUrl` |
| `Field(min_length=10, max_length=300)` | обмеження значення |
| `Literal["uk", "ru"]` | лише дозволені значення |
| `field_validator("url")` | власне правило для одного поля — **після** перевірки типу: `url` уже `HttpUrl`, тож є `url.host` |
| `model_validator(mode="before")` | обробка **сирих** даних до перевірки полів: виводимо `source`, `lang`, `category` з URL |
| `str_strip_whitespace=True` | обрізати пробіли в усіх рядках |
| `frozen=True` | модель не можна змінити після створення |
| `@classmethod from_raw` | «альтернативний конструктор»: перейменовує `datetime` → `published_time`, відкидає `description` |

Три деталі, які легко пропустити:

- **`mode="before"`, а не `"after"`.** На етапі перевірки полів `source`, `lang` і `category` ще немає. Після перевірки (`mode="after"`) модель без обов'язкових полів просто не створилася б — отже, виводити їх треба раніше.
- **`derived | {…непорожні…}`.** Значення, що прийшли непорожніми, мають пріоритет над виведеними з URL. А порожній рядок `""` відкидається: `category=""` з HTML не перекриває «Новини», а `published_time=""` не потрапляє в модель — і поле отримує значення за замовчуванням `None`.
- **`CATEGORIES.get(path[1], path[1].capitalize())`.** Відомий розділ — українська назва, невідомий — сам розділ з великої літери: `/ukr/kyiv/…` → `Kyiv`. Словник категорій узято з першого прототипу агрегатора.

### Покроково: одна справжня новина { #walkthrough }

Як усе це працює разом — на справжній новині зі знімка, тій самій з піддомену `auto.rbc.ua`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. from_raw: RawNews → словник полів"]
        direction LR
        R1["url: auto.rbc.ua/rus/news/…<br>category: '' · datetime: '08:08'"] --> R2["title · url<br>category · published_time"]
    end
    subgraph S2 ["2. model_validator before: derive_from_url"]
        direction LR
        D1["urlsplit<br>host auto.rbc.ua · path rus/news"] --> D2["source auto.rbc.ua<br>lang ru · category Новини"] --> D3["порожні '' не перекривають<br>виведене"]
    end
    subgraph S3 ["3. поля: тип і обмеження"]
        direction LR
        F1["title: 10–300 символів"] --> F2["url: HttpUrl"] --> F3["lang: uk або ru"] --> F4["published_time<br>'08:08' → time(8, 8)"]
    end
    subgraph S4 ["4. field_validator after: only_rbc"]
        direction LR
        V1["url.host закінчується<br>на rbc.ua?"] --> V2["так"]
    end
    subgraph S5 ["5. результат"]
        direction LR
        OK["NewsItem, frozen<br>source auto.rbc.ua · Новини"]
    end
    S1 --> S2 --> S3 --> S4 --> S5

    class R1,R2,D1,F1,F2,F3,F4 step
    class D2,D3 warning
    class V1 decision
    class V2,OK success
```

```python
from news_hub.models import NewsItem
from news_hub.snapshot import load_snapshot

raw = [r for r in load_snapshot() if "auto." in r["url"]][0]
print(raw)
print(repr(NewsItem.from_raw(raw)))
```

??? question "Подумай: які `source`, `lang` і `category` отримає новина з `https://auto.rbc.ua/rus/news/…`? Пройди схему подумки."
    ```text
    {'title': 'Спека VS авто: як високі температури ламають вашу машину', 'url': 'https://auto.rbc.ua/rus/news/speka-pislya-holodiv-ryatuemo-vid-rizikiv-1778085857.html', 'category': '', 'description': '', 'datetime': '08:08'}
    NewsItem(title='Спека VS авто: як високі температури ламають вашу машину', url=HttpUrl('https://auto.rbc.ua/rus/news/speka-pislya-holodiv-ryatuemo-vid-rizikiv-1778085857.html'), source='auto.rbc.ua', lang='ru', category='Новини', published_time=datetime.time(8, 8))
    ```

    `source='auto.rbc.ua'` — піддомен збережено як є. `lang='ru'` — з `/rus/`. `category='Новини'` — з `/news/`. Рядок `'08:08'` став `datetime.time(8, 8)`.

Будь-яка помилка на кроках 3–4 додається до однієї `ValidationError`. Модель створюється, лише якщо помилок немає.

## Розгадка: справжня новина і зіпсовані дані { #result }

Повернімося до обіцянки з історії. Перевіримо модель на справжній новині зі знімка, на зіпсованих даних і на спробі змінити перевірений об'єкт:

```python
from pydantic import ValidationError

from news_hub.models import NewsItem
from news_hub.snapshot import load_snapshot

raw_news = load_snapshot()
item = NewsItem.from_raw(raw_news[1])
print(repr(item))
print(item.model_dump_json())

broken = {"title": "Коротко", "url": "https://example.com/ukr/news/x.html",
          "category": "", "description": "", "datetime": "25:99"}
try:
    NewsItem.from_raw(broken)
except ValidationError as error:
    print(error.error_count(), "помилки:")
    for e in error.errors():
        print("  ", e["loc"][0], "→", e["msg"])

try:
    item.title = "Інший заголовок новини"
except ValidationError as error:
    print("frozen →", error.errors()[0]["msg"])
```

`error.errors()` — список помилок, кожна — словник. У ньому `loc` (location) — де помилка, тобто ім'я поля, а `msg` — пояснення.

??? question "Подумай: у `broken` три проблеми — короткий заголовок, чужий домен і час `25:99`. Скільки помилок покаже `ValidationError`: першу чи всі три? І що станеться при спробі змінити `item.title`?"
    ```text
    NewsItem(title='У Путіна заявили, що вихід на мирну угоду з Україною "займе багато часу"', url=HttpUrl('https://www.rbc.ua/rus/news/putina-zayavili-shcho-vihid-mirnu-ugodu-ukrayinoyu-1778325455.html'), source='rbc.ua', lang='ru', category='Новини', published_time=datetime.time(14, 19))
    {"title":"У Путіна заявили, що вихід на мирну угоду з Україною \"займе багато часу\"","url":"https://www.rbc.ua/rus/news/putina-zayavili-shcho-vihid-mirnu-ugodu-ukrayinoyu-1778325455.html","source":"rbc.ua","lang":"ru","category":"Новини","published_time":"14:19:00"}
    3 помилки:
       title → String should have at least 10 characters
       url → Value error, очікуємо новину з rbc.ua
       published_time → Input should be in a valid time format, hour value is outside expected range of 0-23
    frozen → Instance is frozen
    ```

    Усі три, як у віконці банку.

Що показує цей запуск:

- `published_time` — справжній `datetime.time`, у JSON — `"14:19:00"`; `source`, `lang` і `category` Pydantic вивів з URL;
- одна `ValidationError` зібрала **всі** три помилки, а не лише першу — для клієнта API це список того, що виправити;
- помилка з `only_rbc` має префікс `Value error, …`: так Pydantic позначає `ValueError` з власного валідатора;
- `frozen=True`: перевірений об'єкт уже не зіпсуєш випадковим присвоєнням.

Ось і відповідь на історію: `{"title": 42, "url": None}` більше не дійде далі. Або всі поля правильні, або є `ValidationError` зі списком причин. Як читати `ValidationError` і показати її людині — [у теорії](../../02_typing_and_pydantic/validation_error.md#structure).

## `str_strip_whitespace` і `model_dump` { #dump }

Заголовок у HTML часто приходить з пробілами й переносами по краях. `str_strip_whitespace=True` обрізає їх у **всіх** рядкових полях до перевірки довжини.

А щоб віддати модель далі — у JSON, у базу, у шаблон, — її треба перетворити назад на словник чи рядок. Для цього є три методи сімейства `model_dump`.

```python
item = NewsItem.model_validate({"title": "   Уряд затвердив новий бюджет   ",
                                "url": "https://www.rbc.ua/ukr/news/budget-1.html", "published_time": "14:19"})
print(repr(item.title))
print(item.model_dump())
print(item.model_dump(mode="json"))
```

??? question "Подумай: у двох останніх рядках буде однаковий вивід? Чим може відрізнятися `url` і `published_time`?"
    ```text
    'Уряд затвердив новий бюджет'
    {'title': 'Уряд затвердив новий бюджет', 'url': HttpUrl('https://www.rbc.ua/ukr/news/budget-1.html'), 'source': 'rbc.ua', 'lang': 'uk', 'category': 'Новини', 'published_time': datetime.time(14, 19)}
    {'title': 'Уряд затвердив новий бюджет', 'url': 'https://www.rbc.ua/ukr/news/budget-1.html', 'source': 'rbc.ua', 'lang': 'uk', 'category': 'Новини', 'published_time': '14:19:00'}
    ```

    Пробіли обрізано. Звичайний `model_dump()` лишає Python-об'єкти: `HttpUrl(...)` і `datetime.time(14, 19)`. А `mode="json"` перетворює їх на рядки — типи, які розуміє JSON.

| Метод | Що повертає |
|---|---|
| `model_dump()` | словник з Python-об'єктами: `HttpUrl`, `datetime.time` |
| `model_dump(mode="json")` | словник лише з JSON-типами: рядки замість `HttpUrl` і `time` |
| `model_dump_json()` | одразу рядок JSON |

??? question "Подумай: що станеться, якщо передати результат звичайного `model_dump()` у `json.dumps`?"
    ```text
    TypeError: Object of type HttpUrl is not JSON serializable
    ```

    Модуль `json` не знає, що робити з `HttpUrl`. Тому `model_dump()` без `mode="json"` не можна просто передати в `json.dumps`. Використовуй `model_dump(mode="json")` або одразу `model_dump_json()`. Докладніше — [у теорії](../../02_typing_and_pydantic/pydantic_models.md#dump).

## JSON Schema: опис моделі для інших програм { #json-schema }

Модель знає все про свої поля. Цим знанням можна поділитися з програмами, які Python не читають. З моделі Pydantic будує **JSON Schema** — машинний опис полів і обмежень у форматі JSON. FastAPI вставить його у `/docs` і OpenAPI-схему ([FastAPI і Pydantic: як замінити dict моделлю в API](newsitem_in_api.md#docs)), а клієнт іншою мовою згенерує з нього свої класи:

```python
schema = NewsItem.model_json_schema()
print(schema["required"])
print(schema["properties"]["title"])
print(schema["properties"]["lang"])
print(schema["properties"]["published_time"])
```

??? question "Подумай: чи знатиме схема, що `url` має бути саме з rbc.ua? І чи будуть `source`, `lang`, `category` в списку обов'язкових?"
    ```text
    ['title', 'url', 'source', 'lang', 'category']
    {'maxLength': 300, 'minLength': 10, 'title': 'Title', 'type': 'string'}
    {'enum': ['uk', 'ru'], 'title': 'Lang', 'type': 'string'}
    {'anyOf': [{'format': 'time', 'type': 'string'}, {'type': 'null'}], 'default': None, 'title': 'Published Time'}
    ```

    Схема знає про `Field` (`minLength`, `maxLength`), `Literal` (`enum`) і `| None` (`anyOf` з `null`). Але вона **не знає** про `derive_from_url` і `only_rbc`: власні валідатори — це код, а не опис. Тому в схемі `source`, `lang`, `category` — обов'язкові, хоча `from_raw` їх не передає, а обмеження «лише rbc.ua» в ній немає.

## Пастки { #pitfalls }

### Випадок 1: «оновив» заморожену модель { #pitfall-copy }

`frozen=True` забороняє присвоєння. Але в моделі є метод `model_copy(update={...})`, який робить копію зі зміненими полями.

```python
item.model_copy(update={"title": "x", "lang": "en"})
```

??? question "Подумай: заголовок з одного символу і мова `en`. Копія створиться чи буде `ValidationError`?"
    Створиться:

    ```text
    NewsItem(title='x', url=HttpUrl('https://www.rbc.ua/ukr/news/x.html'), source='rbc.ua', lang='en', category='Новини', published_time=None)
    ```

    `model_copy` **не перевіряє** нові значення. Тепер у тебе «перевірена» модель з неможливим станом.

    **Правило:** щоб змінити новину, створи нову модель через `model_validate`, а не `model_copy(update=...)`.

### Випадок 2: мова, якої немає в `LANGS` { #pitfall-lang }

На rbc.ua є й англомовні сторінки: `https://www.rbc.ua/eng/news/x.html`.

??? question "Подумай: що станеться з такою новиною? `lang` стане `None`, `"en"` чи буде помилка?"
    ```text
    lang
      Field required [type=missing, input_value={'source': 'rbc.ua', 'cat...rbc.ua/eng/news/x.html'}, input_type=dict]
    ```

    `derive_from_url` знає лише `ukr` і `rus`, тож `lang` не виведено. А поле обов'язкове. Так і задумано: модель приймає лише `uk` і `ru`. Як розширити її — завдання в [Контрольній точці](checkpoint.md#modify).

## Підсумок і правило { #rule }

1. Модель Pydantic — об'єкт, який **або перевірений, або не створений**. Інших станів немає.
2. Pydantic не лише перевіряє, а й приводить: `"14:19"` стає `time`, рядок — `HttpUrl`.
3. Правила живуть у моделі: тип, `Field`, `Literal`, валідатори. `mode="before"` бачить сирі дані, валідатор поля — уже перевірене значення.
4. Одна `ValidationError` збирає **всі** помилки, і кожна має `loc` — де саме.
5. Щоб віддати модель назовні, використовуй `model_dump(mode="json")` або `model_dump_json()`; JSON Schema описує поля, але не твої валідатори.

!!! tip "Правило"
    Опиши правила даних у моделі — типами, `Field`, валідаторами, — а не `if`-ами там, де дані використовують. Тоді `NewsItem` або створюється перевіреним, або не створюється взагалі, а `ValidationError` одразу каже про **всі** порушення.

!!! tip "Поглиблено"
    Pydantic: [Models](https://docs.pydantic.dev/latest/concepts/models/), [Fields](https://docs.pydantic.dev/latest/concepts/fields/), [Validators](https://docs.pydantic.dev/latest/concepts/validators/), [JSON Schema](https://docs.pydantic.dev/latest/concepts/json_schema/). Pydantic-схеми в Django — глава книги [Django Ninja](https://nikoriak.dev/notes_chat_app/06_application_architecture/django_ninja_templates_full/).

## Перевір себе { #questions }

1. Новина приходить з `title="  Уряд  "`. Яку помилку і в якому полі ти побачиш?
2. Чому `only_rbc` може писати `url.host`, а не розбирати рядок?
3. Що повернуть `NewsItem.model_validate({"title": "Заголовок для перевірки", "url": "https://www.rbc.ua/ukr/economic/x.html"}).category` і `.lang`?
4. Колега пише `json.dumps(item.model_dump())`. Що станеться і як виправити?
5. Чому в JSON Schema немає правила «лише rbc.ua»?

??? success "Відповіді"

    1. `title: String should have at least 10 characters`: пробіли обрізано, лишилося «Уряд» — 4 символи.
    2. `field_validator` без `mode` працює після перевірки типу, тож `url` уже `HttpUrl` з готовим `host`.
    3. `category` — «Економіка» (з `CATEGORIES`), `lang` — `"uk"` (з `/ukr/`).
    4. `TypeError: Object of type HttpUrl is not JSON serializable`. Виправлення: `item.model_dump(mode="json")` або `item.model_dump_json()`.
    5. Бо `only_rbc` — код валідатора, а не опис поля. Схема знає лише про типи, `Field` і `Literal`.

## Довідка { #reference }

Копії таблиць з розділу для швидкого пошуку.

| Інструмент | Що робить у `NewsItem` |
|---|---|
| анотація поля | тип і приведення: `"14:19"` → `time(14, 19)`, рядок → `HttpUrl` |
| `Field(min_length=10, max_length=300)` | обмеження значення |
| `Literal["uk", "ru"]` | лише дозволені значення |
| `field_validator("url")` | власне правило для одного поля — **після** перевірки типу |
| `model_validator(mode="before")` | обробка **сирих** даних до перевірки полів |
| `str_strip_whitespace=True` | обрізати пробіли в усіх рядках |
| `frozen=True` | модель не можна змінити після створення |
| `@classmethod from_raw` | «альтернативний конструктор» |

| Метод | Що повертає |
|---|---|
| `model_dump()` | словник з Python-об'єктами: `HttpUrl`, `datetime.time` |
| `model_dump(mode="json")` | словник лише з JSON-типами |
| `model_dump_json()` | одразу рядок JSON |
| `model_json_schema()` | JSON Schema: поля, типи, `Field`, `Literal`; без власних валідаторів |
| `model_copy(update=...)` | копія зі зміненими полями — **без** перевірки |

Вивід у розділі перевірено 2026-12-09 на Pydantic 2.14. У повних текстах `ValidationError` Pydantic додає ще рядок `For further information visit https://errors.pydantic.dev/...`; тут його опущено.

## Що далі { #next }

`NewsItem` уміє перевірити **одну** новину. Але парсер повертає їх десятки, і серед них можуть бути погані. Природне наступне питання — що робити з тими, що не пройшли: [Валідація даних у Python: як відсіяти погані записи](trust_boundary.md).
