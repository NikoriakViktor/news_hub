---
title: "Pydantic Settings Example: BaseSettings and .env Files"
description: "A Pydantic settings example: BaseSettings with a .env file, types and limits, which source wins, SecretStr for passwords, and four common traps."
---

# Pydantic Settings Example: BaseSettings and .env Files

**In short.** Describe the settings with a class based on `BaseSettings` and set `env_file=".env"`: pydantic-settings reads the variables, checks the types and stops the start if something is missing. An environment variable beats a line in `.env`. Keep passwords in `SecretStr` and do not add `.env` to git.

> **What you will take away from this chapter.** You will know where an application gets its settings from and which source wins when a value exists in several places. You will describe the settings with a `pydantic-settings` model: with types, constraints and hidden secrets, and with a failure right at startup if something is wrong. And you will see four traps in real runs: a foreign key in `.env`, a secret in an error message, a `.env` that "cannot be found", and a `$` that eats part of a password.

## Story: the application that "started" { #problem }

Dmytro is deploying the notes API to a server. The settings are read in the code like this: `int(os.getenv("APP_WORKERS", "1"))`. He sets the variable `APP_WROKERS=4`, with a typo. The application starts without a single error. For a week it runs with one worker instead of four, and Dmytro cannot understand why the server is so slow.

Then he notices a debug line in the log: `config = {...}`. In it is the database address together with the password, in plain text. Dmytro once wrote `print(config)` himself and forgot about it.

Dmytro moves to `pydantic-settings`, so that mistakes are caught at startup. And here is a new problem: the application does not start at all. The reason is the line `DOCKER_PORT=8080` in the `.env` file, which Docker Compose needs, not the application. And when Dmytro fixes that too, the value of `JWT_SECRET` appears in the CI log, inside the text of a validation error.

The database address, the JWT key and the bot token are different on the laptop, in the tests and on the server, and they should not be in the code. Usually they are taken from environment variables. `os.getenv("APP_WORKERS", "1")` returns a string, quietly puts in the default value when the variable was forgotten, and the password gets printed to the log along with everything else. `pydantic-settings` describes the settings with a model: types, constraints, sources with a clear priority, hidden secrets and an error right at startup. But it has its own traps: a `.env` with a foreign key breaks the startup, and a secret can get into the log through the error text. You will get the answer to Dmytro's story [at the end](#solution).

First let us look at the first problem in action. The variable is set with a typo, and the code reads the correct name:

```text
$ APP_WROKERS=4 python -c 'import os; workers = os.getenv("APP_WORKERS", "1"); print(repr(workers), type(workers).__name__)'
'1' str
```

??? question "Think: what in this output should have alarmed Dmytro? And why did `os.getenv` say nothing?"
    Two things. The value is `'1'`, that is, the default one, not the one that was set. And the type is `str`, a string, not a number: it has to be converted by hand.

    `os.getenv` said nothing because for it there is no difference between "the variable was not set" and "the variable was set with a typo". All it sees is that there is no `APP_WORKERS` variable, so it returns the fallback value. A silent failure.

## Idea: a note for the babysitter { #idea }

You leave your child with a babysitter. How will the babysitter know what time to put the child to bed? The answer may be in several places:

1. **You said it in person**, at the door: "Today at nine."
2. **A note on the fridge** that you wrote today.
3. **A notebook in a drawer** with the permanent rules of the house.
4. **A sealed envelope** with the code of the safe. The babysitter may use it, but does not read it aloud or copy it.
5. **"As usual"**: the habit, if nothing is written anywhere.

A sensible babysitter takes the answer from the **first** place that has it. What was said in person is stronger than the note, the note is stronger than the notebook, the notebook is stronger than the habit.

??? question "Think: the notebook says "at eight", and the fridge says "at nine". What will the babysitter choose? And what if the note says "at nine in the evening" with a typo: "at nnie"?"
    - The note on the fridge: it ranks above the notebook.
    - And with the typo, it is better for the babysitter to **call right away** and ask again than to quietly put the child to bed "as usual". A mistake in a rule has to be noticed before something goes wrong.

    These are the two main ideas of `pydantic-settings`: **a clear order of sources** and **failing at startup** if a value is bad. And the sealed envelope is `SecretStr`.

## A mental model { #mental-model }

Here are the same sources, this time in `pydantic-settings`. A value is searched from left to right:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;

    I["1. Settings(x=...)<br>arguments"] --> E["2. environment variables"] --> D["3. the .env file"] --> S["4. secrets_dir<br>(Docker secrets)"] --> F["5. default<br>values"]
    I -.->|"the first one found wins"| R["Settings model:<br>types, Field, SecretStr"]

    class I,E,D,S,F step
    class R success
```

The value is taken from the first source that has it. If `cli_parse_args=True` is turned on, command line arguments rank even above the `Settings(...)` arguments.

What each source means:

1. **`Settings(...)` arguments**: values passed directly in the code. Most often in tests. This is "said in person".
2. **Environment variables**: "name = value" pairs that the operating system hands to a process when it starts. Docker Compose (`environment:`), CI or the `export` command set them. This is the "note on the fridge".
3. **The `.env` file**: a text file with `NAME=value` lines. It is also called **dotenv**. Handy for development on a laptop. This is the "notebook in a drawer".
4. **`secrets_dir`**: a folder where every file holds one value and the file name is the field name. This is how Docker and Kubernetes pass secrets (`/run/secrets`). This is the "sealed envelope".
5. **Default values**: what is written in the model after `=`. This is "as usual".

`BaseSettings` is a base class like `BaseModel`, but it fills in the fields by itself from these sources. It is configured with `SettingsConfigDict`:

| `SettingsConfigDict` parameter | What it does |
|---|---|
| `env_prefix="APP_"` | the field `database_url` is read from the variable `APP_DATABASE_URL` |
| `env_file=".env"` | the dotenv file; the path is **relative to the current folder**, not to the module |
| `secrets_dir="/run/secrets"` | each file is one value (Docker/Kubernetes secrets) |
| `env_nested_delimiter="__"` | `APP_DB__HOST` → `settings.db.host` |
| `case_sensitive` | `False` by default: `app_database_url` works too |
| `extra` | **`"forbid"`** by default, unlike `BaseModel`, where it is `"ignore"` |
| `dotenv_filtering="match_prefix"` | take from `.env` only the keys with the prefix (pydantic-settings ≥ 2.14) |

Let us read the table:

- **`env_prefix`** is the common beginning of the variable names. It separates your variables from other ones (`PATH`, `HOME`…).
- **`env_file`** is where to look for `.env`. Careful: the path is counted from the folder **the process was started from**.
- **`secrets_dir`** is a folder with secret files.
- **`env_nested_delimiter`** is the separator for nested settings: `APP_DB__HOST` becomes `settings.db.host`.
- **`case_sensitive`** says whether the letter case in names matters. By default it does not.
- **`extra`** says what to do with unknown keys. There is a trap here: in `BaseSettings` they are **forbidden** by default.
- **`dotenv_filtering`** appeared in pydantic-settings 2.14: take from `.env` only the keys with the prefix.

## Priority of the sources { #priority }

Let us check the order in a run. The script [`examples/settings/settings_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/settings/settings_demo.py) creates a temporary folder with a `.env` and a `secrets_dir`. The `environment` field is present in several sources at once:

```python title="settings_demo.py (fragment)"
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APP_", env_file=work / ".env", secrets_dir=secrets,
                                      extra="ignore")

    environment: str = "from-default"
    database_url: str
    jwt_secret: SecretStr = Field(min_length=32)
    workers: int = 1
```

Line by line:

- **`env_prefix="APP_"`**: the field `environment` is read from the variable `APP_ENVIRONMENT`.
- **`env_file=work / ".env"`**: the path to the `.env` in the temporary folder.
- **`secrets_dir=secrets`**: in this folder there is a file `app_environment` with the text `from-secrets-dir`.
- **`extra="ignore"`**: ignore unknown keys (why this matters is in the [next section](#extra)).
- **`database_url: str`**: no default value, so it is required.
- **`jwt_secret: SecretStr = Field(min_length=32)`**: a secret of at least 32 characters.
- **`workers: int = 1`**: a number, 1 by default.

The script adds sources one by one: at first there are the default value, `secrets_dir` and `.env`; then an environment variable is added; then an argument. At the end the line is removed from `.env`.

??? question "Think: what value will `environment` have at each of the four steps?"
    ```text
    --- 1. пріоритет джерел для environment
       default ← secrets_dir ← .env                 from-dotenv
       + змінна середовища                          from-os-environ
       + аргумент Settings(environment=...)         from-init
       без .env-рядка: secrets_dir                  from-secrets-dir
    ```

    (The lines mean: "priority of sources for environment", "+ environment variable", "+ argument", "without the .env line".)

    Each time the highest of the existing sources wins. When the line was removed from `.env`, the next strongest turned out to be `secrets_dir`, not the default value.

The practical consequence: `.env` is for development, and on the server the values come as environment variables (`environment:` in Compose, CI secrets) and override `.env` if it accidentally ends up in the image.

## A foreign key in `.env` { #extra }

Now Dmytro's second problem. Besides the variables with the `APP_` prefix, the script's `.env` has a line `DOCKER_PORT=8080`. The script tries to load the settings with the default `extra`, and then with `dotenv_filtering="match_prefix"`.

??? question "Think: `DOCKER_PORT` has no `APP_` prefix. Will `BaseSettings` notice it?"
    It will notice it and refuse to start:

    ```text
    --- 0. чужий ключ у .env (DOCKER_PORT)
       extra за замовчуванням                       ValidationError: extra_forbidden ('docker_port',)
                                                    str(exc) містить: Extra inputs are not permitted [type=extra_forbidden, input_value='8080', input_type=str]
       dotenv_filtering="match_prefix" (≥ 2.14)     postgresql://notes:dotenv-pass@db/notes
    ```

    (The heading says "a foreign key in .env"; `за замовчуванням` means "by default", `містить` means "contains".)

    From `.env`, `BaseSettings` reads **all** the keys, not only the ones with the prefix. And an extra key is an `extra_forbidden` error. With `dotenv_filtering="match_prefix"` the foreign key is skipped and the settings load.

One `.env` usually serves both the application and Compose (`POSTGRES_PASSWORD`, `DOCKER_PORT`). By default `BaseSettings` forbids extra keys from `.env`, even with an `env_prefix`, even if the key has no prefix. Environment variables do not affect this: they are always full of other things. The solutions:

- `extra="ignore"`: extra keys are ignored, but a typo in a name (`APP_DATABSE_URL`) will not be noticed by anyone either;
- `dotenv_filtering="match_prefix"`: only keys with the prefix are taken from `.env`, and a typo with the prefix still gives an error. Needs pydantic-settings 2.14+.

??? question "Think: why is `dotenv_filtering` better than `extra="ignore"`? Remember the `APP_WROKERS` typo from the story."
    With `extra="ignore"` the line `APP_WROKERS=4` in `.env` is quietly ignored: the same silent failure as with `os.getenv`. With `dotenv_filtering="match_prefix"` a key with the `APP_` prefix that is not in the model still gives `extra_forbidden`. Foreign keys (without the prefix) are skipped, and your own typos are not.

## `SecretStr` { #secret }

`SecretStr` is a type for strings that must not be shown: passwords, tokens, keys. This is the "sealed envelope" from our analogy. The script checks what a secret looks like in all the usual ways of printing a value.

??? question "Think: `print(settings)` prints all the settings. What will appear in place of `jwt_secret`? And in place of the password inside `database_url: str`?"
    ```text
    --- 2. SecretStr
       repr: SecretStr('**********') | str: ********** | f-рядок: **********
       get_secret_value(): dotenv-secre…
       print(settings): environment='from-secrets-dir' database_url='postgresql://notes:dotenv-pass@db/notes' jwt_secret=SecretStr('**********') admin_hash= …
       model_dump(): SecretStr | model_dump(mode='json'): **********
       database_url (str) у print(settings): True
       JSON Schema: {"format": "password", "minLength": 32, "title": "Jwt Secret", "type": "string", "writeOnly": true}
    ```

    (`f-рядок` means "f-string", `у print(settings)` "in print(settings)".)

    `jwt_secret` shows asterisks. But the password `dotenv-pass` in `database_url` was printed in full: for Pydantic it is an ordinary string, and it does not know there is a password inside.

Let us go through each line of the output:

1. **`repr`, `str`, f-string**: all three give asterisks.
2. **`get_secret_value()`**: the only way to get the real value. (The script prints only the first 12 characters.)
3. **`print(settings)`**: the secret is hidden, but the `database_url` with the password is visible.
4. **`model_dump()`**: in the Python dictionary the field remains a `SecretStr` object. In `mode='json'` it is asterisks.
5. **The check `"dotenv-pass" in str(settings)`**: `True`, the password really is in the text.
6. **JSON Schema**: the description of the field for the documentation: `"format": "password"` and `"writeOnly": true` ("for writing only, never given back").

- **`repr`, `str`, f-string give asterisks.** Only `get_secret_value()` hands out the value. It is called at the place of use: `jwt.encode(..., key=settings.jwt_secret.get_secret_value())`.
- **`model_dump(mode="json")` gives asterisks too.** Writing the settings to JSON and reading them back will not work: the secret becomes `**********`.
- **A password inside an ordinary string is not protected.** `database_url: str` with a password in the middle of the address was printed in full. Use either `SecretStr` for the whole address, or a separate `SecretStr` field for the password and build the address in code.
- `str(settings.jwt_secret)` where the value is needed gives `"**********"`: an authentication error, not a leak. So with `SecretStr` a mistake is safer.

## Errors at startup { #startup }

The main promise of `pydantic-settings` is **fail fast**: a bad value stops the application right at startup, not after a week of work. The script checks four situations: a secret that is too short, a word instead of a number, `.env` when started from another folder, and a variable name in lower case.

??? question "Think: `APP_JWT_SECRET=short-secret` is too short, and the field has the type `SecretStr`. Will the value `short-secret` be in the error text?"
    It will:

    ```text
    --- 4. помилки при старті
       APP_JWT_SECRET закороткий (SecretStr)        ValidationError: too_short ('jwt_secret',)
                                                    str(exc) містить: Value should have at least 32 items after validation, not 12 [type=too_short, input_value='short-secret', inpu
       APP_WORKERS=four                             ValidationError: int_parsing ('workers',)
                                                    str(exc) містить: Input should be a valid integer, unable to parse string as an integer [type=int_parsing, input_value='four', i
       env_file='.env', запуск з іншої папки        default-not-from-env
       змінна в нижньому регістрі                   lowercase-name
    ```

    (The lines mean: "errors at startup", "APP_JWT_SECRET too short", "contains", "started from another folder", "a variable in lower case".)

    `input_value='short-secret'`. `SecretStr` hides a value only once it has already passed validation. Here it did not pass, and Pydantic shows exactly what arrived. It is the same `input` column that was discussed in the [`ValidationError`](validation_error.md#mental-model) chapter.

Let us go through all four lines:

- **Fail fast is the main advantage.** `WORKERS=four` will not quietly become `1`: the application will not start, and the message will name the field.
- **But the error text contains `input_value`, even for `SecretStr`.** A secret that did not pass `min_length` will end up in the startup traceback, which means in the container and CI logs. `SecretStr` hides a value only after successful validation.
- **`env_file=".env"` is searched from the current folder.** Run `pytest` from the repository root or `uvicorn` from another folder, and `.env` is silently not found, and the default values are used. A path relative to the module is safer: `Path(__file__).parent.parent / ".env"`. For debugging, pydantic-settings 2.15+ shows where each value was taken from: `PYDANTIC_SETTINGS_DEBUG=1` together with the `DEBUG` log level.
- **Variable names are not case sensitive** by default.

`Path(__file__)` is the path to the code file where this line is written. `.parent` is its folder. Such a path does not depend on where the process was started from.

## One instance per process { #cache }

`Settings()` reads the environment variables, `.env` and the secret files every time. So the settings are created once:

```python
@lru_cache
def get_settings() -> Settings:
    return Settings()

SettingsDep = Annotated[Settings, Depends(get_settings)]
```

`@lru_cache` is a decorator from the `functools` module of the standard library. It remembers the result of a function: the first call creates `Settings()`, and all the following ones return the same object. `Depends(get_settings)` gives the settings to FastAPI routes as a dependency.

In tests use `app.dependency_overrides[get_settings] = lambda: Settings(database_url="sqlite://", ...)`, and between tests `get_settings.cache_clear()`. pydantic-settings 2.16+ has built-in `Settings.settings_cached()` and `Settings.settings_clear_cache()`, but `lru_cache` works on any version, and it is what the FastAPI documentation shows.

??? question "Think: `settings_cached()` was called twice, then `settings_clear_cache()`, then `settings_cached()` again. Is it the same object as the first time?"
    ```text
    --- 5. один екземпляр на процес
       settings_cached() двічі — той самий об'єкт: True
       після settings_clear_cache(): False
       from pydantic import BaseSettings: PydanticImportError `BaseSettings` has been moved to the `pydantic-settings` package. See https://pydantic.dev
    ```

    (The lines mean: "one instance per process", "twice, the same object", "after settings_clear_cache()".)

    No: after the cache is cleared a new object is created. The last line is about old code: in Pydantic 1 `BaseSettings` was in `pydantic` itself, and in Pydantic 2 it was moved to a separate package, `pydantic-settings`.

## `$` in `.env` { #dollar }

The last trap is the `$` character. It often appears in password hashes: a bcrypt hash looks like `$2b$12$...`. A **hash** is the result of a one-way function of a password: you can check a password against it, but you cannot restore the password from it. **bcrypt** is a common algorithm for such hashing.

In the script's `.env` the same hash is written twice: in single quotes and without quotes. There is also the line `APP_GREETING='hello-${DEMO_NAME}'`, where `DEMO_NAME=olena` is an environment variable.

??? question "Think: will pydantic-settings substitute the value of `${DEMO_NAME}` if it is in single quotes? And will it damage `$2b` without quotes?"
    ```text
    --- 3. $ у .env
       у лапках: $2b$12$abcdefghijklmnopqrstuv | без лапок: $2b$12$abcdefghijklmnopqrstuv
       ${DEMO_NAME} в одинарних лапках: hello-olena
    ```

    (`у лапках` means "in quotes", `без лапок` "without quotes", `в одинарних лапках` "in single quotes".)

    `${DEMO_NAME}` was substituted even in single quotes. And the hash without quotes stayed whole: pydantic-settings does not touch `$2b` without curly braces.

pydantic-settings reads `.env` through `python-dotenv`. That one substitutes only the form with curly braces, `${NAME}`, and does so **even in single quotes**. `$2b` without braces stays as it is. **Docker Compose** substitutes `$NAME` as well, so a bcrypt hash `$2b$12$...` without quotes gets cut off; single quotes in a `.env` for Compose protect against this. This is exactly how a hash got cut off in the bigger project, News Hub ([step 11](../tutorials/11_compose_deploy/index.md)). The same `.env` is read by two different parsers with different rules: put values with `$` in single quotes and check at startup that what arrived is what you expected (like `BCRYPT_HASH.fullmatch` in News Hub).

A **parser** here is a program that reads the `.env` file and splits it into "name = value" pairs. The trap is that there are two parsers, and their rules differ.

## The answer to the story { #solution }

Let us return to Dmytro.

??? question "Think: what from this chapter closes each of his four problems?"
    1. **The `APP_WROKERS` typo and a string instead of a number.** A `Settings` model with `workers: int` and `dotenv_filtering="match_prefix"`: a word instead of a number gives `int_parsing` at startup, and a typo with the prefix in `.env` gives `extra_forbidden`. (A typo in an *environment* variable will be caught by nothing: the environment is always full of other variables. That is why important values are made required, without a default value.)
    2. **The password in the log through `print(config)`.** `SecretStr` for secrets, and no password inside an ordinary `database_url` string.
    3. **`DOCKER_PORT` breaks the startup.** `dotenv_filtering="match_prefix"` (or `extra="ignore"` if the version is older than 2.14).
    4. **The secret in the CI log.** The text of a `ValidationError` contains `input_value`. For secrets, write your own check with a message that does not include the value.

## Later, in the news project { #news-hub }

The bigger project of the book, News Hub, went another way and does not use `pydantic-settings`. The settings are read with `os.getenv` in the modules, and secrets and related values are read by loader functions that follow the same fail fast principle:

```python title="steps/12_ci_cd/news_hub/security.py (fragment)"
def load_admin_settings(env: Mapping[str, str] = os.environ) -> AdminSettings | None:
    """None: the admin is not configured (write endpoints → 503). Configured badly: RuntimeError at startup."""
    secret, password_hash = env.get("JWT_SECRET", ""), env.get("ADMIN_PASSWORD_HASH", "")
    if not secret and not password_hash:
        return None
    if len(secret) < MIN_SECRET_LENGTH:
        raise RuntimeError(f"JWT_SECRET має бути не коротшим за {MIN_SECRET_LENGTH} символи; "
                           "згенеруй: python -m news_hub.security")
```

(The error message says: "JWT_SECRET must be at least {MIN_SECRET_LENGTH} characters long; generate one: python -m news_hub.security".)

Line by line:

1. **`env: Mapping[str, str] = os.environ`**: the function does not read the global `os.environ` directly, but what was passed to it. By default it is the real environment, in tests an ordinary dictionary.
2. **Both values are empty**: the admin is simply not configured: `None`, and the write endpoints answer `503`.
3. **The secret is too short**: `RuntimeError` at startup. The message says what is wrong and how to fix it, but **does not contain** the secret itself.

| | News Hub (`os.getenv` + loaders) | `pydantic-settings` |
|---|---|---|
| types | by hand: `int(os.getenv("RATE_LIMIT_REQUESTS", "5"))` | from annotations |
| error at startup | for secrets and the admin: `RuntimeError` without the secret's value | for all fields: `ValidationError`, **with** `input_value` |
| "not configured" | `None` → the endpoints answer `503` | <code>str &#124; None = None</code> |
| tests | the functions take `env: Mapping`, a test passes a dictionary | `Settings(...)` or `dependency_overrides` |
| `.env` | read only by Compose (`env_file: .env`) | read by the application itself |

The error message in News Hub deliberately does not contain the value of the secret, which is something `pydantic-settings` does not guarantee by default.

How these loaders behave with bad values is shown in the chapter [Trust boundary](trust_boundary.md#env).

## Traps { #traps }

Every trap here is a gap between what you expect from the settings and what happens. Try to predict the result.

### Case 1: the old import { #trap-import }

Code from an old example: `from pydantic import BaseSettings`.

??? question "Think: what happens in Pydantic 2?"
    `PydanticImportError`: `BaseSettings` moved to a separate package.

    **Rule:** `pip install pydantic-settings`; `from pydantic_settings import BaseSettings`.

### Case 2: a shared `.env` { #trap-shared-env }

One `.env` for Compose and the application. It has `POSTGRES_PASSWORD` and `DOCKER_PORT`.

??? question "Think: what will you see at startup with the default `extra`?"
    `extra_forbidden`: the application does not start because of the foreign keys.

    **Rule:** `dotenv_filtering="match_prefix"` or `extra="ignore"`.

### Case 3: a `.env` that "does not work" { #trap-env-file }

`env_file=".env"`. Locally everything works, but `pytest` from the repository root takes the default values.

??? question "Think: why?"
    The path to `.env` is counted from the current folder of the process. From another folder the file is silently not found.

    **Rule:** a path based on `__file__`.

### Case 4: `Settings()` in every request { #trap-per-request }

A route creates `Settings()` on every request.

??? question "Think: what happens every time?"
    Reading the environment variables, the `.env` file and the secret files, on every request.

    **Rule:** `@lru_cache` or `settings_cached()`.

### Case 5: `str()` instead of the value { #trap-str-secret }

The database connection string is built like this: `f"postgresql://news:{settings.db_password}@db/news"`, where `db_password: SecretStr`.

??? question "Think: with what password will the application try to connect?"
    With `**********`. An f-string calls `str()`, and `SecretStr` gives asterisks. There will be an authentication error, but no leak.

    **Rule:** `get_secret_value()`.

### Case 6: a password in an ordinary string { #trap-url-password }

`database_url: str = "postgresql://news:secret@db/news"`.

??? question "Think: what will `print(settings)` print?"
    The whole address together with the password: for Pydantic it is an ordinary string.

    **Rule:** `SecretStr` for the address or the password.

### Case 7: `min_length` on a secret { #trap-min-length }

`jwt_secret: SecretStr = Field(min_length=32)`. A secret that is too short was set on the server.

??? question "Think: what will get into the container's startup log?"
    The secret itself, in the `input_value` of the error text.

    **Rule:** check it in a validator with your own message that does not include the value.

### Case 8: `$` without quotes { #trap-dollar }

In a `.env` for Compose: `ADMIN_PASSWORD_HASH=$2b$12$...` without quotes.

??? question "Think: what will the application get?"
    A cut-off string. Compose took the part after `$` as a variable name, there is no such variable, and an empty string was put in its place.

    **Rule:** single quotes.

### Case 9: `.env` in git { #trap-git }

A `.env` file with production passwords was committed by accident.

??? question "Think: is it enough to delete it with the next commit?"
    No. The file stays in the history forever, and anyone with access to the repository can get it.

    **Rule:** `.env` goes into `.gitignore`, and the repository holds `.env.example`. A secret that got into git is changed.

### All the traps together { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `from pydantic import BaseSettings` | `PydanticImportError` in Pydantic 2 | `pip install pydantic-settings`; `from pydantic_settings import BaseSettings` |
| a shared `.env` for Compose and the application with the default `extra` | `extra_forbidden` at startup | `dotenv_filtering="match_prefix"` or `extra="ignore"` |
| `env_file=".env"` | depends on the folder you start from; silently not found | a path based on `__file__` |
| `Settings()` in every request | files are read on every request | `@lru_cache` or `settings_cached()` |
| `str(settings.secret)` for a connection | `"**********"` instead of the password | `get_secret_value()` |
| a password in `database_url: str` | printed by `print(settings)` | `SecretStr` for the address or the password |
| `min_length` on `SecretStr` and startup logs | the secret's value in `input_value` | a check in a validator with your own message without the value |
| a value with `$` without quotes in a `.env` for Compose | Compose cuts the string off | single quotes |
| `.env` in git | secrets in the history forever | `.env` in `.gitignore`, `.env.example` in the repository |

## Security { #security }

- **`.env` is only for your local machine.** The repository holds `.env.example` without values (as in News Hub). A secret that got into git counts as compromised: you change it, you do not just delete it from the history.
- **`SecretStr` protects against accidental printing, not against access.** Any code of the process can call `get_secret_value()`. It protects against logs, `repr` in tracebacks and `/debug` endpoints, but not against malicious code.
- **The text of a `ValidationError` at startup may contain a secret.** For secrets with constraints, use a validator with a message without the value.
- **Compare secrets with `hmac.compare_digest`**, not `!=`: an ordinary comparison stops at the first differing character, and the response time hints at how many characters matched.
- **Environment variables are visible** in `docker inspect`, `/proc/<pid>/environ` and child processes. For critical secrets use `secrets_dir` with files that only the process can access.

## Summary { #summary }

1. **The sources have a clear order**: arguments → environment variables → `.env` → `secrets_dir` → default values. The first one found wins.
2. **Fail fast.** A bad value stops the startup and names the field, instead of quietly becoming the default value.
3. **`BaseSettings` forbids foreign keys in `.env`** by default. For a `.env` shared with Compose use `dotenv_filtering="match_prefix"`.
4. **`SecretStr` hides a value from printing**, but not in the error text if the value did not pass validation. A password inside an ordinary string is not protected.
5. **`env_file` is relative to the current folder**, `$` in `.env` is read differently by two parsers, and the settings are created once per process.

## Check yourself { #questions }

1. In what order does `pydantic-settings` look for the value of a field?
2. Why does `Settings()` fail with `extra_forbidden` if `.env` has `DOCKER_PORT`? How can you fix it without losing the typo check?
3. What does `str(settings.jwt_secret)` return, and how do you get the real value?
4. How can a secret get into the log even if the field is a `SecretStr`?
5. Why does `env_file=".env"` sometimes "not work"?
6. Why is `Settings()` not created in every request?
7. How does the handling of `$` in `.env` differ between pydantic-settings and Docker Compose?

??? success "Answers"

    1. `Settings(...)` arguments (and with `cli_parse_args`, the CLI ranks even higher), environment variables, `.env`, `secrets_dir`, default values.
    2. `BaseSettings` has `extra="forbid"` by default, and this applies to the keys from `.env`. `dotenv_filtering="match_prefix"` takes from `.env` only the keys with the prefix.
    3. `"**********"`; the real one is `get_secret_value()`.
    4. Through the text of a `ValidationError` at startup: `input_value` contains the value that did not pass validation.
    5. The path is relative to the current folder of the process, not to the module; the file is silently not found.
    6. Every creation reads the environment variables and the files; one instance per process comes from `lru_cache` or `settings_cached()`.
    7. pydantic-settings (python-dotenv) leaves `$2b` as it is, but substitutes `${NAME}` even in single quotes; Compose substitutes `$NAME` too, so a bcrypt hash without quotes gets cut off.

## Reference { #reference }

Copies of the tables from this chapter for quick lookup.

### Order of the sources { #reference-priority }

| Place | Source | Typical use |
|---|---|---|
| 0 | command line arguments (only with `cli_parse_args=True`) | command line tools |
| 1 | `Settings(...)` arguments | tests |
| 2 | environment variables | server, Compose, CI |
| 3 | the `.env` file | development on a laptop |
| 4 | `secrets_dir` | Docker/Kubernetes secrets |
| 5 | default values | everything that is not set |

### `SettingsConfigDict` { #reference-config }

| `SettingsConfigDict` parameter | What it does |
|---|---|
| `env_prefix="APP_"` | the field `database_url` is read from the variable `APP_DATABASE_URL` |
| `env_file=".env"` | the dotenv file; the path is **relative to the current folder**, not to the module |
| `secrets_dir="/run/secrets"` | each file is one value (Docker/Kubernetes secrets) |
| `env_nested_delimiter="__"` | `APP_DB__HOST` → `settings.db.host` |
| `case_sensitive` | `False` by default: `app_database_url` works too |
| `extra` | **`"forbid"`** by default, unlike `BaseModel`, where it is `"ignore"` |
| `dotenv_filtering="match_prefix"` | take from `.env` only the keys with the prefix (pydantic-settings ≥ 2.14) |

### Common mistakes { #reference-mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `from pydantic import BaseSettings` | `PydanticImportError` in Pydantic 2 | `pip install pydantic-settings`; `from pydantic_settings import BaseSettings` |
| a shared `.env` for Compose and the application with the default `extra` | `extra_forbidden` at startup | `dotenv_filtering="match_prefix"` or `extra="ignore"` |
| `env_file=".env"` | depends on the folder you start from; silently not found | a path based on `__file__` |
| `Settings()` in every request | files are read on every request | `@lru_cache` or `settings_cached()` |
| `str(settings.secret)` for a connection | `"**********"` instead of the password | `get_secret_value()` |
| a password in `database_url: str` | printed by `print(settings)` | `SecretStr` for the address or the password |
| `min_length` on `SecretStr` and startup logs | the secret's value in `input_value` | a check in a validator with your own message without the value |
| a value with `$` without quotes in a `.env` for Compose | Compose cuts the string off | single quotes |
| `.env` in git | secrets in the history forever | `.env` in `.gitignore`, `.env.example` in the repository |

The output of `settings_demo.py` was verified on 2026-12-24 with Pydantic 2.14.4 and pydantic-settings 2.16.4: it matches what is shown in this chapter.

## What's next { #next }

[Pydantic ConfigDict: extra forbid, frozen, from_attributes](config_dict.md): we have already met `extra="forbid"` in `BaseSettings`; now come all the main model settings and how they protect against mass assignment.

**Sources:** Pydantic — [Settings Management](https://docs.pydantic.dev/latest/concepts/pydantic_settings/) (the sections "Field value priority", "Dotenv (.env) support", "Secrets", "Parsing environment variable values"), [Types — SecretStr](https://docs.pydantic.dev/latest/api/types/#pydantic.types.SecretStr); FastAPI — [Settings and Environment Variables](https://fastapi.tiangolo.com/advanced/settings/); [Docker Compose — Interpolation](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/); [The Twelve-Factor App — Config](https://12factor.net/config).
