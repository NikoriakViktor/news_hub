# ai_01_agent_setup: Проєкт для AI-агента: CLAUDE.md, дозволи, hook

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
fastapi dev                        # → http://127.0.0.1:8000/docs
pytest -q                          # тести кроку
pytest --cov -q                    # + покриття (.coveragerc)
docker compose up -d redis
REDIS_URL=redis://localhost:6390/15 pytest --cov -q   # на справжньому Redis
```

Розбір — у книзі: [Zero to Hero: нотатки](https://nikoriakviktor.github.io/news_hub/notes_tutorial/18_ai_agent/).
