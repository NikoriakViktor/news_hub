# Крок 1. Типи і Pydantic

> **Код кроку:** [`steps/01_typing_pydantic`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/01_typing_pydantic).
>
> **Передумови:** функції, словники, класи й `@classmethod`, винятки, pytest; що таке клієнт, сервер і API — [Крок 0](../00_first_api/index.md). Код News Hub починається тут.

> **Що ти винесеш з цього кроку.** Ти візьмеш робочий, але «довірливий» парсер новин і навчиш проєкт не вірити даним на слово. Помилки в коді знаходитиме `mypy` ще до запуску. Помилки в даних зупинятиме модель Pydantic `NewsItem`. А погані новини не зникатимуть мовчки: ти бачитимеш кожну разом з причиною.
>
> **Як читати.** На сторінках є питання «Подумай». Спершу дай відповідь сам, хоч навмання, і лише потім розгорни підказку. Тримай код кроку відкритим поруч: кожен вивід у книзі отримано справжнім запуском, і ти можеш його повторити.

## Де ми зараз { #where }

Ця книга будує **новинний агрегатор** News Hub. Агрегатор — програма, яка збирає новини з сайтів в одне місце. Почнемо з парсера стрічки новин. За 12 кроків він обросте API, базою даних, кешем, підсумками від LLM, Telegram-ботом і Docker. Кожен наступний крок — рефакторинг попереднього: ми не переписуємо проєкт, а покращуємо той самий код.

Починаємо не з нуля. Є робочий стартовий парсер сайту rbc.ua — функція `parse_rbc_news(html) -> list[dict]`. Вона отримує HTML сторінки й повертає список словників. Жодної анотації типу в ній немає.

Як вона шукає новини? Спершу — контейнери новин на сторінці, тобто блоки з відомими CSS-класами. Якщо таких блоків немає, вона бере всі посилання, де в адресі є `/news/`, а в тексті — щось на кшталт «14:19 Заголовок». Кожна новина — словник з п'ятьма рядками: `title`, `url`, `category`, `description`, `datetime`.

Парсер уже зібрав 168 новин. Вони лежать у файлі `data/rbc_news_snapshot.json`.

!!! note "Звідки дані"
    Сайт `www.rbc.ua` доступний не з кожної мережі. Тому агрегатор працює на **знімку** — 168 новинах, які `parse_rbc_news` зібрала раніше. Код парсера той самий. Як запустити його на свіжій сторінці — у розділі [Запуск](#run).

## Проблема: словник нічого не обіцяє { #problem }

Уяви, що тобі дали цей список і попросили першу просту функцію: показати заголовок великими літерами. Ти пишеш `item["titel"].upper()` — з одруківкою, як це буває о другій ночі.

??? question "Подумай: коли саме ти дізнаєшся про одруківку `titel`? Коли зберігаєш файл, коли запускаєш програму чи коли виконання дійде до цього рядка?"
    Лише тоді, коли рядок справді виконається:

    ```text
    KeyError: 'titel'
    ```

    Словник не знає, які ключі «правильні». Для нього `titel` — такий самий ключ, як `title`, просто його немає. Тож помилка чекає на запуск. А запуск — це часто найгірший момент: робота, справжні дані, користувачі.

Одруківка — лише перша з бід. Ось що ще ховається в даних стрічки:

- ключ може бути з одруківкою: `item["titel"]` — це `KeyError` під час запуску, як ти щойно побачив;
- значення буває порожнім рядком: у знімку `category` і `description` порожні **в усіх** 168 новин;
- «дата» — це лише `"14:19"` або взагалі `""`;
- URL буває з чужого домену чи піддомену, і код, що «ріже» його як рядок, тихо помиляється.

??? question "Подумай: це одна проблема чи дві? Чим одруківка `titel` відрізняється від порожнього `datetime`?"
    Це **дві різні** проблеми.

    - Одруківка `titel` — помилка в **коді**. Її написав програміст. Вона є незалежно від того, які новини прийшли сьогодні.
    - Порожній `datetime` — особливість **даних**. Код може бути бездоганним, а сайт завтра віддасть щось нове.

    Тож потрібні дві речі: щоб помилки в коді знаходились **до** запуску, і щоб помилки в даних не проходили **далі** парсера.

## Ідея: склад, коректор і контролер { #idea }

Уяви склад, куди щодня приїжджають вантажівки з коробками.

- Перш ніж склад відкриється, **коректор** читає інструкції для працівників. Він помічає: «тут написано "візьми коробку з полиці Б-7", а полиці Б-7 немає». Коректор не бачить сьогоднішніх коробок. Він перевіряє лише, чи інструкції узгоджені між собою.
- Біля воріт стоїть **контролер**. Він відкриває кожну коробку, яка приїхала, і звіряє її з накладною. Бите й чуже він не пускає на склад, а відкладає з актом: що саме не так.
- Після воріт працівники **не перевіряють** коробки вдруге. Вони знають: усе, що всередині, пройшло контроль.

??? question "Подумай: хто з них у Python — `mypy`, а хто — Pydantic?"
    **`mypy` — коректор.** Він читає код до запуску й шукає місця, де код суперечить сам собі: ключ, якого немає в описі новини, забутий випадок «значення може бути `None`».

    **Pydantic — контролер біля воріт.** Він перевіряє справжні дані під час роботи: чи заголовок не закороткий, чи URL справді з rbc.ua, чи «14:19» — справжній час.

    Ворота — це **межа довіри**: місце, де «сирі» дані ззовні стають перевіреними. Одне не замінює іншого. Коректор не побачить битої коробки, а контролер не виправить помилку в інструкції.

## Що додаємо { #what }

Два рефакторинги стартового коду:

1. **Анотації типів.** Це підказки в коді: якого типу параметр чи результат. Їх читає `mypy` до запуску.
2. **Pydantic-модель `NewsItem`.** Вона перевіряє дані під час роботи. Pydantic — фундамент FastAPI: у кроці 2 ця сама модель стане відповіддю API.

| Що | Де | Розділ |
|---|---|---|
| анотації всіх функцій парсера, `list[dict]` → `list[RawNews]` (`TypedDict`), `mypy` | `news_hub/parser.py`, `examples/` | [Анотації типів і `TypedDict`](type_hints_typeddict.md) |
| модель `NewsItem`: `Field`, `HttpUrl`, `Literal`, валідатори, `frozen`, JSON і JSON Schema | `news_hub/models.py` | [Pydantic: модель `NewsItem`](newsitem_model.md) |
| `validate_news` і `Rejected`: перевірені окремо, відхилені з причинами; знімок через `TypeAdapter` | `news_hub/models.py`, `news_hub/snapshot.py` | [Межа довіри](trust_boundary.md) |

## Архітектура: було → стало { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px;

    subgraph OLD ["старт: словники скрізь"]
        direction LR
        H0["HTML rbc.ua"] --> P0["parse_rbc_news<br>list of dict"] --> U0["твій код<br>KeyError під час запуску"]
    end
    subgraph NEW ["крок 1: перевірка на межі"]
        direction LR
        H1["HTML або знімок"] --> P1["parser.py, snapshot.py<br>list of RawNews"] --> V["models.py<br>NewsItem, validate_news"]
        V -- "відхилені + причини" --> R["Rejected"]
        V -- "перевірені" --> OK["далі лише NewsItem"]
    end
    OLD --> NEW

    class H0,H1,P1 step
    class P0,U0 error
    class V warning
    class R error
    class OK success
```

Прочитай схему як шлях однієї новини:

- **Межа довіри.** Усе, що прийшло ззовні (HTML, файл, згодом — тіло HTTP-запиту), — «сире»: `RawNews`, лише рядки. Перевірка відбувається **один раз** — у `NewsItem`. Далі код працює з гарантіями.
- **Два інструменти — два моменти.** `mypy` ловить помилки в *коді* до запуску. Pydantic ловить помилки в *даних* під час роботи.
- **Нічого не губиться мовчки.** `validate_news` повертає не лише перевірені новини, а й відхилені з причинами.

??? question "Подумай: чому перевірка стоїть одразу після парсера, а не там, де новини використовують (в API, базі, боті)?"
    Бо тоді перевірок було б стільки, скільки місць використання, і кожна могла б трохи відрізнятися. Одна перевірка на вході — і всі наступні кроки отримують уже `NewsItem`. Як працівники складу після воріт: їм не треба знати правил контролю, досить знати, що контроль був.

## Файли кроку { #files }

| Файл | Що в ньому | Новий? |
|---|---|---|
| [`news_hub/parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_typing_pydantic/news_hub/parser.py) | стартовий `parse_rbc_news` з анотаціями, `RawNews` (`TypedDict`), дві стратегії розбору окремими функціями | стартовий, змінений |
| [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_typing_pydantic/news_hub/models.py) | `NewsItem`, `Rejected`, `validate_news`, словники `CATEGORIES` і `LANGS` | новий |
| [`news_hub/snapshot.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_typing_pydantic/news_hub/snapshot.py) | `load_snapshot` — знімок через `TypeAdapter(list[RawNews])` | новий |
| [`data/rbc_news_snapshot.json`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_typing_pydantic/data/rbc_news_snapshot.json) | 168 новин, зібраних `parse_rbc_news` | стартовий |
| [`examples/before_dict.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_typing_pydantic/examples/before_dict.py), [`after_typed.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_typing_pydantic/examples/after_typed.py) | ті самі помилки з `dict` і з типами — що бачить `mypy` | новий |
| [`tests/test_models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_typing_pydantic/tests/test_models.py) | 10 тестів: поля з URL, піддомен, `None`, неправильні значення, `frozen`, `validate_news`, знімок | новий |
| [`tests/test_parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_typing_pydantic/tests/test_parser.py) | 2 тести: обидві стратегії парсера | новий |
| [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_typing_pydantic/requirements.txt), [`pytest.ini`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_typing_pydantic/pytest.ini) | `pydantic`, `beautifulsoup4`, `pytest`, `mypy`, `typing-extensions`; `pythonpath = .` | новий |

## Порядок читання { #reading-order }

1. [Анотації типів і `TypedDict`](type_hints_typeddict.md) — що насправді є в даних, `RawNews`, що бачить `mypy`, а чого не бачить.
2. [Pydantic: модель `NewsItem`](newsitem_model.md) — поля, обмеження, валідатори, `ValidationError`, JSON Schema.
3. [Межа довіри](trust_boundary.md) — `validate_news`, `Rejected`, знімок через `TypeAdapter`, тести.
4. [Контрольна точка](checkpoint.md) — перевірка, практика, самоперевірка.

Теорія до кроку — [Частина III. Типи і Pydantic](../../02_typing_and_pydantic/README.md).

## Запуск { #run }

З папки кроку `steps/01_typing_pydantic`:

```bash
pip install -r requirements.txt
pytest -q                   # 12 passed
mypy --strict news_hub      # Success: no issues found in 4 source files
python -c "from news_hub.snapshot import load_snapshot; from news_hub.models import validate_news; print([len(x) for x in validate_news(load_snapshot())])"
```

??? question "Подумай: остання команда друкує список з двох чисел. Що це за числа, якщо `validate_news` повертає перевірені й відхилені новини?"
    Вона друкує `[168, 0]`: 168 перевірених новин і 0 відхилених. Стартовий парсер збирав коректні новини. Але тепер це не припущення, а факт, перевірений кодом.

Свіжа стрічка — коли `www.rbc.ua` доступний з твоєї мережі. Вивід тут не наводимо: він залежить від того, що сьогодні на сайті.

```python
import requests
from news_hub.parser import parse_rbc_news
from news_hub.models import validate_news

html = requests.get("https://www.rbc.ua/ukr/news/", headers={"User-Agent": "EduScraper/1.0"}, timeout=15).text
valid, rejected = validate_news(parse_rbc_news(html))
```

`requests` не входить у `requirements.txt` кроку. Встанови його окремо (`pip install requests`), якщо хочеш спробувати.

## Що далі { #next }

Після цього кроку агрегатор — бібліотека, якою можна скористатися лише з Python. Природне наступне питання: як віддати перевірені новини браузеру, Postman чи іншій програмі? [Крок 2. Перший API на FastAPI](../02_fastapi_basics/index.md) віддасть `NewsItem` по HTTP: `GET /api/news`, `POST /api/scrape` і опис API в `/docs`, побудований з тієї самої JSON Schema.
