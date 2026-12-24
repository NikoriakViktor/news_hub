# Частина IX. Інтеграції: WebSocket, LLM, Telegram, AI-агент

> **Що ти винесеш з цієї частини.** Досі News Hub жив сам по собі: клієнт питав — сервер відповідав. Тут застосунок починає розмовляти з іншими системами. Ти побачиш з'єднання, у яке сервер пише сам (WebSocket); мовну модель, яку застосунок викликає по HTTP і чию відповідь мусить перевірити; надійність навколо такого виклику — тайм-аути, повтори, breaker, кеш, захист від ін'єкцій; Telegram-бота, якому події приносить чужий сервер. Останній розділ — про інструмент розробника: AI-агента, що працює в репозиторії. Кожен розділ починається з простого Python, показує, що болить, і лише тоді — бібліотеку. Приклади — у [`examples/integrations/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/integrations); мережі й ключів не треба.

## Історія: News Hub виходить назовні { #story }

Дмитро пише бекенд News Hub. Стрічку вже читають через API і браузер, а тепер прохання йдуть з усіх боків: Олена й Тарас хочуть чат, де нове повідомлення з'являється саме; сам Дмитро хоче, щоб до кожної новини модель писала підсумок і тему; читачі хочуть отримувати новини в Telegram, не заходячи на сайт.

??? question "Подумай: у кожному з трьох прохань хто кого викликає — клієнт сервер, сервер чужу систему чи чужа система сервер?"
    - **Чат** — сервер сам пише клієнту, щойно є нове. Звичайний HTTP так не вміє: потрібне довге з'єднання (WebSocket).
    - **Модель** — сервер News Hub сам стає клієнтом чужого API: надсилає запит і отримує текст, якому не можна довіряти без перевірки. А чужий API повільний, платний і буває недоступним.
    - **Telegram** — навпаки: чужий сервер приносить події News Hub, а News Hub у відповідь викликає його API.

    Три різні напрямки розмови — три різні набори проблем. Розділи частини йдуть саме в такому порядку.

## Розділи { #chapters }

| # | Розділ | Що всередині | Код |
|---|---|---|---|
| 1 | [WebSocket у FastAPI: з'єднання, яке не закривається](websockets.md) | опитування на простому Python, WebSocket на десять рядків, `Origin`, токен, права посеред розмови, повільний клієнт, кілька воркерів | `ws_basics_demo.py`, `ws_app.py`, `ws_demo.py`, `test_ws.py` |
| 2 | [LLM API: повідомлення, системна інструкція, схема відповіді](llm_api.md) | запит до моделі руками, ролі, `system` окремо від даних, відповідь за схемою і перевірка Pydantic, `stop_reason`, токени й вартість | `llm_plain_demo.py`, `llm_api_demo.py`; `steps/07/news_hub/llm.py`, `analysis.py` |
| 3 | [Надійність LLM: тайм-аути, повтори, breaker, кеш, ін'єкції, тести](llm_reliability.md) | виклик «в лоб» і його болі, яка помилка — яка дія, backoff і jitter, пул моделей, circuit breaker, кеш з версією промпту, промпт-ін'єкція, `FakeLLM` і контрактні тести | `llm_reliability_plain_demo.py`, `llm_kit.py`, `llm_reliability_demo.py`, `test_llm_kit.py` |
| 4 | [Telegram-бот: Bot API і aiogram](telegram_bots.md) | бот на простому Python, роутер і фільтри aiogram, middleware, FSM, кнопки, webhook у FastAPI із секретом і повторною доставкою, тести без Telegram | `telegram_plain_demo.py`, `telegram_demo.py`, `test_telegram.py`; `steps/09/news_hub/bot/` |
| 5 | [AI-агент у проєкті: `CLAUDE.md`, дозволи, hooks, skills, MCP](ai_dev_tools.md) | агент як новий колега: правила, дозволи, sandbox, hooks на Python, skills, MCP, запуск у CI, рецензія коду агента тестами | `claude_hooks/` |

Розділи 2 і 3 — пара: спершу один виклик моделі, який працює, потім усе, що з ним стається в поганий день. Розділ 5 ні на що не спирається, і читати його можна будь-коли.

```bash
cd examples/integrations
pip install -r requirements.txt
python ws_basics_demo.py        # почни звідси: опитування проти WebSocket
```

## На практиці — Zero to Hero { #practice }

- [Крок 6. AI-інструменти розробника](../tutorials/06_ai_dev_tools/index.md) — `steps/06_ai_dev_tools`
- [Крок 7. Аналіз новин через LLM API](../tutorials/07_llm_api/index.md) — `steps/07_llm_api`: пул моделей, breaker у Redis, кеш, мітки в промпті, `FakeLLM`.
- [Крок 9. Telegram-бот](../tutorials/09_telegram_bot/index.md) — `steps/09_telegram_bot`: підписки, розсилка, webhook.
- Маршрут нотаток — [розділи 18–19](../notes_tutorial/18_ai_agent.md): AI-агент у проєкті нотаток і мовна модель у самому застосунку.

Далі: [WebSocket у FastAPI](websockets.md) — перший випадок, коли сервер пише клієнту сам.

**Офіційна документація:** [Lifespan Events](https://fastapi.tiangolo.com/advanced/events/) — старт і зупинка застосунку; [Claude: Messages API](https://platform.claude.com/docs/en/build-with-claude/working-with-messages) — запит і відповідь; [aiogram](https://docs.aiogram.dev/en/latest/) — обробники й роутери.
