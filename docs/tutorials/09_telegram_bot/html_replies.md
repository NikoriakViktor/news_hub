---
title: "Telegram бот HTML: екранування тексту і межа 4096"
description: "Чому Telegram не показує повідомлення бота з HTML: символи менше, більше й амперсанд, екранування тексту й посилань, поділ повідомлення до 4096 знаків."
---

# Telegram бот HTML: екранування тексту і межа 4096

**Коротко.** Якщо в тексті є `<`, `>` або `&` поза тегом, Telegram відхиляє все повідомлення, і людина не бачить нічого. Екрануй кожен чужий текст через `html.escape` перед тим, як вставити його в HTML. Повідомлення, довше за 4096 символів, діли між рядками, щоб не розірвати тег.

> Крок 9 · розділ 2 з 5. Код: [`news_hub/bot/formatting.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/formatting.py), [`news_hub/bot/views.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/views.py), [`tests/unit/test_bot_formatting.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/tests/unit/test_bot_formatting.py).
> Приклад: [`examples/telegram_bot/html_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/html_demo.py).
> Теорія: [Частина IX. Інтеграції](../../09_integrations/README.md).

> **Що ти винесеш з цього розділу.** Ти побачиш, як одне ім'я з `&` робить бота німим для цілого користувача, і чому про це ніхто не дізнається. Ти навчишся двом маленьким функціям, `esc` і `link`, які закривають цю діру для будь-якого чужого тексту. І ти розріжеш довге повідомлення так, щоб Telegram прийняв кожну частину.

## Задача { #task }

Пам'ятаєш простого бота з [розділу 1](bot_structure.md#plain-python)? Олена отримала привітання, а користувач з іменем `Tom & Jerry` — ні:

```text
  '/start'     від 'Tom & Jerry'   → ok=False Bad Request: can't parse entities: unsupported entity at byte offset 15
```

Бот News Hub відповідає з `parse_mode=HTML` (`DefaultBotProperties` у `create_bot`): `<b>`, `<i>`, `<a href>`. Telegram розбирає розмітку сам і **відхиляє все повідомлення**, якщо `<`, `>` чи `&` стоять поза тегом. А в текст бота постійно потрапляє чуже: ім'я з профілю, заголовок новини з rbc.ua, ключове слово підписки, текст помилки API.

Треба, щоб жоден такий текст не робив бота німим, і щоб довга відповідь (дайджест, сповіщення з десятками новин) не впиралась у ліміт Telegram — 4096 символів на повідомлення.

??? question "Подумай: навіщо взагалі HTML? Чому б не надсилати простий текст, де `&` — це просто `&`?"
    Без розмітки немає жирних заголовків, курсиву з джерелом і часом, а головне — **посилань з текстом**. Новина в боті — це заголовок, на який можна натиснути. Простим текстом довелося б друкувати довгу URL-адресу під кожним заголовком, і список з п'яти новин займав би три екрани.

    Тож HTML нам потрібен. Отже, потрібно й уміти правильно вставляти в нього чужий текст.

## Ідея: друкарня і чужий текст { #idea }

Уяви друкарню, де набирач складає текст з металевих літер, а деякі «літери» — насправді команди машині: `<b>` означає «далі жирним», `&` — «зараз буде спеціальний знак». Клієнт приносить своє ім'я, і набирач ставить його в рамку як є. Якщо в імені трапиться `<` чи `&`, машина сприйме його як команду, не знайде її кінця і зупинить увесь тираж.

Досвідчений набирач робить просто: кожну «небезпечну» літеру з чужого тексту замінює її **безпечним двійником** — `&lt;` замість `<`, `&amp;` замість `&`. На папері вийде те саме `<`, але машина вже не сприйме його як команду.

Це і є **екранування**. Правило одне: чужий текст завжди проходить крізь «двійників», а свої команди (`<b>`, `<a>`) ми ставимо самі навколо нього.

## Проблема: ім'я без екранування { #problem }

Найпростіше привітання — f-рядок з іменем:

```python
await message.answer(f"Привіт, <b>{user.first_name}</b>!")
```

`first_name` — те, що користувач написав у профілі. [`html_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/html_demo.py) надсилає цей рядок справжнім `Bot` з aiogram проти двійника для трьох імен (запуск з папки кроку: `python ../../examples/telegram_bot/html_demo.py`):

```text
--- f-рядок
'Олена'       : надіслано
'<Олена>'     : TelegramBadRequest: Bad Request: can't parse entities: unexpected character at byte offset 11
'Tom & Jerry' : TelegramBadRequest: Bad Request: can't parse entities: unsupported entity at byte offset 15
```

??? question "Подумай: користувач `Tom & Jerry` пише `/start`. Що він бачить? А що бачимо ми?"
    Він бачить **тишу**. Повідомлення не надіслано, і в чаті нічого не з'являється. Йому здається, що бот зламаний, і він іде геть.

    Ми бачимо виняток `TelegramBadRequest` у журналі — серед сотень інших рядків. Ні він, ні ми не помітимо проблеми, доки хтось не поскаржиться.

    Той самий ризик у кожному заголовку новини: «Бюджет & податки», «ціна < 100 грн». Один такий заголовок — і вся сторінка з п'яти новин не відкриється.

??? question "Подумай: на що вказує «offset 11» у рядку `Привіт, <b><Олена>!`?"
    На місце, де розбір зупинився. Порахуй символи від нуля: `Привіт, <b>` — це 11 символів (0–10), тож символ 11 — це `<` з імені. Для `Привіт, <b>Tom & Jerry` символ 15 — це `&`. Помилка показує **чужий** символ, а не нашу розмітку: `<b>` перед ним прочитано правильно.

    Двійник рахує символи. Справжній Telegram у тексті помилки пише «byte offset», тож для кирилиці (2 байти на літеру в UTF-8) його число може бути іншим: `len("Привіт, <b>".encode())` — 17. Висновок той самий: шукати треба чужий текст.

Правила HTML Telegram, як їх перевіряє двійник (`html_error` у `tests/telegram_twin.py`; `None` — розмітка правильна):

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

Дозволені теги — лише з документації Bot API: `b`, `strong`, `i`, `em`, `u`, `ins`, `s`, `strike`, `del`, `span`, `tg-spoiler`, `a`, `tg-emoji`, `code`, `pre`, `blockquote`. Сутності — `&lt;`, `&gt;`, `&amp;`, `&quot;` і числові `&#…;`.

## Зміна 1: `esc` і `link` { #escape }

```python title="news_hub/bot/formatting.py"
def esc(text: str) -> str:
    """Текст → безпечний для HTML Telegram: & < > (лапки поза атрибутом не потрібні)."""
    return html.escape(text, quote=False)


def link(url: str, title: str) -> str:
    return f'<a href="{html.escape(url, quote=True)}">{esc(title)}</a>'
```

Прочитаймо по рядках:

- `html.escape(text, quote=False)` — стандартна бібліотека: `&` → `&amp;`, `<` → `&lt;`, `>` → `&gt;`. Лапки лишаються: поза атрибутом вони не ламають розмітку.
- `html.escape(url, quote=True)` — в атрибуті `href="…"` лапка `"` закрила б атрибут, тому тут екрануються й лапки.
- `link(...)` — URL і текст посилання екрануються **окремо**, кожен за своїм правилом.

```text
--- esc і link
'&lt;Олена &amp; Ко&gt;'
'<a href="https://example.com/?q=&quot;x&quot;&amp;a=1">&lt;Заголовок&gt;</a>'
```

??? question "Подумай: а якщо екранувати вже екранований текст ще раз? Що станеться з `&amp;`?"
    `esc("&amp;")` дає `&amp;amp;`, і людина побачить на екрані `&amp;` замість `&`. Тому екранують **один раз, на межі**: там, де чужий текст уперше потрапляє в HTML. У News Hub це завжди `views.py` чи `notify.py`, де рядок складається з даних API. В API й у базі дані лежать сирими, без екранування: Mini App і Swagger мають отримати справжній заголовок, а не `&amp;`.

Правило для всього проєкту (воно записане і в `CLAUDE.md` кроку): **усе, що прийшло ззовні** — ім'я, заголовок, ключове слово, текст помилки — іде в текст лише через `esc` або `link`. Свою розмітку (`<b>`, `<i>`) пишемо самі навколо вже екранованого тексту:

```python title="news_hub/bot/views.py (фрагмент)"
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

Зверни увагу на `hint`: навіть текст, який людина **щойно** написала боту, повертається екранованим. Інакше «привіт <3» зробив би бота німим у відповідь на її власне повідомлення.

У сталих текстах `<` пишемо одразу як `&lt;`: `/subscribe &lt;слово&gt;` у `HELP`.

Те саме в картці новини: заголовок і URL прийшли з API, тож вони йдуть лише через `link`. Ось перша картка стрічки з [`bot_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/bot_demo.py):

```text
<b>1.</b> <b><a href="https://www.rbc.ua/rus/news/skilki-koshtue-gurtozhitok-2025-tsini-universitetah-1753704354.html">Скільки коштує гуртожиток у 2025: ціни в університетах Києва, Львова та Харкова</a></b>
<i>rbc.ua · щойно</i>
```

## Результат: ім'я з `<` і `&` { #result }

Той самий `html_demo.py`, але з `esc`:

```text
--- esc
'Олена'       : надіслано
'<Олена>'     : надіслано
'Tom & Jerry' : надіслано
```

Перший рядок справжнього привітання бота для `<Олена & Ко>`, довжина всього привітання і вердикт `html_error`:

```text
Привіт, <b>&lt;Олена &amp; Ко&gt;</b>! 👋
1125 None
```

У Telegram людина побачить «Привіт, **<Олена & Ко>**! 👋» — Telegram сам перетворить `&lt;` назад на `<`.

Двійник відхиляє невалідний HTML, тому **кожна** відповідь, яку він прийняв у тестах, — ще й перевірка розмітки. Окремий тест на ім'я:

```python title="tests/integration/test_bot.py (фрагмент)"
async def test_start_shows_menu_and_escapes_user_name(telegram: BotHarness) -> None:
    """Ім'я в Telegram може містити будь-що — у HTML воно йде екранованим; меню — reply-клавіатура."""
    [reply] = await telegram.say("/start", first_name="<Олена & Ко>")
    assert "<b>&lt;Олена &amp; Ко&gt;</b>" in reply
    assert "/subscribe &lt;слово&gt;" in reply
```

## Зміна 2: довге повідомлення — різати між рядками { #split }

Telegram приймає до 4096 символів (`MAX_MESSAGE = 4096`). Сповіщення з двадцятьма новинами чи дайджест за день легко це перевищують.

??? question "Подумай: як найпростіше розрізати довгий текст на частини по 4000 символів? Що в такому розрізі може піти не так?"
    Найпростіше — зрізами: `[text[i:i + 4000] for i in range(0, len(text), 4000)]`. Так робив стартовий шаблон бота (`split_long_message`).

    Але зріз не знає про HTML. Він може припасти всередину `<b>…</b>` чи `&amp;`, і тоді частина стане невалідною.

Перевірка на 400 рядках `<b>NNN</b> Олена &amp; Ко` (те саме робить тест `test_old_split_cuts_inside_markup`):

```python
text = "\n".join(f"<b>{number:03}</b> Олена &amp; Ко" for number in range(400))
chunks = [text[i: i + 4000] for i in range(0, len(text), 4000)]
print("частин:", len(chunks), [len(chunk) for chunk in chunks])
print("помилки:", [html_error(chunk) for chunk in chunks])
print("кінець частини 2:", repr(chunks[1][-12:]))
```

```text
--- старий розріз кожні 4000 символів
частин: 3 [4000, 4000, 2399]
помилки: [None, "Bad Request: can't parse entities: unsupported entity at byte offset 3999", None]
кінець частини 2: '</b> Олена &'
```

Друга частина закінчується на `&` — половина `&amp;`. Telegram відхилить її, і користувач отримає першу й третю частини без середини.

Бот складає повідомлення з **рядків**, і кожен рядок — цілий HTML (його ми склали самі через `esc`/`link`). Тому ділимо лише між рядками:

```python title="news_hub/bot/formatting.py"
def split_message(lines: list[str], limit: int = MAX_MESSAGE) -> list[str]:
    """Рядки → частини ≤ limit, розріз лише між рядками. Рядок, довший за limit, обрізається як текст."""
    parts: list[str] = []
    current = ""
    for line in lines:
        if len(line) > limit:
            line = line[: limit - 1] + "…"          # лише для рядків без розмітки (ми їх такими не складаємо)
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

Покроково на 200 рядках по 101 символу (`<b>000</b> я…я`):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["рядки 1–40"]
        direction LR
        a1["candidate = current<br>+ перенос рядка + line"] --> a2{"len ≤ 4096?"} -- так --> a3["current = candidate<br>після 40-го: 4079"]
    end
    subgraph S2 ["рядок 41"]
        direction LR
        b1["candidate: 4079 + 1 + 101<br>= 4181"] --> b2{"len ≤ 4096?"} -- ні --> b3["parts += current (4079)<br>current = рядок 41"]
    end
    subgraph S3 ["рядки 42–200"]
        direction LR
        c1["те саме:<br>по 40 рядків"] --> c2["кінець циклу:<br>parts += current"]
    end
    subgraph S4 ["результат"]
        direction LR
        d1["5 частин<br>по 4079 символів"] --> d2["кожна — валідний HTML<br>рядки цілі"]
    end
    S1 --> S2 --> S3 --> S4

    class a1,b1,c1,c2 step
    class a2,b2 decision
    class a3,b3 warning
    class d1,d2 success
```

Перевірка (те саме робить тест `test_split_only_between_lines`):

```text
--- split_message: розріз лише між рядками
частин: 5 [4079, 4079, 4079, 4079, 4079]
усі валідні: True
нічого не загубилось: True
```

Склей частини назад — отримаєш ті самі 200 рядків: жоден не розрізаний.

Один рядок, довший за ліміт, обрізається до 4096 символів з `…` в кінці. Це безпечно лише для рядка без розмітки, тому бот довгих рядків з розміткою не складає: один рядок — одна новина.

Частинами відповідає `answer_lines` у `handlers.py`:

```python title="news_hub/bot/handlers.py (фрагмент)"
async def answer_lines(message: Message, lines: list[str],
                       reply_markup: InlineKeyboardMarkup | ReplyKeyboardMarkup | None = None) -> None:
    """Довгий текст — кількома повідомленнями (розріз між рядками); кнопки — під останнім."""
    parts = split_message(lines)
    for number, part in enumerate(parts, 1):
        await message.answer(part, disable_web_page_preview=True,
                             reply_markup=reply_markup if number == len(parts) else None)
```

- кнопки — лише під **останньою** частиною, щоб «Старіші ➡️» стояли під кінцем списку;
- `disable_web_page_preview=True` прибирає прев'ю першого посилання: у списку з десяти новин воно лише займає екран.

??? question "Подумай: стрічку «📰 Новини» бот не надсилає частинами, а **змінює** одне повідомлення кнопкою «Старіші ➡️». Що робити, якщо сторінка з п'яти довгих новин не влазить у 4096?"
    Змінити повідомлення можна лише на **одне** нове: розрізати його неможливо. Тому `news_page` у `views.py` сама стежить за розміром: додає картки по одній, і якщо наступна не влізе (з запасом 50 символів), зупиняється. Решта новин піде на наступну сторінку через «Старіші ➡️»:

    ```python title="news_hub/bot/views.py (фрагмент news_page)"
    for number, card in enumerate(items[:size], offset + 1):
        line = card_line(number, card, now)
        header = f"{title} · {offset + 1}–{offset + len(shown) + 1}"
        if len(header + "\n\n" + "\n\n".join([*lines, line])) > MAX_MESSAGE - 50:
            break
        lines.append(line)
        shown.append(card)
    ```

    А якщо екран усе ж довший за 4096, `show` надсилає його новими повідомленнями через `answer_lines` замість того, щоб змінювати старе.

## Що ще в `formatting.py` { #more }

Поруч з HTML живуть інші маленькі чисті функції, якими користуються і бот, і розсилка. Їх тестує `tests/unit/test_bot_formatting.py`:

- `normalize_keyword` — слово підписки: одне слово, 2–40 символів (літери, цифри, апостроф, дефіс), без регістру; інакше `None`. Детально — у [розділі 3](subscriptions_notify.md#subscriptions).
- `matches(keyword, title)` — чи **починається** якесь слово заголовка з ключового: «бюджет» знаходить «бюджету», але не «наддбюджетні».
- `relative_time`, `published_at` — «щойно», «15 хв тому» для карток.

```text
$ pytest -q tests/unit/test_bot_formatting.py tests/unit/test_bot_input.py
71 passed in 6.57s
```

## Правило { #rule }

!!! tip "Правило"
    Усе, що прийшло ззовні, — у текст лише через `esc` (текст) або `link` (URL і назва), один раз, там, де текст стає HTML. Повідомлення складай з рядків, кожен — цілий HTML, і діли його `split_message` між рядками, ніколи зрізом рядка `text[i:i+N]`. Перевіряй тестом з `<` і `&` у даних, а не лише зі «звичайним» ім'ям.

## Підсумок { #summary }

1. **Telegram відхиляє все повідомлення** з `<`, `>` чи `&` поза тегом — і людина бачить тишу.
2. **`esc`** — для тексту, **`link`** — для посилань: URL і назва екрануються окремо.
3. **Екранують один раз, на межі**: дані в API сирі, HTML складають `views.py` і `notify.py`.
4. **Різати — лише між рядками** (`split_message`); кнопки — під останньою частиною.
5. **Двійник перевіряє HTML** у кожному тесті, тож зламана розмітка падає в CI, а не в користувача.

## Довідка { #reference }

| Запис | Що робить |
|---|---|
| `esc(text)` | `html.escape(text, quote=False)`: `&` → `&amp;`, `<` → `&lt;`, `>` → `&gt;` |
| `link(url, title)` | `<a href="…">…</a>`; URL з `quote=True`, назва через `esc` |
| `split_message(lines, limit=4096)` | частини ≤ `limit`, розріз між рядками |
| `answer_lines(message, lines, markup)` | надсилає частини; кнопки — під останньою |
| `MAX_MESSAGE` | 4096 — ліміт Telegram на текст повідомлення |
| `html_error(text)` | (двійник) текст помилки Telegram або `None` |

## Перевір себе { #check }

1. Чому `esc` викликає `html.escape(..., quote=False)`, а `link` для URL — `quote=True`?
2. Заголовок новини — `Ціни < 100 грн & знижки`. У якому місці коду його треба екранувати і скільки разів?
3. Чому `split_message` приймає список рядків, а не один довгий рядок?

??? success "Відповіді"

    1. Поза атрибутом лапка не ламає розмітку, а в `href="…"` вона закрила б атрибут.
    2. Один раз — там, де заголовок стає частиною HTML: `link(url, title)` у `views.py` або `notify.py`. В API й базі він лежить сирим.
    3. Бо межі рядків — безпечні місця для розрізу: кожен рядок — цілий HTML. В одному довгому рядку функція не знала б, де закінчується тег.

**Далі:** [Телеграм бот розсилка: підписки, помилки 429 і 403](subscriptions_notify.md) — повідомлення, які бот надсилає сам, без команди.

**Офіційна документація:** [Telegram: Formatting options](https://core.telegram.org/bots/api#formatting-options) — дозволені HTML-теги.
