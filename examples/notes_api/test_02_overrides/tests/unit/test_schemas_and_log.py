"""Моделі Pydantic і журнал запитів: перевіряємо без HTTP — швидше і точніше, ніж через 422."""
import pytest
from pydantic import ValidationError

from notes_app.request_log import _short_body
from notes_app.schemas import NoteCreate, NoteUpdate, UserCreate


def test_note_create_rules() -> None:
    assert NoteCreate(title="Хліб").done is False
    with pytest.raises(ValidationError) as error:
        NoteCreate(title="")
    assert error.value.errors()[0]["type"] == "string_too_short"


def test_note_update_null_is_error_but_missing_is_ok() -> None:
    assert NoteUpdate().model_dump(exclude_unset=True) == {}
    with pytest.raises(ValidationError, match="не може бути null"):
        NoteUpdate(title=None)


def test_username_rules() -> None:
    with pytest.raises(ValidationError):
        UserCreate(username="Марта", password="Sup3r-secret!")
    with pytest.raises(ValidationError):
        UserCreate(username="marta", password="short")


def test_password_hidden_in_log() -> None:
    assert _short_body(b'{"username": "marta", "password": "x"}') == '{"username": "marta", "password": "***"}'
    assert _short_body(b"username=olena&password=x") == "username=olena&password=***"
