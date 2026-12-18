# db_04_alembic: Міграції Alembic

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head                 # спершу: таблиці (як migrate у Django)
fastapi dev                        # → http://127.0.0.1:8000/docs
pytest -q                          # тести кроку
```

Розбір — у книзі: [Zero to Hero: нотатки](https://nikoriakviktor.github.io/news_hub/notes_tutorial/11_migrations/).
