---
title: "What to Know Before Learning FastAPI: a 14-Question Check"
description: "What to know before learning FastAPI: 14 questions with answers on Python, the terminal and venv, git, HTTP with JSON and SQL, and where to catch up."
---

# What to Know Before Learning FastAPI: a 14-Question Check

**In short.** Before FastAPI you need a confident grasp of the Python basics: functions, dictionaries, classes and exceptions. You will also need a terminal with `venv` and `pip`, git, a basic idea of HTTP with JSON, and SQL from step 3 on. If one or two topics are weak, catch up on those and start.

> Step 0 · section 2 of 2. No code: 14 questions with answers on five topics.

> **What you will take away from this section.** You will honestly check the five basics the book relies on: Python, the terminal with venv and pip, git, HTTP with JSON, and SQL. For each topic you will learn why News Hub needs it, and get a link where to brush it up if you could not answer.
>
> **How to read.** Answer on your own first, aloud or on paper. Only then open the answer.

## Story: stuck in an unexpected place { #story }

Taras decided to help Dmytro with the filter. He writes mobile apps and knows Python only on the surface. He read step 0 in one evening and confidently moved on. In step 3 a database and sessions appeared. Taras opened the code and got stuck on the very first line: `async with SessionFactory() as session:`.

For an hour he read about databases, about SQLAlchemy, about sessions. Nothing helped. And the problem was not in the database at all. Taras had simply never figured out what `with` does.

??? question "Think: why was Taras looking for the answer in the wrong place? And what could have saved him that hour?"
    When a basic is missing, it seems that the new topic is the hard one. Taras thought he did not understand databases, but in fact he did not understand a Python construct that he had seen before.

    A short check **before** the start would have saved the hour: "do I know `with`, classes, exceptions, venv, git?". Then the gap is visible right away and gets closed in one evening, instead of opening up in step 3 under a pile of new things. This page is exactly such a check.

## Idea: checking your gear before a hike { #idea }

Before a mountain hike an experienced hiker lays out the gear and checks it against a list: flashlight, first aid kit, raincoat, map. Not because they cannot walk. But because a forgotten first aid kit costs far more at the summit than a minute of checking down below.

??? question "Think: what does the hiker do on seeing that the raincoat is missing? Cancel the hike?"
    No. They add the raincoat and go. It is the same here: failing one topic is no reason to put the book aside. It is a hint about **what exactly** to add. Every topic below has a "Brush up" link.

## Why { #why }

The book does not teach Python, the terminal and git from scratch: from step 1 on, the code is real. If some basic is missing, in step 3 or 5 you will get lost not in FastAPI but in an unfamiliar `with` or `git diff`. Check yourself: answer on your own first, then open the answer.

How to count: for each topic, did you answer **without a hint**.

| Result | What to do |
|---|---|
| everything or almost everything | go to [step 1](../01_fastapi_basics/index.md) |
| failed one or two topics | brush up exactly those with the links at the end of the topic: that is a few evenings, not a new study program |
| failed Python | Python first: without it the rest of the book makes no sense |

Why is Python separate? Because the other topics are tools around the code. And Python is the language in which **every** line of News Hub is written. Without it even clear explanations turn into unclear code.

## 1. Python { #python }

In News Hub you will constantly read classes, exceptions, list comprehensions, imports and `with`. Here are four checks.

**1.1.** What will the code print?

```python
class Account:
    def __init__(self, balance):
        self.balance = balance

    def withdraw(self, amount):
        if amount > self.balance:
            raise ValueError("недостатньо коштів")
        self.balance -= amount


account = Account(100)
try:
    account.withdraw(150)
except ValueError as error:
    print("помилка:", error)
print(account.balance)
```

??? success "Answer"

    ```text
    помилка: недостатньо коштів
    100
    ```

    `raise` interrupts the method before `self.balance -= amount`, so the balance did not change. The message means "error: insufficient funds". This checks classes, `self`, exceptions and `try/except`: in News Hub they are on every page.

**1.2.** What will the code print?

```python
news = [{"title": "A", "lang": "uk"}, {"title": "B", "lang": "en"}, {"title": "C", "lang": "uk"}]
print([item["title"] for item in news if item["lang"] == "uk"])
```

??? success "Answer"

    `['A', 'C']`: a list comprehension with a condition over a list of dictionaries. Exactly this kind of data (a list of news dictionaries) is what the parser returns in step 1.

**1.3.** The project has the file `news_hub/models.py` with the class `NewsItem`. How do you import it in `news_hub/api.py`? What must be in the `news_hub` folder for the import `from news_hub.models import NewsItem` to work from the project root?

??? success "Answer"

    `from news_hub.models import NewsItem` (or relative: `from .models import NewsItem`). `news_hub` is a package: a folder with `__init__.py`, and you run from the folder that holds `news_hub/` (then Python sees it).

**1.4.** What does `with open("data.json", encoding="utf-8") as file:` do, and how is it better than `file = open(...)`?

??? success "Answer"

    It opens the file and is **guaranteed to close** it after the block, even if an exception happened inside. In the book `with` is also used for database sessions, HTTP clients and temporary folders in tests.

Question 1.4 is exactly where Taras from the story got stuck: `async with SessionFactory() as session:` is the same `with`, only for a database session. The session is guaranteed to close, even if the request fails with an exception.

**Brush up:** [The Python Tutorial](https://docs.python.org/uk/3/tutorial/) (official, in Ukrainian): chapters 4–9: control flow, data structures, modules, input and output, errors and exceptions, classes.

## 2. Terminal, venv and pip { #terminal }

Every step of the book is a separate project with its own dependencies. So you will create an environment, turn it on and run commands in it dozens of times.

**2.1.** You are in the folder `steps/01_fastapi_basics`. How do you create a virtual environment, turn it on and install the dependencies from `requirements.txt`?

??? success "Answer"

    ```bash
    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    ```

    Each step is a separate environment, because different steps have different dependencies ([Installation and venv](../../00_getting_started/local_setup.md#venv)).

**2.2.** What does `export DATABASE_URL=sqlite:///news.db` (Windows: `set DATABASE_URL=...`) do, and will a program started in **another** terminal window see this value?

??? success "Answer"

    It creates an environment variable for this terminal window and all programs started from it. In another window, no. This is how News Hub gets the database address, keys and passwords: not through the code.

**2.3.** The server is running (`fastapi dev`), the terminal "hangs". How do you stop it, and how do you run `curl` without stopping it?

??? success "Answer"

    `Ctrl+C` stops it. For `curl`, use a second terminal window (tab): the server occupies the first one while it works.

**Brush up:** the [Install FastAPI in a Virtual Environment and Run a Project](../../00_getting_started/local_setup.md) section of this book; about venv, [The Python Tutorial, chapter 12](https://docs.python.org/uk/3/tutorial/venv.html).

## 3. Git { #git }

In the book every step lies in a separate folder. To see what exactly a step added, you will compare folders with git commands.

**3.1.** How do `git status`, `git diff` and `git log --oneline` differ?

??? success "Answer"

    `status`: which files are changed and what is staged for the commit; `diff`: the changes themselves, line by line; `log --oneline`: the history of commits, one line per commit.

**3.2.** In the book every step is a separate folder. What will the command below show?

```bash
git diff --no-index --stat steps/01_fastapi_basics steps/02_typing_pydantic
```

??? success "Answer"

    Which files differ between the two **folders** and by how many lines (`--stat`). `--no-index` lets you compare any two folders, not only versions in the git history. This way you can see in every step what exactly was added ([How to Read the Code of Steps](../../00_getting_started/how_to_use.md#compare)).

**Brush up:** [Pro Git](https://git-scm.com/book/uk/v2) (in Ukrainian): chapters 1–3.

## 4. HTTP and JSON { #http }

This is the foundation of everything FastAPI does. If you went through the [first API](first_app.md), these questions should be easy.

**4.1.** Which HTTP method for each action: get a list of news; add a news item; delete news item number 5?

??? success "Answer"

    `GET /news`; `POST /news` (the news item in the request body); `DELETE /news/5`.

**4.2.** A client got `404`, `422` and `500`. Who has to fix something in each case?

??? success "Answer"

    `404`: the client (there is no such address or record); `422`: the client (the data did not pass the check); `500`: the server (an error in its code). If you went through [Step 0](first_app.md#error-422), you have already seen this live.

**4.3.** Is this correct JSON: `{'id': 7}`? What does `json.loads('{"id": 7, "tags": ["uk", "sport"]}')["tags"][1]` return?

??? success "Answer"

    No: in JSON, keys and strings go only in **double** quotes. `json.loads("{'id': 7}")` gives `JSONDecodeError: Expecting property name enclosed in double quotes`. The second expression returns `'sport'`: the JSON object became a Python dictionary, the list became a list.

    The full message from a run:

    ```text
    JSONDecodeError: Expecting property name enclosed in double quotes: line 1 column 2 (char 1)
    sport
    ```

**Brush up:** [Part I. HTTP and REST API Design](../../01_http_and_rest/README.md) of this book; [MDN: an overview of HTTP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Overview) (in English).

## 5. SQL (needed from step 3) { #sql }

From step 3 the news lives in a database. The SQLAlchemy library will write most of the SQL for you, but you will have to read it and understand database errors yourself.

**5.1.** The table `news` has the columns `id`, `url`, `lang`. Write a query: the `id` and `url` of all news in Ukrainian.

??? success "Answer"

    ```sql
    SELECT id, url FROM news WHERE lang = 'uk';
    ```

**5.2.** The column `url` is declared `UNIQUE`. What happens if you insert a news item with the same `url` a second time?

??? success "Answer"

    The database refuses: `IntegrityError: UNIQUE constraint failed: news.url` (that is how it looks in SQLite). In step 3 News Hub catches exactly this error and answers the client `409 Conflict`: "this news item already exists".

**Brush up:** [SQLBolt](https://sqlbolt.com/) (in English, interactive): exercises 1–6 and 13.

## Traps { #mistakes }

Three cases where people most often stumble precisely because of gaps in the basics.

### Case 1: "but the library is installed" { #case-venv }

Yesterday you installed the dependencies. Today you opened a new terminal and ran the script:

```text
ModuleNotFoundError: No module named 'fastapi'
```

??? question "Think: the library really is installed. Why does Python not see it?"
    It is installed into a virtual environment, and in the new terminal that is not turned on. Python outside the environment sees only its own libraries.

    **Rule:** a new terminal means `source .venv/bin/activate` first. Topic 2.

### Case 2: a variable that "is not there" { #case-env }

You did `export DATABASE_URL=...` in one terminal and started the server in a second one. The server works with another database, and the news "cannot be seen".

??? question "Think: which of the questions above explains this situation?"
    Question 2.2: an environment variable lives only in the terminal window where it was set, and in the programs started from it. The second terminal does not see it.

    **Rule:** set variables in the terminal from which you start the program.

### Case 3: a `with` that "does nothing" { #case-with }

A beginner sees `async with SessionFactory() as session:` and rewrites it "more simply": `session = SessionFactory()`. The code works.

??? question "Think: what did they lose?"
    The guarantee of closing. With `with` the session is closed even if an exception happened inside. Without `with` the session has to be closed by hand, and at the very first exception the closing will not happen. The database connection stays busy until the garbage collector removes it. What this looks like live (SQLAlchemy's warning about a connection nobody returned) is shown in the "Find the error" exercise of the [step 4 checkpoint](../04_middleware_redis/checkpoint.md#find-bug).

    **Rule:** resources that have to be closed (files, sessions, clients) go through `with`. Topic 1, question 1.4.

## Not necessary now { #later }

You may not know these yet: the book will explain them when the time comes.

- `async` / `await`: [Part IV](../../04_async/README.md) and step 1;
- Docker: from step 10;
- Django: if you know it, the comparison pages will help, but FastAPI is learned from scratch.

## Summary { #summary }

1. The book relies on five basics: Python, the terminal with venv and pip, git, HTTP with JSON, and SQL.
2. A gap in a basic disguises itself as a "hard new topic". Checking the basics before the start is cheaper than hunting for the cause in step 3.
3. Failing one or two topics is no reason to put the book aside: brush up exactly those.
4. Without Python the rest of the book makes no sense, so it is closed first.

## Check yourself { #questions }

1. How many topics are on this page, and which one has to be closed first if you failed several?
2. Why does `export` in one terminal window not help a server started in another?
3. Why will you see `409 Conflict` in step 3, and not `500`, if you add a news item with the same `url` a second time?

??? success "Answers"

    1. Five: Python, the terminal, git, HTTP and JSON, SQL. Python first: it is the language of every line of News Hub.
    2. An environment variable is visible only in the window where it was set, and in the programs started from it.
    3. The database rejects the duplicate with `IntegrityError`, and News Hub catches exactly that and answers `409`, "this news item already exists". It is an error in the request, not a broken server.

## What is next { #next }

The basics are checked. Next comes the real code of News Hub. The first thing an aggregator must be able to do is serve news over HTTP: the same thing you have just done, only for news.

[Step 1. The First API with FastAPI](../01_fastapi_basics/index.md).
