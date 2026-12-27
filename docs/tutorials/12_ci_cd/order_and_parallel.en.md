---
title: "GitHub Actions needs: Job Order and Parallel Jobs"
description: "How to control the order of jobs in GitHub Actions: needs, parallel runs, what happens after a failure, fail-fast in a matrix and timeout-minutes."
---

# GitHub Actions needs: Job Order and Parallel Jobs

**In short.** Jobs in GitHub Actions run in parallel by default, and `needs` sets the order. If a job fails, the jobs that depend on it are skipped and the rest go on. For a `matrix` set `fail-fast: false` to see the result of every version, and add `timeout-minutes`, because without it a hung job waits six hours.

> Step 12 · chapter 3 of 4. Code: [`.github/workflows/news_hub.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/news_hub.yml): `needs`, `strategy`, `timeout-minutes`.
> Theory: [Part X. Docker and CI/CD](../../10_docker_and_ci/README.md). Examples to run: [`examples/ci_cd/parallel_jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/parallel_jobs.py), [`examples/ci_cd/waves.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/waves.py).

!!! tip "Interactive diagram"
    [CI/CD: from a PR to an image in ghcr.io](../../interactive/ci_cd_flow.html){ target=_blank }

> **What you will take away from this chapter.** On an asyncio model you will see how much time parallelism saves and why "everything at once" is bad too. You will learn to build a job graph with `needs`, read it as waves, and predict what happens to the rest of a run when one job fails or hangs.

## The task { #task }

Seven jobs, one of them a matrix over two Python versions: eight runs. If they run one after another, the PR waits for the sum of all durations. But "everything at once" is bad too:

- there is no point in building the image and starting the whole stack (the longest job) when the code has already failed the tests;
- the image can be published only when **everything** passed;
- if one Python version failed, you need to know about the other one, not cut it off halfway;
- a test that hangs on the network must not keep a runner for hours.

## The idea: a restaurant kitchen { #idea }

In a kitchen different cooks make the soup, the salad and the dessert at the same time; nobody waits for the soup to be cooked before starting to chop the salad. But there are dependencies: a dish can be served only when it is cooked, and the hall can be opened when the whole menu is ready. And if the soup burned, nobody makes the side dish for it, but the salad is finished anyway: it has nothing to do with it.

In CI:

- **jobs without `needs`** are cooks working in parallel;
- **`needs`** is "serve after it is cooked";
- **`skipped`** is that nobody makes a side dish for a burned soup;
- **`fail-fast: false`** is that the salad is finished even though the soup burned;
- **`timeout-minutes`** is the timer on the stove: a pot boiling for an hour is already an accident.

## First, a model in Python { #plain-python }

The script [`parallel_jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/parallel_jobs.py) takes the durations of each job's commands from local runs made for this book (seconds, sped up 100 times: these are proportions, not GitHub Actions time) and computes two variants: everything one after another, and in waves by `needs`. Each job is a coroutine, and `needs` is waiting for the `asyncio.Event` of the previous ones:

```python title="examples/ci_cd/parallel_jobs.py (the main part)"
JOBS = {  # name: (seconds locally, needs)
    "pytest 3.11": (81, []),
    "pytest 3.13": (47, []),
    "min-versions": (52, []),
    "postgres": (101, []),
    "types": (188, []),             # mypy --strict --no-incremental
    "supply-chain": (38, []),       # gitleaks over the whole history
    "docker": (73, ["pytest 3.11", "pytest 3.13"]),   # pytest -m docker 30 s + smoke 43 s
}

    async def run(name: str) -> None:
        sec, needs = JOBS[name]
        for dep in needs:
            await done[dep].wait()
        if any(status[dep] != "success" for dep in needs):
            status[name] = "skipped"
        else:
            await asyncio.sleep(sec / SCALE)
            status[name] = "failure" if name in FAILING else "success"
        done[name].set()
```

```text
$ python examples/ci_cd/parallel_jobs.py
по черзі:        5.80 с
хвилями (needs): 1.88 с
  supply-chain  success
  pytest 3.13   success
  min-versions  success
  pytest 3.11   success
  postgres      success
  docker        success
  types         success
```

In the output, `по черзі` means "one after another" and `хвилями (needs)` means "in waves (needs)".

??? question "Think: in waves it is 1.88 s. Why not “the longest job + docker” = 1.88 + 0.73?"
    Because the longest job is `types` (1.88), and it depends on nothing and affects nothing. `docker` waits only for the tests (0.81) and finishes at 0.81 + 0.73 = 1.54, earlier than `types`. The run time is the longest **chain** of dependencies, not the sum and not "the longest + the rest". That is why `mypy` is a separate job and not a step in `tests`: otherwise it would lengthen the chain to `docker`.

And now the tests on 3.11 fail:

```text
$ python examples/ci_cd/parallel_jobs.py --fail
по черзі:        5.80 с
хвилями (needs): 1.88 с
  supply-chain  success
  pytest 3.13   success
  min-versions  success
  pytest 3.11   failure
  docker        skipped
  postgres      success
  types         success
```

`docker` did not run: it is `skipped`, not `failure`. The others reached the end: one run shows **all** the independent causes. This is exactly the behavior that GitHub Actions and `needs` give.

## The change: `needs` builds a graph { #needs }

Jobs without `needs` start at the same time, each on its own clean machine. `needs` means "start when these jobs have finished successfully":

```yaml title=".github/workflows/news_hub.yml (shortened)"
jobs:
  tests:          # matrix: 3.11, 3.13; no needs
  min-versions:   # no needs
  postgres:       # no needs
  types:          # no needs
  supply-chain:   # no needs: lock, pip-audit, gitleaks

  docker:
    needs: tests                     # build the image only when the code passed the tests

  publish:
    needs: [tests, min-versions, postgres, types, supply-chain, docker]
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
```

- `docker` waits only for `tests`, **both** matrix variants. It does not wait for `min-versions`, `postgres`, `types`, `supply-chain`: these are separate promises, and smoke is the longest job, so let it start as early as possible.
- `publish` waits for everyone: the image goes to the registry only from a commit that passed all checks, including `supply-chain` ([chapter 2](what_to_check.md#supply-chain)): without known vulnerabilities in the lock and without secrets in the history.

??? question "Think: why should `docker` not also wait for `postgres`, it would be “more reliable”?"
    It adds no reliability: `publish` waits for everyone anyway, so the image of a commit that failed `postgres` will not get into the registry. But it adds time: `docker` would start only after the longer of the two, and the whole run would get longer. `needs` is put where the next job **makes no sense** without the previous one (an image from code that fails the tests), not "just in case".

## The result: waves { #waves }

The graph is visible from the file itself. The script [`waves.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/waves.py) reads `jobs` and groups them into waves: the first holds those without `needs`, each next one those whose `needs` are already done.

```python title="examples/ci_cd/waves.py"
import sys

import yaml

wf = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
jobs = wf["jobs"]
needs = {name: ([job["needs"]] if isinstance(job.get("needs"), str) else job.get("needs", [])) for name, job in jobs.items()}
done: set[str] = set()
wave = 1
while len(done) < len(jobs):
    ready = [n for n in jobs if n not in done and set(needs[n]) <= done]
    print(f"хвиля {wave}:", ", ".join(ready))
    done |= set(ready)
    wave += 1
for name, job in jobs.items():
    matrix = job.get("strategy", {}).get("matrix")
    if matrix:
        print(f"{name}: matrix {matrix} → {len(next(iter(matrix.values())))} запуски(в)")
    if "if" in job:
        print(f"{name}: if {job['if']}")
    if "permissions" in job:
        print(f"{name}: permissions {job['permissions']}")
    print(f"{name}: timeout-minutes {job.get('timeout-minutes', '— (6 годин за замовчуванням)')}")
print("workflow permissions:", wf["permissions"])
```

```text
$ python examples/ci_cd/waves.py .github/workflows/news_hub.yml
хвиля 1: tests, min-versions, postgres, types, supply-chain
хвиля 2: docker
хвиля 3: publish
tests: matrix {'python': ['3.11', '3.13']} → 2 запуски(в)
tests: timeout-minutes 15
min-versions: timeout-minutes 15
postgres: timeout-minutes 15
types: timeout-minutes 10
supply-chain: timeout-minutes 10
docker: timeout-minutes 20
publish: if github.event_name == 'push' && github.ref == 'refs/heads/main'
publish: permissions {'contents': 'read', 'packages': 'write'}
publish: timeout-minutes 15
workflow permissions: {'contents': 'read'}
```

In the output, `хвиля` means "wave" and `запуски(в)` means "runs". These lines are read as data: you can check them in tests of the workflow itself instead of by eye.

## A trace: a run on a PR { #trace-pr }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph T0 ["0. pull_request event"]
        direction LR
        P0{"paths: changed<br>steps/12_ci_cd/**?"} -- "yes" --> Q0["news_hub — CI/CD"]
    end
    subgraph T1 ["wave 1: six runs in parallel"]
        direction LR
        A1["pytest 3.11"] ~~~ B1["pytest 3.13"] ~~~ C1["min versions"] ~~~ D1["mypy"] ~~~ E1["PostgreSQL<br>+ Redis"] ~~~ K1["lock, pip-audit,<br>gitleaks"]
    end
    subgraph T2 ["wave 2: needs tests (both of the matrix)"]
        direction LR
        F2["image + smoke"]
    end
    subgraph T3 ["wave 3: needs all"]
        direction LR
        G3{"push to main?"} -- "no" --> H3["publish:<br>skipped"]
    end
    T0 --> T1 --> T2 --> T3

    class P0,G3 decision
    class Q0 step
    class A1,B1,C1,D1,E1,K1,F2 success
    class H3 warning
```

On a PR `publish` is always `skipped`: the `if` condition is not met. The duration of each job is visible in the **Actions** tab of the run; the time of the whole run is the longest chain of dependencies (as in the [model](#plain-python)), not the sum of eight.

## A trace: one Python version failed { #trace-fail }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph W1 ["wave 1"]
        direction LR
        A1["pytest 3.11:<br>failed"] ~~~ B1["pytest 3.13: runs<br>to the end (fail-fast: false)"] ~~~ C1["min versions, mypy,<br>PostgreSQL, supply-chain"]
    end
    subgraph W2 ["wave 2"]
        direction LR
        F2{"needs tests:<br>all variants green?"} -- "no" --> S2["docker:<br>skipped"]
    end
    subgraph W3 ["wave 3"]
        direction LR
        G3["publish:<br>skipped"]
    end
    W1 --> W2 --> W3

    class A1 error
    class B1,C1 success
    class F2 decision
    class S2,G3 warning
```

- **`needs` not met → the job is `skipped`**, not "red": the PR has one red cause (`pytest · Python 3.11`), without an avalanche of consequences from the image and smoke.
- **`fail-fast: false`.** By default (`fail-fast: true`) GitHub cancels the other matrix variants as soon as one fails. Then you cannot see whether the problem is in one Python version or in both. The comment in the file (in Ukrainian) says: "3.11 failed, but still find out about 3.13".
- The other jobs of wave 1 do not depend on `tests` and run to the end: one run shows all the independent causes.

??? question "Think: `docker` is `skipped`. Does this mean that the image is fine?"
    No, it means it **was not checked**. `skipped` is not "green". After the tests are fixed, the next run may show that smoke is red too. So read the result of a run from the first red cause, and read `skipped` as "unknown".

## The price of parallelism { #cost }

Each job is a **separate clean machine**. So steps repeat: `actions/checkout`, `actions/setup-python`, `pip install -r requirements-dev.txt` are in `tests` (twice), `postgres`, `types`, `docker`. Nothing from one job exists in another unless you pass it explicitly (artifacts, cache). The model above does not count these repeats: in a real run package installation is added to every job.

The pip cache makes the repeats cheaper:

```yaml
      - uses: actions/setup-python@v6
        with:
          python-version: ${{ matrix.python }}
          cache: pip
          cache-dependency-path: ${{ env.PROJECT }}/requirements*.txt
```

The cache key is made from the contents of the step's `requirements.txt` and `requirements-dev.txt`: changed the dependencies, a new cache; did not change them, and `pip` takes the already downloaded packages from the cache (`~/.cache/pip`) instead of downloading them from PyPI again. Installation into a clean environment still happens in every job.

## `timeout-minutes` { #timeout }

| Job | `timeout-minutes` |
|---|---:|
| `tests`, `min-versions`, `postgres`, `publish` | 15 |
| `types`, `supply-chain` | 10 |
| `docker` | 20 |

Without `timeout-minutes` a job can run up to six hours, which is as much as GitHub allows. A test that waits for the network without a timeout, or a `docker compose up --wait` that never sees healthy, would occupy a runner all that time. The limit has a margin over the normal duration; `smoke.sh` has its own, shorter one: `--wait-timeout 180`.

??? question "Think: on Python 3.11 with the newest packages one test hangs forever ([chapter 2](what_to_check.md#matrix)). What will you see in the PR?"
    `pytest · Python 3.11` runs for 15 minutes, after which GitHub stops it and marks it red with a message about exceeded execution time (this was not run in CI: it is the behavior of `timeout-minutes` according to the documentation), `pytest · Python 3.13` is green (`fail-fast: false`), `docker` and `publish` are `skipped`. Without `timeout-minutes` the same PR would wait six hours for the result. A timeout does not cure a hang: it turns "nobody knows how long to wait" into a clear red cause.

## The rule { #rule }

!!! tip "Rule"
    Jobs run in parallel; use `needs` only where you really have to wait: an expensive job after a cheap one, publishing after all of them. The run time is the longest chain of `needs`. `fail-fast: false` in a matrix, to see all variants. `skipped` means "not checked", not "green". Put `timeout-minutes` on every job.

## Summary { #summary }

- Jobs without `needs` are wave 1, in parallel on separate machines; `needs` builds the next waves.
- The asyncio model: 5.80 units one after another against 1.88 in waves; the time is the longest chain.
- A failed `needs` leaves the dependent jobs `skipped`, the independent ones run to the end.
- `fail-fast: false`: both Python versions run to the end.
- Every job is a clean machine: installation repeats, the pip cache makes it cheaper.
- `timeout-minutes` turns a hang into a red job in minutes, not in six hours.

## Check yourself { #self-check }

1. Which jobs start first, and why?
2. The tests on 3.13 failed. What happens to `docker`, `postgres`, `publish`?
3. Why is `mypy` a separate job and not a step in `tests`?
4. What happens to a job without `timeout-minutes` if a test hangs?

??? success "Answers"
    1. `tests` (both versions), `min-versions`, `postgres`, `types`, `supply-chain`: they have no `needs`.
    2. `docker` is `skipped` (it waits for `tests`), `postgres` runs to the end (it does not depend on `tests`), `publish` is `skipped`.
    3. A separate cause is a separate line in the PR; and it runs in parallel with the tests, not after them (otherwise the chain to `docker` would get longer).
    4. It occupies a runner for up to six hours (the GitHub limit), and the PR waits for the result all that time.

**Next:** [GitHub Actions: Push a Docker Image to ghcr, Secrets](permissions_and_publish.md).

**Official documentation:** [GitHub Actions: Workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax): `on`, `jobs`, `needs`, `permissions`.
