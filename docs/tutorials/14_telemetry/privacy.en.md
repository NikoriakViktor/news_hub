---
title: "Sensitive Data in OpenTelemetry Traces: How to Hide It"
description: "Which personal data OpenTelemetry and FastAPI record by themselves: the address, search parameters, error text. How to hide it and check it with a test."
---

# Sensitive Data in OpenTelemetry Traces: How to Hide It

**In short.** A trace records the request address, parameters and error texts by itself, so chat numbers and search words get there. Record the route, the command name and the error type, not the values. Make a list of allowed parameters and hide the rest: then a new parameter is hidden from the first day.

> **Why this page.** A trace is one more place where people's data settles. You will see what gets there by itself and remove the excess.

## The Story { #story }

Dmytro shows Taras Jaeger. He scrolls through the list of requests and opens one at random. Among the attributes is the request address, and in it the words somebody searched for. In the neighbouring request is a Telegram chat number.

"So you can see who searches for what?" asks Taras.

Dmytro recorded nothing of the kind. He set three variables.

## What FastAPI Records by Itself { #default }

A small experiment: an endpoint with a chat number in the address, which fails with an error.

```python
@app.get("/send/{chat_id}")
async def send(chat_id: int):
    raise RuntimeError(f"не вдалося написати в чат {chat_id}")
```

After the request `/send/5551234?q=Олена` ("Olena") the telemetry holds (`відрізок` means "span"):

```text
відрізок:  url.path = /send/5551234
           url.query = q=%D0%9E%D0%BB%D0%B5%D0%BD%D0%B0
журнал:    exception.message = не вдалося написати в чат 5551234
           exception.stacktrace = Traceback (most recent call last): …
```

The chat number ended up in three places: in the address, in the error message and in its traceback. The search word is recorded encoded, but anyone can read it.

The FastAPI documentation warns about errors directly: the message and the traceback "can contain sensitive information".

??? question "Think: the News Hub database stores chat numbers anyway. Why is it a problem here?"
    The database is protected by a password, only the application sees it, and a person can delete their subscription. A trace lives separately: other people look at it, Jaeger has no login, and tomorrow it may travel to a third-party service. Deleting a person from the database does not delete them from there.

## The News Hub Rules { #rules }

| What | We record | We do not record |
|---|---|---|
| address | the route, `limit`, `lang` | `chat_id`, search words |
| SQL | the command text with `$1` | the values themselves |
| Redis | the command: `redis GET` | the key and the content |
| model | the model name | the prompt and the answer |
| error | the type: `TimeoutError` | the message and the traceback |

The error logs are switched off right away, because the server writes the traceback of an error into its own log anyway:

```python
APP_TELEMETRY = {"logs": False, "exclude": lambda scope: scope.get("path") in QUIET_PATHS}

app = FastAPI(..., telemetry=APP_TELEMETRY)
```

`exclude` also removes `/health`: Docker asks it every ten seconds and clutters the list.

FastAPI records the address even before our code, so the middleware **rewrites** it:

```python
SAFE_QUERY = frozenset({"limit", "skip", "newest", "lang", ...})

def hide_personal(path: str, query: str) -> None:
    span = trace.get_current_span()
    ...
    span.set_attribute("url.path", _CHAT_IN_PATH.sub(r"/api/\1/{chat_id}", path))
    shown = (f"{key}={value if key in SAFE_QUERY else '…'}" for key, value in parse_qsl(query, ...))
    span.set_attribute("url.query", "&".join(shown))
```

After this, a search in Jaeger looks like this:

```text
url.path   /api/search
url.query  q=…
```

??? question "Think: why a list of allowed parameters and not of forbidden ones?"
    Tomorrow a new parameter appears, say `email`. With a list of forbidden ones it gets into the traces until somebody remembers to add it. With a list of allowed ones it is hidden from the first day. A mistake here costs only an inconvenience.

## A Test That Protects This { #test }

A rule that people remember lasts until the first rush. A rule in a test holds by itself:

```python
def test_outside_keeps_the_error_type_but_not_its_text(spans):
    with pytest.raises(RedisDown), outside("redis GET"):
        raise RedisDown("chat_id=5551234")
    (span,) = spans.get_finished_spans()
    assert span.status.description == "ConnectionError"
    assert "5551234" not in everything(span)
```

An ordinary `start_as_current_span` would not pass this test: it records the error message itself. That is why the project has its own `outside`.

## What This Does Not Solve { #limits }

- The SQL text is safe only while values are passed as parameters. Glue a string by hand, and they get into the trace (and open a way for SQL injection).
- The log line still holds the full request address. The log lies on the server, but the rule for it is the same: do not keep it longer than needed.
- A trace will not wake you at night. For that you need metrics and alerts.

Next: [Checkpoint](checkpoint.md).

**Official documentation:** [FastAPI: OpenTelemetry, Inspect errors](https://fastapi.tiangolo.com/advanced/opentelemetry/#inspect-errors): what error logs contain; [OpenTelemetry: Handling sensitive data](https://opentelemetry.io/docs/security/handling-sensitive-data/): how not to collect too much.
