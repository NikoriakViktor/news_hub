# notes_api — нотатки з входом (FastAPI)

Користувач входить (`POST /token`, JWT) і працює лише зі своїми нотатками. FastAPI → залежності → `NoteStorage`
(SQLAlchemy 2, sync, SQLite) → кеш списку в Redis (fakeredis, якщо `REDIS_URL` не задано). Python 3.12.

## Команди
- `pytest -m unit` — швидкі тести без HTTP і бази; запускати після кожної зміни
- `pytest` — усі тести (SQLite у тимчасовому файлі + міграції, fakeredis)
- `pytest --cov` — покриття; поріг 100 % з `.coveragerc`
- `alembic revision --autogenerate -m "…"` після зміни `tables.py`; міграцію перечитати очима

## Структура
- `notes_app/routers/` — лише HTTP: прийняти, віддати; SQL тут немає
- `notes_app/dependencies.py` — хто користувач (`CurrentUser`), яке сховище (`StorageDep`), нотатка або 404 (`NoteDep`)
- `notes_app/storage.py` — увесь SQL; `NoteStorage(session, owner_id)` бачить лише нотатки власника
- `notes_app/cache.py` — `NoteCache`, `CachedNoteStorage`: ключ містить owner_id і версію; запис скидає версію
- `openapi.json` — контракт API; записує `python export_openapi.py`, перевіряє `tests/integration/test_contract.py`
- `frontend/src/app.ts` — сторінка; `frontend/src/client/` — згенеровано з `openapi.json`, руками не правити
- `dist/` — сторінка для `app.frontend`; `assets/app.js` збирає `npm run build` з папки `frontend`
- `tests/unit/`, `tests/integration/` — маркер ставиться за папкою (`tests/conftest.py`)

## Правила
- Кожен запит до нотаток — лише через `StorageDep`: власник з токена, ніколи з тіла чи query.
- Чужа нотатка — `404`, не `403`.
- Усе, що кешується для користувача, має в ключі owner_id і скидається після запису.
- Шлях без параметра (`/notes/щось`) оголошуй ПЕРЕД `/notes/{note_id}`.
- Не змінюй наявні тести, щоб вони пройшли. Якщо тест здається хибним — зупинись і поясни чому.
- Нових залежностей не додавай; якщо без неї ніяк — зупинись і поясни, навіщо вона.
- Адреси сторінки (`/`, `/my/4`) не можуть збігатися з адресами API: API завжди має перевагу.
- На сторінці дані з API показуй через `textContent`, ніколи через `innerHTML`.
- Перейменувати чи прибрати поле відповіді — зламати чужі застосунки: спершу спитай. Нове поле додавати можна.
- Секрети — лише зі змінних середовища; `.env` не читати й не комітити.
- Анотації типів скрізь; `log_step(...)` замість `print`; коментарі й docstring — українською.
