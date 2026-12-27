---
title: "Mock у Python: patch, side_effect і чим fake кращий"
description: "Mock у Python на прикладах: unittest.mock, patch там, де ім'я використовують, side_effect, autospec, різниця між mock, stub, spy і fake."
---

# Mock у Python: patch, side_effect і чим fake кращий

**Коротко.** Mock підміняє справжню залежність, наприклад пошту, і записує виклики. `patch` заміняє ім'я в тому модулі, де його **використовують**, а не де оголосили. Mock перевіряє, що функцію викликали, а fake – це проста робоча заміна, з якою тест перевіряє результат, тому він рідше ламається.

> **Що ти винесеш з цього розділу.** Спершу ти протестуєш розсилку дайджесту «як є» — зі справжньою поштою — і побачиш, чому так не можна. Потім зробиш підміну вручну: передаси функції замість поштового сервера власний маленький клас, а ще один клас лише записуватиме виклики. Ці два саморобні класи — і є дві головні ідеї: **фейк** і **мок**. Далі `unittest.mock` зробить те саме без ручного коду: `Mock`, `side_effect`, `patch`, `autospec`. Ти навчишся розрізняти п'ять видів підмін, підміняти ім'я там, де його шукає код, і вирішувати, коли мок шкодить, а фейк кращий.
>
> Код: [`examples/testing`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing) — [`newsapp/digest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/newsapp/digest.py), [`newsapp/alerts.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/newsapp/alerts.py), [`tests/test_doubles.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/test_doubles.py), [`tests/fakes.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/fakes.py), [`demos/plain_doubles.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/plain_doubles.py), [`demos/mock_basics.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/mock_basics.py). Час і `id` об'єктів залежать від машини.
>
> **Як читати.** У розділі є питання «Подумай». Спершу дай відповідь сам, хоч навмання, і лише потім розгорни підказку.

## Історія: тест, що розіслав листи { #story }

Коли Дмитро публікує новину, підписники News Hub отримують дайджест поштою. Він пише тест розсилки: двоє підписників, одна новина, перевірити звіт «кому надіслано». Тест викликає справжню функцію, функція — справжній SMTP-сервер.

На ноутбуці Дмитра поштового сервера немає, і тест кожного разу червоний: «з'єднання відхилено». На тестовому сервері, який він орендує, пошта є — і там тест зелений. Через тиждень Дмитрові пишуть двоє — мама Олена і Тарас: «Що за дивний лист "Дайджест новин: 1" приходить мені щоранку?» Адреси в тесті були справжні.

??? question "Подумай: що саме не так із цим тестом? Знайди щонайменше три проблеми."
    1. **Результат залежить від чужого сервера.** Немає пошти — тест червоний, хоча код правильний. Є пошта — тест зелений, хоча нічого не перевіряє, крім «сервер відповів».
    2. **Наслідки в реальному світі.** Тест надіслав справжні листи справжнім людям. З платіжним API він міг би списати гроші, з LLM — витратити бюджет на виклики.
    3. **Не видно, що надіслано.** Звіт каже «надіслано», але який був текст листа і тема — тест не знає: лист пішов у мережу.
    4. **Неможливо перевірити збої.** Як перевірити, що один недоступний підписник не зупиняє розсилку іншим? Попросити поштовий сервер «впасти саме на Тарасі» не вийде.

    Пошта — **межа системи**: місце, де наш код говорить із зовнішнім світом. У тесті таку межу замінюють чимось керованим.

## Спершу — простий Python { #plain-python }

Як замінити пошту без жодних бібліотек? Спершу подивимось на функцію, яка сама ходить у мережу, а потім перепишемо її так, щоб відправник приходив **параметром**:

```python title="demos/plain_doubles.py (фрагмент)"
# 1. Функція сама ходить у мережу
def send_digest_smtp(subscribers: list[str], titles: list[str]) -> dict[str, list[str]]:
    report: dict[str, list[str]] = {"sent": [], "failed": []}
    for email in subscribers:
        message = EmailMessage()
        message["To"], message["Subject"] = email, f"Дайджест новин: {len(titles)}"
        message.set_content("\n".join(f"• {t}" for t in titles))
        try:
            with smtplib.SMTP("127.0.0.1", 2525, timeout=5) as smtp:
                smtp.send_message(message)
        except ConnectionError:
            report["failed"].append(email)
        else:
            report["sent"].append(email)
    return report


# 2. Відправник приходить параметром
def send_digest(subscribers: list[str], titles: list[str], mailer) -> dict[str, list[str]]:
    report: dict[str, list[str]] = {"sent": [], "failed": []}
    body = "\n".join(f"• {t}" for t in titles)
    for email in subscribers:
        try:
            mailer.send(email, subject=f"Дайджест новин: {len(titles)}", body=body)
        except ConnectionError:
            report["failed"].append(email)
        else:
            report["sent"].append(email)
    return report
```

Друга версія не знає, **хто** надсилає листи: вона лише викликає `mailer.send(...)`. Отже, у тесті можна передати будь-який об'єкт з методом `send`. Напишемо два таких об'єкти власноруч:

```python title="demos/plain_doubles.py (фрагмент)"
class InMemoryMailer:
    """Саморобна підміна: листи — у списку, адреси з down «не відповідають»."""

    def __init__(self, down: set[str] | None = None) -> None:
        self.outbox: list[tuple[str, str, str]] = []
        self.down = down or set()

    def send(self, to: str, subject: str, body: str) -> str:
        if to in self.down:
            raise ConnectionError(f"{to}: сервер не відповідає")
        self.outbox.append((to, subject, body))
        return f"id-{len(self.outbox)}"


class CallRecorder:
    """Саморобний «мок»: нічого не робить, лише записує, як його викликали."""

    def __init__(self) -> None:
        self.calls: list[tuple[tuple, dict]] = []

    def send(self, *args, **kwargs) -> str:
        self.calls.append((args, kwargs))
        return "id-1"
```

??? question "Подумай: на цій машині SMTP-сервера на `127.0.0.1:2525` немає. Що поверне `send_digest_smtp` для двох підписників? А `send_digest` з `InMemoryMailer(down={"taras@example.com"})`?"
    ```text
    $ python demos/plain_doubles.py
    1. справжня пошта
       {'sent': [], 'failed': ['olena@example.com', 'taras@example.com']}
       час: 0.011 с; що було в листі — невідомо
    2. саморобний фейк
       {'sent': ['olena@example.com'], 'failed': ['taras@example.com']}
       outbox: [('olena@example.com', 'Дайджест новин: 2', '• Перша\n• Друга')]
    3. саморобний записувач викликів
       calls: [(('olena@example.com',), {'subject': 'Дайджест новин: 1', 'body': '• Новина'})]
    ```

    Справжня пошта: обидва листи «не дійшли» — через відсутній сервер, а не через помилку в коді. На іншій машині результат був би іншим. Саморобна підміна: Олена отримала лист, Тарас — ні, рівно як ми й задумали, і видно **текст** листа. Записувач показує, з якими аргументами функція викликала `send`.

??? question "Подумай: `InMemoryMailer` і `CallRecorder` — обидва підміни. Чим відрізняється те, що можна перевірити з кожним?"
    `InMemoryMailer` має **стан і правила**: листи складаються в `outbox`, а адреси з `down` «падають». Тест перевіряє **результат** — що опинилося в скриньці. Це **фейк**.

    `CallRecorder` нічого не вміє, лише записує **виклики**. Тест перевіряє, **як** код скористався залежністю: який метод, з якими аргументами. Це **мок**.

    Обидва ми написали вручну, і це вже незручно: для кожної межі — свій клас, для кожного способу «впасти» — новий атрибут, для кожного методу — запис викликів. Саме це автоматизує `unittest.mock`.

## Проблема { #problem }

Справжня відправка ходить по мережі до SMTP-сервера: тест з нею повільний, залежить від мережі й чужого сервера, а в гіршому разі розсилає листи справжнім людям. Те саме з HTTP-запитами до чужих сайтів, LLM API (кожен виклик коштує грошей), Telegram, поточним часом і випадковістю. Такі залежності — **межі системи** — у тестах замінюють.

Але підміну легко перестаратися. Тест, у якому замінено все, перевіряє не поведінку, а те, **як** код написано: він зелений, навіть коли справжні частини одна з одною не стикуються, і червоніє від кожного рефакторингу. Ця сторінка — про види підмін (test doubles), інструменти `unittest.mock` і вибір між моком і фейком.

## Як це вирішує `unittest.mock` { #solution }

У стандартній бібліотеці Python є модуль `unittest.mock`. Він бере на себе ручну роботу простого скрипта:

| Біль саморобних підмін | Що дає `unittest.mock` |
|---|---|
| для кожної межі — свій клас із записом викликів | `mock.Mock()` має **будь-який** метод і записує кожен виклик |
| перевірку викликів пишемо вручну (`calls[0][1]["subject"]`) | `assert_called_once_with(...)` — з повідомленням про різницю |
| щоб «впасти», треба додавати атрибути (`down`) | `side_effect = ConnectionError(...)` або список відповідей |
| функція сама імпортує залежність — параметра немає | `mock.patch("модуль.ім'я")` тимчасово підміняє ім'я в модулі |
| саморобний клас не перевіряє, чи правильні аргументи | `create_autospec` звіряє кожен виклик з підписом справжнього класу |

Фейки (`FakeMailer`) і далі пишуть руками — у них правила предметної області. А моки для них ніхто не пише: їх дає `Mock`.

## Ментальна модель { #mental-model }

Залежність потрапляє в код одним із двох шляхів, і від цього залежить, як її підмінити:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    D["send_digest(subscribers,<br>titles, mailer)"] --> M{"mailer —<br>параметр"}
    M -- "у продакшені" --> R1["SmtpMailer<br>мережа"]
    M -- "у тесті" --> F1["FakeMailer, Mock<br>передати аргументом"]
    A["alert_editor(title)"] --> I{"send_email —<br>ім'я в модулі alerts"}
    I -- "у продакшені" --> R2["newsapp.mail.send_email<br>мережа"]
    I -- "у тесті" --> P["mock.patch(<br>'newsapp.alerts.send_email')"]

    class D,A step
    class M,I decision
    class R1,R2 warning
    class F1,P success
```

- **Залежність параметром** (`mailer`) — підміну просто передають аргументом, як ми й зробили в простому скрипті. Це **впровадження залежностей** (dependency injection): функція не вирішує сама, куди слати, — їй це дають. У FastAPI ту саму роль грає `Depends` і `app.dependency_overrides` ([Тестування FastAPI](testing_fastapi.md#overrides)).
- **Залежність імпортом** (`from .mail import send_email`) — параметра немає, тож підміняють ім'я в модулі, де його **шукає** код: `mock.patch("newsapp.alerts.send_email")`.

Код, який легко тестувати, майже завжди має й кращу архітектуру: чіткі межі, малі частини, явні залежності.

Види підмін (терміни Джерарда Месароша, «xUnit Test Patterns»). Побутова аналогія — зйомки фільму: **dummy** — манекен у масовці, лише займає місце; **stub** — актор, що вивчив одну репліку; **mock** — помічник режисера, що записує кожну дію актора; **spy** — справжній актор із прихованою камерою; **fake** — каскадер, що справді стрибає, але з меншої висоти.

| Вид | Що робить | Що перевіряє тест | У прикладі |
|---|---|---|---|
| **dummy** | лише заповнює параметр; не має використовуватися | нічого | `mock.Mock(spec=[])` |
| **stub** | дає готову відповідь | результат коду, що тестується | клас `AlwaysOk` |
| **mock** | записує виклики | **як** код скористався залежністю | `mock.Mock()` + `assert_called_once_with` |
| **spy** | справжня поведінка + запис викликів | і результат, і виклики | `mock.Mock(wraps=fake)` |
| **fake** | робоча спрощена реалізація зі станом | результат і стан фейку | `FakeMailer`, SQLite, fakeredis |

У `unittest.mock` усі вони будуються з одного класу `Mock`; назва описує **роль** у тесті, а не клас. Наш `CallRecorder` — мок, `InMemoryMailer` — фейк.

## Код, який підміняємо { #code }

```python title="newsapp/digest.py (фрагмент)"
def send_digest(subscribers: list[str], titles: list[str], mailer: Mailer) -> dict[str, list[str]]:
    """Лист кожному підписнику; збій одного не зупиняє інших. Немає новин — листів немає."""
    report: dict[str, list[str]] = {"sent": [], "failed": []}
    if not titles:
        return report
    body = "\n".join(f"• {title}" for title in titles)
    for email in subscribers:
        try:
            mailer.send(email, subject=f"Дайджест новин: {len(titles)}", body=body)
        except ConnectionError:
            report["failed"].append(email)
        else:
            report["sent"].append(email)
    return report
```

Це та сама функція, що й у скрипті, з однією новою вимогою: немає новин — листів немає. `Mailer` — `Protocol` з одним методом `send(to, subject, body) -> str`; справжня реалізація — `SmtpMailer` у [`newsapp/mail.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/newsapp/mail.py). Що треба перевірити: лист кожному, текст листа, збій одного не зупиняє інших, без новин листів немає.

## Dummy і stub { #dummy-stub }

```python title="tests/test_doubles.py (фрагмент)"
def test_dummy_is_never_touched() -> None:
    """Dummy — лише щоб заповнити параметр. spec=[]: будь-яке звернення до атрибута — AttributeError."""
    assert send_digest(READERS, [], mailer=mock.Mock(spec=[])) == {"sent": [], "failed": []}


def test_stub_gives_canned_answer() -> None:
    """Stub — готова відповідь; що з ним робили, тест не питає."""
    class AlwaysOk:
        def send(self, to: str, subject: str, body: str) -> str:
            return "id-1"

    assert send_digest(READERS, ["Новина"], AlwaysOk())["sent"] == READERS
```

??? question "Подумай: у першому тесті список новин порожній. Навіщо тоді взагалі передавати `mailer`, і чому саме `Mock(spec=[])`?"
    Параметр обов'язковий, тож щось передати треба. А вимога «без новин листів немає» означає, що до `mailer` функція торкатися **не повинна**. `mock.Mock(spec=[])` — суворий dummy: у нього немає жодного атрибута, тож якби `send_digest` без новин усе-таки звернувся до `mailer.send`, тест упав би з `AttributeError`. Звичайний `None` замість dummy впаде так само, але тип-чекер його не пропустить.

## Mock: запис викликів { #mock }

`mock.Mock()` — це наш `CallRecorder`, але універсальний: об'єкт, у якого є **будь-який** атрибут і метод. Він приймає будь-які аргументи й запам'ятовує кожен виклик:

```python title="demos/mock_basics.py (фрагмент)"
mailer = mock.Mock()
print("  ", send_digest(["olena@example.com", "taras@example.com"], ["Новина"], mailer))
print("   call_count:", mailer.send.call_count)
print("   call_args: ", mailer.send.call_args)
print("   return_value:", mailer.send.return_value)

mailer.send.side_effect = ConnectionError("таймаут")
print("  ", send_digest(["olena@example.com"], ["Новина"], mailer))
```

??? question "Подумай: метод `send` у `Mock()` ніхто не визначав. Що поверне `send_digest`? І що буде у `call_args` — перший виклик чи останній?"
    ```text
    $ python demos/mock_basics.py
    1. Mock приймає будь-який виклик і запам'ятовує його
       {'sent': ['olena@example.com', 'taras@example.com'], 'failed': []}
       call_count: 2
       call_args:  call('taras@example.com', subject='Дайджест новин: 1', body='• Новина')
       return_value: <Mock name='mock.send()' id='136441814067216'>
    2. side_effect = виняток
       {'sent': [], 'failed': ['olena@example.com']}
    ```

    `mailer.send` з'явився в момент першого звернення — `Mock` створює атрибути на льоту. Виклик не кинув винятку, тож обидва листи «надіслано». `call_args` — **останній** виклик (Тарас); усі виклики — у `call_args_list`. Повертає виклик новий `Mock`, якщо `return_value` не задано. А `side_effect = ConnectionError(...)` змусив кожен виклик кидати виняток — і Олена потрапила у `failed`.

| Атрибут / метод | Що означає |
|---|---|
| `return_value` | що повертає виклик; за замовчуванням — новий `Mock` |
| `side_effect = виняток` | виклик кидає виняток |
| `side_effect = [a, b, …]` | кожен виклик бере наступний елемент; виняток у списку — кидається |
| `side_effect = функція` | виклик передається у функцію, її результат — відповідь |
| `called`, `call_count`, `call_args`, `call_args_list` | що з моком робили |
| `assert_called_once_with(...)`, `assert_any_call(...)`, `assert_not_called()` | перевірка викликів з повідомленням про різницю |
| `mock.ANY` | дорівнює будь-чому: `assert_called_once_with(URL, timeout=mock.ANY)` |
| `MagicMock` | `Mock` + «магічні» методи: `__len__`, `__iter__`, `__enter__`/`__exit__`, `__aenter__`/`__aexit__` |
| `AsyncMock` | метод, який треба `await`; `MagicMock` дає його для `__aenter__` сам |

У тестах ті самі можливості виглядають так:

```python title="tests/test_doubles.py (фрагмент)"
def test_mock_records_calls() -> None:
    mailer = mock.Mock()
    send_digest(["olena@example.com"], ["Перша", "Друга"], mailer)
    mailer.send.assert_called_once_with("olena@example.com", subject="Дайджест новин: 2", body="• Перша\n• Друга")


def test_side_effect_sequence() -> None:
    """side_effect — список: перший виклик кидає виняток, другий повертає значення."""
    mailer = mock.Mock()
    mailer.send.side_effect = [ConnectionError("таймаут"), "id-2"]
    assert send_digest(READERS, ["Новина"], mailer) == {"sent": READERS[1:], "failed": READERS[:1]}
    assert mailer.send.call_count == 2
```

`side_effect` — головний інструмент мока: він відтворює те, чого справжня залежність на замовлення не зробить (тайм-аут, обрив, 403 на другому запиті). У простому скрипті для цього довелося вбудувати у фейк атрибут `down`; тут — один рядок. Мок мережі з `MagicMock`, `AsyncMock` і `async with` — у [кроці 5, «Мок aiohttp»](../tutorials/05_api_testing/mock_network.md#mock-session).

`assert_called_once_with` перевіряє аргументи **так, як їх передали**: виклик `send(email, subject=..., body=...)` не дорівнює `send(email, ..., ...)` позиційно. Тест на мок прив'язаний до форми виклику — це ціна, про яку [нижче](#when-mock-hurts).

## Spy і fake { #spy-fake }

Фейк прикладу — це наш `InMemoryMailer`, перенесений у тестовий модуль:

```python title="tests/fakes.py"
class FakeMailer:
    """Пошта в пам'яті: листи — у outbox; адреси з `down` «не відповідають» (ConnectionError)."""

    def __init__(self, down: set[str] | None = None) -> None:
        self.outbox: list[tuple[str, str, str]] = []
        self.down = down or set()

    def send(self, to: str, subject: str, body: str) -> str:
        if to in self.down:
            raise ConnectionError(f"{to}: сервер не відповідає")
        self.outbox.append((to, subject, body))
        return f"fake-{len(self.outbox)}"

    def sent_to(self) -> list[str]:
        return [to for to, _, _ in self.outbox]
```

```python title="tests/test_doubles.py (фрагмент)"
def test_spy_wraps_real_object() -> None:
    """Spy — справжня поведінка (тут — фейку) плюс запис викликів."""
    fake = FakeMailer()
    spy = mock.Mock(wraps=fake)
    send_digest(READERS, ["Новина"], spy)
    assert fake.sent_to() == READERS                          # листи справді «пішли»
    assert [c.args[0] for c in spy.send.call_args_list] == READERS


def test_fake_has_state_and_rules() -> None:
    """Fake — робоча спрощена реалізація: пам'ятає листи, уміє «падати» для окремих адрес."""
    fake = FakeMailer(down={"taras@example.com"})
    report = send_digest(READERS, ["Новина"], fake)
    assert report == {"sent": ["olena@example.com"], "failed": ["taras@example.com"]}
    assert fake.outbox == [("olena@example.com", "Дайджест новин: 1", "• Новина")]
```

`mock.Mock(wraps=fake)` — шпигун: кожен виклик він записує, а потім передає справжньому об'єкту. Тож листи і «пішли» у фейк, і записані в шпигуні.

??? question "Подумай: хтось переписав `send_digest` так, що `subject` передається позиційно: `mailer.send(email, f"Дайджест…", body)`. Листи ті самі. Який із двох тестів почервоніє — на мок (`assert_called_once_with(..., subject=...)`) чи на фейк (`fake.outbox == [...]`)?"
    Тест на мок: `call("olena@…", "Дайджест…", "• …")` не дорівнює `call("olena@…", subject="Дайджест…", body="• …")`. Тест на фейк лишиться зеленим: у `outbox` ті самі три значення. Поведінка не змінилася, а тест на мок упав — він перевіряв **форму виклику**, а не результат.

Фейк перевіряє **результат** — що опинилося в «скриньці», — а не форму виклику.

## Коли мок шкодить, а фейк кращий { #when-mock-hurts }

| | Mock | Fake |
|---|---|---|
| що перевіряє | взаємодію: який метод, з якими аргументами | стан і результат |
| рефакторинг без зміни поведінки | часто ламає тест | тест лишається зеленим |
| залежність зі станом (сховище, черга, пошта) | сценарій розписується викликами | стан — у фейку |
| рідкісні збої (тайм-аут, 403 на другому запиті) | `side_effect` — одним рядком | треба вбудувати правило у фейк |
| написати | нуль коду | клас, який теж треба підтримувати |
| брехня | мок прийме будь-який виклик ([нижче](#autospec)) | фейк може розійтися зі справжнім |

!!! warning "Мокай межі, не власний код"
    Мокати варто **межі системи**: мережу, пошту, платежі, LLM, час, випадковість. Якщо мокати власні функції (парсер, модель, репозиторій), тест перевіряє не поведінку, а те, як код розкладено по функціях: будь-який рефакторинг ламає тести, хоча програма працює. А тест, у якому замокано все, проходить, навіть коли справжні частини одна з одною не стикуються.

Фейк, у свою чергу, теж спрощує: SQLite пропускає те, що PostgreSQL відхиляє ([Тести з базою даних](test_databases.md#sqlite-vs-postgres)), fakeredis не показує гонок ([крок 5, «Межа фейку»](../tutorials/05_api_testing/fake_server.md#fakeredis-limit)). Тому поруч зі швидким фейком потрібен хоча б один прогін на справжній залежності. Схема вибору «справжнє — фейк — мок — справжній сервер» — у [кроці 5, «Як обрати підміну»](../tutorials/05_api_testing/fake_server.md#choose).

## `patch`: підміна імені в модулі { #patch }

Не весь код приймає залежності параметром. Повідомлення редактору про термінову новину імпортує відправника напряму:

```python title="newsapp/alerts.py"
from .mail import send_email

EDITOR = "editor@example.com"


def alert_editor(title: str) -> str:
    """Термінова новина → лист редактору. Повертає id листа."""
    return send_email(EDITOR, subject="Терміново", body=title)
```

??? question "Подумай: у `alert_editor` немає параметра `mailer`. Як без бібліотек змусити її не ходити в мережу?"
    Замінити ім'я `send_email` у модулі `alerts` власною функцією, а після тесту повернути оригінал:

    ```python
    original = alerts.send_email
    alerts.send_email = lambda to, subject, body: "id-7"
    try:
        assert alerts.alert_editor("Уряд ухвалив бюджет") == "id-7"
    finally:
        alerts.send_email = original
    ```

    Модуль — теж об'єкт, а його імена — атрибути, тож їх можна замінювати. Але `try/finally` знову ручний, а запис викликів — знову саморобний. `mock.patch` робить усе це одним рядком.

`mock.patch("модуль.ім'я")` тимчасово кладе мок на місце імені і повертає оригінал після `with` (чи після тесту, якщо це декоратор):

```python title="tests/test_doubles.py (фрагмент)"
def test_patch_where_used() -> None:
    """alerts.py робить `from .mail import send_email` — патчимо ім'я в alerts, а не в mail."""
    with mock.patch("newsapp.alerts.send_email", return_value="id-7") as fake_send:
        assert alerts.alert_editor("Уряд ухвалив бюджет") == "id-7"
    fake_send.assert_called_once_with("editor@example.com", subject="Терміново", body="Уряд ухвалив бюджет")
```

### Patch where used { #where-to-patch }

Функцію `send_email` визначено в модулі `newsapp.mail`. Здається логічним патчити саме там:

```python title="demos/test_wrong_patch.py"
def test_patch_where_defined() -> None:
    with mock.patch("newsapp.mail.send_email", return_value="id-7"):
        assert alerts.alert_editor("Уряд ухвалив бюджет") == "id-7"
```

??? question "Подумай: чи отримає `alert_editor` мок? Згадай, що робить рядок `from .mail import send_email`."
    Ні. Тест викликав справжню `send_email` і спробував з'єднатися з SMTP-сервером:

    ```text
    $ pytest -q demos/test_wrong_patch.py
    newsapp/alerts.py:9: in alert_editor
    newsapp/mail.py:33: in send_email
    newsapp/mail.py:26: in send
    E               ConnectionRefusedError: [Errno 111] Connection refused
    1 failed in 0.55s
    ```

    Рядок `from .mail import send_email` під час імпорту створив у модулі `newsapp.alerts` **власне** ім'я `send_email`, що вказує на ту саму функцію. Як дві наліпки на одній коробці. Патч `newsapp.mail.send_email` переклеїв наліпку в `mail`, а `alert_editor` читає наліпку в `alerts` — і там досі справжня функція.

Головне правило: підміняти ім'я там, де його **шукає** код, а не там, де функцію визначено. Тут сервера немає, і тест упав. Гірше, коли сервер є: тест зелений і надсилає справжній лист — як в історії на початку сторінки.

| Як імпортовано в `alerts.py` | Що патчити |
|---|---|
| `from .mail import send_email` | `newsapp.alerts.send_email` |
| `from . import mail` → `mail.send_email(...)` | `newsapp.mail.send_email` (шукається в `mail` під час виклику) |
| `import smtplib` → `smtplib.SMTP(...)` | `smtplib.SMTP` або `newsapp.mail.smtplib.SMTP` — той самий об'єкт модуля |

Розбір того самого правила на мережі News Hub, з діаграмою імен, — [крок 5, «patch where used»](../tutorials/05_api_testing/mock_network.md#patch-where-used).

### Форми `patch` { #patch-forms }

```python title="tests/test_doubles.py (фрагмент)"
@mock.patch.object(alerts, "EDITOR", "night-editor@example.com")
@mock.patch("newsapp.alerts.send_email")
def test_patch_as_decorator(fake_send: mock.Mock) -> None:
    """Декоратори застосовуються знизу вгору; patch.object з новим значенням аргумент не додає."""
    alerts.alert_editor("Вночі")
    assert fake_send.call_args.args == ("night-editor@example.com",)
```

| Форма | Коли |
|---|---|
| `with mock.patch("a.b") as m:` | підміна на кілька рядків тесту |
| `@mock.patch("a.b")` | на весь тест; мок приходить аргументом, **нижній декоратор — перший аргумент** |
| `mock.patch.object(модуль_або_клас, "ім'я")` | коли об'єкт уже імпортовано: без рядка з шляхом, одруківку видно одразу |
| `mock.patch("a.b", нове_значення)` | підставити не мок, а значення (константу); аргумент у тест не додається |
| `mock.patch.dict(os.environ, {"K": "v"})` | тимчасово змінити словник |
| `monkeypatch.setattr(...)` | те саме без мока — [Фікстури](fixtures.md#monkeypatch) |

Порядок аргументів при кількох декораторах — часте джерело плутанини: декоратор найближчий до функції застосовується першим і дає перший аргумент.

## `autospec`: мок, що знає справжній інтерфейс { #autospec }

`Mock` приймає **будь-який** виклик — у цьому його сила і його брехня.

??? question "Подумай: у коді одруківка — `mailer.send("olena@…", subjekt="Дайджест")` і `mailer.sned("olena@…")`. Що зробить звичайний `Mock()`?"
    Нічого — прийме обидва виклики:

    ```text
    3. одруківки звичайний Mock не помічає
       send.called: True | sned.called: True
    ```

    У `SmtpMailer.send` немає параметра `subjekt`, а методу `sned` немає зовсім. Але мок не знає, що підміняє, тож будь-яке ім'я і будь-який аргумент для нього правильні.

```python title="tests/test_doubles.py (фрагмент)"
def test_plain_mock_accepts_any_call() -> None:
    """Звичайний Mock не знає справжнього інтерфейсу: одруківка в аргументі — і жодної помилки."""
    mailer = mock.Mock()
    mailer.send("olena@example.com", subjekt="Дайджест")       # у SmtpMailer.send немає subjekt
    mailer.sned("olena@example.com")                          # і методу sned теж немає
    assert mailer.send.called and mailer.sned.called


def test_autospec_checks_the_real_signature() -> None:
    mailer = mock.create_autospec(SmtpMailer, instance=True)
    with pytest.raises(TypeError, match="missing a required argument: 'subject'"):
        mailer.send("olena@example.com", subjekt="Дайджест")
    with pytest.raises(AttributeError, match="sned"):
        mailer.sned("olena@example.com")
```

```text
4. autospec звіряє виклик з підписом SmtpMailer.send
   TypeError: missing a required argument: 'subject'
   AttributeError: Mock object has no attribute 'sned'
```

Це не теоретична проблема. Змінився підпис справжнього `send` (перейменували `subject` на `title`), а код і тести на звичайних моках не оновили — усі тести зелені, у продакшені `TypeError`. `autospec` перевіряє кожен виклик за підписом справжнього класу.

| Спосіб | Що перевіряє |
|---|---|
| `Mock(spec=SmtpMailer)` | лише імена атрибутів; читання неіснуючого — `AttributeError` |
| `Mock(spec_set=SmtpMailer)` | ще й забороняє **присвоювати** неіснуючі атрибути |
| `mock.create_autospec(SmtpMailer, instance=True)` | імена і підписи методів, рекурсивно |
| `mock.patch("a.b", autospec=True)` | те саме для `patch` |

Окремо `Mock` захищає від одруківок у самих перевірках. `mailer.send.assert_called_onse()` у старих версіях Python створив би новий атрибут і мовчки нічого не перевірив; тепер це помилка:

```text
5. одруківка в assert-методі
   AttributeError: 'assert_called_onse' is not a valid assertion. Use a spec for the mock if 'assert_called_onse' is meant to be an attribute.
```

Захист спрацьовує на атрибутах, що починаються з `assert`, `assret`, `asert`, `aseert`, `assrt`, а з Python 3.12 — ще й на назвах assert-методів без `assert_`: `called_once`, `called_once_with`, `not_called` тощо. Вимикає його `Mock(unsafe=True)`.

## Час і випадковість { #time }

`datetime.now()`, `time.monotonic()`, `random`, `uuid4` — теж зовнішні межі: тест з ними не відтворюється.

??? question "Подумай: функція `is_fresh(published)` каже, чи новині менше доби. Тест «новина від 10:00 свіжа» зелений сьогодні. Що буде з ним завтра?"
    Почервоніє: функція порівнює з `datetime.now()`, а «зараз» щодня інше. Тест перевіряє не код, а день запуску. Рішення те саме, що з поштою: «зараз» має прийти **ззовні**, щоб тест міг його задати.

Три способи, від найкращого:

1. **параметр**: `def is_fresh(published: datetime, now: datetime | None = None)`, у тесті передати фіксований `now`;
2. **залежність**: `clock: Callable[[], datetime]` як аргумент класу чи `Depends`, у тесті — `lambda: FIXED`;
3. **патч**: `mock.patch("newsapp.x.datetime")` — останній варіант, крихкий (і `datetime.datetime` вбудований тип, його атрибути не патчаться напряму).

Для тайм-аутів не чекають справжні секунди: зменшують значення в тесті (`monkeypatch` тайм-ауту в [кроці 5](../tutorials/05_api_testing/fake_server.md#more-tests)) або підміняють затримку повторів (`TELEGRAM_RETRY_DELAYS` у тестах webhook News Hub).

## У News Hub { #news-hub }

| Межа | Підміна | Вид | Де |
|---|---|---|---|
| HTTP до rbc.ua в unit-тестах | `MagicMock` замість `aiohttp.ClientSession` | mock + stub | [крок 5, «Мок aiohttp»](../tutorials/05_api_testing/mock_network.md) |
| HTTP до rbc.ua в integration | `aiohttp.test_utils.TestServer` з `tests/fixtures/*.html` | fake | [крок 5, «Локальний HTTP-сервер»](../tutorials/05_api_testing/fake_server.md) |
| скрапер для API-тестів | `fake_scraper` через `dependency_overrides[get_scrapers]` | stub | [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/integration/conftest.py), уперше — [крок 1](../tutorials/01_fastapi_basics/depends_and_lifespan.md#tests) |
| LLM | `FakeLLM(replies)`: черга відповідей і винятків, `calls` — усі промпти | fake + spy | [крок 7, «`FakeLLM`»](../tutorials/07_llm_api/llm_client.md#fake-llm) |
| SDK Gemini всередині справжнього `GeminiClient` | `FakeGeminiModels`: відповіді по черзі, `calls` | fake | [`tests/unit/test_llm.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/unit/test_llm.py) |
| Telegram Bot API | `TelegramTwin` — локальний сервер з правилами Telegram (401, 403, 429, HTML, 4096 символів) | fake | [крок 9, «двійник Bot API»](../tutorials/09_telegram_bot/bot_structure.md#twin) |
| Redis | fakeredis; для гонок — `TEST_REDIS_URL` | fake | [крок 5, «Межа фейку»](../tutorials/05_api_testing/fake_server.md#fakeredis-limit) |
| мережа взагалі | `monkeypatch.setattr(socket, "create_connection", no_network)` — доказ, що парсер RSS не ходить у мережу | stub, що падає | [`tests/unit/test_pravda.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/unit/test_pravda.py) |

Зверни увагу на `test_llm.py`: тест створює **справжній** `GeminiClient` і підміняє лише внутрішній `client._client` — найнижчий шар, що ходить у мережу. Так перевіряється власний код навколо SDK (порядок моделей, що вважається збоєм, що йде в запит), а не сам SDK. Справжні виклики LLM — окремо, з маркером `llm`.

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| тест зі справжньою зовнішньою межею | залежить від чужого сервера; листи, гроші, виклики LLM — справжні | підміна межі: параметр, `Depends`, `patch` |
| патч там, де функцію визначено | код викликає справжню функцію (мережа, листи) | патч там, де ім'я **шукають** |
| звичайний `Mock` замість реального класу | одруківки й зміни підпису не помітні | `create_autospec` або `autospec=True` |
| мок власного коду (парсер, репозиторій) | тест ламається від рефакторингу, не ловить нестиковок | справжній код; мок — лише межа системи |
| перевірка лише `called` | не видно, з якими аргументами й скільки разів | `assert_called_once_with(...)` |
| `assert mock.called_once_with(...)` | раніше — завжди істина; тепер `AttributeError` | `mock.assert_called_once_with(...)` |
| `return_value` для `async`-методу | `await` на `Mock` — `TypeError` | `AsyncMock(return_value=...)` |
| порядок аргументів при кількох `@patch` | моки переплутано | нижній декоратор — перший аргумент |
| фейк ніколи не звіряють зі справжнім | фейк «бреше», тести зелені | хоча б один прогін на справжній залежності |

## Налагодження { #debugging }

- **Мок не спрацював** (тест викликав справжню функцію): надрукуй `модуль.ім'я is fake` усередині `with mock.patch(...) as fake` — `False` означає, що патч не там ([приклад у кроці 5](../tutorials/05_api_testing/mock_network.md#patch-where-used)).
- **Що з моком робили:** `print(m.mock_calls)` — усі виклики, разом із вкладеними (`call.send(...)`); `m.call_args_list` — лише прямі.
- **`AssertionError: expected call not found`** показує очікуваний і фактичний виклик поруч. Найчастіше різниця — позиційний аргумент проти іменованого.
- **Тест на мок зелений, а в продакшені `TypeError`** — підпис справжнього методу змінився. Увімкни `autospec`.

## Перевір себе { #questions }

1. Чому тест зі справжнім SMTP-сервером поганий, навіть коли сервер є і тест зелений?
2. Що зробило функцію `send_digest` придатною для підміни без жодних бібліотек?
3. Чим stub відрізняється від mock?
4. Чому тест на фейк переживає рефакторинг, а тест на мок — не завжди?
5. `alerts.py` робить `from .mail import send_email`. Що патчити й чому?
6. Що станеться, якщо патчити не те ім'я, а SMTP-сервер існує?
7. Як `create_autospec` ловить помилку, якої не бачить `Mock()`?
8. Що треба мокати, а що — ні?
9. Як підмінити поточний час, щоб тест не залежав від дня запуску?
10. Чому для `FakeLLM` у News Hub є ще й тести з маркером `llm`?

??? success "Відповіді"

    1. Він залежить від чужого сервера, надсилає справжні листи, не бачить тексту листа і не вміє перевірити збій окремого підписника.
    2. Відправник приходить параметром (`mailer`): функція не вирішує сама, куди слати, тож у тесті їй можна передати будь-який об'єкт з методом `send`.
    3. Stub лише дає готову відповідь, тест перевіряє результат коду; mock записує виклики, і тест перевіряє, як код ним скористався.
    4. Фейк перевіряють за станом (що опинилося в `outbox`), а мок — за формою виклику, яка при рефакторингу змінюється.
    5. `newsapp.alerts.send_email`: імпорт створив у `alerts` власне ім'я, і `alert_editor` шукає саме його.
    6. Тест надішле справжній лист і, можливо, пройде.
    7. Перевіряє виклики за підписом справжнього класу: неіснуючий аргумент чи метод — `TypeError`/`AttributeError`.
    8. Межі системи: мережу, пошту, платежі, LLM, час, випадковість. Власні функції — ні.
    9. Передати `now` параметром або годинник залежністю; патч `datetime` — останній варіант.
    10. Фейк може розійтися зі справжнім провайдером; рідкісний прогін на справжньому API звіряє контракт.

## Що далі { #next }

[FastAPI TestClient: приклад тесту й AsyncClient](testing_fastapi.md) — та сама ідея підміни, але для залежностей ендпоінтів.

**Джерела:** Python — [`unittest.mock`](https://docs.python.org/3/library/unittest.mock.html) (розділи «Where to patch», «Autospeccing», «side_effect»), [`unittest.mock` — getting started](https://docs.python.org/3/library/unittest.mock-examples.html); pytest — [How to monkeypatch/mock modules and environments](https://docs.pytest.org/en/stable/how-to/monkeypatch.html); Martin Fowler — [Mocks Aren't Stubs](https://martinfowler.com/articles/mocksArentStubs.html), [Test Double](https://martinfowler.com/bliki/TestDouble.html); Django-книга — [Mock і patch](https://nikoriak.dev/notes_chat_app/08_testing_and_quality/mocking_and_patching_full/).
