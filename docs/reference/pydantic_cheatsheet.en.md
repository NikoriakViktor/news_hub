---
title: "Pydantic v2 Cheat Sheet: Field, Validators, ConfigDict"
description: "A Pydantic 2 cheat sheet with checked examples: Field limits, field_validator and model_validator, ConfigDict, model_dump, types, settings and errors."
---

# Pydantic v2 Cheat Sheet: Field, Validators, ConfigDict

**In short.** Set limits of a field with `Field`, a rule for one field with `@field_validator`, and for several together with `@model_validator`. `model_validate()` checks the data, `model_dump()` returns a dictionary, and the general settings are in `ConfigDict`. A validator must always return a value.

Pydantic 2.14 and pydantic-settings 2.16 (as of 2026-12-09). The snippets are from
[`examples/reference/cheatsheet_check.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/reference/cheatsheet_check.py),
and the output is its output. Explanations: [Part III. Types and Pydantic](../02_typing_and_pydantic/README.md).

## A whole model { #model }

```python
def strip_title(value: str) -> str:
    return " ".join(value.split())


Title = Annotated[str, AfterValidator(strip_title), Field(min_length=10)]


class News(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: Title
    url: str = Field(pattern=r"^https://")
    tags: list[str] = []
    views: int = Field(0, ge=0)
    lang: Literal["uk", "ru"] = Field("uk", validation_alias="language")

    @field_validator("tags")
    @classmethod
    def lower_tags(cls, tags: list[str]) -> list[str]:
        return [tag.lower() for tag in tags]

    @model_validator(mode="after")
    def no_views_for_ru(self) -> "News":
        if self.lang == "ru" and self.views > 0:
            raise ValueError("лічильник лише для uk")
        return self

    @computed_field
    @property
    def domain(self) -> str:
        return self.url.split("/")[2]

    @field_serializer("tags")
    def tags_as_string(self, tags: list[str]) -> str:
        return ",".join(tags)
```

The message `лічильник лише для uk` means "the counter is only for uk". The output:

```text
model_dump()            → {'title': 'Новина про ШІ', 'url': 'https://rbc.ua/news/1', 'tags': 'ai,tech', 'views': 0, 'lang': 'uk', 'domain': 'rbc.ua'}
model_dump_json()       → {"title":"Новина про ШІ","url":"https://rbc.ua/news/1","tags":"ai,tech","views":0,"lang":"uk","domain":"rbc.ua"}
exclude/include         → {'title': 'Новина про ШІ', 'lang': 'uk'}
extra=forbid            → [('extra_forbidden', ('admin',))]
pattern + ge            → [('string_pattern_mismatch', ('url',)), ('greater_than_equal', ('views',))]
model_validator         → [('value_error', ())]
JSON Schema (поля)      → ['language', 'tags', 'title', 'url', 'views']
```

- The input `"  Новина   про   ШІ  "` ("News about AI" with extra spaces) → `"Новина про ШІ"`: first `str_strip_whitespace`, then `AfterValidator`.
- A `model_validator` error has an empty `loc`: it is about the model, not a field (in FastAPI it is `["body"]`).
- The input schema (`model_json_schema()`) knows `language`, not `lang`, and does not know `domain`: a `computed_field` exists only in the
  output.

## `Field` { #field }

| Constraint | For | Error code |
|---|---|---|
| `min_length`, `max_length` | `str`, `list` | `string_too_short`, `string_too_long`, `too_short`, `too_long` |
| `ge`, `gt`, `le`, `lt` | numbers | `greater_than_equal`, `less_than_equal`, … |
| `pattern=r"…"` | `str` | `string_pattern_mismatch` |
| `default=…`, `default_factory=list` | anything | — |
| `alias`, `validation_alias`, `serialization_alias` | the field name outside | — |
| `description=`, `examples=[…]` | the schema and `/docs` | — |
| `strict=True` | one field without conversions | `int_type`, `string_type`, … |
| `exclude=True` | the field does not go into `model_dump` | — |

In detail: [Pydantic 2 Models](../02_typing_and_pydantic/pydantic_models.md#field).

## Validators { #validators }

| What | When it runs | What it is for |
|---|---|---|
| `@field_validator("x")` (`mode="after"`) | after the type check | a rule of one field; **return the value** |
| `@field_validator("x", mode="before")` | before the type check, the raw value | normalization: `isinstance` on the first line |
| `@model_validator(mode="after")` | after all fields, `self` is ready | rules between fields |
| `@model_validator(mode="before")` | before everything, the raw dictionary | a different input format |
| `Annotated[str, AfterValidator(fn)]` | like `field_validator`, but part of the type | one rule for many models |
| `@computed_field` + `@property` | at serialization | a field computed from others |

For an error, `raise ValueError("…")` (not `assert`: it disappears with `python -O`). In detail:
[Pydantic field_validator, model_validator, computed_field](../02_typing_and_pydantic/validators.md).

## `ConfigDict` { #config }

| Parameter | What it does | In detail |
|---|---|---|
| `extra="forbid"` / `"ignore"` (default) / `"allow"` | extra fields: error / drop / keep | [`extra`](../02_typing_and_pydantic/config_dict.md#extra) |
| `frozen=True` | forbid assignment, the model becomes hashable | [`frozen`](../02_typing_and_pydantic/config_dict.md#frozen) |
| `validate_assignment=True` | check assignments | [assignment](../02_typing_and_pydantic/config_dict.md#validate-assignment) |
| `from_attributes=True` | build from an object (a SQLAlchemy row) | [`from_attributes`](../02_typing_and_pydantic/config_dict.md#from-attributes) |
| `strict=True` | no type conversions for the whole model | [lax and strict](../02_typing_and_pydantic/strict_mode.md) |
| `str_strip_whitespace=True` | trim spaces in every `str` | — |
| `populate_by_name=True` | accept both the alias and the field name | — |

`class Config: orm_mode = True` is Pydantic 1 syntax; in Pydantic 2 it is `model_config = ConfigDict(from_attributes=True)`.

## Serialization { #serialization }

| What | How |
|---|---|
| to a `dict` with Python objects | `m.model_dump()` |
| to a `dict` fit for JSON (`datetime` → string, `HttpUrl` → string) | `m.model_dump(mode="json")` |
| to a JSON string | `m.model_dump_json()` |
| only the fields that were sent (`PATCH`) | `m.model_dump(exclude_unset=True)` |
| some of the fields | `include={…}`, `exclude={…}` |
| by alias | `by_alias=True` |
| your own conversion of a field | `@field_serializer("tags")` |
| from an object / from JSON | `Model.model_validate(obj)`, `Model.model_validate_json(raw)` |
| a type without a model | `TypeAdapter(list[int]).validate_python([...])` |

```python
class RowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str


class Patch(BaseModel):
    title: str | None = None
    views: int | None = None
```

```text
from_attributes         → id=1 title='Заголовок з бази даних'
PATCH exclude_unset     → {'title': 'Новий'}
TypeAdapter(list[int])  → [1, 2]
```

`PATCH` in News Hub is `NewsPatch` with a validator that forbids an explicit `null`
([Models, `exclude_unset`](../02_typing_and_pydantic/pydantic_models.md#exclude-unset)).

## Types { #types }

| Type | What it accepts | Trap | In detail |
|---|---|---|---|
| <code>X &#124; None = None</code> | optional | without `= None` it is required | [annotations](../02_typing_and_pydantic/type_hints.md) |
| `Literal["uk", "ru"]` | only these values | — | [annotations](../02_typing_and_pydantic/type_hints.md) |
| `Annotated[T, Field(…)]` | a type + constraints | in an ordinary function without `@validate_call` it checks nothing | [`Annotated`](../02_typing_and_pydantic/type_hints.md#annotated) |
| `HttpUrl` | an `http`/`https` URL | not a `str`: use `str(url)` for the database and comparisons; does not protect from SSRF | [`HttpUrl`](../02_typing_and_pydantic/special_types.md#url) |
| `EmailStr` | an email | needs `email-validator` | [`EmailStr`](../02_typing_and_pydantic/special_types.md#email) |
| `AwareDatetime` | time with a time zone | a naive one from SQLite in the response → `500` | [dates](../02_typing_and_pydantic/special_types.md#datetime) |
| `SecretStr` | a secret | `str()` gives `**********`; the value is `get_secret_value()` | [`SecretStr`](../02_typing_and_pydantic/settings.md#secret) |
| `StrictInt`, `StrictBool` | no conversions | — | [strict](../02_typing_and_pydantic/strict_mode.md) |
| `TypedDict` | a dictionary with keys | on Python < 3.12 take it from `typing_extensions` | [step 2](../tutorials/02_typing_pydantic/type_hints_typeddict.md) |

## Settings { #settings }

```python
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NEWS_", extra="ignore")
    database_url: str = "sqlite+aiosqlite:///news_hub.db"
    jwt_secret: SecretStr
```

```text
database_url            → sqlite+aiosqlite:///news_hub.db
jwt_secret              → ********** | get_secret_value: 32 символи
```

| What | How |
|---|---|
| install | `pip install pydantic-settings`; `from pydantic_settings import BaseSettings` (not from `pydantic`) |
| a variable prefix | `env_prefix="NEWS_"` → `NEWS_JWT_SECRET` |
| the `.env` file | `env_file=Path(__file__).parent / ".env"`: a path relative to the file, not to the folder you run from |
| other people's keys in `.env` | `extra="ignore"`; by default it is `extra_forbidden` at startup |
| one instance | `@lru_cache` around `Settings()` |

News Hub reads variables through `os.getenv` and the `load_*_settings()` functions; the list and default values are in
[FastAPI Environment Variables: a Full List for a Project](env_vars.md). The approach with `BaseSettings`: [Settings](../02_typing_and_pydantic/settings.md).

## Errors { #errors }

| What | How |
|---|---|
| all errors | `except ValidationError as error: error.errors()` → `type`, `loc`, `msg`, `input`, `ctx` |
| without user data | `error.errors(include_input=False, include_context=False, include_url=False)` |
| in FastAPI | a request error → `RequestValidationError` → `422`; a response error → `ResponseValidationError` → `500` |
| checking in tests | by `type` and `loc`, not by the `msg` text |

In detail: [`ValidationError`](../02_typing_and_pydantic/validation_error.md).

## What's next { #next }

- [FastAPI Cheat Sheet: Routes, Depends, Responses, Tests](fastapi_cheatsheet.md): where these models become parameters and responses.
- [Migrating from Pydantic 1](../02_typing_and_pydantic/pydantic_models.md#migration).

**Official documentation:** [Pydantic: Models](https://pydantic.dev/docs/validation/latest/concepts/models/): validation and serialization; [Pydantic: Fields](https://pydantic.dev/docs/validation/latest/concepts/fields/): field constraints; [Pydantic: Validators](https://pydantic.dev/docs/validation/latest/concepts/validators/): your own rules.
