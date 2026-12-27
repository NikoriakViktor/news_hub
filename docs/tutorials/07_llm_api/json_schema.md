---
title: "LLM structured output: відповідь у JSON через Pydantic"
description: "Як отримати від мовної моделі правильний JSON: схема з моделі Pydantic у запиті, перевірка model_validate_json, повтор з поясненням помилки і чому лише один."
---

# LLM structured output: відповідь у JSON через Pydantic

**Коротко.** Опиши потрібну відповідь моделлю Pydantic і використай її двічі: `model_json_schema()` передай у запит, а `model_validate_json()` перевірить результат. Схема зменшує кількість поганих відповідей, але не прибирає їх. Якщо перевірка не пройшла, повтори запит один раз із текстом помилки.

> Крок 7 · розділ 3 з 7. Код: [`news_hub/analysis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/analysis.py), [`news_hub/llm.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/llm.py) (`GenerateContentConfig`).
> Приклади: [`examples/integrations/llm_plain_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/llm_plain_demo.py), [`examples/llm_api/schema_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/schema_demo.py).
> Теорія: [LLM API: structured output](../../09_integrations/llm_api.md#structured-output), [`ConfigDict`: `extra`](../../02_typing_and_pydantic/config_dict.md#extra), [`ValidationError`: усі ключі](../../02_typing_and_pydantic/validation_error.md#structure).

> **Що ти винесеш з цього розділу.** Ти побачиш, як ламається ручна перевірка відповіді моделі, і заміниш її однією моделлю Pydantic, яка працює двічі: як JSON Schema в запиті (модель знає форму) і як перевірка відповіді (наш код не вірить на слово). Ти дізнаєшся, які погані відповіді бувають, як дати моделі другий шанс з конкретною помилкою і чому третього шансу немає.

## Задача { #task }

Модель відповідає **текстом**. Навіть коли її просять JSON, вона може додати «Звісно! Ось аналіз:», загорнути відповідь у блок коду, вигадати тональність «дуже погана», повернути зайве поле або обрізати відповідь на ліміті токенів. У базу ж має потрапити рівно чотири поля з дозволеними значеннями — або нічого.

## Спершу — простий Python { #plain-python }

Найпростіше — попросити JSON словами в промпті й перевірити відповідь своїми `if`. Так робить [`llm_plain_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/llm_plain_demo.py):

```python title="examples/integrations/llm_plain_demo.py (фрагмент)"
TOPICS = {"Політика", "Економіка", "Спорт", "Інше"}


def check_by_hand(text: str) -> str:
    """Розібрати відповідь і перевірити кожне поле своїм if."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        return f"не JSON: {error.msg}"
    if not isinstance(data, dict):
        return "не об'єкт"
    if data.get("category") not in TOPICS:
        return f"тема {data.get('category')!r} поза переліком"
    if not isinstance(data.get("summary"), str) or len(data["summary"]) < 5:
        return "summary: рядок від 5 символів"
    return f"ok: {data}"
```

Типові відповіді моделі, яку просили «поверни JSON» лише словами:

```text
$ python examples/integrations/llm_plain_demo.py
--- 2. «поверни JSON» лише словами: що приходить у відповідь
   чистий JSON    → ok: {'summary': 'НБУ знизив ставку', 'category': 'Економіка'}
   з передмовою   → не JSON: Expecting value
   у ```-блоці    → не JSON: Expecting value
   своя тема      → тема 'Фінанси' поза переліком
   обрізано       → не JSON: Unterminated string starting at
```

??? question "Подумай: ручна перевірка відсіяла чотири погані відповіді з п'яти. Що з нею не так?"
    Три речі.

    1. **Вона неповна.** Тут перевірено два поля з чотирьох. Тональність, ключові слова, зайві поля — ще десяток `if`, і кожен легко забути.
    2. **Вона повідомляє про першу помилку**, а не про всі. Якщо модель помилилась у двох полях, ти дізнаєшся лише про одне.
    3. **Модель не знає форми.** Опис «поверни JSON з полями…» — лише прохання словами. Модель не бачить, які значення дозволені, тож вигадує «Фінанси».

## Проблема { #problem }

Нам потрібно дві речі одночасно:

- **сказати моделі** точну форму відповіді — машинною мовою, а не словами;
- **перевірити відповідь** повністю, з усіма помилками і зрозумілим текстом для повтору.

І щоб це був **один** опис, а не два, які розійдуться при першій зміні.

## Ідея: бланк і контролер { #idea }

Уяви податкову декларацію. Тобі дають **бланк**: клітинки для кожного поля, список дозволених кодів, «не більше п'яти рядків». Ти заповнюєш, а **контролер** перевіряє кожну клітинку за тими самими правилами. Помилка — тобі повертають бланк з позначкою «рядок 3: код поза переліком». Удруге помилився — відмова.

| Податкова | News Hub |
|---|---|
| бланк з клітинками й переліками кодів | JSON Schema з `NewsAnalysis` у запиті до моделі |
| контролер з тими самими правилами | `NewsAnalysis.model_validate_json` у нашому коді |
| бланк з позначкою «рядок 3 — не так» | повторний промпт з текстом помилки |
| друга помилка — відмова | `InvalidLLMOutput` → `502`, у базу нічого |

Бланк і контролер беруть правила з **одного** джерела — моделі Pydantic.

## Зміна 1: схема — звичайна модель Pydantic { #schema }

```python title="news_hub/analysis.py (фрагмент)"
# Теми для моделі. «Новини» з URL rbc.ua — це розділ сайту, а не тема, тому його тут немає.
Topic = Literal["Політика", "Економіка", "Суспільство", "Спорт", "Світ", "Технології", "Інше"]
Sentiment = Literal["позитивна", "нейтральна", "негативна"]


class NewsAnalysis(BaseModel):
    """Що повертає модель — і що ми перевіряємо. Схему бачить і модель (JSON Schema у запиті)."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    summary: str = Field(min_length=5, max_length=300)
    category: Topic
    sentiment: Sentiment
    keywords: list[str] = Field(max_length=5)
```

Одна модель працює двічі: її бачить **і модель** (як JSON Schema у запиті), **і наш код** (як перевірку відповіді). Ось що отримує провайдер — `NewsAnalysis.model_json_schema()` з запуску [`schema_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/schema_demo.py) (вивід стиснуто до кількох рядків):

```json
{
  "additionalProperties": false,
  "description": "Що повертає модель — і що ми перевіряємо. Схему бачить і модель (JSON Schema у запиті).",
  "properties": {
    "summary": {"maxLength": 300, "minLength": 5, "title": "Summary", "type": "string"},
    "category": {
      "enum": ["Політика", "Економіка", "Суспільство", "Спорт", "Світ", "Технології", "Інше"],
      "title": "Category", "type": "string"
    },
    "sentiment": {"enum": ["позитивна", "нейтральна", "негативна"], "title": "Sentiment", "type": "string"},
    "keywords": {"items": {"type": "string"}, "maxItems": 5, "title": "Keywords", "type": "array"}
  },
  "required": ["summary", "category", "sentiment", "keywords"],
  "title": "NewsAnalysis",
  "type": "object"
}
```

| У Pydantic | У JSON Schema | Що це дає |
|---|---|---|
| `Literal[...]` | `enum` | модель обирає з переліку, а не вигадує |
| `extra="forbid"` | `"additionalProperties": false` | інших полів не буває |
| `Field(max_length=5)` для списку | `maxItems: 5` | не більше 5 ключових слів |
| `Field(min_length=5, max_length=300)` | `minLength`, `maxLength` | підсумок — речення, а не абзац |
| `str_strip_whitespace=True` | — | пробіли по краях прибирає Pydantic, до перевірки довжини |
| docstring класу | `description` | модель читає й опис |

??? question "Подумай: чому в переліку `Topic` немає «Новини», хоча саме це значення стоїть у колонці `category` для всіх 168 новин?"
    Бо «Новини» — це розділ **сайту**, а не тема. Якби «Новини» були в переліку, модель могла б обирати його як безпечний варіант «про все» — і ми отримали б те саме, що мали. Тест `test_topics_are_site_categories_except_news` перевіряє, що всі теми, крім «Інше», є серед `CATEGORIES` з `models.py`, а «Новини» серед них немає.

## Зміна 2: схема в запиті { #request }

```python title="news_hub/llm.py — GeminiClient.generate (фрагмент)"
        config = genai_types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",   # лише JSON…
            # …і саме такої структури. response_json_schema — повна JSON Schema; старіше поле response_schema
            # приймає лише підмножину OpenAPI і відхиляє схему з additionalProperties (extra="forbid") — 400
            response_json_schema=schema.model_json_schema(),
            temperature=0.2,                         # класифікація, а не творчість: менше випадковості
            max_output_tokens=self.max_tokens,
            automatic_function_calling=genai_types.AutomaticFunctionCallingConfig(disable=True),  # інструментів немає
        )
```

- `response_mime_type="application/json"` — «відповідай лише JSON, без балачок».
- `response_json_schema` — «і саме такої форми».
- `temperature=0.2` — ми класифікуємо, а не пишемо вірші: чим менше випадковості, тим стабільніші відповіді на той самий заголовок.

У Claude та сама ідея — `output_config={"format": {"type": "json_schema", "schema": anthropic.transform_schema(schema)}}` ([розділ 2](gemini_pool.md#anthropic)).

Тест `test_gemini_first_model_answers` перевіряє, що саме пішло в SDK: `response_mime_type == "application/json"`, `response_json_schema == NewsAnalysis.model_json_schema()`, а старе поле `response_schema` — `None`. Чому це важливо — [«Знайди помилку»](checkpoint.md#find-bug).

## Зміна 3: перевірка відповіді й один повтор { #retry }

??? question "Подумай: схему вже передано моделі. Навіщо ще й перевіряти відповідь у нашому коді?"
    Бо схема в запиті **зменшує** ймовірність поганої відповіді, але не гарантує її відсутність:

    - відповідь може обрізатись на `max_output_tokens` — тоді це не повний JSON;
    - відповідь може бути порожньою (заблокована політикою провайдера);
    - обмеження на кшталт `maxLength` провайдер може не застосувати.

    А головне — це **зовнішні дані**. Ми не віримо HTML з чужого сайту (крок 2, `NewsItem`) і так само не віримо тексту з чужої моделі. Перевірка в коді — межа, яку контролюємо ми, а не провайдер.

Відповідь проходить `NewsAnalysis` — так само, як дані з парсера проходять `NewsItem` у кроці 1:

```python title="news_hub/analysis.py — analyze_news (фрагмент)"
def _parse(reply: LLMReply) -> NewsAnalysis:
    return NewsAnalysis.model_validate_json(reply.text)

    ...
    prompt = build_prompt(title)
    reply = await llm.generate(prompt, system=SYSTEM_PROMPT, schema=NewsAnalysis)
    tokens_in, tokens_out = reply.input_tokens, reply.output_tokens
    try:
        analysis = _parse(reply)
    except ValidationError as error:
        # Одна повторна спроба: показуємо моделі, що саме не так. Більше — лише витрата токенів.
        logger.warning("%s: невалідна відповідь (%s помилок) — повтор", reply.model, error.error_count())
        problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'json'}: {e['msg']}" for e in error.errors())
        retry_prompt = f"{prompt}\n\nПопередня відповідь не пройшла перевірку: {problems}. Поверни лише JSON за схемою."
        reply = await llm.generate(retry_prompt, system=SYSTEM_PROMPT, schema=NewsAnalysis)
        tokens_in, tokens_out = tokens_in + reply.input_tokens, tokens_out + reply.output_tokens
        try:
            analysis = _parse(reply)
        except ValidationError as again:
            raise InvalidLLMOutput(f"{reply.model}: відповідь не пройшла перевірку двічі: "
                                   f"{again.error_count()} помилок") from again
```

Прочитаймо по кроках:

1. `model_validate_json(reply.text)` — розбір JSON і перевірка за один виклик. Погано — `ValidationError` з **усіма** помилками.
2. `error.errors()` — список словників: `loc` (де), `msg` (що не так), `type`. З них збирається текст для моделі: «sentiment: Input should be …».
3. Другий виклик — той самий промпт **плюс** конкретна помилка. Модель бачить, що саме виправити.
4. Токени обох спроб **додаються**: платимо за обидві.
5. Друга невдача — `InvalidLLMOutput`. Не «якось збережемо», не третя спроба.

Покроково — перша відповідь невалідна, друга проходить:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["спроба 1"]
        direction LR
        r1["sentiment:<br>«дуже погана»"] --> v1["NewsAnalysis:<br>literal_error"]
    end
    subgraph S2 ["спроба 2: промпт + текст помилки"]
        direction LR
        r2["sentiment:<br>«позитивна»"] --> v2["NewsAnalysis:<br>ок"]
    end
    subgraph S3 ["результат"]
        direction LR
        ok["AnalysisResult<br>токени обох спроб"]
    end
    subgraph S4 ["якби й спроба 2 не пройшла"]
        direction LR
        bad["InvalidLLMOutput<br>→ 502, у базу нічого"]
    end

    S1 --> S2 --> S3
    S3 ~~~ S4

    class r1,v1 error
    class r2 warning
    class v2,ok success
    class bad error
```

## Результат { #result }

Що каже `NewsAnalysis` на типові погані відповіді (`schema_demo.py`; для кожної — кількість помилок, тип, `loc` і `msg` першої):

```text
$ python examples/llm_api/schema_demo.py
--- NewsAnalysis на поганих відповідях ---
балачки: 1 | json_invalid | loc=() | Invalid JSON: expected value at line 1 column 1
не з переліку: 1 | literal_error | loc=('sentiment',) | Input should be 'позитивна', 'нейтральна' or 'негативна'
розділ сайту: 1 | literal_error | loc=('category',) | Input should be 'Політика', 'Економіка', 'Суспільство', 'Спорт', 'Світ', 'Технології' or 'Інше'
зайве поле: 1 | extra_forbidden | loc=('mood',) | Extra inputs are not permitted
порожньо: 1 | json_invalid | loc=() | Invalid JSON: EOF while parsing a value at line 1 column 0
6 слів: 1 | too_long | loc=('keywords',) | List should have at most 5 items after validation, not 6
обрізано: 1 | json_invalid | loc=() | Invalid JSON: EOF while parsing a string at line 1 column 87
пробіли: summary='НБУ знизив ставку.' category='Економіка' sentiment='нейтральна' keywords=[]
```

У «балачок», «порожньо» й «обрізано» `loc` порожній — помилка не в полі, а в JSON цілком. Тому в тексті для повтору стоїть `json` (`'.'.join(...) or 'json'`). А пробіли навколо підсумку — не помилка: `str_strip_whitespace` прибрав їх.

??? question "Подумай: перша відповідь має `sentiment: «дуже погана»`, друга — правильна. Що отримає модель у другому промпті і скільки токенів буде в результаті?"
    Повтор з `FakeLLM([«…дуже погана…», OK])`:

    ```text
    --- повтор: перша відповідь погана, друга добра ---
    WARNING news_hub: fake: невалідна відповідь (1 помилок) — повтор
    AnalysisResult(analysis=NewsAnalysis(summary='НБУ знизив облікову ставку.', category='Економіка', sentiment='позитивна', keywords=['НБУ', 'облікова ставка']), model='fake', cached=False, input_tokens=71, output_tokens=66)
    другий промпт:
    Проаналізуй новину.
    <news>
    Нацбанк знизив облікову ставку до 13%
    </news>

    Попередня відповідь не пройшла перевірку: sentiment: Input should be 'позитивна', 'нейтральна' or 'негативна'. Поверни лише JSON за схемою.
    ```

    Другий промпт — перший плюс конкретна помилка. `input_tokens=71` — сума обох промптів: перший (18 токенів за підрахунком фейка) і довший другий.

Дві невалідні відповіді поспіль — `FakeLLM(["не json", '…"category": "Новини"…'])`:

```text
--- двічі погано ---
WARNING news_hub: fake: невалідна відповідь (1 помилок) — повтор
InvalidLLMOutput: fake: відповідь не пройшла перевірку двічі: 1 помилок
calls: 2
```

- **Одна повторна спроба — компроміс.** Модель часто виправляється, коли бачить помилку; третя й далі — здебільшого витрачені токени. Третьої спроби немає (`calls: 2`).
- **Токени обох спроб додаються**: платимо за обидві.
- **Невалідна двічі — явна помилка.** `InvalidLLMOutput` → API відповідає `502`, а в базу нічого не пишеться.

Так відповіла справжня модель Gemini (запуск з ключем під час підготовки кроку; у прикладах книги ключ не потрібен) на заголовок зі знімка; відповідь щоразу трохи інша:

```json
{
  "summary": "Україна випробувала турель зі штучним інтелектом для збивання російських дронів.",
  "category": "Технології",
  "sentiment": "позитивна",
  "keywords": ["ШІ-турель", "дрони", "ППО", "Федоров"]
}
```

Порівняй з правилами з [огляду кроку](index.md#problem): там ця новина отримала «−1» через слово «дронів». Колонка `category` (розділ сайту) лишається як була; тема від моделі йде в нову колонку `ai_category`.

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| «поверни JSON» лише словами | балачки, блоки коду, свої теми | `response_mime_type` + `response_json_schema` |
| вірити схемі в запиті й не перевіряти | обрізаний чи порожній JSON → `500` або сміття в базі | `model_validate_json` у коді |
| `json.loads` + ручні `if` | неповна перевірка, перша помилка замість усіх | модель Pydantic |
| повтор у циклі «поки не вийде» | рахунок росте, а відповідь та сама | один повтор, далі `InvalidLLMOutput` |
| повтор без тексту помилки | модель не знає, що виправити | `problems` з `error.errors()` у промпті |

## Правило { #rule }

!!! tip "Правило"
    Відповідь моделі — це зовнішні дані, як HTML з парсера. Одна модель Pydantic — і бланк для моделі (JSON Schema в запиті: `Literal` → `enum`, `extra="forbid"`), і контролер у коді (`model_validate_json`). Невалідна відповідь — одна повторна спроба з текстом помилки, потім явний виняток.

## Підсумок { #summary }

1. **Ручна перевірка неповна** і показує лише першу помилку; модель при цьому не знає форми.
2. **`NewsAnalysis` працює двічі:** `model_json_schema()` іде в запит, `model_validate_json` перевіряє відповідь.
3. **Схема зменшує брак, перевірка його ловить:** обрізано, порожньо, поза переліком, зайве поле.
4. **Один повтор з конкретною помилкою**, токени обох спроб рахуються; друга невдача — `InvalidLLMOutput` → `502`.

## Перевір себе { #check }

1. Чим `extra="forbid"` допомагає і моделі, і нашому коду?
2. Чому у відповіді «обрізано» `loc` порожній і що піде в текст повтору?
3. Модель двічі відповіла невалідно. Скільки разів її викликали, що отримав клієнт API і що записано в базу?
4. Чому `temperature=0.2`, а не `1.0`?

??? success "Відповіді"

    1. Модель бачить `"additionalProperties": false` і не додає полів; наш код відхиляє відповідь із зайвим полем (`extra_forbidden`).
    2. Помилка не в полі, а в JSON цілком (`json_invalid`); у тексті повтору стоїть `json: Invalid JSON: …`.
    3. Двічі; `502` з `InvalidLLMOutput`; у базу — нічого.
    4. Ми класифікуємо: потрібні стабільні відповіді на той самий заголовок, а не різноманітність.

**Далі:** [Prompt injection: приклад атаки і захист на Python](prompt_injection.md) — що буде, якщо заголовок сам почне командувати моделлю.

**Офіційна документація:** [Claude: Structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) — відповідь за схемою; [Gemini: Structured output](https://aistudio.google.com/docs/structured-output) — відповідь за схемою; [Pydantic: JSON Schema](https://pydantic.dev/docs/validation/latest/concepts/json_schema/) — схема з моделі.
