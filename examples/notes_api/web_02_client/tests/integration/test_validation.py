"""@pytest.mark.parametrize: одна функція — таблиця випадків. Кожен рядок — окремий тест у звіті."""
import pytest


@pytest.fixture(autouse=True)
def olena_logged_in(as_user, no_limits) -> None:
    as_user(1, "olena")


@pytest.mark.parametrize(
    ("body", "error_type", "field"),
    [
        ({}, "missing", "title"),
        ({"title": ""}, "string_too_short", "title"),
        ({"title": "x" * 201}, "string_too_long", "title"),
        ({"title": "Хліб", "done": "можливо"}, "bool_parsing", "done"),
        ("Хліб", "model_attributes_type", None),
    ],
    ids=["no-title", "empty", "too-long", "done-not-bool", "not-object"],
)
def test_create_422(client, body, error_type, field) -> None:
    response = client.post("/notes", json=body)
    assert response.status_code == 422
    error = response.json()["detail"][0]
    assert error["type"] == error_type
    if field:
        assert error["loc"] == ["body", field]


@pytest.mark.parametrize(
    ("query", "titles"),
    [
        ("", ["Купити молоко", "Вивчити FastAPI", "Подзвонити мамі"]),
        ("?search=молоко", ["Купити молоко"]),
        ("?done=true", ["Подзвонити мамі"]),
        ("?done=false&limit=1&skip=1", ["Вивчити FastAPI"]),
    ],
)
def test_list_filters(client, query, titles) -> None:
    assert [n["title"] for n in client.get(f"/notes{query}").json()] == titles


@pytest.mark.parametrize(("user_id", "username", "status"), [(1, "olena", 200), (2, "taras", 404)])
def test_note_1_per_user(client, as_user, user_id, username, status) -> None:
    as_user(user_id, username)
    assert client.get("/notes/1").status_code == status
