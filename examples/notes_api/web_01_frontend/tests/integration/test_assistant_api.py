"""POST /assistant/drafts через HTTP: модель — FakeLLM через dependency_overrides."""
import pytest

from notes_app.llm import FakeLLM, get_llm


@pytest.fixture
def fake_llm(app) -> FakeLLM:
    fake = FakeLLM(['{"notes": [{"title": "Купити молоко", "done": false}, {"title": "Подзвонити мамі", "done": false}]}'])
    app.dependency_overrides[get_llm] = lambda: fake
    return fake


def test_drafts(fake_llm, client, olena) -> None:
    r = client.post("/assistant/drafts", json={"text": "купити молоко і подзвонити мамі"}, headers=olena)
    assert r.status_code == 200
    assert [d["title"] for d in r.json()] == ["Купити молоко", "Подзвонити мамі"]
    assert client.get("/notes/stats", headers=olena).json()["total"] == 3      # чернетки в базу не пишуться


def test_drafts_need_token(fake_llm, client) -> None:
    assert client.post("/assistant/drafts", json={"text": "x"}).status_code == 401
    assert fake_llm.calls == []                                                # модель навіть не викликали


def test_empty_text_422(fake_llm, client, olena) -> None:
    assert client.post("/assistant/drafts", json={"text": ""}, headers=olena).status_code == 422


def test_bad_model_reply_503(fake_llm, client, olena) -> None:
    fake_llm.replies = ["Звісно! Ось ваші нотатки: молоко, мама."]
    r = client.post("/assistant/drafts", json={"text": "x"}, headers=olena)
    assert r.status_code == 503
    assert "не той формат" in r.json()["detail"]


def test_llm_limit(fake_llm, client, olena) -> None:
    codes = [client.post("/assistant/drafts", json={"text": "x"}, headers=olena).status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]
    assert len(fake_llm.calls) == 5                                            # шостий запит до моделі не дійшов


def test_prompt_variant_reaches_model(fake_llm, client, olena) -> None:
    client.post("/assistant/drafts?prompt=v7_low_effort", json={"text": "хліб"}, headers=olena)
    call = fake_llm.calls[0]
    assert call["effort"] == "low" and call["schema"] is not None
    assert call["messages"][0]["content"] == "<text>хліб</text>"


def test_unknown_prompt_422(fake_llm, client, olena) -> None:
    assert client.post("/assistant/drafts?prompt=v99", json={"text": "x"}, headers=olena).status_code == 422
