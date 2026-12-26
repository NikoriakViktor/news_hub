# How to Read the Steps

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
