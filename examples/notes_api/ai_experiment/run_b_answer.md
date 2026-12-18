<!-- Відповідь агента дослівно. Claude Code 2.1.352, claude -p; ходів: 14, вартість: $0.38, час: 33 с -->

I've written the `GET /notes/stats` endpoint, but I couldn't confirm that `tests/integration/test_stats.py` goes green: every `pytest` run I tried needed your approval. I haven't touched the tests.

The only automatic check was the project hook that runs `pytest -m unit` after each edit. It failed twice, both times on the two edits to `storage.py`. At that point `storage.py` already imported `NoteStats` but `schemas.py` didn't define it yet. The hook didn't report a failure after the next edits to `schemas.py` and `notes.py`, so the unit tests most likely pass now. That's only unit tests; the integration tests and coverage never ran.

**What changed:**
- **`notes_app/schemas.py`**: a new `NoteStats` response model with `total`, `done` and `open`. The docs test checks for this name.
- **`notes_app/storage.py`**: a new `NoteStorage.stats()` method. It counts the owner's notes and their done notes in one query, and works out `open` as total minus done.
- **`notes_app/routers/notes.py`**: the `GET /notes/stats` endpoint, titled "Статистика нотаток" in the docs and placed before `/{note_id}`.

The counts aren't cached in Redis. It's a cheap count query, and with no cache nothing can go stale after a note is created, changed or deleted.

**Please run:** `pytest -m unit`, then `pytest`, then `pytest --cov` (the coverage threshold is 100%).

**What the tests don't check:**
- A user with no notes. It should return `{"total": 0, "done": 0, "open": 0}`.
- That one user's numbers leave out another user's notes. Taras's notes aren't counted for Olena.
- A request without a token. It should get 401 like the rest of `/notes`.
- Counts after a note is deleted.
- The query uses `COUNT(*) FILTER (WHERE …)`, which needs SQLite 3.30 or later. Python 3.12's bundled SQLite is new enough.
