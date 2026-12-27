---
title: "fastapi deploy: Which Files Are Uploaded, How to Ignore"
description: "How to see the list of files fastapi deploy will take before running it, hide a database and backups with .fastapicloudignore and set dependencies."
---

# fastapi deploy: Which Files Are Uploaded, How to Ignore

**In short.** The `fastapi deploy` command packs the whole project folder except `.env`, `.venv` and `.git`. It can take a SQLite file and backups, and `.gitignore` does not work without a repository. Create `.fastapicloudignore` with the lines `*.db` and `backups/`, and write the Python version and dependencies in `pyproject.toml`.

> **Why this page.** You will see the full list of files that `fastapi deploy` will take **before** you run it, and remove other people's correspondence from it.

## One Command, Four Actions { #four }

According to the documentation, `fastapi deploy` does four things: packs and uploads the files, installs dependencies, starts the new version and checks that it is alive. If the new one does not come up, the previous one stays.

The first action happens on your computer. So you can look into it without an account.

??? question "Think: Dmytro's project folder holds code, tests, `.env`, `news_hub.db` and `backups/`. What of this will go?"
    The first thing that comes to mind: "everything except what is in `.gitignore`". That is almost true, and today the whole page is in the word "almost".

## Look without Sending { #look }

The `fastapi` command is installed on your machine, and so is the function that picks the files. Dmytro calls only that:

```python
from collections import Counter
from pathlib import Path

from fastapi_cloud_cli.commands.deploy.archive import _rignore_walk

root = Path(".").resolve()
files = [path.relative_to(root) for path in _rignore_walk(root) if path.is_file()]
print(len(files), "файлів")
for name, count in Counter(path.parts[0] for path in files).most_common():
    print(count, name)
```

!!! note "The underscore at the start of the name"
    `_rignore_walk` is an internal function. It may disappear in a new version, so an application does not rely on it. For curiosity and for a test you may.

Dmytro copied the project to the laptop as an archive, without the `.git` folder. Here is what came out (`файлів` means "files"):

```text
156 файлів
64 tests
46 news_hub
12 migrations
7 examples
5 scripts
3 .claude
1 news_hub.db
…
1 backups
…
```

Dmytro rereads two lines. `news_hub.db` holds the subscriptions, topics and settings of real people. `backups` is the same for past weeks. One more command, and it would have lain in someone else's storage.

And where is `.env`? It is not there. The command never takes the `.env` and `.env.*` files, nor `.venv` and `.git`: this is written in the command itself. It knows nothing about your database.

??? question "Think: `backups/` is written in `.gitignore`. Why is it in the list?"
    Because `.gitignore` works when the folder is a git repository. Here there is no `.git`, and the rules are silent. With a repository `backups/` disappears from the list, and there are 155 files. And `news_hub.db` stays even then: it was not in the `.gitignore` of this step.

## The Fix: a List of What Stays at Home { #ignore }

There is a separate file for this, `.fastapicloudignore`. It is written like `.gitignore`, but it always works and takes priority. Its comment lines in Ukrainian say that the SQLite file and the backups are people's correspondence:

```text
# дані: файл SQLite і резервні копії — це листування людей, а не код
*.db
*.sqlite3
*.rdb
backups/

# розробка
tests/
examples/
…
```

The same list after that:

```text
62 файлів
46 news_hub
12 migrations
1 alembic.ini
1 uv.lock
1 pyproject.toml
1 data
```

There were 156 files, now there are 62, and the list holds only what the application cannot work without. With the `.git` folder or without it the result is the same.

So that nobody breaks this by accident in half a year, the test `test_data_and_backups_stay_at_home` guards the list. It puts a database, a copy and `.env` into an empty folder and asks the same function what will go.

!!! danger "Forgot earlier: assume the data is no longer at home"
    If the database went even once, a rule in `.fastapicloudignore` will not bring it back. Passwords and tokens from such a file are changed, not hidden.

## The Shopping List { #dependencies }

On your own server the Dockerfile installed the dependencies. There is none here: the cloud reads `pyproject.toml` and the file of exact versions `uv.lock`.

```toml
[project]
name = "news-hub"
version = "0.15.0"
requires-python = "==3.12.*"
dependencies = [
    "pydantic>=2.14",
    "fastapi[standard]>=0.166",
    # … the rest are the same as in requirements.txt
]

[tool.fastapi]
entrypoint = "news_hub.api:app"
```

Three lines here are more important than they seem.

- **`requires-python`.** Without it the cloud takes the newest Python. News Hub is tested on 3.12, and the Dockerfile has 3.12 too.
- **`fastapi[standard]`.** The `fastapi` command comes exactly with it. The list for Docker keeps `fastapi[opentelemetry]`: there uvicorn runs directly.
- **`entrypoint`.** The application is not in `main.py`, and without a hint you would have to name it every time. The check is simple: if `fastapi dev` starts without arguments, the cloud starts it too.

Now the dependencies are written twice, and two lists drift apart sooner or later. Dmytro checked what `uv lock` without care would give: FastAPI 0.168.4 in the cloud against 0.166.0 in the Docker image, and two dozen more such pairs. A bug that exists in only one of two places is the hardest to find. So the versions were aligned, and the test `test_cloud_and_docker_run_the_same_versions` compares both files.

## The Dress Rehearsal { #rehearsal }

Will 62 files be enough? Dmytro unpacks the archive into a separate folder and builds an image from it:

```dockerfile
FROM python:3.12-slim
RUN pip install -q uv
WORKDIR /app
COPY app/pyproject.toml app/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY app ./
CMD ["uv", "run", "--no-sync", "fastapi", "run", "--port", "8000"]
```

The image is built, `/health` answers. So everything needed got into the list. This does not prove that the cloud will do the same, but half of the reasons for a red deployment are already ruled out.

## Check Yourself { #self-check }

1. Why should you look at the file list before deployment and not after?
2. How is `.fastapicloudignore` more reliable than `.gitignore`?
3. Why compare the versions in `uv.lock` and `requirements.lock`?

??? success "Answers"

    1. Uploaded data is no longer at home, and you cannot take it back.
    2. It works without a git repository too, has priority, and you can write in it what lies in git but is not needed in the cloud.
    3. Otherwise a bug appears in only one of two places, and the cause is not visible in the code.

Next: [Python Cold Start: Scheduled Tasks When an App Sleeps](sleep.md).

**Official documentation:** [Ignore or Un-ignore Files](https://fastapicloud.com/docs/builds-and-deployments/fastapicloudignore/): the rules of `.fastapicloudignore`; [Install Dependencies](https://fastapicloud.com/docs/builds-and-deployments/install-dependencies/): `pyproject.toml`, `uv.lock`, the Python version.
