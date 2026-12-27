---
title: "GitHub Actions Not Running on Pull Request: Triggers"
description: "When a GitHub Actions workflow runs: pull_request and push, what branches means, the paths filter, concurrency for old runs and a check by script."
---

# GitHub Actions Not Running on Pull Request: Triggers

**In short.** The `on` section says when to run a workflow. If it does not start on a PR, check the filters: `branches` means the branch **into which** you merge, and `paths` skips the run when the changed files do not match. To make a new push cancel the previous run, add `concurrency`.

> Step 12 · chapter 1 of 4. Code: [`.github/workflows/news_hub.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/news_hub.yml), the `on`, `concurrency`, `env`, `defaults` blocks.
> Theory: [Part X. Docker and CI/CD](../../10_docker_and_ci/README.md). Examples to run: [`examples/ci_cd/ci_by_hand.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/ci_by_hand.py), [`examples/ci_cd/triggers.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/triggers.py).

> **What you will take away from this chapter.** First you will run the checks "by hand" with plain Python and see what exactly CI automates. Then you will find out what a GitHub Actions workflow consists of and set **when** it starts: on every PR that concerns the project, into any branch, without extra repeats and without outdated runs. And you will check the triggers not by trust but with a script that reads the YAML files themselves.

## The task { #task }

The project has 609 tests, `mypy --strict`, image tests and a stack smoke test. You change one function in the parser, "it is a trifle", push, and run nothing. A colleague merges your PR because "it is just one line". The next morning the News Hub feed shows links that lead nowhere.

We need a machine that runs the checks itself. And the first question for it is not "what to check" but **"when"**:

- on **every** PR that changes `steps/12_ci_cd`, whatever branch that PR targets;
- not start when only the book or another step changed;
- check every commit **once**, and not keep an outdated run on a runner when the PR already has a new commit.

??? question "Think: which is worse, a PR with a red CI cross or a PR with no CI check at all?"
    The second. A red cross is visible: it will be fixed, and such a PR is hard to merge. A missing check is not visible: the PR has neither a check mark nor a cross, and the page looks like "everything is fine". Such a PR gets merged, and nobody notices that CI did not run. Further in this chapter you will see how easy it is to get such silence with one line in the triggers.

## The idea: a check at every boarding gate { #idea }

Imagine an airport. Security control must be on **every** way to a plane. If it is set up only at gate A, the passengers of gate B board without a check. And nobody notices: no problems are visible, because nobody looks for them.

In GitHub Actions:

- **an event** (`on`) is "a passenger is going to board": a PR, a push, a manual start;
- **filters** (`branches`, `paths`) are "at which gates there is control";
- **the workflow** is the control itself: a set of checks, the same for everyone;
- **`concurrency`** is "the passenger changed their mind and queued again: cancel the old check".

## First, CI by hand { #plain-python }

What does CI do when it starts? The same thing you can do yourself: run the checks from the project folder one after another and stop at the first one that fails. The script [`ci_by_hand.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/ci_by_hand.py) is "one job" on the standard library (the strings in it are in Ukrainian: "fast tests", "all tests", "types", "stopping: the next checks were not run", "all green"):

```python title="examples/ci_cd/ci_by_hand.py (the main part)"
CHECKS = [
    ("швидкі тести", [sys.executable, "-m", "pytest", "-m", "unit", "-q", "-p", "no:cacheprovider"]),
    ("усі тести", [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]),
    ("типи", [sys.executable, "-m", "mypy", "--strict", "--no-incremental", "news_hub"]),
]
...
for name, cmd in CHECKS:
    done = subprocess.run(cmd, cwd=step, capture_output=True, text=True, check=False)
    ...
    if done.returncode != 0:
        print("зупинка: наступні перевірки не запускались")
        sys.exit(done.returncode)
print("усе зелене")
```

```text
$ python examples/ci_cd/ci_by_hand.py steps/12_ci_cd
✓ швидкі тести  код 0    7.1 с  321 passed, 296 deselected in 4.37s
✓ усі тести     код 0   46.2 с  609 passed, 8 deselected in 42.75s
✓ типи          код 0   14.1 с  Success: no issues found in 43 source files
усе зелене
```

And now the "trifle". With `--break` the script copies the step into a temporary folder and changes one line of the parser there: relative links are no longer turned into full ones.

```text
$ python examples/ci_cd/ci_by_hand.py steps/12_ci_cd --break
зміна в копії: news_hub/parser.py — `return href if href.startswith("http") else BASE_URL + href` → `return href`
✗ швидкі тести  код 1    8.5 с  3 failed, 318 passed, 296 deselected in 5.39s
зупинка: наступні перевірки не запускались
$ echo $?
1
```

The line `зміна в копії` means "the change in the copy"; `код` means "exit code", `с` means seconds.

??? question "Think: the script works. What hurts in it as a “checking system” of a team of several people?"
    You have to **not forget to run it**. It runs on your Python and your package versions, not on the ones the project promises. Only you see the result: it is not in the PR, and the person who merges has to take your word. It takes more than a minute, one check after another, although some checks are independent. And it does not check PostgreSQL, the image, or the stack behind nginx.

    GitHub Actions takes exactly these commands and runs them itself, on clean machines, on every change, in parallel, and shows the result in the PR. There is no new checking logic in the YAML, only "when" and "where".

The script rests on one rule that all of CI stands on: **a step is green when the command finished with exit code `0`**. It is the same contract as `set -e` in `scripts/smoke.sh` and `backup.sh` (step 11); `крок 1` and `крок 2` below mean "step 1" and "step 2":

```bash
bash -c 'set -euo pipefail; echo "крок 1"; false; echo "крок 2"'; echo "код виходу: $?"
```

```text
крок 1
код виходу: 1
```

`крок 2` was not printed: the first command with a non-zero code stopped the script (`код виходу` means "exit code"). It is the same in a job: a step with a code other than `0` is red, and the next steps do not run.

## Anatomy of a workflow { #anatomy }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    E["event: push, pull_request,<br>workflow_dispatch"]
    F{"on: branches, paths —<br>start?"}
    N["workflow does not start:<br>the PR has no check"]
    W["workflow = jobs"]
    J1["job: a separate clean VM<br>runs-on: ubuntu-latest"]
    S1["services: containers<br>next to the job"]
    ST["steps one by one: uses (a ready action)<br>or run (a command)"]
    R{"step exit code<br>= 0?"}
    OK["job is green"]
    BAD["job is red,<br>next steps do not run"]
    E --> F
    F -- "yes" --> W --> J1 --> ST --> R
    F -- "no" --> N
    S1 -.-> J1
    R -- "yes, all steps" --> OK
    R -- "no" --> BAD

    class E,W,J1,S1,ST step
    class F,R decision
    class OK success
    class BAD error
    class N warning
```

Let us read the diagram from top to bottom.

A **workflow** is a file `.github/workflows/*.yml` in the repository root. Ours is `news_hub.yml`, named `news_hub — CI/CD`. GitHub looks for workflows only in this folder, so the file does not lie in `steps/12_ci_cd`.

An **event** (`on`) is what starts a workflow: `push`, `pull_request`, `workflow_dispatch` (a button). The `branches` and `paths` filters decide whether to start on this event.

A **job** is a set of steps on a separate **clean virtual machine** (a runner). Jobs run in parallel unless there is `needs`. Ours are: `tests`, `min-versions`, `postgres`, `types`, `supply-chain`, `docker`, `publish`.

A **step** is either `uses: action@version` (a ready action from the Marketplace, for example `actions/checkout@v5`) or `run: command` (`run: pytest -q`). The steps of one job run one after another.

**Services** are containers next to the job, available at `localhost:port`. Ours are PostgreSQL 16 and Redis 7 in the `postgres` job.

A **matrix** is one job in several variants: `python: ["3.11", "3.13"]` gives two runs of `tests`.

**Secrets and `GITHUB_TOKEN`** are the repository secrets and the temporary token of a run; `secrets.GITHUB_TOKEN` is used by `publish` ([chapter 4](permissions_and_publish.md#permissions)).

## The start: the workflow of the Django book { #start }

The base of the workflow is `.github/workflows/django-tests.yml` from the [Django book](https://nikoriak.dev/notes_chat_app/en/) (a comment in the first line of `news_hub.yml` says so). Shortened:

```yaml title="notes_chat_app/.github/workflows/django-tests.yml (shortened)"
on:
  push:
    branches: [ main, master ]
    paths: ['notes_app/**', 'notes_project/**', 'templates/**', 'static/**', 'requirements.txt', ...]
  pull_request:
    branches: [ main, master ]
    paths: [ ... ]
  workflow_dispatch:

jobs:
  unit-and-integration:
    runs-on: ubuntu-latest
    services:
      db:
        image: postgres:16-alpine
        env: {POSTGRES_DB: notes_db, POSTGRES_USER: notes_user, POSTGRES_PASSWORD: notes_pass}
        ports: [5432:5432]
        options: --health-cmd pg_isready ...
    env:
      DATABASE_URL: postgres://notes_user:notes_pass@localhost:5432/notes_db
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: "3.12"}
      - uses: actions/cache@v4
        with: {path: ~/.cache/pip, key: ...}
      - run: pip install -r requirements.txt
      - run: python manage.py check
      - run: |
          python manage.py test \
            notes_app.tests.test_models \
            notes_app.tests.test_services \
            ...
      - run: |
          coverage run manage.py test notes_app.tests.test_models ...
          coverage report --show-missing
  selenium-e2e:
    needs: unit-and-integration
    services:
      selenium: {image: "selenium/standalone-chrome:latest", ...}
```

A lot here is already right, and we keep it:

- PostgreSQL as `services` with a healthcheck: the tests run on the same database as in production;
- `paths`: the workflow does not start when files unrelated to the project changed;
- the pip cache, `workflow_dispatch` (the "Run workflow" button), `needs`: slow E2E only after the fast tests;
- a configuration check (`manage.py check`) before the tests.

And the triggers, the hand-written list of tests, the double run for coverage and the lack of `permissions` we change. Triggers are here, the rest is in the [next chapters](what_to_check.md#test-list).

## Change 1. `pull_request` without `branches` { #pull-request }

```yaml
  pull_request:
    branches: [ main, master ]
```

??? question "Think: `branches: [main, master]` in `pull_request`. Which branch is meant here, the one the PR comes from or the one it goes into?"
    The one the PR is to be merged **into** (the base). The branch the PR came from (the head) is not checked by this filter. So this workflow does not start at all for a PR into any branch other than `main` and `master`.

When one piece of work continues another one that is not merged yet, the PR is opened not into `main` but into the branch of the previous PR. On such a PR this workflow **will not start at all**, and there will be no red cross, because there will be no check either.

!!! warning "A missing check looks like success"
    A red status is visible: it will be fixed. A missing status in a PR without required checks looks like "everything is fine": the PR is merged, and nobody notices that CI did not run.

In `news_hub.yml` there is no `branches` in `pull_request` (the comment says: "without branches: a PR into any branch, including a PR on top of another PR"):

```yaml title=".github/workflows/news_hub.yml"
on:
  push:
    branches: [main]
    paths:
      - 'steps/12_ci_cd/**'
      - '.github/workflows/news_hub.yml'
      - '.gitleaks.toml'
  pull_request:                      # without branches: a PR into any branch (including a PR on top of another PR)
    paths:
      - 'steps/12_ci_cd/**'
      - '.github/workflows/news_hub.yml'
      - '.gitleaks.toml'
  workflow_dispatch:
```

## Change 2. `push` only into `main` { #push }

The other half is `push`. If `push` has no branch restriction, every commit in a PR branch is checked **twice**: on the `push` event (into the branch) and on the `pull_request` event (in the PR). Runner minutes double, and the PR needs only one status.

So `push` is only for `main`: these are commits that are already merged, and publishing the image comes exactly from there ([chapter 4](permissions_and_publish.md#publish)). PR branches are checked by `pull_request`.

`workflow_dispatch` is the **Run workflow** button in the Actions tab: a manual start, for example after a runner failure, without a new commit.

## Change 3. `paths`, including the workflow itself { #paths }

`paths` in `news_hub.yml` is three patterns: everything in the step folder, **the workflow file itself** and `.gitleaks.toml` in the root.

??? question "Think: why is `.github/workflows/news_hub.yml` itself in `paths`? It is not application code."
    Because it is the code of the **checks**. If you changed the workflow, you have to check that it works. Without this pattern a PR that changes only the YAML (for example, breaks an indent or removes the step with tests) would not start any run, and the broken workflow would reach `main` unnoticed. The same with `.gitleaks.toml`: a wider allowlist of the secret scanner must go through the `supply-chain` job ([chapter 2](what_to_check.md#supply-chain)), like any other change of the rules.

Other steps and the book do not concern this workflow: they are checked by [`steps.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/steps.yml) (the pattern `steps/**`) and [`docs.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/docs.yml) (`docs/**`, `mkdocs.yml`, only on `push`).

## The result: which workflows will start { #result }

So as not to guess, the triggers can be read as data. The script [`triggers.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/triggers.py) takes the three files from `.github/workflows/`, checks `on` → `branches` → `paths` for each case (event, branch, changed file) and prints whether the workflow starts. The patterns are simplified (`**` is anything, `*` is within one folder), which is enough for these files.

```python title="examples/ci_cd/triggers.py"
import re
import sys
from pathlib import Path

import yaml


def glob(pattern: str) -> re.Pattern[str]:
    rx = re.escape(pattern).replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
    return re.compile(rx + "$")


def runs(wf: dict, event: str, branch: str, files: list[str]) -> bool:
    on = wf.get("on", wf.get(True))          # PyYAML reads the key `on` as True
    if event not in on:
        return False
    rule = on[event] or {}
    if "branches" in rule and branch not in rule["branches"]:
        return False
    if "paths" in rule and not any(glob(p).match(f) for p in rule["paths"] for f in files):
        return False
    return True


workflows = {p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(Path(sys.argv[1]).glob("*.yml"))}
cases = [
    ("pull_request", "main", ["steps/12_ci_cd/news_hub/api.py"]),
    ("pull_request", "feature-a", ["steps/12_ci_cd/news_hub/api.py"]),
    ("pull_request", "main", ["steps/11_compose_deploy/README.md"]),
    ("pull_request", "main", ["docs/tutorials/12_ci_cd/index.md"]),
    ("pull_request", "main", [".github/workflows/news_hub.yml"]),
    ("push", "feature-a", ["steps/12_ci_cd/news_hub/api.py"]),
    ("push", "main", ["steps/12_ci_cd/news_hub/api.py"]),
    ("push", "main", ["docs/tutorials/12_ci_cd/index.md"]),
]
print(f"{'подія':<13} {'гілка':<10} {'змінено':<34} " + " ".join(f"{n:<9}" for n in workflows))
for event, branch, files in cases:
    marks = " ".join(f"{'так' if runs(wf, event, branch, files) else 'ні':<9}" for wf in workflows.values())
    print(f"{event:<13} {branch:<10} {files[0]:<34} {marks}")
```

```text
$ python examples/ci_cd/triggers.py .github/workflows
подія         гілка      змінено                            docs      news_hub  steps
pull_request  main       steps/12_ci_cd/news_hub/api.py     ні        так       так
pull_request  feature-a  steps/12_ci_cd/news_hub/api.py     ні        так       так
pull_request  main       steps/11_compose_deploy/README.md  ні        ні        так
pull_request  main       docs/tutorials/12_ci_cd/index.md   ні        ні        ні
pull_request  main       .github/workflows/news_hub.yml     ні        так       ні
push          feature-a  steps/12_ci_cd/news_hub/api.py     ні        ні        ні
push          main       steps/12_ci_cd/news_hub/api.py     ні        так       так
push          main       docs/tutorials/12_ci_cd/index.md   так       ні        ні
```

In the output, the columns `подія`, `гілка`, `змінено` mean "event", "branch", "changed"; `так` is "yes" and `ні` is "no".

For `pull_request` the "branch" is the base, where the PR is merged into.

- Row 2: a PR on top of another PR (base `feature-a`) is checked the same way as a PR into `main`.
- Row 6: a push into a PR branch starts nothing by itself: the check is given by the `pull_request` event, one run per commit.
- Row 4: a change only in the book starts no tests; the book is built by `docs.yml` after a push into `main`.

The same with the trigger of the Django book: we put `branches: [main]` back into `pull_request` of a copy of `news_hub.yml` (`<папка з копією>` means "folder with the copy"):

```text
$ python examples/ci_cd/triggers.py <папка з копією>
подія         гілка      змінено                            news_hub
pull_request  main       steps/12_ci_cd/news_hub/api.py     так
pull_request  feature-a  steps/12_ci_cd/news_hub/api.py     ні
```

A PR into `feature-a` would be left without a check: the very silence this page started with.

!!! note "`paths` and required checks"
    If the check `news_hub — CI/CD` is marked as required in the branch settings (branch protection, required checks) and a PR changes only `docs/`, the workflow does not start because of `paths`, and the required check stays in the "pending" state, so the PR cannot be merged. Make required only those checks that run on every PR, or remove `paths` from such workflows.

## Change 4. `concurrency`: an outdated run is cancelled { #concurrency }

```yaml
concurrency:                         # a new push to the same PR cancels the previous run
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true
```

The group is the workflow name plus `ref`: for a PR it is `refs/pull/<номер>/merge` (`<номер>` is the PR number), for a push into `main` it is `refs/heads/main`. If a new run arrives while one is in progress in the group, the old one is cancelled: nobody needs the result for a commit that is no longer at the top of the PR.

??? question "Think: you made three pushes to a PR in two minutes. How many runs will reach the end?"
    One, for the last commit. The first is cancelled when the second arrives, the second when the third arrives. Runners do not spend 10 minutes each on commits that nobody will merge.

!!! warning "The same group for `main` too"
    The key is the same for a push into `main` as well. Two merges in a row, and the first run is cancelled together with its `publish`; the image is published by the second run, from the newer commit. For `latest` this is what you want. If every commit of `main` must get its own `sha-…` image, cancel only for PRs: `cancel-in-progress: ${{ github.event_name == 'pull_request' }}`.

## Change 5. One folder, one line { #working-directory }

The workflow lies in the repository root, and the project in `steps/12_ci_cd`. So as not to write `cd steps/12_ci_cd && …` in every step (and forget it in one of them):

```yaml
env:
  PROJECT: steps/12_ci_cd

defaults:
  run:
    working-directory: steps/12_ci_cd
```

- `defaults.run.working-directory` applies to all `run:`: `pip install -r requirements-dev.txt`, `pytest`, `./scripts/smoke.sh` run in the step folder.
- `env.PROJECT` is for the `with:` of actions, which `working-directory` does not affect: `cache-dependency-path: ${{ env.PROJECT }}/requirements*.txt` (the pip cache key is taken from the step's dependency files) and `context: ${{ env.PROJECT }}` in the image build.

## The rule { #rule }

!!! tip "Rule"
    `pull_request` without `branches`, with `paths`, and the workflow file itself in `paths`. `push` only for `main`, from where publishing goes. `concurrency` cancels outdated runs. A missing run is more dangerous than a red one: it looks like success.

## Summary { #summary }

- CI runs the same commands that you run by hand; there is one contract: exit code `0` means "green".
- A workflow is a file in `.github/workflows/`; a job is a separate clean VM; a step is `uses` or `run`.
- `branches` in `pull_request` is the base of the PR. Without `branches`, PRs into any branch are checked, including a PR on top of a PR.
- `push` only for `main`: one run per PR commit, and publishing only from merged code.
- `paths` includes the workflow itself and `.gitleaks.toml`; `concurrency` cancels outdated runs.
- Triggers can be checked with a script that reads the YAML instead of guessing.

## Check yourself { #self-check }

1. A PR is opened into the branch `feature-a`. Will `news_hub.yml` start? And a workflow with `pull_request: branches: [main]`?
2. Why is `push` limited to the `main` branch?
3. A PR changes only `.github/workflows/news_hub.yml`. Which workflows will start?
4. What does `concurrency` with `cancel-in-progress: true` do?

??? success "Answers"
    1. `news_hub.yml`: yes (row 2 of the table). With `branches: [main]`: no, the base of the PR is `feature-a`, and the PR will have no check at all.
    2. Without it every commit of a PR branch would be checked twice (push and pull_request). And publishing the image goes from `main`.
    3. Only `news_hub.yml` (row 5): the workflow itself is in its `paths`. `steps.yml` and `docs.yml` will not.
    4. A new run in the same group (workflow + ref) cancels the previous one that has not finished yet.

**Next:** [GitHub Actions pytest: Python Matrix, Postgres Service](what_to_check.md).

**Official documentation:** [GitHub Actions: Events](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows): when it runs.
