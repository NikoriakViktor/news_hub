---
title: ".dockerignore for Python: Example and a Smaller Image"
description: "A .dockerignore example for a Python project: keeping .env, .venv and tests out of the image, why a secret stays in a layer, and the size before and after."
---

# .dockerignore for Python: Example and a Smaller Image

**In short.** `COPY . .` copies the whole folder into the image, together with `.env`, `.venv` and tests, and Docker does not read `.gitignore`. Create a `.dockerignore` file with the lines `.env`, `.venv`, `**/__pycache__`, `tests`. A secret that is already in a layer cannot be removed with `rm`, so do not let it in.

> Step 10 · chapter 1 of 4. Code: [`.dockerignore`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/.dockerignore), [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/requirements.txt), [`requirements-dev.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/requirements-dev.txt).
> Theory: [Part X. Docker and CI/CD](../../10_docker_and_ci/README.md).

> **What you will take away from this chapter.** You will build the first News Hub image from an "ordinary" Dockerfile and see that it got your keys, a local environment of hundreds of megabytes and the testing tools. Then, with two small files, `.dockerignore` and `requirements-dev.txt`, you will make the image more than twice as small and remove everything that should not be there.

## Docker in a minute { #glossary }

| Word | What it is | In News Hub |
|---|---|---|
| **image** | an unchangeable snapshot of a file system + a start command; built from a `Dockerfile` | `news_hub:10` |
| **layer** | the result of one `Dockerfile` instruction; an image is a stack of layers, shared layers are not duplicated | `pip install`: 231 MB, code: 872 kB |
| **container** | a process started from an image, with its own file system, network and user | `api`, `redis` |
| **volume** | a directory that lives separately from the container: the container is removed, the data stays | `news_data` → `/data` |
| **network** | containers in one network see each other by name | `news`: `redis://redis:6379` |
| **registry** | a storage for images (Docker Hub, GHCR) | step 12 |
| **build context** | the folder that `docker build` packs and hands to Docker; `COPY` takes files only from it | `steps/10_docker` |

Installation: [Docker Desktop](https://docs.docker.com/get-started/get-docker/) (Windows, macOS) or Docker Engine (Linux). To check it, run `docker run --rm hello-world`. All measurements in this step were made on Docker 29.1.3.

## The idea: a suitcase for a business trip { #idea }

Imagine you are packing a suitcase for a business trip. The easiest way is to empty the whole wardrobe into it: you will definitely forget nothing. But the suitcase will be heavy, it will take a long time to check at the border, and you will also carry things you should not show to strangers: a notebook with passwords, the keys to your flat.

An experienced traveller does it differently: they keep a **"do not take" list** (notebook, keys, winter jacket) and a **separate "home only" list** (dumbbells, sewing machine). The suitcase holds only what is needed on the road.

| Suitcase | Image |
|---|---|
| the whole wardrobe | the project folder: code, `.env`, `.venv`, tests, caches |
| the "do not take" list | `.dockerignore` |
| "home only" | `requirements-dev.txt`: pytest, mypy, fakeredis |
| the suitcase | the image: Python, runtime dependencies, code |

## The task { #task }

Pack News Hub into an image so that the image holds the **application** and nothing else: no `.env` with keys, no local `.venv`, no tests, no pytest.

We start with the `Dockerfile` of a starter backend template:

```dockerfile title="Dockerfile of the starter template"
FROM python:3.12-slim

WORKDIR /app

# Dependencies: a separate layer (cached)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Code
COPY . .

# Do not run as root
RUN adduser --disabled-password --gecos "" appuser
USER appuser

# uvicorn: 4 worker processes, 0.0.0.0 for Docker networking
CMD ["uvicorn", "backend.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]
```

A lot here is already right: a small `slim` base image, dependencies in a separate layer before the code, a user other than root, `CMD` as a JSON array. We keep all of this.

??? question "Think: `COPY . .` means “copy everything from the folder”. What exactly is in your `steps/09_telegram_bot` folder after a week of work?"
    The code, yes. But also: `.env` with the keys you put there in step 7; `.venv` with all the libraries; `__pycache__` after every run; `.mypy_cache`; the database file `news_hub.db`; tests; `.claude/`. `COPY . .` does not tell code from the rest: it copies **everything** Docker received as the build context.

## The old Dockerfile over News Hub { #old }

We take it unchanged (only the path to the application is `news_hub.api:app`) and build it in the folder of step 9, the way a developer has it: `.env` with keys and `.venv` lie next to the code, and there is no `.dockerignore` yet.

```text
$ time docker build --no-cache --progress=plain -t news_hub:old .
#4 transferring context: 259.38MB 2.7s done
…
real    1m6.355s

$ docker images news_hub:old
IMAGE          ID             DISK USAGE   CONTENT SIZE
news_hub:old   787de106333f       1.01GB          204MB

$ docker history news_hub:old --format '{{.Size}}\t{{.CreatedBy}}'
0B        CMD ["uvicorn" "news_hub.api:app" "--host" "…
0B        USER appuser
73.7kB    RUN /bin/sh -c adduser --disabled-password -…
314MB     COPY . . # buildkit
363MB     RUN /bin/sh -c pip install --no-cache-dir -r…
12.3kB    COPY requirements.txt . # buildkit
8.19kB    WORKDIR /app

$ docker run --rm news_hub:old cat /app/.env
JWT_SECRET=local-dev-secret-do-not-ship-xxxxxxxxxxxxxxxxxxxx
GEMINI_API_KEY=AIza-FAKE-KEY-FOR-BOOK

$ docker run --rm news_hub:old pip list | grep -E "^(pytest|mypy|fakeredis) "
fakeredis                                2.41.0
mypy                                     2.4.1
pytest                                   9.2.0

$ docker run --rm news_hub:old ls -A /app
.claude .coveragerc .env .venv CLAUDE.md Dockerfile README.md alembic.ini data docker-compose.yml examples migrations news_hub postman pyproject.toml pytest.ini requirements.txt tests
```

The `.env` here is a training one, with fake keys: we put it into a copy of the project on purpose, the way it lies on a developer's machine. `DISK USAGE` is how much space the unpacked image takes on disk; `CONTENT SIZE` is how much its compressed layers weigh (roughly what is transferred to a registry).

What we see:

- **secrets in the image.** `.env` was copied together with the code. Whoever gets the image (a registry, a colleague, CI) gets the keys too;
- **the `COPY . .` layer is 314 MB**: the local `.venv` got in there (298 MB in this example), built for another OS and useless for the container. A bigger `.venv` means a bigger image;
- **259 MB of context** is packed by `docker build` and handed to Docker on every build, even before the first instruction;
- **pytest, mypy, fakeredis in the image**: in step 9 `requirements.txt` is shared by the application and the tests, so the `pip install` layer is 363 MB;
- **everything ends up in `/app`**: tests, Postman, `CLAUDE.md`, `.claude/`, the `Dockerfile` itself.

## Change 1: `.dockerignore` { #dockerignore }

`COPY . .` copies the **build context**: the whole folder, except what is listed in `.dockerignore`. Docker does not read `.gitignore`.

??? question "Think: `.env` is already in `.gitignore`. Why did it get into the image?"
    Because `.gitignore` is a rule for **git**, not for Docker. `docker build` knows nothing about git: it takes the folder from disk as it is. A file that is not in the repository still lies on disk and gets into the build context.

    That is why Docker has its own list, `.dockerignore`. It often looks like `.gitignore` but does not match it: for example, `tests/` are needed in git but not in the image.

```text title=".dockerignore"
# секрети: .env читає Compose/docker run (--env-file), в образ він не йде ніколи
.env
.env.*
!.env.example

# локальне оточення й кеші — сотні МБ, і вони під іншу ОС
.venv/
venv/
**/__pycache__
**/*.py[cod]
**/.mypy_cache
**/.pytest_cache
.coverage
htmlcov/

# локальні дані: база SQLite, дамп Redis
**/*.db
**/*.sqlite3
**/dump.rdb

# розробка: тести, IDE, git, документація для людей
tests/
.git/
.gitignore
.idea/
.vscode/
.claude/
CLAUDE.md
README.md
postman/
examples/
requirements-dev.txt
pytest.ini
.coveragerc

# самі файли збірки — зміна Dockerfile не повинна інвалідувати шар COPY . .
Dockerfile
.dockerignore
docker-compose*.yml
```

The comments in this file say, group by group: secrets, which never go into the image; the local environment and caches; local data; development files; and the build files themselves.

The way of one file from the folder to the image:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. project folder"]
        direction LR
        F1["news_hub/api.py"] ~~~ F2[".env"] ~~~ F3["news_hub/__pycache__/<br>api.cpython-312.pyc"]
    end
    subgraph S2 ["2. docker build reads .dockerignore"]
        direction LR
        R1["api.py:<br>no match"] ~~~ R2[".env:<br>matches .env"] ~~~ R3["pyc:<br>matches **/__pycache__"]
    end
    subgraph S3 ["3. build context"]
        direction LR
        C1["api.py<br>handed to Docker"] ~~~ C2[".env, pyc<br>not handed over"]
    end
    subgraph S4 ["4. COPY . ."]
        direction LR
        I1["/app/news_hub/api.py<br>in the image"] ~~~ I2["no secret and no cache<br>in any layer"]
    end
    S1 --> S2 --> S3 --> S4

    class F1,F2,F3 step
    class R1,R2,R3 decision
    class C1 success
    class C2 warning
    class I1,I2 success
```

### A pattern is counted from the context root { #root-relative }

As in `.gitignore` with a leading `/`: `__pycache__` removes only `./__pycache__`, while `news_hub/__pycache__` and `news_hub/bot/__pycache__` will travel into the image. For any folder, write `**/__pycache__`. To check it, plant caches into a copy of the project, as after a test run, and build the image with a `.dockerignore` that has `__pycache__` and `*.py[cod]` instead of `**/__pycache__` and `**/*.py[cod]`:

```text
$ docker run --rm news_hub:wrong-ignore find /app -name __pycache__
/app/news_hub/bot/__pycache__
/app/news_hub/__pycache__
$ docker run --rm news_hub:wrong-ignore find /app -name '*.pyc'
/app/news_hub/bot/__pycache__/x.pyc
/app/news_hub/__pycache__/security.cpython-312.pyc
/app/news_hub/__pycache__/api.cpython-312.pyc
/app/news_hub/__pycache__/__init__.cpython-312.pyc
```

With the `.dockerignore` of the step (on the same copy, with the same caches) not a single file is found:

```text
$ docker run --rm news_hub:10 find /app -name '__pycache__' -o -name '*.pyc' | wc -l
0
```

 The test `test_local_files_are_not_in_the_image` checks the same thing, both in the root and in subfolders.

## Change 2: two dependency files { #requirements }

The rule: **only what the application needs to run goes into the image.** So the `requirements.txt` of step 9 is split in two:

```text title="requirements.txt: runtime dependencies only; these go into the image"
pydantic>=2.14
beautifulsoup4>=4.12
…
fastapi>=0.166          # max_body_size (0.164), Depends(scope="lifespan") (0.166); Python 3.11+
uvicorn[standard]>=0.30
…
aiogram>=3.32
bcrypt>=4.0
httpx>=0.28.1
```

```text title="requirements-dev.txt: development and tests"
-r requirements.txt
fastapi[standard]>=0.166
fakeredis>=2.26
httpx2>=2.0
pytest>=8
pytest-asyncio>=0.24
pytest-cov>=5
mypy>=1.10
```

The first file holds only the runtime dependencies, which go into the image; the second one is for development and tests.

```diff title="requirements.txt: step 9 → step 10 (without comments)"
-fastapi[standard]>=0.166
+fastapi>=0.166
 …
 bcrypt>=4.0
-fakeredis>=2.26
 httpx>=0.28.1
-httpx2>=2.0
-pytest>=8
-pytest-asyncio>=0.24
-pytest-cov>=5
-mypy>=1.10
```

`fastapi[standard]` is FastAPI plus the `fastapi dev` command and its helpers (auto-reload, a nice log). You need it while developing; in the container the application is started by `uvicorn` directly (the `CMD` in [chapter 4](health_shutdown.md#stop)), so the plain `fastapi` goes into the image.

The `Dockerfile` installs only `requirements.txt`, and `requirements-dev.txt` is also listed in `.dockerignore`. Locally we now install `pip install -r requirements-dev.txt`: the application together with the tools.

??? question "Think: the tests pass locally with fakeredis. Does this prove that the image without fakeredis works too?"
    No, and that is exactly why the step has separate image tests (`pytest -m docker`, [checkpoint](checkpoint.md#check)). They build a real image and check, among other things, that `import pytest` / `mypy` / `fakeredis` **fails** in it and that the container becomes `healthy`. Ordinary tests check the code, image tests check the packaging.

!!! note "And fakeredis?"
    `REDIS_URL=fakeredis://` works only where fakeredis is installed: in tests and locally. It is not in the image, so a container always needs a real Redis (`REDIS_URL=redis://…`). This is on purpose: production must not quietly run on an in-memory Redis.

## The result { #result }

The same News Hub, built with the `Dockerfile` and `.dockerignore` of step 10:

```text
$ time docker build --no-cache --progress=plain -t news_hub:10 .
#6 transferring context: 712.25kB 0.0s done
…
#8 DONE 32.4s                ← RUN pip install
…
real    0m44.493s

$ docker images news_hub:10
IMAGE         ID             DISK USAGE   CONTENT SIZE
news_hub:10   d358da22c024        460MB         94.7MB

$ docker run --rm news_hub:10 ls -A /app
alembic.ini
data
migrations
news_hub
pyproject.toml
requirements.txt

$ docker run --rm news_hub:10 python -c "import pytest"
ModuleNotFoundError: No module named 'pytest'
```

| What | Old Dockerfile, step 9 | Step 10 |
|---|---|---|
| build context | 259.38 MB | 712.25 kB |
| code layer `COPY . .` | 314 MB | 872 kB (60 files in `/app`) |
| dependency layer | 363 MB | 231 MB |
| image (`DISK USAGE`) | 1.01 GB | 460 MB (of which the base `python:3.12-slim` is 179 MB) |
| build without cache | 1 min 6 s | 44 s |
| `.env` in the image | yes | no |
| pytest, mypy, fakeredis | yes | no |

The sizes are as `docker images` shows them on the machine where the image was built; with another Docker version the numbers will differ a little, the ratio will not.

!!! warning "Removing a secret later does not help"
    `RUN rm .env` in the next line of the Dockerfile removes the file from the last layer, not from the previous one: an image is a stack of layers, and each of them can be extracted (`docker save`, `docker history`). A secret must not get into any layer. The same goes for `ENV API_KEY=…` in a Dockerfile: `docker history` and `docker inspect` will show it to anyone ([Find the bug](checkpoint.md#find-bug)).

??? question "Think: the code in `/app` takes less than a megabyte, the dependencies 231 MB, the base image 179 MB. Which of these changes most often, and what does that mean for the build?"
    The code changes most often, and it is also the smallest. If the code sits in a **separate** layer at the end, then after a code change only this megabyte is rebuilt and sent to the registry, while the 400 MB of dependencies and Python come from the cache. This is the topic of the next chapter, [Docker Layer Caching: Stop Reinstalling pip Packages](layers_cache.md).

## The rule { #rule }

!!! tip "Rule"
    Only what the application needs to run goes into the image. Everything local (`.env`, `.venv`, caches, databases) and everything for development (tests, pytest, mypy, IDE) goes into `.dockerignore` and `requirements-dev.txt`. Patterns in `.dockerignore` are counted from the context root: for any folder use `**/`.

## Summary { #summary }

1. **`COPY . .` copies the build context**: the whole folder, not only the code. Docker does not read `.gitignore`.
2. **`.dockerignore`** filters out secrets, `.venv`, caches, databases and development files before the build: the context is 712 kB instead of 259 MB.
3. **`requirements-dev.txt`**: pytest, mypy, fakeredis only locally and in CI; the dependency layer is 231 MB instead of 363 MB.
4. **Patterns are counted from the root**: `**/__pycache__`, not `__pycache__`.
5. **A secret that got into a layer stays there forever**: you have to keep it out, not delete it.

## Reference { #reference }

| Command | What it shows |
|---|---|
| `docker images <образ>` | the image size (`DISK USAGE`, `CONTENT SIZE`) |
| `docker history <образ>` | the layers and their sizes; `--no-trunc` shows the full instructions |
| `docker run --rm <образ> ls -A /app` | what is inside the image |
| `docker run --rm <образ> pip list` | which libraries are installed |
| `transferring context: …` in the output of `docker build` | how much data went into the build context |

In these commands `<образ>` means `<image>`.

## Check yourself { #check }

1. Why does having `.env` in `.gitignore` not protect the image?
2. What is wrong with having pytest in the image if it "does nothing"?
3. You added the line `*.db` to `.dockerignore`. Will `data/old.db` get into the image?

??? success "Answers"

    1. `docker build` takes files from disk, not from git. `.gitignore` does not exist for it; you need `.dockerignore`.
    2. A bigger image means a longer download and more code in which a vulnerability can be found. And the image stops being "just the application": its behavior depends on what else happens to be installed.
    3. Yes: `*.db` covers only the context root. For any folder write `**/*.db`, as in the `.dockerignore` of the step.

**Next:** [Docker Layer Caching: Stop Reinstalling pip Packages](layers_cache.md): why the order of instructions decides how long a rebuild takes.
