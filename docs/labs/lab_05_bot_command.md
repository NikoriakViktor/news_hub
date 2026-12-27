---
title: "aiogram: нова команда бота з даними з FastAPI"
description: "Як додати команду в телеграм бот на aiogram: чиста функція, ендпоінт FastAPI, метод клієнта, екран з екрануванням HTML, рядок у меню і тести."
---

# aiogram: нова команда бота з даними з FastAPI { #lab-05 }

**Коротко.** Нова команда бота складається з п'яти частин: функція, що рахує, ендпоінт API, метод клієнта, текст відповіді й обробник aiogram. Рахувати має сервер, а бот лише перевіряє аргумент і показує результат. Тоді ту саму відповідь отримає й застосунок. Слова від мовної моделі екрануй перед показом.

| | |
|---|---|
| Основа | [крок 9](../tutorials/09_telegram_bot/index.md) — `steps/09_telegram_bot` |
| Що тренує | бот як клієнт API: новий ендпоінт, метод `UserApi`, екран і команда aiogram; чиста функція окремо від Telegram і бази; екранування тексту від LLM; перевірка аргументу; тести-охоронці, що змушують ухвалити рішення |
| Складність | ★★☆ |
| Орієнтовний час | 2–3 години |

## Історія { #story }

Вечір, Олена відкриває бот News Hub, щоб за хвилину зрозуміти, що сьогодні сталося. `/digest` показує підсумки
новин, але щоб побачити **головні теми дня**, треба прочитати весь список. Олена пише боту «що в тренді?» і отримує
відповідь на питання до новин: розлогу й не про те.

А дані для відповіді вже є. Після аналізу LLM у кожної новини є до п'яти ключових слів (`NewsRow.keywords`). Якщо
порахувати, скільки новин згадують кожне слово, вийде список тем: «нбу — 3, інфляція — 2». З нього Олена могла б
одразу підписатися: `/subscribe нбу`.

Перше бажання — написати в handler бота SQL-запит і порахувати все там. Але в кроці 9 бот — **фронтенд** нашого
API: він не має свого SQL. У цій лабі ти пройдеш весь шлях нової можливості: від чистої функції через ендпоінт API
до команди в меню Telegram.

## Мета { #goal }

**Задача.** Олені потрібна команда, яка показує головні теми останніх новин. Рахувати теми має сервер: тоді
однакову відповідь отримають бот, Mini App і будь-який інший клієнт, і для всіх діятимуть ті самі перевірки й
ліміти API.

**Зміна.** П'ять частин, кожна у своєму шарі:

1. **Логіка** — чиста функція `top_keywords(keyword_lists, limit)` у `news_hub/analysis.py`. Вона нічого не знає ні
   про Telegram, ні про базу.
2. **API** — `GET /api/news/keywords?limit=N`: бере 50 останніх новин, лишає проаналізовані, рахує теми. LLM **не**
   викликає, лише читає базу.
3. **Клієнт** — метод `UserApi.top_keywords(limit)` у `news_hub/bot/client.py`.
4. **Екран** — `top_view(data)` у `news_hub/bot/views.py`: текст відповіді, кожне слово через `esc`.
5. **Команда** — `cmd_top` у `news_hub/bot/handlers.py`, псевдоніми `/top` і «теми» в `parsing.ALIASES`, рядок у
   меню (`COMMANDS`) і в `HELP`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph B1["1. бот: Act('top')"]
        direction LR
        A1["«/top 3»<br>або «теми 3»"] --> A2{"3 — число<br>від 1 до 10?"}
        A2 -->|ні| A3["Використання:<br>/top [1–10]"]
    end
    subgraph B2["2. клієнт: UserApi"]
        direction LR
        C1["GET /api/news/keywords<br>?limit=3"]
    end
    subgraph B3["3. API: news_keywords"]
        direction LR
        D1["repo.latest(50)<br>лише проаналізовані"] --> D2["top_keywords(…, 3)"]
    end
    subgraph B4["4. бот: top_view"]
        direction LR
        E1["esc(слово)<br>для кожної теми"] --> E2["🔥 Теми…<br>у Telegram"]
    end
    A2 -->|так| B2
    B2 --> B3 --> B4

    class A1,C1,D1,D2,E1 step
    class A2 decision
    class A3 warning
    class E2 success
```

**Результат.**

```text
🔥 Теми останніх новин (проаналізовано 3)
1. «нбу» — 3
2. «інфляція» — 2
3. «ставка» — 1

Стежити за темою: /subscribe <слово>
```

**Правило.** Логіку пиши чистою функцією і тестуй окремо. Рахує сервер, бот лише перевіряє аргумент і показує
відповідь. Усе, що прийшло ззовні, екрануй: ключові слова написала модель, тож для бота це такий самий зовнішній
текст, як ім'я користувача чи заголовок.

## Звідки починаємо { #start }

```bash
cp -r steps/09_telegram_bot lab_05 && cd lab_05
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q
```

```text
600 passed, 2 deselected in 41.87s
```

Перечитай, як влаштований бот кроку 9:

- [Бот — клієнт нашого API](../tutorials/09_telegram_bot/bot_structure.md#client) і
  [`news_hub/bot/client.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/client.py)
  (`UserApi.stats` — найпростіший метод-зразок);
- [Одна дія — команда, кнопка або слово](../tutorials/09_telegram_bot/bot_structure.md#parsing) і
  [`news_hub/bot/parsing.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/parsing.py)
  (`ALIASES`);
- [`news_hub/bot/handlers.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/handlers.py)
  (`cmd_news`, `build_router`: порядок реєстрації) і
  [`news_hub/bot/views.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/views.py)
  (`stats_view`, `HELP`);
- [HTML у відповідях бота](../tutorials/09_telegram_bot/html_replies.md#escape) (`esc`) і двійник Telegram
  ([«Telegram» без Telegram](../tutorials/09_telegram_bot/bot_structure.md#twin)).

## Вимоги { #requirements }

1. **`top_keywords(keyword_lists: list[list[str]], limit: int) -> list[tuple[str, int]]`** (`news_hub/analysis.py`):
    - слова порівнюються без регістру й без пробілів по краях (`strip().casefold()`) і повертаються в цьому вигляді;
    - одна новина дає слову не більше одного голосу, навіть якщо модель повторила його двічі;
    - порожні слова пропускаються;
    - порядок: більше новин вище; при рівності — за абеткою, щоб відповідь не залежала від порядку рядків у базі.
2. **`GET /api/news/keywords`** (`news_hub/api.py`, тег `news`):
    - `limit: Annotated[int, Query(ge=1, le=10)] = 5`;
    - відповідь `{"analyzed": K, "keywords": [{"keyword": "нбу", "count": 3}, …]}`, де `K` — скільки з 50 останніх
      новин (`NewsRepository.latest(50)`) уже проаналізовано (`analyzed_at is not None`);
    - публічний (лише читає базу, як `GET /api/news/stats`) і оголошений **до** `/api/news/{news_id}`.
3. **Клієнт.** `UserApi.top_keywords(limit)` повертає модель `TopKeywords` з `client.py` (поля — лише ті, що бот
   читає).
4. **Екран.** `top_view(data)`:
    - немає жодної теми → `Ще немає проаналізованих новин — спершу /digest.`;
    - інакше перший рядок `🔥 <b>Теми</b> останніх новин (проаналізовано K)`, далі `місце. «слово» — кількість`,
      порожній рядок і підказка `Стежити за темою: /subscribe &lt;слово&gt;`. Кожне слово — через `esc`.
5. **Команда.** `/top [N]`: `N` від 1 до 10, за замовчуванням 5. Будь-що інше (`0`, `11`, `багато`, `²`) дає
   `Використання: /top [1–10]` без запиту до API. Слово «теми 3» працює так само, як `/top 3`.
6. **Реєстрація:** `"/top"` і `"теми"` в `ALIASES` (з аргументом), `Act("top")` у `build_router` **до**
   `F.text`, `BotCommand(command="top", …)` у `COMMANDS`, згадка `/top [N]` у `HELP`.
7. **Наявні тести** змінюються рівно в двох місцях, і обидва — тести-охоронці переліку ендпоінтів:
   `PUBLIC` у `tests/integration/test_admin_api.py` і множина шляхів у `test_openapi_lists_endpoints`
   (`tests/integration/test_api.py`). Новий публічний ендпоінт — свідоме рішення, і ці тести мають про нього знати.

## Критерії приймання { #acceptance }

```python title="tests/unit/test_top_keywords.py"
"""Лаба 5: підрахунок тем для /top — чиста функція, без бази й Telegram."""
from news_hub.analysis import top_keywords


def test_counts_case_insensitively_once_per_news() -> None:
    lists = [["НБУ", "облікова ставка"], ["нбу", "НБУ", "інфляція"], [" Інфляція ", "НБУ"], []]
    assert top_keywords(lists, 5) == [("нбу", 3), ("інфляція", 2), ("облікова ставка", 1)]


def test_ties_alphabetical_and_limit() -> None:
    lists = [["б", "в"], ["а", "в"], ["а", "б"]]
    assert top_keywords(lists, 2) == [("а", 2), ("б", 2)]


def test_blank_keywords_are_ignored() -> None:
    assert top_keywords([["", "  "], ["бюджет"]], 5) == [("бюджет", 1)]
```

```python title="tests/integration/test_bot_top.py"
"""Лаба 5: /top — теми останніх новин. API рахує (GET /api/news/keywords), бот лише показує."""
import httpx
import pytest

from news_hub.analysis import NewsAnalysis
from news_hub.bot.factory import COMMANDS
from news_hub.models import NewsItem
from news_hub.repository import NewsRepository

from .conftest import BotHarness

pytestmark = pytest.mark.asyncio

NO_TOPICS = ["Ще немає проаналізованих новин — спершу /digest."]


async def add_analyzed(telegram: BotHarness, *keyword_lists: list[str], plain: int = 0) -> None:
    """Новини з аналізом (ключові слова — як від LLM) і `plain` новин без аналізу."""
    async with telegram.factory() as session:
        repo = NewsRepository(session)
        for number, keywords in enumerate(keyword_lists, 1):
            row = await repo.create(NewsItem.model_validate(
                {"title": f"Проаналізована новина номер {number}", "url": f"https://www.rbc.ua/ukr/news/a-{number}.html"}))
            await repo.save_analysis(row, NewsAnalysis(summary="Підсумок новини.", category="Економіка",
                                                       sentiment="нейтральна", keywords=keywords))
        for number in range(plain):
            await repo.create(NewsItem.model_validate(
                {"title": f"Новина без аналізу номер {number}", "url": f"https://www.rbc.ua/ukr/news/p-{number}.html"}))
        await session.commit()


# --- API: рахує сервер -----------------------------------------------------------

async def test_api_counts_only_analyzed(telegram: BotHarness, aclient: httpx.AsyncClient) -> None:
    assert (await aclient.get("/api/news/keywords")).json() == {"analyzed": 0, "keywords": []}
    await add_analyzed(telegram, ["НБУ", "ставка"], ["нбу", "інфляція"], ["Інфляція", "НБУ"], plain=2)
    response = await aclient.get("/api/news/keywords", params={"limit": 2})
    assert response.status_code == 200
    assert response.json() == {"analyzed": 3, "keywords": [{"keyword": "нбу", "count": 3},
                                                           {"keyword": "інфляція", "count": 2}]}


@pytest.mark.parametrize("limit", ["0", "11", "багато"])
async def test_api_bad_limit_is_422_about_limit(aclient: httpx.AsyncClient, limit: str) -> None:
    response = await aclient.get("/api/news/keywords", params={"limit": limit})
    assert response.status_code == 422
    # помилка саме в limit, а не в news_id: маршрут оголошено до /api/news/{news_id}
    assert [error["loc"] for error in response.json()["detail"]] == [["query", "limit"]]


# --- бот: перевіряє аргумент і показує ----------------------------------------------

async def test_top_without_analysis(telegram: BotHarness) -> None:
    assert await telegram.say("/top") == NO_TOPICS
    await add_analyzed(telegram, plain=3)
    assert await telegram.say("/top") == NO_TOPICS


async def test_top_counts_and_orders(telegram: BotHarness) -> None:
    await add_analyzed(telegram, ["НБУ", "ставка"], ["нбу", "інфляція"], ["Інфляція", "НБУ"], plain=2)
    [reply] = await telegram.say("/top")
    assert reply.splitlines() == [
        "🔥 <b>Теми</b> останніх новин (проаналізовано 3)",
        "1. «нбу» — 3",
        "2. «інфляція» — 2",
        "3. «ставка» — 1",
        "",
        "Стежити за темою: /subscribe &lt;слово&gt;",
    ]
    [short] = await telegram.say("теми 1")                  # слово працює так само, як команда
    assert "1. «нбу» — 3" in short and "інфляція" not in short


async def test_keywords_from_llm_are_escaped(telegram: BotHarness) -> None:
    """Ключові слова написала модель — для бота це зовнішній текст. Двійник відкидає невалідний HTML."""
    await add_analyzed(telegram, ["<script>", "A&B"])
    [reply] = await telegram.say("/top")
    assert "«&lt;script&gt;» — 1" in reply and "«a&amp;b» — 1" in reply


@pytest.mark.parametrize("args", ["0", "11", "багато", "²"])
async def test_top_bad_argument(telegram: BotHarness, args: str) -> None:
    await add_analyzed(telegram, ["НБУ"])
    assert await telegram.say(f"/top {args}") == ["Використання: /top [1–10]"]


async def test_top_is_in_menu_and_help(telegram: BotHarness) -> None:
    assert "top" in [command.command for command in COMMANDS]
    [help_text] = await telegram.say("/help")
    assert "/top [N]" in help_text
```

Фікстури `telegram` і `aclient` — з `tests/integration/conftest.py` кроку 9: бот говорить з двійником Telegram, а
дані бере з того самого застосунку через `httpx.ASGITransport`, над тією самою тестовою базою.

**До змін.** Unit-тест не збирається (`top_keywords` немає):

```text
E   ImportError: cannot import name 'top_keywords' from 'news_hub.analysis' (…/news_hub/analysis.py)
=========================== short test summary info ============================
ERROR tests/unit/test_top_keywords.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
2 deselected, 1 error in 2.54s
```

Інтеграційний тест окремо (`pytest tests/integration/test_bot_top.py`) збирається, але всі 12 перевірок падають.
API на `/api/news/keywords` відповідає помилкою про `news_id`, а бот на `/top` — підказкою «не зрозумів»
(вивід скорочено):

```text
E       AssertionError: assert [['path', 'news_id']] == [['query', 'limit']]
E         At index 0 diff: '🤔 Не зрозумів «/top».\nСкористайся кнопками внизу або напиши, наприклад: «новини 5», «пошук бюджет» чи питання зі знаком «?» — «Що з курсом гривні?»' != 'Ще немає проаналізованих новин — спершу /digest.'
E       AssertionError: assert 'top' in ['start', 'news', 'digest', 'search', 'ask', 'subscriptions', ...]
12 failed in 2.44s
```

**Після коду, але до оновлення охоронців** (вимога 7):

```text
E         Extra items in the left set:
E         ('GET', '/api/news/keywords')
E         Extra items in the left set:
E         '/api/news/keywords'
FAILED tests/integration/test_admin_api.py::test_every_other_endpoint_requires_admin
FAILED tests/integration/test_admin_api.py::test_anonymous_gets_401[GET-/api/news/keywords]
FAILED tests/integration/test_api.py::test_openapi_lists_endpoints - Assertio...
3 failed, 613 passed, 2 deselected
```

**Після** еталонного розв'язку:

```text
$ pytest -q
615 passed, 2 deselected
$ mypy --strict news_hub
Success: no issues found in 43 source files
```

**Лаба готова, коли:**

- [ ] обидва файли тестів лежать у проєкті без змін і зелені разом з усіма тестами кроку;
- [ ] у наявних тестах змінено лише `PUBLIC` і множину шляхів OpenAPI, і ти можеш пояснити, чому вони **мали** впасти;
- [ ] у боті немає жодного SQL-запиту для `/top`: усе через `UserApi`;
- [ ] `mypy --strict news_hub` чистий.

## Подумай, перш ніж писати код { #think }

??? question "Подумай: чому не порахувати теми просто в handler бота, через `NewsRepository`?"
    Технічно можна: у процесі бота є доступ до бази. Але тоді в News Hub з'являться дві копії логіки «що таке тема
    дня»: у боті й (рано чи пізно) в Mini App. Вони розійдуться, а кеш, ліміти й перевірки API бота не торкнуться.
    У кроці 9 правило інше: бот — клієнт HTTP API, як Swagger чи Postman. Рахує сервер, бот лише перевіряє аргумент
    і малює екран. Тому лаба починається з ендпоінта, а не з handler.

??? question "Подумай: чому перевірка аргументу — `isdecimal()`, а не `isdigit()`?"
    Бо `isdigit()` пропускає символи, з яких `int()` не зробить числа. Запуск:

    ```python
    print("²".isdigit(), "²".isdecimal())
    int("²")
    ```

    ```text
    True False
    ValueError: invalid literal for int() with base 10: '²'
    ```

    З `isdigit()` повідомлення `/top ²` закінчилося б винятком у handler і відповіддю «Щось пішло не так». Тому в
    `test_top_bad_argument` є і `²`. Так само перевіряє аргумент `news_count` у `parsing.py`.

??? question "Подумай: слова прийшли з нашої ж бази. Навіщо їх екранувати?"
    У базу їх записала модель, а модель повторює те, що прочитала в заголовку. Якщо слово `<script>` потрапить у
    відповідь як є, Telegram відмовиться її розібрати. Двійник Telegram у тестах поводиться так само. Ось що бачить
    журнал, якщо прибрати `esc` з `top_view`:

    ```text
    aiogram.exceptions.TelegramBadRequest: Telegram server says - Bad Request: can't parse entities: unsupported start tag "script" at byte offset 52
    ```

    Користувач замість тем отримав би «😕 Щось пішло не так». Тому правило кроку 9: усе зовнішнє — через `esc`.

??? question "Подумай: чому для нового ендпоінта мусять змінитися старі тести?"
    `test_every_other_endpoint_requires_admin` перелічує **всі** ендпоінти без токена, `test_openapi_lists_endpoints` —
    всі шляхи API. Новий ендпоінт ламає обидва, і це добре: публічний ендпоінт з'являється лише тоді, коли хтось
    свідомо дописав його в `PUBLIC` з коментарем, чому без токена можна. Без таких тестів адмінський ендпоінт без
    `AdminDep` теж пройшов би непомітно.

## Підказки { #hints }

??? tip "Один голос від новини"

    Множина всередині циклу: `{k.strip().casefold() for k in keywords if k.strip()}`. Тоді `["нбу", "НБУ"]` в одній
    новині дає одне слово.

??? tip "Сортування з рівністю"

    `sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))`: мінус перед кількістю дає спадання, а друге поле
    розв'язує рівність за абеткою. Без другого поля порядок рівних тем залежав би від того, в якому порядку новини
    прийшли з бази.

??? tip "Де оголосити ендпоінт"

    Поруч з `GET /api/news/stats`, тобто вище за `@app.get("/api/news/{news_id}")`. Інакше `"keywords"` потрапить у
    `news_id: int`, і `test_api_bad_limit_is_422_about_limit` побачить `['path', 'news_id']` замість
    `['query', 'limit']`.

??? tip "Модель у клієнті — не та сама, що в API"

    `client.py` описує лише поля, які бот читає, і наслідує `Model` з `extra="ignore"`. Якщо API колись додасть поле,
    бот не зламається. Тому не імпортуй модель відповіді з `api.py`: бот залежить від контракту HTTP, а не від коду
    сервера.

??? tip "Команда, кнопка чи слово — одна дія"

    `Act("top")` спрацює і на `/top 3`, і на «теми 3», якщо в `ALIASES` є `"/top": ("top", True)` і
    `"теми": ("top", True)`. `True` означає «після слова може йти аргумент». Аргумент handler отримує в параметрі
    `args`.

## Підхід до розв'язку { #solution }

??? success "Підхід до розв'язку"

    `news_hub/analysis.py`:

    ```python
    def top_keywords(keyword_lists: list[list[str]], limit: int) -> list[tuple[str, int]]:
        """Скільки новин згадують кожне ключове слово: без регістру, одна новина — один голос."""
        counts: dict[str, int] = {}
        for keywords in keyword_lists:
            for keyword in {k.strip().casefold() for k in keywords if k.strip()}:
                counts[keyword] = counts.get(keyword, 0) + 1
        return sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:limit]
    ```

    `news_hub/api.py` (імпорт `top_keywords` з `.analysis`; блок — одразу після `news_stats`):

    ```python
    TOP_NEWS = 50                      # серед скількох останніх новин рахуємо теми


    class KeywordCount(BaseModel):
        keyword: str = Field(description="ключове слово аналізу LLM, малими літерами", examples=["нбу"])
        count: int = Field(description="у скількох новинах воно є", examples=[3])


    class TopKeywords(BaseModel):
        analyzed: int = Field(description=f"скільки з {TOP_NEWS} останніх новин уже проаналізовано", examples=[12])
        keywords: list[KeywordCount]


    @app.get("/api/news/keywords", response_model=TopKeywords, tags=["news"], summary="Головні теми",
             description=TOP_KEYWORDS_DOC)
    async def news_keywords(
        repo: RepoDep,
        limit: Annotated[int, Query(ge=1, le=10, description="скільки тем віддати")] = 5,
    ) -> TopKeywords:
        """Оголошено ДО `/api/news/{news_id}`: інакше «keywords» потрапив би в news_id і отримав 422."""
        analyzed = [row for row in await repo.latest(TOP_NEWS) if row.analyzed_at is not None]
        top = top_keywords([row.keywords or [] for row in analyzed], limit)
        return TopKeywords(analyzed=len(analyzed),
                           keywords=[KeywordCount(keyword=word, count=count) for word, count in top])
    ```

    `TOP_KEYWORDS_DOC` — опис для `/docs`, як у сусідніх ендпоінтів: що рахує, серед скількох новин, що повертає,
    коли аналізів ще немає.

    `news_hub/bot/client.py`:

    ```python
    class KeywordCount(Model):
        keyword: str
        count: int


    class TopKeywords(Model):
        analyzed: int
        keywords: list[KeywordCount]

    # у класі UserApi, поруч зі stats():
        async def top_keywords(self, limit: int) -> TopKeywords:
            return TopKeywords.model_validate(await self._call("GET", "/api/news/keywords", params={"limit": limit}))
    ```

    `news_hub/bot/views.py` (і `TopKeywords` в імпорті з `.client`):

    ```python
    NO_TOPICS = "Ще немає проаналізованих новин — спершу /digest."


    def top_view(data: TopKeywords) -> Screen:
        """«🔥 Теми»: ключові слова написала модель — для бота це зовнішній текст, тому esc."""
        if not data.keywords:
            return Screen(NO_TOPICS)
        lines = [f"🔥 <b>Теми</b> останніх новин (проаналізовано {data.analyzed})"]
        lines += [f"{place}. «{esc(item.keyword)}» — {item.count}" for place, item in enumerate(data.keywords, 1)]
        lines += ["", "Стежити за темою: /subscribe &lt;слово&gt;"]
        return Screen("\n".join(lines))
    ```

    У `HELP` останній рядок стає таким:

    ```python
        "/unsubscribe &lt;слово&gt;, /top [N] — головні теми останніх новин (до 10), /cancel — скасувати введення."
    ```

    `news_hub/bot/handlers.py` (`top_view` — в імпорті з `.views`):

    ```python
    TOP_DEFAULT, TOP_MAX = 5, 10           # скільки тем показати в /top


    async def cmd_top(message: Message, args: str, api: UserApi) -> None:
        """Теми останніх новин — GET /api/news/keywords. Бот лише перевіряє аргумент і показує відповідь."""
        count = TOP_DEFAULT
        if args:
            if not (args.isascii() and args.isdecimal()) or not 1 <= int(args) <= TOP_MAX:
                await message.answer(f"Використання: /top [1–{TOP_MAX}]")
                return
            count = int(args)
        await show(message, top_view(await api.top_keywords(count)))

    # build_router — серед дій, до F.text:
        router.message(Act("top"))(cmd_top)
    ```

    `news_hub/bot/parsing.py`, у `ALIASES`:

    ```python
        "/top": ("top", True), "теми": ("top", True),
    ```

    `news_hub/bot/factory.py`, у `COMMANDS`:

    ```python
        BotCommand(command="top", description="Головні теми останніх новин"),
    ```

    Охоронці — по одному рядку:

    ```diff title="tests/integration/test_admin_api.py"
         ("GET", "/api/news/stats"), ("GET", "/api/news/{news_id}"),
    +    ("GET", "/api/news/keywords"),                  # лаба 5: теми — лише читає базу, як /api/news/stats
    ```

    ```diff title="tests/integration/test_api.py"
    -                          "/api/news/{news_id}", "/api/news/search", "/api/scrape/jobs", "/api/scrape/jobs/{job_id}",
    +                          "/api/news/{news_id}", "/api/news/search", "/api/news/keywords", "/api/scrape/jobs", "/api/scrape/jobs/{job_id}",
    ```

    Помилки API (`429`, `503`…) окремо обробляти не треба: їх уже ловить `on_api_error` для всіх handlers.

## Що перевірити самому { #self-check }

- Прибери `esc` у `top_view` і запусти `pytest tests/integration/test_bot_top.py -k escaped`. Що побачив у журналі і
  що в цей час отримав би користувач?
- Зареєструй `Act("top")` **після** `router.message(F.text)(unknown)`. В еталонному прогоні падають 7 тестів: усі
  сценарії бота, крім меню й `/help`, а чотири перевірки API лишаються зеленими. Чому, і чому `/help` при цьому працює?
- Перенеси ендпоінт **нижче** за `/api/news/{news_id}`. В еталонному прогоні теж 7 червоних, але вже інших: чотири
  перевірки API і три сценарії бота, які до API звертаються. Чому `test_top_bad_argument` лишився зеленим?
- `/top` рахує теми серед 50 **останніх** новин, а не за останню добу. Що треба змінити в `NewsRepository`, щоб рахувати
  «за 24 години» (`scraped_at`), і чим це краще для користувача?
- `/api/news/stats` кешується в Redis, а `/api/news/keywords` — ні. Чи варто кешувати теми? Що тоді має скидати цей кеш?
- Слова «НБУ» і «Нацбанк» — одна тема, а `top_keywords` рахує їх окремо. Де таке об'єднання мало б жити: у промпті LLM,
  у `top_keywords` чи в окремому словнику синонімів? Що з цього можна покрити тестом без мережі?

**Офіційна документація:** [aiogram](https://docs.aiogram.dev/en/latest/) — обробники й роутери; [Telegram Bot API](https://core.telegram.org/bots/api) — усі методи бота.
