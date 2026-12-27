---
title: "FastAPI Practice Projects: 9 Big Tasks with Ready Tests"
description: "FastAPI practice on a real project: pagination, a cache, roles, a bot command, Docker, CI, APIRouter and a search index. Every task has tests and hints."
---

# FastAPI Practice Projects: 9 Big Tasks with Ready Tests { #labs }

**In short.** Here are nine tasks on the code of a finished application: from pagination and a cache to roles, Docker and a search index. Copy the folder of the step you need, add the tests from the page, see them red, and write code until they turn green. The hints and the approach to a solution are folded; open them when you are stuck.

The labs are large independent tasks on the code of the steps. Each one starts with a copy of a `steps/NN_*` folder and ends with acceptance
tests that must pass. Small exercises ("Change the example", "Try it yourself", "Find the mistake") are in the checkpoint
of every step; the labs do not repeat them.

## Overview { #overview }

Ordered by the starting step: you can do a lab right after that step.

| Lab | Starting step | What it trains | Difficulty | Time |
|---|---|---|---|---|
| [2. Cursor Pagination](lab_02_keyset_pagination.md) | [3](../tutorials/03_sqlalchemy_alembic/index.md) | a cursor instead of `OFFSET`, a repository method, route order, tests that walk through pages | ★★☆ | 2–3 h |
| [3. Search Cache in Redis](lab_03_cache_invalidation.md) | [4](../tutorials/04_middleware_redis/index.md) | a search cache, key normalization, invalidation only after a real change, a background task | ★★☆ | 2–3 h |
| [1. Parsing RSS and Atom](lab_01_new_source.md) | [6](../tutorials/06_ai_dev_tools/index.md) | an XML parser with namespaces, relative URLs, time with a time zone, a fixture instead of the network | ★★☆ | 3–4 h |
| [4. User Roles](lab_04_editor_role.md) | [8](../tutorials/08_security/index.md) | a role in a JWT, `401` against `403`, a dependency as an access rule, a guard test | ★★☆ | 2–3 h |
| [5. A New Bot Command](lab_05_bot_command.md) | [9](../tutorials/09_telegram_bot/index.md) | the bot as an API client: endpoint → `UserApi` → screen → command in the menu; a pure function, escaping, the Telegram twin | ★★☆ | 2–3 h |
| [6. A Secure Docker Image](lab_06_docker_hardening.md) | [10](../tutorials/10_docker/index.md) | a multi-stage build, file permissions, setuid, OCI labels, `--read-only`, `pytest -m docker` | ★★☆ | 2–3 h |
| [7. Migration Rollback in CI](lab_07_ci_job.md) | [12](../tutorials/12_ci_cd/index.md) | a new GitHub Actions job, a script `upgrade → downgrade → upgrade → check`, a test of the workflow | ★★☆ | 2 h |
| [8. Refactoring to APIRouter](lab_08_api_routers.md) | [12](../tutorials/12_ci_cd/index.md) | refactoring without a change in behavior, an OpenAPI snapshot, import cycles, a security test that stopped checking anything | ★★★ | 4–6 h |
| [Final: Fast Search](final_search_index.md) | [12](../tutorials/12_ci_cd/index.md) | `EXPLAIN`, the `pg_trgm` trigram index, migration 0011 with `CONCURRENTLY`, a plan test of the real query, showing your project | ★★★ | 4–6 h |

★☆☆ — one module and a ready template next to it; ★★☆ — several modules and a decision you have to make yourself;
★★★ — a change that touches the whole project, or a result that is proved by a measurement.

## How a lab is built { #structure }

| Section | What is there |
|---|---|
| **Story** | a short situation: who noticed the problem and why |
| **Goal** | problem → change → result → rule |
| **Where we start** | the command that copies the step and how many tests must pass before the changes |
| **Requirements** | what exactly to do |
| **Acceptance criteria** | the full test code, where to put it, the output before the change (red) and after it (green); the "The lab is done when" list |
| **Think before you write code** | collapsed questions about the task; the answer in each comes from a run, not from memory. Try to answer yourself first |
| **Hints** | collapsed blocks — open them when you are stuck |
| **Approach to the solution** | a collapsed reference approach; your solution does not have to match it |
| **Check it yourself** | questions and experiments to explain **why** the solution works |

## How to work { #workflow }

```bash
cp -r steps/NN_<topic> lab_NN            # a copy of the step — the step in steps/ stays as the reference
cd lab_NN
pip install -r requirements.txt          # steps 10–12: requirements-dev.txt
pytest -q                                # green, even before the changes
# put the acceptance tests from the lab page into tests/ → pytest -q → red
# write code until it is green; mypy --strict news_hub too
git diff --no-index --stat ../steps/NN_<topic> .    # what you changed
```

Rules:

- **Acceptance tests are not changed.** A red test is fixed with code. If a lab requires changing an existing test, the page
  says so directly and explains why.
- **The old tests of the step must pass too** — a broken old test means a regression.
- The tests work without the network: SQLite in memory, fakeredis, `FakeLLM`, the Telegram twin. PostgreSQL, Redis and Docker
  are needed only where the page says so.

**Official documentation:** [Tutorial — User Guide](https://fastapi.tiangolo.com/tutorial/) — the official order of topics.
