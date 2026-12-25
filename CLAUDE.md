# CLAUDE.md

Guidance for Claude Code in this repository.

## Project

**News Hub** — a FastAPI news aggregator built step by step, and the source of a Ukrainian-language FastAPI book
(Zensical, which reads `mkdocs.yml`, + GitHub Pages, `https://nikoriak.dev/news_hub/`).

It mirrors the Django book `notes_chat_app` (same theme, page templates and rules).

**The book is standalone.** Nothing in docs, READMEs, code comments, CI, Postman collections or commit-visible files
refers to any course: no «урок NN», no «відповідає уроку», no lesson↔step tables, no links to course repositories.
Refer to steps («крок N») and parts of the book only. Linking the Django book is fine.

Student-facing documentation is in Ukrainian. Keep code identifiers, commands, API names and paths as they are.

## Layout

```text
steps/NN_<topic>/    full working project at step NN (each with its own README, requirements, tests, CLAUDE.md)
examples/meteo_api/       REST API design example (Part I)
examples/fastapi_vs_drf/  notes API in FastAPI, compared to DRF (Part III)
examples/notes_api/       «Zero to Hero: нотатки» (docs/notes_tutorial): api_01…api_12 in memory, db_01…db_04 SQLite
                          (sqlite3 → SQLAlchemy engine → ORM → Alembic), mw_01…mw_04 (middleware, CORS/GZip, Redis cache,
                          rate limit), auth_01…auth_04 (Argon2, JWT, owner, login limit), test_01…test_04 (unit/integration
                          markers, dependency_overrides, coverage 100% with branches, real Redis + ci/tests.yml), ai_01_agent_setup (CLAUDE.md,
                          .claude/settings.json allow/ask/deny, PostToolUse hook, skill, tests of the setup), ai_02_spec_review
                          (GET /notes/stats: agent's code verbatim + spec + review tests), ai_experiment (real `claude -p` runs:
                          diffs and answers verbatim — never edit; do not rerun paid sessions in CI), llm_01_claude_client
                          (Claude behind LLMClient, FakeLLM, POST /assistant/drafts, limit_llm), llm_02_prompt_variants
                          (7 prompt variants + evals/: results/*.jsonl are real Claude replies — never edit; tests and CI
                          never call the model), django_mw (same middleware
                          in Django), client/requests_notes.py; CI job notes-api. Final chapters: django_or_fastapi.md, next.md
                          (no number in file name; new chapters go before them, e.g. 17_testing.md, 18_ai_agent.md, 19_llm.md)
docs/                     the book
docs/_internal/           audit, inventory, progress — never in the public nav
```

| Step | Folder |
|---|---|
| 1 | `steps/01_fastapi_basics` |
| 2 | `steps/02_typing_pydantic` |
| 3 | `steps/03_sqlalchemy_alembic` |
| 4 | `steps/04_middleware_redis` |
| 5 | `steps/05_api_testing` |
| 6 | `steps/06_ai_dev_tools` |
| 7 | `steps/07_llm_api` |
| 8 | `steps/08_security` |
| 9 | `steps/09_telegram_bot` |
| 10 | `steps/10_docker` |
| 11 | `steps/11_compose_deploy` |
| 12 | `steps/12_ci_cd` |
| 13 | `steps/13_streams` |
| 14 | `steps/14_telemetry` |
| 15 | `steps/15_cloud` |

Each step is a snapshot: step N+1 = step N + changes. Never edit one step without checking whether the same change
belongs in the later steps too. `steps/12_ci_cd/CLAUDE.md` holds the app rules (sources, LLM, security, bot, Docker).

## Commands

```bash
cd steps/NN_<topic>
pip install -r requirements.txt            # steps 10–12: requirements-dev.txt
pytest -q                                  # SQLite in memory + fakeredis + FakeLLM; no network
mypy --strict news_hub                     # step 12
pytest -m docker                           # steps 10–12, needs Docker

pip install -r requirements-docs.txt       # repo root
python tools/build_site.py              # strict build: Ukrainian in site/, English in site/en/; delete site/ and .cache/ afterwards
python tools/check_translation.py       # x.en.md must match x.md: change both together, menu labels in mkdocs.yml nav_translations
python tools/official_links.py          # every page links official documentation; --online also opens each address
```

CI: `.github/workflows/steps.yml` (pytest in every step and `examples/meteo_api`), `news_hub.yml` (full CI of
`steps/12_ci_cd`: 2 Pythons, lowest versions, PostgreSQL, mypy, image + smoke, ghcr.io), `docs.yml` (`tools/check_translation.py`, `tools/official_links.py`, `tools/build_site.py`, then `ghp-import` to `gh-pages` on push to `main`; PRs only build).

Files with the executable bit (`scripts/*.sh`) live on NTFS with `core.filemode=false`: set the mode in the index,
`git update-index --chmod=+x <file>`, or CI fails with `Permission denied`.

## Source of truth

1. The code in `steps/` (the step the page talks about).
2. Configuration and dependency files of that step.
3. Its tests.
4. `docs/`.
5. Source texts listed in `docs/_internal/SOURCE_INVENTORY.md` (local authoring file, not committed).

Never invent files, functions, endpoints, fields, settings, environment variables, Docker services, ports,
test results or command output. Do not report a command as successful unless it actually ran successfully;
otherwise say `failed`, `blocked` or `not run` and why.

## Documentation principles

```text
ORGANIZE ≠ SUMMARIZE
REWRITE ≠ SHORTEN
MERGE ≠ DELETE UNIQUE CONTENT
BOOK STRUCTURE ≠ DIRECTORY LIST
```

Moving a source text into the book keeps its unique explanations, code, diagrams, tables, practice tasks, debugging,
security and production notes. Record every source → book mapping in the local `docs/_internal/SOURCE_INVENTORY.md`.

- Order inside a section: task → change → result → rule.
- Course-only material (Colab buttons, notebook links, homework, lesson numbers) does not go into the book.
  Instead: a link to `steps/NN/...`.
- Links to code: `https://github.com/NikoriakViktor/news_hub/blob/main/steps/NN_<topic>/<path>`.
- Explicit heading anchors `{ #id }` for anything linked from another page (Cyrillic slugs are unreliable).
- A `|` inside code in a table row: write `<code>X &#124; None</code>`, not `` `X \| None` `` — the escaped form
  renders with a visible backslash. Outside tables, plain `` `X | None` `` is fine.

### Page templates

**Knowledge page (Parts I–X):** plain Python first → problem → how FastAPI (the tool) solves it → mental model →
concepts → how it works inside → minimal example → News Hub example → common mistakes → debugging → security →
questions → what's next.

«Спершу — простий Python» (`{ #plain-python }`): the same task with the standard library only, run for real, with
its real output; a «Подумай» question about what hurts. «Проблема» then names that pain, and «Як це вирішує FastAPI»
shows the same task with the tool and its real output. Simple first: no database or framework details until the
plain version is understood. Between plain Python and FastAPI, show what Pydantic alone solves (`{ #pydantic-solution }`) and what FastAPI adds on top. Done: Part III (what_is_fastapi, path_and_query, request_body, responses_and_errors, openapi, dependencies, dependencies_lifecycle, routers — in the order of the official FastAPI tutorial, simple → complex), Part II pydantic_models, step 3 endpoint_inputs, Part V (README «Сходи абстракцій» + sqlalchemy_async, transactions_and_uow, repository_pattern, migrations; plain side uses stdlib `sqlite3`).

**Zero to Hero step:** «Де ми зараз» → problem → what we add → architecture before/after (mermaid) →
files of the step → implementation → walkthrough → check → tests of the step → «Порівняння з попереднім кроком»
(`git diff --no-index`) → what's next.

### FastAPI conventions (official docs, FastAPI 0.166+)

- Parameters: `limit: Annotated[int, Query(ge=1, le=100)] = 10` — rules in `Annotated`, default after `=`. Never `limit: int = Query(10, ...)`
  in new code or docs (only when a page explains the old style on purpose).
- Dependencies: `XDep = Annotated[T, Depends(get_x)]`; never `x = Depends(get_x)` as a default.
- Run for development: `fastapi dev` from the step folder; each step 2–12 has `pyproject.toml` with
  `[tool.fastapi] entrypoint = "news_hub.api:app"`. Steps 2–9 install `fastapi[standard]` from `requirements.txt`;
  steps 10–12 keep the image lean: `fastapi[standard]` only in `requirements-dev.txt`, the Dockerfile runs `uvicorn` directly.

## English version (i18n)

Not set up yet. Zensical does not support `mkdocs-static-i18n`, so the plugin was removed from `mkdocs.yml`; an English
version needs Zensical's own multi-language setup. Whatever the setup, an English page keeps the same headings, code,
Mermaid and tables in the same order, and translates explanations only, never code, identifiers, commands or paths.

## Mermaid diagram standards

Same as the Django book. Light palette only, these five classDefs verbatim:

```text
classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px;
classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px;
classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px;
classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px;
classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px;
```

- No inline `style`, no other classDefs, no `mindmap`, no `\n` in labels (use `<br>`), at most 2 lines per node.
- Every algorithm or flow a page explains (request lifecycle, middleware chain, dependency resolution, retries,
  circuit breaker, JWT check…) gets a step-by-step trace: `flowchart TD`, one `subgraph` per step with
  `direction LR`, subgraphs linked to each other, the same data as the code next to it.
- Calls over time (client → nginx → FastAPI → DB/Redis) — `sequenceDiagram`; tables — `erDiagram`.
- Lowercase `так` / `ні` on edges. Check with `python tools/build_site.py` and render in a browser: no «Syntax error in text».

## Git

Commit only when the user asks; never push (the user pushes). Do not rewrite history. Before finishing, show
`git status --short` and `git diff --stat`.
