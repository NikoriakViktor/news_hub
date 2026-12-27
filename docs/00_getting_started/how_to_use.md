---
title: "Як вчитися на готовому коді: порівняння двох папок"
description: "Як розбирати проєкт FastAPI крок за кроком: з чого почати сторінку, як порівняти дві папки через git diff, PyCharm або VS Code і де лежать приклади."
---

# Як вчитися на готовому коді: порівняння двох папок

**Коротко.** Спершу прочитай, яку проблему розв'язує крок, потім відкрий змінені файли, запусти тести й сам API. Щоб побачити, що саме додалося, порівняй дві папки: `git diff --no-index` у терміналі, **Compare Directories** у PyCharm або **Select for Compare** у VS Code.

## Маршрут одного кроку

1. Відкрий сторінку кроку в [Zero to Hero](../tutorials/README.md): «Де ми зараз», яку проблему розв'язуємо.
2. Прочитай, що змінюється, і відкрий ці файли в `steps/NN_*`.
3. Коли не ясно, чому зроблено саме так, — переходь за посиланням у розділ книги (частини I–X).
4. Запусти тести кроку й сам API.
5. Пройди контрольну точку і практику кроку.

## Порівняння кроків { #compare }

Наступний крок = попередній + зміни. Що змінилось:

```bash
# які файли змінились і наскільки
git diff --no-index --stat steps/03_sqlalchemy_alembic steps/04_middleware_redis

# самі зміни в коді застосунку
git diff --no-index steps/03_sqlalchemy_alembic/news_hub steps/04_middleware_redis/news_hub
```

У PyCharm: виділи дві папки → **Compare Directories** (`Ctrl+D`). У VS Code: правий клік на файлі →
**Select for Compare**, потім на іншому → **Compare with Selected**.

## Приклади поза кроками

- `examples/meteo_api` — API метеостанцій для [Частини I](../01_http_and_rest/README.md): дизайн REST, gRPC-версія для порівняння.
- `examples/fastapi_vs_drf` — той самий API нотаток на FastAPI для порівняння з DRF ([Частина II](../03_fastapi_core/fastapi_vs_drf.md)).
- `examples/fastapi_demo` — що блокує сервер: [виміри на кроці 1](../tutorials/01_fastapi_basics/async_measurements.md).

**Офіційна документація:** [Tutorial — User Guide](https://fastapi.tiangolo.com/uk/tutorial/) — той самий порядок тем в офіційному підручнику; [FastAPI CLI](https://fastapi.tiangolo.com/fastapi-cli/) — `fastapi dev`, яким запускається кожен крок.
