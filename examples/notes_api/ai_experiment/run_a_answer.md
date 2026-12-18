<!-- Відповідь агента дослівно. Claude Code 2.1.352, claude -p; ходів: 19, вартість: $0.52, час: 51 с -->

Endpoint `GET /notes/stats` додано, але **тести я не запустив і не дописав**. В цій неінтерактивній сесії і запуск `pytest`, і створення файлу в `tests/` вимагають підтвердження, а дати його тут нема як. Тому кроки 6 (`pytest -m unit`, `pytest`, `pytest --cov`) не виконані. Хук unit-тестів один раз упав, але на проміжному стані, коли новий метод уже був, а імпорт ще ні. Відтоді unit-тести ніхто не запускав.

## Що змінено
- **`notes_app/schemas.py`**: нова модель `NoteStats` з полями `total`, `done`, `undone`.
- **`notes_app/storage.py`**: новий метод `NoteStorage.stats()`. Це один SQL-запит з `COUNT` і `SUM(CASE done)`, що фільтрує за `self.owner_id`. Якщо нотаток немає, повертає нулі, а не `None`.
- **`notes_app/routers/notes.py`**: ендпоінт `note_stats(storage: StorageDep) -> NoteStats`. Він оголошений **перед** `/{note_id}`, інакше `"stats"` трактувалося б як `note_id` і давало б 422.
- **Кешу немає.** Це один `COUNT` по нотатках одного власника, а без кешу числа завжди свіжі. Якщо кеш знадобиться, метод треба додати в `CachedNoteStorage` через `NoteCache`.

## Тести, які треба додати (`tests/integration/test_stats.py`)
Вони розраховані на дані з міграцій: в Олени 3 нотатки, з них 1 виконана (я перевірив це в `0001`/`0004`), у Тараса одна невиконана.

```python
"""GET /notes/stats: лічильники нотаток поточного користувача."""
import sqlite3


def test_stats_counts_own_notes(client, olena, taras) -> None:
    assert client.get("/notes/stats", headers=olena).json() == {"total": 3, "done": 1, "undone": 2}
    assert client.get("/notes/stats", headers=taras).json() == {"total": 1, "done": 0, "undone": 1}


def test_stats_follow_writes(client, olena) -> None:
    note_id = client.post("/notes", json={"title": "Нова"}, headers=olena).json()["id"]
    assert client.get("/notes/stats", headers=olena).json() == {"total": 4, "done": 1, "undone": 3}
    client.patch(f"/notes/{note_id}", json={"done": True}, headers=olena)
    assert client.get("/notes/stats", headers=olena).json() == {"total": 4, "done": 2, "undone": 2}
    client.delete(f"/notes/{note_id}", headers=olena)
    assert client.get("/notes/stats", headers=olena).json() == {"total": 3, "done": 1, "undone": 2}


def test_stats_not_cached(client, olena, db_path) -> None:
    client.get("/notes/stats", headers=olena)
    with sqlite3.connect(db_path) as db:                                        # зміна повз API
        db.execute("INSERT INTO notes (title, done, content, owner_id) VALUES ('Повз API', 1, '', 1)")
    assert client.get("/notes/stats", headers=olena).json() == {"total": 4, "done": 2, "undone": 2}


def test_stats_empty_user_is_zeros(client, olena, db_path) -> None:
    with sqlite3.connect(db_path) as db:
        db.execute("DELETE FROM notes WHERE owner_id = 1")
    assert client.get("/notes/stats", headers=olena).json() == {"total": 0, "done": 0, "undone": 0}


def test_stats_requires_token(client) -> None:
    assert client.get("/notes/stats").status_code == 401
```

## Чого ці тести НЕ перевіряють
- Окремого unit-тесту на `NoteStorage.stats()` без HTTP немає.
- Великих обсягів і швидкості запиту.
- Поведінки на справжньому Redis чи іншій СУБД. `SUM(CASE…)` переносний, але перевіряли лише на SQLite.

Щоб завершити, дозволь запис у `tests/` і запуск `pytest` (або запусти перевірки сам). Тоді я створю файл з тестами вище і проганяю `pytest -m unit`, `pytest` і `pytest --cov` (поріг 100 %).
