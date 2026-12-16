# Ядро FastAPI: приклади до Частини III

Кожен скрипт — один розділ книги, від простого до складного. Запуск без сервера: скрипти самі надсилають запити
через `TestClient` і друкують відповіді.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python how_fastapi_reads_demo.py # Що таке FastAPI: декоратор, підпис функції, звідки параметр, Annotated і Query
python path_query_demo.py      # Параметри шляху і запиту
python body_demo.py            # Тіло запиту і валідація
python responses_demo.py       # Відповідь і помилки
python deps_basics_demo.py     # Залежності: Depends
cd bigger_app && python demo.py   # Більший застосунок: APIRouter
cd bigger_app && fastapi dev      # той самий застосунок на справжньому сервері → http://127.0.0.1:8000/docs
```

Час життя залежностей і `max_concurrency` — у [`../fastapi_limits`](../fastapi_limits).
