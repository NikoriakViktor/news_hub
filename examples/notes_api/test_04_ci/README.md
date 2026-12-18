# test_04_ci: Справжній Redis і CI

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
fastapi dev                        # → http://127.0.0.1:8000/docs
pytest -q                          # тести кроку
pytest -m unit -q                  # лише швидкі тести
pytest --cov -q                    # + покриття (.coveragerc)
docker compose up -d redis
REDIS_URL=redis://localhost:6390/15 pytest --cov -q   # на справжньому Redis
```

Розбір — у книзі: [Zero to Hero: нотатки](https://nikoriakviktor.github.io/news_hub/notes_tutorial/17_testing/).
