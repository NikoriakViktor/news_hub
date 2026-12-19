# Zero to Hero: нотатки — простий старт { #notes-route }

> Код маршруту: [`examples/notes_api`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api) — 32 кроки, кожен у своїй папці, кожен з тестами, і Django-версія для порівняння (`django_mw`).
> Наступний рівень: [Zero to Hero: новинний агрегатор](../tutorials/README.md).

> **Що ти винесеш з цього маршруту.** Ти збереш API нотаток на FastAPI з нуля: від одного рядка «Привіт» до проєкту з кількох файлів, у якого нотатки лежать у базі даних і переживають перезапуск сервера. По дорозі ти побачиш, як FastAPI бере дані з адреси й тіла запиту, як Pydantic перевіряє їх, як працюють залежності, а потім — як ті самі нотатки переїжджають зі словника в SQLite: спершу на сирому SQL, потім через SQLAlchemy і міграції Alembic. Далі — middleware, кеш і вхід за токеном, а все це ти доведеш тестами, що запускаються в CI, доручиш частину роботи AI-агентові — так, щоб його код теж перевіряли тести, — і вбудуєш мовну модель у сам застосунок, навчившись писати й порівнювати промпти. Наприкінці ти чесно порівняєш FastAPI з Django.

## Історія: сайт є, а застосунку нема { #story }

Марта зробила сайт нотаток на Django. Там усе як треба: моделі в `models.py`, форми, шаблони, адмінка, вхід. Користувачі задоволені.

Потім прийшов Тарас. Він пише мобільний застосунок і хоче показувати в ньому ті самі нотатки. «Дай мені API, — каже він. — Мені не потрібні твої HTML-сторінки, мені потрібен JSON: список нотаток, одна нотатка, створити, змінити, видалити».

??? question "Подумай: чому Тарасу не підходять сторінки сайту, хоча на них ті самі нотатки?"
    Сторінка сайту — це HTML для людини: заголовки, кнопки, стилі. Застосунку на телефоні все це не потрібне, він малює екран сам. Йому потрібні **дані**: `{"id": 1, "title": "Купити молоко", "done": false}`. Вирізати їх з HTML — крихко: змінилась верстка, і застосунок зламався.

    Тому сервер має давати окремі адреси, які відповідають чистими даними у форматі JSON. Такий набір адрес і правил — це **API**.

Марта могла б додати API до Django через бібліотеку DRF. Але вона вирішує спробувати FastAPI — фреймворк, створений саме для API. І ми пройдемо цей шлях разом з нею, на тих самих знайомих нотатках.

## Чому нотатки, а не одразу новини { #why-notes }

У книзі є великий наскрізний проєкт — [новинний агрегатор](../tutorials/README.md). Там з перших кроків з'являються парсер сторінок, асинхронні запити, знімки даних. Це справжній проєкт, але на старті в ньому забагато нового одночасно.

Нотатки — найпростіша предметна область, яку всі розуміють: текст, «виконано чи ні», номер. Нічого не треба завантажувати з інтернету. Тому кожен крок цього маршруту додає **одну** нову ідею FastAPI, а все інше лишається знайомим.

| | Нотатки (цей маршрут) | Новинний агрегатор |
|---|---|---|
| дані | три нотатки, які пишеш сам | новини з сайту, парсер, знімок |
| перший API | один рядок «Привіт» | API над готовим парсером |
| база | SQLite: спершу сирий SQL, потім SQLAlchemy | async SQLAlchemy, PostgreSQL з першого кроку бази |
| для кого | вперше бачиш FastAPI; знаєш Django | пройшов нотатки або вже писав API |

## Маршрут { #route }

```mermaid
flowchart LR
    subgraph api["Частина 1. API нотаток у пам'яті"]
        direction LR
        a1["1–2<br>перший API"] --> a3["3–5<br>читаємо"] --> a6["6–8<br>пишемо, CRUD"] --> a9["9–11<br>правила,<br>залежності"] --> a12["12<br>проєкт з файлів"]
    end
    subgraph db["Частина 2. Нотатки в базі"]
        direction LR
        d1["db 1<br>сирий SQL"] --> d2["db 2<br>engine"] --> d3["db 3<br>ORM"] --> d4["db 4<br>міграції"]
    end
    subgraph mw["Частина 3. Навколо кожного запиту"]
        direction LR
        m1["mw 1–2<br>middleware"] --> m3["mw 3<br>кеш Redis"] --> m4["mw 4<br>rate limit"]
    end
    subgraph auth["Частина 4. Хто робить запит"]
        direction LR
        u1["auth 1–2<br>паролі, JWT"] --> u3["auth 3–4<br>свої нотатки"]
    end
    subgraph tst["Частина 5. Перевірено"]
        direction LR
        t1["test 1–2<br>шари, підміна"] --> t3["test 3–4<br>покриття, CI"]
    end
    subgraph ai["Частина 6. Помічник"]
        direction LR
        i1["ai 1<br>проєкт для агента"] --> i2["ai 2<br>специфікація, рецензія"]
    end
    a12 --> d1
    d4 --> m1
    m4 --> u1
    u3 --> t1
    t3 --> i1
    i2 --> next["Django чи FastAPI?<br>Далі — новини"]
    class a1,a3,a6,a9,a12,d1,d2,d3,d4,m1,m3,m4,u1,u3,t1,t3,i1 step;
    class i2 success;
    class next decision;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

| Розділ | Що нового | Код |
|---|---|---|
| [1. Перший API](01_first_api.md) | `FastAPI()`, ендпоінт, `/docs`, кілька адрес | `api_01_hello`, `api_02_more_endpoints` |
| [2. Читаємо](02_reading.md) | параметр шляху, `404`, параметри рядка запиту `?search=` | `api_03`–`api_05` |
| [3. Пишемо](03_writing.md) | `POST`, тіло JSON, модель `NoteCreate`, модель відповіді, клієнт `requests` | `api_06`, `api_07`, `client` |
| [4. Змінюємо й видаляємо](04_crud.md) | `PATCH`, `DELETE`, `204` | `api_08_crud` |
| [5. Правила і документація](05_rules_docs.md) | `Field`, `Query`, `summary`, `tags` | `api_09_validation_docs` |
| [6. Залежності](06_dependencies.md) | `Depends`, модель параметрів, ланцюжок, `yield` | `api_10`, `api_11` |
| [7. Проєкт з файлів](07_project.md) | `APIRouter`, сховище `scope="lifespan"`, `-> Note` | `api_12_project` |
| [8. Записник забуває все](08_raw_sql.md) | SQLite, сирий SQL, з'єднання на запит, SQL-ін'єкція | `db_01_sqlite_raw` |
| [9. SQLAlchemy: перекладач](09_engine.md) | `engine`, пул з'єднань, `text()`, `:name` | `db_02_engine_text` |
| [10. ORM: клас = таблиця](10_orm.md) | `NoteRow`, `select()`, сесія, `from_attributes` | `db_03_orm` |
| [11. Міграції](11_migrations.md) | Alembic, нове поле без втрати даних | `db_04_alembic` |
| [11+. Увесь проєкт: Django ORM і SQLAlchemy](11b_whole_project.md) | усі таблиці Django-проєкту нотаток на SQLAlchemy; п'ять підмов SQL (DDL, DML, DQL, TCL, DCL) на PostgreSQL; міграції Django ↔ Alembic | `orm_compare` |
| [12. Middleware](12_middleware.md) | код до і після кожного запиту, «цибуля», CORS, GZip; ті самі middleware у Django | `mw_01_middleware`, `mw_02_builtin`, `django_mw` |
| [13. Кеш у Redis](13_cache.md) | Redis, однаковий запит без SQL, скидання кешу версією | `mw_03_redis_cache` |
| [14. Rate limit](14_rate_limit.md) | не більше N змін за хвилину, `429`, `Retry-After` | `mw_04_rate_limit` |
| [15. Хто ти: паролі й токени](15_auth.md) | користувачі, хеш пароля Argon2, вхід `POST /token`, JWT, `401` | `auth_01_users`, `auth_02_token` |
| [16. Свої нотатки](16_owner.md) | власник нотатки, чужа → `404`, кеш на користувача, ліміт спроб входу | `auth_03_owner`, `auth_04_login_limit` |
| [17. Перевірено: тести](17_testing.md) | unit та integration, маркери, `dependency_overrides`, `parametrize`, покриття гілок, справжній Redis, CI | `test_01_layers` … `test_04_ci` |
| [18. Помічник: AI-агент у проєкті](18_ai_agent.md) | `CLAUDE.md`, дозволи `allow`/`ask`/`deny`, hook після кожної правки, skill; два справжні запуски агента: словами проти тестів-специфікації, рецензія | `ai_01_agent_setup`, `ai_02_spec_review`, `ai_experiment` |
| [19. Помічник у застосунку: LLM API](19_llm.md) | Claude за інтерфейсом, `FakeLLM` у тестах, відповідь моделі через Pydantic, ліміт; сім варіантів промпту й eval на справжніх відповідях | `llm_01_claude_client`, `llm_02_prompt_variants` |
| [20. Django чи FastAPI](django_or_fastapi.md) | що дає кожен, що обрати | — |
| [21. Далі: новини](next.md) | як читати новинний агрегатор після нотаток | — |

## Як працювати { #how-to-work }

1. **Читай розділ** — він розповідає історію кроку: яка проблема, яка ідея, що змінилось у коді.
2. **Відкрий папку кроку** з таблиці. Кожен крок — окремий проєкт: свій `main.py` (з кроку 12 — пакет `notes_app/`), `requirements.txt`, тести.
3. **Запусти** з папки кроку:

    ```bash
    python -m venv .venv
    source .venv/bin/activate          # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    fastapi dev                        # → http://127.0.0.1:8000/docs
    ```

4. **Дивись у термінал сервера.** Кожен крок друкує, що прийшло, які функції викликались, що пішло назад, а в частині 2 — ще й кожен SQL-запит:

    ```text
    ──► GET /notes/2                         запит прийшов на сервер
        ендпоінт get_note(note_id=2)         яку нашу функцію викликав FastAPI і з якими значеннями
    ◄── 200 GET /notes/2 · 1.2 мс            що сервер відповів і скільки це тривало
    ```

    Якщо між `──►` і `◄──` немає жодного рядка — FastAPI відповів сам, наш код не викликався.

5. **Порівняй з попереднім кроком:** міняється одна річ, решта та сама.

    ```bash
    git diff --no-index examples/notes_api/api_05_query_params/main.py examples/notes_api/api_06_create/main.py
    ```

6. **Зламай навмисно:** надішли не те число, порожнє поле, неіснуючий id. Подивись, хто відповів — FastAPI чи твій код.

Перед стартом знадобиться Python 3.10+ і базові знання Python: функції, словники, класи. Типи й Pydantic пояснюються по дорозі; докладно — у [Частині III](../02_typing_and_pydantic/README.md). Якщо знаєш Django — кожен розділ має табличку «як це в Django». Сама Django-версія нотаток — у книзі [Notes Chat App](https://nikoriak.dev/notes_chat_app/).
