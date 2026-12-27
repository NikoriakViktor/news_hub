---
title: "How to Run a FastAPI Project with uv: pyproject.toml, uv.lock"
description: "Create and run a FastAPI project with uv: uv init, uv add, uv run fastapi dev. What pyproject.toml, uv.lock and .python-version are for, with an example."
---

# How to Run a FastAPI Project with uv: pyproject.toml, uv.lock { #uv }

**In short.** Create a project with `uv init --bare`, add FastAPI with `uv add "fastapi[standard]"`, and start the server with `uv run fastapi dev`. The libraries you need are written in `pyproject.toml`, the exact versions are in `uv.lock`, and uv creates the `.venv` environment itself. This is how the official FastAPI documentation recommends starting.

> The [“Zero to Hero: Notes”](index.md) route · chapter 7+ (part 1, after the project of files) · [← 7. A Project of Several Files](07_project.md) · [8. SQLite: Data in a Database →](08_raw_sql.md)
> Code: [`examples/notes_api/api_13_uv`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_13_uv) — [`pyproject.toml`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_13_uv/pyproject.toml), [`uv.lock`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_13_uv/uv.lock), [`.python-version`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_13_uv/.python-version).

> **What you will take away from this chapter.** The code of the notes will not change by a single line. What changes is how the project moves to another computer. You will describe it in `pyproject.toml`, fix the exact versions in `uv.lock`, pin the Python version and start everything with one command, without `activate`. You will also see what happens when the list of libraries and the lock no longer match, and what `uv` will not do for you.

## Where we are { #where }

After [chapter 7](07_project.md) Dmytro has the `notes_app/` package, a `requirements.txt` of three lines, and a `pyproject.toml` that contains only `entrypoint`. Everything works on his laptop: he created the environment back in chapter 1 and has simply been activating it since then.

## Story: “It doesn't start on my machine” { #story }

Taras finally has access to the repository. He clones the project, goes into the folder and types what he saw on Dmytro's screen:

```text
$ fastapi dev
bash: fastapi: command not found
```

“Create an environment,” answers Dmytro. “Then activate it, install the dependencies and start it.”

“What environment? Where is this written?”

It takes Taras half an hour to put everything together from the chat messages. The server works, but the two of them have different lists of versions. And Dmytro sees three pains at once:

1. **The way to start the project lives in a chat, not in the project.** There are four commands, the order matters, and on Windows two of them are different.
2. **The same `requirements.txt` gives different libraries.** `fastapi[standard]>=0.167` means “this one or newer”, so the result depends on the day you install it.
3. **It is not clear what in the environment is yours and what came along with it.** You removed a library, but its companions stayed.

The second pain is easy to measure. Take the same `requirements.txt` from step 12 and ask what would have been installed on 11 December 2026 and what on 27 December. Here are five lines of the difference:

```text
$ diff versions_2026-12-11.txt versions_2026-12-27.txt
< fastapi==0.168.0
< python-multipart==0.0.34
< starlette==1.10.0
< typer==0.29.3
< uvicorn==0.56.0
---
> fastapi==0.169.0
> python-multipart==0.0.37
> starlette==1.11.2
> typer==0.30.1
> uvicorn==0.58.0
```

In sixteen days 23 libraries out of 63 changed. In Dmytro's file nothing changed.

??? question "Think: which is more dangerous, a server that did not start or a server that started with other versions?"
    The second one. You see the first one at once: `command not found`, and you go looking for the reason. The second one is silent. An error that only Taras has will look like an error in his app, and people will start looking for it in the wrong place.

## First attempt: `pip freeze` { #freeze }

Dmytro knows this recipe from Django: write down everything that is installed in the environment.

```bash
pip freeze > requirements.txt
```

The second pain is gone: the versions are now exact. But instead of three lines the file has 63. Among them are `annotated-doc`, `h11`, `rignore`. Dmytro did not choose them and does not know whether they can be removed.

The third pain is real, and `pip` does not cure it. In a clean environment where only `fastapi[standard]` was installed, there are 60 packages, including `pip` itself. After removing it (`59 пакетів` means “59 packages”):

```text
$ pip uninstall -y fastapi
  Successfully uninstalled fastapi-0.169.0
$ pip list
… 59 пакетів
```

FastAPI left, and everybody it brought along stayed.

??? question "Think: a `requirements.txt` of three lines and a file of 63 lines answer different questions. Which ones?"
    The three lines say **what I want**: FastAPI, a client for tests, pytest. The 63 lines say **what exactly I got** on a certain day. You need both answers: a person writes the first, and a program writes the second. The trouble starts when people try to squeeze them into one file.

## Idea: a shopping list and a receipt { #idea }

Dmytro's mum, Olena, writes in her notes: “Buy milk”. This is a **shopping list**: short, only what is needed. After the shop she has a **receipt**: which milk exactly, how much it costs, and also a bag she did not think about. With the list, two people will bring different milk. With the receipt, they will bring the same.

| In life | In the project | Who writes it | In git |
|---|---|---|---|
| the shopping list | `pyproject.toml` | you, or `uv add` for you | yes |
| the receipt | `uv.lock` | only `uv` | yes |
| the fridge | `.venv/` | `uv`, from the receipt | no |

Nobody carries a fridge around. It is filled again from the receipt, and that is cheap.

## Theory { #theory }

[`uv`](https://docs.astral.sh/uv/) is one program instead of several: it installs libraries (like `pip`), creates environments (like `venv`), keeps the lock file, and downloads Python itself if the version you need is missing. You install it once per computer, not into every project:

=== "Linux / macOS"

    ```bash
    curl -LsSf https://astral.sh/uv/install.sh | sh
    ```

=== "Windows (PowerShell)"

    ```powershell
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    ```

Other ways, including Homebrew and winget, are in the [installation guide](https://docs.astral.sh/uv/getting-started/installation/). From here on the commands are the same on all systems.

### A new project: four commands { #new }

This is how the [FastAPI tutorial](https://fastapi.tiangolo.com/tutorial/) starts, and this is how Dmytro would start if he were making the notes today:

```bash
uv init notes-api --bare
cd notes-api
uv add "fastapi[standard]"
uv run fastapi dev
```

`--bare` creates only `pyproject.toml`, without sample code. For the last command the folder must already contain `main.py` from chapter 1.

### What `uv run` is for { #run }

Before it starts the command, `uv run <command>` does three things: it checks that `uv.lock` matches `pyproject.toml`, brings `.venv` to the state described in the lock, and only then runs the command inside this environment. That is why you do not need `activate`, and you cannot forget it.

| Before | After |
|---|---|
| `python3 -m venv .venv`, `activate`, `pip install -r requirements.txt`, `fastapi dev` | `uv run fastapi dev` |
| `pytest -q` in an activated environment | `uv run pytest -q` |
| `pip install X` and add it to `requirements.txt` | `uv add X` |
| `pip uninstall X`, and its companions stay | `uv remove X` |

### Libraries for running and for development { #dev }

The server needs FastAPI. `pytest` is needed by Dmytro, not by the users. So the test libraries go into a separate group:

```bash
uv add --dev pytest httpx2
```

Both groups are installed on the laptop. On the server, `uv sync --no-dev` keeps only the first one.

## The change in the code { #change }

Dmytro is not starting from zero: the `notes_app/` folder is already there. He tries to add FastAPI and is refused at once:

```text
$ uv add "fastapi[standard]"
error: Project is missing a `[project]` table; add a `[project]` table to use production dependencies, or run `uv add --dev` instead
$ uv init --bare
error: Project is already initialized in `…/api_12_project` (`pyproject.toml` file exists)
```

There is a `pyproject.toml`, but it contains only the address of the application for `fastapi dev`. It does not say what this project is and what it needs. Dmytro adds a `[project]` table at the top of the file:

```toml
[project]
name = "notes-api"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = []
```

And leaves the rest to `uv`:

```bash
uv python pin 3.12
uv add "fastapi[standard]"
uv add --dev pytest httpx2
```

Here is the whole [`pyproject.toml`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_13_uv/pyproject.toml) after that:

```toml
[project]
name = "notes-api"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "fastapi[standard]>=0.169.0",
]

[tool.fastapi]
# `fastapi dev` / `fastapi run` take the application from here
entrypoint = "notes_app.main:app"

[dependency-groups]
dev = [
    "httpx2>=2.18.2",
    "pytest>=9.2.0",
]
```

| Table | What it answers | Who reads it |
|---|---|---|
| `[project]` | what the project is called, which Python and which libraries it needs | `uv`, `pip`, FastAPI Cloud |
| `[tool.fastapi]` | where `app` is | `fastapi dev`, `fastapi run`, `fastapi deploy` |
| `[dependency-groups]` | what only a developer needs | `uv` |

Three lines from a person and 66 entries in `uv.lock`. It is useful to open the lock, but you must not edit it by hand:

```toml
[[package]]
name = "fastapi"
version = "0.169.0"
source = { registry = "https://pypi.org/simple" }
```

Next to every version it also stores the hash of the file. If a package on the server is replaced with another one, the hash will not match, and the installation will stop.

Dmytro deletes `requirements.txt`. Two lists in one project will sooner or later stop matching.

### A trap: `requires-python` does not choose Python { #python-version }

At first Dmytro did not run `uv python pin`. On Taras's machine the same project answered like this:

```text
$ uv run fastapi dev
Using CPython 3.15.1
Creating virtual environment at: .venv
```

Dmytro has 3.12, and Taras has 3.15. There is no error: `>=3.12` is a **lower bound**, and 3.15 satisfies it. The exact version is kept in a separate file, `.python-version`, and this is the file that `uv python pin 3.12` creates. It goes into git too.

And if you ask for an older Python, the bound works:

```text
$ uv run -p 3.11 python -V
Using CPython 3.11.17
error: The requested interpreter resolved to Python 3.11.17, which is incompatible with the project's Python requirement: `>=3.12` (from `project.requires-python`)
```

## The result { #result }

Taras deletes the old folder, clones the project again and types one command. This is what the console showed on 27 December 2026:

```text
$ uv run fastapi dev
Using CPython 3.12.3 interpreter at: /usr/bin/python3.12
Creating virtual environment at: .venv
Installed 63 packages in 54ms

 ⚡️ Starting FastAPI in development mode
 🐍 Using import string: notes_app.main:app
 🌐 Server started at http://127.0.0.1:8000
    Documentation at http://127.0.0.1:8000/docs
```

No activation, no chat, and the same 63 versions as Dmytro has. The tests run the same way:

```text
$ uv run pytest -q
...                                                                      [100%]
3 passed in 1.05s
```

It is 54 milliseconds because the libraries were already in the `uv` cache on this computer. Here is a fair comparison: the same `requirements.txt` from step 12, a new empty environment, one run on one laptop:

| | `pip install` | `uv pip install` |
|---|---|---|
| first installation, no cache | 37.4 s | 3.5 s |
| the libraries are already in the cache | 10.9 s | 0.2 s |

Your numbers will be different: they depend on the network and the disk. The important consequence is that you no longer have to take care of `.venv`. If it breaks, delete the folder and run `uv sync`.

## Break it on purpose: the list changed, the receipt did not { #locked }

Dmytro adds `"sqlalchemy>=2.0"` to `dependencies` by hand and forgets about the lock. On a laptop `uv run` will quietly update `uv.lock`. On a server and in CI it must not be quiet, so there you ask it to check:

```text
$ uv sync --locked
error: The lockfile at `uv.lock` needs to be updated, but `--locked` was provided.

hint: To update the lockfile, run `uv lock`.
```

The command ends with code 1, and the build stops. This is exactly how this step is checked in this book's GitHub Actions:

```yaml
- uses: astral-sh/setup-uv@v6
- run: uv sync --locked
- run: uv run pytest -q
```

### Updating one library { #upgrade }

The lock keeps the versions until you ask for others yourself. Imagine that it has FastAPI 0.167.0:

```text
$ uv lock --upgrade-package fastapi
Resolved 66 packages in 193ms
Updated fastapi v0.167.0 -> v0.169.0
```

One command, one line in the report, and git shows exactly what changed. Then run `uv run pytest -q`, and if it is green, commit. To update everything at once, use `uv lock --upgrade`.

### If somebody needs a `requirements.txt` { #export }

Some services and a [Dockerfile with `pip`](https://fastapi.tiangolo.com/deployment/docker/) expect the old file. You do not keep it by hand, you get it from the lock:

```bash
uv export --format requirements-txt --no-dev --no-emit-project --output-file requirements.txt
```

## The other steps of the book { #other-steps }

The folders of the other steps contain a `requirements.txt`, so that you can run them without `uv` too. With `uv` it is just as easy, without `venv` and `activate`:

```bash
uv run --with-requirements requirements.txt fastapi dev
```

This command will create a `.venv` and a `uv.lock` in the folder that the step does not use: you do not need them in git.

## The rule { #rule }

> **What I want goes into `pyproject.toml`, what I got goes into `uv.lock`, both into git, and `.venv` never.** Add libraries with `uv add`, run things with `uv run`. Pin the Python version with `uv python pin`. On a server and in CI, use `uv sync --locked`.

## How it is in Django { #django }

Django does not dictate anything here: `uv` works the same way for both.

| What | Dmytro's Django project | FastAPI with `uv` |
|---|---|---|
| the list of libraries | `requirements.txt` | `pyproject.toml` |
| the exact versions | `pip freeze` | `uv.lock` |
| starting the server | `activate`, `python manage.py runserver` | `uv run fastapi dev` |
| the same with `uv` | `uv run python manage.py runserver` | `uv run fastapi dev` |
| where it says what to run | `manage.py`, `settings.py` | `[tool.fastapi] entrypoint` |

## What `uv` does not solve { #limits }

- **Whether a new version works with your code.** `uv` picks versions that agree with each other. Whether the notes work with them, only the [tests](17_testing.md) will tell.
- **Services outside Python.** You cannot write PostgreSQL and Redis into `pyproject.toml`. For them there is [Docker](../10_docker_and_ci/README.md).
- **Passwords and keys.** They do not belong in `pyproject.toml` or in the lock: for them there are [environment variables](../02_typing_and_pydantic/settings.md).
- **Whom to let into the project.** A hash proves that the file is the same, but it does not prove that the library is good. Before you type `uv add`, look at what the package is and whether its name is spelled correctly.

## Comparison with the previous step { #diff }

```bash
git diff --no-index --stat examples/notes_api/api_12_project examples/notes_api/api_13_uv
```

- `notes_app/` and the tests: no changes;
- `requirements.txt` → the `[project]` and `[dependency-groups]` tables in `pyproject.toml`;
- new files: `uv.lock` and `.python-version`.

## Check yourself { #check }

??? question "1. Taras deleted `uv.lock` because “it is too big” and ran `uv run fastapi dev`. What will happen?"
    The server will start. `uv` will create a new lock with the newest versions that `pyproject.toml` allows. So the second pain is back: Taras again has different libraries from Dmytro.

??? question "2. Why does `.venv` not go into git, while `uv.lock` does?"
    `.venv` is thousands of files put together for one system and one Python: they will not move from Linux to Windows. `uv.lock` is a text from which the same environment is built on any system.

??? question "3. `pytest` was written into `dependencies` instead of the `dev` group. What will break?"
    Nothing. It is just that `uv sync --no-dev` on the server will install it too: more packages, a bigger image, more code that has to be updated.

??? question "4. In a clean project with only FastAPI, `uv remove fastapi` removed all 59 packages, and `pip uninstall` removed one. How does `uv` know that the rest is not needed?"
    After the removal it calculated the lock again from what is left in `pyproject.toml`. The packages that nobody on the list needs any more did not get into the new lock, and `.venv` was brought in line with it. `pip` does not remember what you asked for yourself and what came along with it.

## What's next: the notes still disappear { #next }

**Growth point.** Now Dmytro and Taras have the same code, the same Python and the same libraries. Taras creates a note on his machine, restarts the server, and the note disappears. “So it's not my computer,” he says. And for the first time you can say that for sure.

The notes still live in a dictionary in the memory of the process. In [chapter 8](08_raw_sql.md) they will move into an SQLite database file.

**Official documentation:**

- [FastAPI tutorial: installation](https://fastapi.tiangolo.com/tutorial/): `uv init`, `uv add`, `uv run fastapi dev`.
- [Virtual environments in FastAPI](https://fastapi.tiangolo.com/virtual-environments/): why the author of FastAPI recommends `uv`.
- [uv and FastAPI](https://docs.astral.sh/uv/guides/integration/fastapi/): how to move an existing project and build a Docker image.
- [Projects in uv](https://docs.astral.sh/uv/guides/projects/): `pyproject.toml`, `uv.lock`, `.python-version`.
- [Locking and syncing](https://docs.astral.sh/uv/concepts/projects/sync/): `--locked`, `--upgrade-package`.
- [Writing your pyproject.toml](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/): all the fields of the `[project]` table.
