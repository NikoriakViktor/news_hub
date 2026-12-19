# Крок 7: приклади до розділів про LLM API

Скрипти до сторінок [кроку 7](../../docs/tutorials/07_llm_api/index.md). Імпортують код з `steps/07_llm_api`
(шлях додає `_step.py`), тож залежності — з `steps/07_llm_api/requirements.txt`.

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

**Linux / macOS:**

```bash
pip install -r steps/07_llm_api/requirements.txt
python examples/llm_api/plain_python_demo.py   # правила за основами слів; збій рядком потрапляє в «базу»
python examples/llm_api/client_demo.py         # make_llm за змінними; FakeLLM за сценарієм
python examples/llm_api/blocking_demo.py       # time.sleep vs to_thread vs asyncio.sleep
python examples/llm_api/pool_demo.py           # GeminiClient: пул моделей, коди помилок, повтор 503
python examples/llm_api/schema_demo.py         # JSON Schema з NewsAnalysis, погані відповіді, один повтор
python examples/llm_api/prompt_demo.py         # наївний промпт vs build_prompt, ін'єкція на виході
python examples/llm_api/breaker_demo.py        # лічильник у пам'яті, GET+SET vs INCR, CircuitBreaker
REDIS_URL=redis://localhost:6379/5 python examples/llm_api/breaker_demo.py   # гонку видно лише на справжньому Redis
python examples/llm_api/cache_demo.py          # словник за id vs AnalysisCache за хешем тексту
python examples/llm_api/api_demo.py            # TestClient: 502, breaker → 503, фонова задача
```

**Windows** (PowerShell):

```powershell
pip install -r steps/07_llm_api/requirements.txt
python examples/llm_api/plain_python_demo.py   # правила за основами слів; збій рядком потрапляє в «базу»
python examples/llm_api/client_demo.py         # make_llm за змінними; FakeLLM за сценарієм
python examples/llm_api/blocking_demo.py       # time.sleep vs to_thread vs asyncio.sleep
python examples/llm_api/pool_demo.py           # GeminiClient: пул моделей, коди помилок, повтор 503
python examples/llm_api/schema_demo.py         # JSON Schema з NewsAnalysis, погані відповіді, один повтор
python examples/llm_api/prompt_demo.py         # наївний промпт vs build_prompt, ін'єкція на виході
python examples/llm_api/breaker_demo.py        # лічильник у пам'яті, GET+SET vs INCR, CircuitBreaker
$env:REDIS_URL = "redis://localhost:6379/5"; python examples/llm_api/breaker_demo.py   # гонку видно лише на справжньому Redis
python examples/llm_api/cache_demo.py          # словник за id vs AnalysisCache за хешем тексту
python examples/llm_api/api_demo.py            # TestClient: 502, breaker → 503, фонова задача
```

**Мережі й ключів не потрібно.** Модель — `FakeLLM` або підмінений `client.aio.models`; ключі в скриптах
несправжні (`test-key-not-real`), клієнти з ними нікуди не ходять.
