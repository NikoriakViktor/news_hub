---
title: "asyncpg sslmode: адреса PostgreSQL у хмарі й міграції"
description: "Як під'єднати FastAPI до хмарного PostgreSQL: помилки No module named psycopg і unexpected keyword argument sslmode, секрети, міграції без простою."
---

# asyncpg sslmode: адреса PostgreSQL у хмарі й міграції

**Коротко.** Хмарна база дає адресу у форматі `psql`, а `asyncpg` її не розуміє: звідси помилки `No module named 'psycopg'` і `unexpected keyword argument 'sslmode'`. Заміни початок на `postgresql+asyncpg://`, `sslmode` на `ssl`, а `channel_binding` прибери. Нову колонку додавай міграцією до нового коду.

> **Навіщо ця сторінка.** Ти під'єднаєш застосунок до бази, яку тримає хтось інший, сховаєш паролі й навчишся міняти схему, поки працюють дві версії коду.

## Файл поруч більше не рятує { #file }

Без `DATABASE_URL` News Hub пише в `news_hub.db` поруч із собою. На ноутбуці це зручно. У хмарі копій може бути нуль, одна чи три.

??? question "Подумай: дві копії, у кожної свій файл SQLite. Олена підписалася на слово «Харків». Чи побачить вона цю підписку за хвилину?"
    Залежить від того, яка копія відповість: в одній підписка є, в іншій немає. А коли обидві заснуть і прокинуться нові, файлу може не бути зовсім. Те саме з лічильниками спроб входу, якщо Redis замінити на `fakeredis`.

Тож спільне живе зовні: PostgreSQL і Redis в окремих хостингах. FastAPI Cloud вміє під'єднати Neon або Supabase для бази й Redis Cloud для Redis. Під'єднуєш їх у панелі, і в застосунку з'являються `DATABASE_URL` та `REDIS_URL`. Саме ці назви News Hub і читає.

Здавалося б, готово.

## Адреса, яку не розуміє драйвер { #url }

Хостинги баз дають адресу у форматі `psql`. Дмитро пробує таку на репетиції, з PostgreSQL, що приймає TLS:

```text
postgresql://news:…@127.0.0.1:55432/news?sslmode=require&channel_binding=require
```

```text
$ alembic upgrade head
ModuleNotFoundError: No module named 'psycopg'
```

Дивно: `psycopg` ніхто не просив. Просила адреса. Без назви драйвера SQLAlchemy бере свій типовий, а в News Hub стоїть `asyncpg`. Дмитро дописує `postgresql+asyncpg://`:

```text
TypeError: connect() got an unexpected keyword argument 'sslmode'
```

`sslmode` — слово з `psql`. У `asyncpg` той самий параметр зветься `ssl`, а `channel_binding` йому невідомий.

??? question "Подумай: можна виправити адресу руками в панелі. Чому Дмитро пише функцію?"
    Адресу створює інтеграція. Змінився пароль чи база — вона запише нову, знову у своєму форматі, і застосунок упаде через місяць після того, як усі забули про правку.

```python
def async_url(url: str) -> str:
    parsed = make_url(url)
    if parsed.drivername not in ("postgresql", "postgres"):
        return url
    query = dict(parsed.query)
    query.pop("channel_binding", None)
    if (mode := query.pop("sslmode", None)) is not None:
        query["ssl"] = mode
    return parsed.set(drivername="postgresql+asyncpg", query=query).render_as_string(hide_password=False)


DATABASE_URL = async_url(os.getenv("DATABASE_URL") or "sqlite+aiosqlite:///news_hub.db")
```

Зверни увагу на `hide_password=False`. Без нього SQLAlchemy поставить замість пароля `***`, і база чемно відмовить.

Та сама адреса після виправлення: міграції пройшли, а база підтверджує, що з'єднання зашифроване:

```text
$ alembic upgrade head
…
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, …
```

```text
SELECT ssl, version FROM pg_stat_ssl WHERE pid = pg_backend_pid()
→ (True, 'TLSv1.3')
```

Адреси з кроку 11, де драйвер названо, функція не чіпає. Compose працює, як працював.

!!! note "`require` шифрує, але не перевіряє"
    `sslmode=require` не звіряє, чий сертифікат на тому кінці. Для цього є `verify-full`. Якщо хостинг бази його підтримує, краще він.

## Секрети { #secrets }

Файл `.env` нікуди не їде, тож значення треба передати окремо. Команда така:

```bash
fastapi cloud env set SCRAPE_INTERVAL_MINUTES 60 --no-redeploy
```

А секрет Дмитро в команду не пише: вона лишиться в історії термінала. Він подає його через стандартний ввід:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))" > /tmp/webhook_secret
fastapi cloud env set WEBHOOK_SECRET --secret --value-stdin --no-redeploy < /tmp/webhook_secret
```

Той самий рядок потрібен і планувальнику, у секретах репозиторію. Після цього файл видаляють.

| Прапорець | Навіщо |
|---|---|
| `--secret` | значення зашифроване, і в панелі його вже не прочитати |
| `--value-stdin` | значення не потрапляє в історію команд |
| `--no-redeploy` | без нього **кожна** змінна запускає нове розгортання |

Документація попереджає: звичайну змінну не можна потім зробити секретною. Помилився — видали й створи знову.

Цих команд ми не виконували, прапорці взято з `fastapi cloud env set --help`.

## Міграції: дві версії одночасно { #migrations }

У Compose порядок простий: зупинилися, `alembic upgrade head`, запустилися. Кілька секунд простою ніхто не помічав.

Хмара простою не робить. Вона запускає нову версію **поруч** зі старою і переводить запити поступово. Отже, якийсь час одну базу читають два різні коди.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;

    Q{"що робить<br>міграція?"}
    A1["додає колонку:<br>спершу міграція"] --> A2["потім новий код"]
    R1["прибирає колонку:<br>спершу код без неї"] --> R2["потім міграція"]
    OK["обидві версії<br>весь час працюють"]
    Q -- "додає" --> A1
    Q -- "прибирає" --> R1
    A2 --> OK
    R2 --> OK

    class Q decision
    class A1,A2,R1,R2 step
    class OK success
```

??? question "Подумай: Дмитро хоче перейменувати колонку `lead` на `summary`. Це додавання чи прибирання?"
    Обидва одразу, тому однією міграцією не вийде. Додай `summary`, розгорни код, що пише в обидві, перенеси старі значення, розгорни код лише з `summary` і аж тоді прибери `lead`. Довго. Саме тому назви варто обирати з першого разу.

Запускає міграції Дмитро зі свого комп'ютера, перед розгортанням:

```bash
read -rs DATABASE_URL && export DATABASE_URL
alembic upgrade head
```

`read -rs` чекає, поки ти вставиш адресу, і не показує її на екрані.

А якщо нова версія погана? У панелі можна повернути попереднє розгортання. Базу це **не** повертає. Якщо міграція лише додавала, старий код її не помітить: ось ще одна причина не змішувати додавання з прибиранням.

## Перевір себе { #self-check }

1. Чому `asyncpg` не приймає адреси, з якою працює `psql`?
2. Навіщо `--no-redeploy`, якщо треба задати вісім змінних?
3. Чому колонку прибирають після розгортання, а не до?

??? success "Відповіді"

    1. Драйвер інший, і параметри в нього звуться по-своєму: `ssl` замість `sslmode`.
    2. Інакше буде вісім розгортань, перші сім — з неповними налаштуваннями.
    3. Старий код ще працює й читає її. Прибрав раніше — зламав його.

Далі — [Контрольна точка](checkpoint.md).

**Офіційна документація:** [Deployments and Database Migrations](https://fastapicloud.com/docs/builds-and-deployments/database-migrations/) — порядок міграцій; [Environment Variables](https://fastapicloud.com/docs/builds-and-deployments/environment-variables/) — змінні й секрети; [Neon](https://fastapicloud.com/docs/integrations/neon-integration/) і [Redis Cloud](https://fastapicloud.com/docs/integrations/redis-integration/) — інтеграції.
