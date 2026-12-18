# django_mw: ті самі middleware і кеш у Django

Для порівняння з `mw_01_middleware` і `mw_03_redis_cache`: нотатки в пам'яті, три middleware-класи, кеш списку.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py runserver 8001    # → http://127.0.0.1:8001/notes
python manage.py test notes        # тести
REDIS_URL=redis://localhost:6379/0 python manage.py runserver 8001   # кеш у справжньому Redis
```

Розбір — у книзі: [Zero to Hero: нотатки](https://nikoriakviktor.github.io/news_hub/notes_tutorial/12_middleware/).
