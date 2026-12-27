---
title: "Pydantic Tutorial: Python Types and Data Validation"
description: "A Pydantic tutorial in order: type hints, models, strict mode, validators, dates and URLs, validation errors, settings from .env and where to check data."
---

# Pydantic Tutorial: Python Types and Data Validation

**In short.** Pydantic is a Python library that checks data against type annotations. You describe a class with fields and types, and it turns incoming data into a ready object or explains what is wrong. `mypy` reads types too, but it checks the code before it runs, while Pydantic checks real data at run time.

Type annotations, `TypedDict`, `mypy --strict` and Pydantic v2 models as the trust boundary between "raw" data from outside and the code that believes it.

> **What you will take away from this part.** You will learn to describe the shape of data so that two different "guards" check it. The first is `mypy`: it reads the code before it runs and catches typos in keys, a forgotten `None`, a wrong argument type. The second is Pydantic: it checks the real data while the program runs, when it arrives from the network, a file, a database or an LLM. You will see where each of them is blind, and how not to let a mistake or an attack slip through that gap.
>
> **How to read it.** The chapters form a chain: each one answers a question that appears after the previous one. Every chapter has "Think" questions. Answer yourself first, even if you are only guessing, and only then open the hint.

## What hurts after Part II { #pains }

In [Part II](../03_fastapi_core/README.md) the model of the request body did all the work by itself: `422`, `loc`, OpenAPI. But as soon as the project grows beyond one endpoint, new pains appear:

1. **Data does not come in only through requests.** HTML from a parser, a row from a database, an LLM's answer and `.env` variables never pass through FastAPI, and nobody checks them. A dictionary with the typo `titel` will happily live all the way to production.
2. **`"5"` or `5`?** A client sent `"limit": "5"`, and the model silently made a number out of it. For `limit` that is convenient. But for a field `is_admin: bool` the string `"false"` also quietly becomes `False`, and you have to know exactly when the model converts a value by itself.
3. **The error is seen by a programmer, not by a person.** `loc: ["body", "items", 0, "price"]` is clear to you, but not to the user of a form.

Chapters 2, 7 and 9 (the first pain), chapter 3 (the second) and chapter 6 (the third) close these pains one by one.

## The map of this part: from a hint in the code to the trust boundary { #map }

The examples here are simple: Dmytro is still writing the notes API, which Taras's app and Olena use. Only strict mode is shown on a hotel, because it needs a partner's HTML form. The news waits at the ends of pages, in the "Later, in the news" sections, and in the last chapter: that is where a more complex project begins, News Hub.

Imagine a doorman at the entrance of a building. He has a list of the people who are allowed in. But the list is useless if the doorman does not look at their documents. This part is about **who** looks at the documents of the data, **when**, and **what exactly** they check.

1. **[Python Type Hints: Optional, Annotated and Protocol](type_hints.md)**: *who actually reads `x: int`?* One annotation has two readers: `mypy` before the program runs, and FastAPI/Pydantic during a request. You will see what each of them sees, and what neither does.
2. **[Pydantic BaseModel: Field, model_validate and model_dump](pydantic_models.md)**: *how do you turn a dictionary into a checked object and back?* `Field`, `model_validate`, `model_dump` in different modes, `PATCH` without damaged fields, and the move from Pydantic 1.
3. **[Pydantic Strict Mode: Stop Automatic Type Conversion](strict_mode.md)**: *when should `"5"` become `5`, and when is it an error?* What Pydantic converts by itself and how to switch that off.
4. **[Pydantic field_validator, model_validator, computed_field](validators.md)**: *and if the rule is more complex than "a string of at most 50"?* Your own checks of a field and of the whole model, computed fields.
5. **[URLs, email and dates](special_types.md)**: *are an address, an email and a time just strings?* No: they have a structure. You will see what comes out of it and where it breaks a database.
6. **[Pydantic ValidationError: loc, msg, type and How to Handle](validation_error.md)**: *the check failed. Now what?* What an error is made of and how to turn it into an understandable answer.
7. **[Pydantic Settings Example: BaseSettings and .env Files](settings.md)**: *is the configuration of the application data from outside too?* Yes. Environment variables and secrets go through the same kind of model.
8. **[Pydantic ConfigDict: extra forbid, frozen, from_attributes](config_dict.md)**: *what does a model do with unknown fields, with changes after validation and with database rows?* Model settings that security depends on.
9. **[Input Validation in Python: Where to Check External Data](trust_boundary.md)**: *where exactly should the check go?* The move to a more complex project: all the doors through which data enters News Hub, and what is checked at each of them.

The first two chapters are the **foundation**: who checks and how a model works. Chapters 3–7 are the **details of checking**: conversion, your own rules, special types, errors, settings. The last two are **architecture**: model settings and the place where data stops being "foreign".

## Chapters { #chapters }

The same sequence as a reference table: the chapter and the code it is built on.

| Chapter | Code | Status |
|---|---|---|
| [Python Type Hints: Optional, Annotated and Protocol](type_hints.md) | `examples/type_hints/runtime_app.py`, `mypy_only.py` | done |
| [Pydantic BaseModel: Field, model_validate and model_dump](pydantic_models.md) | `examples/pydantic_v2/models_demo.py`, `migration_demo.py` | done |
| [Pydantic Strict Mode: Stop Automatic Type Conversion](strict_mode.md) | `examples/pydantic_v2/strict_demo.py` | done |
| [Pydantic field_validator, model_validator, computed_field](validators.md) | `examples/pydantic_v2/validators_demo.py` | done |
| [URLs, email and dates](special_types.md) | `examples/pydantic_v2/types_demo.py` | done |
| [Pydantic ValidationError: loc, msg, type and How to Handle](validation_error.md) | `examples/pydantic_v2/validation_error_demo.py` | done |
| [Pydantic Settings Example: BaseSettings and .env Files](settings.md) | `examples/settings/settings_demo.py` | done |
| [Pydantic ConfigDict: extra forbid, frozen, from_attributes](config_dict.md) | `examples/pydantic_v2/config_demo.py` | done |
| [Input Validation in Python: Where to Check External Data](trust_boundary.md) | — | done |

## What Pydantic will not solve { #limits }

- **A model checks one object, not the whole world.** Whether such an `id` exists in the database, or whether a title repeats, is checked by the database or by a separate query.
- **`mypy` and Pydantic do not replace each other.** `mypy` does not see the data while the program runs. Pydantic does not see mistakes in the code until that code runs.
- **Correct in shape is not yet true.** An LLM can return perfect JSON with an invented fact. The schema will let it through, so you need other checks and evals.
- **Checking costs time.** On hundreds of thousands of records this is already noticeable: chapter 3 (`strict`) and `TypeAdapter` in chapter 2.

## In practice — Zero to Hero { #practice }

- The notes route: [chapters 2, 3 and 5](../notes_tutorial/02_reading.md): a type annotation checks a parameter, `NoteCreate` checks the body, `Field` adds rules.
- Later, in the news: [step 2. Types and Pydantic](../tutorials/02_typing_pydantic/index.md), `steps/02_typing_pydantic`

Next: [Type annotations](type_hints.md): what FastAPI reads from an annotation and what only `mypy` reads.

**Official documentation:** [Python Types Intro](https://fastapi.tiangolo.com/python-types/): type annotations; [Pydantic: Models](https://pydantic.dev/docs/validation/latest/concepts/models/): validation and serialization.
