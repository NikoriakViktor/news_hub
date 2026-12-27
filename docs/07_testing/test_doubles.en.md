---
title: "Python Mock patch Explained: Mock vs Stub vs Fake"
description: "Python mock with examples: unittest.mock, patch where the name is used, side_effect, autospec, and the difference between mock, stub, spy and fake."
---

# Python Mock patch Explained: Mock vs Stub vs Fake

**In short.** A mock replaces a real dependency, such as mail, and records the calls. `patch` replaces a name in the module where it is **used**, not where it is defined. A mock checks that a function was called, while a fake is a simple working replacement that lets a test check the result, so it breaks less often.

> **What you will take away from this chapter.** First you will test a digest mailing "as it is", with real mail, and see why that is not the way. Then you will make a double by hand: instead of the mail server you pass the function your own little class, and one more class will only record calls. These two home-made classes are the two main ideas: the **fake** and the **mock**. Then `unittest.mock` will do the same without hand-written code: `Mock`, `side_effect`, `patch`, `autospec`. You will learn to tell five kinds of doubles apart, to replace a name where the code looks for it, and to decide when a mock does harm and a fake is better.
>
> Code: [`examples/testing`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing): [`newsapp/digest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/newsapp/digest.py), [`newsapp/alerts.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/newsapp/alerts.py), [`tests/test_doubles.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/test_doubles.py), [`tests/fakes.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/fakes.py), [`demos/plain_doubles.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/plain_doubles.py), [`demos/mock_basics.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/mock_basics.py). Timings and object `id`s depend on the machine. The program output is in Ukrainian, so the text around it explains what you see.
>
> **How to read.** The chapter has "Think" questions. Answer each one yourself first, even by guessing, and only then open the hint.

## Story: the test that sent out emails { #story }

When Dmytro publishes a news item, News Hub subscribers get a digest by email. He writes a test of the mailing: two subscribers, one news item, check the "who it was sent to" report. The test calls the real function, and the function calls a real SMTP server.

There is no mail server on Dmytro's laptop, and every time the test is red: "connection refused". On the test server he rents there is mail, and there the test is green. A week later two people write to Dmytro, his mum Olena and Taras: "What is this strange email `Дайджест новин: 1` (news digest: 1) that arrives every morning?" The addresses in the test were real.

??? question "Think: what exactly is wrong with this test? Find at least three problems."
    1. **The result depends on someone else's server.** No mail, and the test is red although the code is correct. Mail is there, and the test is green although it checks nothing except "the server answered".
    2. **Consequences in the real world.** The test sent real emails to real people. With a payment API it could have charged money, with an LLM it could have spent the budget on calls.
    3. **You cannot see what was sent.** The report says "sent", but the test does not know the text and the subject of the letter: it went into the network.
    4. **Failures cannot be checked.** How do you check that one unreachable subscriber does not stop the mailing to the others? Asking the mail server to "fail exactly on Taras" will not work.

    Mail is a **system boundary**: the place where our code talks to the outside world. In a test such a boundary is replaced with something you can control.

## First, plain Python { #plain-python }

How can you replace mail without any libraries? First look at a function that goes to the network itself, then rewrite it so that the sender arrives as a **parameter**:

```python title="demos/plain_doubles.py (fragment)"
# 1. The function goes to the network itself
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


# 2. The sender arrives as a parameter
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

The second version does not know **who** sends the letters: it only calls `mailer.send(...)`. So a test can pass it any object with a `send` method. Let us write two such objects by hand:

```python title="demos/plain_doubles.py (fragment)"
class InMemoryMailer:
    """A hand-made double: letters go to a list, addresses from down "do not answer"."""

    def __init__(self, down: set[str] | None = None) -> None:
        self.outbox: list[tuple[str, str, str]] = []
        self.down = down or set()

    def send(self, to: str, subject: str, body: str) -> str:
        if to in self.down:
            raise ConnectionError(f"{to}: сервер не відповідає")
        self.outbox.append((to, subject, body))
        return f"id-{len(self.outbox)}"


class CallRecorder:
    """A hand-made "mock": does nothing, only records how it was called."""

    def __init__(self) -> None:
        self.calls: list[tuple[tuple, dict]] = []

    def send(self, *args, **kwargs) -> str:
        self.calls.append((args, kwargs))
        return "id-1"
```

??? question "Think: there is no SMTP server on `127.0.0.1:2525` on this machine. What will `send_digest_smtp` return for two subscribers? And `send_digest` with `InMemoryMailer(down={"taras@example.com"})`?"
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

    The three parts of the output are: real mail ("what was in the letter is unknown"), the home-made fake, and the home-made call recorder. With real mail both letters "did not arrive", because there is no server, not because the code is wrong. On another machine the result would differ. With the home-made double Olena got the letter and Taras did not, exactly as we planned, and you can see the **text** of the letter. The recorder shows the arguments the function called `send` with.

??? question "Think: `InMemoryMailer` and `CallRecorder` are both doubles. How does what you can check with each differ?"
    `InMemoryMailer` has **state and rules**: letters are stored in `outbox`, and addresses from `down` "fail". The test checks the **result**, what ended up in the mailbox. This is a **fake**.

    `CallRecorder` can do nothing, it only records **calls**. The test checks **how** the code used the dependency: which method, with what arguments. This is a **mock**.

    We wrote both by hand, and that is already awkward: a class of its own for every boundary, a new attribute for every way to "fail", call recording for every method. This is exactly what `unittest.mock` automates.

## The problem { #problem }

A real send goes over the network to an SMTP server: a test with it is slow, depends on the network and someone else's server, and in the worst case sends letters to real people. The same goes for HTTP requests to other sites, LLM APIs (every call costs money), Telegram, the current time and randomness. Such dependencies, the **system boundaries**, are replaced in tests.

But it is easy to overdo the doubles. A test in which everything is replaced checks not the behavior but **how** the code is written: it is green even when the real parts do not fit together, and it turns red on every refactoring. This page is about the kinds of test doubles, the `unittest.mock` tools and the choice between a mock and a fake.

## How `unittest.mock` solves it { #solution }

Python's standard library has the `unittest.mock` module. It takes over the manual work of the plain script:

| Pain of home-made doubles | What `unittest.mock` gives |
|---|---|
| a class with call recording for every boundary | `mock.Mock()` has **any** method and records every call |
| checking calls by hand (`calls[0][1]["subject"]`) | `assert_called_once_with(...)`, with a message about the difference |
| to "fail", you must add attributes (`down`) | `side_effect = ConnectionError(...)` or a list of answers |
| the function imports the dependency itself, so there is no parameter | `mock.patch("module.name")` temporarily replaces the name in the module |
| a home-made class does not check that the arguments are right | `create_autospec` checks every call against the signature of the real class |

Fakes (`FakeMailer`) are still written by hand: they hold the rules of the domain. Nobody writes mocks for them: `Mock` provides those.

## Mental model { #mental-model }

A dependency gets into code in one of two ways, and that decides how to replace it:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    D["send_digest(subscribers,<br>titles, mailer)"] --> M{"mailer is<br>a parameter"}
    M -- "in production" --> R1["SmtpMailer<br>network"]
    M -- "in a test" --> F1["FakeMailer, Mock<br>pass as an argument"]
    A["alert_editor(title)"] --> I{"send_email is<br>a name in the alerts module"}
    I -- "in production" --> R2["newsapp.mail.send_email<br>network"]
    I -- "in a test" --> P["mock.patch(<br>'newsapp.alerts.send_email')"]

    class D,A step
    class M,I decision
    class R1,R2 warning
    class F1,P success
```

- **A dependency as a parameter** (`mailer`): the double is simply passed as an argument, as we did in the plain script. This is **dependency injection**: the function does not decide where to send, someone hands it that. In FastAPI the same role is played by `Depends` and `app.dependency_overrides` ([Testing FastAPI](testing_fastapi.md#overrides)).
- **A dependency through an import** (`from .mail import send_email`): there is no parameter, so you replace the name in the module where the code **looks it up**: `mock.patch("newsapp.alerts.send_email")`.

Code that is easy to test almost always has better architecture too: clear boundaries, small parts, explicit dependencies.

The kinds of doubles (the terms of Gerard Meszaros, "xUnit Test Patterns"). An everyday analogy is shooting a film: a **dummy** is a mannequin in the crowd that only takes up space; a **stub** is an actor who has learned one line; a **mock** is the director's assistant who writes down everything the actor does; a **spy** is a real actor with a hidden camera; a **fake** is a stunt double who really jumps, but from a lower height.

| Kind | What it does | What the test checks | In the example |
|---|---|---|---|
| **dummy** | only fills a parameter; must not be used | nothing | `mock.Mock(spec=[])` |
| **stub** | gives a ready-made answer | the result of the code under test | the `AlwaysOk` class |
| **mock** | records calls | **how** the code used the dependency | `mock.Mock()` + `assert_called_once_with` |
| **spy** | real behavior + a record of calls | both the result and the calls | `mock.Mock(wraps=fake)` |
| **fake** | a working simplified implementation with state | the result and the state of the fake | `FakeMailer`, SQLite, fakeredis |

In `unittest.mock` all of them are built from one class, `Mock`; the name describes the **role** in the test, not the class. Our `CallRecorder` is a mock, and `InMemoryMailer` is a fake.

## The code we are replacing { #code }

```python title="newsapp/digest.py (fragment)"
def send_digest(subscribers: list[str], titles: list[str], mailer: Mailer) -> dict[str, list[str]]:
    """A letter to every subscriber; one failure does not stop the others. No news, no letters."""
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

This is the same function as in the script, with one new requirement: no news, no letters. `Mailer` is a `Protocol` with one method, `send(to, subject, body) -> str`; the real implementation is `SmtpMailer` in [`newsapp/mail.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/newsapp/mail.py). What has to be checked: a letter to each person, the text of the letter, one failure does not stop the others, and no letters without news.

## Dummy and stub { #dummy-stub }

```python title="tests/test_doubles.py (fragment)"
def test_dummy_is_never_touched() -> None:
    """A dummy only fills a parameter. spec=[]: any attribute access raises AttributeError."""
    assert send_digest(READERS, [], mailer=mock.Mock(spec=[])) == {"sent": [], "failed": []}


def test_stub_gives_canned_answer() -> None:
    """A stub is a ready-made answer; the test does not ask what was done with it."""
    class AlwaysOk:
        def send(self, to: str, subject: str, body: str) -> str:
            return "id-1"

    assert send_digest(READERS, ["Новина"], AlwaysOk())["sent"] == READERS
```

??? question "Think: in the first test the list of news is empty. Why pass a `mailer` at all then, and why exactly `Mock(spec=[])`?"
    The parameter is required, so something has to be passed. And the requirement "no news, no letters" means the function **must not** touch the `mailer`. `mock.Mock(spec=[])` is a strict dummy: it has no attributes at all, so if `send_digest` without news still reached for `mailer.send`, the test would fail with `AttributeError`. A plain `None` instead of a dummy would fail the same way, but a type checker would not allow it.

## Mock: recording calls { #mock }

`mock.Mock()` is our `CallRecorder`, only universal: an object that has **any** attribute and method. It accepts any arguments and remembers every call:

```python title="demos/mock_basics.py (fragment)"
mailer = mock.Mock()
print("  ", send_digest(["olena@example.com", "taras@example.com"], ["Новина"], mailer))
print("   call_count:", mailer.send.call_count)
print("   call_args: ", mailer.send.call_args)
print("   return_value:", mailer.send.return_value)

mailer.send.side_effect = ConnectionError("таймаут")
print("  ", send_digest(["olena@example.com"], ["Новина"], mailer))
```

??? question "Think: nobody defined a `send` method on `Mock()`. What will `send_digest` return? And what will `call_args` hold, the first call or the last?"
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

    The headings in the output mean "Mock accepts any call and remembers it" and "side_effect = an exception". `mailer.send` appeared the moment it was first accessed: `Mock` creates attributes on the fly. The call raised no exception, so both letters were "sent". `call_args` is the **last** call (Taras); all calls are in `call_args_list`. The call returns a new `Mock` unless `return_value` is set. And `side_effect = ConnectionError(...)` made every call raise an exception, so Olena ended up in `failed`.

| Attribute / method | What it means |
|---|---|
| `return_value` | what a call returns; by default a new `Mock` |
| `side_effect = exception` | a call raises the exception |
| `side_effect = [a, b, …]` | each call takes the next element; an exception in the list is raised |
| `side_effect = function` | the call is passed to the function, its result is the answer |
| `called`, `call_count`, `call_args`, `call_args_list` | what was done with the mock |
| `assert_called_once_with(...)`, `assert_any_call(...)`, `assert_not_called()` | call checks with a message about the difference |
| `mock.ANY` | equal to anything: `assert_called_once_with(URL, timeout=mock.ANY)` |
| `MagicMock` | `Mock` + "magic" methods: `__len__`, `__iter__`, `__enter__`/`__exit__`, `__aenter__`/`__aexit__` |
| `AsyncMock` | a method that has to be `await`ed; `MagicMock` gives one for `__aenter__` by itself |

In tests the same features look like this:

```python title="tests/test_doubles.py (fragment)"
def test_mock_records_calls() -> None:
    mailer = mock.Mock()
    send_digest(["olena@example.com"], ["Перша", "Друга"], mailer)
    mailer.send.assert_called_once_with("olena@example.com", subject="Дайджест новин: 2", body="• Перша\n• Друга")


def test_side_effect_sequence() -> None:
    """side_effect as a list: the first call raises an exception, the second returns a value."""
    mailer = mock.Mock()
    mailer.send.side_effect = [ConnectionError("таймаут"), "id-2"]
    assert send_digest(READERS, ["Новина"], mailer) == {"sent": READERS[1:], "failed": READERS[:1]}
    assert mailer.send.call_count == 2
```

`side_effect` is the main tool of a mock: it reproduces what a real dependency will not do on request (a timeout, a dropped connection, a 403 on the second request). In the plain script we had to build a `down` attribute into the fake for that; here it is one line. A network mock with `MagicMock`, `AsyncMock` and `async with` is in [step 5, the network mock](../tutorials/05_api_testing/mock_network.md#mock-session).

`assert_called_once_with` checks the arguments **the way they were passed**: the call `send(email, subject=..., body=...)` does not equal the positional `send(email, ..., ...)`. A test on a mock is tied to the shape of the call, and the price of that is discussed [below](#when-mock-hurts).

## Spy and fake { #spy-fake }

The example's fake is our `InMemoryMailer`, moved into a test module:

```python title="tests/fakes.py"
class FakeMailer:
    """Mail in memory: letters go to outbox; addresses from `down` "do not answer" (ConnectionError)."""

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

```python title="tests/test_doubles.py (fragment)"
def test_spy_wraps_real_object() -> None:
    """A spy is real behavior (here, the fake's) plus a record of calls."""
    fake = FakeMailer()
    spy = mock.Mock(wraps=fake)
    send_digest(READERS, ["Новина"], spy)
    assert fake.sent_to() == READERS                          # the letters really were "sent"
    assert [c.args[0] for c in spy.send.call_args_list] == READERS


def test_fake_has_state_and_rules() -> None:
    """A fake is a working simplified implementation: it remembers letters and can "fail" for some addresses."""
    fake = FakeMailer(down={"taras@example.com"})
    report = send_digest(READERS, ["Новина"], fake)
    assert report == {"sent": ["olena@example.com"], "failed": ["taras@example.com"]}
    assert fake.outbox == [("olena@example.com", "Дайджест новин: 1", "• Новина")]
```

`mock.Mock(wraps=fake)` is a spy: it records every call and then passes it on to the real object. So the letters are both "sent" into the fake and recorded in the spy.

??? question "Think: someone rewrote `send_digest` so that `subject` is passed positionally: `mailer.send(email, f"Дайджест…", body)`. The letters are the same. Which of the two tests turns red: the mock one (`assert_called_once_with(..., subject=...)`) or the fake one (`fake.outbox == [...]`)?"
    The mock test: `call("olena@…", "Дайджест…", "• …")` does not equal `call("olena@…", subject="Дайджест…", body="• …")`. The fake test stays green: `outbox` holds the same three values. The behavior did not change, yet the mock test failed: it was checking the **shape of the call**, not the result.

A fake checks the **result**, what ended up in the "mailbox", not the shape of the call.

## When a mock does harm and a fake is better { #when-mock-hurts }

| | Mock | Fake |
|---|---|---|
| what it checks | the interaction: which method, with what arguments | state and result |
| refactoring without a change in behavior | often breaks the test | the test stays green |
| a stateful dependency (storage, queue, mail) | the scenario is spelled out in calls | the state is in the fake |
| rare failures (a timeout, a 403 on the second request) | `side_effect`, one line | the rule has to be built into the fake |
| writing it | no code | a class that also has to be maintained |
| lying | a mock accepts any call ([below](#autospec)) | a fake can drift away from the real thing |

!!! warning "Mock boundaries, not your own code"
    Mock the **system boundaries**: the network, mail, payments, LLMs, time, randomness. If you mock your own functions (a parser, a model, a repository), the test checks not the behavior but how the code is split into functions: any refactoring breaks the tests although the program works. And a test in which everything is mocked passes even when the real parts do not fit together.

A fake simplifies too: SQLite lets through what PostgreSQL rejects ([Tests with a Database](test_databases.md#sqlite-vs-postgres)), and fakeredis does not show races ([step 5, the limits of a fake](../tutorials/05_api_testing/fake_server.md#fakeredis-limit)). So next to a fast fake you need at least one run against the real dependency. The scheme for choosing "real, fake, mock or real server" is in [step 5, how to choose a double](../tutorials/05_api_testing/fake_server.md#choose).

## `patch`: replacing a name in a module { #patch }

Not all code takes its dependencies as parameters. The notification to the editor about breaking news imports the sender directly:

```python title="newsapp/alerts.py"
from .mail import send_email

EDITOR = "editor@example.com"


def alert_editor(title: str) -> str:
    """Breaking news → a letter to the editor. Returns the letter's id."""
    return send_email(EDITOR, subject="Терміново", body=title)
```

??? question "Think: `alert_editor` has no `mailer` parameter. How can you keep it off the network without libraries?"
    Replace the name `send_email` in the `alerts` module with your own function, and restore the original after the test:

    ```python
    original = alerts.send_email
    alerts.send_email = lambda to, subject, body: "id-7"
    try:
        assert alerts.alert_editor("Уряд ухвалив бюджет") == "id-7"
    finally:
        alerts.send_email = original
    ```

    A module is an object too, and its names are attributes, so they can be replaced. But `try/finally` is manual again, and so is call recording. `mock.patch` does all this in one line.

`mock.patch("module.name")` temporarily puts a mock in place of a name and restores the original after the `with` (or after the test, if it is a decorator):

```python title="tests/test_doubles.py (fragment)"
def test_patch_where_used() -> None:
    """alerts.py does `from .mail import send_email`, so we patch the name in alerts, not in mail."""
    with mock.patch("newsapp.alerts.send_email", return_value="id-7") as fake_send:
        assert alerts.alert_editor("Уряд ухвалив бюджет") == "id-7"
    fake_send.assert_called_once_with("editor@example.com", subject="Терміново", body="Уряд ухвалив бюджет")
```

### Patch where used { #where-to-patch }

The function `send_email` is defined in the `newsapp.mail` module. It seems logical to patch it right there:

```python title="demos/test_wrong_patch.py"
def test_patch_where_defined() -> None:
    with mock.patch("newsapp.mail.send_email", return_value="id-7"):
        assert alerts.alert_editor("Уряд ухвалив бюджет") == "id-7"
```

??? question "Think: will `alert_editor` get the mock? Remember what the line `from .mail import send_email` does."
    No. The test called the real `send_email` and tried to connect to an SMTP server:

    ```text
    $ pytest -q demos/test_wrong_patch.py
    newsapp/alerts.py:9: in alert_editor
    newsapp/mail.py:33: in send_email
    newsapp/mail.py:26: in send
    E               ConnectionRefusedError: [Errno 111] Connection refused
    1 failed in 0.55s
    ```

    The line `from .mail import send_email` created, at import time, the module's **own** name `send_email` in `newsapp.alerts`, pointing to the same function. It is like two labels on one box. Patching `newsapp.mail.send_email` moved the label in `mail`, but `alert_editor` reads the label in `alerts`, and the real function is still there.

The main rule: replace a name where the code **looks it up**, not where the function is defined. Here there is no server, and the test failed. It is worse when there is a server: the test is green and sends a real email, like in the story at the top of the page.

| How it is imported in `alerts.py` | What to patch |
|---|---|
| `from .mail import send_email` | `newsapp.alerts.send_email` |
| `from . import mail` → `mail.send_email(...)` | `newsapp.mail.send_email` (looked up in `mail` at call time) |
| `import smtplib` → `smtplib.SMTP(...)` | `smtplib.SMTP` or `newsapp.mail.smtplib.SMTP`, the same module object |

The same rule worked through on the News Hub network, with a diagram of names, is in [step 5, "patch where used"](../tutorials/05_api_testing/mock_network.md#patch-where-used).

### The forms of `patch` { #patch-forms }

```python title="tests/test_doubles.py (fragment)"
@mock.patch.object(alerts, "EDITOR", "night-editor@example.com")
@mock.patch("newsapp.alerts.send_email")
def test_patch_as_decorator(fake_send: mock.Mock) -> None:
    """Decorators apply bottom-up; patch.object with a new value adds no argument."""
    alerts.alert_editor("Вночі")
    assert fake_send.call_args.args == ("night-editor@example.com",)
```

| Form | When |
|---|---|
| `with mock.patch("a.b") as m:` | a replacement for a few lines of a test |
| `@mock.patch("a.b")` | for the whole test; the mock arrives as an argument, **the bottom decorator is the first argument** |
| `mock.patch.object(module_or_class, "name")` | when the object is already imported: no path string, a typo shows at once |
| `mock.patch("a.b", new_value)` | to put in a value (a constant) instead of a mock; no argument is added to the test |
| `mock.patch.dict(os.environ, {"K": "v"})` | to change a dictionary temporarily |
| `monkeypatch.setattr(...)` | the same without a mock ([Fixtures](fixtures.md#monkeypatch)) |

The order of arguments with several decorators is a common source of confusion: the decorator closest to the function is applied first and gives the first argument.

## `autospec`: a mock that knows the real interface { #autospec }

`Mock` accepts **any** call: that is both its strength and its lie.

??? question "Think: the code has typos: `mailer.send("olena@…", subjekt="Дайджест")` and `mailer.sned("olena@…")`. What will a plain `Mock()` do?"
    Nothing: it accepts both calls:

    ```text
    3. одруківки звичайний Mock не помічає
       send.called: True | sned.called: True
    ```

    The output says that a plain Mock does not notice typos. `SmtpMailer.send` has no `subjekt` parameter, and there is no `sned` method at all. But the mock does not know what it replaces, so any name and any argument are right for it.

```python title="tests/test_doubles.py (fragment)"
def test_plain_mock_accepts_any_call() -> None:
    """A plain Mock does not know the real interface: a typo in an argument, and no error at all."""
    mailer = mock.Mock()
    mailer.send("olena@example.com", subjekt="Дайджест")       # SmtpMailer.send has no subjekt
    mailer.sned("olena@example.com")                          # and there is no sned method either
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

This output says that `autospec` checks a call against the signature of `SmtpMailer.send`. The problem is not theoretical. The signature of the real `send` changed (`subject` was renamed to `title`), while the code and the tests on plain mocks were not updated: all tests are green, and production raises `TypeError`. `autospec` checks every call against the signature of the real class.

| Way | What it checks |
|---|---|
| `Mock(spec=SmtpMailer)` | only attribute names; reading a missing one raises `AttributeError` |
| `Mock(spec_set=SmtpMailer)` | also forbids **assigning** missing attributes |
| `mock.create_autospec(SmtpMailer, instance=True)` | names and method signatures, recursively |
| `mock.patch("a.b", autospec=True)` | the same for `patch` |

Separately, `Mock` protects you against typos in the checks themselves. In old Python versions `mailer.send.assert_called_onse()` would have created a new attribute and silently checked nothing; now it is an error:

```text
5. одруківка в assert-методі
   AttributeError: 'assert_called_onse' is not a valid assertion. Use a spec for the mock if 'assert_called_onse' is meant to be an attribute.
```

The protection works on attributes that start with `assert`, `assret`, `asert`, `aseert`, `assrt`, and since Python 3.12 also on the names of assert methods without `assert_`: `called_once`, `called_once_with`, `not_called` and so on. `Mock(unsafe=True)` turns it off.

## Time and randomness { #time }

`datetime.now()`, `time.monotonic()`, `random`, `uuid4` are external boundaries too: a test that uses them is not reproducible.

??? question "Think: the function `is_fresh(published)` says whether a news item is less than a day old. The test "a news item from 10:00 is fresh" is green today. What happens to it tomorrow?"
    It turns red: the function compares with `datetime.now()`, and "now" is different every day. The test checks the day it runs, not the code. The solution is the same as with mail: "now" must come **from outside**, so that the test can set it.

Three ways, best first:

1. **a parameter**: `def is_fresh(published: datetime, now: datetime | None = None)`, and the test passes a fixed `now`;
2. **a dependency**: `clock: Callable[[], datetime]` as a class argument or a `Depends`, and in the test `lambda: FIXED`;
3. **a patch**: `mock.patch("newsapp.x.datetime")`, the last resort and a fragile one (also, `datetime.datetime` is a built-in type, and its attributes cannot be patched directly).

For timeouts, do not wait real seconds: lower the value in the test (`monkeypatch` of a timeout in [step 5](../tutorials/05_api_testing/fake_server.md#more-tests)) or replace the retry delay (`TELEGRAM_RETRY_DELAYS` in the News Hub webhook tests).

## In News Hub { #news-hub }

| Boundary | Double | Kind | Where |
|---|---|---|---|
| HTTP to rbc.ua in unit tests | `MagicMock` instead of `aiohttp.ClientSession` | mock + stub | [step 5, the network mock](../tutorials/05_api_testing/mock_network.md) |
| HTTP to rbc.ua in integration | `aiohttp.test_utils.TestServer` with `tests/fixtures/*.html` | fake | [step 5, a fake instead of a mock](../tutorials/05_api_testing/fake_server.md) |
| the scraper for API tests | `fake_scraper` through `dependency_overrides[get_scrapers]` | stub | [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/integration/conftest.py), first seen in [step 1](../tutorials/01_fastapi_basics/depends_and_lifespan.md#tests) |
| LLM | `FakeLLM(replies)`: a queue of replies and exceptions, `calls` holds all prompts | fake + spy | [step 7, `FakeLLM`](../tutorials/07_llm_api/llm_client.md#fake-llm) |
| the Gemini SDK inside a real `GeminiClient` | `FakeGeminiModels`: replies in turn, `calls` | fake | [`tests/unit/test_llm.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/unit/test_llm.py) |
| Telegram Bot API | `TelegramTwin`: a local server with Telegram's rules (401, 403, 429, HTML, 4096 characters) | fake | [step 9, the Bot API twin](../tutorials/09_telegram_bot/bot_structure.md#twin) |
| Redis | fakeredis; for races, `TEST_REDIS_URL` | fake | [step 5, the limits of a fake](../tutorials/05_api_testing/fake_server.md#fakeredis-limit) |
| the network in general | `monkeypatch.setattr(socket, "create_connection", no_network)`: proof that the RSS parser does not go to the network | a stub that fails | [`tests/unit/test_pravda.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/unit/test_pravda.py) |

Look at `test_llm.py`: the test creates a **real** `GeminiClient` and replaces only the internal `client._client`, the lowest layer that goes to the network. That way it checks your own code around the SDK (the order of models, what counts as a failure, what goes into the request), not the SDK itself. Real LLM calls are separate, with the `llm` marker.

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| a test with a real external boundary | depends on someone else's server; emails, money, LLM calls are real | replace the boundary: a parameter, `Depends`, `patch` |
| a patch where the function is defined | the code calls the real function (network, emails) | patch where the name is **looked up** |
| a plain `Mock` instead of a real class | typos and signature changes go unnoticed | `create_autospec` or `autospec=True` |
| mocking your own code (parser, repository) | the test breaks on refactoring and misses mismatches | real code; mock only the system boundary |
| checking only `called` | you cannot see with what arguments and how many times | `assert_called_once_with(...)` |
| `assert mock.called_once_with(...)` | it used to be always true; now `AttributeError` | `mock.assert_called_once_with(...)` |
| `return_value` for an `async` method | `await` on a `Mock` raises `TypeError` | `AsyncMock(return_value=...)` |
| the argument order with several `@patch` | mocks get mixed up | the bottom decorator is the first argument |
| a fake is never compared with the real thing | the fake "lies", tests are green | at least one run against the real dependency |

## Debugging { #debugging }

- **The mock did not work** (the test called the real function): print `module.name is fake` inside `with mock.patch(...) as fake`; `False` means the patch is in the wrong place ([the example in step 5](../tutorials/05_api_testing/mock_network.md#patch-where-used)).
- **What was done with the mock:** `print(m.mock_calls)` shows all calls, including nested ones (`call.send(...)`); `m.call_args_list` shows only the direct ones.
- **`AssertionError: expected call not found`** shows the expected and the actual call side by side. Most often the difference is a positional argument versus a named one.
- **The mock test is green, but production raises `TypeError`**: the signature of the real method changed. Turn on `autospec`.

## Check yourself { #questions }

1. Why is a test with a real SMTP server bad even when the server exists and the test is green?
2. What made the `send_digest` function fit for replacement without any libraries?
3. How is a stub different from a mock?
4. Why does a fake test survive refactoring, while a mock test does not always?
5. `alerts.py` does `from .mail import send_email`. What do you patch, and why?
6. What happens if you patch the wrong name and the SMTP server exists?
7. How does `create_autospec` catch an error that `Mock()` does not see?
8. What should be mocked and what should not?
9. How can you replace the current time so that a test does not depend on the day it runs?
10. Why does News Hub also have tests with the `llm` marker for `FakeLLM`?

??? success "Answers"

    1. It depends on someone else's server, sends real emails, does not see the text of a letter and cannot check the failure of a single subscriber.
    2. The sender arrives as a parameter (`mailer`): the function does not decide where to send, so a test can pass it any object with a `send` method.
    3. A stub only gives a ready-made answer, and the test checks the result of the code; a mock records calls, and the test checks how the code used it.
    4. A fake is checked by its state (what ended up in `outbox`), while a mock is checked by the shape of the call, which refactoring changes.
    5. `newsapp.alerts.send_email`: the import created a name of its own in `alerts`, and that is the one `alert_editor` looks up.
    6. The test sends a real email and may well pass.
    7. It checks calls against the signature of the real class: a missing argument or method raises `TypeError`/`AttributeError`.
    8. The system boundaries: the network, mail, payments, LLMs, time, randomness. Not your own functions.
    9. Pass `now` as a parameter or a clock as a dependency; patching `datetime` is the last resort.
    10. A fake can drift away from the real provider; an occasional run against the real API checks the contract.

## What's next { #next }

[FastAPI TestClient Example and Async Tests with AsyncClient](testing_fastapi.md): the same idea of replacement, but for endpoint dependencies.

**Sources:** Python: [`unittest.mock`](https://docs.python.org/3/library/unittest.mock.html) (the sections "Where to patch", "Autospeccing", "side_effect"), [`unittest.mock`: getting started](https://docs.python.org/3/library/unittest.mock-examples.html); pytest: [How to monkeypatch/mock modules and environments](https://docs.pytest.org/en/stable/how-to/monkeypatch.html); Martin Fowler: [Mocks Aren't Stubs](https://martinfowler.com/articles/mocksArentStubs.html), [Test Double](https://martinfowler.com/bliki/TestDouble.html); the Django book: [Mock and patch](https://nikoriak.dev/notes_chat_app/en/08_testing_and_quality/mocking_and_patching_full/).
