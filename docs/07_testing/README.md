---
title: "Тестування API на Python: pytest і FastAPI з нуля"
description: "Тестування API на Python по порядку: перший тест pytest, фікстури, mock і fake, TestClient для FastAPI, тести з базою даних, покриття та якість тестів."
---

# Тестування API на Python: pytest і FastAPI з нуля

**Коротко.** Тест API надсилає запит і перевіряє код відповіді та дані. У Python для цього беруть `pytest`, а у FastAPI ще `TestClient`, який викликає застосунок без запущеного сервера. Почни з перевірки однієї функції, потім додай фікстури, підміни й тести з базою.

Ця частина — про те, як переконатися, що API працює, і продовжувати в цьому переконуватися після кожної зміни. Історія та сама в кожному розділі: Дмитро пише бекенд News Hub, Тарас — мобільний застосунок до нього, і щоразу щось ламається так, що «руками» цього не помітити.

Кожен розділ починається з **простого Python**: ту саму перевірку спершу робимо стандартною бібліотекою — `assert`, `try/finally`, саморобний клас замість пошти, прямий виклик функції ендпоінта, `sqlite3` з `ROLLBACK`, `sys.settrace`. Побачивши, де такий спосіб болить, переходимо до інструмента, який цей біль знімає: pytest, фікстури, `unittest.mock`, `TestClient`, `dependency_overrides`, транзакція на тест, покриття й мутації. По дорозі — питання «Подумай»: спершу відповідай сам, потім розгортай підказку.

## Розділи — у порядку читання

| Розділ | Простий Python на початку | Інструмент |
|---|---|---|
| [Основи pytest](pytest_basics.md) | перевірки на `assert` і `print`: перше падіння зупиняє все | тест, звіт про падіння, `parametrize`, маркери |
| [Фікстури](fixtures.md) | глобальна змінна і `try/finally`: перевірки ламають одна одну | фікстури, `yield`, scope, `conftest.py`, `tmp_path`, `monkeypatch` |
| [Mock, stub і fake](test_doubles.md) | справжня пошта в тесті, саморобний фейк і записувач викликів | dummy, stub, mock, spy, fake; `patch`, `autospec` |
| [Тестування FastAPI](testing_fastapi.md) | ендпоінт як звичайна функція: валідації й статусів не видно | `TestClient`, `dependency_overrides`, lifespan-залежності, `AsyncClient` |
| [Тести з базою даних](test_databases.md) | `sqlite3`: спільна таблиця, `ROLLBACK`, `COMMIT` у коді, `SAVEPOINT` | транзакція на тест, SQLite проти PostgreSQL, `pytest -n` |
| [Покриття і якість тестів](quality.md) | трасувальник рядків і мутант вручну | покриття гілок, `mutmut`, Hypothesis, мінімальні версії, рецензія AI-коду |

Усі приклади — в [`examples/testing`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing): невеликий застосунок `newsapp` (FastAPI + SQLAlchemy), його тести і папка `demos/` з простими скриптами та навмисно червоними тестами. Запуск — з папки прикладу:

```bash
pip install -r requirements.txt
pytest -q                          # тести застосунку
python demos/plain_setup.py        # будь-який скрипт «простого Python»
pytest -q demos/test_scope_leak.py # будь-який навмисно червоний приклад
```

!!! tip "Інтерактивна схема"
    [CI/CD: від PR до образу в ghcr.io](../interactive/ci_cd_flow.html){ target=_blank }

## На практиці — Zero to Hero

- [Крок 1. Сховище через `Depends` і lifespan-залежність](../tutorials/01_fastapi_basics/depends_and_lifespan.md#tests) — перший `TestClient` і перша підміна залежності.
- [Крок 5. Тестування API](../tutorials/05_api_testing/index.md) — `steps/05_api_testing`: шари тестів, мок мережі, фейковий сервер, `AsyncClient`, покриття, мінімальні версії.
- Маршрут нотаток — [розділ 17](../notes_tutorial/17_testing.md): шари тестів, `dependency_overrides`, покриття й CI на нотатках.

Далі: [Основи pytest](pytest_basics.md) — як pytest знаходить і запускає перевірки, які ти вже писав на простому `assert`.

**Офіційна документація:** [Testing](https://fastapi.tiangolo.com/uk/tutorial/testing/) — `TestClient`; [pytest: Get Started](https://docs.pytest.org/en/stable/getting-started.html) — перший тест.
