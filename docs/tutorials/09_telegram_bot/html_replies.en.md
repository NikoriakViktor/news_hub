---
title: "Telegram Bot HTML: Escaping Text and the 4096 Limit"
description: "Why Telegram rejects a bot message with HTML: less-than, greater-than and ampersand signs, escaping text and links, and splitting messages over 4096."
---

# Telegram Bot HTML: Escaping Text and the 4096 Limit

**In short.** If the text contains `<`, `>` or `&` outside a tag, Telegram rejects the whole message and the person sees nothing. Escape every foreign text with `html.escape` before putting it into HTML. Split a message longer than 4096 characters between lines so that a tag is not torn.

> Step 9 · chapter 2 of 5. Code: [`news_hub/bot/formatting.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/formatting.py), [`news_hub/bot/views.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/views.py), [`tests/unit/test_bot_formatting.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/tests/unit/test_bot_formatting.py).
> Example: [`examples/telegram_bot/html_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/html_demo.py).
> Theory: [Part IX. Integrations](../../09_integrations/README.md).

> **What you will take from this chapter.** You will see how one name with `&` makes the bot mute for a whole user, and why nobody finds out about it. You will learn two tiny functions, `esc` and `link`, that close this hole for any text from outside. And you will cut a long message so that Telegram accepts every part.

## The Task { #task }

Remember the simple bot from [chapter 1](bot_structure.md#plain-python)? Olena got a greeting, but the user named `Tom & Jerry` did not:

```text
  '/start'     від 'Tom & Jerry'   → ok=False Bad Request: can't parse entities: unsupported entity at byte offset 15
```

The bot of News Hub replies with `parse_mode=HTML` (`DefaultBotProperties` in `create_bot`): `<b>`, `<i>`, `<a href>`. Telegram parses the markup itself and **rejects the whole message** if `<`, `>` or `&` stand outside a tag. And things from outside keep getting into the bot's text: a name from a profile, a news headline from rbc.ua, a subscription keyword, the text of an API error.

No such text may make the bot mute, and a long reply (a digest, a notification with dozens of news items) must not run into the Telegram limit of 4096 characters per message.

??? question "Think: why HTML at all? Why not send plain text, where `&` is simply `&`?"
    Without markup there are no bold headlines, no italics with the source and time, and most importantly no **links with text**. A news item in the bot is a headline you can tap. In plain text you would have to print a long URL under every headline, and a list of five news items would take three screens.

    So we need HTML. Therefore we also need to know how to insert text from outside into it correctly.

## The Idea: a Print Shop and Somebody Else's Text { #idea }

Picture a print shop where a typesetter puts a text together from metal letters, and some "letters" are really commands to the machine: `<b>` means "bold from here", `&` means "a special sign comes now". A customer brings their name, and the typesetter puts it into the frame as it is. If there is a `<` or `&` in the name, the machine takes it for a command, does not find its end and stops the whole print run.

An experienced typesetter does it simply: every "dangerous" letter of somebody else's text is replaced with its **safe double**: `&lt;` instead of `<`, `&amp;` instead of `&`. On paper the same `<` comes out, but the machine no longer takes it for a command.

That is **escaping**. There is one rule: somebody else's text always goes through the "doubles", and our own commands (`<b>`, `<a>`) we put around it ourselves.

## The Problem: a Name Without Escaping { #problem }

The simplest greeting is an f-string with a name:

```python
await message.answer(f"Привіт, <b>{user.first_name}</b>!")
```

`first_name` is what the user wrote in their profile. [`html_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/html_demo.py) sends this line with a real aiogram `Bot` against the double for three names (run from the step folder: `python ../../examples/telegram_bot/html_demo.py`). In the output, `надіслано` means "sent":

```text
--- f-рядок
'Олена'       : надіслано
'<Олена>'     : TelegramBadRequest: Bad Request: can't parse entities: unexpected character at byte offset 11
'Tom & Jerry' : TelegramBadRequest: Bad Request: can't parse entities: unsupported entity at byte offset 15
```

??? question "Think: the user `Tom & Jerry` writes `/start`. What do they see? And what do we see?"
    They see **silence**. The message is not sent, and nothing appears in the chat. It seems to them that the bot is broken, and they leave.

    We see a `TelegramBadRequest` exception in the log, among hundreds of other lines. Neither they nor we will notice the problem until somebody complains.

    The same risk is in every news headline: `Бюджет & податки` (Budget & taxes), `ціна < 100 грн` (price < 100 UAH). One such headline, and the whole page of five news items will not open.

??? question "Think: what does “offset 11” point to in the string `Привіт, <b><Олена>!`?"
    To the place where parsing stopped. Count the characters from zero: `Привіт, <b>` (Hello, <b>) is 11 characters (0–10), so character 11 is the `<` of the name. For `Привіт, <b>Tom & Jerry` character 15 is `&`. The error shows the **outside** character, not our markup: the `<b>` before it was read correctly.

    The double counts characters. The real Telegram writes "byte offset" in the error text, so for Cyrillic (2 bytes per letter in UTF-8) its number may differ: `len("Привіт, <b>".encode())` is 17. The conclusion is the same: look for the text from outside.

The rules of Telegram HTML, as the double checks them (`html_error` in `tests/telegram_twin.py`; `None` means the markup is correct):

```text
--- правила HTML Telegram (як їх перевіряє двійник; None — розмітка правильна)
'5 < 7'                          → Bad Request: can't parse entities: unexpected character at byte offset 2
'Олена & Ко'                     → Bad Request: can't parse entities: unsupported entity at byte offset 6
'<script>x</script>'             → Bad Request: can't parse entities: unsupported start tag "script" at byte offset 0
'<b>без кінця'                   → Bad Request: can't parse entities: can't find end tag corresponding to start tag "b"
'<b><i>навхрест</b></i>'         → Bad Request: can't parse entities: can't find end tag corresponding to start tag "b"
'<b>жирний</b> і <i>курсив</i>'  → None
'5 &lt; 7 &amp;&amp; 7 &gt; 5'   → None
```

The allowed tags are only those from the Bot API documentation: `b`, `strong`, `i`, `em`, `u`, `ins`, `s`, `strike`, `del`, `span`, `tg-spoiler`, `a`, `tg-emoji`, `code`, `pre`, `blockquote`. The entities are `&lt;`, `&gt;`, `&amp;`, `&quot;` and numeric `&#…;`.

## Change 1: `esc` and `link` { #escape }

```python title="news_hub/bot/formatting.py"
def esc(text: str) -> str:
    """Text → safe for Telegram HTML: & < > (quotes outside an attribute are not needed)."""
    return html.escape(text, quote=False)


def link(url: str, title: str) -> str:
    return f'<a href="{html.escape(url, quote=True)}">{esc(title)}</a>'
```

Let us read it line by line:

- `html.escape(text, quote=False)` — the standard library: `&` → `&amp;`, `<` → `&lt;`, `>` → `&gt;`. Quotes stay: outside an attribute they do not break the markup.
- `html.escape(url, quote=True)` — in an `href="…"` attribute a `"` quote would close the attribute, so here quotes are escaped too.
- `link(...)` — the URL and the link text are escaped **separately**, each by its own rule.

```text
--- esc і link
'&lt;Олена &amp; Ко&gt;'
'<a href="https://example.com/?q=&quot;x&quot;&amp;a=1">&lt;Заголовок&gt;</a>'
```

??? question "Think: what if you escape an already escaped text once more? What happens to `&amp;`?"
    `esc("&amp;")` gives `&amp;amp;`, and the person will see `&amp;` on the screen instead of `&`. So you escape **once, at the boundary**: where the outside text first gets into HTML. In News Hub that is always `views.py` or `notify.py`, where a string is assembled from API data. In the API and in the database the data lies raw, without escaping: the Mini App and Swagger must get the real headline, not `&amp;`.

The rule for the whole project (it is also written in the step's `CLAUDE.md`): **everything that came from outside**, a name, a headline, a keyword, an error text, goes into the text only through `esc` or `link`. Our own markup (`<b>`, `<i>`) we write ourselves around the already escaped text:

```python title="news_hub/bot/views.py (fragment)"
def greeting(name: str) -> str:
    return (f"Привіт, <b>{esc(name)}</b>! 👋\n"
            "Я — бот новинного агрегатора news_hub: збираю свіжі новини з українських сайтів, "
            "показую головне й пишу сам, коли з'являється те, що тобі цікаво.\n\n"
            "Кнопки меню — внизу екрана.\n\n" + HELP)


def hint(text: str) -> str:
    shown = text if len(text) <= 40 else text[:39] + "…"
    return (f"🤔 Не зрозумів «{esc(shown)}».\n"
            "Скористайся кнопками внизу або напиши, наприклад: «новини 5», «пошук бюджет» "
            "чи питання зі знаком «?» — «Що з курсом гривні?»")
```

Note `hint`: even a text the person has **just** written to the bot is returned escaped. Otherwise `привіт <3` would make the bot mute in reply to their own message.

In constant texts we write `<` as `&lt;` right away: `/subscribe &lt;слово&gt;` (word) in `HELP`.

The same in a news card: the headline and the URL came from the API, so they go only through `link`. Here is the first card of the feed from [`bot_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/bot_demo.py):

```text
<b>1.</b> <b><a href="https://www.rbc.ua/rus/news/skilki-koshtue-gurtozhitok-2025-tsini-universitetah-1753704354.html">Скільки коштує гуртожиток у 2025: ціни в університетах Києва, Львова та Харкова</a></b>
<i>rbc.ua · щойно</i>
```

## The Result: a Name with `<` and `&` { #result }

The same `html_demo.py`, but with `esc`:

```text
--- esc
'Олена'       : надіслано
'<Олена>'     : надіслано
'Tom & Jerry' : надіслано
```

The first line of the bot's real greeting for `<Олена & Ко>` (Olena & Co), the length of the whole greeting and the verdict of `html_error`:

```text
Привіт, <b>&lt;Олена &amp; Ко&gt;</b>! 👋
1125 None
```

In Telegram the person will see «Привіт, **<Олена & Ко>**! 👋»: Telegram itself turns `&lt;` back into `<`.

The double rejects invalid HTML, so **every** reply it accepted in the tests is also a markup check. A separate test for the name:

```python title="tests/integration/test_bot.py (fragment)"
async def test_start_shows_menu_and_escapes_user_name(telegram: BotHarness) -> None:
    """A Telegram name can contain anything; it goes into HTML escaped; the menu is a reply keyboard."""
    [reply] = await telegram.say("/start", first_name="<Олена & Ко>")
    assert "<b>&lt;Олена &amp; Ко&gt;</b>" in reply
    assert "/subscribe &lt;слово&gt;" in reply
```

## Change 2: a Long Message — Cut Between Lines { #split }

Telegram accepts up to 4096 characters (`MAX_MESSAGE = 4096`). A notification with twenty news items or a digest for a day easily exceeds that.

??? question "Think: what is the simplest way to cut a long text into parts of 4000 characters? What can go wrong with such a cut?"
    The simplest is slices: `[text[i:i + 4000] for i in range(0, len(text), 4000)]`. The starter template of the bot did it that way (`split_long_message`).

    But a slice does not know about HTML. It can fall inside `<b>…</b>` or `&amp;`, and then the part becomes invalid.

A check on 400 lines of `<b>NNN</b> Олена &amp; Ко` (the test `test_old_split_cuts_inside_markup` does the same):

```python
text = "\n".join(f"<b>{number:03}</b> Олена &amp; Ко" for number in range(400))
chunks = [text[i: i + 4000] for i in range(0, len(text), 4000)]
print("частин:", len(chunks), [len(chunk) for chunk in chunks])
print("помилки:", [html_error(chunk) for chunk in chunks])
print("кінець частини 2:", repr(chunks[1][-12:]))
```

The output labels mean: `частин` is "parts", `помилки` is "errors", `кінець частини 2` is "end of part 2".

```text
--- старий розріз кожні 4000 символів
частин: 3 [4000, 4000, 2399]
помилки: [None, "Bad Request: can't parse entities: unsupported entity at byte offset 3999", None]
кінець частини 2: '</b> Олена &'
```

The second part ends with `&`, half of `&amp;`. Telegram will reject it, and the user will get the first and third parts without the middle.

The bot assembles a message from **lines**, and every line is whole HTML (we assembled it ourselves through `esc`/`link`). So we divide only between lines:

```python title="news_hub/bot/formatting.py"
def split_message(lines: list[str], limit: int = MAX_MESSAGE) -> list[str]:
    """Lines → parts ≤ limit, cut only between lines. A line longer than limit is truncated as text."""
    parts: list[str] = []
    current = ""
    for line in lines:
        if len(line) > limit:
            line = line[: limit - 1] + "…"          # only for lines without markup (we do not build such long ones with markup)
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > limit:
            parts.append(current)
            current = line
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts
```

Step by step on 200 lines of 101 characters (`<b>000</b> я…я`):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["lines 1–40"]
        direction LR
        a1["candidate = current<br>+ newline + line"] --> a2{"len ≤ 4096?"} -- yes --> a3["current = candidate<br>after the 40th: 4079"]
    end
    subgraph S2 ["line 41"]
        direction LR
        b1["candidate: 4079 + 1 + 101<br>= 4181"] --> b2{"len ≤ 4096?"} -- no --> b3["parts += current (4079)<br>current = line 41"]
    end
    subgraph S3 ["lines 42–200"]
        direction LR
        c1["the same:<br>40 lines each"] --> c2["end of the loop:<br>parts += current"]
    end
    subgraph S4 ["result"]
        direction LR
        d1["5 parts<br>of 4079 characters"] --> d2["each is valid HTML<br>lines intact"]
    end
    S1 --> S2 --> S3 --> S4

    class a1,b1,c1,c2 step
    class a2,b2 decision
    class a3,b3 warning
    class d1,d2 success
```

The check (the test `test_split_only_between_lines` does the same). `усі валідні` means "all valid", `нічого не загубилось` means "nothing got lost":

```text
--- split_message: розріз лише між рядками
частин: 5 [4079, 4079, 4079, 4079, 4079]
усі валідні: True
нічого не загубилось: True
```

Glue the parts back together and you get the same 200 lines: not one is cut.

A single line longer than the limit is cut to 4096 characters with `…` at the end. That is safe only for a line without markup, so the bot does not build long lines with markup: one line is one news item.

`answer_lines` in `handlers.py` replies in parts:

```python title="news_hub/bot/handlers.py (fragment)"
async def answer_lines(message: Message, lines: list[str],
                       reply_markup: InlineKeyboardMarkup | ReplyKeyboardMarkup | None = None) -> None:
    """A long text goes as several messages (cut between lines); the buttons are under the last one."""
    parts = split_message(lines)
    for number, part in enumerate(parts, 1):
        await message.answer(part, disable_web_page_preview=True,
                             reply_markup=reply_markup if number == len(parts) else None)
```

- the buttons go only under the **last** part, so that «Старіші ➡️» (Older) stands below the end of the list;
- `disable_web_page_preview=True` removes the preview of the first link: in a list of ten news items it only takes up the screen.

??? question "Think: the bot does not send the «📰 Новини» feed in parts but **changes** one message with the «Старіші ➡️» button. What if a page of five long news items does not fit into 4096?"
    A message can be changed only into **one** new one: it cannot be split. So `news_page` in `views.py` watches the size itself: it adds cards one by one, and if the next one will not fit (with a margin of 50 characters), it stops. The rest of the news goes to the next page through «Старіші ➡️»:

    ```python title="news_hub/bot/views.py (fragment news_page)"
    for number, card in enumerate(items[:size], offset + 1):
        line = card_line(number, card, now)
        header = f"{title} · {offset + 1}–{offset + len(shown) + 1}"
        if len(header + "\n\n" + "\n\n".join([*lines, line])) > MAX_MESSAGE - 50:
            break
        lines.append(line)
        shown.append(card)
    ```

    And if a screen is still longer than 4096, `show` sends it as new messages through `answer_lines` instead of changing the old one.

## What Else Is in `formatting.py` { #more }

Next to the HTML live other small pure functions used by both the bot and the sending. They are tested by `tests/unit/test_bot_formatting.py`:

- `normalize_keyword` — a subscription word: one word, 2–40 characters (letters, digits, apostrophe, hyphen), case-insensitive; otherwise `None`. Details are in [chapter 3](subscriptions_notify.md#subscriptions).
- `matches(keyword, title)` — whether some word of the headline **starts** with the keyword: `бюджет` (budget) finds `бюджету` but not `наддбюджетні`.
- `relative_time`, `published_at` — «щойно» (just now), «15 хв тому» (15 min ago) for the cards.

```text
$ pytest -q tests/unit/test_bot_formatting.py tests/unit/test_bot_input.py
71 passed in 6.57s
```

## The Rule { #rule }

!!! tip "The rule"
    Everything that came from outside goes into the text only through `esc` (text) or `link` (URL and title), once, where the text becomes HTML. Assemble a message from lines, each of them whole HTML, and divide it between lines with `split_message`, never by slicing the string `text[i:i+N]`. Check with a test with `<` and `&` in the data, not only with an "ordinary" name.

## Summary { #summary }

1. **Telegram rejects the whole message** with `<`, `>` or `&` outside a tag, and the person sees silence.
2. **`esc`** is for text, **`link`** for links: the URL and the title are escaped separately.
3. **Escape once, at the boundary**: data in the API is raw, `views.py` and `notify.py` assemble the HTML.
4. **Cut only between lines** (`split_message`); the buttons go under the last part.
5. **The double checks HTML** in every test, so broken markup fails in CI and not for a user.

## Reference { #reference }

| Entry | What it does |
|---|---|
| `esc(text)` | `html.escape(text, quote=False)`: `&` → `&amp;`, `<` → `&lt;`, `>` → `&gt;` |
| `link(url, title)` | `<a href="…">…</a>`; the URL with `quote=True`, the title through `esc` |
| `split_message(lines, limit=4096)` | parts ≤ `limit`, cut between lines |
| `answer_lines(message, lines, markup)` | sends the parts; the buttons go under the last one |
| `MAX_MESSAGE` | 4096, the Telegram limit for the text of a message |
| `html_error(text)` | (the double) the Telegram error text or `None` |

## Check Yourself { #check }

1. Why does `esc` call `html.escape(..., quote=False)`, but `link` uses `quote=True` for the URL?
2. A news headline is `Ціни < 100 грн & знижки` (Prices < 100 UAH & discounts). In which place of the code must it be escaped, and how many times?
3. Why does `split_message` take a list of lines and not one long string?

??? success "Answers"

    1. Outside an attribute a quote does not break the markup, while in `href="…"` it would close the attribute.
    2. Once, where the headline becomes part of HTML: `link(url, title)` in `views.py` or `notify.py`. In the API and the database it lies raw.
    3. Because line boundaries are safe places to cut: every line is whole HTML. In one long string the function would not know where a tag ends.

**Next:** [Telegram Bot Broadcast Message: Handle 429 and 403](subscriptions_notify.md) — messages the bot sends on its own, without a command.

**Official documentation:** [Telegram: Formatting options](https://core.telegram.org/bots/api#formatting-options) — the allowed HTML tags.
