# Чого не можна записувати

> **Навіщо ця сторінка.** Трасування — це ще одне місце, де осідають дані людей. Ти побачиш, що потрапляє туди само, і прибереш зайве.

## Історія { #story }

Дмитро показує Тарасові Jaeger. Гортає список запитів, відкриває один навмання. Серед атрибутів — адреса запиту, а в ній слова, які хтось шукав. У сусідньому запиті — номер чату в Telegram.

— Це що, видно, хто що шукає? — питає Тарас.

Дмитро нічого такого не записував. Він поставив три змінні.

## Що FastAPI записує сам { #default }

Маленький дослід: ендпоінт із номером чату в адресі, який падає з помилкою.

```python
@app.get("/send/{chat_id}")
async def send(chat_id: int):
    raise RuntimeError(f"не вдалося написати в чат {chat_id}")
```

Після запиту `/send/5551234?q=Олена` у телеметрії лежить:

```text
відрізок:  url.path = /send/5551234
           url.query = q=%D0%9E%D0%BB%D0%B5%D0%BD%D0%B0
журнал:    exception.message = не вдалося написати в чат 5551234
           exception.stacktrace = Traceback (most recent call last): …
```

Номер чату опинився в трьох місцях: в адресі, у повідомленні помилки й у її трасі. А слово пошуку записано закодованим, але прочитати його може будь-хто.

Документація FastAPI попереджає про помилки прямо: повідомлення й траса «can contain sensitive information».

??? question "Подумай: база News Hub і так зберігає номери чатів. Чому тут це проблема?"
    Базу захищено паролем, її видно лише застосунку, і підписку людина може видалити. Трасування живе окремо: його переглядають інші люди, у Jaeger немає входу, а завтра воно може поїхати до стороннього сервісу. Видаливши людину з бази, ти не видалиш її звідти.

## Правила News Hub { #rules }

| Що | Записуємо | Не записуємо |
|---|---|---|
| адреса | маршрут, `limit`, `lang` | `chat_id`, слова пошуку |
| SQL | текст команди з `$1` | самі значення |
| Redis | команду: `redis GET` | ключ і вміст |
| модель | назву моделі | запит і відповідь |
| помилка | тип: `TimeoutError` | повідомлення й трасу |

Помилки-журнали вимкнено одразу, бо трасу помилки сервер і так пише у власний журнал:

```python
APP_TELEMETRY = {"logs": False, "exclude": lambda scope: scope.get("path") in QUIET_PATHS}

app = FastAPI(..., telemetry=APP_TELEMETRY)
```

`exclude` заразом прибирає `/health`: Docker питає його кожні десять секунд і засмічує список.

Адресу FastAPI записує ще до нашого коду, тож middleware її **переписує**:

```python
SAFE_QUERY = frozenset({"limit", "skip", "newest", "lang", ...})

def hide_personal(path: str, query: str) -> None:
    span = trace.get_current_span()
    ...
    span.set_attribute("url.path", _CHAT_IN_PATH.sub(r"/api/\1/{chat_id}", path))
    shown = (f"{key}={value if key in SAFE_QUERY else '…'}" for key, value in parse_qsl(query, ...))
    span.set_attribute("url.query", "&".join(shown))
```

Після цього пошук у Jaeger виглядає так:

```text
url.path   /api/search
url.query  q=…
```

??? question "Подумай: чому список дозволених параметрів, а не заборонених?"
    Завтра з'явиться новий параметр, скажімо `email`. Зі списком заборонених він потрапить у трасування, поки хтось не згадає його додати. Зі списком дозволених він прихований від першого дня. Помилка тут коштує лише незручності.

## Тест, який це береже { #test }

Правило, про яке пам'ятають, протримається до першого поспіху. Правило в тесті тримається саме:

```python
def test_outside_keeps_the_error_type_but_not_its_text(spans):
    with pytest.raises(RedisDown), outside("redis GET"):
        raise RedisDown("chat_id=5551234")
    (span,) = spans.get_finished_spans()
    assert span.status.description == "ConnectionError"
    assert "5551234" not in everything(span)
```

Звичайний `start_as_current_span` цей тест не пройшов би: він сам записує повідомлення помилки. Саме тому в проєкті є власний `outside`.

## Чого це не вирішує { #limits }

- Текст SQL безпечний, лише поки значення передано параметрами. Склеїш рядок руками — вони потраплять у трасування (і відкриють шлях SQL-ін'єкції).
- Рядок журналу досі містить повну адресу запиту. Журнал лежить на сервері, але правило для нього те саме: не зберігай довше, ніж треба.
- Трасування не розбудить уночі. Для цього потрібні метрики й сповіщення.

Далі — [Контрольна точка](checkpoint.md).

**Офіційна документація:** [FastAPI: OpenTelemetry, Inspect errors](https://fastapi.tiangolo.com/advanced/opentelemetry/#inspect-errors) — що містять журнали помилок; [OpenTelemetry: Handling sensitive data](https://opentelemetry.io/docs/security/handling-sensitive-data/) — як не збирати зайвого.
