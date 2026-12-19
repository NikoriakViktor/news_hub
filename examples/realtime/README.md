# Потоки у FastAPI: SSE, WebSocket, webhooks

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

```bash
pip install -r requirements.txt
python realtime_demo.py
```

- `GET /events/news` — Server-Sent Events через вбудований `fastapi.sse` (FastAPI ≥ 0.135), `Last-Event-ID`;
- `WS /ws/chat?token=secret-token` — WebSocket з автентифікацією через `Depends` і `WebSocketException`, розсилка без падіння на зниклих клієнтах;
- `app.webhooks` — опис webhook, який надсилає сервер, у розділі `webhooks` OpenAPI.

Ті самі стилі на метеоданих, разом із GraphQL і gRPC, — `../meteo_api/api_styles_demo.py`. Розбір — сторінка книги «Які бувають API» (Частина I).
