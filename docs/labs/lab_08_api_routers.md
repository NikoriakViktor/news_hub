---
title: "Рефакторинг FastAPI: APIRouter і знімок OpenAPI"
description: "Як розкласти api.py на 2289 рядків по роутерах і довести, що API не змінився: знімок OpenAPI, include_router, цикли імпортів, dependency_overrides."
---

# Рефакторинг FastAPI: APIRouter і знімок OpenAPI { #lab-08 }

**Коротко.** Перед рефакторингом збережи знімок OpenAPI й напиши тест, який порівнює з ним поточну схему. Потім перенось ендпоінти в окремі модулі з `APIRouter`, по одному тегу, а спільні залежності винеси в `deps.py`. Перевір і тести: ті, що перебирають маршрути, мають бачити їх стільки ж, скільки раніше.

| | |
|---|---|
| Основа | [крок 12](../tutorials/12_ci_cd/index.md) — `steps/12_ci_cd` |
| Що тренує | рефакторинг без зміни поведінки, `APIRouter` і `include_router`, характеризаційний тест (знімок OpenAPI), цикли імпортів і збіг імен модулів, `dependency_overrides` після перенесення коду, шляхи від `__file__` |
| Складність | ★★★ |
| Орієнтовний час | 4–6 годин |

## Історія { #story }

Над News Hub паралельно працюють двоє. Тарас додає ендпоінт для Mini App, Дмитро виправляє опис
підписок бота. Обидві зміни маленькі, обидві в `news_hub/api.py`, і обидва PR отримують конфлікт у тому самому файлі.
Щоб знайти потрібний ендпоінт, Тарас щоразу гортає дві тисячі рядків: lifespan, middleware, моделі, залежності,
описи для `/docs`, ендпоінти всіх тегів упереміш.

«Розкладімо на роутери», — пропонує Дмитро. «А як ми дізнаємося, що нічого не зламали? — питає Тарас. — Для
клієнтів API, для бота, для Mini App?»

У цій лабі ти відповіси на обидва питання. Спершу зафіксуєш поточну поведінку тестом, потім перенесеш код. І
дізнаєшся, як рефакторинг може тихо вимкнути тести безпеки, і як цьому завадити.

## Мета { #goal }

**Задача.** У кроці 12 [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/api.py)
займає 2289 рядків. У ньому lifespan з ботом і розкладом, middleware, перемикач `/docs`, 15 залежностей-аліасів
(`RepoDep`, `RedisDep`…), 39 класів моделей і 49 ендпоінтів одинадцяти тегів, плюс WebSocket `/ws/news`. Щоб знайти
один ендпоінт, треба гортати весь файл, а дві зміни в різних тегах дають конфлікт у тому самому файлі.

**Зміна.** Розкласти ендпоінти на `news_hub/routers/<тег>.py`: один модуль на тег OpenAPI, у кожному
`router = APIRouter()`. Спільні залежності й допоміжні функції винести в `deps.py`, спільні моделі — в `schemas.py`.
В `api.py` лишається лише складання застосунку.

**Результат.** Для клієнта API не змінилось нічого. Шляхи, методи, параметри, відповіді й `operationId` збігаються зі
знімком, знятим **до** рефакторингу. Тести кроку 12 зелені, `mypy --strict` чистий.

**Правило.** Рефакторинг не змінює поведінку, і це доводять тести, а не відчуття. Тому спершу пишеться тест, який
фіксує поточну поведінку (знімок OpenAPI), а вже потім переноситься код. Також варто перевірити, що тести, які
перебирають ендпоінти, після перенесення бачать їх стільки ж, скільки до нього.

## Звідки починаємо { #start }

```bash
cp -r steps/12_ci_cd lab_08 && cd lab_08
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q
```

```text
609 passed, 8 deselected in 42.24s
```

**Перший крок, до будь-яких змін коду:** зніми знімок OpenAPI.

```bash
python -c "import json; from news_hub.api import app; s = app.openapi(); print(json.dumps({'paths': s['paths'], \
'schemas': sorted(s['components']['schemas'])}, ensure_ascii=False, indent=1, sort_keys=True))" > tests/openapi_snapshot.json
```

У знімку 38 шляхів з 47 операціями і назви 57 схем. Вміст схем у знімок не потрапляє: він трохи залежить від версій
FastAPI і Pydantic, і повний знімок міг би впасти на мінімальних версіях (job `min-versions`) без жодної зміни в коді.
А `paths` і список назв схем однакові: знімок, знятий на FastAPI 0.168.1, проходить і на Python 3.11 з FastAPI 0.166.0
(`625 passed, 8 deselected, 1 warning`).

## Вимоги { #requirements }

1. **Роутери.** Пакет `news_hub/routers/` з модулями `system`, `news`, `scrape`, `analyze`, `admin`, `webhooks`,
   `telegram`, `assist`, `bot`, `events`, `webapp` — по одному на кожен тег з `openapi_tags`. У кожному
   `router = APIRouter()` з ендпоінтами **лише свого** тегу. `GET /` (переадресація на Mini App, без тегу й поза
   схемою) живе в `webapp`, WebSocket `/ws/news` — у `news`.
2. **Спільне.** `news_hub/deps.py` — залежності й допоміжні функції, потрібні кільком роутерам (`SessionDep`,
   `get_repo` і `RepoDep`, `get_scrapers`, `get_session_factory`, `collect`, `error_doc`, …).
   `news_hub/schemas.py` — моделі, якими користуються кілька роутерів. Те, чим користується лише один роутер
   (його моделі, описи для `/docs`, залежності), може жити в ньому. Роутери **не** імпортують `api.py`.
3. **`api.py`:** docstring, lifespan і реєстрація бота, `docs_enabled()` і `app = FastAPI(...)`, middleware **у тому
   самому порядку**, обробник `LLMError`, `include_router` для кожного роутера. Жодного `@app.get/post/...`, менше 350
   рядків.
4. **Тести не змінюються** (крім двох місць нижче). Вони імпортують з `news_hub.api` тринадцять імен: `app`,
   `docs_enabled`, `get_repo`, `get_scrapers`, `get_session_factory`, `get_llm_client`, `get_fetch_policy`,
   `fanout_for`, `NewsFanout`, `MAX_BODY_SIZE`, `NUMBERS_FAILED`, `NOT_READY`, `ONE_SOURCE`. `get_repo` легко
   пропустити: його імпортує лише `tests/integration/test_redis.py` (тест відповіді 500 підміняє його через
   `dependency_overrides`), і без реекспорту цей файл падає ще під час збору тестів з `ImportError`. Ці імпорти
   мають працювати й далі: `api.py` реекспортує їх через `__all__`.
   `monkeypatch.setattr("news_hub.api.TELEGRAM_RETRY_DELAYS", …)` теж має працювати, тож `register_bot` лишається
   в `api.py`.
5. Шляхи `/api/news/search`, `/count`, `/stats` зареєстровано **до** `/api/news/{news_id}`.
6. Знімок OpenAPI збігається. `pytest -q` і `mypy --strict news_hub` зелені.

## Критерії приймання { #acceptance }

```python title="tests/integration/test_routers.py"
"""Лаба 8: api.py розкладено на APIRouter — а для клієнта не змінилось нічого.

tests/openapi_snapshot.json знято ДО рефакторингу (шляхи й назви схем: їх не змінює версія FastAPI чи Pydantic,
а от вміст схем — трохи змінює, і job min-versions порівнював би не те):
    python -c "import json; from news_hub.api import app; s = app.openapi(); print(json.dumps({'paths': s['paths'], \
    'schemas': sorted(s['components']['schemas'])}, ensure_ascii=False, indent=1, sort_keys=True))" > tests/openapi_snapshot.json
"""
import ast
import importlib
import json
from pathlib import Path

import pytest
from fastapi import APIRouter
from fastapi.routing import APIRoute

from news_hub.api import app

from .test_admin_api import api_routes, endpoints

PACKAGE = Path(__file__).resolve().parents[2] / "news_hub"
SNAPSHOT = Path(__file__).resolve().parents[1] / "openapi_snapshot.json"
TAGS = ["system", "news", "scrape", "analyze", "admin", "webhooks", "telegram", "assist", "bot", "events", "webapp"]


def test_openapi_is_the_same_as_before() -> None:
    before = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    schema = app.openapi()
    assert schema["paths"] == before["paths"]                       # шляхи, методи, параметри, відповіді, operationId
    assert sorted(schema["components"]["schemas"]) == before["schemas"]


def test_every_tag_of_the_app_has_a_router() -> None:
    """Новий тег у openapi_tags без свого модуля в routers/ — теж помилка."""
    assert sorted(tag["name"] for tag in app.openapi_tags or []) == sorted(TAGS)


@pytest.mark.parametrize("tag", TAGS)
def test_each_tag_lives_in_its_own_router(tag: str) -> None:
    router = getattr(importlib.import_module(f"news_hub.routers.{tag}"), "router", None)
    assert isinstance(router, APIRouter), f"news_hub/routers/{tag}.py: немає router = APIRouter(...)"
    routes = [route for route in router.routes if isinstance(route, APIRoute)]
    assert routes, f"router у {tag}.py порожній"
    assert {tag} == {t for route in routes for t in route.tags}, f"у {tag}.py — ендпоінти з чужим тегом"


def test_api_py_only_assembles_the_app() -> None:
    tree = ast.parse((PACKAGE / "api.py").read_text(encoding="utf-8"))
    routes = [node.name for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
              for deco in node.decorator_list
              if isinstance(deco, ast.Call) and isinstance(deco.func, ast.Attribute)
              and deco.func.attr in {"get", "post", "put", "patch", "delete"}]
    assert routes == [], f"ендпоінти досі в api.py: {routes}"
    assert len((PACKAGE / "api.py").read_text(encoding="utf-8").splitlines()) < 350


def test_static_news_paths_come_before_news_id() -> None:
    paths = [route.path for route in api_routes(app.routes)]
    first_param = paths.index("/api/news/{news_id}")
    for path in ("/api/news/search", "/api/news/count", "/api/news/stats"):
        assert paths.index(path) < first_param, f"{path} після /api/news/{{news_id}}: потрапить у news_id"


def test_security_test_still_sees_every_endpoint() -> None:
    """Порожній список ендпоінтів зробив би тести доступу (test_admin_api.py) зеленими й марними."""
    operations = {(method.upper(), path) for path, item in app.openapi()["paths"].items() for method in item}
    in_schema = {(method, path) for method, path, route in endpoints() if route.include_in_schema}   # GET / — ні
    assert in_schema == operations
```

Межа «менше 350 рядків» — не про красу. Із 2289 рядків в `api.py` чесно лишається близько трьохсот: docstring
модуля (52 рядки), опис API для `/docs` (`API_DESCRIPTION`, 47 рядків), lifespan з ботом і розкладом збору,
`app = FastAPI(...)` з `openapi_tags`, middleware, обробник `LLMError` і імпорти. Якщо файл довший, у ньому
лишилося те, чого там бути не повинно.

Тест бере `api_routes` і `endpoints` з `tests/integration/test_admin_api.py`. Обхід маршрутів там треба змінити
**одночасно** з тестом: чому — у розділі [«Пастка: тест доступу, що перестав щось перевіряти»](#trap). Це перша з двох
дозволених змін наявних тестів; друга — новий файл `tests/openapi_snapshot.json`.

```diff title="tests/integration/test_admin_api.py"
+from collections.abc import Iterator, Sequence
 from datetime import datetime, timedelta, timezone
 ...
 from fastapi.testclient import TestClient
+from starlette.routing import BaseRoute
 ...
+def api_routes(routes: Sequence[BaseRoute]) -> Iterator[APIRoute]:
+    """Усі APIRoute застосунку, і з підключених роутерів теж (префіксів у news_hub немає).
+
+    Старіші FastAPI копіюють маршрути роутера в app.routes; новіші (0.16x) кладуть туди обгортку з
+    original_router — без обходу вкладених роутерів цей тест не бачив би жодного ендпоінта.
+    """
+    for route in routes:
+        if isinstance(route, APIRoute):
+            yield route
+        elif (router := getattr(route, "original_router", None)) is not None:
+            yield from api_routes(router.routes)
+
+
 def endpoints() -> list[tuple[str, str, APIRoute]]:
-    return [(method, route.path, route) for route in app.routes if isinstance(route, APIRoute)
-            for method in sorted(route.methods)]
+    return [(method, route.path, route) for route in api_routes(app.routes) for method in sorted(route.methods)]
```

**До рефакторингу** (знімок знято, обхід маршрутів оновлено, `api.py` ще не чіпали):

```text
$ pytest -q
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[system]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[news]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[scrape]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[analyze]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[admin]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[webhooks]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[telegram]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[assist]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[bot]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[events]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[webapp]
FAILED tests/integration/test_routers.py::test_api_py_only_assembles_the_app
12 failed, 613 passed, 8 deselected
```

Одинадцять тестів падають з `ModuleNotFoundError: No module named 'news_hub.routers'`, дванадцятий — з
`AssertionError: ендпоінти досі в api.py: ['health', 'ready', 'list_news', 'search_news', 'news_count', …]` (48 імен). Знімок,
перелік тегів, порядок шляхів і повнота `endpoints()` зелені вже зараз, і так має бути: вони фіксують поведінку, яку
рефакторинг не повинен змінити.

**Після рефакторингу:**

```text
$ pytest -q
625 passed, 8 deselected
$ mypy --strict news_hub
Success: no issues found in 57 source files
```

Ті самі тести з мінімальними версіями залежностей, як у job `min-versions` (Python 3.11.17, FastAPI 0.166.0):

```text
625 passed, 8 deselected, 1 warning
```

**Лаба готова, коли:**

- [ ] `tests/integration/test_routers.py` і знімок OpenAPI лежать у проєкті, і всі 625 тестів зелені;
- [ ] у наявних тестах змінено лише обхід маршрутів у `test_admin_api.py`, і там знову `49 passed`, без `skipped`;
- [ ] `mypy --strict news_hub` чистий, `python -c "import news_hub.api"` не падає з циклом імпортів;
- [ ] `git diff tests/openapi_snapshot.json` після рефакторингу порожній.

### Пастка: тест доступу, що перестав щось перевіряти { #trap }

Зроби рефакторинг, але **не** змінюй `endpoints()` у `test_admin_api.py`:

```text
$ pytest -q tests/integration/test_admin_api.py -rs
E       AssertionError: assert set() == {('GET', '/')...nt_id}'), ...}
SKIPPED [1] tests/integration/test_admin_api.py:59: got empty parameter set for (method, path)
1 failed, 21 passed, 1 skipped in 1.01s
```

До рефакторингу в цьому файлі було `49 passed`. Тепер 27 перевірок «анонім отримує `401` на кожному захищеному
ендпоінті» не впали, а **зникли**: `parametrize` отримав порожній список і перетворився на один `SKIPPED`. Причина в
FastAPI 0.16x. `include_router` більше не копіює маршрути роутера в `app.routes`, а додає обгортку
(`_IncludedRouter` з полем `original_router`). `isinstance(route, APIRoute)` по `app.routes` тепер не знаходить
жодного ендпоінта. Так поводяться і FastAPI 0.168.1, і 0.166.0 з job `min-versions`.

Тут допоміг сусідній тест `test_every_other_endpoint_requires_admin`: він порівнює множину з `PUBLIC` і тому впав.
Якби його не було, ти побачив би зелений прогін з одним `skipped`, тобто ознаку, яку легко пропустити.
`test_security_test_still_sees_every_endpoint` закриває цю дірку явно. Він звіряє `endpoints()` з OpenAPI, і порожній
список більше не пройде непомітно.

## Подумай, перш ніж писати код { #think }

??? question "Подумай: навіщо знімати знімок OpenAPI до рефакторингу, якщо є 609 тестів?"
    Тести перевіряють те, що хтось колись вирішив перевірити: статуси, тіла відповідей, доступ. Але жоден з них не
    перевіряє, що в `/docs` той самий `operationId`, ті самі описи параметрів і ті самі коди відповідей. Саме з цього
    клієнти генерують код. Знімок, знятий **до** змін, фіксує все, що бачить клієнт, без жодного рядка ручних
    перевірок. Якщо зняти його після, він зафіксує вже зламане.

??? question "Подумай: роутер `events.py` в api.py імпортують як `from .routers import events`. Що може піти не так?"
    У пакеті `news_hub` уже є модулі `events.py` і `assist.py`, і `api.py` кроку 12 їх імпортує (`from . import
    analytics, events`, `from . import assist, live`). Поки частина коду ще не переїхала, обидва імпорти живуть в
    одному файлі, і роутер з тим самим ім'ям тихо підмінює доменний модуль. `mypy --strict` на такому проміжному
    стані:

    ```text
    news_hub/api.py:80: error: Name "assist" already defined (by an import)  [no-redef]
    news_hub/api.py:80: error: Name "events" already defined (by an import)  [no-redef]
    Found 2 errors in 1 file (checked 57 source files)
    ```

    Простий вихід — щоб `api.py` не імпортував модулі роутерів на ім'я взагалі: `routers/__init__.py` збирає готовий
    кортеж `ROUTERS`, а `api.py` робить `from .routers import ROUTERS`.

??? question "Подумай: сторінку Mini App шукають як `FilePath(__file__).parent / "webapp" / "index.html"`. Що станеться, коли цей рядок переїде в `routers/webapp.py`?"
    `__file__` тепер — `news_hub/routers/webapp.py`, і `parent` — папка `routers`. Прогін з рядком, перенесеним як є:

    ```text
    E       FileNotFoundError: [Errno 2] No such file or directory: '…/news_hub/routers/webapp/index.html'
    FAILED tests/integration/test_bot_api.py::test_webapp_page_and_auth - FileNot...
    ```

    Імпорт пройшов, `mypy` мовчав, упав лише тест, який справді відкриває сторінку. Шляхи від `__file__` під час
    перенесення коду треба перевіряти окремо: `FilePath(__file__).parent.parent / "webapp" / "index.html"`.

??? question "Подумай: тест підміняє `get_scrapers` через `app.dependency_overrides`. Чи спрацює підміна, якщо функція переїхала в `deps.py`?"
    Спрацює, якщо це **той самий об'єкт**. Ключ у `dependency_overrides` — сама функція, а не її ім'я. Тест робить
    `from news_hub.api import get_scrapers`, роутер — `from ..deps import get_scrapers`. Коли `api.py` реекспортує
    функцію з `deps.py`, це одна функція, і підміна працює. Якщо ж скопіювати функцію замість перенесення, вийде два
    різні об'єкти: тест підмінить копію в `api.py`, а роутер і далі викликатиме справжню `get_scrapers` з `deps.py`.

## Підказки { #hints }

??? tip "З чого почати, щоб не отримати цикл імпортів"
    Роутерам потрібні залежності (`RepoDep`, `AdminDep`), а `api.py` потрібні роутери. Якщо залежності лишаться в
    `api.py`, то `api → routers.news → api`, і імпорт впаде з `ImportError: cannot import name … (most likely due to a
    circular import)`. Тому першими переносяться `schemas.py` (не імпортує нічого з API) і `deps.py` (доменні модулі й
    `schemas`, але ні `api.py`, ні роутерів). Потім роутери, по одному. Після кожного запускай `pytest -q`.

??? tip "Що куди: правило одного власника"
    Для кожного імені з `api.py` спитай: хто ним користується? Лише ендпоінти одного тегу — ім'я переїжджає в їхній
    роутер (так `TokenRequest` і `ADMIN_TOKEN_DOC` опиняються в `routers/admin.py`). Кілька роутерів — у `deps.py` чи
    `schemas.py` (так `collect` потрібен і `scrape`, і `webhooks`). Лише lifespan і складання застосунку — лишається в
    `api.py`.

??? tip "`__all__` і `mypy --strict`"
    `__all__` в `api.py` фіксує, що саме з нього імпортують ззовні. Без нього `mypy --strict` на тестах, які роблять
    `from news_hub.api import get_scrapers`, скаржиться: `Module "news_hub.api" does not explicitly export attribute
    "get_scrapers"`.

??? tip "Теги: у декораторі чи в `APIRouter(tags=[...])`?"
    Найпростіше лишити `tags=["news"]` у кожному декораторі, як було: тоді знімок OpenAPI збігається байт у байт. Якщо
    задати ще й `APIRouter(tags=["news"])`, FastAPI додасть тег удруге, `"tags": ["news", "news"]`, і знімок це
    покаже.

??? tip "Middleware не переносять у роутери"
    Middleware належать застосунку, а не роутеру: `APIRouter` їх не має. Рядки реєстрації лишаються в `api.py` без змін і
    в тому самому порядку. `SecurityHeadersMiddleware` — чистий ASGI-клас (`app.add_middleware`), а не ще один
    `@app.middleware("http")`. Порядок і заголовки перевіряють `test_security_headers_on_every_answer` і
    `test_docs_enabled` у `test_admin_api.py`.

??? tip "Що лишається в `api.py`"
    lifespan, `start_bot`, `register_bot` разом із `TELEGRAM_RETRY_DELAYS` (тест підміняє його саме в
    `news_hub.api`), `scheduled_tasks`, `docs_enabled()` (тест імпортує його з `news_hub.api`) і `app = FastAPI(...)` з
    `openapi_tags` і `docs_url`/`redoc_url`/`openapi_url`, три `app.middleware("http")` і
    `app.add_middleware(SecurityHeadersMiddleware)` у тому самому порядку, `@app.exception_handler(LLMError)` і цикл
    `include_router`. `uvicorn news_hub.api:app` у `Dockerfile` і Compose не змінюється.

## Підхід до розв'язку { #solution }

??? success "Підхід до розв'язку"

    Структура після рефакторингу (рядків у файлі, еталонний прогін):

    ```text
    news_hub/api.py                 312   застосунок: lifespan, бот, розклад, docs_enabled, middleware, LLMError, include_router
    news_hub/deps.py                334   спільні Depends і аліаси, error_doc і відповіді для /docs, collect, NewsFanout
    news_hub/schemas.py             119   спільні моделі: NewsOut, ScrapeRequest, Stats, …
    news_hub/routers/__init__.py     11   ROUTERS — у порядку тегів
    news_hub/routers/system.py       61   /health, /health/ready
    news_hub/routers/news.py        360   /api/news… (список, пошук, count, stats, CRUD), /api/search, /ws/news
    news_hub/routers/scrape.py      144   /api/scrape, /api/scrape/jobs…
    news_hub/routers/analyze.py     163   /api/news/{news_id}/analyze, /api/analyze/jobs…
    news_hub/routers/admin.py       248   /api/admin/token (LoginGuard, bcrypt у пулі потоків), /api/sources…
    news_hub/routers/webhooks.py     86   /api/webhooks/scrape
    news_hub/routers/telegram.py     54   /api/telegram/webhook
    news_hub/routers/assist.py      224   /api/features, /api/digest, /api/ask, «поясни простіше», аналіз події
    news_hub/routers/bot.py         192   /api/subscriptions…, /api/chats/{chat_id}/settings
    news_hub/routers/events.py      180   /api/events…, /api/news/{news_id}/event, /api/analytics
    news_hub/routers/webapp.py       74   /app, /, /api/webapp/auth
    ```

    Роутер — це той самий код, що був в `api.py`, лише `@app.` замінено на `@router.`. Модель і описи, потрібні лише
    цьому тегу, переїхали разом з ендпоінтами:

    ```python title="news_hub/routers/scrape.py (початок)"
    """Ендпоінти з тегом «scrape»."""
    import logging
    from typing import Annotated

    from fastapi import APIRouter, BackgroundTasks, HTTPException, Path, status
    from pydantic import BaseModel, Field

    from ..deps import (ADMIN_ONLY, BODY_TOO_LARGE, NotifierDep, RedisDep, RepoDep, ScrapersDep, SessionFactoryDep,
                        collect, error_doc)
    from ..jobs import JobStatus, JobStore, run_scrape_job
    from ..models import validate_news
    from ..schemas import ScrapeRequest
    from ..scraper import PageResult
    from ..security import AdminDep

    logger = logging.getLogger("news_hub")
    router = APIRouter()


    class ScrapeReport(BaseModel):
        source: str = Field(description="live — сайт; snapshot — знімок")
        ...


    @router.post("/api/scrape", response_model=ScrapeReport, tags=["scrape"], summary="Зібрати новини", ...)
    async def scrape(...) -> ScrapeReport:
        ...
    ```

    `routers/__init__.py` — один список на весь застосунок. Так `api.py` не імпортує модулі роутерів на ім'я, і
    `routers/events.py` не конфліктує з `news_hub/events.py`:

    ```python title="news_hub/routers/__init__.py"
    """Роутери API: один модуль на тег OpenAPI. ROUTERS — у порядку тегів у /docs."""
    from fastapi import APIRouter

    from . import admin, analyze, assist, bot, events, news, scrape, system, telegram, webapp, webhooks

    ROUTERS: tuple[APIRouter, ...] = tuple(module.router for module in (
        system, news, scrape, analyze, admin, webhooks, telegram, assist, bot, events, webapp))
    ```

    `api.py` — імпорти для реекспорту й кінець файлу:

    ```python title="news_hub/api.py (фрагменти)"
    from .deps import MAX_BODY_SIZE, ONE_SOURCE, NewsFanout, fanout_for, get_repo, get_scrapers, get_session_factory
    from .routers import ROUTERS
    from .routers.admin import get_fetch_policy
    from .routers.analyze import get_llm_client
    from .routers.assist import NUMBERS_FAILED
    from .routers.events import NOT_READY

    # Тести імпортують ці імена з news_hub.api (dependency_overrides, константи) — реекспорт.
    __all__ = ["MAX_BODY_SIZE", "NOT_READY", "NUMBERS_FAILED", "NewsFanout", "ONE_SOURCE", "TELEGRAM_RETRY_DELAYS",
               "app", "docs_enabled", "fanout_for", "get_fetch_policy", "get_llm_client", "get_repo",
               "get_scrapers", "get_session_factory"]
    ...

    # Middleware: останній зареєстрований — зовнішній. Запит іде request_context → SecurityHeaders → rate_limit
    # → invalidate_cache → ендпоінт, відповідь — у зворотному порядку (тож і 429 отримує заголовки безпеки).
    app.middleware("http")(invalidate_cache)
    app.middleware("http")(rate_limit)
    app.add_middleware(SecurityHeadersMiddleware)
    app.middleware("http")(request_context)
    ...

    # Роутери — у порядку тегів. Порядок шляхів ВСЕРЕДИНІ роутера теж важливий (news: /search до /{news_id}).
    for router in ROUTERS:
        app.include_router(router)
    ```

    `get_fetch_policy` і `get_llm_client` у еталоні живуть у роутерах, бо ними користується лише один тег. Тести
    однаково імпортують їх з `news_hub.api`: реекспорт дає той самий об'єкт.

    Усередині `routers/news.py` порядок той самий, що був в `api.py`: список, `/search`, `/count`, `/stats`,
    `DELETE /api/news`, `POST /api/news`, далі `/{news_id}`. Між роутерами порядок не критичний: статичних шляхів
    `/api/news/<слово>` в інших тегах немає, а `/api/news/{news_id}/analyze` чи `/event` мають на один сегмент
    більше, ніж `/api/news/{news_id}`.

## Що перевірити самому { #self-check }

- [ ] Знімок OpenAPI знято **до** першої зміни в `api.py`, і `git diff tests/openapi_snapshot.json` після рефакторингу
      порожній.
- [ ] `pytest -q` → `625 passed`, у `test_admin_api.py` знову `49 passed` і жодного `skipped`.
- [ ] Перестав місцями `/api/news/search` і `/api/news/{news_id}` у `routers/news.py` і подивився, що впаде: тест
      порядку чи наявні тести пошуку. Потім повернув як було.
- [ ] Можеш пояснити, чому характеризаційний тест (знімок) пишуть **до** рефакторингу і чому в ньому лише `paths` і
      назви схем.
- [ ] Можеш пояснити, чому `get_scrapers` має бути **тим самим** об'єктом у `deps.py` і в `news_hub.api`.
- [ ] Знайшов у своєму розв'язку всі `__file__` і перевірив, від якої папки тепер рахуються шляхи.
- [ ] Відкрив `/docs`: теги й ендпоінти ті самі, у тому самому порядку тегів.

**Офіційна документація:** [Bigger Applications](https://fastapi.tiangolo.com/uk/tutorial/bigger-applications/) — `APIRouter` і кілька файлів.
