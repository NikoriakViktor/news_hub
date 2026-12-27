---
title: "Телеграм бот розсилка: підписки, помилки 429 і 403"
description: "Як зробити розсилку в телеграм боті на Python: таблиця підписок, лише нові записи, пауза після 429 за retry_after і видалення тих, хто заблокував бота."
---

# Телеграм бот розсилка: підписки, помилки 429 і 403

**Коротко.** Для розсилки зберігай `chat_id` тих, хто підписався, у базі й надсилай їм лише нові записи. Після відповіді `429` почекай стільки секунд, скільки вказано в `retry_after`, і повтори. Відповідь `403` означає, що людина заблокувала бота: видали її підписку й більше не пиши.

> Крок 9 · розділ 3 з 5. Код: [`news_hub/notify.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/notify.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/api.py) (`NewsFanout`, ендпоінти `/api/subscriptions`), [`repository.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/repository.py), [`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/tables.py), [`migrations/versions/0004_subscriptions_table.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/migrations/versions/0004_subscriptions_table.py), [`tests/integration/test_notify.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/tests/integration/test_notify.py).
> Приклади: [`examples/telegram_bot/notify_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/notify_demo.py), [`settings_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/settings_demo.py).
> Теорія: [Частина IX. Інтеграції](../../09_integrations/README.md), [Частина VI. Middleware, кеш, фонові задачі](../../06_middleware_cache_jobs/README.md).

!!! tip "Інтерактивна схема"
    [Telegram-бот: підписка на слово і сповіщення про нову новину](../../interactive/telegram_bot_flow.html){ target=_blank }

> **Що ти винесеш з цього розділу.** Досі бот лише відповідав. Тепер він уперше напише **сам**, без запиту людини. Ти побачиш, де зберігати підписки і хто має право їх читати, як дізнатися, які новини **справді нові**, і як розсилати повідомлення, щоб Telegram не заблокував бота за спам, а заблоковані чати не отримували запитів вічно.

## Задача { #task }

Олена пише `/subscribe бюджет`. Через годину агрегатор збирає новини, і серед них — «Уряд ухвалив бюджет на рік». Олена має отримати повідомлення сама, без жодної команди. Саме в цьому сенс фільтра: мамі не треба вночі оновлювати стрічку, щоб не пропустити своє, — своє прийде до неї саме.

Вимоги:

- одна й та сама новина не приходить двічі, навіть якщо збір запустили ще раз;
- одне повідомлення на чат з усіма збігами, а не десять повідомлень на десять новин;
- ліміти Telegram: між повідомленнями — пауза, на `429` — почекати, скільки сказали;
- користувач заблокував бота (`403`) → більше в його чат не стукаємо;
- збій розсилки не ламає збір: новини вже в базі;
- підписки чату — особисті дані: читати й змінювати їх може лише бот, не адмін і не анонім.

## Ідея: поштова скринька з фільтром { #idea }

Уяви пошту, на яку щодня приходять сотні листів. Олена залишила на пошті записку: «усе, де є слово "бюджет", — несіть мені». Листоноша не обходить усіх щогодини, перевіряючи, чи не з'явилося чогось. Він дивиться **лише на свіжу пошту**: щойно приходить мішок нових листів, він перебирає його, складає Олені в один конверт усе, що збіглося, і несе.

Якщо Олена переїхала (заблокувала бота), листоноша не носить конверти на старі адреси вічно, а викреслює її записку. А якщо на пошті черга (Telegram каже «зачекай»), він чекає стільки, скільки сказали, а не ломиться у двері.

Три слова з цієї історії стануть кодом:

- **записка** — рядок у таблиці `subscriptions` (чат + слово);
- **мішок свіжої пошти** — список новин, які щойно вставились у базу (`insert_new`);
- **листоноша** — `notify_subscribers`, якого запускає кожен збір.

## Зміна 1: таблиця `subscriptions` { #table }

```python title="news_hub/tables.py (фрагмент)"
class SubscriptionRow(Base):
    __tablename__ = "subscriptions"
    __table_args__ = (UniqueConstraint("chat_id", "keyword", name="uq_subscription_chat_keyword"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)
    keyword: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
```

```mermaid
erDiagram
    subscriptions {
        int id PK
        bigint chat_id "index"
        string keyword "до 40 символів"
        datetime created_at "server_default now()"
    }
```

Чотири рішення в цих кількох рядках:

- **`chat_id` — `BigInteger`.** Id груп у Telegram на кшталт `-1001234567890` не вміщаються в 32 біти. SQLite зберігає будь-яке ціле, тож різницю видно лише на PostgreSQL, де `INTEGER` — 32 біти. Тест `test_group_chat_id_fits` підписує групу з таким id.
- **`UniqueConstraint("chat_id", "keyword")`.** Повторна підписка нічого не додає, і це гарантує база, а не `if` у коді.
- **`index=True` на `chat_id`.** Екран «🔔 Підписки» і `for_chat` шукають за чатом.
- **`String(40)`** — стільки ж, скільки дозволяє `normalize_keyword`.

??? question "Подумай: навіщо `UniqueConstraint`, якщо ендпоінт і так спершу перевіряє «така підписка вже є»?"
    Бо між перевіркою і `INSERT` є проміжок часу. Олена двічі швидко тицяє «➕ Додати» → два update → два запити до API майже одночасно. Обидва перевіряють «чи є?» — ні — і обидва вставляють. Без обмеження в базі з'являться дві однакові підписки, і Олена отримуватиме кожне сповіщення двічі.

    `UniqueConstraint` закриває цю гонку там, де її неможливо обійти: у самій базі. `SubscriptionRepository.subscribe` робить `INSERT … ON CONFLICT DO NOTHING`, тож другий запит просто нічого не вставить.

Міграцію `0004` згенерував `alembic revision --autogenerate` і виправлено вручну, як `0001` і `0003`: `server_default=sa.func.now()` замість синтаксису SQLite. За нею в цьому кроці з'явилися ще шість (налаштування чатів, теми, події, пошук, описи, аналітика):

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
INFO  [alembic.runtime.migration] Running upgrade 0002 -> 0003, sources — RSS-джерела, які додає адмін (крок 8)
INFO  [alembic.runtime.migration] Running upgrade 0003 -> 0004, subscriptions — підписки чатів Telegram на ключові слова (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0004 -> 0005, chat_settings — ранковий дайджест чатів Telegram (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0005 -> 0006, topics — підписка на тему своїми словами (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0006 -> 0007, news.event_id — одна подія з різних джерел (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0007 -> 0008, news.search_text і news.original_title — пошук без регістру кирилиці, світові стрічки (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0008 -> 0009, news.lead і news.brief — короткий опис новини в стрічці (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)
```

`SubscriptionRepository` у `repository.py` — увесь SQL підписок: `subscribe` (`INSERT … ON CONFLICT DO NOTHING RETURNING id` → `True`, якщо підписка нова), `list_for_chat`, `unsubscribe_id`, `unsubscribe`, `for_chat`, `by_chat` (усі підписки: чат → слова), `remove_chat`.

## Зміна 2: підписки — через API, лише для бота { #subscriptions }

Бот не відкриває базу ([розділ 1](bot_structure.md#client)), тож підписки він теж змінює через HTTP API:

| Запит | Що робить | Відповіді |
|---|---|---|
| `GET /api/subscriptions/{chat_id}` | підписки чату за абеткою | `200` |
| `POST /api/subscriptions/{chat_id}` | тіло `{"keyword": "Бюджет"}` | `201` нова, `200` вже була, `409` понад 10, `422` не одне слово |
| `DELETE /api/subscriptions/{chat_id}/{id}` | скасувати свою підписку | `204`, `404` чужа чи неіснуюча |

Усі три ендпоінти мають `dependencies=[BotDep]`:

```python title="news_hub/security.py (фрагмент)"
def require_bot(settings: AdminSettingsDep, credentials: CredentialsDep) -> str:
    """Крок 9: службові ендпоінти бота (підписки, налаштування чатів) — лише токен ролі `bot`."""
    payload = _payload(settings, credentials)
    if payload["role"] != "bot":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="лише для Telegram-бота")
    subject: str = payload["sub"]
    return subject
```

??? question "Подумай: адмін може все — збирати новини, додавати джерела. Чому ж адмінський токен тут отримує `403`?"
    Бо підписки — не дані застосунку, а дані **конкретного чату**. Адміну не потрібно знати, хто на що підписався, щоб керувати агрегатором. Найменші права — найменший ризик: якщо токен адміна вкрадуть, список підписок людей не витече.

    Бот — єдиний, хто діє «від імені чату»: він отримав повідомлення від Олени і знає її `chat_id`. Тому роль `bot` — окрема, а не «ще один адмін».

Перевіримо всіма трьома «ключами» ([`notify_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/notify_demo.py), запуск з папки кроку). Спершу підписки — повідомленнями боту, потім той самий список через API:

```text
--- 1. підписки — повідомленнями боту
1001 '/subscribe Зеленськ'    → ['✅ Підписка на «зеленськ»']
2002 '/subscribe погода'      → ['✅ Підписка на «погода»']
3003 '/subscribe зеленськ'    → ['✅ Підписка на «зеленськ»']
3003 '/subscribe україн'      → ['✅ Підписка на «україн»']
1001 '/subscribe зеленськ'    → ['Підписка на «зеленськ» уже є']
1001 '/subscribe два слова'   → ['Використання: /subscribe &lt;слово&gt; — одне слово, 2–40 літер']
--- 2. ті самі дані через API: хто має доступ
GET /api/subscriptions/3003 (анонім) → 401 {"detail":"потрібен токен: Authorization: Bearer <access_token>"}
GET /api/subscriptions/3003 (адмін ) → 403 {"detail":"лише для Telegram-бота"}
GET /api/subscriptions/3003 (бот   ) → 200 [{"id":3,"keyword":"зеленськ"},{"id":4,"keyword":"україн"}]
```

А в журналі API видно, що «✅ Підписка» і «уже є» — це різні статуси одного ендпоінта:

```text
INFO news_hub: d5dd922e POST /api/subscriptions/1001 → 201 21.0 ms
...
INFO news_hub: 51d353e6 POST /api/subscriptions/1001 → 200 2.9 ms
INFO news_hub: 10ef96d6 GET /api/subscriptions/3003 → 401 4.9 ms
INFO news_hub: 0ef2688d GET /api/subscriptions/3003 → 403 1.1 ms
INFO news_hub: 421f6929 GET /api/subscriptions/3003 → 200 2.9 ms
```

Бот перетворює статуси на текст людською мовою (`subscribe` у `handlers.py`): `201` → «✅ Підписка на «…»», `200` → «… уже є», `409` → «Не більше 10 підписок. Скасуй якусь: /unsubscribe &lt;слово&gt;».

### Яке слово і що з ним збігається { #keywords }

Слово підписки — одне, 2–40 символів (літери, цифри, апостроф, дефіс), без регістру. Перевіряє його та сама функція і в боті (щоб одразу підказати), і в API (щоб ніхто не обійшов бота):

```python title="news_hub/bot/formatting.py"
KEYWORD = re.compile(r"^[\w'’-]{2,40}$")
WORD = re.compile(r"[\w'’-]+")


def normalize_keyword(raw: str) -> str | None:
    """Одне слово 2–40 символів (літери, цифри, апостроф, дефіс), без регістру; інакше None."""
    word = raw.strip().casefold()
    return word if KEYWORD.fullmatch(word) else None


def matches(keyword: str, title: str) -> bool:
    """Слово заголовка ПОЧИНАЄТЬСЯ з ключового: «бюджет» знаходить «бюджету», але не «наддбюджет».

    Українська змінює закінчення, тож точний збіг слова пропускав би більшість новин, а пошук підрядка
    будь-де («рада» в «зрада») давав би хибні збіги.
    """
    return any(word.startswith(keyword) for word in WORD.findall(title.casefold()))
```

Вивід ([`settings_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/settings_demo.py)):

```text
--- normalize_keyword
'Бюджет'        → бюджет
'  НБУ '        → нбу
"кам'янське"    → кам'янське
'covid-19'      → covid-19
'а'             → None
'два слова'     → None
'<b>'           → None
'яяяяяяяяяяяя'  → None
''              → None
```

`None` отримують: одна літера, два слова, `<b>` (не літери — і заодно нічого, що треба екранувати), 41 символ (`"я" * 41`, у виводі обрізано до 12) і порожній рядок.

??? question "Подумай: Олена підписалась на «бюджет». Чи має прийти новина «Бюджету бракує 100 млрд»? А «Наддбюджетні витрати»? Як це перевірити найпростіше — `keyword in title`?"
    Перша — так (те саме слово, інше закінчення), друга — ні (це інше слово). Простий підрядок `in` скаже «так» на обидві. Порівняймо з `matches`:

    ```text
    --- matches: слово заголовка починається з ключового
    'бюджет'  'Уряд ухвалив бюджет на рік'     → True   (підрядок: True)
    'бюджет'  'Бюджету бракує 100 млрд'        → True   (підрядок: True)
    'бюджет'  'Наддбюджетні витрати'           → False   (підрядок: True)
    'рада'    'Верховна Рада ухвалила закон'   → True   (підрядок: True)
    'рада'    'Це зрада, кажуть експерти'      → False   (підрядок: True)
    'газ'     'Газета вийшла вранці'           → True   (підрядок: True)
    ```

    Збіг — за **початком слова**. Останній рядок — свідомий компроміс: щоб відрізнити «газ» від «газети», потрібна морфологія, а не регулярний вираз. Для точніших тем у кроці є підписки «своїми словами», де збіг оцінює модель (`topics.py`).

## Зміна 3: коли сповіщати — лише щойно вставлені { #when }

Листоноша несе лише **свіжу** пошту. Отже, розсилці потрібно знати, **які саме** новини нові.

??? question "Подумай: `add_many` з кроку 3 повертав кількість доданих новин — `168`. Чому цього мало для сповіщень? І чому не можна просто взяти «новини за останні 10 хвилин» з бази?"
    З числа `168` не зрозуміло, **які** це новини: розсилці потрібні заголовки й адреси.

    «Останні 10 хвилин» ламається з двох боків. Якщо збір ішов 11 хвилин, частина новин випаде. Якщо за 10 хвилин було два збори, новини першого підуть удруге. Час — погана мітка «що нове».

    Надійна мітка одна: база **сама** каже, які рядки вона щойно вставила.

`insert_new` — той самий `INSERT … ON CONFLICT (url) DO NOTHING`, але `RETURNING` повертає вставлені рядки:

```python title="news_hub/repository.py (фрагмент)"
    async def add_many(self, items: Iterable[NewsItem]) -> int:
        """INSERT … ON CONFLICT (url) DO NOTHING: дублікати відсіює база; повертає, скільки додано."""
        return len(await self.insert_new(items))

    async def insert_new(self, items: Iterable[NewsItem]) -> list[NewNews]:
        """Те саме, але повертає саме нові новини (RETURNING лише вставлених рядків) — для сповіщень."""
        rows = [news_values(item) for item in items]
        if not rows:
            return []
        dialect = self._session.get_bind().dialect.name
        stmt = (postgresql.insert(NewsRow) if dialect == "postgresql" else sqlite.insert(NewsRow)) \
            .values(rows).on_conflict_do_nothing(index_elements=["url"]) \
            .returning(NewsRow.id, NewsRow.title, NewsRow.url, NewsRow.lang, NewsRow.source, NewsRow.lead,
                       NewsRow.brief)
        return [NewNews(id=row.id, title=row.title, url=row.url, lang=row.lang, source=row.source, lead=row.lead,
                        brief=row.brief)
                for row in await self._session.execute(stmt)]
```

Дублікат база пропустила — його немає в `RETURNING`. Тож повторний збір тих самих новин дає `[]` і нікого не сповіщає вдруге.

### Що відбувається з новими новинами { #fanout }

Нові новини потрібні не лише підписникам на слова. Mini App хоче оновитися сама (WebSocket), новини однієї події треба згрупувати, а підписники на теми — отримати своє. Усе це робить один об'єкт — `NewsFanout` («роздавач»):

```python title="news_hub/api.py (фрагмент)"
@dataclass
class NewsFanout:
    """Крок 9: що відбувається з новими новинами після будь-якого збору.

    0) розбір по подіях (events.py): та сама подія з кількох сайтів — один event_id;
    1) у канал Redis → WebSocket `/ws/news` (Mini App оновлюється сама); 2) підписникам на слова в Telegram;
    3) підписникам на теми своїми словами (topics.py). 2 і 3 — якщо є бот.
    Викликається після COMMIT: фоновою задачею після відповіді, з фонового збору або зі збирача за розкладом.
    Кожен крок — окремо: збій одного (Redis, модель) не зупиняє решту.
    """
    redis: Redis
    notifier: Notifier | None
    events: EventGrouper | None = None
    topics: TopicNotifier | None = None
```

Ендпоінт отримує його через `Depends`, як будь-яку іншу залежність:

```python title="news_hub/api.py (фрагмент)"
def get_notifier(request: Request, session_factory: SessionFactoryDep, redis: RedisDep) -> NewsFanout:
    return fanout_for(request.app, redis, session_factory)


NotifierDep = Annotated[NewsFanout, Depends(get_notifier)]


async def scrape(request: ScrapeRequest, repo: RepoDep, scrapers: ScrapersDep, background: BackgroundTasks,
                 notifier: NotifierDep) -> ScrapeReport:
    outcome = await collect(request, scrapers)
    valid, rejected = validate_news(outcome.news)
    new = await repo.insert_new(valid)
    if new:
        background.add_task(notifier, new)              # після відповіді — тобто вже після COMMIT
    ...
```

??? question "Подумай: чому розсилка — фонова задача **після** відповіді, а не просто `await notifier(new)` перед `return`?"
    Дві причини.

    1. **COMMIT.** Сесія запиту комітить зміни, коли ендпоінт завершився (залежність `get_db` у `db.py`, крок 3). Якби розсилка йшла всередині ендпоінта, повідомлення «нова новина!» могло б піти до того, як новина реально збереглася. А якби потім COMMIT упав, людина отримала б посилання на новину, якої в базі немає.
    2. **Час.** Розсилка тисячі чатів з паузою 0.05 с триває близько хвилини. Адмін, який натиснув «зібрати», не повинен чекати на відповідь цю хвилину.

    `BackgroundTasks` з [кроку 4](../04_middleware_redis/background_jobs.md) запускає задачу якраз після відповіді. Через це розсилка мусить мати **свою** сесію бази: сесія запиту на той час уже закрита. Тому `Notifier` відкриває її сам:

    ```python title="news_hub/notify.py (фрагмент)"
    @dataclass
    class Notifier:
        """Розсилка зі своєю сесією бази — для фонових задач API (після відповіді й COMMIT запиту)."""
        bot: Bot
        session_factory: async_sessionmaker[AsyncSession]

        async def __call__(self, news: Sequence[NewNews]) -> NotifyReport:
            async with self.session_factory() as session:
                report = await notify_subscribers(self.bot, SubscriptionRepository(session), news)
                await session.commit()                          # видалені підписки заблокованих чатів
            return report
    ```

Роздавача запускає **кожен** шлях збору:

| Звідки збір | Як запускається розсилка |
|---|---|
| `POST /api/scrape`, `POST /api/sources/{id}/fetch` | `background.add_task(notifier, new)` — після відповіді, тобто вже після COMMIT сесії запиту |
| `POST /api/scrape/jobs`, `POST /api/webhooks/scrape` (крок 8) | `run_scrape_job(..., notifier)`: після COMMIT і інвалідації кешу |
| `/scrape` у боті (адмін) | це `POST /api/scrape` — той самий перший рядок |
| збирач за розкладом | `Collector` викликає той самий `NewsFanout` ([FastAPI: запуск задачі за розкладом без Celery](scheduled_collector.md)) |

Зверни увагу на третій рядок: у боті **немає** свого коду розсилки. `/scrape` — це звичайний клієнт API, і сповіщення надсилає API.

## Зміна 4: розсилка — 403, 429 і ліміти { #notify }

```python title="news_hub/notify.py (фрагмент)"
SEND_PAUSE = 0.05            # секунд між повідомленнями: ~20 за секунду, нижче ліміту Telegram
MAX_NEWS_PER_CHAT = 20


def build_messages(keywords: Sequence[str], news: Sequence[NewNews]) -> list[str]:
    """Новини, що збіглися з будь-яким ключовим словом чату → частини повідомлення (≤ 4096)."""
    found = [item for item in news if any(matches(keyword, item.title) for keyword in keywords)]
    if not found:
        return []
    groups = one_per_event(found)
    lines = [f"🔔 Нові новини за підписками ({esc(', '.join(keywords))}):", ""]
    for lead, others in groups[:MAX_NEWS_PER_CHAT]:
        more = f" <i>(ще {len(others)} {'джерело' if len(others) == 1 else 'джерела'})</i>" if others else ""
        lines.append(f"• {link(lead.url, lead.title)}{more}{about(lead.brief, lead.lead)}")
    if len(groups) > MAX_NEWS_PER_CHAT:
        lines.append(f"… і ще {len(groups) - MAX_NEWS_PER_CHAT}")
    return split_message(lines)
```

Прочитаймо по рядках:

- `found` — новини, де хоч одне слово чату збіглося (`matches`);
- `one_per_event(found)` — та сама подія з кількох сайтів стає **одним** рядком з приміткою «(ще 2 джерела)»;
- `esc` і `link` — заголовки з чужих сайтів ([розділ 2](html_replies.md));
- не більше 20 подій, решта — рядком «… і ще N»;
- `split_message` — частини ≤ 4096.

Сама розсилка:

```python title="news_hub/notify.py (фрагмент)"
async def _send(bot: Bot, chat_id: int, text: str) -> None:
    try:
        await bot.send_message(chat_id, text, disable_web_page_preview=True)
    except TelegramRetryAfter as error:                     # 429: Telegram каже, скільки чекати
        await asyncio.sleep(error.retry_after)
        await bot.send_message(chat_id, text, disable_web_page_preview=True)


async def notify_subscribers(bot: Bot, subscriptions: SubscriptionRepository,
                             news: Sequence[NewNews]) -> NotifyReport:
    """Розсилка після збору. COMMIT (видалення підписок заблокованих чатів) — справа того, хто викликав."""
    report = NotifyReport()
    if not news:
        return report
    for chat_id, keywords in (await subscriptions.by_chat()).items():
        messages = build_messages(keywords, news)
        if not messages:
            continue
        report.chats += 1
        try:
            for text in messages:
                await _send(bot, chat_id, text)
                report.sent += 1
                await asyncio.sleep(SEND_PAUSE)
        except TelegramForbiddenError:
            await subscriptions.remove_chat(chat_id)
            report.blocked.append(chat_id)
            logger.info("чат %s заблокував бота — підписки видалено", chat_id)
        except TelegramAPIError as error:
            report.failed[chat_id] = f"{type(error).__name__}: {error}"
            logger.warning("сповіщення в чат %s не надіслано: %s", chat_id, error)
    logger.info("сповіщення: чатів %s, повідомлень %s, заблокували %s, помилок %s",
                report.chats, report.sent, len(report.blocked), len(report.failed))
    return report
```

Чотири відповіді Telegram — чотири різні дії:

- **`200`** — `report.sent += 1`, пауза `SEND_PAUSE` (0.05 с);
- **`429 Too Many Requests`** з `retry_after` (`TelegramRetryAfter`) — чекаємо `error.retry_after` секунд і пробуємо ще раз (один раз);
- **`403 Forbidden: bot was blocked by the user`** (`TelegramForbiddenError`) — `remove_chat(chat_id)`;
- **інша помилка Bot API** (`TelegramAPIError`) — у `report.failed`, розсилка решті триває.

??? question "Подумай: людина заблокувала бота. Що буде, якщо просто записати помилку в журнал і йти далі, як робив стартовий шаблон (`except Exception: logger.warning`)?"
    Кожен збір знову й знову стукатиме в чат, який ніколи не відповість. Через рік таких чатів — тисячі, і кожна розсилка витрачає хвилини на запити, які завідомо впадуть. Гірше: Telegram бачить, що бот масово пише тим, хто його заблокував, і це схоже на спам.

    `403` — це не тимчасова помилка, а рішення людини. Правильна відповідь — поважати його: прибрати підписки. Якщо людина повернеться і напише `/subscribe` знову, підписка з'явиться заново.

??? question "Подумай: а чому на `429` лише одна повторна спроба, а не цикл «поки не вийде»?"
    `429` означає «ти надсилаєш забагато». Telegram каже, скільки чекати, і ми чекаємо. Але якщо після очікування знову `429`, значить, щось не так у ширшому сенсі: інший процес теж розсилає, або ліміт став суворішим. Нескінченний цикл міг би «зависнути» на одному чаті назавжди. Одна спроба → далі помилка йде в `report.failed`, а решта чатів отримують свої повідомлення.

Покроково — збір знімка (168 новин), три підписники, чат 3003 заблокував бота. Ті самі дані, що в `notify_demo.py` і тестах `test_notify.py`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["збір: POST /api/scrape (snapshot)"]
        direction LR
        s1["validate_news<br>168 з 168"] --> s2["insert_new<br>RETURNING 168 нових"] --> s3["COMMIT<br>відповідь 200"]
    end
    subgraph S2 ["фонова задача: NewsFanout → Notifier"]
        direction LR
        c1["1001: зеленськ"] ~~~ c2["2002: погода"] ~~~ c3["3003: зеленськ, україн"]
    end
    subgraph S3 ["збіги й надсилання"]
        direction LR
        d1{"1001:<br>є збіги?"} -- так --> d2["sendMessage → 200"]
        d3{"2002:<br>є збіги?"} -- ні --> d4["нічого"]
        d5{"3003:<br>є збіги?"} -- так --> d6["sendMessage → 403<br>blocked"] --> d7["remove_chat(3003)"]
    end
    subgraph S4 ["повторний збір тих самих новин"]
        direction LR
        e1["insert_new → []"] --> e2["розсилки немає"]
    end
    S1 --> S2 --> S3 --> S4

    class s1,s2,c1,c2,c3,d4,e1 step
    class s3,d2,e2 success
    class d1,d3,d5 decision
    class d6 error
    class d7 warning
```

## Результат: розсилка через API { #result }

Продовження `notify_demo.py`: чат 3003 заблокував бота, потім адмін двічі робить `POST /api/scrape` зі знімком:

```text
--- 3. два збори знімка; 3003 заблокував бота
збір 1: news_saved=168 {1001: 1, 2002: 0, 3003: 0}
збір 2: news_saved=0 {1001: 1, 2002: 0, 3003: 0}
помилки sendMessage: [('3003', 'Forbidden: bot was blocked by the user')]
підписки 1001 після: [{'id': 1, 'keyword': 'зеленськ'}]
підписки 3003 після: []
```

Журнал API того самого запуску:

```text
11:34:09 INFO news_hub: 6d0e4e2a POST /api/scrape → 200 49.6 ms
11:34:10 INFO news_hub: чат 3003 заблокував бота — підписки видалено
11:34:10 INFO news_hub: сповіщення: чатів 2, повідомлень 1, заблокували 1, помилок 0
11:34:10 INFO news_hub: теми: 0 тем зі збігами, повідомлень 0, питань моделі 0
11:34:10 INFO news_hub: 79c54d43 POST /api/scrape → 200 31.7 ms
```

Що тут видно:

- **Порядок рядків журналу показує `BackgroundTasks` у дії:** відповідь `POST /api/scrape → 200` записана **до** розсилки.
- «чатів 2» — збіги були в 1001 і 3003; у знімку немає слова «погода».
- Підписки 3003 видалено, 1001 — на місці.
- Повторний збір: `news_saved=0`, і 1001 досі має **одне** сповіщення.
- Рядок «теми: …» — третій крок `NewsFanout` (підписки на теми своїми словами); тем у цьому прикладі немає.

Що прийшло в чат 1001 (перші рядки):

```text
--- 4. що прийшло в чат 1001 (перші 4 рядки)
🔔 Нові новини за підписками (зеленськ):

• <a href="https://www.rbc.ua/rus/news/putina-obrazilisya-dozvil-zelenskogo-provesti-1778272356.html">У Путіна образилися на дозвіл Зеленського провести парад 9 травня</a>
• <a href="https://www.rbc.ua/rus/news/zelenskiy-dozvoliv-provedennya-paradu-moskvi-1778265521.html">Зеленський дозволив проведення параду в Москві 9 травня</a>
рядків з новинами: 11 | символів: 1994
```

**429 і багато збігів.** Друга частина прикладу — нові підписники: 4004 підписаний на `в`, `у`, `на`, `і`, 5005 — на `зеленськ`, а двійнику сказано `twin.retry_after = 1`:

```text
--- 5. 429: виклики sendMessage по черзі
['ok', 'ok', 'ok', 'ok', 'ok', 'Too Many Requests: retry after 1', 'ok', 'ok']
--- 6. багато збігів (в, у, на, і), MAX_NEWS_PER_CHAT = 20
повідомлень: 1 | рядків з новинами: 20 | останній рядок: … і ще 50
```

Перші п'ять `ok` — відповіді бота на `/subscribe`. Далі перше сповіщення отримало `429`, розсилка почекала секунду і надіслала його ще раз (`ok`), а потім — друге сповіщення (`ok`). Слова `в`, `у`, `на`, `і` збігаються з десятками подій, але людина отримала **одне** повідомлення з 20 рядками і примітку «… і ще 50».

Тести того самого:

```python title="tests/integration/test_notify.py (фрагмент)"
async def test_retry_after_429(bot_api: httpx.AsyncClient, twin: TelegramTwin) -> None:
    await subscribe(1001, "зеленськ")
    twin.retry_after = 1                                                # перший sendMessage → 429, retry_after=1
    await bot_api.post("/api/scrape", json={"source": "snapshot"})
    sends = [params for method, params in twin.calls if method == "sendMessage"]
    assert [p.get("error", "ok")[:17] for p in sends] == ["Too Many Requests", "ok"]
    assert len(twin.sent(1001)) == 1
```

`test_many_matches_split_into_valid_messages` піднімає `MAX_NEWS_PER_CHAT` до 200: тоді `build_messages` віддає кілька частин, кожна ≤ 4096, і двійник прийняв усі. `test_background_job_notifies_too` перевіряє той самий результат для фонового збору `POST /api/scrape/jobs`, а `test_without_bot_nothing_breaks` — що без `BOT_TOKEN` збір працює як у кроці 8.

```text
$ pytest -q tests/integration/test_notify.py
6 passed in 4.69s
```

## Звідки взялося { #origin }

Основа — розсилка зі стартового шаблону бекенду бота (`workers/notifications.py`): `while True` → вибірка з бази → `bot.send_message` кожному → `except Exception: logger.warning`. Що змінилося:

- **окремий `while True` + `sleep(3600)`, вибірка з бази щогодини** → виклик **після збору**, з новинами, які щойно з'явились у базі (`insert_new`): повторний збір нікого не сповіщає вдруге;
- **по повідомленню на кожен запис** → одне повідомлення на чат з усіма збігами (частини ≤ 4096, не більше 20 подій);
- **`except Exception: logger.warning`** → `403` прибирає підписки чату, `429` чекає `retry_after` і повторює, інші помилки йдуть у звіт, а решта розсилки триває;
- **підписка — тариф користувача** → підписка — пара «чат + слово», `UniqueConstraint`;
- **бот сам ходив у базу** → підписки — через API з роллю `bot`, сповіщення надсилає API.

Поглиблено: Telegram — [ліміти розсилки](https://core.telegram.org/bots/faq#my-bot-is-hitting-limits-how-do-i-avoid-this); aiogram — [винятки](https://docs.aiogram.dev/en/latest/api/exceptions.html).

## Правило { #rule }

!!! tip "Правило"
    Сповіщай про те, що **щойно** змінилось (`RETURNING` вставлених рядків), а не про те, що лежить у базі: тоді повторний збір нікого не турбує вдруге. Розсилку запускай після COMMIT, а відповіді Telegram обробляй за кодом: `429` — почекай `retry_after`, `403` — прибери підписки, решта — у звіт, не зупиняючи розсилку іншим. Особисті дані чату відкривай лише ролі, яка діє від імені чату.

## Підсумок { #summary }

1. **Таблиця `subscriptions`**: `BigInteger` для `chat_id`, `UniqueConstraint` проти дублікатів.
2. **Ендпоінти з `BotDep`**: анонім — `401`, адмін — `403`, бот — `200`/`201`.
3. **`matches`** — за початком слова: «бюджет» знаходить «бюджету», але не «наддбюджетні».
4. **`insert_new`** повертає лише вставлені рядки — мітка «що нове» від бази, а не від годинника.
5. **`NewsFanout`** після кожного збору, фоновою задачею зі своєю сесією.
6. **403** → прибрати підписки, **429** → почекати `retry_after` і повторити один раз.

## Довідка { #reference }

| Відповідь Telegram | Виняток aiogram | Що робимо |
|---|---|---|
| `200` | — | `report.sent += 1`, пауза `SEND_PAUSE` (0.05 с) |
| `429 Too Many Requests` з `retry_after` | `TelegramRetryAfter` | чекаємо `error.retry_after` секунд і пробуємо ще раз (один раз) |
| `403 Forbidden: bot was blocked by the user` | `TelegramForbiddenError` | `remove_chat(chat_id)` |
| інша помилка Bot API | `TelegramAPIError` | у `report.failed`, розсилка решті триває |

| Хто питає `/api/subscriptions/{chat_id}` | Відповідь |
|---|---|
| без токена | `401` |
| токен ролі `admin` | `403 лише для Telegram-бота` |
| токен ролі `bot` | `200` |

## Перевір себе { #check }

1. Чому повторний збір тих самих новин не надсилає сповіщень?
2. Розсилка впала посередині (Telegram недоступний). Чи пропадуть зібрані новини?
3. Чому `Notifier` відкриває свою сесію бази, а не бере сесію запиту?

??? success "Відповіді"

    1. `insert_new` повертає лише рядки, які база справді вставила. Дублікати `ON CONFLICT DO NOTHING` пропускає, тож список нових — порожній.
    2. Ні. Розсилка — фонова задача **після** відповіді й COMMIT: новини вже в базі. Помилки Telegram потрапляють у `report.failed` і журнал.
    3. Бо фонова задача виконується після відповіді, коли сесія запиту вже закрита. Свою сесію треба ще й закомітити: видалені підписки заблокованих чатів.

**Далі:** [FastAPI: запуск задачі за розкладом без Celery](scheduled_collector.md) — новини, а з ними й сповіщення, з'являються самі, без адміна.
