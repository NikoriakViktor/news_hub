---
title: "Docker кеш: чому pip install щоразу заново"
description: "Чому Docker щоразу перевстановлює залежності й як це виправити: шари, порядок COPY requirements.txt і COPY . ., час збірки до та після, коли треба no-cache."
---

# Docker кеш: чому pip install щоразу заново

**Коротко.** Docker бере шар з кешу, лише якщо не змінився ні він, ні шари під ним. Тому спершу копіюй `requirements.txt` і виконуй `pip install`, а код копіюй після цього. Тоді після зміни коду бібліотеки не встановлюються заново: у цьому проєкті збірка триває 1,3 секунди замість 35.

> Крок 10 · розділ 2 з 4. Код: [`Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/Dockerfile).
> Теорія: [Частина X. Docker, Compose і CI/CD](../../10_docker_and_ci/README.md).

> **Що ти винесеш з цього розділу.** Чому перезбирання образу після зміни одного файлу може тривати секунду, а може — пів хвилини, і як порядок трьох рядків у `Dockerfile` вирішує, що з цього буде.

## Задача { #task }

Змінили один рядок в одному `.py` і перезбираємо образ. Це має тривати секунди, а не стільки, скільки `pip install` усіх залежностей (у вимірах цього кроку — 24–32 секунди лише на `pip install`, а з мережею повільнішою — і хвилини).

## Спершу — без Docker { #plain-python }

Ти вже робиш кешування вручну, просто не називаєш його так. Пригадай свій день з News Hub:

```bash
python -m venv .venv                 # раз на проєкт
pip install -r requirements.txt      # раз, і ще раз — коли змінився requirements.txt
fastapi dev news_hub/api.py          # після кожної зміни коду — лише це
```

Ніхто не перестворює `.venv` і не ставить заново всі бібліотеки через те, що змінив рядок у `models.py`. Ти інтуїтивно знаєш: **бібліотеки залежать лише від `requirements.txt`**, а не від твого коду.

Але цю логіку тримаєш у голові ти. Якщо колега змінить `requirements.txt` і забуде сказати, твій `.venv` мовчки застаріє, і помилку ти побачиш лише як `ModuleNotFoundError`.

??? question "Подумай: як би ти автоматизував правило «перевстановлюй бібліотеки, лише коли змінився `requirements.txt`» звичайним скриптом?"
    Запам'ятовувати хеш файлу: порахувати `sha256` від `requirements.txt`, зберегти поруч з `.venv`, а перед запуском порівнювати. Хеш той самий — пропустити `pip install`, інший — встановити заново й записати новий хеш.

    Docker робить саме це для **кожної** інструкції `Dockerfile`: обчислює «відбиток» інструкції та її вхідних файлів і, якщо такий уже бачив, бере готовий результат. Різниця одна: він не знає, що ти мав на увазі, — лише що написано в `Dockerfile` і в якому порядку.

## Ідея: тісто, начинка й прикраса { #idea }

Кондитер пече торт у три шари: корж, крем, прикраса з ягід. Корж пектися довго, прикраса — хвилину. Замовник каже: «Замініть полуницю на малину». Кондитер міняє лише верхній шар — корж і крем лишаються.

А якщо полуницю запекли **в** корж? Тоді заміна ягід означає пекти все заново.

| Торт | `Dockerfile` |
|---|---|
| корж (довго, рідко змінюється) | `FROM python:3.12-slim` + `pip install` залежностей |
| прикраса (швидко, змінюється щодня) | `COPY . .` — твій код |
| ягоди запечені в корж | `COPY . .` **перед** `pip install` |

Шар можна взяти готовим, лише якщо не змінилось ні він сам, ні **жоден шар під ним**.

## Як Docker використовує кеш { #how }

Docker виконує `Dockerfile` згори донизу. Для кожної інструкції він перевіряє, чи є в кеші шар, зібраний з **тих самих вхідних даних** (та сама інструкція, ті самі файли для `COPY`) поверх **того самого** попереднього шару. Є — бере готовий (`CACHED`). Немає — виконує інструкцію, і кеш для **всіх наступних** інструкцій уже не використовується.

| Інструкція | Від чого залежить її кеш |
|---|---|
| `FROM python:3.12-slim` | який саме образ під цим тегом лежить локально |
| `ENV …`, `WORKDIR /app`, `USER app` | текст інструкції |
| `COPY requirements.txt .` | вміст `requirements.txt` |
| `RUN pip install …` | текст команди й попередній шар; **не** те, що зараз лежить на PyPI |
| `COPY . .` | вміст усіх файлів контексту, тобто все, що не відсіяв `.dockerignore` |

Тому порядок: від того, що змінюється рідко (базовий образ, залежності), до того, що змінюється щодня (код).

## Зміна: залежності — до коду { #change }

```dockerfile title="Dockerfile (фрагмент)"
WORKDIR /app

# 1. Залежності — окремий шар: він перезбирається, лише коли змінився requirements.txt.
#    Тут лише залежності роботи; pytest, mypy, fakeredis — requirements-dev.txt, в образ не йдуть.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2. Користувач без root …
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir /data && chown app /data

# 3. Код — останнім: змінюється найчастіше. Власник — root, тож app не може переписати код.
#    Що НЕ копіюється (.env, .venv, tests, …) — .dockerignore.
COPY . .
```

`--no-cache-dir` — щоб pip не зберігав завантажені пакети у своєму кеші всередині шару: в образі вони вже не потрібні, а місце займають.

Стартовий `Dockerfile` уже мав цей порядок — його лишаємо. Нове в кроці 10 — `.dockerignore`: кеші `**/__pycache__`, `.pytest_cache`, `.mypy_cache` змінюються після кожного запуску тестів, і без `.dockerignore` вони інвалідували б шар `COPY . .` навіть тоді, коли код не змінився. А `Dockerfile`, `.dockerignore`, `docker-compose*.yml` в `.dockerignore` — щоб правка самого `Dockerfile` не зачіпала шар коду.

## Результат: перезбирання після зміни одного файлу { #result }

Змінили один `.py` (дописали коментар у `news_hub/models.py`) і перезібрали:

```text
$ echo "# x" >> news_hub/models.py
$ time docker build --progress=plain -t news_hub:10 .
#6 [4/6] RUN pip install --no-cache-dir -r requirements.txt
#6 CACHED
#7 [2/6] WORKDIR /app
#7 CACHED
#8 [3/6] COPY requirements.txt .
#8 CACHED
#9 [5/6] RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app     && mkdir /data && chown app /data
#9 CACHED
#10 [6/6] COPY . .
#10 DONE 0.1s
real    0m1.278s
```

BuildKit друкує кроки не по порядку (`[4/6]` раніше за `[2/6]`): коли шар береться з кешу, чекати попереднього не треба. Важливо одне: усе до `COPY . .` — `CACHED`.

??? question "Подумай: `RUN pip install` — `CACHED`, хоча Docker не перевіряв, чи вийшла на PyPI нова версія FastAPI. Це помилка чи так задумано?"
    Так задумано. Кеш `RUN` залежить лише від **тексту команди** й попереднього шару, а не від того, що зараз у мережі. Інакше Docker мав би щоразу ходити на PyPI, і кешування втратило б сенс.

    Ціна цього — образ може містити не найновіші версії, навіть якщо `requirements.txt` каже `>=`. Як отримати свіжі — нижче, у розділі [Коли кеш залежностей має злетіти](#when-rebuild).

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph A1 ["правильний порядок: крок 1"]
        direction LR
        A1a["FROM python:3.12-slim"] --> A1b["образ той самий"] --> A1c["CACHED"]
    end
    subgraph A2 ["крок 2"]
        direction LR
        A2a["COPY requirements.txt"] --> A2b["файл не змінився"] --> A2c["CACHED"]
    end
    subgraph A3 ["крок 3"]
        direction LR
        A3a["RUN pip install"] --> A3b["попередній шар з кешу,<br>інструкція та сама"] --> A3c["CACHED"]
    end
    subgraph A4 ["крок 4"]
        direction LR
        A4a["RUN useradd"] --> A4b["попередній шар з кешу"] --> A4c["CACHED"]
    end
    subgraph A5 ["крок 5"]
        direction LR
        A5a["COPY . ."] --> A5b["змінився один .py"] --> A5c["виконати: 0.1 с"]
    end
    R1["перезбирання: 1.3 с"]
    A1 --> A2 --> A3 --> A4 --> A5 --> R1

    class A1a,A2a,A3a,A4a,A5a step
    class A1b,A2b,A3b,A4b,A5b decision
    class A1c,A2c,A3c,A4c success
    class A5c warning
    class R1 success
```

## А якщо навпаки { #wrong-order }

Той самий проєкт, але `COPY . .` **перед** `pip install`:

```dockerfile title="Dockerfile з неправильним порядком"
FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir -r requirements.txt
CMD ["uvicorn", "news_hub.api:app", "--host", "0.0.0.0", "--port", "8000"]
```

```text
$ echo "# y" >> news_hub/models.py
$ time docker build --progress=plain -t news_hub:wrong .
#6 [2/4] WORKDIR /app
#6 CACHED
#7 [3/4] COPY . .
#7 DONE 0.4s
#8 [4/4] RUN pip install --no-cache-dir -r requirements.txt
#8 DONE 24.3s
real    0m34.767s
```

Ще один вимір на тому ж порядку (у Dockerfile з [Знайди помилку](checkpoint.md#find-bug)) — 34.1 с. А на повільнішій мережі ті самі кроки займали в нас і понад дві хвилини: `pip install` щоразу заново качає всі пакети. З правильним порядком мережа не потрібна взагалі.

??? question "Подумай: у неправильному порядку `COPY . .` теж виконався швидко — 0.4 с. Чому ж перезбирання тривало 35 секунд?"
    Бо після `COPY . .` шар новий, а `RUN pip install` стоїть **над** ним. Кеш `pip install` прив'язаний до попереднього шару: попередній змінився — кешований результат уже не підходить, хоча `requirements.txt` той самий. Повільна не сама зміна, а все, що лежить вище за неї.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph B1 ["неправильний порядок: крок 1"]
        direction LR
        B1a["FROM python:3.12-slim"] --> B1b["CACHED"]
    end
    subgraph B2 ["крок 2"]
        direction LR
        B2a["COPY . ."] --> B2b["змінився один .py"] --> B2c["виконати"]
    end
    subgraph B3 ["крок 3"]
        direction LR
        B3a["RUN pip install"] --> B3b["попередній шар новий —<br>кеш уже не діє"] --> B3c["знову качати й ставити<br>усі залежності"]
    end
    R2["перезбирання: 35 с"]
    B1 --> B2 --> B3 --> R2

    class B1a,B2a,B3a step
    class B2b,B3b decision
    class B1b success
    class B2c warning
    class B3c,R2 error
```

| Порядок | Перезбирання після зміни одного `.py` |
|---|---|
| `COPY requirements.txt` → `pip install` → `COPY . .` (крок 10) | 1.3 с |
| `COPY . .` → `pip install` | 34.8 с (і 34.1 с в іншому вимірі; на повільній мережі — хвилини) |

## Коли кеш залежностей **має** злетіти { #when-rebuild }

- **Змінився `requirements.txt`.** `COPY requirements.txt .` отримує новий вміст → `pip install` і все після нього виконуються заново. Так і треба.
- **Треба свіжі версії без зміни `requirements.txt`.** Кеш не знає, що на PyPI вийшла нова версія: `fastapi>=0.166` у кеші лишиться тією, що встановилась першого разу. Перезібрати без кешу — `docker build --no-cache …`, або оновити базовий образ — `docker build --pull …`.
- **Новий базовий образ.** `docker pull python:3.12-slim` приніс оновлення безпеки → змінився шар `FROM` → перезбирається все.

Версії «від і вище» в `requirements.txt` (`>=`) означають, що два образи, зібрані в різні дні **без кешу**, можуть мати різні версії бібліотек. Що «від і вище» справді працює й на найменших дозволених версіях, перевіряє CI у [кроці 12](../12_ci_cd/index.md).

??? question "Подумай: ти додав у `requirements.txt` нову бібліотеку і перезібрав образ. Які шари перезберуться?"
    `FROM`, `ENV`, `WORKDIR` — з кешу. `COPY requirements.txt .` — заново (вміст змінився), а отже, й **усе вище**: `pip install`, `useradd`, `COPY . .`. Так і має бути: нова бібліотека — нові залежності. Зміна залежностей — рідкісна подія, і заплатити за неї пів хвилини нормально.

## Правило { #rule }

!!! tip "Правило"
    Інструкції в `Dockerfile` — від тих, що змінюються рідко, до тих, що змінюються щодня: базовий образ → залежності (`COPY requirements.txt` + `pip install`) → код (`COPY . .`). Зміна коду не повинна зачіпати шар залежностей, а `.dockerignore` не дає кешам і самому `Dockerfile` інвалідувати шар коду.

## Підсумок { #summary }

1. **Кожна інструкція — шар.** Docker бере шар з кешу, якщо не змінились ні інструкція з її файлами, ні жоден шар нижче.
2. **Одна зміна інвалідує все, що вище.** Тому порядок — від рідкісного до частого.
3. **Залежності окремо від коду**: `COPY requirements.txt .` → `pip install` → `COPY . .`. Перезбирання після зміни коду — 1.3 с замість 35 с.
4. **`.dockerignore` береже кеш** — кеші Python і сам `Dockerfile` не змінюють шар коду.
5. **Кеш не знає про PyPI.** Свіжі версії — `--no-cache` або `--pull`.

## Довідка { #reference }

| Команда | Що робить |
|---|---|
| `docker build -t <образ> .` | збирає з кешем |
| `docker build --progress=plain …` | показує кожен крок і `CACHED` / `DONE` |
| `docker build --no-cache …` | збирає все заново |
| `docker build --pull …` | спершу оновлює базовий образ |
| `docker history <образ>` | шари образу і їхні розміри |

## Перевір себе { #check }

1. У `Dockerfile` два рядки поміняли місцями: `RUN useradd …` тепер стоїть перед `RUN pip install`. Чи зміниться час перезбирання після зміни `.py`?
2. Чому `requirements-dev.txt` записано в `.dockerignore`, хоча `Dockerfile` його не копіює окремо?
3. Колега каже: «Я поставив `fastapi>=0.166`, а в образі стара версія, хоча вже вийшла новіша». Що відповіси?

??? success "Відповіді"

    1. Ні: обидва `RUN` стоять до `COPY . .` і залежать лише від тексту команд. Зміна `.py` торкається тільки `COPY . .`. (Перша збірка після перестановки, звісно, виконає все заново: порядок шарів змінився.)
    2. Через `COPY . .`: без запису в `.dockerignore` він потрапив би в шар коду — і будь-яка його зміна інвалідувала б цей шар, а файл лежав би в образі без потреби.
    3. Шар `pip install` узято з кешу: кеш залежить від тексту команди, а не від PyPI. Перезбери з `docker build --no-cache` (або змінивши `requirements.txt`).

**Далі:** [Docker non-root user: права на volume і змінні .env](user_data_env.md) — від чийого імені працює контейнер і де лежить база.

**Офіційна документація:** [Docker: Build cache](https://docs.docker.com/build/cache/) — порядок інструкцій; [FastAPI in Containers](https://fastapi.tiangolo.com/uk/deployment/docker/) — образ і команда запуску.
