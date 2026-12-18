# llm_02_prompt_variants: Промпт-інжиніринг: сім варіантів і eval

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
fastapi dev                        # → http://127.0.0.1:8000/docs
pytest -q                          # тести кроку
pytest --cov -q                    # + покриття (.coveragerc)
python -m evals.report             # таблиця зі справжніх відповідей Claude (без ключа)
cp .env.example .env               # ключ Claude: ANTHROPIC_API_KEY (або `ant auth login`)
set -a; source .env; set +a; LLM_PROVIDER=claude fastapi dev   # справжня модель
docker compose up -d redis
REDIS_URL=redis://localhost:6390/15 pytest --cov -q   # на справжньому Redis
```

Розбір — у книзі: [Zero to Hero: нотатки](https://nikoriakviktor.github.io/news_hub/notes_tutorial/19_llm/).
