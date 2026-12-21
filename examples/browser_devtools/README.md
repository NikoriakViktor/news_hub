# Сторінка очима браузера

Приклади до сторінки книги [Сторінка очима браузера](https://nikoriak.dev/news_hub/01_http_and_rest/browser_devtools/)
(Частина I). Демо-стрічка в `site/` — статична сторінка, новини в яку малює JavaScript з `site/api/news.json`.
Заголовки вигадані й позначені «Демо». Інтернет не потрібен: сервер слухає лише `127.0.0.1`.

| Файл | Що показує | Вкладка DevTools |
|---|---|---|
| `demo_server.py` | сервер папки `site/` (як `python -m http.server`) + cookie демо-сесії і `Cache-Control` для JSON | — |
| `01_raw_vs_dom.py` | `requests` + BeautifulSoup бачать 0 новин, DOM у Chromium — 4, JSON — 4; `charset` у заголовку | Ctrl+U / Elements / Network |
| `02_network.py` | які запити зробила сторінка, `User-Agent`, що потрапить у «Copy as cURL», повільна мережа без кешу | Network |
| `03_console.py` | `querySelectorAll`, `textContent` / `innerText`, `getAttribute` / `.href` на фікстурах кроку 5; ті самі селектори в BeautifulSoup | Console |
| `04_selectors.py` | позиційний селектор `nth-child` проти змістовного після двох звичайних змін сторінки | Elements |
| `05_save_fixture.py` | `outerHTML` стрічки → `fixtures/demo_feed.html` → та сама кількість новин у BeautifulSoup | Elements → Copy outerHTML |
| `test_browser_devtools.py` | демо працює офлайн; тест з браузером пропускається без Chromium | — |

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

```bash
pip install -r requirements.txt
playwright install chromium      # браузер для Playwright, один раз
python demo_server.py            # відкрий http://127.0.0.1:8765/ у своєму браузері і натисни F12
python 01_raw_vs_dom.py
python 02_network.py
python 03_console.py
python 04_selectors.py
python 05_save_fixture.py
pytest -q
```

Скрипти займають порт `8765`: зупини `demo_server.py`, перш ніж їх запускати. Вивід кожного скрипта — у
`expected_output/` (Python 3.12, beautifulsoup4 4.15.0, requests 2.34.2, playwright 1.66.0, Chromium 160).
Час у `02_network.py` залежить від машини.
