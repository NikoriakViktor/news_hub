---
title: "GitHub Actions needs: порядок і паралельні jobs"
description: "Як керувати порядком jobs у GitHub Actions: needs, паралельний запуск, що буде після помилки, fail-fast у matrix і timeout-minutes проти зависання."
---

# GitHub Actions needs: порядок і паралельні jobs

**Коротко.** Jobs у GitHub Actions за замовчуванням ідуть паралельно, а порядок задає `needs`. Якщо job упав, залежні від нього пропускаються, решта працює далі. Для `matrix` постав `fail-fast: false`, щоб побачити результат усіх версій, і додай `timeout-minutes`, бо без нього завислий job чекає шість годин.

> Крок 12 · розділ 3 з 4. Код: [`.github/workflows/news_hub.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/news_hub.yml) — `needs`, `strategy`, `timeout-minutes`.
> Теорія: [Частина X. Docker, Compose і CI/CD](../../10_docker_and_ci/README.md). Приклади для запуску: [`examples/ci_cd/parallel_jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/parallel_jobs.py), [`examples/ci_cd/waves.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/waves.py).

!!! tip "Інтерактивна схема"
    [CI/CD: від PR до образу в ghcr.io](../../interactive/ci_cd_flow.html){ target=_blank }

> **Що ти винесеш з цього розділу.** Ти побачиш на моделі з asyncio, скільки часу економить паралельність і чому «все одночасно» теж погано. Ти навчишся будувати граф jobs через `needs`, читати його як хвилі і передбачати, що станеться з рештою прогону, коли один job упаде або зависне.

## Задача { #task }

Сім jobs, один з них — matrix на дві версії Python: вісім запусків. Якщо виконувати їх один за одним, PR чекатиме суму всіх тривалостей. Але й «усе одночасно» — погано:

- збирати образ і піднімати весь стек (найдовший job) немає сенсу, коли код уже не пройшов тести;
- публікувати образ можна лише тоді, коли пройшло **все**;
- упала одна версія Python — треба знати, що з другою, а не обірвати її на півдорозі;
- тест, що завис на мережі, не має тримати раннер годинами.

## Ідея: кухня в ресторані { #idea }

На кухні суп, салат і десерт готують одночасно різні кухарі — ніхто не чекає, поки зварять суп, щоб почати різати салат. Але є залежності: подати страву можна лише тоді, коли вона приготована, а відкрити зал — коли готове все меню. І якщо суп пригорів, гарнір до нього не роблять, а салат однаково доводять до кінця — він тут ні до чого.

У CI:

- **jobs без `needs`** — кухарі, що працюють паралельно;
- **`needs`** — «подавати після того, як приготовано»;
- **`skipped`** — гарнір до пригорілого супу ніхто не робить;
- **`fail-fast: false`** — салат доводять до кінця, хоч суп і пригорів;
- **`timeout-minutes`** — таймер на плиті: каструля, що кипить годину, — це вже аварія.

## Спершу — модель на Python { #plain-python }

Скрипт [`parallel_jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/parallel_jobs.py) бере тривалості команд кожного job з локальних запусків для книги (секунди, прискорені в 100 разів — це пропорції, а не час GitHub Actions) і рахує два варіанти: усе по черзі і хвилями за `needs`. Кожен job — корутина, `needs` — очікування `asyncio.Event` попередніх:

```python title="examples/ci_cd/parallel_jobs.py (головне)"
JOBS = {  # назва: (секунди локально, needs)
    "pytest 3.11": (81, []),
    "pytest 3.13": (47, []),
    "min-versions": (52, []),
    "postgres": (101, []),
    "types": (188, []),             # mypy --strict --no-incremental
    "supply-chain": (38, []),       # gitleaks по всій історії
    "docker": (73, ["pytest 3.11", "pytest 3.13"]),   # pytest -m docker 30 с + smoke 43 с
}

    async def run(name: str) -> None:
        sec, needs = JOBS[name]
        for dep in needs:
            await done[dep].wait()
        if any(status[dep] != "success" for dep in needs):
            status[name] = "skipped"
        else:
            await asyncio.sleep(sec / SCALE)
            status[name] = "failure" if name in FAILING else "success"
        done[name].set()
```

```text
$ python examples/ci_cd/parallel_jobs.py
по черзі:        5.80 с
хвилями (needs): 1.88 с
  supply-chain  success
  pytest 3.13   success
  min-versions  success
  pytest 3.11   success
  postgres      success
  docker        success
  types         success
```

??? question "Подумай: хвилями — 1.88 с. Чому не «найдовший job + docker» = 1.88 + 0.73?"
    Бо найдовший job — `types` (1.88), а він ні від чого не залежить і ні на що не впливає. `docker` чекає лише тести (0.81) і закінчується на 0.81 + 0.73 = 1.54 — раніше за `types`. Час прогону — найдовший **ланцюжок** залежностей, а не сума і не «найдовший + решта». Тому `mypy` в окремому job, а не крок у `tests`: інакше він подовжив би ланцюжок до `docker`.

А тепер тести на 3.11 падають:

```text
$ python examples/ci_cd/parallel_jobs.py --fail
по черзі:        5.80 с
хвилями (needs): 1.88 с
  supply-chain  success
  pytest 3.13   success
  min-versions  success
  pytest 3.11   failure
  docker        skipped
  postgres      success
  types         success
```

`docker` не запускався — `skipped`, а не `failure`. Решта дійшли до кінця: за один прогін видно **всі** незалежні причини. Рівно це поводження GitHub Actions і дає `needs`.

## Зміна: `needs` будує граф { #needs }

Jobs без `needs` стартують одночасно, кожен на своїй чистій машині. `needs` — «почни, коли ці jobs успішно завершились»:

```yaml title=".github/workflows/news_hub.yml (скорочено)"
jobs:
  tests:          # matrix: 3.11, 3.13 — needs немає
  min-versions:   # needs немає
  postgres:       # needs немає
  types:          # needs немає
  supply-chain:   # needs немає: lock, pip-audit, gitleaks

  docker:
    needs: tests                     # образ збираємо, лише коли код пройшов тести

  publish:
    needs: [tests, min-versions, postgres, types, supply-chain, docker]
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
```

- `docker` чекає лише `tests` — **обидва** варіанти matrix. Не чекає `min-versions`, `postgres`, `types`, `supply-chain`: це окремі обіцянки, а smoke — найдовший job, тож хай стартує якомога раніше.
- `publish` чекає всіх: образ у реєстр — лише з коміту, що пройшов усі перевірки, зокрема `supply-chain` ([розділ 2](what_to_check.md#supply-chain)): без відомих вразливостей у lock і без секретів в історії.

??? question "Подумай: чому б `docker` не чекати й на `postgres` — так було б «надійніше»?"
    Надійності це не додає: `publish` однаково чекає всіх, тож образ з коміту, що не пройшов `postgres`, у реєстр не потрапить. А час додає: `docker` почав би лише після найдовшого з двох, і весь прогін подовжився б. `needs` ставлять там, де без попереднього job наступний **не має сенсу** (образ з коду, що не проходить тести), а не «про всяк випадок».

## Результат: хвилі { #waves }

Граф видно з самого файлу. Скрипт [`waves.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/waves.py) читає `jobs` і групує їх у хвилі: у першій — ті, що без `needs`, у кожній наступній — ті, чиї `needs` уже виконані.

```python title="examples/ci_cd/waves.py"
import sys

import yaml

wf = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
jobs = wf["jobs"]
needs = {name: ([job["needs"]] if isinstance(job.get("needs"), str) else job.get("needs", [])) for name, job in jobs.items()}
done: set[str] = set()
wave = 1
while len(done) < len(jobs):
    ready = [n for n in jobs if n not in done and set(needs[n]) <= done]
    print(f"хвиля {wave}:", ", ".join(ready))
    done |= set(ready)
    wave += 1
for name, job in jobs.items():
    matrix = job.get("strategy", {}).get("matrix")
    if matrix:
        print(f"{name}: matrix {matrix} → {len(next(iter(matrix.values())))} запуски(в)")
    if "if" in job:
        print(f"{name}: if {job['if']}")
    if "permissions" in job:
        print(f"{name}: permissions {job['permissions']}")
    print(f"{name}: timeout-minutes {job.get('timeout-minutes', '— (6 годин за замовчуванням)')}")
print("workflow permissions:", wf["permissions"])
```

```text
$ python examples/ci_cd/waves.py .github/workflows/news_hub.yml
хвиля 1: tests, min-versions, postgres, types, supply-chain
хвиля 2: docker
хвиля 3: publish
tests: matrix {'python': ['3.11', '3.13']} → 2 запуски(в)
tests: timeout-minutes 15
min-versions: timeout-minutes 15
postgres: timeout-minutes 15
types: timeout-minutes 10
supply-chain: timeout-minutes 10
docker: timeout-minutes 20
publish: if github.event_name == 'push' && github.ref == 'refs/heads/main'
publish: permissions {'contents': 'read', 'packages': 'write'}
publish: timeout-minutes 15
workflow permissions: {'contents': 'read'}
```

Ці рядки читаються як дані — їх можна перевіряти в тестах самого workflow, а не на око.

## Трасування: прогін на PR { #trace-pr }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph T0 ["0. подія pull_request"]
        direction LR
        P0{"paths: змінено<br>steps/12_ci_cd/**?"} -- "так" --> Q0["news_hub — CI/CD"]
    end
    subgraph T1 ["хвиля 1: шість запусків паралельно"]
        direction LR
        A1["pytest 3.11"] ~~~ B1["pytest 3.13"] ~~~ C1["мін. версії"] ~~~ D1["mypy"] ~~~ E1["PostgreSQL<br>+ Redis"] ~~~ K1["lock, pip-audit,<br>gitleaks"]
    end
    subgraph T2 ["хвиля 2: needs tests (обидва з matrix)"]
        direction LR
        F2["образ + smoke"]
    end
    subgraph T3 ["хвиля 3: needs усі"]
        direction LR
        G3{"push у main?"} -- "ні" --> H3["publish:<br>skipped"]
    end
    T0 --> T1 --> T2 --> T3

    class P0,G3 decision
    class Q0 step
    class A1,B1,C1,D1,E1,K1,F2 success
    class H3 warning
```

На PR `publish` завжди `skipped`: умова `if` не виконується. Тривалість кожного job видно у вкладці **Actions** прогону; час усього прогону — це найдовший ланцюжок залежностей (як у [моделі](#plain-python)), а не сума восьми.

## Трасування: упала одна версія Python { #trace-fail }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph W1 ["хвиля 1"]
        direction LR
        A1["pytest 3.11:<br>failed"] ~~~ B1["pytest 3.13: доходить<br>до кінця (fail-fast: false)"] ~~~ C1["мін. версії, mypy,<br>PostgreSQL, supply-chain"]
    end
    subgraph W2 ["хвиля 2"]
        direction LR
        F2{"needs tests:<br>усі варіанти зелені?"} -- "ні" --> S2["docker:<br>skipped"]
    end
    subgraph W3 ["хвиля 3"]
        direction LR
        G3["publish:<br>skipped"]
    end
    W1 --> W2 --> W3

    class A1 error
    class B1,C1 success
    class F2 decision
    class S2,G3 warning
```

- **`needs` не виконано → job `skipped`**, а не «червоний»: у PR одна червона причина (`pytest · Python 3.11`), без лавини наслідків від образу й smoke.
- **`fail-fast: false`.** За замовчуванням (`fail-fast: true`) GitHub скасовує решту варіантів matrix, щойно один упав. Тоді не видно, чи проблема в одній версії Python, чи в обох. Коментар у файлі: «впала 3.11 — все одно дізнатися, що з 3.13».
- Інші jobs хвилі 1 від `tests` не залежать і доходять до кінця: за один прогін — усі незалежні причини.

??? question "Подумай: `docker` — `skipped`. Чи означає це, що образ у порядку?"
    Ні — це означає, що його **не перевіряли**. `skipped` — не «зелений». Після виправлення тестів наступний прогін може показати, що й smoke червоний. Тому читати результат прогону треба від першої червоної причини, а `skipped` — як «невідомо».

## Ціна паралельності { #cost }

Кожен job — **окрема чиста машина**. Тому кроки повторюються: `actions/checkout`, `actions/setup-python`, `pip install -r requirements-dev.txt` — у `tests` (двічі), `postgres`, `types`, `docker`. Нічого з одного job в іншому немає, якщо не передати явно (артефакти, кеш). Модель вище цих повторів не враховує — у справжньому прогоні до кожного job додається ще встановлення пакетів.

Повтори здешевлює кеш pip:

```yaml
      - uses: actions/setup-python@v6
        with:
          python-version: ${{ matrix.python }}
          cache: pip
          cache-dependency-path: ${{ env.PROJECT }}/requirements*.txt
```

Ключ кешу — з вмісту `requirements.txt` і `requirements-dev.txt` кроку: змінив залежності — новий кеш, не змінив — `pip` бере вже завантажені пакети з кешу (`~/.cache/pip`), а не завантажує з PyPI заново. Встановлення в чисте середовище все одно відбувається в кожному job.

## `timeout-minutes` { #timeout }

| Job | `timeout-minutes` |
|---|---:|
| `tests`, `min-versions`, `postgres`, `publish` | 15 |
| `types`, `supply-chain` | 10 |
| `docker` | 20 |

Без `timeout-minutes` job може йти до шести годин — стільки дозволяє GitHub. Тест, що чекає на мережу без тайм-ауту, або `docker compose up --wait`, що не дочекався healthy, займали б раннер увесь цей час. Межа — з запасом над нормальною тривалістю; у `smoke.sh` своя, коротша: `--wait-timeout 180`.

??? question "Подумай: на Python 3.11 з найновішими пакетами один тест зависає назавжди ([розділ 2](what_to_check.md#matrix)). Що побачиш у PR?"
    `pytest · Python 3.11` іде 15 хвилин, після чого GitHub зупиняє його і позначає червоним з повідомленням про перевищений час виконання (у CI цього не запускали — це поведінка `timeout-minutes` за документацією), `pytest · Python 3.13` — зелений (`fail-fast: false`), `docker` і `publish` — `skipped`. Без `timeout-minutes` той самий PR чекав би результату шість годин. Тайм-аут не лікує зависання — він перетворює «невідомо скільки чекати» на чітку червону причину.

## Правило { #rule }

!!! tip "Правило"
    Jobs — паралельно; `needs` — лише там, де справді треба чекати: дорогий job після дешевого, публікація — після всіх. Час прогону — найдовший ланцюжок `needs`. `fail-fast: false` у matrix, щоб бачити всі варіанти. `skipped` — це «не перевірено», а не «зелено». `timeout-minutes` на кожному job.

## Підсумок { #summary }

- Jobs без `needs` — хвиля 1, паралельно на окремих машинах; `needs` будує наступні хвилі.
- Модель на asyncio: 5.80 у.о. по черзі проти 1.88 хвилями; час — найдовший ланцюжок.
- Упав `needs` — залежні jobs `skipped`, незалежні доходять до кінця.
- `fail-fast: false` — обидві версії Python до кінця.
- Кожен job — чиста машина: встановлення повторюється, кеш pip його здешевлює.
- `timeout-minutes` перетворює зависання на червоний job за хвилини, а не за шість годин.

## Перевір себе { #self-check }

1. Які jobs стартують першими і чому?
2. Тести на 3.13 упали. Що буде з `docker`, `postgres`, `publish`?
3. Чому `mypy` — окремий job, а не крок у `tests`?
4. Що станеться з job без `timeout-minutes`, якщо тест зависне?

??? success "Відповіді"
    1. `tests` (обидві версії), `min-versions`, `postgres`, `types`, `supply-chain` — у них немає `needs`.
    2. `docker` — `skipped` (чекає `tests`), `postgres` — доходить до кінця (від `tests` не залежить), `publish` — `skipped`.
    3. Окрема причина — окремий рядок у PR; і паралельно з тестами, а не після них (інакше подовжився б ланцюжок до `docker`).
    4. Він займатиме раннер до шести годин (межа GitHub), і PR увесь цей час чекатиме результату.

**Далі:** [GitHub Actions secrets і публікація образу в ghcr.io](permissions_and_publish.md).

**Офіційна документація:** [GitHub Actions: Workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax) — `on`, `jobs`, `needs`, `permissions`.
