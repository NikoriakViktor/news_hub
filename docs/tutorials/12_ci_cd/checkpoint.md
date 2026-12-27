---
title: "Завдання з GitHub Actions: бейдж, покриття й помилка"
description: "Практика GitHub Actions: запуск усіх перевірок локально, чекліст, типові помилки, бейдж статусу в README, звіт покриття як артефакт і пошук помилки."
---

# Завдання з GitHub Actions: бейдж, покриття й помилка

**Коротко.** Щоб закріпити GitHub Actions, спершу запусти всі перевірки на своєму комп'ютері тими самими командами, що й у CI. Потім додай бейдж статусу в `README`, збережи звіт покриття як артефакт і знайди помилку в чужому workflow.

> **Навіщо ця сторінка.** Ти пройдеш кожен job workflow локально, тими самими командами, і побачиш результати — зокрема одну справжню знахідку. Потім чекліст, типові помилки, практика й самоперевірка по всьому кроку.

## Перевір, що крок робочий { #check }

Усе, що робить CI, — локально тими самими командами. Усі виводи нижче — з запуску 2026-12-16 на Linux-копії кроку. З папки `steps/12_ci_cd`, як jobs `tests` і `types` (Python 3.12):

```text
$ pytest -m unit -q -p no:cacheprovider
321 passed, 296 deselected in 4.43s
$ pytest -q -p no:cacheprovider
609 passed, 8 deselected in 42.24s
$ mypy --strict news_hub
Success: no issues found in 43 source files
```

Matrix `tests` — на обох версіях Python (окремі venv через `uv`, найновіші версії пакетів):

```text
Python 3.11.17:  321 passed, 296 deselected · повний прогін зависає на test_wrong_token_does_not_stop_api
Python 3.13.17:  321 passed, 296 deselected · 609 passed, 8 deselected in 40.14s
```

??? question "Подумай: на 3.13 усе зелене, на 3.11 — зависання. Це проблема коду чи CI?"
    Коду (точніше, поєднання коду, Python 3.11 і найновіших aiogram / aiohttp / pytest-asyncio). CI тут зробив те, для чого існує matrix: показав, що обіцянка «Python 3.11+» зараз не виконується повністю. На 3.11 з найменшими версіями (job `min-versions`) той самий тест проходить. Деталі — [Дві версії Python](what_to_check.md#matrix). У CI цей job став би червоним через `timeout-minutes: 15`.

Job `min-versions` (Python 3.11, `uv pip install --resolution lowest-direct`):

```text
$ .venv/bin/pytest -q
609 passed, 8 deselected, 1 warning in 48.24s
```

Job `postgres` (PostgreSQL 16 і Redis 7 у контейнерах, змінні `TEST_DATABASE_URL`, `TEST_REDIS_URL`, `DATABASE_URL`):

```text
$ alembic upgrade head && alembic check
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
...
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)
...
No new upgrade operations detected.
$ pytest -q
609 passed, 8 deselected in 89.49s (0:01:29)
```

Job `supply-chain` (lock — з папки кроку, gitleaks — з кореня репозиторію):

```text
$ uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock
$ git diff --exit-code -- requirements.lock && echo "lock відповідає requirements.txt"
lock відповідає requirements.txt
$ uvx pip-audit==2.10.1 -r requirements.lock --require-hashes --disable-pip --progress-spinner off
No known vulnerabilities found
$ docker run --rm -v "$PWD:/repo:ro" ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo --config /repo/.gitleaks.toml --redact --no-banner \
    --log-opts="--exclude=refs/remotes/origin/gh-pages --all"
INF 93 commits scanned.                       ← час на початку рядків прибрано
INF scanned ~20743357 bytes (20.74 MB) in 3.3s
INF no leaks found
```

Job `docker` (потрібен Docker):

```text
$ pytest -m docker -q
6 passed, 611 deselected in 29.14s
$ ADMIN_PASSWORD=… HTTP_PORT=18082 python scripts/make_env.py
створено …/s12/.env
$ ADMIN_PASSWORD=… ./scripts/smoke.sh
...
✓ готовність через nginx
✓ nginx відповідає
✓ вхід адміна
✓ запис без токена
✓ збір зі знімка
✓ новини в PostgreSQL
✓ /docs на сервері закрито (DOCS_ENABLED=false)
✓ заголовки безпеки через nginx
✓ nginx без версії
✓ WebSocket /ws/news через nginx
✓ Mini App /app
✓ база й Redis без портів назовні
smoke: усе гаразд
```

`pytest -m docker` і smoke — з копії на файловій системі Linux (з `/mnt/c` у WSL права файлів неправильні, див. [типові помилки](#mistakes)); smoke — з `COMPOSE_PROJECT_NAME=nh12book` і `EDGE_SUBNET=10.231.9.0/24 NGINX_IP=10.231.9.10`, бо типова підмережа перетиналась з іншою мережею машини. Після smoke — жодного контейнера й тому `nh12book`. Job `publish` локально не відтворюється: він пушить у `ghcr.io` з токеном прогону. Прогонів GitHub Actions для цієї сторінки не запускали.

??? question "Подумай: усі команди вище зелені, крім одного зависання. Чи можна сказати, що «CI зелений»?"
    Ні, і в цьому користь локальної перевірки: CI на цьому коміті був би червоним (`pytest · Python 3.11` за тайм-аутом). Зелений CI — це всі jobs, а не більшість. Знахідку треба або виправити в коді, або чесно змінити обіцянку (наприклад, «Python 3.12+» і matrix `3.12`/`3.13`), а не прибрати 3.11 з matrix мовчки.

## Чекліст { #checklist }

- [ ] Можеш пояснити, чому в `pull_request` немає `branches`, а в `push` — є.
- [ ] Знаєш, які з трьох workflows запустяться на PR, що змінює лише `docs/`, і на PR, що змінює `steps/12_ci_cd/news_hub/api.py`.
- [ ] `pytest -q` → 609 passed, `mypy --strict news_hub` → `Success` (43 файли), `pytest -m docker -q` → 6 passed.
- [ ] Мінімальні версії через `uv` → 609 passed; знаєш, який тест упаде з межею `PyJWT>=2.4` і чому межа `fastapi>=0.163` у `requirements.txt` нічого не зламає.
- [ ] `alembic check` на чистій базі → `No new upgrade operations detected.`
- [ ] `./scripts/smoke.sh` закінчується `smoke: усе гаразд` (12 перевірок, зокрема `/docs` → 404, `nosniff`, `Server: nginx` без версії, WebSocket `101`), після нього `docker ps -a` не показує контейнерів стеку.
- [ ] `uv pip compile …` не змінює `requirements.lock`; `pip-audit` по lock → `No known vulnerabilities found`; gitleaks по всій історії → `no leaks found`.
- [ ] Можеш пояснити, навіщо і `requirements.txt` з `>=`, і `requirements.lock` з точними версіями, і чому lock — `--universal --python-version 3.11`.
- [ ] Можеш намалювати три хвилі jobs і сказати, що станеться з `docker` і `publish`, якщо впаде `pytest · Python 3.11`.
- [ ] Знаєш, які права має токен у `tests` і в `publish`, і чому `contents: read` у `publish` повторено.

## Типові помилки { #mistakes }

| Симптом | Причина | Що зробити |
|---|---|---|
| PR без жодної перевірки `news_hub — CI/CD` | PR змінює лише файли поза `paths` — або (у старому тригері) націлений не в `main` | так і має бути для `docs/`; для коду перевір `paths` і що в `pull_request` немає `branches` |
| обов'язкова перевірка «очікує» вічно, PR не зливається | workflow з `paths` не стартував, а перевірка позначена required | обов'язковими — перевірки, що йдуть на кожен PR, або без `paths` |
| `./scripts/smoke.sh: Permission denied` (код 126) | файл на NTFS з `core.filemode=false`, у git-індексі немає біта виконання | `git update-index --chmod=+x steps/12_ci_cd/scripts/smoke.sh` |
| `ADMIN_PASSWORD: задай ADMIN_PASSWORD — той самий, з яким створено .env` | smoke запущено без змінної | `ADMIN_PASSWORD=… ./scripts/smoke.sh` з тим паролем, що й `make_env.py` |
| `.env уже є — не чіпаю`, код 1 | `make_env.py` не перезаписує існуючий `.env` | видали старий `.env` (якщо він лише для smoke) або візьми пароль, з яким його створено |
| після `✓ nginx відповідає` — `json.decoder.JSONDecodeError: Expecting value` | пароль у `ADMIN_PASSWORD` не той, з яким створено `.env`: `/api/admin/token` відповів `401` з порожнім тілом для `curl -sf` | у журналі api — `POST /api/admin/token → 401`; задай правильний пароль або перегенеруй `.env` |
| `failed to create network …_edge: … Pool overlaps with other one on this address space` | інша мережа Docker на машині вже займає `172.28.0.0/…` (у `docker-compose.yml` типово — `subnet: ${EDGE_SUBNET:-172.28.0.0/24}`) | `docker network ls`, `docker network inspect`; прибери чужу мережу або задай у `.env` (чи в оточенні shell) `EDGE_SUBNET` і `NGINX_IP` з вільної підмережі, напр. `EDGE_SUBNET=10.231.9.0/24 NGINX_IP=10.231.9.10 ./scripts/smoke.sh` |
| `test_runs_as_non_root_and_cannot_change_code`: `assert 0 != 0` | образ зібрано з копії, де всі файли `rwxrwxrwx` (наприклад, з `/mnt/c` у WSL) — код у образі може змінити будь-хто | збирай з git-клону на файловій системі Linux; у CI права файлів нормальні |
| `FAILED tests/unit/test_security.py::test_clock_skew_is_tolerated_but_limited` — `DID NOT RAISE … ImmatureSignatureError`, лише в `min-versions` | нижня межа `PyJWT` нижча за 2.6: стара версія приймає токен «з майбутнього» | підніми межу в `requirements.txt` до версії, де з'явилась поведінка, на яку спирається код |
| job `pytest · Python 3.11` іде 15 хвилин і падає за тайм-аутом; 3.13 зелений | повний прогін на 3.11 з найновішими пакетами зависає на `test_wrong_token_does_not_stop_api` ([деталі](what_to_check.md#matrix)) | відтворити локально: `timeout 30 pytest tests/integration/test_telegram_webhook.py::test_wrong_token_does_not_stop_api`; шукати, що на 3.11 не завершується при виході з `lifespan` |
| `FAILED: New upgrade operations detected: [('add_column', …)]` у job `postgres`, а тести зелені | змінено `tables.py` без міграції | `alembic revision --autogenerate -m "…"`, перечитати міграцію |
| `✗ база й Redis без портів назовні: … отримали 127.0.0.1:…->5432/tcp` | у `docker-compose.yml` для `postgres` / `redis` додано `ports` | порти бази — лише в `docker-compose.dev.yml` (крок 11), не в основному файлі |
| `✗ /docs на сервері закрито (DOCS_ENABLED=false): очікували 404, отримали 200` | у `.env` стоїть `DOCS_ENABLED=true` або з `docker-compose.yml` прибрано `DOCS_ENABLED: ${DOCS_ENABLED:-false}` | на сервері документацію не публікуємо; для локального стеку — окремий `.env` |
| job `supply-chain`: `git diff --exit-code` показує зміни в `requirements.lock` | `requirements.txt` змінено, а lock не перегенеровано | `uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock` і закомітити обидва |
| `ERROR: Hashes are required in --require-hashes mode, but they are missing from some requirements` у збірці образу | рядок у lock дописано руками, без хешу | lock лише генерувати, не редагувати |
| `pip-audit`: `Found N known vulnerabilities in M packages` | для версії з lock опубліковано вразливість | `uv pip compile … --upgrade-package <пакет>`, тести, новий lock |
| gitleaks: `leaks found: N` | у коміті — схожий на секрет рядок | справжній секрет — **замінити** (ротація) і лише потім прибрати з історії; навчальне значення — точним рядком в allowlist `.gitleaks.toml` |

## Практика { #practice }

### Розібраний приклад: бейдж статусу в README { #worked-example }

Задача: щоб статус CI було видно не лише в PR, а й на головній сторінці репозиторію.

1. **Звідки статус.** GitHub віддає SVG-бейдж для кожного workflow; адреса складається з імені файлу workflow: `…/actions/workflows/<файл>.yml/badge.svg`.
2. **Яка гілка.** За замовчуванням бейдж показує статус останнього прогону на гілці за замовчуванням (`main`); `?branch=…` — іншої гілки.
3. **Куди клікати.** Бейдж — посилання на сторінку workflow, де видно всі прогони.

```markdown
[![news_hub — CI/CD](https://github.com/NikoriakViktor/news_hub/actions/workflows/news_hub.yml/badge.svg)](https://github.com/NikoriakViktor/news_hub/actions/workflows/news_hub.yml)
```

Бейдж має сенс лише після першого завершеного прогону в `main`: доки прогонів немає, показувати нічого. І він показує статус **останнього** прогону: якщо push у `main` змінив лише `docs/`, workflow не запустився і бейдж показує попередній результат.

### Зміни приклад { #modify }

1. У копії `news_hub.yml` поверни тригер Django-книги: `pull_request: branches: [main]`. Що буде з PR, відкритим поверх іншого PR (base — гілка `feature-a`)?
2. У `requirements.txt` знизь межу до `PyJWT>=2.4`. Який job почервоніє і з якою помилкою? Що покажуть інші jobs? А з `fastapi>=0.163`?
3. У `docker-compose.yml` додай `postgres` рядок `ports: ["127.0.0.1:55452:5432"]` і запусти `./scripts/smoke.sh`.

??? success "Що покаже запуск"

    1. Workflow не запуститься зовсім (скрипт з [розділу 1](triggers.md#result): `pull_request  feature-a  …  ні`). У PR не буде ні галочки, ні хрестика — і його можна злити без перевірки.
    2. `pytest · мінімальні версії (Python 3.11)`: `uv` ставить `pyjwt==2.4.0`, і `1 failed, 608 passed` — `test_clock_skew_is_tolerated_but_limited`: `DID NOT RAISE <class 'jwt.exceptions.ImmatureSignatureError'>`. Решта jobs зелені: вони ставлять найновішу PyJWT. З `fastapi>=0.163` — `609 passed`: `requirements-dev.txt` вимагає `fastapi[standard]>=0.166`, і `uv` однаково ставить 0.166 ([деталі](what_to_check.md#min-versions-broken)).
    3. Одинадцять перевірок зелені, дванадцята — `✗ база й Redis без портів назовні: очікували , отримали 127.0.0.1:55452->5432/tcp`; далі `docker compose ps -a` і журнали, потім `down -v`. Код виходу 1 — job `docker` червоний, `publish` не запуститься.

### Спробуй самостійно: покриття як артефакт { #coverage-artifact }

Додай до job `tests` покриття: `pytest --cov=news_hub --cov-report=xml` і збережи `coverage.xml` дією `actions/upload-artifact@v4`.

**Критерії перевірки:**

- повний набір тестів проходить **один** раз (не `pytest` і ще окремо `pytest --cov`);
- артефакт — лише з одного варіанта matrix (`if: matrix.python == '3.13'`);
- у вкладці Summary прогону з'являється артефакт `coverage-xml`;
- `.coveragerc` кроку підхоплюється: у звіті є гілки (`branch = true`), а рядки async SQLAlchemy видно (`concurrency = thread,greenlet`);
- `actions/upload-artifact` не потребує додаткових `permissions`: `contents: read` досить.

### Знайди помилку { #find-bug }

Workflow для `news_hub`. На PR він зелений.

```yaml
on:
  push:
  pull_request:
    branches: [main]

jobs:
  test:
    runs-on: ubuntu-latest
    env:
      GEMINI_API_KEY: AIzaSyD-demo-key-not-real-0000000000000
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with: {python-version: "3.13"}
      - run: pip install -r steps/12_ci_cd/requirements.txt
      - run: cd steps/12_ci_cd && pytest || true
```

Знайди чотири проблеми.

??? success "Відповідь"

    1. **`pytest || true`** — `|| true` робить код виходу кроку нульовим за будь-якого результату ([перевірено](what_to_check.md#or-true)). Тести можуть падати скільки завгодно, CI зелений. Зелений CI, що нічого не перевіряє, гірший за відсутній: йому вірять.
    2. **`requirements.txt` замість `requirements-dev.txt`** — pytest, fakeredis, pytest-asyncio не встановлені; `pytest` падає з `command not found`, і `|| true` ховає й це.
    3. **Ключ у файлі workflow** — він у git назавжди, і його бачить кожен, хто бачить репозиторій. Справжній ключ — у Secrets (`${{ secrets.GEMINI_API_KEY }}`); для тестів він не потрібен зовсім (FakeLLM, крок 7).
    4. **Тригери** — `push` без гілок запускає workflow на кожен push у будь-яку гілку (разом з `pull_request` — двічі на коміт), а `pull_request: branches: [main]` пропускає PR у інші гілки. І немає `paths`: зміна в книзі теж запускає тести.

    Бонус: немає `permissions` (токен з правами за замовчуванням репозиторію), `timeout-minutes` і `cache: pip`.

??? question "Подумай: у «Знайди помилку» ключ `AIzaSyD-demo-key-not-real-…` явно несправжній. Чи пропустить його gitleaks у job `supply-chain`?"
    Пропустить: цього рядка немає в allowlist `.gitleaks.toml`, а окрема перевірка файлу з одним цим рядком стандартними правилами (`gitleaks dir`) дала `no leaks found`. Тобто сканер не вважає його ключем — і це вже привід задуматися: зелений gitleaks не доводить, що секретів немає, він доводить лише, що немає рядків, схожих на відомі йому форми. Покладатися на сканер як на єдиний захист не можна: секрети — у Secrets, у файлах — жодних, навіть «для прикладу».

## Підсумок { #summary }

| Поняття | Що запам'ятати |
|---|---|
| workflow, job, step | файл у `.github/workflows/`; job — окрема чиста VM; step — `uses` або `run`, зелений при коді виходу `0` |
| тригери | `pull_request` без `branches` + `paths` (і сам workflow в `paths`); `push` — лише `main`; `workflow_dispatch` — ручний запуск |
| `concurrency` | новий прогін у тій самій групі скасовує старий |
| тести | без ручного списку — pytest знаходить сам; один повний прогін; без <code>&#124;&#124; true</code> |
| середовища | matrix версій Python; мінімальні версії (`uv --resolution lowest-direct`); PostgreSQL і Redis у `services` з healthcheck |
| схема бази | `alembic upgrade head` + `alembic check` — модель без міграції не пройде |
| система | тести образу + 12 перевірок smoke стеку через nginx — те, чого не бачать тести коду (зокрема `/docs` закрито, заголовки безпеки, nginx без версії, WebSocket) |
| залежності й секрети | `requirements.txt` — діапазони, `requirements.lock` — точні версії з sha256 для образу (`--require-hashes`); CI: lock відповідає, `pip-audit`, gitleaks по всій історії; `publish` чекає й на це |
| порядок | jobs паралельно; `needs` — лише де справді треба чекати; `fail-fast: false`; `timeout-minutes` |
| права | `permissions: contents: read`; `packages: write` — лише `publish`; job-рівень замінює workflow-рівень |
| секрети | у Secrets, не у файлі; згенеровані в прогоні — `::add-mask::`, між кроками — `$GITHUB_ENV` |
| CD | образ `ghcr.io/<власник>/<репозиторій>/news_hub` з тегами `sha-…` і `latest` з `main`; деплой — окремий, свідомий крок |

## Самоперевірка { #self-check }

1. Чому відсутній прогін CI небезпечніший за червоний?
2. PR відкрито в гілку іншого PR. Запуститься `news_hub.yml`? А workflow Django-книги з `pull_request: branches: [main, master]`?
3. Що перевіряє job з мінімальними версіями, чого не перевіряє звичайний?
4. Чому тести зелені, а `alembic check` червоний, якщо додати колонку в `tables.py` без міграції?
5. Навіщо `needs: tests` у job з образом, якщо jobs можна запускати паралельно?
6. Звідки `publish` бере право писати в ghcr.io і чому це право не в усього workflow?
7. Що зробить `echo "::add-mask::$password"` і навіщо після нього `>> "$GITHUB_ENV"`?
8. Чи публікує `publish` той самий образ, що пройшов smoke?
9. Навіщо `requirements.lock`, якщо є `requirements.txt`? Чому не закріпити точні версії просто в `requirements.txt`?
10. Навіщо gitleaks уся історія (`fetch-depth: 0`), якщо секрет уже видалено з файлу?

??? success "Відповіді"

    1. Червоний видно — його виправлять. Відсутній виглядає як «усе гаразд»: PR зливають без жодної перевірки.
    2. `news_hub.yml` — так, у `pull_request` немає `branches`. Django-книги — ні: `branches` — це base PR, а base тут не `main` і не `master`.
    3. Що нижні межі в `requirements.txt` правдиві. Звичайний job ставить найновіші версії; з межею `PyJWT>=2.4` лише `min-versions` падає: `test_clock_skew_is_tolerated_but_limited` — `DID NOT RAISE … ImmatureSignatureError`.
    4. Тестові бази створюються з моделей (`Base.metadata.create_all`), тож колонка в них є. `alembic check` порівнює моделі зі схемою після міграцій — і бачить `add_column`, якого міграції не роблять. У продакшні схему робить саме Alembic.
    5. Щоб не витрачати найдовший job на образ і smoke, якщо код уже не пройшов тести, — і щоб у PR була одна червона причина, а не лавина наслідків (`docker` стає `skipped`).
    6. З `GITHUB_TOKEN` цього прогону з `permissions: packages: write` лише в job `publish`, який іде лише на push у `main`. Решта jobs запускають код з PR — їм досить читати. Писати токен може лише в пакети свого репозиторію — тому в імені образу є `${{ github.repository }}`.
    7. Далі в журналі job це значення замінюється на `***`, навіть якщо якась команда його надрукує. `$GITHUB_ENV` передає змінну наступним крокам job: кожен `run:` — окрема оболонка, а `smoke.sh` потрібен `ADMIN_PASSWORD`.
    8. Ні: з того самого коміту, але зібраний заново на іншій машині. Пакети ті самі — образ ставить `requirements.lock` з `--require-hashes`, — але базовий `python:3.12-slim` — тег, що з часом указує на нові збірки, тож байт-у-байт це інший образ.
    9. `requirements.txt` обіцяє діапазон, з яким `news_hub` працює, і CI перевіряє обидва його краї: `min-versions` — нижній, `tests` — найновіші версії. Lock — одна точка з цього діапазону, яка їде в образ: усі 68 пакетів (і залежності залежностей) з точними версіями й sha256, однакові для `docker` і `publish`, і `pip-audit` перевіряє саме їх. Точні версії в `requirements.txt` прибрали б перевірку діапазону. `--universal --python-version 3.11` — бо проєкт обіцяє Python 3.11+, а для деяких пакетів версії всередині 3.11 різні: `soupsieve` 2.10 до 3.11.5 і 4.1.4 з 3.11.5, `async-timeout` лише до 3.11.3.
    10. Видалений з файлу секрет лишається в старому коміті, і його бачить кожен, хто склонує репозиторій. Перевірка лише останнього коміту такого не побачить. Знайдений справжній секрет — замінити (ротація), бо «вже видалили» не означає «ніхто не бачив».

## Що далі { #next }

**Точка росту.** Система перевіряє й публікує себе сама. Лишилась скарга Олени: вона натискає «Підсумок дня» і кілька секунд дивиться на порожній екран.

- [Крок 13. Потоки](../13_streams/index.md) — відповідь, яка починається одразу.

- [News Hub Deep Dive](../../deep_dive/README.md) — як фінальна версія влаштована зараз: архітектура, карта модулів, життєвий цикл запиту, модель даних і міграції, карта тестів, CI.
- [Практика](../../labs/README.md) — лабораторні до кожного кроку й фінальна лаба: пошуковий індекс `pg_trgm` і нова міграція на `steps/12_ci_cd`. Нова міграція — саме те, що перевірить `alembic check` у CI.
- [Книга FastAPI: теорія](../../01_http_and_rest/README.md) — наступна в меню: десять частин, на які посилались сторінки кроків. Огляд кожної частини каже, які кроки на неї спираються, тож її можна читати й вибірково — там, де в кроці було «чому саме так?».

Попередній крок — [Крок 11. Docker Compose і деплой](../11_compose_deploy/index.md).

**Офіційна документація:** [GitHub Actions: Workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax) — `on`, `jobs`, `needs`, `permissions`.
