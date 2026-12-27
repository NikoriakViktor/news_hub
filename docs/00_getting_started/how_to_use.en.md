---
title: "How to Learn from Real Code: Compare Two Folders with git"
description: "How to study a FastAPI project step by step: where to start a page, how to compare two folders with git diff, PyCharm or VS Code, and where the examples are."
---

# How to Learn from Real Code: Compare Two Folders with git

**In short.** First read which problem the step solves, then open the changed files, run the tests and the API itself. To see what exactly was added, compare two folders: `git diff --no-index` in the terminal, **Compare Directories** in PyCharm or **Select for Compare** in VS Code.

## The route of one step

1. Open the step's page in [Zero to Hero](../tutorials/README.md): "Where we are", and which problem we are solving.
2. Read what changes, and open those files in `steps/NN_*`.
3. When it is not clear why something is done exactly this way, follow the link to the book chapter (Parts I–X).
4. Run the step's tests and the API itself.
5. Go through the step's checkpoint and practice.

## Comparing steps { #compare }

The next step = the previous one + changes. To see what changed:

```bash
# which files changed and by how much
git diff --no-index --stat steps/03_sqlalchemy_alembic steps/04_middleware_redis

# the changes in the application code itself
git diff --no-index steps/03_sqlalchemy_alembic/news_hub steps/04_middleware_redis/news_hub
```

In PyCharm: select two folders → **Compare Directories** (`Ctrl+D`). In VS Code: right-click a file →
**Select for Compare**, then on the other one → **Compare with Selected**.

## Examples outside the steps

- `examples/meteo_api` — a weather station API for [Part I](../01_http_and_rest/README.md): REST design, and a gRPC version for comparison.
- `examples/fastapi_vs_drf` — the same notes API in FastAPI, for comparison with DRF ([Part II](../03_fastapi_core/fastapi_vs_drf.md)).
- `examples/fastapi_demo` — what blocks the server: [measurements on step 1](../tutorials/01_fastapi_basics/async_measurements.md).

**Official documentation:** [Tutorial — User Guide](https://fastapi.tiangolo.com/tutorial/) — the same order of topics in the official tutorial; [FastAPI CLI](https://fastapi.tiangolo.com/fastapi-cli/) — `fastapi dev`, which starts every step.
