---
title: "LLM Structured Output with Pydantic: Schema and Retry"
description: "How to get valid JSON from a language model: a schema from a Pydantic model in the request, model_validate_json checks, one retry with the error text."
---

# LLM Structured Output with Pydantic: Schema and Retry

**In short.** Describe the answer you need with a Pydantic model and use it twice: pass `model_json_schema()` in the request, and let `model_validate_json()` check the result. The schema reduces the number of bad answers but does not remove them. If the check fails, repeat the request once with the error text.

> Step 7 · chapter 3 of 7. Code: [`news_hub/analysis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/analysis.py), [`news_hub/llm.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/llm.py) (`GenerateContentConfig`).
> Examples: [`examples/integrations/llm_plain_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/llm_plain_demo.py), [`examples/llm_api/schema_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/schema_demo.py).
> Theory: [LLM API: structured output](../../09_integrations/llm_api.md#structured-output), [`ConfigDict`: `extra`](../../02_typing_and_pydantic/config_dict.md#extra), [`ValidationError`: all the keys](../../02_typing_and_pydantic/validation_error.md#structure).

> **What you will take away from this chapter.** You will see how a hand-written check of a model's answer breaks, and you will replace it with one Pydantic model that works twice: as a JSON Schema in the request (the model knows the shape) and as a check of the response (our code does not take the model's word). You will learn what bad answers look like, how to give the model a second chance with a concrete error, and why there is no third chance.

## The task { #task }

A model answers with **text**. Even when asked for JSON, it may add "Sure! Here is the analysis:", wrap the answer in a code block, invent a sentiment "very bad", return an extra field or cut the answer off at the token limit. The database, however, must get exactly four fields with allowed values, or nothing.

## Plain Python first { #plain-python }

The simplest way is to ask for JSON in words in the prompt and check the answer with your own `if`s. This is what [`llm_plain_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/llm_plain_demo.py) does:

```python title="examples/integrations/llm_plain_demo.py (fragment)"
TOPICS = {"Політика", "Економіка", "Спорт", "Інше"}


def check_by_hand(text: str) -> str:
    """Parse the answer and check every field with its own if."""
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

Typical answers of a model asked to "return JSON" only in words:

```text
$ python examples/integrations/llm_plain_demo.py
--- 2. «поверни JSON» лише словами: що приходить у відповідь
   чистий JSON    → ok: {'summary': 'НБУ знизив ставку', 'category': 'Економіка'}
   з передмовою   → не JSON: Expecting value
   у ```-блоці    → не JSON: Expecting value
   своя тема      → тема 'Фінанси' поза переліком
   обрізано       → не JSON: Unterminated string starting at
```

The heading says "“return JSON” only in words: what comes back". The five cases are: clean JSON, with a preamble, in a ``` block, its own topic, cut off.

??? question "Think: the hand-written check rejected four bad answers out of five. What is wrong with it?"
    Three things.

    1. **It is incomplete.** Two fields out of four are checked here. Sentiment, keywords, extra fields: a dozen more `if`s, and each is easy to forget.
    2. **It reports the first error**, not all of them. If the model got two fields wrong, you learn about only one.
    3. **The model does not know the shape.** The description "return JSON with the fields…" is only a request in words. The model does not see which values are allowed, so it invents `Фінанси` ("Finance").

## The problem { #problem }

We need two things at once:

- to **tell the model** the exact shape of the answer, in machine language, not in words;
- to **check the answer** completely, with all the errors and a clear text for a retry.

And this should be **one** description, not two that drift apart at the first change.

## The idea: a form and an inspector { #idea }

Imagine a tax return. You are given a **form**: boxes for every field, a list of allowed codes, "no more than five lines". You fill it in, and an **inspector** checks every box against the same rules. A mistake: the form comes back with a note "line 3: code not in the list". A second mistake: refusal.

| The tax office | News Hub |
|---|---|
| a form with boxes and lists of codes | the JSON Schema from `NewsAnalysis` in the request to the model |
| an inspector with the same rules | `NewsAnalysis.model_validate_json` in our code |
| the form with a note "line 3 is wrong" | a second prompt with the text of the error |
| a second mistake means refusal | `InvalidLLMOutput` → `502`, nothing into the database |

The form and the inspector take their rules from **one** source: the Pydantic model.

## Change 1: the schema is an ordinary Pydantic model { #schema }

```python title="news_hub/analysis.py (fragment)"
# Topics for the model. "Новини" from the rbc.ua URL is a section of the site, not a topic, so it is not here.
Topic = Literal["Політика", "Економіка", "Суспільство", "Спорт", "Світ", "Технології", "Інше"]
Sentiment = Literal["позитивна", "нейтральна", "негативна"]


class NewsAnalysis(BaseModel):
    """What the model returns, and what we check. The model sees the schema too (JSON Schema in the request)."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    summary: str = Field(min_length=5, max_length=300)
    category: Topic
    sentiment: Sentiment
    keywords: list[str] = Field(max_length=5)
```

The topics are `Політика` (politics), `Економіка` (economy), `Суспільство` (society), `Спорт` (sport), `Світ` (world), `Технології` (technology), `Інше` (other); the sentiments are `позитивна` (positive), `нейтральна` (neutral), `негативна` (negative).

One model works twice: **both the model** sees it (as a JSON Schema in the request) **and our code** (as the check of the response). Here is what the provider receives: `NewsAnalysis.model_json_schema()` from a run of [`schema_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/schema_demo.py) (the output is condensed to a few lines; the `description` is the Ukrainian class docstring you saw above):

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

| In Pydantic | In JSON Schema | What it gives |
|---|---|---|
| `Literal[...]` | `enum` | the model chooses from a list instead of inventing |
| `extra="forbid"` | `"additionalProperties": false` | there are no other fields |
| `Field(max_length=5)` for a list | `maxItems: 5` | no more than 5 keywords |
| `Field(min_length=5, max_length=300)` | `minLength`, `maxLength` | the summary is a sentence, not a paragraph |
| `str_strip_whitespace=True` | — | Pydantic removes the spaces at the edges before checking the length |
| the class docstring | `description` | the model reads the description too |

??? question "Think: why does the `Topic` list not have `Новини`, although that very value stands in the `category` column for all 168 news items?"
    Because `Новини` ("News") is a section of the **site**, not a topic. If it were in the list, the model could choose it as a safe "about everything" option, and we would get the same thing we had. The test `test_topics_are_site_categories_except_news` checks that all the topics except `Інше` are in `CATEGORIES` from `models.py`, and that `Новини` is not among them.

## Change 2: the schema in the request { #request }

```python title="news_hub/llm.py — GeminiClient.generate (fragment)"
        config = genai_types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",   # only JSON…
            # …and exactly this structure. response_json_schema is a full JSON Schema; the older response_schema field
            # accepts only a subset of OpenAPI and rejects a schema with additionalProperties (extra="forbid") with 400
            response_json_schema=schema.model_json_schema(),
            temperature=0.2,                         # classification, not creativity: less randomness
            max_output_tokens=self.max_tokens,
            automatic_function_calling=genai_types.AutomaticFunctionCallingConfig(disable=True),  # there are no tools
        )
```

- `response_mime_type="application/json"`: "answer with JSON only, no chatter".
- `response_json_schema`: "and of exactly this shape".
- `temperature=0.2`: we are classifying, not writing poetry: the less randomness, the more stable the answers to the same headline.

Claude has the same idea: `output_config={"format": {"type": "json_schema", "schema": anthropic.transform_schema(schema)}}` ([chapter 2](gemini_pool.md#anthropic)).

The test `test_gemini_first_model_answers` checks what exactly went into the SDK: `response_mime_type == "application/json"`, `response_json_schema == NewsAnalysis.model_json_schema()`, and the old field `response_schema` is `None`. Why this matters: ["Find the mistake"](checkpoint.md#find-bug).

## Change 3: checking the response and one retry { #retry }

??? question "Think: the schema has already been given to the model. Why also check the answer in our code?"
    Because a schema in the request **reduces** the probability of a bad answer but does not guarantee its absence:

    - the answer may be cut off at `max_output_tokens`, and then it is not complete JSON;
    - the answer may be empty (blocked by the provider's policy);
    - the provider may not apply restrictions such as `maxLength`.

    And above all, this is **external data**. We do not trust HTML from someone else's site (step 2, `NewsItem`), and in the same way we do not trust text from someone else's model. The check in code is a boundary that we control, not the provider.

The answer passes through `NewsAnalysis`, just as the data from the parser passes through `NewsItem` in step 1:

```python title="news_hub/analysis.py — analyze_news (fragment)"
def _parse(reply: LLMReply) -> NewsAnalysis:
    return NewsAnalysis.model_validate_json(reply.text)

    ...
    prompt = build_prompt(title)
    reply = await llm.generate(prompt, system=SYSTEM_PROMPT, schema=NewsAnalysis)
    tokens_in, tokens_out = reply.input_tokens, reply.output_tokens
    try:
        analysis = _parse(reply)
    except ValidationError as error:
        # One retry: we show the model what exactly is wrong. More would only burn tokens.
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

Let us read it step by step:

1. `model_validate_json(reply.text)`: parsing the JSON and checking it in one call. Bad input gives a `ValidationError` with **all** the errors.
2. `error.errors()` is a list of dictionaries: `loc` (where), `msg` (what is wrong), `type`. The text for the model is assembled from them: "sentiment: Input should be …".
3. The second call is the same prompt **plus** the concrete error. The model sees what exactly to fix.
4. The tokens of both attempts are **added up**: we pay for both.
5. A second failure gives `InvalidLLMOutput`. Not "we will save it somehow", not a third attempt.

Step by step, the first answer is invalid and the second passes:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["attempt 1"]
        direction LR
        r1["sentiment:<br>«дуже погана»"] --> v1["NewsAnalysis:<br>literal_error"]
    end
    subgraph S2 ["attempt 2: prompt + error text"]
        direction LR
        r2["sentiment:<br>«позитивна»"] --> v2["NewsAnalysis:<br>ok"]
    end
    subgraph S3 ["result"]
        direction LR
        ok["AnalysisResult<br>tokens of both attempts"]
    end
    subgraph S4 ["if attempt 2 failed too"]
        direction LR
        bad["InvalidLLMOutput<br>→ 502, nothing into the database"]
    end

    S1 --> S2 --> S3
    S3 ~~~ S4

    class r1,v1 error
    class r2 warning
    class v2,ok success
    class bad error
```

In the diagram `дуже погана` means "very bad" and `позитивна` means "positive".

## The result { #result }

What `NewsAnalysis` says about typical bad answers (`schema_demo.py`; for each: the number of errors, and the type, `loc` and `msg` of the first one):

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

The labels mean, in order: chatter, not from the list, a section of the site, an extra field, empty, 6 words, cut off, spaces. For "chatter", "empty" and "cut off" `loc` is empty: the error is not in a field but in the JSON as a whole. So the retry text says `json` (`'.'.join(...) or 'json'`). And spaces around the summary are not an error: `str_strip_whitespace` removed them.

??? question "Think: the first answer has `sentiment: «дуже погана»`, the second is correct. What will the model get in the second prompt, and how many tokens will the result show?"
    The retry with `FakeLLM([«…дуже погана…», OK])`:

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

    The heading says "retry: the first answer is bad, the second is good", and `другий промпт` means "the second prompt". The second prompt is the first plus the concrete error. `input_tokens=71` is the sum of both prompts: the first one (18 tokens by the fake's count) and the longer second one.

Two invalid answers in a row, `FakeLLM(["не json", '…"category": "Новини"…'])`:

```text
--- двічі погано ---
WARNING news_hub: fake: невалідна відповідь (1 помилок) — повтор
InvalidLLMOutput: fake: відповідь не пройшла перевірку двічі: 1 помилок
calls: 2
```

- **One retry is a compromise.** A model often corrects itself when it sees the error; a third attempt and further ones are mostly wasted tokens. There is no third attempt (`calls: 2`).
- **The tokens of both attempts are added up**: we pay for both.
- **Invalid twice is an explicit error.** `InvalidLLMOutput` → the API answers `502`, and nothing is written to the database.

This is how a real Gemini model answered (a run with a key while this step was being prepared; the book's examples need no key) to a headline from the snapshot; the answer is a little different every time:

```json
{
  "summary": "Україна випробувала турель зі штучним інтелектом для збивання російських дронів.",
  "category": "Технології",
  "sentiment": "позитивна",
  "keywords": ["ШІ-турель", "дрони", "ППО", "Федоров"]
}
```

The summary says "Ukraine tested a turret with artificial intelligence for shooting down Russian drones", the category is "Technology", the sentiment "positive", and the keywords are "AI turret", "drones", "air defense", "Fedorov".

Compare this with the rules from the [step overview](index.md#problem): there this story got "−1" because of the word `дронів`. The `category` column (the section of the site) stays as it was; the topic from the model goes into a new column, `ai_category`.

## Typical mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| "return JSON" only in words | chatter, code blocks, its own topics | `response_mime_type` + `response_json_schema` |
| trusting the schema in the request and not checking | cut-off or empty JSON → `500` or junk in the database | `model_validate_json` in code |
| `json.loads` + hand-written `if`s | an incomplete check, the first error instead of all | a Pydantic model |
| retrying in a loop "until it works" | the bill grows, and the answer stays the same | one retry, then `InvalidLLMOutput` |
| a retry without the text of the error | the model does not know what to fix | `problems` from `error.errors()` in the prompt |

## The rule { #rule }

!!! tip "Rule"
    A model's answer is external data, like HTML from the parser. One Pydantic model is both the form for the model (JSON Schema in the request: `Literal` → `enum`, `extra="forbid"`) and the inspector in the code (`model_validate_json`). An invalid answer gets one retry with the text of the error, then an explicit exception.

## Summary { #summary }

1. **A hand-written check is incomplete** and shows only the first error; and the model does not know the shape.
2. **`NewsAnalysis` works twice:** `model_json_schema()` goes into the request, `model_validate_json` checks the answer.
3. **The schema reduces bad output, the check catches it:** cut off, empty, not in the list, an extra field.
4. **One retry with the concrete error**, the tokens of both attempts are counted; a second failure is `InvalidLLMOutput` → `502`.

## Check yourself { #check }

1. How does `extra="forbid"` help both the model and our code?
2. Why is `loc` empty for the "cut off" answer, and what goes into the retry text?
3. The model answered invalidly twice. How many times was it called, what did the API client get, and what was written to the database?
4. Why `temperature=0.2` and not `1.0`?

??? success "Answers"

    1. The model sees `"additionalProperties": false` and does not add fields; our code rejects an answer with an extra field (`extra_forbidden`).
    2. The error is not in a field but in the JSON as a whole (`json_invalid`); the retry text says `json: Invalid JSON: …`.
    3. Twice; `502` with `InvalidLLMOutput`; nothing was written to the database.
    4. We are classifying: we need stable answers to the same headline, not variety.

**Next:** [Prompt Injection Example and Prevention in Python](prompt_injection.md): what happens if the headline itself starts giving orders to the model.

**Official documentation:** [Claude: Structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs), an answer by schema; [Gemini: Structured output](https://aistudio.google.com/docs/structured-output), an answer by schema; [Pydantic: JSON Schema](https://pydantic.dev/docs/validation/latest/concepts/json_schema/), a schema from a model.
