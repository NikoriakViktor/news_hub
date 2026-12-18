"""Клієнт моделі без мережі: SDK підмінено, перевіряємо, ЩО ми йому передаємо і як обробляємо відповідь."""
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from notes_app import llm
from notes_app.assistant import NoteDrafts
from notes_app.llm import ClaudeClient, FakeLLM, LLMError


def fake_response(text: str = '{"notes": []}', stop_reason: str = "end_turn") -> SimpleNamespace:
    return SimpleNamespace(content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
                           stop_reason=stop_reason, model="claude-opus-5-5",
                           usage=SimpleNamespace(input_tokens=120, output_tokens=30))


@pytest.fixture
def claude(monkeypatch) -> tuple[ClaudeClient, list[dict]]:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    client = ClaudeClient()
    sent: list[dict] = []

    def create(**kwargs):
        sent.append(kwargs)
        return fake_response()

    monkeypatch.setattr(client._client.beta.messages, "create", create)
    return client, sent


def test_claude_request_shape(claude) -> None:
    client, sent = claude
    reply = client.complete(messages=[{"role": "user", "content": "привіт"}], system="ти помічник",
                            schema=NoteDrafts, effort="low")
    assert reply.text == '{"notes": []}' and (reply.input_tokens, reply.output_tokens) == (120, 30)
    request = sent[0]
    assert request["model"] == "claude-opus-5-5"
    assert request["system"] == "ти помічник"
    assert request["output_config"]["effort"] == "low"
    assert request["output_config"]["format"]["type"] == "json_schema"
    assert request["fallbacks"] == "default"                     # запасна модель, якщо ця відмовить


def test_claude_minimal_request(claude) -> None:
    client, sent = claude
    client.complete(messages=[{"role": "user", "content": "привіт"}])
    assert "system" not in sent[0]
    assert sent[0]["output_config"] == {"effort": "medium"}        # effort завжди явно: LLM_EFFORT, за замовчуванням medium


@pytest.mark.parametrize(("stop_reason", "message"), [("refusal", "відмовився"), ("max_tokens", "обрізано")])
def test_bad_stop_reason_is_error(claude, monkeypatch, stop_reason, message) -> None:
    client, _ = claude
    monkeypatch.setattr(client._client.beta.messages, "create", lambda **_: fake_response(stop_reason=stop_reason))
    with pytest.raises(LLMError, match=message):
        client.complete(messages=[{"role": "user", "content": "x"}])


def test_api_error_is_llm_error(claude, monkeypatch) -> None:
    client, _ = claude

    def fail(**_):
        raise anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))

    monkeypatch.setattr(client._client.beta.messages, "create", fail)
    with pytest.raises(LLMError, match="APIConnectionError"):
        client.complete(messages=[{"role": "user", "content": "x"}])


def test_no_credentials_is_llm_error(claude, monkeypatch) -> None:
    """Без ANTHROPIC_API_KEY і без `ant auth login` SDK кидає TypeError ще до запиту. Текст — справжній, з SDK 2.22."""
    client, _ = claude

    def no_credentials(**kwargs):
        raise TypeError('"Could not resolve authentication method. Expected one of api_key, auth_token, or credentials '
                        'to be set. Or for the `Authorization` header to be explicitly omitted"')

    monkeypatch.setattr(client._client.beta.messages, "create", no_credentials)
    with pytest.raises(LLMError, match="немає облікових даних"):             # ендпоінт → 503, а не 500
        client.complete(messages=[{"role": "user", "content": "x"}])


def test_other_type_error_is_not_hidden(claude, monkeypatch) -> None:
    client, _ = claude

    def broken(**kwargs):
        raise TypeError("unexpected keyword argument 'temperature'")

    monkeypatch.setattr(client._client.beta.messages, "create", broken)
    with pytest.raises(TypeError, match="temperature"):                     # помилка в нашому коді — не ховаємо
        client.complete(messages=[{"role": "user", "content": "x"}])


def test_fake_llm_remembers_calls() -> None:
    fake = FakeLLM(["перша", "друга"])
    assert [fake.complete(messages=[]).text for _ in range(3)] == ["перша", "друга", "друга"]
    assert len(fake.calls) == 3


def test_get_llm_providers(monkeypatch) -> None:
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert isinstance(next(llm.get_llm()), FakeLLM)                # без налаштувань — без мережі й рахунку
    monkeypatch.setenv("LLM_PROVIDER", "claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    dependency = llm.get_llm()
    assert isinstance(next(dependency), ClaudeClient)
    dependency.close()                                             # finally: client.close()
    monkeypatch.setenv("LLM_PROVIDER", "gpt")
    with pytest.raises(ValueError, match="невідомий"):
        next(llm.get_llm())
