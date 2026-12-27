---
title: "FastAPI у production: uvicorn workers, nginx і HTTPS"
description: "Як запустити FastAPI на сервері: uvicorn чи gunicorn, скільки воркерів, зупинка без втрати запитів, справжній IP за nginx, HTTPS, журнали й оновлення."
---

# FastAPI у production: uvicorn workers, nginx і HTTPS

**Коротко.** На сервері запускай `fastapi run` або `uvicorn` без `--reload` і постав перед ним nginx, який приймає HTTPS. Воркери допомагають, коли код багато рахує, але не став їх більше, ніж ядер дозволено контейнеру. Якщо запити лише чекають базу чи мережу, часто досить одного async-воркера.

> **Що ти винесеш з цього розділу.** Ти зрозумієш, що відбувається з FastAPI-застосунком, який місяцями працює на сервері, а не п'ять хвилин на ноутбуці. Спершу напишеш на простому Python власний «менеджер процесів»: головний процес запускає воркерів і піднімає того, що впав. Потім подивишся, як те саме роблять uvicorn і gunicorn, і виміряєш, скільки воркерів справді потрібно контейнеру з обмеженням CPU. Далі — три речі, що ламаються непомітно: зупинка посеред запиту, адреса клієнта за nginx і журнал, який з'їдає диск. Код: [`examples/docker_ci/server/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/docker_ci/server), [`examples/docker_ci/app/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/main.py), [`scripts/load.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/scripts/load.py), стек [`compose/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/docker_ci/compose); версії: Docker 29.1, Docker Desktop у WSL2, 16 ядер; uvicorn 0.57, gunicorn 27.0, uvicorn-worker 0.4.

## Історія: перший тиждень на сервері { #story }

Дмитро нарешті підняв News Hub на сервері: образ ([Dockerfile для FastAPI](docker_image.md)), Compose з nginx, Redis і базою ([Docker Compose](compose.md)). Тарас перемкнув мобільний клієнт на справжню адресу. Перший тиждень приносить чотири дивні повідомлення:

1. «У журналі `Worker was sent SIGKILL! Perhaps out of memory?` — і все працює далі. Хто його перезапустив?»
2. Тарас радить: «На сервері 16 ядер — став 33 воркери, формула 2 × ядра + 1». Пам'ять закінчується, а швидше не стало.
3. Після кожного оновлення кілька користувачів бачать обірвані запити.
4. Обмеження «5 спроб входу на хвилину» блокує **всіх** користувачів одночасно: для застосунку всі вони приходять з однієї адреси.

А через місяць диск сервера заповнюється до кінця, і падає база.

??? question "Подумай: що з цих проблем розв'язує Docker, а що ні?"
    Docker дає однакове середовище і перезапуск контейнера (`restart: unless-stopped`). Але він не знає, **скільки процесів** запускати всередині, **скільки чекати** незавершені запити при зупинці, **кому вірити** в заголовку `X-Forwarded-For` і **скільки журналу** зберігати. Це налаштування трьох шарів, які стоять між користувачем і твоїм кодом: проксі, менеджера процесів і самого ASGI-сервера. Їм присвячено цю сторінку.

## Спершу — простий Python: менеджер процесів руками { #plain-python }

Почнімо з першого повідомлення. Хто перезапустив воркера? Щоб зрозуміти, напишемо такого «наглядача» самі, лише зі стандартної бібліотеки. Головний процес запускає двох воркерів (дочірні процеси Python), раз на 0,2 с питає кожного «ти живий?» (`poll()`) і запускає нового замість мертвого:

```python title="examples/docker_ci/server/plain_supervisor.py (фрагмент)"
def start_worker() -> subprocess.Popen[bytes]:
    return subprocess.Popen([sys.executable, "-c", WORKER])


workers = [start_worker() for _ in range(2)]
...
os.kill(victim.pid, signal.SIGKILL)                  # як kill -9 або OOM killer ядра

while time.monotonic() < deadline:                   # цикл нагляду: хто з воркерів помер?
    for i, w in enumerate(workers):
        code = w.poll()
        if code is not None:
            print(f"головний: воркер {w.pid} помер (код {code}) — запускаю нового")
            workers[i] = start_worker()
    time.sleep(0.2)

for w in workers:                                    # зупинка: SIGTERM усім і чекати
    w.send_signal(signal.SIGTERM)
```

```text
$ python server/plain_supervisor.py
головний процес 1280677: запускаю 2 воркери
  воркер 1280678: старт
  воркер 1280679: старт
--- kill -9 воркера 1280678
головний: воркер 1280678 помер (код -9) — запускаю нового
  воркер 1280684: старт
--- SIGTERM усім: [1280684, 1280679]
  воркер 1280684: SIGTERM, завершуюсь
  воркер 1280679: SIGTERM, завершуюсь
головний: воркер 1280684 завершився з кодом 0
головний: воркер 1280679 завершився з кодом 0
```

Тридцять рядків — і в нас є головний процес, який тримає два воркери живими і коректно зупиняє їх. Код `-9` означає «убито сигналом 9» (`SIGKILL`): так ядро Linux убиває процес, якому забракло пам'яті.

??? question "Подумай: наш наглядач працює. Чого йому бракує, щоб обслуговувати HTTP?"
    - **Спільного порту.** Усі воркери мають слухати той самий порт `8000`. Наш наглядач нічого не знає про сокети: їх треба відкрити в головному процесі й передати дітям (або кожному відкрити з `SO_REUSEPORT`).
    - **Перевірки «завис».** `poll()` бачить лише **мертвого** воркера. Воркер, що застряг у нескінченному циклі, живий — і так і висітиме.
    - **Чекання на запити.** При зупинці воркер має спершу доробити прийняті запити, а не вийти одразу.
    - **Перезапуску проти витоків пам'яті**, сигналів «додай воркера», журналу.

    Усе це вже написано: **uvicorn** (`--workers`) і **gunicorn**. Наш наглядач — щоб ти бачив, що всередині них немає магії.

## Ідея: зала, кухня і кухарі { #idea }

Уяви ресторан. Гості не заходять на кухню напряму:

- **Адміністратор зали** (проксі, nginx) зустрічає гостей біля дверей, перевіряє бронювання, проводить до столу й передає замовлення на кухню. На замовленні він пише номер столу — інакше кухня не знатиме, кому нести страву.
- **Шеф-кухар** (менеджер процесів) сам не готує. Він вирішує, скільки кухарів сьогодні на зміні, і ставить нового, якщо хтось захворів посеред вечора.
- **Кухарі** (воркери uvicorn) готують. Кожен веде кілька замовлень одночасно: поки суп вариться, він нарізає салат (це async, цикл подій).

Коли ресторан закривається, адміністратор перестає пускати гостей, а кухарі **доготовують** те, що вже прийняли. Але якщо власник вимкне світло через 10 секунд, недоготовані страви так і лишаться на плиті.

Кожна роль налаштовується окремо, і помилка в одній не видна з іншої. Адміністратор, який пише на всіх замовленнях «стіл 1», не ламає кухню — просто всі страви несуть на один стіл.

## Проблема { #problem }

`fastapi dev` на ноутбуці й процес, який місяцями обслуговує користувачів, — різні речі. На сервері треба вирішити, скільки процесів запускати і хто їх перезапустить, коли один упаде. Запит приходить через nginx по HTTPS, тож застосунок має дізнатися справжню адресу клієнта й те, що з'єднання було захищеним. При оновленні треба зупинитися, не обірвавши запитів. Журнал не повинен з'їсти весь диск.

На [кроці 11](../tutorials/11_compose_deploy/index.md) все це зроблено для News Hub: nginx перезаписує `X-Forwarded-For`, uvicorn вірить лише nginx, є HTTPS через certbot чи Caddy, а оновлення займає 7 секунд простою. Ця сторінка пояснює механізми загалом і вимірює те, що там лишилося осторонь: воркери під обмеженням CPU, менеджер процесів, зупинку з незавершеними запитами, схему й префікс за проксі.

## Ментальна модель { #mental-model }

```mermaid
sequenceDiagram
    participant C as Клієнт
    participant N as nginx :443
    participant M as uvicorn / gunicorn<br>головний процес
    participant W as воркер (процес)
    participant A as FastAPI app

    C->>N: HTTPS GET /whoami
    Note over N: TLS знято тут
    N->>W: HTTP GET /whoami<br>X-Forwarded-For: адреса клієнта<br>X-Forwarded-Proto: https
    Note over W: ProxyHeadersMiddleware:<br>з'єднання від довіреної адреси?
    W->>A: scope: client, scheme=https
    A-->>W: JSON
    W-->>N: 200
    N-->>C: 200 (HTTPS)
    Note over M,W: головний процес стежить за воркерами<br>і перезапускає тих, що впали
    M->>W: SIGTERM при зупинці:<br>дочекатися запитів, lifespan shutdown
```

Три шари: **проксі** (TLS, перший рубіж, статика, ліміти), **менеджер процесів** (скільки воркерів, перезапуск, сигнали), **ASGI-воркер** (цикл подій, запити, `lifespan`). Кожен налаштовується окремо, і помилка в одному не видна з іншого.

Приклади — [`examples/docker_ci/`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/README.md): застосунок з `/whoami` (хто обробив запит і що він бачить), `/io` (очікування, як запит до бази) і `/cpu` (обчислення, як хешування пароля), [`scripts/load.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/scripts/load.py) (N одночасних запитів: час і скільки різних процесів відповіли), стек Compose з nginx і TLS.

## Менеджер процесів: uvicorn чи gunicorn { #process-manager }

Обидва варіанти роблять те саме, що наш наглядач: запускають головний процес і N воркерів, але ще й відкривають один сокет, який слухають усі воркери:

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --workers 2
gunicorn main:app -k uvicorn_worker.UvicornWorker -w 2 -b 0.0.0.0:8000
```

`-k uvicorn_worker.UvicornWorker` каже gunicorn: «сам будь лише наглядачем, а воркерами запускай uvicorn». gunicorn — сервер для WSGI (синхронного Python), тому ASGI-застосунок FastAPI він обслуговує лише через такий клас воркера.

Те, що показує `docker top` у двох контейнерах: один батьківський процес і двоє дітей.

```text
=== p10ps-g processes
PID       PPID      COMMAND
3863255   3863232   /usr/local/bin/python3.12 /usr/local/bin/gunicorn main:app -k uvicorn_worker.UvicornWorker -w 2 …
3863317   3863255   /usr/local/bin/python3.12 /usr/local/bin/gunicorn main:app -k uvicorn_worker.UvicornWorker -w 2 …
3863318   3863255   /usr/local/bin/python3.12 /usr/local/bin/gunicorn main:app -k uvicorn_worker.UvicornWorker -w 2 …
=== p10ps-u processes
PID       PPID      COMMAND
3863303   3863279   /usr/local/bin/python3.12 /usr/local/bin/uvicorn main:app --host 0.0.0.0 --port 8000 --workers 2
3863320   3863303   /usr/local/bin/python3.12 -B -c from multiprocessing.resource_tracker import main;main(6)
3863321   3863303   /usr/local/bin/python3.12 -B -c from multiprocessing.spawn import spawn_main; …
3863322   3863303   /usr/local/bin/python3.12 -B -c from multiprocessing.spawn import spawn_main; …
```

??? question "Подумай: ми вбиваємо `kill -9` по одному воркеру в кожному контейнері. Що побачимо в журналі?"
    Те саме, що в нашого наглядача: головний процес помічає смерть і запускає нового воркера. Справжні журнали:

    ```text
    === gunicorn після kill -9 одного воркера
    [1] [ERROR] Worker (pid:7) was sent SIGKILL! Perhaps out of memory?
    [33] [INFO] Booting worker with pid: 33
    [33] [INFO] app startup: pid=33 uid=10001
    === uvicorn після kill -9 одного воркера
    INFO:     Waiting for child process [8]
    INFO:     Child process [8] died
    INFO:     Started server process [36]
    INFO:     app startup: pid=36 uid=10001
    ```

    Це і є відповідь на перше повідомлення з історії: воркера перезапустив **головний процес**. Новий воркер виконав власний `lifespan startup` — у нього нові з'єднання й порожній кеш у пам'яті.

Обидва перезапустили воркер. Сучасний uvicorn сам стежить за дочірніми процесами, тож gunicorn для цього вже не обов'язковий. Відмінності лишились у деталях:

| | `uvicorn --workers N` | `gunicorn -k uvicorn_worker.UvicornWorker` |
|---|---|---|
| залежності | лише uvicorn | gunicorn + `uvicorn-worker` |
| перезапуск воркера, що впав | так | так |
| перезапуск після N запитів (проти витоків пам'яті) | `--limit-max-requests` (+ `-jitter`) | `--max-requests` (+ `--max-requests-jitter`) |
| завислий воркер | `--timeout-worker-healthcheck`: скільки чекати відповіді воркера на перевірку | `--timeout`: воркер, що мовчить довше, буде вбито |
| хуки, зміна кількості воркерів сигналами (`SIGTTIN`/`SIGTTOU`), `SIGHUP` | ні | так |
| кількість з `WEB_CONCURRENCY` | так | так |
| Windows | так | ні (лише Unix) |

Рядок про **завислого** воркера — те, чого бракувало нашому наглядачу. Обидва сервери періодично питають воркера «ти живий?» і вбивають того, хто мовчить. `poll()` бачив лише мертвих.

!!! warning "gunicorn 27 і користувач без домашньої папки"
    У журналі gunicorn 27 є `[ERROR] Control server error: [Errno 13] Permission denied: '/home/app'`.
    Нова версія створює керуючий сокет у `~/.gunicorn/`, а в користувача `app` з `--no-create-home` домашньої
    папки немає. Сервер при цьому працює. Прибрати помилку можна прапорцем `--no-control-socket` або шляхом
    `--control-socket /tmp/gunicorn.ctl`. У gunicorn 27 є й власний клас `-k asgi`; тут він не перевірявся.

Старий шлях `-k uvicorn.workers.UvicornWorker` оголошено застарілим. Клас воркера тепер у пакеті `uvicorn-worker`.

## Скільки воркерів { #workers }

Друге повідомлення з історії: «16 ядер — значить 33 воркери». Перевіримо, що дають воркери насправді.

Вимірювання: контейнер з `--cpus 4` (не більше 4 ядер процесорного часу), два види навантаження. `/io?seconds=0.5` — 200 одночасних запитів, кожен **чекає** 0,5 с (як запит до бази). `/cpu` — 32 одночасні запити, кожен **рахує** 0,45 с чистого Python (як хешування пароля). Один запит `/cpu`:

```text
$ python scripts/load.py "http://127.0.0.1:18210/cpu?rounds=1000000" 1
1 запитів: 0.45 с, коди {200: 1}, процесів 1
```

??? question "Подумай, перш ніж дивитися виміри: скільки займуть 200 запитів по 0,5 с очікування в одному воркері? А 32 запити по 0,45 с обчислень у чотирьох воркерах на 4 CPU?"
    - Очікування: один async-воркер обслуговує їх **паралельно** — поки один запит чекає, цикл подій бере інший. Тож близько 0,5 с плюс накладні, а не 200 × 0,5 = 100 с.
    - Обчислення: обчислення тримає GIL, тож один процес рахує їх **по черзі**: 32 × 0,45 ≈ 14 с. Чотири процеси на чотирьох ядрах в ідеалі — 14 / 4 ≈ 3,6 с.

    Ось що вийшло насправді:

```text
=== --cpus 4, --workers 1      36.46MiB
200 запитів: 0.77 с, коди {200: 200}, процесів 1
32 запитів: 14.06 с, коди {200: 32}, процесів 1
32 запитів: 14.74 с, коди {200: 32}, процесів 1
=== --cpus 4, --workers 4      165.4MiB
200 запитів: 0.78 с, коди {200: 200}, процесів 4
32 запитів: 11.55 с, коди {200: 32}, процесів 2
32 запитів: 7.50 с, коди {200: 32}, процесів 4
=== --cpus 4, --workers 8      303.8MiB
200 запитів: 0.84 с, коди {200: 200}, процесів 8
32 запитів: 6.76 с, коди {200: 32}, процесів 7
32 запитів: 8.00 с, коди {200: 32}, процесів 8
```

(Машина під час вимірювань була зайнята й іншими контейнерами, тож секунди між запусками скачуть. Висновки від цього не змінюються.)

- **Очікування не потребує процесів.** 200 запитів по 0,5 с один процес обробив за 0,77 с: поки запит чекає, цикл подій обслуговує інші. Чотири й вісім воркерів нічого не додали, лише пам'ять: 36 → 165 → 304 МіБ.
- **Обчислення потребує ядер, а не воркерів.** 4 воркери на 4 CPU в ідеалі дали б 3,6 с, а вийшло 7,5–11,5 с. З'єднання між процесами розподіляє ядро ОС, і розподіл нерівний: у першому запуску з чотирьох воркерів відповіли лише **два**, решта не отримала жодного запиту. 8 воркерів на 4 CPU — 7–8 с. Більше процесів, ніж ядер, лише додає пам'яті й перемикань. Чому розподіл нерівний, показано в [ASGI і WSGI: `--workers`](../04_async/asgi_vs_wsgi.md#workers).
- **Важкі обчислення в запиті — це проблема архітектури.** Їх виносять з циклу подій у пул процесів ([Чому сервер зависає](../04_async/blocking_code.md#cpu)) або в чергу задач з окремими воркерами ([фонові задачі](../06_middleware_cache_jobs/background_jobs.md#queue)).

Формула «2 × ядра + 1» — рекомендація gunicorn для **синхронних** воркерів, які простоюють під час очікування: поки один чекає базу, інший рахує. Async-воркер і так не простоює під час очікування, тому для нього формула не підходить.

??? question "Подумай: навіть якщо формулу застосувати, скільки ядер побачить Python у контейнері з `--cpus 4` на 16-ядерній машині?"
    Інтуїція каже «4». Вивід:

    ```text
    $ docker run --rm --cpus 4 part10-slim sh -c 'nproc; python -c "import os; print(os.cpu_count(), len(os.sched_getaffinity(0)))"; cat /sys/fs/cgroup/cpu.max'
    16
    16 16
    400000 100000                ← квота cgroup: 400 мс CPU на кожні 100 мс = 4 CPU
    $ docker run --rm --cpuset-cpus 0-3 part10-slim …
    4
    16 4
    max 100000
    ```

    `--cpus 4` (і `deploy.resources.limits.cpus` у Compose, і ліміти Kubernetes) обмежує **час**, а не набір ядер. `nproc` і `os.cpu_count()` бачать усі 16 ядер машини. Формула, порахована в контейнері, запустить 33 воркери на 4 CPU. Лише `--cpuset-cpus` (прив'язка до конкретних ядер) змінює те, що бачить `nproc`.

Кількість воркерів задають **явно** (`WEB_CONCURRENCY`), а не обчислюють.

**Практичне правило для контейнерів:** один воркер на контейнер, масштаб — кількістю контейнерів ([крок 10: один процес на контейнер](../tutorials/10_docker/health_shutdown.md#workers), [крок 11: кілька копій API](../tutorials/11_compose_deploy/deploy.md#replicas)). Тоді «шефом-кухарем» стає Docker чи оркестратор: він перезапускає контейнер, що впав, і бачить кожен процес окремо. Кілька воркерів в одному контейнері мають сенс, коли оркестратора немає, а ядер кілька. Пам'ятай: кожен воркер має власний пул з'єднань з базою, тож N воркерів × `pool_size` з'єднань.

## Зупинка з незавершеними запитами { #graceful }

Третє повідомлення: «після кожного оновлення кілька запитів обриваються». Оновлення — це `docker stop` старого контейнера. `docker stop` надсилає `SIGTERM` (ввічливе «завершись, будь ласка»), чекає 10 секунд і, якщо процес ще живий, надсилає `SIGKILL` (вбиває без попередження).

На `SIGTERM` uvicorn перестає приймати нові з'єднання і **чекає** вже прийняті запити, потім виконує `lifespan shutdown`. Те саме, що робив наш наглядач, але з HTTP.

??? question "Подумай: запит `/io?seconds=5` уже йде, і через секунду ми викликаємо `docker stop -t 10`. Що отримає клієнт? А якщо запит триває 30 секунд?"
    Запит на 5 с встигне: uvicorn його дочекається, клієнт отримає `200`. Запит на 30 с не встигне: через 10 с Docker надішле `SIGKILL`, і процес помре посеред запиту. Перевіримо — разом з третім варіантом, де uvicorn сам обмежує чекання:

```text
=== uvicorn (за замовчуванням)
запит /io?seconds=5: код 200 за 5.459625 с      curl exit=0
docker stop -t 10: 4.53 s   exit=0
INFO:     Shutting down
INFO:     Waiting for connections to close. (CTRL+C to force quit)
INFO:     172.17.0.1:47396 - "GET /io?seconds=5 HTTP/1.1" 200 OK
INFO:     app shutdown: connections closed

=== uvicorn --timeout-graceful-shutdown 1
запит /io?seconds=5: код 500 за 2.390630 с      curl exit=0
docker stop -t 10: 2.00 s   exit=0
ERROR:    Cancel 1 running task(s), timeout graceful shutdown exceeded
INFO:     172.17.0.1:35776 - "GET /io?seconds=5 HTTP/1.1" 500 Internal Server Error
asyncio.exceptions.CancelledError: Task cancelled, timeout graceful shutdown exceeded
INFO:     app shutdown: connections closed

=== запит довший за час очікування: /io?seconds=30, docker stop -t 10
запит /io?seconds=30: код 000 за 12.065135 с      curl exit=52 (Empty reply from server)
docker stop -t 10: 10.42 s   exit=137
INFO:     Shutting down
INFO:     Waiting for connections to close. (CTRL+C to force quit)
```

Подивись на останній рядок кожного журналу. У перших двох випадках є `app shutdown: connections closed` — `lifespan` виконався, з'єднання закрито. У третьому цього рядка **немає**: процес убито раніше, і код після `yield` у `lifespan` не виконався зовсім. Exit-код 137 = 128 + 9, тобто «убито сигналом 9».

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph T1["1. SIGTERM"]
        direction LR
        A1["нові з'єднання —<br>відмова"] --> A2["незавершені —<br>чекати"]
    end
    subgraph T2["2. запит встиг?"]
        direction LR
        B1{"до --timeout-<br>graceful-shutdown?"}
        B2{"до stop_grace_period<br>(10 с)?"}
    end
    subgraph T3["3. результат"]
        direction LR
        C1["200, lifespan,<br>exit 0"]
        C2["CancelledError → 500,<br>lifespan, exit 0"]
        C3["SIGKILL: обрив,<br>exit 137"]
    end
    T1 --> T2
    B1 -- "так" --> C1
    B1 -- "ні, тайм-аут uvicorn" --> C2
    B1 -- "тайм-аут не задано" --> B2
    B2 -- "так" --> C1
    B2 -- "ні" --> C3

    class A1,A2 step
    class B1,B2 decision
    class C1 success
    class C2 warning
    class C3 error
```

- **Два годинники.** `--timeout-graceful-shutdown` (uvicorn) і `stop_grace_period` (Docker, за замовчуванням 10 с). Тайм-аут uvicorn має бути **меншим** за Docker: тоді застосунок сам скасує запити, виконає `lifespan` і закриє з'єднання з базою. Інакше `SIGKILL` прийде посеред роботи, і `lifespan` не виконається зовсім.
- **Довгі запити — привід збільшити обидва**: `stop_grace_period: 30s` у Compose ([`compose.prod.yaml`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/compose/compose.prod.yaml)) і `--timeout-graceful-shutdown 25`. У gunicorn те саме робить `--graceful-timeout`.
- **Фонові задачі `BackgroundTasks` чекають так само** (`Waiting for background tasks to complete.`) і так само обриваються `SIGKILL`. Розбір — [фонові задачі: що буде при перезапуску](../06_middleware_cache_jobs/background_jobs.md#restart).
- **Сигнал має дійти до uvicorn.** Усе це працює, лише коли uvicorn — PID 1 у контейнері (exec-форма `CMD`). Якщо між Docker і uvicorn стоїть shell, `SIGTERM` до uvicorn не дійде, і кожна зупинка закінчиться `SIGKILL` ([PID 1 і сигнали](docker_image.md#signals)).

??? question "Подумай: `500` у другому випадку — це краще чи гірше за обірване з'єднання в третьому?"
    Краще, хоч і виглядає як помилка. Клієнт отримав **відповідь** і знає, що запит не вдався: його можна повторити. Сервер виконав `lifespan` і закрив з'єднання з базою та Redis. В третьому випадку клієнт отримав порожнечу (`Empty reply`), а база побачила обірване з'єднання посеред транзакції. А найкраще — щоб запити встигали: короткі запити і `stop_grace_period`, більший за найдовший запит.

!!! tip "Інтерактивна схема"
    [Запит у production: nginx → api → PostgreSQL / Redis, healthcheck і порядок запуску](../interactive/compose_request_flow.html){ target=_blank }

## За проксі: адреса клієнта і схема { #proxy-headers }

Четверте повідомлення: rate limit блокує всіх одночасно. Причина — у тому, як nginx передає запит застосунку.

nginx відкриває до застосунку **власне** з'єднання. Для uvicorn клієнтом стає nginx, а схемою — `http`, навіть якщо користувач прийшов по HTTPS. Справжні значення nginx передає заголовками `X-Forwarded-For` (адреса клієнта) і `X-Forwarded-Proto` (схема) — як адміністратор пише номер столу на замовленні.

### Спершу — простий Python: кому вірити { #forwarded-plain }

Напишемо функцію `client_ip()` трьома способами. Застосунок знає `peer` — адресу того, хто відкрив TCP-з'єднання, і заголовки запиту.

```python title="examples/docker_ci/server/forwarded_plain.py (фрагмент)"
def client_ip_peer(peer: str, headers: dict[str, str]) -> str:
    return peer                                                    # заголовків не дивимось


def client_ip_trust_all(peer: str, headers: dict[str, str]) -> str:
    return headers.get("x-forwarded-for", peer)                    # віримо будь-кому


def client_ip_trusted(peer: str, headers: dict[str, str], trusted: set[str]) -> str:
    if peer in trusted and "x-forwarded-for" in headers:           # заголовок — лише від проксі
        return headers["x-forwarded-for"].split(",")[-1].strip()
    return peer
```

```text
$ python server/forwarded_plain.py
--- Олена через nginx: peer=10.231.7.10, X-Forwarded-For=93.184.216.34
   лише peer          → 10.231.7.10
   вірити всім        → 93.184.216.34
   вірити лише nginx  → 93.184.216.34
--- Тарас через nginx: peer=10.231.7.10, X-Forwarded-For=198.51.100.7
   лише peer          → 10.231.7.10
   вірити всім        → 198.51.100.7
   вірити лише nginx  → 198.51.100.7
--- зловмисник напряму, з підробкою: peer=203.0.113.66, X-Forwarded-For=6.6.6.6
   лише peer          → 203.0.113.66
   вірити всім        → 6.6.6.6
   вірити лише nginx  → 203.0.113.66
```

??? question "Подумай: яка з трьох версій працює в News Hub з історії, і яка правильна?"
    У історії працювала перша: «лише peer». Олена й Тарас для застосунку — один клієнт `10.231.7.10` (nginx), тож ліміт «5 спроб на хвилину» рахується на всіх разом. Друга версія розв'язує це, але відкриває дірку: зловмисник пише `X-Forwarded-For: 6.6.6.6` сам і щоразу виглядає новим клієнтом — ліміт обійдено. Правильна третя: **заголовку вірять лише тоді, коли з'єднання прийшло від відомого проксі**.

Саме третю версію вбудовано в uvicorn. Він підставляє заголовки в `request.client` і `request.url.scheme` (`--proxy-headers` увімкнено за замовчуванням), але **лише** для з'єднань з адрес у `--forwarded-allow-ips` / `FORWARDED_ALLOW_IPS` (за замовчуванням `127.0.0.1,::1`).

### Те саме в стеку Compose { #proxy-compose }

[`compose.yaml`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/compose/compose.yaml): nginx з фіксованою адресою `10.231.7.10` знімає TLS і проксує до `api`. `/whoami` показує, що бачить застосунок:

```text
--- FORWARDED_ALLOW_IPS не задано (127.0.0.1)
$ curl -sk https://localhost:18112/whoami
{"pid":1,"uid":10001,"client":"10.231.7.10","scheme":"http","url_for":"http://localhost:18112/whoami","root_path":""}

--- FORWARDED_ALLOW_IPS=10.231.7.10
$ curl -sk https://localhost:18112/whoami
{"pid":1,"uid":10001,"client":"10.231.7.1","scheme":"https","url_for":"https://localhost:18112/whoami","root_path":""}

--- напряму в api (порт з override), з підробленими заголовками
$ curl -s localhost:18111/whoami -H 'X-Forwarded-For: 6.6.6.6' -H 'X-Forwarded-Proto: https'
{"pid":1,"uid":10001,"client":"192.168.144.1","scheme":"http","url_for":"http://localhost:18111/whoami","root_path":""}
```

- **Без довіри до проксі клієнт — nginx, а `url_for` дає `http://`**, хоча сторінку відкрито по HTTPS. Посилання в JSON, редиректи `RedirectResponse(request.url_for(...))`, `Location` після `201`, адреса callback для OAuth — усе це веде на `http://`. Браузер блокує змішаний вміст, а OAuth-провайдер відхиляє адресу.
- **Підроблені заголовки від недовіреної адреси ігноруються**: `6.6.6.6` не став клієнтом. Це третя версія нашої функції.
- **`10.231.7.1`, а не адреса твого комп'ютера.** У Docker Desktop опубліковані порти проходять через проксі Docker, і з мережі контейнерів клієнтом виглядає шлюз мережі. На Linux-сервері це зазвичай справжня адреса клієнта.
- **`FORWARDED_ALLOW_IPS='*'`** — довіряти всім, тобто друга версія нашої функції. Безпечно лише тоді, коли до застосунку фізично ніхто, крім проксі, не може під'єднатися. Як підробка `X-Forwarded-For` обходить rate limit, показано на [кроці 11](../tutorials/11_compose_deploy/nginx_real_ip.md#trust-all) і в [rate limiting](../06_middleware_cache_jobs/rate_limiting.md#client-key).

??? question "Подумай: nginx у `nginx.conf` пише `X-Forwarded-For $remote_addr`. Чому не `$proxy_add_x_forwarded_for`, який дописує адресу до наявного заголовка?"
    `$proxy_add_x_forwarded_for` **дописує**: якщо клієнт сам надіслав `X-Forwarded-For: 6.6.6.6`, до застосунку дійде `6.6.6.6, 93.184.216.34`. Застосунку тоді треба знати, скільки проксі стоїть попереду, щоб узяти правильний елемент. `$remote_addr` **перезаписує**: що б не написав клієнт, застосунок отримає адресу, з якої nginx бачив з'єднання. Коли nginx — перший і єдиний проксі, перезапис простіший і безпечніший.

### Префікс шляху: `root_path` { #root-path }

Буває, що nginx публікує API не з кореня, а під `/api/`: `location /api/ { proxy_pass http://app/; }` зрізає `/api` (коса риска в кінці `proxy_pass`). Застосунок про префікс не знає, і його посилання гублять `/api`.

??? question "Подумай: користувач відкрив `https://localhost:18112/api/docs`. Звідки Swagger UI спробує завантажити схему?"
    З `/openapi.json` — від кореня сайту, без `/api`. Застосунок думає, що живе в корені. Перевіримо, а потім скажемо йому про префікс через `--root-path /api` (у прикладі — змінна `UVICORN_ROOT_PATH`; uvicorn читає будь-який параметр зі змінної `UVICORN_…`).

```text
--- ROOT_PATH порожній
$ curl -sk https://localhost:18112/api/whoami
{… "url_for":"https://localhost:18112/whoami","root_path":""}        ← без /api
$ curl -sk https://localhost:18112/api/docs | grep -o "url: '[^']*'"
url: '/openapi.json'
--- ROOT_PATH=/api
{… "url_for":"https://localhost:18112/api/whoami","root_path":"/api"}
url: '/api/openapi.json'
/api/openapi.json → 200
```

Без `root_path` Swagger UI на `/api/docs` просить `/openapi.json` з кореня. У прикладі це випадково працює, бо `location /` теж веде на API. Якби nginx публікував лише `/api/`, документація була б порожньою.

## TLS { #tls }

TLS (те, що робить з HTTP — HTTPS) знімають на проксі. Застосунок отримує звичайний HTTP усередині приватної мережі, а сертифікати, протоколи й оновлення живуть в одному місці. Як адміністратор зали, який один раз перевіряє гостей біля дверей, а кухня вже не перевіряє:

```nginx title="examples/docker_ci/compose/nginx.conf (фрагмент)"
server {
    listen 80;
    return 301 https://$host$request_uri;      # http → https
}

server {
    listen 443 ssl;
    ssl_certificate     /etc/nginx/certs/cert.pem;
    ssl_certificate_key /etc/nginx/certs/key.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;
    location / {
        proxy_pass http://app;
        proxy_set_header Host              $http_host;
        proxy_set_header X-Forwarded-For   $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

```text
$ curl -s -o /dev/null -w '%{http_code}' http://localhost:18112/
400                              ← звичайний HTTP на порт HTTPS
```

- Сертифікат у прикладі самопідписаний ([`make_cert.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/compose/make_cert.sh)), тому `curl -k`. На сервері його отримують від Let's Encrypt через certbot або Caddy, який отримує й оновлює сертифікати сам ([крок 11: HTTPS](../tutorials/11_compose_deploy/deploy.md#https)).
- Сертифікат Let's Encrypt діє 90 днів. Оновлення має бути автоматичним, а nginx після нього потрібно перезавантажити: `nginx -s reload`.
- **HSTS** (`add_header Strict-Transport-Security "max-age=31536000" always;`) каже браузеру ходити лише по HTTPS навіть за посиланням `http://`. Вмикай його, коли HTTPS уже працює стабільно: скасувати збережене браузером правило швидко не вийде.
- Ключ сертифіката — секрет: права `600`, у git не потрапляє (`certs/` у `.gitignore` прикладу).

## Журнали { #logs }

Остання проблема з історії — диск, який заповнився за місяць.

??? question "Подумай: застосунок пише журнал у stdout, як і належить у контейнері. Куди ці рядки потрапляють і хто їх видаляє?"
    Docker зберігає stdout і stderr контейнера у файл на диску сервера — драйвером `json-file`. І **ніхто їх не видаляє**: за замовчуванням файл не має обмеження розміру. Перевірка контейнера без налаштувань:

    ```text
    $ docker inspect p10logdef -f 'log={{.HostConfig.LogConfig.Type}} {{.HostConfig.LogConfig.Config}}'
    log=json-file map[]                              ← жодних max-size, max-file
    ```

    Access log кожного запиту за місяці роботи заповнить диск сервера, і тоді впаде все, включно з базою.

Обмеження задають у Compose або для всього Docker у `/etc/docker/daemon.json`:

```yaml title="examples/docker_ci/compose/compose.prod.yaml (фрагмент)"
x-logging: &logging
  driver: json-file
  options:
    max-size: "10m"
    max-file: "3"
```

Той самий контейнер `api`, запущений з `compose.prod.yaml`:

```text
$ docker compose -f compose.yaml -f compose.prod.yaml up -d --wait
$ docker inspect part10-compose-api-1 -f 'log={{.HostConfig.LogConfig.Type}} {{.HostConfig.LogConfig.Config}} restart={{.HostConfig.RestartPolicy.Name}} stop_timeout={{.Config.StopTimeout}}'
log=json-file map[max-file:3 max-size:10m] restart=unless-stopped stop_timeout=30
```

Тепер журнал займає не більше 3 × 10 МБ на контейнер, контейнер перезапускається після падіння, а `docker stop` чекає 30 с замість 10.

- `PYTHONUNBUFFERED=1` в образі — щоб рядки з'являлися в `docker logs` одразу, а не пачками.
- Читання: `docker compose logs -f --since 10m api`, `docker compose logs --tail 100 nginx`.
- Access log пишуть **в одному місці**: або nginx, або uvicorn (`--no-access-log`). Інакше кожен запит потрапляє в журнал двічі. Адресу клієнта правильно бачить лише той, хто стоїть першим.
- Коли серверів кілька, журнали збирають централізовано (Loki, ELK, хмарний сервіс) і пишуть у JSON, щоб їх можна було шукати за полями.

## Оновлення без простою { #zero-downtime }

`docker compose up -d` з новим образом зупиняє старий контейнер і запускає новий. Поки новий стає healthy, nginx відповідає `502`: на кроці 11 це ~7 секунд ([оновлення і простій](../tutorials/11_compose_deploy/deploy.md#update)).

??? question "Подумай: як ресторан може змінити меню, не зачиняючись навіть на хвилину?"
    Міняти кухарів **по одному**: поки один переодягається, інший готує. Або відкрити поруч другу кухню з новим меню, перевірити її і лише тоді направляти замовлення туди. Обидва способи мають у сервера свої назви:

| Спосіб | Як | Ціна |
|---|---|---|
| дві копії й перезапуск по черзі | `--scale api=2`, оновлювати по одній; nginx `proxy_next_upstream error timeout` перекидає запит на живу копію | весь спільний стан — у Redis чи базі; міграції сумісні зі старою версією |
| blue-green | новий стек поруч, перевірка, перемикання upstream nginx, `nginx -s reload` | удвічі більше ресурсів на час оновлення |
| оркестратор | Kubernetes, Swarm, PaaS роблять rolling update самі, за readiness-перевіркою | складніша інфраструктура |

Будь-який спосіб вимагає **зворотно сумісних міграцій**. Під час оновлення стара й нова версії працюють з тією самою схемою одночасно. Колонку спочатку додають, і лише в наступному випуску прибирають стару.

## У News Hub { #news-hub }

| Що | News Hub | Код |
|---|---|---|
| менеджер процесів | uvicorn, один процес; більше — `WEB_CONCURRENCY` | [`Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/Dockerfile) |
| масштаб | `docker compose up -d --scale api=2`; ліміти й кеш у Redis | [крок 11: кілька копій](../tutorials/11_compose_deploy/deploy.md#replicas) |
| проксі | nginx перезаписує `X-Forwarded-For $remote_addr`; `FORWARDED_ALLOW_IPS: ${NGINX_IP:-172.28.0.10}` | [`nginx.conf`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/nginx/nginx.conf), [крок 11: nginx](../tutorials/11_compose_deploy/nginx_real_ip.md) |
| TLS | у `nginx.conf` немає; certbot або Caddy на сервері | [крок 11: HTTPS](../tutorials/11_compose_deploy/deploy.md#https) |
| тайм-аут проксі | `proxy_read_timeout 65s`: webhook Telegram чекає відповідь до 60 с | `nginx.conf` |
| зупинка | exec-форма `CMD`; `lifespan` закриває Redis, HTTP-клієнт LLM, бота і пул з'єднань з базою (`engine.dispose()`) | [крок 10: здоров'я і зупинка](../tutorials/10_docker/health_shutdown.md#stop) |
| журнали | stdout контейнерів; `logging:` у compose немає | — |
| версія nginx | `server_tokens off;`: у заголовку `Server` і на сторінках помилок лише `nginx`, без версії; smoke перевіряє `Server: nginx` | [`nginx.conf`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/nginx/nginx.conf) |
| `/docs` на сервері | `DOCS_ENABLED: ${DOCS_ENABLED:-false}` у Compose: `/docs`, `/redoc`, `/openapi.json` → 404 (smoke перевіряє); локально без змінної — увімкнено | `api.py` (`docs_enabled()`), [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/docker-compose.yml) |
| заголовки безпеки | ставить застосунок (`SecurityHeadersMiddleware`), nginx їх не дублює; HSTS — лише в майбутньому блоці `listen 443 ssl` | `middleware.py`, коментар у `nginx.conf` |
| оновлення | `git pull && docker compose up -d --build --wait`, ~7 с `502` | [крок 11: оновлення](../tutorials/11_compose_deploy/deploy.md#update) |

Чому для зупинки важливий саме `lifespan`. Клієнт Redis, HTTP-клієнт LLM і бот News Hub створюються в `lifespan` і лежать в `app.state`, бо ними користуються не лише ендпоінти, а й middleware (rate limit), фонові задачі й слухач Redis для WebSocket. Залежність з `Depends` до них не дістанеться: вона живе лише в межах ендпоінта. Тож закрити їх може тільки код після `yield` у `lifespan` — а він виконується лише при коректній зупинці, без `SIGKILL`. Про `Depends(..., scope="lifespan")` і `app.state` — [крок 1](../tutorials/01_fastapi_basics/depends_and_lifespan.md).

Зверни увагу: `proxy_read_timeout` у nginx — 65 с, а `stop_grace_period` у Compose не задано, тобто 10 с. Запит, що триває довше за 10 секунд, при оновленні `api` буде обірвано. Для сервера варто додати `stop_grace_period` і обмеження журналів, як у `compose.prod.yaml` прикладу.

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `--workers $(nproc)` або «2 × ядра + 1» у контейнері | `nproc` бачить ядра машини, а не квоту `--cpus`: десятки воркерів на 2 CPU | явне `WEB_CONCURRENCY`; у контейнері — 1 |
| багато воркерів для I/O-навантаження | пам'ять × N, швидкості не додалося | один async-воркер; масштаб — контейнерами |
| обчислення в `def`-ендпоінті «бо воркерів багато» | розподіл нерівний, черги на одному воркері | пул процесів або черга задач |
| `-k uvicorn.workers.UvicornWorker` | застарілий шлях | `pip install uvicorn-worker`, `-k uvicorn_worker.UvicornWorker` |
| `FORWARDED_ALLOW_IPS` не задано за nginx | `client` — адреса nginx, `url_for` — `http://` | адреса чи підмережа проксі |
| `FORWARDED_ALLOW_IPS='*'`, API доступний напряму | підробка адреси, обхід лімітів | лише адреса проксі; API без `ports` |
| API під `/api/` без `root_path` | посилання й `/docs` без префікса | `--root-path /api` |
| тайм-аут uvicorn ≥ `stop_grace_period` | `SIGKILL` посеред запитів, `lifespan` не виконано | тайм-аут uvicorn менший за Docker |
| `json-file` без `max-size` | диск сервера заповнено журналами | `logging.options.max-size`, `max-file` |

## Налагодження { #debugging }

| Симптом | Причина й перевірка |
|---|---|
| `502 Bad Gateway` | API не запущено чи не готове: `docker compose ps`, `logs api`; nginx запам'ятав стару адресу після перестворення — `nginx -s reload` |
| `504 Gateway Timeout` | запит довший за `proxy_read_timeout` (60 с за замовчуванням) |
| усі клієнти з однієї адреси | довіра до проксі: подивись `request.client` через `/whoami`-подібний ендпоінт, перевір `FORWARDED_ALLOW_IPS` |
| редирект на `http://` за HTTPS | немає `X-Forwarded-Proto` у nginx або довіри в uvicorn |
| `exit 137` при оновленні | запити довші за `stop_grace_period`; `docker inspect -f '{{.Config.StopTimeout}}'` |
| у журналі немає рядків `lifespan shutdown` | процес убито `SIGKILL`: сигнал не дійшов до uvicorn (shell-форма `CMD`) або не вистачило часу |
| `Worker … was sent SIGKILL! Perhaps out of memory?` | `docker inspect -f '{{.State.OOMKilled}}'`, `docker stats`: воркерів забагато для ліміту пам'яті |
| воркери навантажені нерівно | так розподіляє ядро ОС; дивись PID у журналі чи відповіді |

## Безпека { #security }

- **Застосунок — лише за проксі.** У `api` немає `ports` на сервері, і `FORWARDED_ALLOW_IPS` містить лише адресу проксі.
- **Проксі перезаписує, а не дописує** `X-Forwarded-For` (`$remote_addr`, а не `$proxy_add_x_forwarded_for`), якщо перед ним немає ще одного довіреного проксі.
- **TLS 1.2+**, редирект з 80 на 443, HSTS після стабілізації. Ключ сертифіката — `600`, поза git.
- **`client_max_body_size`** у nginx: обмеження тіла запиту зупиняє великі запити ще до Python.
- **Не віддавай версії**: `server_tokens off;` у nginx (у News Hub є); `--no-server-header` в uvicorn, якщо заголовок `server: uvicorn` не потрібен.
- **Документація API на публічному сервері — карта всіх ендпоінтів для будь-кого.** Якщо вона не потрібна користувачам, її вимикають (`docs_url=None`, `openapi_url=None`), як `DOCS_ENABLED=false` у News Hub.
- **Журнали можуть містити секрети**: токени в URL, тіла запитів. Не пиши тіл в access log; секрети не передають у шляху.

## Питання { #questions }

1. Що робить головний процес у `plain_supervisor.py`, і чого йому бракує порівняно з uvicorn?
2. Що зробили gunicorn і uvicorn, коли воркер отримав `kill -9`? Навіщо тоді gunicorn?
3. Чому 8 воркерів не прискорили 200 запитів до `/io`?
4. Чому 4 воркери на 4 CPU дали 7,5–11,5 с, а не 3,6 с?
5. Що покаже `nproc` у контейнері з `--cpus 4` на 16-ядерній машині?
6. Що станеться із запитом на 5 с при `docker stop`, а що із запитом на 30 с?
7. Навіщо тайм-аут uvicorn робити меншим за `stop_grace_period`?
8. Яка з трьох версій `client_ip()` небезпечна і чому?
9. Чому без `FORWARDED_ALLOW_IPS` `url_for` повертає `http://` за HTTPS-проксі?
10. Що дає `root_path`, коли nginx публікує API під `/api/`?
11. Що станеться з диском сервера через рік роботи з драйвером `json-file` за замовчуванням?

??? success "Відповіді"

    1. Запускає воркерів, через `poll()` помічає мертвих і запускає нових, при зупинці надсилає `SIGTERM` і чекає. Бракує спільного сокета, виявлення завислих воркерів, чекання на запити, перезапуску проти витоків пам'яті.
    2. Обидва перезапустили воркер. gunicorn дає більше керування: `--max-requests`, `--timeout` для зависань, хуки, зміну кількості воркерів сигналами.
    3. Запити чекають (`await asyncio.sleep`), а не рахують; один цикл подій обслуговує їх паралельно. Додаткові процеси лише займають пам'ять.
    4. З'єднання між воркерами розподіляє ядро ОС, нерівномірно (в одному запуску відповіли лише два з чотирьох); воркер, що отримав більше, обробляє їх по черзі, бо обчислення тримають GIL.
    5. 16: `--cpus` обмежує час CPU через квоту cgroup, а не кількість видимих ядер.
    6. Запит на 5 с завершиться з `200`, далі `lifespan` і exit 0. Запит на 30 с обірве `SIGKILL` через 10 с: клієнт отримає порожню відповідь, `lifespan` не виконається, exit 137.
    7. Тоді застосунок сам скасує завислі запити й виконає `lifespan` (закриє з'єднання), а не буде вбитий посеред роботи.
    8. «Вірити всім»: будь-хто пише `X-Forwarded-For` сам і видає себе за іншу адресу — обходить ліміти й блокування.
    9. uvicorn приймає `X-Forwarded-Proto` лише від довірених адрес (за замовчуванням `127.0.0.1`); з'єднання від nginx — звичайний HTTP.
    10. Застосунок знає свій префікс: `url_for` і адреса `openapi.json` у `/docs` містять `/api`.
    11. Журнали ростуть без обмеження й можуть заповнити диск; потрібні `max-size` і `max-file`.

## Що далі { #next }

[Що таке CI/CD: GitHub Actions для Python з прикладами](ci_cd.md) — сервер готовий приймати образ; тепер як перевіряти кожну зміну автоматично і публікувати образ, який можна деплоїти.

## Довідка { #reference }

- **Менеджер процесів**: `uvicorn --workers N` або `gunicorn -k uvicorn_worker.UvicornWorker -w N`; у контейнері — 1 воркер, масштаб контейнерами.
- **Воркери**: очікування — один async-процес; обчислення — ядра, а не воркери; `nproc` у контейнері бреше, `WEB_CONCURRENCY` явно.
- **Зупинка**: `SIGTERM` → чекати запити → `lifespan shutdown`; `--timeout-graceful-shutdown` < `stop_grace_period`; exit 137 = `SIGKILL`.
- **Проксі**: `FORWARDED_ALLOW_IPS` = адреса nginx; nginx `X-Forwarded-For $remote_addr`, `X-Forwarded-Proto $scheme`; під префіксом — `--root-path`.
- **TLS** на проксі; Let's Encrypt 90 днів, автооновлення; HSTS після стабілізації.
- **Журнали**: `json-file` з `max-size`, `max-file`; access log в одному місці.

**Джерела:** Uvicorn — [Settings](https://uvicorn.dev/settings/) (`--workers`, `--proxy-headers`, `--forwarded-allow-ips`, `--root-path`, `--timeout-graceful-shutdown`), [Deployment](https://uvicorn.dev/deployment/); [uvicorn-worker](https://github.com/Kludex/uvicorn-worker); Gunicorn — [Settings](https://gunicorn.org/reference/settings/), [Design](https://gunicorn.org/design/) (розділ «How Many Workers?»); FastAPI — [Behind a Proxy](https://fastapi.tiangolo.com/advanced/behind-a-proxy/), [Server Workers](https://fastapi.tiangolo.com/deployment/server-workers/); nginx — [ngx_http_proxy_module](https://nginx.org/en/docs/http/ngx_http_proxy_module.html), [Configuring HTTPS servers](https://nginx.org/en/docs/http/configuring_https_servers.html); Docker — [JSON File logging driver](https://docs.docker.com/engine/logging/drivers/json-file/), [Resource constraints: CPU](https://docs.docker.com/engine/containers/resource_constraints/#cpu); [MDN — Strict-Transport-Security](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Strict-Transport-Security); [Let's Encrypt — FAQ](https://letsencrypt.org/docs/faq/).
