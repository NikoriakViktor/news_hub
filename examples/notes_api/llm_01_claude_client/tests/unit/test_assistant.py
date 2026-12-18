"""Промпт і розбір відповіді — без моделі: FakeLLM показує, який саме текст пішов би в Claude."""
import pytest

from notes_app.assistant import extract_notes, parse_drafts
from notes_app.llm import FakeLLM, LLMError


def test_text_goes_into_prompt() -> None:
    fake = FakeLLM()
    extract_notes("Купити молоко", fake)
    prompt = fake.calls[0]["messages"][0]["content"]
    assert prompt.endswith("Текст: Купити молоко")
    assert '{"notes": [{"title": "…", "done": false}]}' in prompt          # {{ }} у шаблоні → { } у промпті


def test_parse_plain_and_fenced_json() -> None:
    plain = '{"notes": [{"title": "Хліб", "done": true}]}'
    assert parse_drafts(plain)[0].done is True
    assert parse_drafts(f"```json\n{plain}\n```")[0].title == "Хліб"


@pytest.mark.parametrize("reply", ["Ось ваші нотатки: молоко", '{"notes": [{"title": ""}]}', '{"items": []}'],
                         ids=["not-json", "empty-title", "wrong-key"])
def test_bad_reply_is_llm_error(reply) -> None:
    with pytest.raises(LLMError, match="не той формат"):
        parse_drafts(reply)
