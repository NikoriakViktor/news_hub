---
title: "Dockerfile для FastAPI: приклад, slim і multi-stage"
description: "Як написати Dockerfile для FastAPI: команда запуску, шари й розмір образу, slim чи Alpine, багатоетапна збірка, CMD і ENTRYPOINT, HEALTHCHECK, зупинка."
---

# Dockerfile для FastAPI: приклад, slim і multi-stage

**Коротко.** Візьми базовий образ `python:3.12-slim`, спершу скопіюй файл залежностей і встанови їх, потім код, а запуск опиши списком: `CMD ["fastapi", "run", "main.py"]`. Такий порядок прискорює збірку, а запис списком дає серверу отримати сигнал зупинки й завершити запити.

> **Що ти винесеш з цього розділу.** Спершу ти запустиш FastAPI-застосунок на сервері вручну, без Docker: `fastapi run` і `uvicorn`, адреса `0.0.0.0`, кілька воркерів. Ти побачиш, чому «у мене працює» нічого не гарантує на іншій машині. Потім спакуєш застосунок разом з Python і залежностями в **образ** і дізнаєшся, від чого залежить його розмір: базовий образ, шари, багатоетапна збірка. Наостанок — найхитріша частина: який процес стає головним у контейнері і чому `docker stop` іноді чекає 10 секунд і вбиває застосунок посеред запиту. Код: [`examples/docker_ci/app/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/docker_ci/app), версії: Docker 29.1, Docker Desktop у WSL2; FastAPI 0.168.1, uvicorn 0.57.

## Історія: «у мене працює» { #story }

Дмитро пише бекенд News Hub — агрегатора новин на FastAPI. Тарас робить мобільний клієнт і хоче нарешті ходити не на ноутбук Дмитра, а на справжній сервер. Дмитро копіює код на сервер і запускає його так само, як щодня вдома. І отримує:

```text
$ python -c "import sys, fastapi; print(sys.version.split()[0], 'fastapi', fastapi.__version__)"     # ноутбук Дмитра
3.12.3 fastapi 0.168.1

$ docker run --rm -v "$PWD":/app:ro -w /app python:3.12-slim python -u -c "import sys; print(sys.version.split()[0]); import fastapi"    # чиста машина
3.12.16
Traceback (most recent call last):
  File "<string>", line 1, in <module>
ModuleNotFoundError: No module named 'fastapi'
exit=1
```

Тут «чиста машина» — контейнер з офіційного образу `python:3.12-slim`: Python є, а більше нічого.

??? question "Подумай: код той самий, Python тієї самої гілки 3.12. Чого не вистачає на чистій машині? Назви хоча б три речі."
    1. **Залежностей.** На ноутбуці FastAPI колись встановили в `.venv`, а на сервері його немає.
    2. **Тих самих версій.** Навіть Python різний: `3.12.3` проти `3.12.16`. А пакети, встановлені «сьогодні», можуть мати інші версії, ніж ті, що на ноутбуці.
    3. **Налаштувань запуску.** Яка команда, яка адреса, який порт, які змінні середовища, від якого користувача.

    Усе це живе в голові Дмитра і на його ноутбуці. Сервер про це нічого не знає. Docker робить так, щоб усе потрібне їхало **разом з кодом**.

## Спершу — без Docker: сервер руками { #plain-python }

Перш ніж пакувати застосунок, подивимось, як його взагалі запускають на сервері. Приклад — [`examples/docker_ci/app/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/main.py): маленький FastAPI-застосунок з `/health`, `/whoami` (хто обробив запит), `/io` (очікування) і `/cpu` (обчислення).

**Сервер** тут — програма, яка слухає мережевий порт, приймає HTTP-запити й передає їх застосунку. Для FastAPI це **uvicorn** — ASGI-сервер. Запустити його можна трьома командами.

### `fastapi dev` — для розробки { #fastapi-dev }

Ти вже знаєш цю команду з перших кроків:

```text
$ fastapi dev main.py --port 18194

 ⚡️ Starting FastAPI in development mode

 🐍 Using import string: main:app

 🌐 Server started at http://127.0.0.1:18194
    Documentation at http://127.0.0.1:18194/docs

  Logs:

INFO:     Will watch for changes in these directories: ['…/p10']
INFO:     Uvicorn running on http://127.0.0.1:18194 (Press CTRL+C to quit)
INFO:     Started reloader process [1220880] using WatchFiles
INFO:     Started server process [1220883]
INFO:     Waiting for application startup.
INFO:     app startup: pid=1220883 uid=1000
INFO:     Application startup complete.
```

Два слова в журналі важливі: **`127.0.0.1`** і **`reloader`**. Сервер слухає лише саму машину і стежить за файлами: змінив код — він перезапустився.

### `fastapi run` — для сервера { #fastapi-run-manual }

Документація FastAPI для сервера пропонує `fastapi run`:

```text
$ fastapi run main.py --port 18190

 ⚡️ Starting FastAPI in production mode

 🐍 Using import string: main:app

 🌐 Server started at http://0.0.0.0:18190
    Documentation at http://0.0.0.0:18190/docs

  Logs:

INFO:     Started server process [1220228]
INFO:     Waiting for application startup.
INFO:     app startup: pid=1220228 uid=1000
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:18190 (Press CTRL+C to quit)
INFO:     127.0.0.1:58940 - "GET /whoami HTTP/1.1" 200 OK
INFO:     Shutting down
INFO:     Waiting for application shutdown.
INFO:     app shutdown: connections closed
INFO:     Application shutdown complete.
INFO:     Finished server process [1220228]
```

??? question "Подумай: порівняй з `fastapi dev`. Що змінилось у журналі і чому для сервера це правильно?"
    - **`production mode`** і **немає `reloader`**. Стежити за файлами на сервері нема навіщо: код там не редагують, а стеження їсть ресурси.
    - **`0.0.0.0` замість `127.0.0.1`.** `127.0.0.1` — «лише ця машина»: до такого сервера не під'єднається ніхто ззовні. `0.0.0.0` — «усі мережеві адреси машини»: запити приймаються звідусіль. Для сервера, до якого ходить Тарас, потрібне саме це.
    - Останні рядки — **коректна зупинка**: на `SIGTERM` (сигнал «будь ласка, завершись») сервер дочекався запитів, виконав `lifespan shutdown` і вийшов. До сигналів ми ще повернемось — у контейнері з ними є пастка.

Коротка шпаргалка з `fastapi run --help`:

| Параметр | За замовчуванням | Що робить |
|---|---|---|
| `--host` | `0.0.0.0` | на яких адресах слухати |
| `--port` | `8000` (або змінна `PORT`) | на якому порту |
| `--reload` / `--no-reload` | `no-reload` | перезапуск при зміні файлів — лише для розробки |
| `--workers` | — | кілька процесів-воркерів; несумісний з `--reload` |
| `--root-path` | — | застосунок опубліковано за проксі під префіксом (`/api`) |
| `--proxy-headers` / `--no-proxy-headers` | `proxy-headers` | брати адресу клієнта й схему із заголовків `X-Forwarded-*` |
| `--forwarded-allow-ips` | — | яким адресам вірити в цих заголовках |

Про воркери, проксі й префікс — окремий розділ [uvicorn, nginx і HTTPS](production_server.md). Тут достатньо знати, що вони є.

### `uvicorn` напряму { #uvicorn-manual }

`fastapi run` — тонка обгортка: вона знаходить застосунок і викликає uvicorn. Той самий сервер можна запустити й без неї:

```text
$ uvicorn main:app --port 18192
INFO:     Started server process [1220715]
INFO:     Waiting for application startup.
INFO:     app startup: pid=1220715 uid=1000
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:18192 (Press CTRL+C to quit)
```

??? question "Подумай: чим цей запуск небезпечний для сервера, хоч він і працює?"
    Адреса — `127.0.0.1`. У uvicorn інше значення за замовчуванням, ніж у `fastapi run`: він слухає лише саму машину. На ноутбуці цього не помітиш, бо браузер теж на ноутбуці. На сервері (і в контейнері) запити ззовні не дійдуть. Тому з uvicorn адресу пишуть явно: `uvicorn main:app --host 0.0.0.0 --port 8000`.

`main:app` — це **рядок імпорту**: «модуль `main`, змінна `app` у ньому». `fastapi run` знаходить його сам (журнал: `Using import string: main:app`), а uvicorn треба сказати.

### Кілька процесів: `--workers` { #workers-manual }

Один процес Python виконує обчислення лише на одному ядрі процесора. Щоб зайняти кілька ядер, запускають кілька **воркерів** — копій застосунку в окремих процесах, які слухають той самий порт:

```text
$ fastapi run main.py --port 18193 --workers 2
…
INFO:     Uvicorn running on http://0.0.0.0:18193 (Press CTRL+C to quit)
INFO:     Started parent process [1220810]
INFO:     Started server process [1220819]
INFO:     Waiting for application startup.
INFO:     app startup: pid=1220819 uid=1000
INFO:     Application startup complete.
INFO:     Started server process [1220820]
INFO:     Waiting for application startup.
INFO:     app startup: pid=1220820 uid=1000
INFO:     Application startup complete.
```

Головний процес (`parent process`) сам запитів не обробляє: він запускає воркерів і стежить за ними. Кожен воркер виконав свій `lifespan startup` — у кожного свої з'єднання, свій кеш у пам'яті.

??? question "Подумай: шість запитів `curl /whoami` поспіль до двох воркерів. Скільки запитів отримає кожен?"
    Інтуїція каже «по три». Результат — поле `pid` з шести відповідей:

    ```text
    {"pid":1220820,"uid"
    {"pid":1220820,"uid"
    {"pid":1220820,"uid"
    {"pid":1220820,"uid"
    {"pid":1220820,"uid"
    {"pid":1220820,"uid"
    ```

    Усі шість обробив один воркер. Запити між воркерами розподіляє не uvicorn, а ядро операційної системи, і робить це не по черзі. Для запитів, які чекають (база, мережа), це не біда: один async-воркер обслуговує їх паралельно. Для обчислень — біда. Виміри — у розділі [скільки воркерів](production_server.md#workers).

Зупинка двох воркерів — теж по-людськи: кожен виконав `lifespan shutdown`:

```text
INFO:     Received SIGTERM, exiting.
INFO:     Terminated child process [1220819]
INFO:     Terminated child process [1220820]
INFO:     Waiting for child process [1220819]
INFO:     Shutting down
INFO:     Shutting down
INFO:     Waiting for application shutdown.
INFO:     Waiting for application shutdown.
INFO:     app shutdown: connections closed
INFO:     app shutdown: connections closed
INFO:     Application shutdown complete.
INFO:     Finished server process [1220819]
INFO:     Application shutdown complete.
INFO:     Finished server process [1220820]
INFO:     Waiting for child process [1220820]
INFO:     Stopping parent process [1220810]
```

### Що болить у ручному запуску { #manual-pain }

Сервер працює. Але згадай історію Дмитра. Щоб так запустити застосунок на сервері, треба **руками**: встановити Python потрібної версії, створити venv, встановити залежності тих самих версій, не забути `--host 0.0.0.0`, налаштувати автозапуск після перезавантаження машини і перезапуск після падіння. І повторити все це на кожному сервері, у CI і на ноутбуці кожного, хто захоче допомогти.

Документація FastAPI називає це **концепціями розгортання**: HTTPS, запуск при старті машини, перезапуск після падіння, кілька копій, пам'ять, кроки перед стартом (міграції). Docker закриває частину з них сам, решту — разом з Compose і проксі ([огляд частини](README.md#concepts)).

## Ідея: застосунок разом з усім, що йому треба { #idea }

Уяви, що ти передаєш другу не рецепт борщу («купи буряк, звари…»), а **готову заморожену порцію в контейнері**. Друг не знає, який у тебе буряк і яка плита. Він просто розігріває — і отримує саме той борщ.

- **`Dockerfile`** — рецепт: «візьми Python 3.12, встанови ці пакети, поклади код, запускай так».
- **Образ** (image) — заморожена порція за цим рецептом: файлова система з Python, пакетами й кодом плюс інструкція, що запускати. Образ не змінюється.
- **Контейнер** — розігріта порція: запущений образ, у якому зараз працює процес. З одного образу можна запустити скільки завгодно контейнерів.
- **Реєстр** (Docker Hub, `ghcr.io`) — морозильник, звідки образ забирає сервер: `docker pull`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph I1["1 · рецепт"]
        direction LR
        D["Dockerfile<br>+ код"] --> B["docker build"]
    end
    subgraph I2["2 · заморожена порція"]
        direction LR
        IM["образ part10-slim<br>Python + пакети + код"]
    end
    subgraph I3["3 · розігріті порції"]
        direction LR
        C1["контейнер 1<br>ноутбук"]
        C2["контейнер 2<br>сервер"]
        C3["контейнер 3<br>CI"]
    end
    I1 --> I2 --> I3

    class D,B step
    class IM success
    class C1,C2,C3 step
```

Тепер «у мене працює» означає «працює образ». А образ однаковий скрізь.

??? question "Подумай: якщо в образі вже є все потрібне, чого в ньому бути НЕ повинно?"
    Секретів (`.env`, паролів, ключів API): образ копіюють у реєстр, і кожен, хто його завантажить, їх прочитає. Тестів, `.venv` з ноутбука, кешів — вони займають місце і не потрібні для роботи. Компіляторів — вони потрібні лише для збірки. Що саме відсікає `.dockerignore`, розібрано на [кроці 10: що потрапляє в образ](../tutorials/10_docker/image_contents.md). А як позбутися компілятора — [нижче](#multi-stage).

## Проблема { #problem }

`Dockerfile` на п'ять рядків працює з першої спроби. Але образ важить 1,7 ГБ, процес працює від root, а `docker stop` щоразу чекає 10 секунд і вбиває застосунок посеред запиту. Кожну з цих проблем легко не помітити, бо контейнер «працює».

На [кроці 10](../tutorials/10_docker/index.md) ми розібрали, що з цього стосується News Hub: що потрапляє в образ, порядок шарів, користувач, том, `HEALTHCHECK`, exec-форма `CMD`. Ця сторінка про те, що там лишилося за кадром: яка команда стоїть у `CMD` (`fastapi run` чи `uvicorn`), який базовий образ обрати, коли потрібна багатоетапна збірка, як `ENTRYPOINT` поєднується з `CMD` і чому сигнал `SIGTERM` іноді не доходить навіть до exec-форми.

## Ментальна модель { #mental-model }

Кілька слів, які знадобляться далі:

- **Шар** (layer) — знімок змін файлової системи після однієї інструкції `Dockerfile`. Образ — це стос шарів.
- **Контекст збірки** — папка, яку `docker build` надсилає Docker; з неї `COPY` бере файли. `.dockerignore` викреслює з неї зайве.
- **PID 1** — перший процес у контейнері (PID — номер процесу). Контейнер живе, доки живе PID 1.
- **Сигнал** — коротке повідомлення від системи процесу. `SIGTERM` — «завершись, будь ласка», процес може прибрати за собою. `SIGKILL` — «негайно», процес гине без жодного шансу.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    C["контекст збірки<br>мінус .dockerignore"] --> B["docker build:<br>інструкція = шар"]
    D["Dockerfile"] --> B
    B --> I["образ: шари лише<br>для читання + метадані"]
    I --> R["docker run:<br>шар запису зверху"]
    R --> P["PID 1 — процес<br>з ENTRYPOINT + CMD"]
    P -->|"docker stop"| S{"PID 1 обробляє<br>SIGTERM?"}
    S -->|"так"| OK["коректна зупинка,<br>exit 0"]
    S -->|"ні"| K["через 10 с SIGKILL,<br>exit 137"]

    class C,D,B,I,R,P step
    class S decision
    class OK success
    class K error
```

Образ складається з шарів, контейнер — з тих самих шарів і тонкого шару запису над ними. Метадані `CMD`, `ENTRYPOINT`, `USER`, `HEALTHCHECK`, `ENV` шарів із файлами не створюють, але визначають, **який процес** стане PID 1 і від якого користувача він працюватиме.

Приклади сторінки лежать у [`examples/docker_ci/app/`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/main.py): FastAPI-застосунок з `/health`, `/whoami`, `/io`, `/cpu` і п'ять `Dockerfile`, які відрізняються одним рішенням. Залежності: `fastapi`, `uvicorn[standard]`, `redis`, `gunicorn`, `uvicorn-worker`. Виміри зроблено на Docker 29.1 (Docker Desktop, WSL2).

Основний [`Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/Dockerfile) прикладу:

```dockerfile title="examples/docker_ci/app/Dockerfile"
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /app

# 1. залежності — рідко змінюються, шар кешується
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2. користувач без root, фіксований UID
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app

# 3. код — останнім, власник root: app не може його переписати
COPY . .
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

# exec-форма: PID 1 — uvicorn, SIGTERM від `docker stop` дістається йому
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

## Команда запуску: `fastapi run` чи `uvicorn` { #cmd }

Останній рядок `Dockerfile` — `CMD` — каже, який процес запустити в контейнері. Тут є два шляхи, і обидва правильні.

**Що показує документація FastAPI.** Образ з `fastapi[standard]` і команда `fastapi run` в exec-формі (JSON-масив):

```dockerfile
CMD ["fastapi", "run", "app/main.py", "--port", "80"]
```

`fastapi run` сам слухає `0.0.0.0`, вимикає перезапуск на змінах і за замовчуванням вмикає `--proxy-headers`. Для першого образу — найпростіший варіант.

**Що робить News Hub.** Кроки 10–12 запускають uvicorn напряму, а `fastapi[standard]` тримають лише в `requirements-dev.txt` — для `fastapi dev` на ноутбуці:

```dockerfile title="steps/12_ci_cd/Dockerfile (фрагмент)"
# Кількість процесів — змінна WEB_CONCURRENCY (uvicorn читає її сам), за замовчуванням 1:
# у контейнері масштабуємо кількістю контейнерів (крок 11), а не --workers усередині.
CMD ["uvicorn", "news_hub.api:app", "--host", "0.0.0.0", "--port", "8000"]
```

??? question "Подумай: в образі прикладу є `fastapi`, але немає `fastapi[standard]`. Що буде, якщо запустити в ньому `fastapi run`?"
    Команда `fastapi` в образі є (її встановлює сам пакет `fastapi`), але працювати вона не буде:

    ```text
    $ docker run --rm part10-slim fastapi run main.py
    …
    RuntimeError: To use the fastapi command, please install "fastapi[standard]":

    	pip install "fastapi[standard]"

    exit=1
    ```

    Команда `fastapi` живе в окремому пакеті `fastapi-cli`, який ставиться лише з `fastapi[standard]`.

Скільки коштує `fastapi[standard]` в образі? Той самий `Dockerfile` прикладу, у `requirements.txt` додано рядок `fastapi[standard]>=0.121`, а `CMD` замінено на `["fastapi", "run", "main.py", "--port", "8000"]`. Обидва образи зібрано того самого дня:

```text
$ docker image ls part10-*
IMAGE                ID             DISK USAGE   CONTENT SIZE   EXTRA
part10-cli:latest    3206504e2ec5        311MB         71.3MB
part10-slim:latest   554a20be7dac        248MB         58.8MB

$ docker run --rm part10-slim pip list | wc -l      # з двома рядками заголовка
26
$ docker run --rm part10-cli pip list | wc -l
65
```

`fastapi[standard]` додав 39 пакетів і 63 МБ: `fastapi-cli`, `fastapi-cloud-cli`, `typer`, `rich`, `jinja2`, `email-validator`, `python-multipart`, `httpx`, `sentry-sdk`, пакети `opentelemetry-*` та інші. Застосунку News Hub для роботи вони не потрібні. Цифри трохи відрізняються від розділу про [базові образи](#base-image): там образ збирали раніше, зі старшими версіями пакетів.

А працює `fastapi run` у контейнері так само добре:

```text
$ docker exec p10-cli sh -c 'cat /proc/1/cmdline | tr "\0" " "'
/usr/local/bin/python3.12 /usr/local/bin/fastapi run main.py --port 8000
docker stop: 0.69 s exit=0
…
INFO:     Started server process [1]
INFO:     app startup: pid=1 uid=10001
…
INFO:     app shutdown: connections closed
INFO:     Application shutdown complete.
INFO:     Finished server process [1]
```

PID 1 — процес Python, у якому працює і `fastapi run`, і uvicorn. Він сам отримує `SIGTERM` і коректно зупиняється.

| | `CMD ["fastapi", "run", …]` | `CMD ["uvicorn", …]` (News Hub) |
|---|---|---|
| залежності в образі | `fastapi[standard]`: +39 пакетів, +63 МБ у прикладі | `fastapi` + `uvicorn[standard]` |
| адреса | `0.0.0.0` за замовчуванням | `--host 0.0.0.0` треба написати |
| довіра до проксі | `--proxy-headers` увімкнено; кому вірити — `--forwarded-allow-ips` або `FORWARDED_ALLOW_IPS` | те саме: `--proxy-headers` увімкнено, `FORWARDED_ALLOW_IPS` ([за проксі](production_server.md#proxy-headers)) |
| кількість процесів | `--workers` або `WEB_CONCURRENCY` | `--workers` або `WEB_CONCURRENCY` |
| де знайти застосунок | шукає сам (`main.py`, `app/main.py`…) або `[tool.fastapi] entrypoint` | рядок імпорту явно: `news_hub.api:app` |

Обидві команди зрештою запускають той самий uvicorn, тому `WEB_CONCURRENCY` і `FORWARDED_ALLOW_IPS` працюють і там, і там: `fastapi run` без `--workers` з `WEB_CONCURRENCY=2` теж запустив два процеси (`Started parent process`, два `app startup`). News Hub обрав uvicorn не через можливості, а через **розмір і явність**: в образі лише те, що потрібно для роботи, а всі параметри запуску видно в одному рядку `CMD`.

??? question "Подумай: News Hub пише `--host 0.0.0.0` явно. А що буде, якщо його забути?"
    Запуск образу прикладу з `uvicorn main:app --port 8000`, без `--host`:

    ```text
    --- 1. uvicorn без --host
    INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
    curl: (56) Recv failure: Connection reset by peer
     curl exit=56
    --- 2. CMD образу (--host 0.0.0.0)
    INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
    {"status":"ok"} curl exit=0
    ```

    У контейнері `127.0.0.1` — це сам контейнер. Запит з комп'ютера через `-p 127.0.0.1:18195:8000` приходить на інший мережевий інтерфейс контейнера, і там його ніхто не слухає. Сервер «працює», журнал чистий, а Тарас отримує обрив з'єднання. Класичне «у мене працює» — тільки тепер ти знаєш причину.

## Шари: що займає місце { #layers }

Образ зібрано. Перше, що дивує новачка, — його розмір. `docker history` показує кожну інструкцію і скільки вона додала:

```text
$ docker history part10-slim --format 'table {{.CreatedBy}}\t{{.Size}}'
CREATED BY                                      SIZE
CMD ["uvicorn" "main:app" "--host" "0.0.0.0"…   0B
HEALTHCHECK &{["CMD" "python" "-c" "import u…   0B
EXPOSE [8000/tcp]                               0B
USER app                                        0B
COPY . . # buildkit                             20.5kB
RUN /bin/sh -c useradd --uid 10001 --no-crea…   49.2kB
RUN /bin/sh -c pip install --no-cache-dir -r…   53.3MB
COPY requirements.txt . # buildkit              12.3kB
WORKDIR /app                                    8.19kB
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFER…   0B
CMD ["python3"]                                 0B
…                                               (шари python:3.12-slim)
RUN /bin/sh -c set -eux;   savedAptMark="$(a…   41.4MB
```

Читати знизу вгору: спочатку шари базового образу `python:3.12-slim`, потім наші інструкції в порядку `Dockerfile`.

??? question "Подумай: що з цього списку важить найбільше — твій код, бібліотеки чи щось інше?"
    - **Код — 20 кБ, залежності — 53 МБ, решта — базовий образ.** Те, що ти пишеш, майже нічого не важить. Розмір визначає вибір бази й залежностей.
    - Інструкції `CMD`, `USER`, `EXPOSE`, `HEALTHCHECK` — `0B`: це метадані, а не файли.

Ще два правила про шари:

- **Видалення в наступному шарі місця не звільняє.** `RUN pip install …` і потім `RUN rm -rf /root/.cache` — кеш лишився в попередньому шарі. Шар — це знімок, і наступний шар лише ховає файл, а не стирає його. Прибирати треба в тому самому `RUN`. Найпростіше взагалі не створювати кеш: `pip install --no-cache-dir`, `apt-get install … && rm -rf /var/lib/apt/lists/*`.
- **Порядок шарів визначає кеш.** Docker перебудовує шар, якщо змінилась його інструкція або файли, які вона копіює, — і **всі шари після нього**. Чому `requirements.txt` копіюють до коду і що стається, коли порядок навпаки (128 с замість 0,1 с на кожну зміну коду), показано на [кроці 10: шари й кеш](../tutorials/10_docker/layers_cache.md#wrong-order).

## Базовий образ: повний, slim, Alpine { #base-image }

Рядок `FROM` обирає **базовий образ** — готову файлову систему, на яку лягають наші шари. Для Python є три популярні варіанти. Той самий застосунок, ті самі залежності, різна база ([`Dockerfile.naive`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/Dockerfile.naive), [`Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/Dockerfile), [`Dockerfile.alpine`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/Dockerfile.alpine)):

??? question "Подумай: «slim» означає «урізаний». Наскільки великою може бути різниця між повним `python:3.12` і `python:3.12-slim` — на 10 %? удвічі?"
    Значно більше. Справжні виміри:

    ```text
    $ docker image ls
    IMAGE                    DISK USAGE   CONTENT SIZE
    part10-naive:latest          1.71GB          444MB      ← FROM python:3.12
    part10-slim:latest            246MB         58.2MB      ← FROM python:3.12-slim
    part10-alpine:latest          138MB         33.3MB      ← FROM python:3.12-alpine
    ```

    Повний образ майже в 7 разів більший за slim.

`CONTENT SIZE` — скільки завантажує сервер при `docker pull` (стиснені шари). `DISK USAGE` — скільки образ займає розпакованим.

| База | Що всередині | Коли |
|---|---|---|
| `python:3.12` | Debian з компіляторами, заголовками, git, curl | етап збірки, де щось компілюється; не для запуску |
| `python:3.12-slim` | Debian без інструментів збірки, glibc | типовий вибір для запуску Python |
| `python:3.12-alpine` | Alpine, **musl** замість glibc, busybox | коли важить кожен мегабайт і всі залежності мають колеса `musllinux` |

**glibc** і **musl** — дві різні стандартні бібліотеки C. На них спираються Python і всі скомпільовані розширення.

**Alpine для Python — не завжди виграш.** Колесо (wheel) — це вже зібраний пакет під конкретну платформу. Колеса `manylinux` зібрано під glibc, і в Alpine вони не підходять. Якщо колеса `musllinux` немає, `pip` збирає пакет із сирців. Тоді в образ потрібно поставити `gcc` і заголовки, збірка займає хвилини, а виграш у розмірі зникає. Для залежностей цього прикладу колеса є:

```text
Downloading httptools-0.9.0-cp312-cp312-musllinux_1_2_x86_64.whl (536 kB)
Downloading pydantic_core-2.50.4-cp312-cp312-musllinux_1_1_x86_64.whl (2.5 MB)
Downloading uvloop-0.23.0-cp312-cp312-musllinux_1_2_x86_64.whl.metadata (5.1 kB)
```

Тож Alpine вийшов на 108 МБ меншим. Перш ніж переходити, перевір кожну залежність: `pip download --only-binary=:all: --platform musllinux_1_2_x86_64 -r requirements.txt`. Окрім коліс, musl відрізняється від glibc поведінкою DNS-резолвера, локалей і швидкодією алокатора пам'яті. Зазвичай це не важливо, але якщо щось поводиться дивно лише в Alpine-образі, причина часто тут. Безпечний вибір за замовчуванням — `slim`.

## Багатоетапна збірка { #multi-stage }

**Задача.** Залежність не має колеса під твою платформу, і її треба компілювати. Для збірки потрібен `build-essential` (у цьому прикладі ≈ 440 МБ), а для роботи він не потрібен.

??? question "Подумай: компілятор потрібен на хвилину збірки, а потім лише займає місце і дає атакувальнику інструмент. Як отримати скомпільований пакет без компілятора в образі?"
    Зібрати в одному образі, а скопіювати результат в інший. Це і є **багатоетапна збірка**: у `Dockerfile` кілька `FROM`, кожен починає новий етап, і фінальний образ — лише останній етап.

[`Dockerfile.multistage`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/Dockerfile.multistage) імітує таку залежність: `--no-binary httptools` змушує `pip` зібрати `httptools` із сирців.

```dockerfile title="examples/docker_ci/app/Dockerfile.multistage (фрагмент)"
FROM python:${PYTHON}-slim AS builder
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY requirements.txt .
RUN pip install --no-cache-dir --no-binary "$NO_BINARY" -r requirements.txt

FROM python:${PYTHON}-slim AS runtime
ENV PATH=/opt/venv/bin:$PATH
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
COPY --from=builder /opt/venv /opt/venv      # лише venv: ні gcc, ні заголовків
```

Покроково:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph M1["1 · етап builder"]
        direction LR
        A1["slim + build-essential"] --> A2["venv /opt/venv<br>httptools з сирців"]
    end
    subgraph M2["2 · етап runtime"]
        direction LR
        B1["чистий slim<br>+ користувач app"] --> B2["COPY --from=builder<br>/opt/venv"]
    end
    subgraph M3["3 · результат"]
        direction LR
        C1["образ: лише runtime<br>263 МБ"]
        C2["builder з gcc<br>700 МБ — не потрапляє"]
    end
    M1 --> M2 --> M3

    class A1,A2,B1,B2 step
    class C1 success
    class C2 warning
```

```text
#9 7.322   Building wheel for httptools (pyproject.toml): started
#9 13.72   Building wheel for httptools (pyproject.toml): finished with status 'done'

$ docker image ls
part10-builder:latest     700MB    171MB      ← --target builder: так виглядав би образ «усе в одному»
part10-multi:latest       263MB   62.1MB      ← фінальний етап
part10-slim:latest        246MB   58.2MB      ← без компіляції взагалі
```

- **Фінальний образ отримує лише те, що скопійовано через `COPY --from`.** Компілятор, заголовки й кеш apt лишились у `builder`. Без багатоетапної збірки образ важив би 700 МБ.
- **Віртуальне середовище — зручна одиниця копіювання.** Усе встановлене лежить в одній папці, і `PATH=/opt/venv/bin:$PATH` робить його активним. Python у `runtime` має бути **тієї самої версії й тієї самої бази**, що в `builder` (тому `ARG PYTHON` спільний): скомпільовані модулі прив'язані до версії Python і libc.
- **`--target builder`** збирає лише проміжний етап. Так перевіряють, що він працює, або запускають у ньому тести.

??? question "Подумай: `part10-multi` (263 МБ) більший за `part10-slim` (246 МБ). Чому, і коли тоді багатоетапність варта зусиль?"
    **Якщо компілювати нічого, багатоетапність нічого не дає.** `part10-multi` на 17 МБ більший за `part10-slim`, бо у venv є власний `pip`. Її беруть, коли є що лишити позаду: компілятор, Node для збірки фронтенду, інструменти завантаження моделей.

## `ENTRYPOINT` і `CMD` { #entrypoint }

Іноді перед стартом сервера треба щось зробити: перевірити змінні, дочекатися файла, зібрати конфіг. Для цього є друга інструкція — `ENTRYPOINT`.

`CMD` — команда за замовчуванням, `ENTRYPOINT` — програма, якій передаються аргументи. Docker склеює їх так:

| `ENTRYPOINT` | `CMD` | Що запускається | `docker run образ alembic upgrade head` |
|---|---|---|---|
| — | `["uvicorn", "main:app"]` | `uvicorn main:app` | `alembic upgrade head` (CMD замінено) |
| `["/entrypoint.sh"]` | `["uvicorn", "main:app"]` | `/entrypoint.sh uvicorn main:app` | `/entrypoint.sh alembic upgrade head` |
| `/entrypoint.sh` (shell-форма) | будь-що | `/bin/sh -c /entrypoint.sh` — **CMD ігнорується** | так само, аргументи загублено |

**Exec-форма** — JSON-масив `["програма", "аргумент"]`: Docker запускає програму напряму. **Shell-форма** — звичайний рядок: Docker запускає `/bin/sh -c "рядок"`, і PID 1 стає shell.

`ENTRYPOINT`-скрипт потрібен, коли перед стартом треба щось підготувати. Головне правило — останній рядок `exec "$@"` ([`entrypoint.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/entrypoint.sh)):

```sh title="examples/docker_ci/app/entrypoint.sh"
#!/bin/sh
set -e
echo "entrypoint: підготовка (тут могли б бути міграції чи перевірка змінних), далі: $*"
exec "$@"
```

`"$@"` — усі аргументи скрипту, тобто `CMD`. `exec` **замінює** процес shell процесом з `CMD`.

??? question "Подумай: а якщо написати просто `"$@"`, без `exec`? Команда однаково запуститься. Що зміниться?"
    Зміниться, **хто PID 1**. Без `exec` ([`entrypoint-noexec.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/entrypoint-noexec.sh)) shell лишається PID 1:

    ```text
    --- exec "$@"
    1 /usr/local/bin/python3.12 /usr/local/bin/uvicorn main:app --host 0.0.0.0 --port 8000
    --- "$@" без exec
    1 /bin/sh /entrypoint.sh uvicorn main:app --host 0.0.0.0 --port 8000
    7 /usr/local/bin/python3.12 /usr/local/bin/uvicorn main:app --host 0.0.0.0 --port 8000

    --- exec:    docker stop: 0.42 s   exit=0     INFO: app shutdown: connections closed
    --- без exec: docker stop: 10.29 s  exit=137   (рядка про shutdown немає)
    ```

    `docker stop` надсилає `SIGTERM` лише PID 1. Shell його не передає далі, і uvicorn нічого не знає. Через 10 секунд Docker надсилає `SIGKILL` — exit 137 (128 + 9), і `lifespan shutdown` не виконується.

Це та сама пастка, що shell-форма `CMD` на [кроці 10](../tutorials/10_docker/health_shutdown.md#stop), тільки схована у скрипті: у `Dockerfile` все в exec-формі, а сигнал однаково не доходить до застосунку.

Аргументи `docker run` замінюють `CMD`, а скрипт лишається. `--entrypoint` замінює сам скрипт:

```text
$ docker run --rm part10-ep-exec python -c "import os; print('override CMD, uid', os.getuid())"
entrypoint: підготовка (тут могли б бути міграції чи перевірка змінних), далі: python -c import os; print('override CMD, uid', os.getuid())
override CMD, uid 10001
$ docker run --rm --entrypoint id part10-ep-exec
uid=10001(app) gid=10001(app) groups=10001(app)
```

## PID 1 і сигнали { #signals }

Здавалося б, exec-форма вирішує все. Але PID 1 у контейнері особливий навіть тоді.

??? question "Подумай: звичайний Python-скрипт без жодного обробника сигналів отримує `SIGTERM`. На ноутбуці він одразу завершиться. А в контейнері, де він PID 1?"
    Не завершиться. Ядро Linux **не застосовує дію за замовчуванням** до сигналів, які PID 1 не обробляє сам. Для звичайного процесу `SIGTERM` без обробника означає «завершитись». Для PID 1 він не означає нічого. Так ядро захищає головний процес системи від випадкового вбивства, а в контейнері головний процес — твій застосунок.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1. docker stop -t 10"]
        direction LR
        A1["SIGTERM"] --> A2["лише PID 1"]
    end
    subgraph S2["2. хто PID 1"]
        direction LR
        B1{"має обробник<br>SIGTERM?"}
        B2["uvicorn, gunicorn:<br>так"]
        B3["python скрипт.py,<br>sh без trap: ні"]
        B1 -->|"так"| B2
        B1 -->|"ні"| B3
    end
    subgraph S3["3. результат"]
        direction LR
        C1["lifespan shutdown,<br>exit 0"]
        C2["сигнал проігноровано,<br>через 10 с SIGKILL, 137"]
    end
    S1 --> S2
    B2 --> C1
    B3 --> C2

    class A1,A2 step
    class B1 decision
    class B2,C1 success
    class B3,C2 error
```

Перевірка: власний воркер `python -c "…time.sleep(600)"` без обробника сигналів, у exec-формі.

```text
без обробника SIGTERM (без --init): 12.98 s   exit=137
без обробника SIGTERM --init:        0.24 s   exit=143
```

- **`docker run --init`** (у Compose — `init: true`) робить PID 1 маленьку програму `docker-init` (tini). Вона пересилає сигнали дочірньому процесу і прибирає процеси-зомбі (завершені процеси, про яких ніхто не «забрав» звістку). Дочірній Python отримує `SIGTERM` як звичайний процес і завершується (143 = 128 + 15).
- **Для власних воркерів** (черга, планувальник, бот) потрібен обробник: `signal.signal(signal.SIGTERM, …)` або `loop.add_signal_handler(...)`. aiogram, arq, Celery, uvicorn ставлять його самі.
- Скільки часу між `SIGTERM` і `SIGKILL`, задає `docker stop -t`, `--stop-timeout` або `stop_grace_period` у Compose. За замовчуванням 10 с, але налаштування Docker на машині можуть це змінити. Перевір: `docker inspect -f '{{.Config.StopTimeout}}' контейнер`. Що буде із запитом, який триває довше, — у розділі [uvicorn, nginx і HTTPS](production_server.md#graceful).

??? question "Подумай: `--init` пересилає сигнали. Чи врятує він entrypoint-скрипт без `exec`?"
    **`--init` не лікує відсутній `exec`.** З `entrypoint-noexec.sh` і `--init` сигнал отримує shell. Shell завершується, контейнер зупиняється, а uvicorn гине разом з ним, так і не виконавши `lifespan`:

    ```text
    1 /sbin/docker-init -- /entrypoint.sh uvicorn main:app …
    7 /bin/sh /entrypoint.sh uvicorn main:app …
    8 /usr/local/bin/python3.12 /usr/local/bin/uvicorn main:app …
    docker stop: 0.40 s   exit=143      (рядка «app shutdown» немає)
    ```

    Зупинка швидка, але некоректна: з'єднання з базою не закрито, запити обірвано.

## `HEALTHCHECK` { #healthcheck }

Контейнер запущено. Але «процес живий» ще не означає «застосунок відповідає». `HEALTHCHECK` у `Dockerfile` — команда, яку Docker сам періодично запускає всередині контейнера. Код виходу `0` означає `healthy`:

```text
$ docker ps --format '{{.Status}}'
Up 1 second (health: starting)
Up 8 seconds (healthy)
$ docker inspect -f '{{range .State.Health.Log}}{{.ExitCode}} {{.Start.Format "15:04:05"}}{{end}}' part10-health
0 03:57:04
```

??? question "Подумай: чому в `HEALTHCHECK` прикладу Python з `urllib`, а не звичний `curl http://127.0.0.1:8000/health`?"
    Команда виконується **в контейнері**: потрібна програма має бути в образі. У `slim` немає `curl`, тому перевірку пишуть на Python з `urllib`. Додавати `curl` лише заради перевірки — зайвий пакет і зайва поверхня атаки.

- `healthy` сам по собі нічого не перезапускає. Статус читають Compose (`depends_on: condition: service_healthy`, `up --wait`), Swarm і людина в `docker ps`. Kubernetes `HEALTHCHECK` з образу не використовує, у нього свої `livenessProbe` і `readinessProbe`.
- Що саме перевіряти (`/health` проти `/health/ready`) — [крок 10](../tutorials/10_docker/health_shutdown.md#ready).

## Сканування образу { #scan }

Базовий образ і залежності час від часу отримують CVE (публічно відомі вразливості, кожна з номером на кшталт `CVE-2024-12345`). Сканер порівнює пакети в образі з базою вразливостей:

```bash
docker scout quickview part10-slim             # Docker Scout (у Docker Desktop)
trivy image --severity HIGH,CRITICAL part10-slim
```

!!! warning "Тут не запускалось"
    `docker scout` на машині автора вимагав входу в Docker Hub, а Trivy не встановлений. Виводу сканування на цій сторінці немає.

??? question "Подумай: без сканера — як оцінити, в якому з образів `part10-naive` і `part10-slim` знайдеться більше вразливостей?"
    За розміром вмісту: у `part10-naive` у 7 разів більше вмісту, ніж у `part10-slim`, а отже, і пакетів, у яких можуть знайтися CVE.

Менша база, оновлення бази (`docker build --pull`) і регулярне перезбирання образу дають більше, ніж будь-який сканер. У CI сканування ставлять окремим кроком після збірки ([CI/CD](ci_cd.md#image)). News Hub на кроці 12 сканує не весь образ, а Python-залежності з `requirements.lock` (`pip-audit`, [ланцюг постачання](ci_cd.md#supply-chain)). Пакети Debian з базового образу ця перевірка не бачить.

## У News Hub { #news-hub }

[`steps/12_ci_cd/Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/Dockerfile) — одноетапний `python:3.12-slim`:

- **Залежності — з `requirements.lock` з хешами** (лише крок 12). Шар залежностей тепер будується не з `requirements.txt`, а з lock-файла:

    ```dockerfile title="steps/12_ci_cd/Dockerfile (фрагмент)"
    COPY requirements.lock .
    RUN pip install --no-cache-dir --require-hashes -r requirements.lock
    ```

    `requirements.txt` описує діапазони (`fastapi>=0.166`): з ними два перезбирання з різницею в тиждень можуть дати різні версії, і образ, перевірений у CI, не той, що потрапить на сервер. `requirements.lock` згенеровано з нього (`uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock`). Там точні версії всіх 68 пакетів, разом із залежностями залежностей, і `sha256` кожного файлу. `--require-hashes` не дасть встановити пакет, у якого немає хешу чи хеш не збігся: підмінений на PyPI чи по дорозі файл не встановиться. `requirements.txt` свої діапазони зберігає. Це те, що проєкт **підтримує**, і CI перевіряє нижні межі окремим job ([крок 12: мінімальні версії](../tutorials/12_ci_cd/what_to_check.md#min-versions)). Lock — це те, що проєкт **постачає**. Кеш шару тепер злітає, коли змінився lock. Чи відповідає lock файлу `requirements.txt` і чи немає в ньому відомих вразливостей, перевіряє CI ([ланцюг постачання](ci_cd.md#supply-chain)). На кроках 10–11 образ ще встановлює залежності з `requirements.txt`.

- **`fastapi[standard]` — лише в `requirements-dev.txt`.** В образі немає `fastapi-cli`, тому `CMD` запускає uvicorn напряму ([команда запуску](#cmd)). На ноутбуці `fastapi dev` працює як завжди.
- **База — `slim`, без багатоетапної збірки.** Усі залежності (`asyncpg`, `uvloop`, `bcrypt`, `pydantic-core`) мають колеса `manylinux`, компілювати нічого. Другий етап лише додав би venv.
- **`CMD` в exec-формі, `ENTRYPOINT` немає.** Міграції виконуються не скриптом перед стартом, а окремим сервісом `migrate` у Compose. Так їх запускають один раз, а не в кожній копії API ([крок 11: випуск окремо від роботи](../tutorials/11_compose_deploy/startup_order.md#release)).
- **Інші процеси — з того самого образу заміною `CMD`:** `command: ["alembic", "upgrade", "head"]`, `command: ["python", "-m", "news_hub.bot"]`. `dp.start_polling` в aiogram 3 за замовчуванням сам ставить обробники `SIGTERM` і `SIGINT` (`handle_signals=True`), тож `--init` боту не потрібен.
- Користувач `app` з UID 10001, `HEALTHCHECK` на Python, `.dockerignore`, `WEB_CONCURRENCY` — [крок 10](../tutorials/10_docker/index.md).

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `uvicorn main:app` без `--host` у контейнері | сервер слухає `127.0.0.1` контейнера; ззовні — `Connection reset by peer` | `--host 0.0.0.0` або `fastapi run` |
| `CMD ["fastapi", "run", …]` без `fastapi[standard]` в образі | `RuntimeError: To use the fastapi command, please install "fastapi[standard]"` | встановити `fastapi[standard]` або запускати `uvicorn` |
| `fastapi dev` на сервері | стеження за файлами, лише `127.0.0.1` | `fastapi run` або `uvicorn --host 0.0.0.0` |
| `FROM python:3.12` для запуску | 1,7 ГБ, компілятори в робочому образі | `python:3.12-slim`; повний — лише в етапі збірки |
| Alpine «бо менший», без перевірки коліс | збірка з сирців, хвилини, gcc в образі | `pip download --only-binary=:all: --platform musllinux_…` до переходу |
| `RUN rm -rf кеш` окремим шаром | розмір не змінився | прибирати в тому самому `RUN` або `--no-cache-dir` |
| `runtime` на іншій версії Python, ніж `builder` | `ImportError` скомпільованих модулів | спільний `ARG PYTHON` для обох `FROM` |
| `ENTRYPOINT`-скрипт без `exec "$@"` | PID 1 — shell, `docker stop` 10 с, exit 137 | `exec "$@"` останнім рядком |
| `ENTRYPOINT` у shell-формі | `CMD` і аргументи `docker run` ігноруються | `ENTRYPOINT ["/entrypoint.sh"]` |
| власний воркер без обробника `SIGTERM` | ігнорує `docker stop`, exit 137 | обробник сигналу або `init: true` |
| міграції в `ENTRYPOINT` API | виконуються в кожній копії одночасно | окремий разовий сервіс `migrate` |
| `pip install -r requirements.txt` з діапазонами | кожна збірка може взяти інші версії | lock з точними версіями й `--require-hashes` |

## Налагодження { #debugging }

| Симптом | Перевір |
|---|---|
| `Connection reset by peer` / `Connection refused` з комп'ютера | журнал: `Uvicorn running on http://127.0.0.1` — потрібен `--host 0.0.0.0`; чи є `-p` у `docker run` |
| образ більший, ніж очікував | `docker history образ` — який шар; `docker image ls` — `CONTENT SIZE` |
| `docker stop` триває 10 с | хто PID 1: `docker top контейнер` або `cat /proc/1/cmdline` у контейнері |
| exit 137 | `docker inspect -f '{{.State.ExitCode}} {{.State.OOMKilled}}'`: SIGKILL від `stop` чи від браку пам'яті |
| `exec format error` при старті | у скрипті немає рядка `#!`; образ зібрано під іншу архітектуру (arm64/amd64) |
| `no such file or directory` для наявного `/entrypoint.sh` | рядки CRLF (файл з Windows): ядро шукає `/bin/sh\r` |
| `permission denied` на `/entrypoint.sh` | немає біта виконання: `COPY --chmod=755` |
| у контейнері не той код | кеш шару `COPY . .` або старий тег: `docker build --no-cache`, перевір `docker image ls` |
| `unhealthy` | `docker inspect -f '{{json .State.Health}}'` — вивід останніх перевірок |

## Безпека { #security }

- **Не root.** `USER app` з фіксованим UID, код належить root: зламаний процес не перепише код і не отримає root у контейнері. `touch /app/hack.py` від `app` → `Permission denied`.
- **У фінальному образі немає компілятора, git і curl.** Те, чого немає, атакувальник не використає. Це головна користь багатоетапної збірки для безпеки, а не лише для розміру. З тієї самої причини в образі News Hub немає `fastapi[standard]`: менше пакетів — менше того, що треба оновлювати.
- **Секрети не потрапляють ні в шари, ні в `ARG`.** `ARG` і `ENV` видно в `docker history` та `docker inspect`. Файл, скопійований і видалений пізніше, лишається в шарі. Секрет на час збірки передають через `RUN --mount=type=secret`, а на час роботи — змінними середовища ([крок 10](../tutorials/10_docker/user_data_env.md#env-file)).
- **Тег бази фіксує версію Python, але не патчі.** `python:3.12-slim` оновлюється, коли виходять виправлення. Регулярно перезбирай образ з `--pull`. Для повної відтворюваності тег фіксують за digest (`python:3.12-slim@sha256:…`), але тоді оновлювати його треба самому.
- **Точні версії з хешами.** Lock-файл і `pip install --require-hashes` гарантують, що в образі саме ті пакети, які перевіряли, а не підмінені.
- **Сканер не замінює оновлень**, він лише показує, що оновити.

## Питання { #questions }

1. Чим `fastapi run` відрізняється від `fastapi dev`? А від `uvicorn main:app` без параметрів?
2. Чому News Hub запускає в образі `uvicorn`, а не `fastapi run`?
3. Чому `RUN rm -rf /root/.cache/pip` окремою інструкцією не зменшує образ?
4. Коли Alpine-образ збирається довше і виходить більшим за `slim`?
5. Що потрапляє у фінальний образ багатоетапної збірки?
6. Чому `part10-multi` вийшов більшим за `part10-slim`?
7. Що станеться з `CMD`, якщо `ENTRYPOINT` записано в shell-формі?
8. Чому `ENTRYPOINT`-скрипт має закінчуватись `exec "$@"`?
9. Python-скрипт без обробника сигналів у exec-формі — чому `docker stop` однаково чекає 10 с?
10. Чи допоможе `--init`, якщо в entrypoint-скрипті немає `exec`?

??? success "Відповіді"

    1. `fastapi run` — режим production: без стеження за файлами і на `0.0.0.0`; `fastapi dev` — з перезапуском на змінах і на `127.0.0.1`. `uvicorn main:app` без параметрів теж слухає лише `127.0.0.1`.
    2. Щоб образ був меншим: `fastapi run` потребує `fastapi[standard]` (у прикладі +39 пакетів, +63 МБ), а uvicorn уже є. Можливості однакові: обидва читають `WEB_CONCURRENCY` і `FORWARDED_ALLOW_IPS`; параметри запуску видно явно в `CMD`.
    3. Кожна інструкція — шар; файли попереднього шару лишаються в образі, видалення лише ховає їх у новому шарі. Прибирати треба в тому самому `RUN` або не створювати кеш (`--no-cache-dir`).
    4. Коли для залежності немає колеса `musllinux`: `pip` компілює з сирців, потрібні `gcc` і заголовки, збірка займає хвилини.
    5. Лише фінальний етап і те, що скопійовано через `COPY --from=…`; компілятори й кеш проміжних етапів — ні.
    6. Компілювати було нічого, а venv має власний `pip`; багатоетапність корисна, коли є що лишити в `builder`.
    7. Ігнорується: запускається `/bin/sh -c скрипт`, ні `CMD`, ні аргументи `docker run` не передаються.
    8. `exec` замінює shell процесом застосунку: той стає PID 1 і сам отримує `SIGTERM`. Без `exec` сигнал отримує shell і не передає його.
    9. Ядро не застосовує дію за замовчуванням до сигналів PID 1 без обробника; `SIGTERM` ігнорується, через 10 с — `SIGKILL`, exit 137.
    10. Ні: tini передасть сигнал shell, shell завершиться, контейнер зупиниться, а застосунок буде вбито без `lifespan`.

## Що далі { #next }

[Docker Compose для FastAPI: PostgreSQL, Redis і nginx](compose.md) — образ готовий; тепер кілька контейнерів, які мають знайти одне одного, стартувати в правильному порядку і не загубити дані.

**Джерела:** FastAPI — [FastAPI in Containers — Docker](https://fastapi.tiangolo.com/deployment/docker/), [Run a Server Manually](https://fastapi.tiangolo.com/deployment/manually/), [Deployments Concepts](https://fastapi.tiangolo.com/deployment/concepts/), [FastAPI CLI](https://fastapi.tiangolo.com/fastapi-cli/); Docker — [Dockerfile reference](https://docs.docker.com/reference/dockerfile/) (розділи «ENTRYPOINT», «Understand how CMD and ENTRYPOINT interact», «HEALTHCHECK»), [Multi-stage builds](https://docs.docker.com/build/building/multi-stage/), [Building best practices](https://docs.docker.com/build/building/best-practices/), [docker container run — `--init`](https://docs.docker.com/reference/cli/docker/container/run/#init), [Build secrets](https://docs.docker.com/build/building/secrets/); [Docker Official Images — python](https://hub.docker.com/_/python) (варіанти `slim`, `alpine`); Python Packaging — [Platform compatibility tags](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/) (manylinux, musllinux); [tini](https://github.com/krallin/tini).
