"""Виклик LLM «руками»: лише стандартна бібліотека, без SDK і без мережі.

    python llm_plain_demo.py

Запит збирається (urllib.request.Request), але НЕ надсилається. Відповіді «моделі» — заготовлені рядки:
так виглядають типові відповіді, коли модель просять «поверни JSON» лише словами в промпті.
Те саме з SDK і Pydantic — llm_api_demo.py. Розбір — сторінка книги «LLM API» (Частина IX).
"""
import json
import urllib.request

TOPICS = {"Політика", "Економіка", "Спорт", "Інше"}


def build_request(messages: list[dict[str, str]], system: str) -> urllib.request.Request:
    """Те саме, що надсилає SDK: POST з JSON-тілом, ключем і версією API в заголовках."""
    body = {"model": "demo-model", "max_tokens": 300, "system": system, "messages": messages}
    return urllib.request.Request(
        "https://api.anthropic.com/v1/messages", method="POST",
        data=json.dumps(body, ensure_ascii=False).encode(),
        headers={"Authorization": "Bearer <ключ>", "Content-Type": "application/json",
                 "anthropic-version": "2026-10-21"},
    )


def check_by_hand(text: str) -> str:
    """Розібрати відповідь і перевірити кожне поле своїм if."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        return f"не JSON: {error.msg}"
    if not isinstance(data, dict):
        return "не об'єкт"
    if data.get("category") not in TOPICS:
        return f"тема {data.get('category')!r} поза переліком"
    if not isinstance(data.get("summary"), str) or len(data["summary"]) < 5:
        return "summary: рядок від 5 символів"
    return f"ok: {data}"


def main() -> None:
    print("--- 1. запит — звичайний HTTP POST з JSON")
    system = "Аналізуй новину. Поверни JSON з полями summary і category."
    request = build_request([{"role": "user", "content": "<news>НБУ знизив облікову ставку до 13%</news>"}], system)
    print(f"   {request.method} {request.full_url}")
    print(f"   тіло: {json.loads(request.data)}")

    print("--- 2. «поверни JSON» лише словами: що приходить у відповідь")
    replies = {
        "чистий JSON": '{"summary": "НБУ знизив ставку", "category": "Економіка"}',
        "з передмовою": 'Звісно! Ось аналіз: {"summary": "НБУ знизив ставку", "category": "Економіка"}',
        "у ```-блоці": '```json\n{"summary": "НБУ знизив ставку", "category": "Економіка"}\n```',
        "своя тема": '{"summary": "НБУ знизив ставку", "category": "Фінанси"}',
        "обрізано": '{"summary": "НБУ знизив облікову ставку до 13% річн',
    }
    for label, text in replies.items():
        print(f"   {label:<14} → {check_by_hand(text)}")

    print("--- 3. модель нічого не пам'ятає: розмову надсилаєш щоразу")
    history: list[dict[str, str]] = []
    for question, answer in [("Що таке облікова ставка?", "Ціна грошей для банків."),
                             ("А навіщо її знижують?", "Щоб кредити дешевшали.")]:
        history.append({"role": "user", "content": question})
        request = build_request(history, "Ти пояснюєш економіку просто.")
        print(f"   запит з {len(history)} повідомл., тіло {len(request.data)} байтів")
        history.append({"role": "assistant", "content": answer})


if __name__ == "__main__":
    main()
