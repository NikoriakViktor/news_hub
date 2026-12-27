---
title: "Docker Layer Caching: Stop Reinstalling pip Packages"
description: "Why Docker reinstalls dependencies on every build and how to fix it: layers, the order of COPY requirements.txt and COPY . ., build times, no-cache."
---

# Docker Layer Caching: Stop Reinstalling pip Packages

**In short.** Docker takes a layer from the cache only if neither it nor the layers below it changed. So first copy `requirements.txt` and run `pip install`, and copy the code after that. Then the libraries are not reinstalled after a code change: in this project a build takes 1.3 seconds instead of 35.

> Step 10 · chapter 2 of 4. Code: [`Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/Dockerfile).
> Theory: [Part X. Docker and CI/CD](../../10_docker_and_ci/README.md).

> **What you will take away from this chapter.** Why rebuilding an image after a change in one file can take a second or half a minute, and how the order of three lines in a `Dockerfile` decides which it will be.

## The task { #task }

We changed one line in one `.py` and rebuild the image. This should take seconds, not as long as `pip install` of all the dependencies (in the measurements of this step `pip install` alone takes 24–32 seconds, and with a slower network, minutes).

## First, without Docker { #plain-python }

You already cache by hand, you just do not call it that. Remember your day with News Hub:

```bash
python -m venv .venv                 # once per project
pip install -r requirements.txt      # once, and again when requirements.txt changes
fastapi dev news_hub/api.py          # after every code change, only this
```

Nobody recreates the `.venv` and installs all the libraries again because they changed a line in `models.py`. You know intuitively: **the libraries depend only on `requirements.txt`**, not on your code.

But it is you who keeps this logic in your head. If a colleague changes `requirements.txt` and forgets to tell you, your `.venv` silently becomes outdated, and you see the error only as a `ModuleNotFoundError`.

??? question "Think: how would you automate the rule “reinstall the libraries only when `requirements.txt` has changed” with an ordinary script?"
    Remember the hash of the file: compute the `sha256` of `requirements.txt`, store it next to the `.venv`, and compare before running. The same hash: skip `pip install`; a different one: install again and write down the new hash.

    Docker does exactly this for **every** instruction of a `Dockerfile`: it computes a "fingerprint" of the instruction and its input files and, if it has already seen it, takes the ready result. There is one difference: it does not know what you meant, only what is written in the `Dockerfile` and in what order.

## The idea: dough, filling and decoration { #idea }

A pastry chef bakes a cake in three layers: the base, the cream, a decoration of berries. The base takes long to bake, the decoration takes a minute. The customer says: "Replace the strawberries with raspberries." The chef changes only the top layer; the base and the cream stay.

And if the strawberries were baked **into** the base? Then replacing the berries means baking everything again.

| Cake | `Dockerfile` |
|---|---|
| the base (long, rarely changes) | `FROM python:3.12-slim` + `pip install` of the dependencies |
| the decoration (fast, changes every day) | `COPY . .`: your code |
| berries baked into the base | `COPY . .` **before** `pip install` |

A layer can be taken ready-made only if neither it nor **any layer below it** has changed.

## How Docker uses the cache { #how }

Docker runs a `Dockerfile` from top to bottom. For each instruction it checks whether the cache has a layer built from **the same input** (the same instruction, the same files for `COPY`) on top of **the same** previous layer. If it has, it takes the ready one (`CACHED`). If not, it runs the instruction, and the cache is no longer used for **all following** instructions.

| Instruction | What its cache depends on |
|---|---|
| `FROM python:3.12-slim` | which exact image is stored locally under this tag |
| `ENV …`, `WORKDIR /app`, `USER app` | the text of the instruction |
| `COPY requirements.txt .` | the contents of `requirements.txt` |
| `RUN pip install …` | the text of the command and the previous layer; **not** what is on PyPI now |
| `COPY . .` | the contents of all files in the context, that is, everything `.dockerignore` did not filter out |

Hence the order: from what changes rarely (the base image, dependencies) to what changes every day (the code).

## The change: dependencies before the code { #change }

```dockerfile title="Dockerfile (fragment)"
WORKDIR /app

# 1. Dependencies: a separate layer, rebuilt only when requirements.txt changes.
#    Runtime dependencies only; pytest, mypy, fakeredis are in requirements-dev.txt and do not go into the image.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2. A user without root …
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir /data && chown app /data

# 3. The code goes last: it changes most often. Its owner is root, so app cannot rewrite the code.
#    What is NOT copied (.env, .venv, tests, …) is listed in .dockerignore.
COPY . .
```

`--no-cache-dir` stops pip from keeping the downloaded packages in its own cache inside the layer: the image does not need them any more, and they take up space.

The starter `Dockerfile` already had this order, and we keep it. What is new in step 10 is `.dockerignore`: the `**/__pycache__`, `.pytest_cache`, `.mypy_cache` caches change after every test run, and without `.dockerignore` they would invalidate the `COPY . .` layer even when the code did not change. And `Dockerfile`, `.dockerignore`, `docker-compose*.yml` are in `.dockerignore` so that editing the `Dockerfile` itself does not touch the code layer.

## The result: a rebuild after a change in one file { #result }

We changed one `.py` (added a comment to `news_hub/models.py`) and rebuilt:

```text
$ echo "# x" >> news_hub/models.py
$ time docker build --progress=plain -t news_hub:10 .
#6 [4/6] RUN pip install --no-cache-dir -r requirements.txt
#6 CACHED
#7 [2/6] WORKDIR /app
#7 CACHED
#8 [3/6] COPY requirements.txt .
#8 CACHED
#9 [5/6] RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app     && mkdir /data && chown app /data
#9 CACHED
#10 [6/6] COPY . .
#10 DONE 0.1s
real    0m1.278s
```

BuildKit does not print the steps in order (`[4/6]` comes before `[2/6]`): when a layer is taken from the cache, there is no need to wait for the previous one. Only one thing matters: everything before `COPY . .` is `CACHED`.

??? question "Think: `RUN pip install` is `CACHED`, although Docker did not check whether a new version of FastAPI has appeared on PyPI. Is this a mistake or is it meant to be so?"
    It is meant to be so. The cache of `RUN` depends only on the **text of the command** and the previous layer, not on what is on the network now. Otherwise Docker would have to go to PyPI every time, and caching would lose its point.

    The price is that the image may not contain the newest versions, even though `requirements.txt` says `>=`. How to get fresh ones is described below, in [When the dependency cache must be dropped](#when-rebuild).

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph A1 ["right order: step 1"]
        direction LR
        A1a["FROM python:3.12-slim"] --> A1b["the same image"] --> A1c["CACHED"]
    end
    subgraph A2 ["step 2"]
        direction LR
        A2a["COPY requirements.txt"] --> A2b["the file did not change"] --> A2c["CACHED"]
    end
    subgraph A3 ["step 3"]
        direction LR
        A3a["RUN pip install"] --> A3b["previous layer from cache,<br>the same instruction"] --> A3c["CACHED"]
    end
    subgraph A4 ["step 4"]
        direction LR
        A4a["RUN useradd"] --> A4b["previous layer from cache"] --> A4c["CACHED"]
    end
    subgraph A5 ["step 5"]
        direction LR
        A5a["COPY . ."] --> A5b["one .py changed"] --> A5c["run: 0.1 s"]
    end
    R1["rebuild: 1.3 s"]
    A1 --> A2 --> A3 --> A4 --> A5 --> R1

    class A1a,A2a,A3a,A4a,A5a step
    class A1b,A2b,A3b,A4b,A5b decision
    class A1c,A2c,A3c,A4c success
    class A5c warning
    class R1 success
```

## And the other way round { #wrong-order }

The same project, but `COPY . .` **before** `pip install`:

```dockerfile title="Dockerfile with the wrong order"
FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir -r requirements.txt
CMD ["uvicorn", "news_hub.api:app", "--host", "0.0.0.0", "--port", "8000"]
```

```text
$ echo "# y" >> news_hub/models.py
$ time docker build --progress=plain -t news_hub:wrong .
#6 [2/4] WORKDIR /app
#6 CACHED
#7 [3/4] COPY . .
#7 DONE 0.4s
#8 [4/4] RUN pip install --no-cache-dir -r requirements.txt
#8 DONE 24.3s
real    0m34.767s
```

Another measurement with the same order (the Dockerfile from [Find the bug](checkpoint.md#find-bug)) gave 34.1 s. On a slower network the same steps took us more than two minutes: `pip install` downloads all the packages again every time. With the right order no network is needed at all.

??? question "Think: in the wrong order `COPY . .` also ran fast, 0.4 s. Why did the rebuild take 35 seconds?"
    Because after `COPY . .` the layer is new, and `RUN pip install` stands **on top** of it. The cache of `pip install` is tied to the previous layer: the previous one changed, so the cached result no longer fits, although `requirements.txt` is the same. What is slow is not the change itself but everything that lies above it.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph B1 ["wrong order: step 1"]
        direction LR
        B1a["FROM python:3.12-slim"] --> B1b["CACHED"]
    end
    subgraph B2 ["step 2"]
        direction LR
        B2a["COPY . ."] --> B2b["one .py changed"] --> B2c["run"]
    end
    subgraph B3 ["step 3"]
        direction LR
        B3a["RUN pip install"] --> B3b["previous layer is new,<br>the cache no longer applies"] --> B3c["download and install<br>all dependencies again"]
    end
    R2["rebuild: 35 s"]
    B1 --> B2 --> B3 --> R2

    class B1a,B2a,B3a step
    class B2b,B3b decision
    class B1b success
    class B2c warning
    class B3c,R2 error
```

| Order | Rebuild after a change in one `.py` |
|---|---|
| `COPY requirements.txt` → `pip install` → `COPY . .` (step 10) | 1.3 s |
| `COPY . .` → `pip install` | 34.8 s (and 34.1 s in another measurement; minutes on a slow network) |

## When the dependency cache **must** be dropped { #when-rebuild }

- **`requirements.txt` changed.** `COPY requirements.txt .` gets new contents → `pip install` and everything after it run again. This is how it should be.
- **You need fresh versions without changing `requirements.txt`.** The cache does not know that a new version appeared on PyPI: `fastapi>=0.166` in the cache stays the one installed the first time. Rebuild without the cache with `docker build --no-cache …`, or refresh the base image with `docker build --pull …`.
- **A new base image.** `docker pull python:3.12-slim` brought security updates → the `FROM` layer changed → everything is rebuilt.

"This version and above" in `requirements.txt` (`>=`) means that two images built on different days **without the cache** may have different library versions. That "this version and above" really works with the lowest allowed versions too is checked by CI in [step 12](../12_ci_cd/index.md).

??? question "Think: you added a new library to `requirements.txt` and rebuilt the image. Which layers will be rebuilt?"
    `FROM`, `ENV`, `WORKDIR` come from the cache. `COPY requirements.txt .` runs again (the contents changed), and therefore so does **everything above**: `pip install`, `useradd`, `COPY . .`. This is right: a new library means new dependencies. Changing dependencies is a rare event, and paying half a minute for it is fine.

## The rule { #rule }

!!! tip "Rule"
    Instructions in a `Dockerfile` go from those that change rarely to those that change every day: base image → dependencies (`COPY requirements.txt` + `pip install`) → code (`COPY . .`). A code change must not touch the dependency layer, and `.dockerignore` keeps caches and the `Dockerfile` itself from invalidating the code layer.

## Summary { #summary }

1. **Every instruction is a layer.** Docker takes a layer from the cache if neither the instruction with its files nor any layer below has changed.
2. **One change invalidates everything above.** So the order goes from rare to frequent.
3. **Dependencies separate from the code**: `COPY requirements.txt .` → `pip install` → `COPY . .`. A rebuild after a code change takes 1.3 s instead of 35 s.
4. **`.dockerignore` protects the cache**: Python caches and the `Dockerfile` itself do not change the code layer.
5. **The cache knows nothing about PyPI.** For fresh versions use `--no-cache` or `--pull`.

## Reference { #reference }

| Command | What it does |
|---|---|
| `docker build -t <образ> .` | builds with the cache |
| `docker build --progress=plain …` | shows every step and `CACHED` / `DONE` |
| `docker build --no-cache …` | builds everything again |
| `docker build --pull …` | first updates the base image |
| `docker history <образ>` | the layers of the image and their sizes |

In these commands `<образ>` means `<image>`.

## Check yourself { #check }

1. Two lines in the `Dockerfile` swapped places: `RUN useradd …` now stands before `RUN pip install`. Will the rebuild time after a `.py` change be different?
2. Why is `requirements-dev.txt` listed in `.dockerignore`, although the `Dockerfile` does not copy it separately?
3. A colleague says: "I set `fastapi>=0.166`, and the image has an old version, although a newer one is already out." What do you answer?

??? success "Answers"

    1. No: both `RUN` instructions stand before `COPY . .` and depend only on the text of the commands. A `.py` change touches only `COPY . .`. (The first build after the swap will, of course, run everything again: the order of layers changed.)
    2. Because of `COPY . .`: without an entry in `.dockerignore` it would get into the code layer, and any change in it would invalidate that layer, while the file would sit in the image for no reason.
    3. The `pip install` layer was taken from the cache: the cache depends on the text of the command, not on PyPI. Rebuild with `docker build --no-cache` (or after changing `requirements.txt`).

**Next:** [Docker Non-Root User for Python: Volumes and env-file](user_data_env.md): under which name the container runs and where the database lives.

**Official documentation:** [Docker: Build cache](https://docs.docker.com/build/cache/): the order of instructions; [FastAPI in Containers](https://fastapi.tiangolo.com/deployment/docker/): the image and the start command.
