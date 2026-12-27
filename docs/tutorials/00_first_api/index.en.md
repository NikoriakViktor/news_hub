---
title: "What Is an API in Simple Words: Client, Server and JSON"
description: "An API in simple words: what a client and a server are, what a request and a response consist of, why JSON, what FastAPI does and what we will build."
---

# What Is an API in Simple Words: Client, Server and JSON

**In short.** An API is an agreement by which one program asks another for data. The client sends a request: a method, an address and parameters. The server answers with a code and data, most often in JSON. FastAPI turns ordinary Python functions into such a server.

> **Code of the step:** [`examples/first_api`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/first_api): one file of 13 lines.
>
> **Prerequisites:** none. If you already know FastAPI, go to the [knowledge check](readiness.md) and then straight to [step 1](../01_fastapi_basics/index.md).

> **What you will take away from this step.** You will understand three words that appear on every page of the book: **client**, **server**, **API**. You will learn what a request and a response consist of, what the codes `200`, `404`, `422`, `500` mean, and why programs exchange JSON and not HTML. You will also see a map of all 15 steps: what News Hub will be able to do after each one.
>
> **How to read.** Every section has "Think" questions. Answer on your own first, even by guessing, and only then open the hint.

## Story: a bot that broke overnight { #story }

Taras wrote a Telegram bot. Every morning the bot sends his friends five fresh news items. The bot gets the news in a simple way: it downloads the front page of a news site, that is, the same HTML the browser sees. Then it looks for headlines in it by the names of HTML classes.

For a week everything works. Then one morning the bot is silent. The log shows an empty list of news. The site works, the news is there. It is just that overnight the designers changed the look of the page, and the classes in the HTML got new names.

??? question "Think: who is to blame here, Taras or the site's designers? And what should be different so that the bot does not break because of a new design?"
    Nobody is to blame. The designers had every right to change the page: HTML is made **for people**, and people find the new look perfectly fine. Taras, on the other hand, was reading data that **nobody had promised him**.

    The bot needs a separate door for programs. The site should say: "at this address I give out news in a simple machine format, and this format will not change together with the design". Such an agreement between programs is an **API**. The rest of the page explains how it works.

Taras complains about this to Dmytro. Dmytro has just learned to write APIs on notes, and back in late 2021 he was already thinking about a bot of his own that would collect news from several sites in one place. Then it was a handy toy.

Then came 24 February 2022. The news became endless: dozens of channels, the same alarming headline for the third time from different sources, a feed you refresh again and again at night. Dmytro scrolls for hours and knows no more for it. What he needs is not more news but a **filter**: less, no duplicates, from known sources, and only when he decides to read it himself.

Taras's story suggests where to start. A filter cannot be built on pages for people, which break because of a new design. You need a service with an API, and the bot becomes just one of its clients. That service is **News Hub**, and in this book Dmytro puts it together step by step.

## The task { #task }

Before writing a news aggregator in 15 steps, you need to understand three words that appear on every page: **client**, **server**, **API**. And see all of it live once: start a server, open it in a browser, get a response and get an error.

## Idea: a serving window and a menu { #idea }

Imagine a canteen with a serving window. You walk up and say: "Borscht, one portion". The cook prepares it and puts the plate in the window. You do not see what happens in the kitchen, and you do not have to.

Above the window hangs a **menu**. It says what you can order, what to call it and what you will get. The kitchen can be rebuilt, a new cook hired, the stove replaced. As long as the menu stays the same, visitors notice nothing.

??? question "Think: in this story, who is the client, who is the server, and what is the API?"
    - The **client** is the visitor. They **ask**.
    - The **server** is the kitchen behind the window. It works all the time, **waits** for orders and **answers** them.
    - The **API** is the menu. It is an **agreement**: what can be ordered, what to call it and what comes back.

    One more observation: one order, one plate. The visitor asks, the kitchen answers. The kitchen never calls the visitor first.

Taras's bot was not reading the menu. It was looking through the window into the kitchen and guessing what was cooking there. That worked until somebody moved the furniture in the kitchen.

## Client, server, API { #client-server }

Now the same in the language of programs. When you open a news site, two programs have a conversation:

- the **client** is the program that **asks**: a browser, a phone app, a Telegram bot, Postman, your Python script;
- the **server** is a program that **runs all the time** on some computer, **waits** for requests and **answers** them.

The conversation always goes the same way: the client sends a **request**, the server returns a **response**. One response to one request.

Here are two such conversations with the server you will start in the [next section](first_app.md). The diagram is read from top to bottom, the arrows are messages:

```mermaid
sequenceDiagram
    participant C as Client<br>(browser, bot, script)
    participant S as Server<br>(our FastAPI)
    C->>S: GET /news/7  "give me news item number 7"
    Note over S: looks for the news item,<br>checks that 7 is a number
    S-->>C: 200 OK  {"id": 7, "title": "Новина номер 7"}
    C->>S: GET /news/abc
    S-->>C: 422  "abc is not a number"
```

### The request { #request }

A request is a letter from the client. It has up to four parts.

??? question "Think: you want to read news item number 7 in English. What must the request contain so that the server understands you unambiguously?"
    At least three things: **what to do** (read), **with what** (news item number 7) and a **detail** (in English). And when the client is not reading but sending something new, for example a new news item, a fourth part is added: the **data** itself.

A **request** consists of:

| Part | Example | What it means |
|---|---|---|
| method | `GET` | what to do: `GET` to read, `POST` to create, `DELETE` to delete |
| address (path) | `/news/7` | with what: with news item number 7 |
| parameters | `?lang=en` | details: in English |
| body | `{"title": "..."}` | data the client sends (in `POST`) |

Let us read the table slowly:

- The **method** is the verb of the request. There are several methods, and each has its own meaning. They are described in detail in [HTTP Methods](../../01_http_and_rest/http_methods.md).
- The **address**, or **path**, is the noun: which resource we are working with. `/news/7` is news item number 7.
- **Parameters** come after the `?` sign in the form `name=value`. They are details without which the request still makes sense.
- The **body** is data inside the request. Reading (`GET`) does not need a body. Creating (`POST`) does: you have to say **what** to create.

### The response { #response }

The server answers with two things. The first is a number that says briefly how it all went. The second is the data itself.

??? question "Think: the client asked for `/news/abc`, but a news number has to be a number. Who made the mistake, the client or the server? And how is this different from a bug in the server's code?"
    The **client** made the mistake: it sent the wrong thing. The server works correctly and should say so honestly. A bug in the server's code is a different matter: the client did everything right, and the server broke.

    It is important for the client to tell these cases apart. In the first one it can fix the request. In the second it can only wait until the server is fixed.

A **response** is a **code** (a number that says briefly how it all went) and a **body**:

| Code | Means | Whose fault |
|---|---|---|
| `200` | everything is fine | — |
| `404` | there is no such address | the client: it got the address wrong |
| `422` | the data is wrong, for example text instead of a number | the client: it sent the wrong thing |
| `500` | the server broke | the server: an error in our code |

There is a simple rule: codes that start with `4` mean "client error", and codes with `5` mean "server error". The full list of codes and how to choose the right one are in [HTTP Status Codes for REST APIs: List and When to Use](../../01_http_and_rest/status_codes.md).

### API and JSON { #api-json }

An **API** (Application Programming Interface) is an **agreement**: which addresses the server has, what to send to them and what it returns. A site gives out HTML so that a human can see it. An API gives out **JSON** so that another program can read it:

```json
{"id": 7, "lang": "uk", "title": "Новина номер 7"}
```

JSON is text that looks like a Python dictionary: keys in **double** quotes, values that are strings, numbers, `true`/`false`, `null`, lists `[...]` and nested objects `{...}`. The title in the example means "News item number 7".

??? question "Think: why is JSON better than HTML for Taras's bot, even if they hold the same news?"
    HTML mixes data with presentation: a headline is wrapped in tags and classes chosen by a designer. JSON holds **only the data**, with field names: `"title"` is the headline, and that is it. The program reads a field by its name, and a new site design does not affect it. And the field names and their form are fixed by the agreement, the API.

### FastAPI { #fastapi }

**FastAPI** is a Python library that turns ordinary functions into such a server. You write a function, and FastAPI:

- listens for requests and calls the right function;
- checks the data from the request (that is why `abc` instead of a number gives `422` and not a crash);
- turns the function's result into JSON;
- writes the API documentation by itself on the `/docs` page.

What this looks like in code is shown in the [next section](first_app.md): there the whole server takes 13 lines.

## What we will build: News Hub { #news-hub }

**News Hub** is a news aggregator. It collects news from Ukrainian sites (rbc.ua, `Українська правда`, which is Ukrainska Pravda) by itself, stores it in a database, asks artificial intelligence to retell each item briefly, serves it through an API and sends it in Telegram to those who subscribed to the words they need.

??? question "Think: is it worth writing all of this at once, in one big chunk, and only then running it for the first time?"
    No. When everything is written together, the very first error hides among thousands of lines, and it is unclear which part broke. It is far more reliable to move in small steps: after every step the project **works**, and you know exactly what you added.

We do not write everything at once. Each step adds **one** new ability to the working project from the previous step:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    S0["0 · what is an API<br>(you are here)"] --> S1
    subgraph A["learning to accept and store data"]
        direction LR
        S1["1 · first API"] --> S2["2 · checking<br>the news"] --> S3["3 · storing it<br>in a database"] --> S4["4 · fast and<br>without overload"]
    end
    subgraph B["making it reliable and smart"]
        direction LR
        S5["5 · tests"] --> S6["6 · AI writes code"] --> S7["7 · AI reads<br>the news"] --> S8["8 · protection"] --> S9["9 · Telegram bot"]
    end
    subgraph C["launching for people"]
        direction LR
        S10["10 · packing it<br>into Docker"] --> S11["11 · running it<br>on a server"] --> S12["12 · automatic<br>checks"]
    end
    subgraph D["going further"]
        direction LR
        S13["13 · an answer<br>in parts"] --> S14["14 · where the<br>time goes"] --> S15["15 · the cloud"]
    end
    A --> B --> C --> D

    class S0 warning
    class S1,S2,S3,S4,S5,S6,S7,S8,S9,S10,S11,S12,S13,S14 step
    class S15 success
```

The steps are gathered into three groups. First News Hub learns to accept, check and store news. Then it becomes reliable (tests, protection) and smart (artificial intelligence, a bot). At the end it is launched for people on a real server.

Each row of the table below is one step: which problem it solves and what News Hub can do after it.

| Step | In simple words | After the step News Hub can |
|---|---|---|
| [1](../01_fastapi_basics/index.md) | what you will do in this step, only for news | serve news on request and collect fresh news on command |
| [2](../02_typing_pydantic/index.md) | news from a site can be crooked, so we learn to check it | tell a correct news item from a faulty one and explain what is wrong |
| [3](../03_sqlalchemy_alembic/index.md) | after a server restart everything disappeared, so we add a database | remember news for good, change and delete it |
| [4](../04_middleware_redis/index.md) | a hundred identical requests are a hundred trips to the database; we fix that | answer from a cache, limit clients that are too frequent, collect news in the background |
| [5](../05_api_testing/index.md) | how to make sure a new change broke nothing | check itself with hundreds of automated tests without the internet |
| [6](../06_ai_dev_tools/index.md) | an AI assistant writes code, but how can you trust it | read a second news source whose code was written by AI and checked by tests |
| [7](../07_llm_api/index.md) | there is too much news to read it all | give each news item a short retelling, a topic and a sentiment from an LLM |
| [8](../08_security/index.md) | anyone can delete the news, so we close that | let only the admin make changes and not be fooled by addresses |
| [9](../09_telegram_bot/index.md) | an API suits programs, Telegram suits people better | send news in Telegram and notify about subscribed words |
| [10](../10_docker/index.md) | "it works on my machine", so we pack everything into a box | run the same way on any computer |
| [11](../11_compose_deploy/index.md) | server, database, cache, bot: we run them together | work on a real server on the internet |
| [12](../12_ci_cd/index.md) | checking everything by hand before every change takes long | check and publish itself automatically after every change |
| [13](../13_streams/index.md) | the model takes long to write a summary, and the screen is empty | show the answer in parts while it is still being written |
| [14](../14_telemetry/index.md) | the feed is slow "sometimes", so we look for where exactly | show what the time of each request was spent on |
| [15](../15_cloud/index.md) | the copy on a laptop lives until the lid is closed | live in the cloud without a server of your own |

Pay attention to step 9. There the heart of Dmytro's filter appears: a bot that sends to Telegram only the news with the subscribed words. It will read the news not from HTML, like Taras's bot, but from the News Hub API, that is, from a "menu" that does not change together with the design.

Next to the steps there is the **FastAPI Book**: chapters with theory (HTTP, Pydantic, async, databases, security). The steps link to them when you need to dig deeper.

## Traps { #mistakes }

Three misunderstandings that people most often bring to their first API.

### Case 1: "a site and an API are the same thing" { #site-vs-api }

Taras's bot from the story was reading a page made for people.

??? question "Think: a site and an API can run on the same server. So how do they differ?"
    In **whom** the response is for. A site gives out HTML for human eyes, and the presentation can change at any time. An API gives out JSON for a program and **promises** the shape of the data: which addresses, which fields, which codes.

    **Rule:** a program should read an API, not a page for people.

### Case 2: JSON with single quotes { #json-quotes }

Somebody copied a Python dictionary and sent it as JSON: `{'id': 7}`.

??? question "Think: will the server read such a body?"
    No. In JSON, keys and strings go only in **double** quotes. Let us check with Python itself: `json.loads("{'id': 7}")` gives

    ```text
    JSONDecodeError: Expecting property name enclosed in double quotes: line 1 column 2 (char 1)
    ```

    **Rule:** JSON looks like a Python dictionary, but it is not the same thing. Quotes are only `"…"`, and instead of `True`/`False`/`None` you write `true`/`false`/`null`.

### Case 3: "an error means the server broke" { #error-owner }

A client got a response with code `422` and writes to support: "your server is broken".

??? question "Think: who has to fix something?"
    The client. A code starting with `4` is an error in the **request**: here the data did not pass the check. The server works correctly, and that is exactly why it refused. A `500`, on the other hand, would mean the server broke.

    **Rule:** the first digit of the code tells you on which side to look for the cause: `4xx` is the client, `5xx` is the server.

## Summary { #summary }

1. The **client** asks, the **server** answers. One response to one request.
2. A request is a method, an address, parameters and a body. A response is a code and a body.
3. Codes starting with `4` are client errors, codes starting with `5` are server errors.
4. An **API** is an agreement between programs; the data travels as **JSON**, not HTML.
5. **FastAPI** turns Python functions into a server: it calls them, checks the data, returns JSON and writes the documentation by itself.
6. We build News Hub in small steps: after every step the project works.

## Check yourself { #questions }

1. Name three clients that can call the same News Hub API.
2. What parts does the request `GET /news/7?lang=en` consist of? What is missing from it?
3. One client got `404`, another got `500`. Who has to fix something in each case?
4. Why does an API return JSON and not HTML?

??? success "Answers"

    1. A browser, a Telegram bot, a Python script (and also Postman or a phone app).
    2. The method `GET`, the address `/news/7`, the parameter `lang=en`. There is no body: reading does not need one.
    3. `404`: the client, there is no such address. `500`: the server, an error in its code.
    4. JSON holds only the data with field names, and a program reads it by name. HTML mixes data with presentation, which can change at any time.

## Reading order { #reading-order }

1. This page: the words and the map.
2. [How to Create an API with Python: a 13-Line Example](first_app.md): starting it, the browser, `/docs`, the `422` error.
3. [What to Know Before Learning FastAPI: a 14-Question Check](readiness.md): what you need to know so as not to get lost later.

## What is next { #next }

You have the words and you have the map. Now it is time to see it all live: write a server, send it a request from the browser and get your first error.

[How to Create an API with Python: a 13-Line Example](first_app.md).

**Official documentation:** [FastAPI: First Steps](https://fastapi.tiangolo.com/tutorial/first-steps/): the first application and `/docs`; [MDN: HTTP](https://developer.mozilla.org/en-US/docs/Web/HTTP): methods, headers, codes.
