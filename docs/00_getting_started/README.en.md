---
title: "How to Learn FastAPI: 15 Project Steps with Theory"
description: "How to learn FastAPI in practice: 15 steps with a working project in each and theory chapters next to them. Prerequisites, setup and how to read the code."
---

# How to Learn FastAPI: 15 Project Steps with Theory

**In short.** The easiest way to learn FastAPI is one project that grows step by step. Here are 15 steps, and each has a folder with working code. Read the theory when a step links to it. First check that you know enough Python, then set up the environment and run the first step.

The book has two halves that are read together:

- **Zero to Hero** — 15 steps. Each step is a folder `steps/NN_*` with a complete working project, plus a page in the book
  that explains what changed compared with the previous step and why.
- **The FastAPI book** — Parts I–X with the knowledge: how an HTTP API works, FastAPI, async, databases, caching, testing, security, Docker.
  A step links to the chapters it needs, so you read the theory when it becomes useful.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;

    A["step page<br>what we change"] --> B["step code<br>steps/NN"]
    B --> C{"not clear<br>why this way?"}
    C -->|yes| D["book chapter<br>Parts I–X"]
    D --> B
    C -->|no| E["step tests<br>pytest"]
    E --> F["checkpoint<br>next step"]

    class A,B,D,E step
    class C decision
    class F success
```

## In this section

| Page | What's there |
|---|---|
| [FastAPI Prerequisites: Python, HTTP, SQL and Git You Need](prerequisites.md) | what you should know before you start |
| [Install FastAPI in a Virtual Environment and Run a Project](local_setup.md) | Python, venv, the step's dependencies, PostgreSQL and Redis |
| [FastAPI GitHub Project Example: Folders and Files by Step](repository_structure.md) | `steps/`, `examples/`, `docs/`, CI |
| [How to Learn from Real Code: Compare Two Folders with git](how_to_use.md) | the route, comparing steps, examples outside the steps |

**Official documentation:** [Tutorial — User Guide](https://fastapi.tiangolo.com/tutorial/) — the official order of topics.
