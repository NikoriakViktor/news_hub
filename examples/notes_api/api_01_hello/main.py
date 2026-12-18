"""Крок 1. Привіт, FastAPI!

Що нового:
    - створюємо застосунок `app = FastAPI()`;
    - перший ендпоінт: функція + декоратор `@app.get("/")`;
    - функція повертає словник — FastAPI сам робить з нього JSON.

Запуск (з папки цього кроку):
    fastapi dev

Що відкрити:
    http://127.0.0.1:8000/       → {"message": "Привіт, FastAPI!"}
    http://127.0.0.1:8000/docs   → документація, яку ти не писав

Що побачиш у консолі uvicorn (логи запитів — request_log.py):
    ──► GET /                    запит прийшов
        ендпоінт hello           FastAPI викликав нашу функцію
    ◄── 200 GET / · 5.5 мс       відповідь пішла назад
"""
from fastapi import FastAPI

from request_log import log_requests, log_step

# Застосунок. Саме його запускає uvicorn: `main:app` = «файл main.py, змінна app».
app = FastAPI()
log_requests(app)                    # друкує кожен запит у консоль uvicorn (див. request_log.py)


# Декоратор = метод HTTP (GET) + адреса ("/").
# Коли хтось відкриє GET /, FastAPI викличе функцію нижче.
@app.get("/")
def hello():
    """Привітання. Docstring функції FastAPI показує в /docs як опис ендпоінта."""
    log_step("ендпоінт hello")
    return {"message": "Привіт, FastAPI!"}
