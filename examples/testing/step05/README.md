# Крок 5: приклади до розділів «Тестування API»

Невеликі скрипти, якими перевірено виводи в розділах кроку 5. Більшість імпортує `news_hub` і `tests` кроку,
тому запускаються з папки кроку:

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../../RUNNING.md).

**Linux / macOS:**

```bash
cd steps/05_api_testing
pip install -r requirements.txt
PYTHONPATH=. python ../../examples/testing/step05/patch_where_used.py
```

**Windows** (PowerShell):

```powershell
cd steps/05_api_testing
pip install -r requirements.txt
$env:PYTHONPATH = "."; python ../../examples/testing/step05/patch_where_used.py
```

Скрипти без `news_hub` (`plain_branches.py`, `plain_http_server.py`, `fakeredis_race.py`, `bs4_attr_list.py`)
запускаються з будь-якої папки.

| Файл | Що показує | Розділ |
|---|---|---|
| `plain_patch.py` | підміна функції присвоєнням: де визначено і де шукають | Мок мережі |
| `mock_errors.py` | 403, тайм-аут і обрив з'єднання під моком → `PageResult.error` | Мок мережі |
| `patch_where_used.py` | `mock.patch` на `news_hub.parser` і на `news_hub.scraper` | Мок мережі |
| `plain_http_server.py` | свій «сайт» на `http.server`, байт `0xff` і `errors="replace"` | Фейк замість моку |
| `broken_bytes.py` | сторінка з невалідним UTF-8 проти `scrape_all_async` (крок 4 і крок 5) | Фейк замість моку |
| `gather_vs_queue.py` | дві повільні сторінки: `gather` проти черги | Фейк замість моку |
| `fakeredis_race.py` | гонка «прочитати → +1 → записати» на fakeredis і на Redis | Фейк замість моку |
| `plain_asgi_call.py` | ASGI-застосунок як функція: `scope`, `receive`, `send` вручну | API асинхронно |
| `aclient_no_lifespan.py` | `httpx.AsyncClient` без `lifespan` і з ним | API асинхронно |
| `plain_branches.py` | своє покриття через `sys.settrace`: невиконаний рядок | Покриття |
| `rbc_host.py` | `endswith("rbc.ua")` проти `is_rbc_host` | Покриття |
| `min_bounds.py` | межі `>=` з `requirements.txt` проти встановлених версій | Мінімальні версії |
| `bs4_attr_list.py` | `get_attribute_list("class")` у beautifulsoup4 4.12 і 4.15 | Мінімальні версії |
| `find_bug_contract.py` | два зелені тести й контракт між ними | Контрольна точка |

`rbc_newsline_item.html` — копія `steps/05_api_testing/tests/fixtures/rbc_newsline_item.html` для `broken_bytes.py`
і `gather_vs_queue.py`: так вони працюють і з папки кроку 4, де ще немає `tests/fixtures/`.
