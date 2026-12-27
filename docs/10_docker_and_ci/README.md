---
title: "FastAPI деплой: Docker, nginx, CI/CD по кроках"
description: "Як розгорнути FastAPI на сервері: Docker-образ, Docker Compose з базою і Redis, nginx та HTTPS, воркери, GitHub Actions і коли потрібні мікросервіси."
---

# FastAPI деплой: Docker, nginx, CI/CD по кроках

**Коротко.** Щоб розгорнути FastAPI, спакуй застосунок у Docker-образ, опиши його разом з базою, Redis і nginx у `compose.yaml` і запусти на сервері командою `docker compose up -d`. HTTPS бере на себе nginx, а GitHub Actions перевіряє кожну зміну й збирає новий образ.

> **Що ти винесеш з цієї частини.** Досі News Hub жив на ноутбуці: `fastapi dev`, SQLite, Redis, запущений «якось». Тут застосунок переїжджає на сервер і живе там місяцями. Ти спакуєш його в образ, який однаково працює скрізь; опишеш систему з кількох контейнерів одним файлом; налаштуєш процеси, проксі й TLS на сервері; змусиш кожну зміну проходити перевірку на чистій машині ще до злиття; і розберешся, коли застосунок варто ділити на сервіси, а коли — ні. Кожен розділ починається з ручного способу (команди руками або простий Python), показує, що болить, і лише тоді — інструмент. Приклади — у [`examples/docker_ci/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/docker_ci).

## Історія: з ноутбука на сервер { #story }

Дмитро пише бекенд News Hub — агрегатора новин на FastAPI. Тарас робить мобільний клієнт і досі ходить на ноутбук Дмитра: коли той закриває кришку, в Тараса «падає сервер». Пора переїжджати.

Дмитро копіює код на сервер і запускає `fastapi dev`. Не працює: на сервері інший Python і немає пакетів. Він встановлює пакети — працює, але лише доки відкрито SSH-сесію. Перезавантаження сервера — і все треба запускати знову. А ще потрібні Redis, база й HTTPS.

??? question "Подумай: що має бути правдою, щоб Тарас міг спокійно забути, на чому і як запущено News Hub?"
    Документація FastAPI називає це **концепціями розгортання**. Список короткий, але кожен пункт — окрема робота:

    1. **Безпека: HTTPS.** Хтось має отримати сертифікат, оновлювати його і знімати TLS.
    2. **Запуск при старті машини.** Застосунок піднімається сам після перезавантаження, без SSH.
    3. **Перезапуск після падіння.** Процес, що впав, піднімається знову.
    4. **Копії (реплікація).** Скільки процесів чи контейнерів працює і хто ділить між ними запити.
    5. **Пам'ять.** Скільки її бере кожен процес і що буде, коли вона скінчиться.
    6. **Кроки перед стартом.** Міграції бази — один раз і до того, як API почне приймати запити.

    Ще дві речі в цьому списку не названі, але без них сервер не живе: **однакове середовище** скрізь (інакше «у мене працює») і **перевірка кожної зміни** до того, як вона поїде на сервер.

## Концепції розгортання і хто що закриває { #concepts }

Жоден інструмент не закриває всі пункти сам. Docker пакує середовище й перезапускає контейнер. Compose описує систему й порядок старту. nginx бере на себе HTTPS і перший рубіж. uvicorn відповідає за процеси й коректну зупинку. GitHub Actions перевіряє й доставляє. Ось як пункти розкладаються по розділах частини:

| Концепція | Чим закрито | Де розібрано |
|---|---|---|
| однакове середовище | образ: Python, пакети й код разом | [Dockerfile для FastAPI](docker_image.md) |
| запуск при старті машини, перезапуск після падіння | `restart: unless-stopped` у Compose; головний процес uvicorn перезапускає воркерів | [Docker Compose](compose.md), [uvicorn, nginx і HTTPS](production_server.md#process-manager) |
| кроки перед стартом | окремий сервіс `migrate` і `depends_on` з умовою | [Docker Compose](compose.md#depends-on), [крок 11](../tutorials/11_compose_deploy/index.md) |
| копії | один воркер на контейнер, масштаб кількістю контейнерів | [uvicorn, nginx і HTTPS](production_server.md#workers) |
| пам'ять | ліміти контейнера; кожен воркер — окрема копія застосунку в пам'яті | [uvicorn, nginx і HTTPS](production_server.md#workers) |
| HTTPS | nginx знімає TLS, uvicorn вірить лише йому | [uvicorn, nginx і HTTPS](production_server.md#tls) |
| коректна зупинка | exec-форма `CMD`, `SIGTERM`, `lifespan shutdown` | [Dockerfile для FastAPI](docker_image.md#signals), [uvicorn, nginx і HTTPS](production_server.md#graceful) |
| перевірка кожної зміни, доставка | GitHub Actions: тести, образ, digest | [Що таке CI/CD: GitHub Actions для Python з прикладами](ci_cd.md) |

??? question "Подумай: чому «перезапуск після падіння» в таблиці закривають двоє — Compose і uvicorn?"
    Бо падають різні речі. Якщо помер **увесь контейнер** (головний процес завершився), його піднімає Docker за правилом `restart:`. Якщо всередині контейнера помер **один воркер** з кількох, контейнер живий — і воркера перезапускає головний процес uvicorn чи gunicorn. У контейнері з одним воркером (як у News Hub) лишається лише перший випадок.

## Розділи { #chapters }

Розділи йдуть у тому порядку, в якому Дмитро розв'язує проблеми: спершу однакове середовище, потім система з кількох контейнерів, потім життя на сервері, потім автоматична перевірка. Наостанок — питання, яке неминуче поставить Тарас: «а може, розрізати на мікросервіси?».

| # | Розділ | Що всередині | Код |
|---|---|---|---|
| 1 | [Dockerfile для FastAPI: приклад, slim і multi-stage](docker_image.md) | сервер руками (`fastapi run`, `uvicorn`, `--workers`), образ і шари, базовий образ, багатоетапна збірка, `ENTRYPOINT` і `CMD`, PID 1 і сигнали, `HEALTHCHECK`, сканування | `examples/docker_ci/app/`; `steps/10_docker/Dockerfile` |
| 2 | [Docker Compose для FastAPI: PostgreSQL, Redis і nginx](compose.md) | система руками через `docker run`, імена й мережі, три способи передати змінні, порядок старту, томи, профілі, кілька файлів | `examples/docker_ci/compose/`; `steps/11_compose_deploy/docker-compose.yml` |
| 3 | [FastAPI у production: uvicorn workers, nginx і HTTPS](production_server.md) | менеджер процесів на простому Python, uvicorn і gunicorn, скільки воркерів під `--cpus`, зупинка посеред запиту, кому вірити в `X-Forwarded-For`, `root_path`, TLS, журнали, оновлення без простою | `examples/docker_ci/server/`, `scripts/load.py` |
| 4 | [Що таке CI/CD: GitHub Actions для Python з прикладами](ci_cd.md) | CI руками в чистих контейнерах, події, граф jobs, матриця, `services`, кеш і артефакти, секрети й права, публікація образу, environments, ланцюг постачання, `actionlint` | `examples/docker_ci/ci/`, `workflows/`; `.github/workflows/news_hub.yml` |
| 5 | [Мікросервіси чи моноліт: різниця і коли ділити](microservices.md) | виклик функції проти виклику по мережі на простому Python, ціна мікросервісів, розподілений моноліт, BFF, події й outbox, чому News Hub — модульний моноліт | `examples/docker_ci/microservices/`, `bff/` |

Розділи 1 і 2 — основа для решти: без образу й Compose нема чого запускати на сервері й перевіряти в CI. Розділ 5 спирається на попередні, але читати його можна й окремо.

```bash
cd examples/docker_ci
python microservices/call_vs_network.py     # лише стандартна бібліотека
python server/plain_supervisor.py           # менеджер процесів руками
python ci/ci_by_hand.py                     # CI руками: потрібен Docker
```

## На практиці — Zero to Hero { #practice }

- [Крок 10. Docker-образ](../tutorials/10_docker/index.md) — `steps/10_docker`: що потрапляє в образ, шари й кеш, користувач і дані, здоров'я і зупинка.
- [Крок 11. Docker Compose і деплой](../tutorials/11_compose_deploy/index.md) — `steps/11_compose_deploy`: порядок старту, змінні й секрети, nginx і справжня адреса клієнта, деплой, резервні копії.
- [Крок 12. CI/CD на GitHub Actions](../tutorials/12_ci_cd/index.md) — `steps/12_ci_cd`: тригери, порядок і паралельність, що саме перевіряти, права й публікація.
- Маршрут нотаток — [розділ 17](../notes_tutorial/17_testing.md#ci) — тести нотаток у CI.

**Джерела:** FastAPI — [Deployment Concepts](https://fastapi.tiangolo.com/deployment/concepts/), [FastAPI in Containers — Docker](https://fastapi.tiangolo.com/deployment/docker/), [Server Workers](https://fastapi.tiangolo.com/deployment/server-workers/).

Далі: [Dockerfile для FastAPI](docker_image.md) — з образу починається переїзд з ноутбука на сервер.
