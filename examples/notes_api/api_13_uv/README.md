# api_13_uv: той самий проєкт, але з uv

Код і тести — як у [`api_12_project`](../api_12_project). Замість `requirements.txt` — `pyproject.toml`, `uv.lock` і `.python-version`.

[Встанови `uv`](https://docs.astral.sh/uv/getting-started/installation/) один раз на комп'ютер. Далі команди однакові на Linux, macOS і Windows:

```bash
uv run fastapi dev   # → http://127.0.0.1:8000/docs
uv run pytest -q     # тести кроку
```

Розбір — у книзі: [FastAPI і uv](https://nikoriak.dev/news_hub/notes_tutorial/07b_uv_project/).
