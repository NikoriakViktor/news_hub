# db_03_orm: ORM: клас = таблиця

**Linux / macOS** (bash, zsh):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
fastapi dev   # → http://127.0.0.1:8000/docs
pytest -q     # тести кроку
```

**Windows** (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
fastapi dev   # → http://127.0.0.1:8000/docs
pytest -q     # тести кроку
```

Python 3.11+, WSL, типові помилки («running scripts is disabled», зайнятий порт, Windows блокує бібліотеку): [Запуск прикладів](../../RUNNING.md).

Розбір — у книзі: [Zero to Hero: нотатки](https://nikoriak.dev/news_hub/notes_tutorial/10_orm/).
## Сторінка `/`: нотатки і шлях кожного запиту

`fastapi dev` → http://127.0.0.1:8000/. Ліворуч — звичайний застосунок нотаток: додати, знайти, відфільтрувати, позначити виконаною (галочка), перейменувати (подвійний клік), видалити. Кожна дія — запит до того самого API, що в `/docs`. Праворуч — **шлях цього запиту**:

```text
1 HTTP-запит → 2 FastAPI: маршрут → 3 Pydantic: вхід → 4 Залежності → 5 Ендпоінт → 6 Сховище → SQLAlchemy → 7 База → 8 Pydantic: вихід → JSON
```

Шари, які запит пройшов, зелені. Шар, де він зупинився, червоний. Під смужкою три панелі: ① запит (метод, адреса, тіло), ② що виконав сервер (залежності, ендпоінт, кожен SQL з параметрами), ③ відповідь (статус, час, JSON). Блок «А що буде, якщо…» надсилає хибні запити.

Справжні кроки з консолі (сторінка показує те саме):

```text
201 POST /notes  тіло: {"title": "Купити хліб"}
    залежність get_session: відкрили сесію
    ендпоінт create_note(note=NoteCreate(title='Купити хліб', done=False))
    SQL  INSERT INTO notes (title, done) VALUES (?, ?)   параметри: ('Купити хліб', 0)
    SQL  COMMIT
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (4,)
    залежність get_session: закриваємо сесію

422 POST /notes  тіло: {"title": ""}
    залежність get_session: відкрили сесію
    залежність get_session: закриваємо сесію

404 GET /notes/999
    залежність get_session: відкрили сесію
    залежність get_note_or_404(note_id=999)
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (999,)
    залежність get_session: закриваємо сесію

404 GET /nothing
    (жодного кроку: FastAPI відповів сам)
```

Що з цього видно:

| Запит | Де зупинився | SQL |
|---|---|---|
| `POST {"title": "Купити хліб"}` | дійшов до кінця | 3: `INSERT`, `COMMIT`, `SELECT` (це `session.refresh(row)`) |
| `POST {"title": ""}` | Pydantic: `min_length=1` | 0: сесію вже відкрили, але ендпоінт не викликався |
| `GET /notes/999` | залежність `get_note_or_404` | 1: шукала в базі, не знайшла → 404 |
| `GET /nothing` | маршрут | 0: наш код не викликався взагалі |

Однаковий статус 404 — дві різні зупинки: «немає адреси» і «немає нотатки». Різниця видна лише в кроках.

Як це зроблено: `routers/notes.py` не змінився. `request_log.py` і так збирав кроки запиту для консолі, тепер він ще й запам'ятовує останні 50 і ставить заголовок `X-Trace-Id`. `debug_page.py` віддає сторінку `/` і кроки за номером (`/debug/traces/{id}`). У `/docs` їх не видно: це не частина API нотаток.
