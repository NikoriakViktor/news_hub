---
title: "FastAPI GitHub Project Example: Folders and Files by Step"
description: "The structure of a repository with a FastAPI project: the steps, examples and docs folders, which files each step adds and why steps are copies, not branches."
---

# FastAPI GitHub Project Example: Folders and Files by Step

**In short.** In the repository every step is a separate folder `steps/NN_*` with a full project, `examples/` holds short examples, and `docs/` the text of the book. The steps are copies, not Git branches: any of them opens at once, and two neighbouring ones can be compared side by side.

```text
news_hub/
├── steps/                    ← 15 кроків; кожен — повний робочий проєкт
│   ├── 01_fastapi_basics/
│   ├── 02_typing_pydantic/
│   ├── …
│   ├── 12_ci_cd/             ← версія, яку збирає CI
│   ├── 13_streams/           ← + потоки
│   ├── 14_telemetry/         ← + телеметрія
│   └── 15_cloud/             ← фінальна версія: + готовність до хмари
├── examples/
│   ├── meteo_api/            ← API метеостанцій: дизайн REST, gRPC для порівняння
│   ├── fastapi_vs_drf/       ← API нотаток на FastAPI — пара до DRF
│   └── fastapi_demo/         ← async чи blocking: виміри
├── docs/                     ← ця книга (MkDocs Material)
├── .github/workflows/
│   ├── steps.yml             ← pytest у кожному кроці
│   ├── news_hub.yml          ← повний CI фінального кроку
│   └── docs.yml              ← публікація книги
├── mkdocs.yml
└── requirements-docs.txt
```
<!-- en-only -->
The notes in the tree are in Ukrainian. From top to bottom: 15 steps, each a complete working project; `12_ci_cd` is the version that CI builds; steps 13 and 14 add streams and telemetry; `15_cloud` is the final version, ready for the cloud. In `examples/`: the weather station API (REST design, gRPC for comparison), the notes API in FastAPI as a pair to DRF, and measurements of async versus blocking code. `docs/` is this book (MkDocs Material). The workflows run pytest in every step, the full CI of the final step, and the publishing of the book.
<!-- /en-only -->

## A step's folder

Inside every step there is the same skeleton, which gains new files from step to step:

```text
steps/NN_*/
├── news_hub/          ← пакет застосунку
├── tests/             ← тести кроку
├── data/              ← знімок стрічки rbc.ua (168 новин) — працює без мережі
├── requirements.txt
├── pytest.ini
└── README.md          ← що тут і як запустити
```
<!-- en-only -->
The notes in the tree say: the application package, the step's tests, a snapshot of the rbc.ua feed (168 news items, works without a network), and what is here and how to run it.
<!-- /en-only -->

| From step | What appears |
|---|---|
| 1 | `postman/` — a collection of requests with checks |
| 3 | `migrations/`, `alembic.ini`, `docker-compose.yml` |
| 5 | `.coveragerc`, the split into `tests/unit` and `tests/integration` |
| 6 | `CLAUDE.md`, `.claude/` — rules and a hook for Claude Code |
| 10 | `Dockerfile`, `.dockerignore`, `requirements-dev.txt` |
| 11 | `nginx/`, `scripts/`, `.env.example`, `docker-compose.dev.yml` |

## Why copies and not branches

Each step is a separate folder, not a branch or a tag. This way any step opens right away, without `git checkout`,
you see two steps side by side in the editor, and CI checks all the steps at the same time (`steps.yml`).
`git diff --no-index` shows the difference between steps — see [How to Read the Code of Steps](how_to_use.md#compare).

**Official documentation:** [Bigger Applications](https://fastapi.tiangolo.com/tutorial/bigger-applications/) — how to split an application into files; [Workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax) — what `steps.yml` is made of.
