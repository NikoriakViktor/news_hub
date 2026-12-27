---
title: "Захист API у FastAPI: вхід адміна, SSRF і webhook"
description: "Як закрити готовий API на FastAPI: запис лише для адміна через JWT, перевірка адрес від SSRF, підписані webhook і тести на атаки. Крок 8 агрегатора новин."
---

# Захист API у FastAPI: вхід адміна, SSRF і webhook

**Коротко.** Щоб захистити готовий API, зроби три речі: дозволь змінювати дані лише після входу, перевіряй адреси, за якими ходить сервер, і приймай запити від інших систем лише з підписом. А потім напиши тест, який обходить усі маршрути й падає, якщо новий лишився без захисту.

> **Код кроку:** [`steps/08_security`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/08_security).
>
> **Передумови:** [Крок 7. Аналіз новин через LLM API](../07_llm_api/index.md) — є повний CRUD, фоновий збір і аналіз новин платною моделлю.
>
> **Приклади до кроку:** [`examples/security_step/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/security_step) — кожен вивід у цьому кроці отримано їхнім запуском або запуском тестів кроку.

!!! tip "Інтерактивна схема"
    [Вхід адміна: bcrypt → JWT → захищений ендпоінт](../../interactive/jwt_admin_flow.html){ target=_blank }

    [SSRF і підписані webhook: дозволена й приватна адреса, правильний і чужий підпис](../../interactive/ssrf_and_webhook_flow.html){ target=_blank }

> **Що ти винесеш з цього кроку.** Ти закриєш запис паролем і токеном так, щоб забути перевірку на новому ендпоінті було неможливо непомітно. Ти навчиш сервер не ходити туди, куди його «просять» чужі URL, і приймати запити від інших систем лише з підписом. А ще побачиш, які захисти тести ловлять, а які — ні, і чому.

## Історія: ранок без новин { #story }

Дмитро веде `news_hub` уже тиждень: кожного ранку збирає новини, дивиться аналіз моделі, править заголовки. Фільтр перестав бути його особистою іграшкою: стрічку вже читають мама, Олена, і Тарас, а незабаром до неї підключиться бот для всієї родини. Сьогодні Дмитро відкриває `GET /api/news/count` і бачить `{"count": 0}`. Учора було 168. У журналі сервера — один рядок `DELETE /api/news → 200`, з чужої адреси, о третій ночі. А в рахунку провайдера LLM — аналіз двохсот новин, яких Дмитро не замовляв.

Коли фільтром користуються рідні, порожня стрічка вранці — це вже не баг на ноутбуці, а мама, яка знову йде читати канали без джерел.

Ніхто нічого не зламав. Сервер просто зробив те, що його попросили. Ось застосунок кроку 7 — три запити, жодного пароля:

```python title="examples/security_step/step7_open_demo.py (фрагмент)"
print(api.post("/api/scrape", json={"source": "snapshot"}).json()["news_saved"])
print(api.post("/api/analyze/jobs", json={"limit": 200}).status_code)
print(api.delete("/api/news").json())
```

```text
--- крок 7: будь-хто, без пароля
168
202
{'deleted': 168}
```

Один запит запустив аналіз 200 новин за наш рахунок, інший стер базу.

??? question "Подумай: що, якщо просто не розповідати нікому адресу `DELETE /api/news`?"
    Не допоможе. Шляхи API — не секрет: їх видно в `/openapi.json`, у Swagger на `/docs`, у коді (він публічний), у журналах проксі. Сканери перебирають типові шляхи (`/api/news`, `/admin`, `/api/users`) автоматично. «Ніхто не знає адресу» — це не захист, а надія. Захист — це перевірка, яку сервер робить **на кожному** запиті, хоч би хто знав адресу.

## Ідея: вахтер, кур'єр і печатка { #idea }

Уяви редакцію газети. Читати свіжий номер у холі може будь-хто. А от у верстальню пускає лише **вахтер** — за перепусткою. Перепустку видають на рецепції за паспортом, і вона діє до кінця зміни. Вахтер не дзвонить на рецепцію щоразу: на перепустці печатка, і підробити її не можна.

Редакція ще й сама посилає **кур'єра** забирати матеріали за адресами, які їй дають. Кур'єр, що бере будь-яку адресу з записки, рано чи пізно понесе ключі від сейфа тому, хто написав «принеси ключі зі шафи в кабінеті директора». Розумний кур'єр перевіряє, куди саме він іде, — і ще раз на кожному повороті.

І останнє: до редакції приходять **листи** від партнерів — «зберіть новини зараз». Лист з печаткою партнера, з датою і номером. Без печатки — у кошик. З учорашньою датою — у кошик. З тим самим номером, що вже був, — «вже зроблено».

У `news_hub` це три окремі механізми:

| В історії | У коді | Розділ |
|---|---|---|
| рецепція: паспорт → перепустка | `POST /api/admin/token`: пароль → JWT | [Вхід адміна у FastAPI: JWT, bcrypt і ліміт спроб](admin_jwt.md) |
| вахтер на дверях верстальні | `require_admin` на кожному ендпоінті запису | [Вхід адміна](admin_jwt.md#admin-dep) |
| кур'єр, що перевіряє адресу на кожному повороті | `safe_fetch`: IP після DNS, кожне перенаправлення | [SSRF](ssrf.md) |
| лист з печаткою, датою й номером | webhook з підписом HMAC, часом і id доставки | [Webhook у FastAPI: підпис HMAC і захист від повтору](webhooks.md) |

## Проблема { #problem }

API живе в мережі серед інших систем. Звідси три окремі загрози:

1. **Хто може писати.** Читати новини може будь-хто, а змінювати, збирати, аналізувати — лише адмін. Потрібен вхід за паролем, токен і перевірка на **кожному** ендпоінті запису. І тест, який не дасть забути перевірку на новому ендпоінті.
2. **Куди ходить сервер (SSRF).** Адмін додає RSS-джерело за URL, а сервер його завантажує. Сервер стоїть **усередині** мережі: бачить localhost, Redis, базу й адресу метаданих хмари `169.254.169.254`. URL від користувача — це прохання до сервера сходити туди від свого імені.
3. **Хто нам пише (webhook).** Зовнішній планувальник запускає збір запитом до нас. Адреса публічна, тож відрізнити справжній запит від підробленого можна лише за підписом.

??? question "Подумай: чому це три різні задачі, а не одна «безпека»?"
    Бо напрямки різні. Перша — **людина → нам**: хто ти і чи можна тобі. Друга — **ми → світ**: куди ми самі йдемо за чужим проханням. Третя — **інша система → нам**: чи справді цей запит від неї і чи не повтор. Пароль не рятує від SSRF (атакувальник може бути й справжнім адміном з украденим паролем — або сам адмін помилиться адресою), а підпис webhook нічого не каже про те, хто натиснув кнопку в Swagger. Тому кожна загроза має свою перевірку, а тести — перевіряють кожну окремо.

## Спершу на простому Python { #plain }

Перш ніж брати FastAPI, JWT і bcrypt, спробуймо захистити «видалити все» звичайними функціями. Три спроби, кожна краща за попередню, — і кожна з видною вадою:

```python title="examples/security_step/plain_auth_demo.py (фрагмент)"
PASSWORD = "change-me"

def login_v2(username: str, password: str) -> str | None:
    return username if password == PASSWORD else None       # токен = ім'я

def delete_all_v2(news: list[str], token: str | None) -> int:
    if token != "admin":
        raise PermissionError("потрібен вхід")
    return delete_all_v1(news)
```

```text
--- 1. Без перевірки: будь-хто стирає все
видалено: 3
--- 2. Пароль у коді, а «токен» — просто ім'я
вхід з неправильним паролем: None
а «токен» можна написати самому: 3
--- 3. Токен з підписом: дані + HMAC секретом сервера
справжній токен: eyJzdWIiOiAiYWRtaW4iLCAi… → {'sub': 'admin', 'role': 'admin'}
змінене тіло, старий підпис → None
payload читає будь-хто: {"sub": "admin", "role": "admin"}
--- 4. Як зберігати пароль: sha256 проти bcrypt
sha256: 100 000 спроб за 0.03 с
bcrypt (12 раундів): 1 спроба за 0.17 с
```

- **Спроба 2** перевіряє пароль, але «токен» — це просто рядок `"admin"`. Хто його знає, той адмін, і пароль не потрібен.
- **Спроба 3** додає **підпис**: дані токена + HMAC секретом, який знає лише сервер. Змінити дані без секрету не можна — підпис не зійдеться. Але дані **читає** будь-хто: підпис захищає від зміни, а не від читання.
- **Пароль** не можна зберігати як `sha256`: перебір іде зі швидкістю мільйони спроб на секунду. bcrypt навмисно повільний — тисячі разів повільніший на кожну спробу.

Спроба 3 — це, по суті, і є JWT. У [Вхід адміна у FastAPI: JWT, bcrypt і ліміт спроб](admin_jwt.md) ми візьмемо готову бібліотеку PyJWT і bcrypt, бо в саморобному токені легко забути строк дії, алгоритм і десяток інших дрібниць.

## Що додаємо { #what }

| Що | Де | Розділ |
|---|---|---|
| пароль адміна (bcrypt у пулі потоків), `POST /api/admin/token` → JWT (`no-store`), `require_admin` (401 / 403 / 503); ліміт спроб з адреси й лічильник невдач на ім'я; допуск 10 с на розбіжність годинників; заголовки безпеки, `DOCS_ENABLED` | `news_hub/security.py`, `middleware.py`, `api.py` | [Вхід адміна у FastAPI: JWT, bcrypt і ліміт спроб](admin_jwt.md) |
| RSS-джерела адміна `/api/sources`; завантаження без SSRF: схема, порт, IP після DNS, кожне перенаправлення, розмір, тип | `news_hub/safe_fetch.py`, `tables.py`, `repository.py`, міграція `0003` | [Захист від SSRF у Python: перевірка IP і редиректів](ssrf.md) |
| `POST /api/webhooks/scrape`: підпис HMAC-SHA256 від часу, id доставки й тіла, вікно 5 хв; повтор доставки → `200` з тим самим завданням | `news_hub/webhooks.py`, `jobs.py`, `api.py` | [Webhook у FastAPI: підпис HMAC і захист від повтору](webhooks.md) |
| ліміт тіла запиту `max_body_size` (1 МіБ, FastAPI 0.164+): `413` ще до JSON і перевірки входу | `api.py` | [Тести безпеки: завелике тіло](security_tests.md#body-limit) |
| тест, що обходить усі маршрути; атаки як тести; що тести не ловлять | 6 нових файлів у `tests/`, тест у `test_api.py` | [Тести безпеки API на Python: атаки як тести pytest](security_tests.md) |

## Архітектура: було → стало { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["крок 7: усе відкрито"]
        direction LR
        U0["будь-хто"] --> A0["api.py<br>запис, збір, аналіз"] --> D0["база, Redis, LLM"]
    end
    subgraph NEW ["крок 8: три входи, один вихід"]
        direction LR
        U["будь-хто"] --> RD["GET /api/news*<br>публічно"]
        AD["адмін<br>пароль → JWT"] --> RL["rate limit на адресу<br>+ LoginGuard на ім'я"] --> WR["запис, збір, аналіз,<br>/api/sources — AdminDep"]
        CR["cron<br>секрет HMAC"] --> WH["/api/webhooks/scrape<br>підпис + SET NX на id доставки"]
        WR --> SF{"safe_fetch:<br>IP публічна?"}
        SF -- "так" --> NET["публічний інтернет<br>RSS"]
        SF -- "ні" --> INT["внутрішня мережа<br>400, 0 запитів"]
    end
    OLD --> NEW

    class U0,A0,D0,U,AD,CR step
    class RD,NET success
    class RL,WR,WH warning
    class SF decision
    class INT error
```

| Модуль | Відповідає за |
|---|---|
| `security.py` | пароль (bcrypt), JWT, `require_admin`, `LoginGuard` (невдачі на ім'я); налаштування з середовища з трьома станами |
| `safe_fetch.py` | єдиний вихід у мережу для URL ззовні: `FetchPolicy`, `check_url`, `PolicyResolver`, `safe_fetch` |
| `webhooks.py` | підпис, вікно часу, id доставки й повтор; `verify_secret_token` для Telegram (крок 9) |
| `middleware.py` | + ліміт спроб входу (`login`), таблиця `LIMITS`, `SecurityHeadersMiddleware` |
| `api.py` | лише підключає: `dependencies=[AdminDep]`, `Depends(get_fetch_policy)`, `Depends(get_webhook_secret)`, `LoginGuard`, `DOCS_ENABLED` |

Кожна перевірка — окрема функція без HTTP, тож її тестують unit-тести. А тести API перевіряють, що кожен ендпоінт її справді викликає.

### Чому налаштування адміна — в `app.state`, а не в `Depends(scope="lifespan")` { #app-state }

У кроці 1 сховище новин стало залежністю з `scope="lifespan"` ([Залежності з життєвим циклом](../../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps)): FastAPI створює його один раз і віддає ендпоінтам. Чому ж `lifespan` кроку 8 кладе секрети в `app.state.admin` і `app.state.webhook_secret`, а Redis — у `app.state.redis`?

```python title="news_hub/api.py (фрагмент)"
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_logging()
    app.state.admin = load_admin_settings()      # крок 8: None — адмінку не налаштовано (запис → 503)
    app.state.webhook_secret = load_webhook_secret()
    app.state.redis = make_redis()       # таблиці створює міграція: alembic upgrade head
    app.state.llm = make_llm()           # None — немає ключа: аналіз відповідатиме 503
    yield
    ...
```

??? question "Подумай: хто ще, крім ендпоінтів, користується Redis і цими налаштуваннями?"
    Middleware і фонові задачі. Ліміт спроб входу (`rate_limit`) рахує в Redis **до** того, як FastAPI взагалі вибере ендпоінт і почне розв'язувати залежності. Фонова задача збору після webhook працює вже **після** відповіді. Ні middleware, ні фонова задача не отримують `Depends` — вони бачать лише `request.app.state` (чи те, що їм передали). Тому ресурси, спільні з middleware і фоновими задачами, свідомо лишаються в `app.state`, а ендпоінти дістають їх тонкими залежностями (`get_admin_settings`, `get_webhook_secret`, `RedisDep`). Сам `lifespan` один, і помилка в налаштуваннях зупиняє старт одразу — це ми використаємо в [Вхід адміна](admin_jwt.md#settings).

## Файли кроку { #files }

| Файл | Що в ньому | Новий? |
|---|---|---|
| [`news_hub/security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/security.py) | `AdminSettings`, `load_admin_settings`, bcrypt, `LoginGuard`, `create_access_token`, `decode_token` (допуск `CLOCK_SKEW_SECONDS`), `require_admin`, `AdminDep`; `python -m news_hub.security` | новий |
| [`news_hub/safe_fetch.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/safe_fetch.py) | `is_public_ip`, `FetchPolicy`, `check_url`, `PolicyResolver`, `safe_fetch`, `UnsafeURL` / `FetchError` | новий |
| [`news_hub/webhooks.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/webhooks.py) | `sign`, `verify_signature`, `claim_delivery`, `verify_secret_token` | новий |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/api.py) | `AdminDep` на 10 наявних ендпоінтах; `/api/admin/token`, 4 ендпоінти `/api/sources`, `/api/webhooks/scrape`; `docs_enabled()`; `max_body_size` | змінено |
| [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/middleware.py) | ліміт `login`: `LOGIN_RATE_LIMIT` спроб за `LOGIN_RATE_WINDOW` с; `LIMITS`; `SecurityHeadersMiddleware`; збір з RSS-джерела скидає кеш | змінено |
| [`news_hub/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/tables.py), [`news_hub/repository.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/repository.py) | `SourceRow` (таблиця `sources`, унікальний `url`), `SourceRepository` | змінено |
| [`migrations/versions/0003_sources_table.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/migrations/versions/0003_sources_table.py) | таблиця `sources` | новий |
| [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/requirements.txt) | `PyJWT>=2.6`, `bcrypt>=4.0` | змінено |
| [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/integration/conftest.py) | тестові секрети; `client` з токеном адміна, `anon` без токена | змінено |
| [`news_hub/jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/jobs.py) | `new_job_id()`, `JobStore.create(..., job_id=None)` — для webhook | змінено |
| 6 нових файлів тестів у `tests/unit/` і `tests/integration/` | 127 тестів безпеки + по 1 у `test_api.py` і `test_redis.py` — [перелік](security_tests.md#files) | нові |
| [`postman/news_hub.postman_collection.json`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/postman/news_hub.postman_collection.json) | + «Без токена стерти все — 401», «Вхід адміна → token»; авторизація Bearer `{{token}}`; змінна `adminPassword` | змінено |
| `parser.py`, `rss.py`, `models.py`, `scraper.py`, `db.py`, `cache.py`, `llm.py`, `analysis.py`, `snapshot.py` | з кроку 7 | без змін |

## Порядок читання { #reading-order }

1. [Вхід адміна у FastAPI: JWT, bcrypt і ліміт спроб](admin_jwt.md) — пароль → токен → `require_admin`; три стани налаштувань; два ліміти входу; заголовки безпеки й `/docs`.
2. [Захист від SSRF у Python: перевірка IP і редиректів](ssrf.md) — чому перевірка рядка URL не працює і що перевіряє `safe_fetch`.
3. [Webhook у FastAPI: підпис HMAC і захист від повтору](webhooks.md) — HMAC від часу, id доставки й тіла, вікно, повтор.
4. [Тести безпеки API на Python: атаки як тести pytest](security_tests.md) — атаки як тести, тест «нічого не забули», ліміт тіла запиту, що тести не ловлять.
5. [Контрольна точка](checkpoint.md) — чекліст, практика, самоперевірка.

Теорія до кроку — [Частина VIII. Безпека API](../../08_security/README.md): [паролі](../../08_security/passwords.md), [автентифікація](../../08_security/authentication.md), [SSRF](../../08_security/ssrf_and_outbound.md), [підписи webhook](../../08_security/webhooks_and_signatures.md), [секрети й заголовки](../../08_security/secrets_and_headers.md). Секрети в середовищі й `.env` — [Налаштування з середовища](../../02_typing_and_pydantic/settings.md).

## Запуск { #run }

З папки кроку `steps/08_security`:

```bash
pip install -r requirements.txt
pytest -q                           # 322 passed, 2 deselected
mypy --strict news_hub              # Success: no issues found in 18 source files

python -m news_hub.security         # спитає пароль → ADMIN_PASSWORD_HASH='$2b$12$…' і JWT_SECRET='…'
export ADMIN_PASSWORD_HASH='$2b$12$…' JWT_SECRET='…'      # одинарні лапки: у хеші є $
export WEBHOOK_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"   # якщо потрібен webhook
alembic upgrade head                # + таблиця sources (0003)
fastapi dev                         # → http://127.0.0.1:8000/docs, кнопка Authorize
```

Перевірка на цій машині:

```text
$ pytest -q
322 passed, 2 deselected in 8.76s
$ pytest -q -m unit
192 passed, 132 deselected in 4.29s
$ mypy --strict news_hub
Success: no issues found in 18 source files
```

Без `JWT_SECRET` і `ADMIN_PASSWORD_HASH` застосунок стартує, читання працює, а запис відповідає `503`. Повний перелік змінних (база, Redis, LLM) — у [README кроку](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/README.md).

| Змінна | За замовчуванням | Що робить |
|---|---|---|
| `JWT_SECRET` | — | ключ підпису токенів, ≥ 32 символи |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD_HASH` | `admin` / — | вхід адміна; хеш — `python -m news_hub.security` |
| `JWT_EXPIRE_MINUTES` | `30` | скільки живе токен |
| `LOGIN_RATE_LIMIT` / `LOGIN_RATE_WINDOW` | `5` / `300` | спроб входу з однієї адреси за вікно, с |
| `LOGIN_FAIL_LIMIT` / `LOGIN_FAIL_WINDOW` | `20` / `900` | невдалих входів під одним ім'ям з усіх адрес за вікно, с; далі — `429` до кінця вікна |
| `DOCS_ENABLED` | `true` | `false` / `0` / `no` / `off` — без `/docs`, `/redoc` і `/openapi.json` (на сервері) |
| `WEBHOOK_SECRET` | — | спільний секрет для `POST /api/webhooks/scrape`, ≥ 32 символи; без нього — `503` |

??? question "Подумай: чому секретів немає в `requirements.txt`, `README` чи `alembic.ini`, а лише в змінних середовища?"
    Усе, що лежить у репозиторії, рано чи пізно побачить хтось сторонній: публічний GitHub, копія ноутбука, образ Docker, журнал CI. Секрет, що потрапив у git, лишається в історії навіть після «видалення». Змінні середовища живуть лише на машині, де запущено процес, і їх задають окремо для розробки, тестів і сервера. Тому код **читає** секрети з середовища, а тести задають свої, явно тестові (`conftest.py`), — і жоден не потрапляє в коміт.

## Порівняння з кроком 7 { #diff }

```bash
git diff --no-index --stat steps/07_llm_api steps/08_security
git diff --no-index steps/07_llm_api/news_hub steps/08_security/news_hub
```

Без файлів `__pycache__` — 22 змінені файли: три нові модулі (`security.py` — 202 рядки, `safe_fetch.py` — 174, `webhooks.py` — 94), `api.py` (+431 / −33 рядки), `middleware.py` (+61), `jobs.py` (+7), міграція `0003`, 6 нових файлів тестів. Тестів було 193, стало 322: +129, з них 68 unit і 61 integration.

## Що далі { #next }

Почни з розділу [Вхід адміна у FastAPI: JWT, bcrypt і ліміт спроб](admin_jwt.md) і йди за [порядком читання](#reading-order); крок закриває [контрольна точка](checkpoint.md). А після кроку — ось що далі.

[Крок 9. Telegram-бот](../09_telegram_bot/index.md): бот на тому самому API. Telegram не підписує тіло webhook, а надсилає секретний заголовок — для нього вже є `verify_secret_token` з цього кроку.

**Офіційна документація:** [Security](https://fastapi.tiangolo.com/uk/tutorial/security/) — OAuth2, Bearer, `/docs`.
