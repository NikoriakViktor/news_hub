---
title: "FastAPI Cloud: How to Deploy an App with fastapi deploy"
description: "How to deploy FastAPI to the internet: fastapi login and fastapi deploy, the .fastapicloudignore file, what to check before going public and why data vanishes."
---

# FastAPI Cloud: How to Deploy an App with fastapi deploy { #cloud }

**In short.** To put an application into FastAPI Cloud, sign in with `fastapi login` and run `fastapi deploy` in the project folder. Before that, check which files will go to the server. A SQLite file next to the application disappears there together with the copy of the server, so real data needs a separate database.

> Route ["Zero to Hero: Notes"](index.md) · chapter 22 of 24 · [← 21. TypeScript Client from OpenAPI](21_client.md) · [23. Django or FastAPI →](django_or_fastapi.md)
> Code: [`examples/dto_api`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/dto_api); the main files: [`.fastapicloudignore`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/dto_api/.fastapicloudignore), [`pyproject.toml`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/dto_api/pyproject.toml), [`simple_page.html`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/dto_api/simple_page.html).
> Theory: [the server in production](../10_docker_and_ci/production_server.md), [FastAPI CORS Error: What It Means and How to Fix It](../06_middleware_cache_jobs/cors.md).

> **What you will take away from this chapter.** You will go the whole way from a folder on a laptop to an address on the internet: two commands, `fastapi login` and `fastapi deploy`. Before the first of them you will find a bug with which one visitor breaks the list for everyone, and you will look at exactly which files are going to be sent. At the end you will know why added notes disappear and what must not be put on the internet yet.

## Where we are { #where }

The page and the API speak the same language ([chapter 21](21_client.md)). But the address at which Olena opens them lives only at home: `http://192.168…` works while the phone and the laptop are on the same network and the laptop is switched on.

## Story: "Send me a link" { #story }

Taras writes on Saturday morning:

"I'm showing your notes to some friends, they're learning JavaScript too. They want to write their own page for them. Send me a link."

Dmytro copies the address from the browser: `http://127.0.0.1:8000`. A minute later the answer comes:

"It doesn't open for them. Or for me, by the way."

??? question "Think: why does this address open for Dmytro and for nobody else?"
    `127.0.0.1` means "this very computer". Everyone has their own. Taras's friends knocked not on Dmytro's door but on their own, and nobody answered there.

## What exactly to put online { #what }

The first thought is the application from chapter 21, since it already has everything. Dmytro opens migration `0003` and stops: it creates `olena` and `taras` with the password `Sup3r-secret!`. The password is in a public repository. On a laptop this is convenient, but on the internet it is a key under the doormat, with a note on the door saying so.

| What the chapter 21 application has | At home | On the internet |
|---|---|---|
| the password `Sup3r-secret!` in a migration | a quick start | anyone who has opened the repository gets in |
| `SECRET_KEY` has a default value in the code | works without settings | anyone can sign themselves a token for Olena |
| notes in `notes.db` | a file next to the code | the file can disappear together with the copy of the application |

So Dmytro puts online not his mum's notes but a **sandbox**: the small `dto_api` application from [chapter 11+](11b_whole_project.md). It has no login and nobody's data. It creates notebooks and five notes by itself at startup. There is nothing to break there.

At least, so it seemed.

## First we break it ourselves { #break }

At home one person used the server. Now strangers will come, and Dmytro tries something he has never done: a note in a notebook that does not exist.

```text
POST /api/notes  {"title": "Нічия", "notebook_id": 99}
→ 201
{"title":"Нічия","done":false,"priority":1,"notebook_id":99,"id":6,"created_at":"2026-12-25T13:41:22"}

GET /api/notes
→ 500
Internal Server Error
```

(`Нічия` is the note's title, "Nobody's".)

??? question "Think: the `POST` succeeded, and the `GET` failed. Who is to blame?"
    The `POST`. It saved a note whose notebook does not exist. `GET /api/notes` returns every note **together with its notebook**: in `NoteRelDTO` this is a required field. The new note has no notebook, the response does not pass the check, and the whole list fails.

    At home this is "oh, I'll restart it". On a shared server one request breaks the list for everyone.

The `notebook_id` column is declared as a foreign key. So why did the database not object? Because SQLite checks foreign keys only if you ask it to, and you have to ask on every new connection:

```python
def _foreign_keys(dbapi_connection, connection_record):
    dbapi_connection.execute("PRAGMA foreign_keys=ON")


event.listen(engine, "connect", _foreign_keys)
```

Now the database itself refuses, and the code translates its refusal into human language:

```python
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        return None
```

```python
    note = queries.add_note(session, data)
    if note is None:
        raise HTTPException(status_code=404, detail=f"Записника {data.notebook_id} немає")
    return note
```

The same request after the fix:

```text
{"detail":"Записника 99 немає"} → 404
```

(The message says "There is no notebook 99".)

While he is at it, Dmytro puts limits on the input data: `title` from 1 to 200 characters, `priority` from 1 to 3. Tests guard both rules.

!!! tip "Rule"
    Before you give an address to others, send to it the worst thing you can think of. Otherwise someone else will.

## What will be sent { #files }

The cloud takes a folder. In the folder there are the code, the tests, and `dto.db` with everything Dmytro has written into it. The `.fastapicloudignore` file says what to leave at home. It is written the same way as `.gitignore`:

```text
*.db

tests/
pytest.ini
requirements.txt
README.md
simple_page.html
```

Nine files will go: `pyproject.toml` and eight from the `dto_app` folder. How to see this list before sending is in [Files fastapi deploy Takes](../tutorials/15_cloud/upload.md#look).

And is `requirements.txt` not needed? No: the cloud reads the libraries and the application's address from `pyproject.toml`.

```toml
[project]
name = "dto-api"
version = "0.1.0"
requires-python = ">=3.10"
dependencies = ["fastapi[standard]>=0.115", "sqlalchemy>=2.0"]

[tool.fastapi]
entrypoint = "dto_app.main:app"
```

The check is simple: if `fastapi dev` starts without any argument, the `entrypoint` is correct.

## Two commands { #deploy }

From the `examples/dto_api` folder, with the environment activated:

```bash
fastapi login
```

A browser opens: log in or sign up at [FastAPI Cloud](https://fastapicloud.com/). It is hosting from the FastAPI team. The Hobby plan is free and does not ask for a bank card: up to three applications ([terms](https://fastapicloud.com/pricing), as of December 2026).

```bash
fastapi deploy
```

The first time, the command asks a few questions:

| Question | What to answer |
|---|---|
| Select the team you want to deploy to | your team; usually there is one |
| Do you want to create a new app? | `Yes` |
| What's your app name? | a name; in the documentation it becomes part of the address |
| Directory where your app's pyproject.toml file lives | nothing, just Enter: you are already in this folder |
| Does everything look right? | `Yes, start the deployment!` |

Then it uploads the files, installs the libraries and prints the address. In the documentation it looks like `https://myapp.fastapicloud.dev`. Everything works behind it: the page `/`, the documentation `/docs` and the API itself.

A `.fastapicloud/` folder appears in your folder: the link between this folder and your application. It does not go into git. After changing the code, run `fastapi deploy` again, and there will be no more questions.

!!! warning "There was no actual deployment for this page"
    It needs an account. The questions are taken from the command's code (`fastapi-cloud-cli` 0.29.3), and the rest about the cloud from its documentation. Everything else was really run: a Docker image was built from those nine files, and only from them, and in it `/`, `/docs` and the API answered.

## Your own page for someone else's server { #page }

Taras's friends wanted to write, not to look. For them Dmytro puts `simple_page.html` next to the code: about 60 lines without libraries. It is opened straight from disk, and one line sets the server:

```javascript
const API = "http://127.0.0.1:8000";
```

Replace the address with yours from the cloud, and the page from your disk talks to a server on the internet.

??? question "Think: the page is from disk, the server is somewhere else. Why does the browser not block the request, as in chapter 20?"
    `dto_api` has `CORSMiddleware` enabled with `allow_origins=["*"]`: a page from any place may read the responses. For a sandbox without login and without other people's data this is a deliberate choice. For mum's notes you list specific addresses.

One more small thing that matters right now. Strangers write the note titles, so the page inserts them through `textContent`, not `innerHTML`. Someone will name a note `<img src=x onerror=…>`, and it will stay text and will not run.

## Where did the note go? { #sleep }

In the evening Taras writes: "I added 'Полити квіти' ('Water the flowers'), and now it's not there."

Without visitors an application in FastAPI Cloud falls asleep. The next request brings up a **new copy**, and you cannot count on the previous copy's files. Dmytro reproduces this in Docker: he adds a note, removes the container and starts a new one from the same image.

```text
нотаток до:     6
нотаток після:  5
```

(The two lines say: notes before 6, notes after 5.) Five are the ones `seed.py` creates every time.

```mermaid
flowchart LR
    a["copy 1<br>5 notes"] --> b["POST<br>now 6"]
    b --> c["no requests,<br>the copy is gone"]
    c --> d["new request,<br>copy 2"]
    d --> e["seed.py:<br>5 again"]
    class a,b,d step;
    class c warning;
    class e success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

For a sandbox this is even handy: other people's jokes clean themselves up. For the same reason there are two more things worth knowing.

- **The first request after a break is slow.** In Docker limited to 0.1 of a processor and 500 MB, as on the Hobby plan, 26 seconds passed from start to the first answer (one run). In the cloud it will be different: measure it yourself.
- **Set a maximum of one copy.** Two copies have two different SQLite files, and a note will appear and disappear in turns. In the dashboard: the application → **Compute** → **Autoscaling** → maximum `1` → **Update**.

## What this does not solve { #limits }

- **The data is not kept.** Real notes need a database hosted separately: [asyncpg sslmode Error: Cloud PostgreSQL URL, Migrations](../tutorials/15_cloud/database.md).
- **There is no login.** Anyone who knows the address can add notes. Do not keep real data here.
- **There is no request limit.** The one from [chapter 14](14_rate_limit.md) counts in Redis, and the sandbox has none.

To put mum's notes online, you have to remove the password from the migration, set your own `SECRET_KEY` through `fastapi cloud env set`, and connect PostgreSQL and Redis. This path is walked for the big project in [step 15 of the news aggregator](../tutorials/15_cloud/index.md).

## What to try { #try }

1. Deploy `dto_api` and open `/docs` from a phone that is not on your home network.
2. Put your address into `simple_page.html` and add the statistics from `GET /api/stats` to the page.
3. Send `notebook_id: 99` from the page and show the person a clear text instead of JSON.
4. Wait until the application falls asleep and measure the first request: `curl -o /dev/null -w "%{time_total}\n" <address>/api/stats`.

## Check yourself { #questions }

??? question "Why have `.fastapicloudignore` if `dto.db` is already in `.gitignore`?"
    `.gitignore` is written for git: it can change for reasons that have nothing to do with the cloud, and without a repository its rules do not work at all. A separate file says exactly what is needed: this stays at home.

??? question "Why do we answer `404` for a notebook that does not exist, instead of letting it be saved?"
    Because the saved row breaks things for others: the list requires a notebook for every note. The person who made the mistake should see it, and at once.

??? question "Why can't you deploy the application from chapter 21 with the same two commands?"
    You can, and that is exactly the danger. It would start with a password that is in public code and with a signing key that everyone knows.

## What's next { #next }

**Growth point.** Taras's friends are writing their pages, and Dmytro's laptop is switched off. The notes have gone the way from `GET /` to an address on the internet. It is time to answer the question Taras has been asking for a long time: "So which is better, Django or FastAPI?" See [chapter 23](django_or_fastapi.md).

**Official documentation:** [FastAPI Cloud](https://fastapi.tiangolo.com/deployment/fastapicloud/) — deploying from FastAPI; [Migrate an Existing Project](https://fastapicloud.com/docs/getting-started/existing-project/) — what to check before the first `fastapi deploy`; [Autoscaling](https://fastapicloud.com/docs/advanced-features/autoscaling/) — sleep and the number of copies; [SQLite: Foreign Key Support](https://www.sqlite.org/foreignkeys.html) — why foreign keys have to be switched on.
