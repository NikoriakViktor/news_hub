---
title: "GitHub Actions: Push a Docker Image to ghcr, Secrets"
description: "How to pass secrets safely in GitHub Actions and push a Docker image to ghcr.io: GITHUB_TOKEN permissions, add-mask, sha and latest tags."
---

# GitHub Actions: Push a Docker Image to ghcr, Secrets

**In short.** Keep passwords in Settings → Secrets, not in the workflow file. Publishing to `ghcr.io` needs no separate key: `GITHUB_TOKEN` with the `packages: write` permission is enough, and only in one job. Tag the image with the commit, and it is easy to go back to the previous version.

> Step 12 · chapter 4 of 4. Code: [`.github/workflows/news_hub.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/news_hub.yml): `permissions`, the `docker` job (the step whose name starts with `.env для smoke`, "`.env` for smoke"), the `publish` job; [`scripts/make_env.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/scripts/make_env.py).
> Theory: [Part X. Docker and CI/CD](../../10_docker_and_ci/README.md), [Part VIII. Security](../../08_security/README.md). Example to run: [`examples/ci_cd/github_env.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/github_env.sh).

> **What you will take away from this chapter.** You will limit the permissions of the run token to the smallest needed and find out why only one job has the right to write. You will pass a password between the steps of a job so that it does not appear in the log. And you will publish an image to a registry with a commit tag, and then decide whether to deploy automatically.

## The task { #task }

The workflow runs code from a PR, that is, code nobody has checked yet. It must:

- get only the repository permissions it needs, and write to the image registry only from `main`;
- have the admin password for the smoke test but not show it in the run log (everyone can see the Actions logs of a public repository);
- keep no real secret in the workflow file;
- publish the image from `main` so that on any server you can see which commit it is from.

??? question "Think: who is the author of the code that CI runs on a PR?"
    Anyone who opened the PR, including a stranger from a fork. Their `conftest.py`, their `smoke.sh`, their changes to the workflow run on a runner with the token of your repository. So CI is designed as if the code in a PR could be hostile: the fewest permissions, no real secrets, publishing only from merged `main`.

## The idea: passes in a business center { #idea }

A visitor of a business center gets a temporary pass: it works for one day and opens only the needed floor. The guard does not give them the key to all doors "just in case". A courier taking goods to the warehouse gets a warehouse pass, and only the courier. And the safe code is not written on the board in the lobby: it is known by those who need it, and it does not appear on the board even if someone reads it aloud.

In CI:

- **`GITHUB_TOKEN`** is the temporary pass of a run; **`permissions`** say which doors it opens;
- **`packages: write` only for `publish`** is a warehouse pass for the courier only;
- **Secrets and `::add-mask::`** are the safe code that is not visible in the log;
- **the `sha-…` tag** is the waybill for every delivery: what exactly and from which commit.

## `GITHUB_TOKEN` permissions { #permissions }

Every run gets a temporary token `GITHUB_TOKEN`: `actions/checkout` reads the code with it, and it can write comments, tags, packages. Without a `permissions` block its permissions are set by the repository settings; in older repositories that is write access to the whole repository. The workflow of the Django book ([chapter 1](triggers.md#start)) does not have this block.

In `news_hub.yml` there is the smallest needed set for the whole workflow and a separate permission for one job:

```yaml title=".github/workflows/news_hub.yml"
permissions:
  contents: read                     # the smallest needed; publishing the image has a separate permission below

jobs:
  ...
  publish:
    permissions:
      contents: read
      packages: write                # only for this job and only on a push to main
```

- `contents: read`: tests, mypy and smoke only read the code. Even if code in a PR tries to write to the repository on behalf of the token, it has no permission to.
- `permissions` at job level **replaces** the workflow block rather than adding to it: everything not named becomes `none`. That is why `contents: read` is repeated in `publish`: without it `actions/checkout` could not read the code.
- `packages: write` is only for `publish`, and it itself runs only on a push to `main` (`if:`, [chapter 3](order_and_parallel.md#needs)). Code from a PR cannot reach this permission.

??? question "Think: why did `contents: read` have to be repeated in `publish`, although it is already there at workflow level?"
    Because a job's `permissions` are not added to the workflow block, they **replace** it. Name only `packages: write` in a job, and `contents` becomes `none`: `actions/checkout` could not read the code. This behavior is intentional: a job's permissions are fully visible in one place, without combining two blocks.

For comparison, [`docs.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/docs.yml) has `contents: write`: `mkdocs gh-deploy` pushes the built site to the `gh-pages` branch. The permission is needed and given on purpose; it also runs only on a push to `main`.

## Secrets in CI { #secrets }

**The passwords of the test database are not a secret.** `POSTGRES_PASSWORD: news` in `services` is written right in the file: the database lives for a few minutes on a throwaway machine and is not reachable from outside. A comment in the file says so explicitly.

**The admin password for smoke** is generated for every run and masked (the step name means "`.env` for smoke: random secrets, the admin password is masked in the log"):

```yaml title="news_hub.yml → job docker"
      - name: .env для smoke — випадкові секрети, пароль адміна замасковано в журналі
        run: |
          password="$(openssl rand -hex 16)"
          echo "::add-mask::$password"
          echo "ADMIN_PASSWORD=$password" >> "$GITHUB_ENV"
          ADMIN_PASSWORD="$password" HTTP_PORT=8080 python scripts/make_env.py
      - name: smoke — увесь стек через nginx (крок 11)
        run: ./scripts/smoke.sh
```

| Line | What it does |
|---|---|
| `openssl rand -hex 16` | 32 random hex characters; the new password is neither in git nor in previous runs |
| `::add-mask::$password` | a command for the runner: from then on in the log of this job the value is replaced with `***`, even if some command prints it |
| `>> "$GITHUB_ENV"` | a variable for the **following** steps of the job: each `run:` is a separate shell, and otherwise `smoke.sh` would not see `ADMIN_PASSWORD` |
| `make_env.py` | only the bcrypt hash of the password goes into `.env` (`ADMIN_PASSWORD_HASH='$2b$12$…'`), plus random `POSTGRES_PASSWORD` and `JWT_SECRET`; the file has permissions `0600` |

Why not just `export ADMIN_PASSWORD=…`? Each `run:` is a separate bash process, and `export` lives only until the end of its process. Between steps the runner reads the file that `$GITHUB_ENV` points to and adds its lines to the environment of the following steps. A model of this is [`github_env.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/github_env.sh): two `bash -c` calls and a function that, like the runner, puts in the lines from the file:

```text
$ bash examples/ci_cd/github_env.sh
--- спроба 1: export у кроці 1
крок 2 бачить: <порожньо>
--- спроба 2: рядок у $GITHUB_ENV
крок 2 бачить: demo-only-2
```

In this output, `спроба 1: export у кроці 1` means "attempt 1: export in step 1", `крок 2 бачить: <порожньо>` means "step 2 sees: (empty)", and `спроба 2: рядок у $GITHUB_ENV` means "attempt 2: a line in `$GITHUB_ENV`".

??? question "Think: why does `::add-mask::` stand **before** `>> $GITHUB_ENV` and not after?"
    The mask works from the moment the runner has read that line, and only on later output. If some command printed the password earlier (even by accident, like `set -x`), it would already be in the log as plain text. That is why the mask is set right after the value is generated, before any use of it.

`make_env.py` prints the admin password only when it generated it itself (the messages mean "admin password: …" and "created …"):

```python title="scripts/make_env.py (fragment)"
    password = os.environ.get("ADMIN_PASSWORD") or secrets.token_urlsafe(16)
    ...
    if "ADMIN_PASSWORD" not in os.environ:
        print(f"пароль адміна: {password}")
    print(f"створено {target}")
```

In CI the password comes from a variable and does not get into the log even before the mask. Locally (a Linux copy of the step, 2026-12-16):

```text
$ ADMIN_PASSWORD="$password" HTTP_PORT=18082 python scripts/make_env.py
створено …/s12/.env
$ ls -l .env
-rw------- … .env
$ python scripts/make_env.py
…/s12/.env уже є — не чіпаю
$ echo $?
1
```

Here `створено` means "created" and `уже є — не чіпаю` means "already exists, leaving it alone". The permissions `-rw-------` are the same `chmod 600` as on the server in step 11 ([Deployment](../11_compose_deploy/deploy.md#server)). Refusing to overwrite an existing `.env` protects against one command replacing the real secrets of a server with random ones.

**Real secrets** (the LLM key, the bot token, the server SSH key) live only in **Settings → Secrets and variables → Actions** and reach the workflow through `${{ secrets.ІМ'Я }}` (`ІМ'Я` is the secret's name); GitHub masks them in logs by itself. There are none in `news_hub.yml`: the tests work with FakeLLM and the Telegram twin, and real model calls are only `pytest -m llm` (step 7), which does not run in CI. Secrets are not passed to a PR from a fork, otherwise someone else's code in the PR could read them.

## CD: the image in `ghcr.io` { #publish }

Until now CI only **checked** (continuous integration). Now it also **delivers** (continuous delivery): after a merge into `main`, a ready, checked image appears in the registry, from where any server can take it. After a merge into `main` the image of this commit is published to GitHub Container Registry:

```yaml title="news_hub.yml → job publish"
  publish:
    name: публікація образу в ghcr.io
    needs: [tests, min-versions, postgres, types, supply-chain, docker]
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    timeout-minutes: 15
    permissions:
      contents: read
      packages: write                # only for this job and only on a push to main
    steps:
      - uses: actions/checkout@v5
      - uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}   # the temporary token of the run, not a personal one
      - id: meta
        uses: docker/metadata-action@v5            # image names are lowercase (a registry requirement)
        with:
          # <owner>/<repository>/news_hub: a ghcr.io package belongs to the repository that created it first,
          # so in forks every repository publishes its own image
          images: ghcr.io/${{ github.repository }}/news_hub
          tags: |
            type=sha
            type=raw,value=latest
      - uses: docker/build-push-action@v6
        with:
          context: ${{ env.PROJECT }}
          push: true
          tags: ${{ steps.meta.outputs.tags }}
          labels: ${{ steps.meta.outputs.labels }}
```

| Step | What it does |
|---|---|
| `docker/login-action` | logs in to `ghcr.io` with the temporary `GITHUB_TOKEN` (with `packages: write`), not a personal token: it lives only during the run |
| `docker/metadata-action` | the image name and tags: `sha-<short commit hash>` and `latest`, plus OCI labels (source, commit) |
| `docker/build-push-action` | builds the `Dockerfile` from `steps/12_ci_cd` and pushes both tags |

??? question "Think: `news_hub:latest` runs on the server. A colleague asks: “is the fix from yesterday's PR already there?” How do you find out?"
    From `latest` alone, you cannot: it is overwritten with every merge and says nothing about the commit. That is why a `sha-<commit>` tag is published next to it, and `metadata-action` also writes the commit into the OCI labels of the image (`docker inspect`). Compare the hash with the git history and you know for sure.

- **The `sha-…` tag** answers the question "which version is on the server now?": every image is tied to a commit. `latest` is convenient but says nothing by itself and is overwritten with every merge.
- **Lowercase.** The registry accepts only lowercase names, while the repository owner is `NikoriakViktor`. `metadata-action` converts the name itself: for this repository the image is `ghcr.io/nikoriakviktor/news_hub/news_hub`. The registry would reject `docker push ghcr.io/NikoriakViktor/…`.
- **The same commit but not the same image.** `publish` is a separate machine: it builds the image again from the same commit instead of taking the one built in the `docker` job (that image stayed on another machine). The `Dockerfile` is the same, and so are the packages: since step 12 the image installs `requirements.lock` with `--require-hashes`, the same versions and the same files as in the `docker` job ([chapter 2](what_to_check.md#lock)). But the base image `python:3.12-slim` is a tag that over time points to new builds, so byte for byte it is a different image. To publish **exactly** the checked image, you build it once and pass it on (an artifact or a temporary tag in the registry), which is more complex and not done here.
- On a PR this job is `skipped` ([trace](order_and_parallel.md#trace-pr)). At the time of writing there had been no `publish` runs in this repository yet.

!!! warning "Why the image name contains the repository name"
    A package in ghcr.io **belongs to the repository that published it first**, and the `GITHUB_TOKEN` of another repository has no right to write to it. If the image were called simply `ghcr.io/<власник>/news_hub` (`<власник>` is the owner), then in a second repository of the same owner (a fork, an experimental copy) `publish` would fail with a registry error:

    ```text
    denied: permission_denied: write_package
    ```

    `${{ github.repository }}` in the name gives every repository its own image: `ghcr.io/<власник>/<репозиторій>/news_hub` (owner/repository). The alternative is to give another repository access in the package settings (**Package settings → Manage Actions access → Add Repository → Write**), but then two repositories overwrite the same `latest` tag.

## From push to the registry { #flow }

```mermaid
sequenceDiagram
    participant D as developer
    participant G as GitHub
    participant R as runners (VM)
    participant C as ghcr.io
    participant S as server
    D->>G: git push to the PR branch
    G->>R: pull_request (paths matched): 7 jobs, 8 runs
    R-->>G: job statuses → check mark or cross in the PR
    D->>G: merge into main (after review)
    G->>R: push to main: the same jobs + publish
    R->>C: publish: news_hub:sha-…, :latest
    Note over S: deployment is a separate, deliberate step (step 11)
    S->>S: git pull && docker compose up -d --build --wait
```

The server of step 11 builds the image itself (`build: .` in `docker-compose.yml`), and step 12 did not change that. The image in the registry is a ready artifact: for the server to take it instead of building, `image:` in the server's `docker-compose.yml` has to point to `ghcr.io/…:sha-…`, and then updating is `docker compose pull && docker compose up -d --wait`.

## Deploy automatically? { #auto-deploy }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q0["image from main<br>published"]
    Q1{"does CI check what<br>breaks in production?"}
    Q2{"are database migrations<br>backward compatible?"}
    Q3{"is there a rollback in a minute:<br>the previous image tag?"}
    A["automatic deployment:<br>a deploy job with an SSH secret"]
    M["manual deployment:<br>pull && up -d on the server"]
    F["first, strengthen CI<br>(smoke, PostgreSQL, migrations)"]
    Q0 --> Q1
    Q1 -- "no" --> F
    Q1 -- "yes" --> Q2
    Q2 -- "no" --> M
    Q2 -- "yes" --> Q3
    Q3 -- "yes" --> A
    Q3 -- "no" --> M

    class Q0 step
    class Q1,Q2,Q3 decision
    class A success
    class M step
    class F warning
```

- **Does CI check what breaks?** Without smoke, PostgreSQL and `alembic check`, automatic deployment only delivers a breakage to the server faster.
- **Are the migrations backward compatible?** The `migrate` service (step 11) changes the schema before the new api starts. If the old version of api does not work with the new schema, rolling back the image will not help: you need a backup (`scripts/restore.sh`).
- **A rollback in a minute?** The `sha-…` tags give it: `up -d` with the previous tag.

For `news_hub` in this step deployment is manual, as in step 11. An automatic one would be a separate job after `publish`, with an SSH key in the secrets and `environment: production` (GitHub can require a person's confirmation before this job).

??? question "Think: CI is green, the image is published. Why not deploy it to the server automatically right away?"
    Because a green CI proves only what it checks. If a database migration is incompatible with the old version of api, automatic deployment changes the schema, and rolling back the image no longer brings the database back. Automatic deployment is justified when CI catches what breaks in production, the migrations are backward compatible, and a rollback takes a minute. The diagram above is exactly these three questions.

## The rule { #rule }

!!! tip "Rule"
    `permissions: contents: read` for the whole workflow; the right to write only for the job that needs it, and only on a push to `main`. Real secrets go into Secrets, not into the file; secrets generated during a run get `::add-mask::` right after generation and `$GITHUB_ENV` for the following steps. CD is an image with a commit tag in a registry from `main`; deployment is a separate, deliberate step.

## Summary { #summary }

- `GITHUB_TOKEN` is the temporary token of a run; `permissions` limit it. A job block **replaces** the workflow block.
- `packages: write` is only for `publish`, and it only on a push to `main`: code from a PR has no right to write.
- The smoke password is random for every run, masked with `::add-mask::`, passed to the next steps through `$GITHUB_ENV`; only the hash goes into `.env`, and the file is `0600`.
- Real secrets are in Settings → Secrets; `news_hub.yml` has none, and they are not passed to a PR from a fork.
- `publish`: `ghcr.io/<власник>/<репозиторій>/news_hub` with the tags `sha-…` and `latest`; the name is lowercase.
- Automatic deployment only when CI catches production breakages, the migrations are backward compatible and there is a fast rollback.

## Check yourself { #self-check }

1. What happens if `publish` keeps only `permissions: packages: write`?
2. Why does `export` in one `run:` not work for the next step?
3. Why is `${{ github.repository }}` in the image name?
4. Why does `publish` build the image again instead of taking it from the `docker` job?

??? success "Answers"
    1. `contents` becomes `none`: `actions/checkout` cannot read the code, and the job fails at the first step.
    2. Each `run:` is a separate process; the runner takes the environment of the next step from `$GITHUB_ENV`, not from the previous process.
    3. A ghcr.io package belongs to the repository that published it first; without the repository name a fork or a copy would get `denied: permission_denied: write_package`.
    4. Each job is a separate machine: the image from `docker` stayed there. The packages are the same (a lock with hashes), but the base image may be a newer build, so byte for byte it is a different image.

**Next:** [Checkpoint](checkpoint.md).

**Official documentation:** [GitHub Actions: GITHUB_TOKEN](https://docs.github.com/en/actions/concepts/security/github_token): token permissions; [GitHub Actions: Workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax): `on`, `jobs`, `needs`, `permissions`.
