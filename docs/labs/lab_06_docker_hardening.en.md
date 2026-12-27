---
title: "Docker Hardening for Python: an Image without pip, setuid"
description: "How to harden a Docker image of a Python app: a multi-stage build without pip, no setuid files, code permissions, OCI labels, read-only runs and tests."
---

# Docker Hardening for Python: an Image without pip, setuid { #lab-06 }

**In short.** Leave in the image only what is needed to run. Install the libraries in a separate build stage so that the final image has no `pip`, remove the setuid and setgid bits, and make the code read-only during `COPY`. Fix this with image tests, otherwise the next change brings it all back.

| | |
|---|---|
| Starting point | [step 10](../tutorials/10_docker/index.md) — `steps/10_docker` |
| What it trains | a multi-stage build, file permissions in the image, setuid, OCI labels, `--read-only`; image tests with `pytest -m docker` |
| Difficulty | ★★☆ |
| Estimated time | 2–3 hours (building the image takes a minute or two on every run) |

## Story { #story }

Taras, an honest critic, opens the News Hub image and asks one question: "Imagine that tomorrow somebody finds a hole
in the app and runs commands in the container as `app`. What will they find there?" You answer
confidently: "Nothing terrible, in step 10 we removed root and `.env`". Taras runs a few commands in the container, and
the list turns out long: a package installer, programs that run with root rights, and code that under certain conditions
can be rewritten.

In this lab you will go through this list and remove from the image everything that is needed only for **building**, not for **running**.
And image tests will prove that the removed things do not come back with the next commit.

## Goal { #goal }

**Problem.** The step 10 image no longer contains `.env` or tests, runs not as root, and the user `app` cannot change the code.
But imagine that somebody has found a hole in the app and runs commands in the container as `app`. What will they find there?

- `pip` — any package can be installed from the internet right in the container;
- 11 programs with the setuid or setgid bit (`su`, `passwd`, `mount`, …): they run with the rights of root or of the `shadow` group, and a bug in any
  of them is a way to root;
- if the image is built from a working copy on NTFS (WSL, `/mnt/c/...`), all files have the permissions `rwxrwxrwx`, so
  `app` **can** rewrite the code. The step 10 test `test_runs_as_non_root_and_cannot_change_code` is red in such a copy;
- there is not a single label showing from which repository and which version this image comes.

**Change.** A multi-stage build without `pip` in the final image, the setuid/setgid bits removed, the code permissions set during
`COPY`, OCI labels with the version as a build argument.

**Result.** A new image test file `tests/docker/test_hardening.py` (5 tests) and all step 10 tests are green.

**Rule.** A production image holds only what is needed to **run**. Tools for installing and raising rights
belong to the build stage, and the permissions of the code must not depend on the machine the image was built on.

## Where we start { #start }

```bash
cp -r steps/10_docker lab_06 && cd lab_06
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q
```

```text
606 passed, 8 deselected in 42.19s
```

You need Docker: the tests of this lab are `pytest -m docker`, they build and run a real image.

Before working, look at what is already in the step 10 image (`docker build -t news_hub:10 .`):

```text
$ docker run --rm news_hub:10 pip --version
pip 25.0.1 from /usr/local/lib/python3.12/site-packages/pip (python 3.12)
```

## Requirements { #requirements }

1. **No package installer.** In the final image `python -m pip` ends with an error, and `pip` and `pip3` are absent
   from `PATH`. Dependencies are installed in a separate build stage.
2. **No setuid/setgid.** `find / -xdev -type f -perm /6000` finds nothing in the image.
3. **The code is read-only whatever the permissions on the build machine.** Nobody except the owner root can write into `/app`
   (`find /app -perm /022` is empty), even if in the working copy all files have the permissions `777`.
4. **OCI labels:** `org.opencontainers.image.title=news_hub`,
   `org.opencontainers.image.source=https://github.com/NikoriakViktor/news_hub`,
   `org.opencontainers.image.version` from the build argument `APP_VERSION` (default `dev`).
5. **Works with `--read-only`:** migrations and the server start with a read-only root file system,
   with the volume `/data` and `--tmpfs /tmp`.
6. Everything from step 10 stays: the user `10001`, `HEALTHCHECK`, a correct stop, `alembic upgrade head` on a volume.
   We do not change `tests/docker/test_image.py`.

## Acceptance criteria { #acceptance }

Put the file into `tests/docker/test_hardening.py`. It takes `docker()`, `docker_available()` and `PROJECT` from
`tests/docker/test_image.py` and builds the image from a copy of the project where all files have the permissions `777`, that is, the way Linux
sees them on NTFS.

```python title="tests/docker/test_hardening.py"
"""Lab 6: an image in which a hacked process has nothing to use. pytest -m docker tests/docker/test_hardening.py"""
import json
import shutil
import time
import uuid
from collections.abc import Iterator

import pytest

from tests.docker.test_image import PROJECT, docker, docker_available

pytestmark = pytest.mark.skipif(not docker_available(), reason="немає Docker")

VERSION = "9.9.9-lab"


@pytest.fixture(scope="module")
def image(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """A build from a copy where all files are rwxrwxrwx — this is how Linux sees them in a working copy on NTFS (WSL, /mnt/c)."""
    context = tmp_path_factory.mktemp("context")
    shutil.copytree(PROJECT, context, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(".venv", "__pycache__", ".mypy_cache", ".pytest_cache"))
    for path in [context, *context.rglob("*")]:
        path.chmod(0o777)
    tag = f"news_hub-hardening:{uuid.uuid4().hex[:8]}"
    docker("build", "--build-arg", f"APP_VERSION={VERSION}", "-t", tag, str(context))
    yield tag
    docker("rmi", "-f", tag, check=False)


def run(image: str, *command: str, user: str = "") -> tuple[int, str]:
    as_user = ["--user", user] if user else []
    result = docker("run", "--rm", *as_user, image, *command, check=False)
    return result.returncode, (result.stdout + result.stderr).strip()


def test_no_package_installer_in_the_image(image: str) -> None:
    code, output = run(image, "python", "-m", "pip", "--version")
    assert code != 0, f"pip є в образі: {output}"
    code, output = run(image, "sh", "-c", "command -v pip pip3 || true")
    assert output == "", f"pip на PATH: {output}"


def test_no_setuid_or_setgid_binaries(image: str) -> None:
    # root so that find sees all folders; we check file permissions, not the user the app runs as
    code, output = run(image, "find", "/", "-xdev", "-type", "f", "-perm", "/6000", user="0")
    assert code == 0 and output == "", f"файли з setuid/setgid:\n{output}"


def test_code_is_read_only_whatever_the_host_permissions(image: str) -> None:
    code, output = run(image, "find", "/app", "-perm", "/022")
    assert code == 0 and output == "", f"група чи всі можуть писати:\n{output[:500]}"
    code, _ = run(image, "touch", "/app/news_hub/api.py")
    assert code != 0, "користувач app змінив код"


def test_oci_labels(image: str) -> None:
    labels = json.loads(docker("image", "inspect", "-f", "{{json .Config.Labels}}", image).stdout) or {}
    assert labels.get("org.opencontainers.image.title") == "news_hub", labels
    assert labels.get("org.opencontainers.image.source") == "https://github.com/NikoriakViktor/news_hub", labels
    assert labels.get("org.opencontainers.image.version") == VERSION, labels


def test_app_still_works_on_a_read_only_root(image: str) -> None:
    name, volume = f"news-hub-ro-{uuid.uuid4().hex[:8]}", f"news-hub-ro-{uuid.uuid4().hex[:8]}"
    try:
        migrate = docker("run", "--rm", "--read-only", "-v", f"{volume}:/data", image,
                         "alembic", "upgrade", "head", check=False)
        assert migrate.returncode == 0, migrate.stderr[-2000:]
        docker("run", "-d", "--name", name, "--read-only", "--tmpfs", "/tmp", "-v", f"{volume}:/data",
               "--health-interval=1s", image)
        status, deadline = "", time.monotonic() + 60
        while time.monotonic() < deadline and status not in ("healthy", "unhealthy"):
            time.sleep(1)
            status = docker("inspect", "-f", "{{.State.Health.Status}}", name).stdout.strip()
        assert status == "healthy", docker("logs", name, check=False).stderr[-2000:]
    finally:
        docker("rm", "-f", name, check=False)
        docker("volume", "rm", "-f", volume, check=False)
```

**Before the change** (the step 10 Dockerfile), `pytest -m docker tests/docker/test_hardening.py -q`, shortened:

```text
E       AssertionError: pip є в образі: pip 25.0.1 from /usr/local/lib/python3.12/site-packages/pip (python 3.12)
E       AssertionError: файли з setuid/setgid:
E         /usr/sbin/unix_chkpwd
E         /usr/bin/mount
E         /usr/bin/chage
E         /usr/bin/chfn
E         /usr/bin/chsh
E         /usr/bin/expiry
E         /usr/bin/gpasswd
E         /usr/bin/su
E         /usr/bin/passwd
E         /usr/bin/umount
E         /usr/bin/newgrp
E       AssertionError: група чи всі можуть писати:
E         /app/data
E         /app/data/rbc_news_snapshot.json
E         /app/migrations
E         ...
E       AssertionError: {}
FAILED tests/docker/test_hardening.py::test_no_package_installer_in_the_image
FAILED tests/docker/test_hardening.py::test_no_setuid_or_setgid_binaries - As...
FAILED tests/docker/test_hardening.py::test_code_is_read_only_whatever_the_host_permissions
FAILED tests/docker/test_hardening.py::test_oci_labels - AssertionError: {}
4 failed, 1 passed in 18.14s
```

`test_app_still_works_on_a_read_only_root` is green from the very start: `PYTHONDONTWRITEBYTECODE=1` and the database on the volume
`/data` from step 10 have already removed all writes outside the volume. This test is a **safety net**: it will not let you break this during
the changes in this lab.

**After the change** — all image tests, those of step 10 and the new ones:

```text
$ pytest -m docker -q
...........                                                              [100%]
11 passed, 608 deselected in 107.02s (0:01:47)
$ pytest -q
606 passed, 13 deselected
```

**The lab is done when:**

- [ ] `tests/docker/test_hardening.py` is in the project unchanged, and `pytest -m docker -q` is green: the new 5 tests and the 6
      tests of `test_image.py` from step 10;
- [ ] `pytest -q` (without Docker) is green too;
- [ ] the final image has no `pip`, no files with setuid/setgid and no code that anyone except root can change;
- [ ] you can explain every line of the new `Dockerfile` in the words "why it is needed for the **running** of the app".

## Think before you write code { #think }

??? question "Think: the app runs as `app`, not as root. Why remove `pip` then?"
    `pip` is a tool that can download other people's code from the internet and execute it. It gives a hacked process
    a ready way to install a network scanner, a database client or a miner for itself, even without root (`pip install --target /tmp …`).
    The app never needs `pip` to **run**: the dependencies are installed during the build. Whatever is not needed for
    running only widens the attacker's possibilities in a production image.

??? question "Think: what is setuid and why is `passwd` in the image a risk?"
    The setuid bit tells the kernel: run this program with the rights of its **owner**, not of whoever starts it. The owner of `passwd`,
    `su`, `mount` is root. So any bug in one of these programs is a way from `app` to root. Nobody in a container needs
    to change a password or mount disks, and before the change `find` finds 11 such files (the output above, in the
    [Criteria](#acceptance)). `chmod a-s` removes the bit.

??? question "Think: on your machine the code in `/app` belongs to root. Why can `app` still rewrite it?"
    `COPY` carries file permissions from the build context as they are. On NTFS through WSL Linux sees `777` on all files, that is,
    "anyone can write". The owner is root, but "everybody else" has the write right too. This is exactly what the red
    `test_code_is_read_only_whatever_the_host_permissions` shows before the change:

    ```text
    E       AssertionError: група чи всі можуть писати:
    E         /app/data
    E         /app/data/rbc_news_snapshot.json
    E         /app/migrations
    ```

    The first line of the output means "the group or everyone can write". `COPY --chmod=u=rwX,go=rX` sets the permissions during copying, whatever they were on the build machine.

??? question "Think: after `COPY --chmod=u=rwX,go=rX` the file `api.py` in the image has the permissions `rwxr-xr-x`. Why not `rw-r--r--`?"
    A capital `X` means "execute only for directories and for those files that already have execute". In an NTFS context
    all files have execute (`777`), so `X` keeps it. A manual check on an image built from such a context:

    ```text
    -rwxr-xr-x 1 root root 154862 Dec 16 12:41 /app/news_hub/api.py
    ```

    For security this does not matter: only root can write into the file. What matters is that write for the group and for everyone (`go-w`) is gone. On
    a Linux machine where `api.py` has `644`, the same line will give `rw-r--r--`.

## Hints { #hints }

??? tip "Why not simply `RUN pip uninstall pip` at the end?"
    You can, and `pip` will disappear. But then the dependencies are installed in the same image where the app later runs, and
    everything needed for the build (caches, compilers, if packages without ready wheels appear one day) stays
    in the layers. A separate `builder` stage with `python -m venv /opt/venv` builds the dependencies, and the final stage copies
    the ready `/opt/venv`. The `pip` inside the venv can be removed too: `/opt/venv/bin/pip uninstall -y pip`.

??? tip "Where to look for setuid and why `--user 0` in the test"
    `find / -xdev -type f -perm /6000` — files with the setuid (4000) or setgid (2000) bit; `-xdev` does not go into `/proc`
    and mounted volumes. As `app`, `find` does not see `/root` and other closed folders and returns code 1, so the test
    runs `find` itself as root. The app still runs as `10001`. `chmod a-s` removes the bit.

??? tip "File permissions that come from the build machine"
    `COPY` carries file permissions from the context as they are. On NTFS through WSL Linux sees `777`. Without BuildKit you
    would need a separate `RUN chmod -R go-w /app`, which is one more layer with a copy of all the code. `COPY --chmod=...`
    sets the permissions at once. The symbolic form `u=rwX,go=rX` gives `755` to directories and `644` to files without the execute bit.

??? tip "A version label and the layer cache"
    `ARG APP_VERSION` + `LABEL ...version="${APP_VERSION}"` near `FROM` will force all the following layers to be rebuilt on
    every new version. Put them **at the end** of the Dockerfile: then a version change updates only the metadata.

## Approach to the solution { #solution }

??? success "Approach to the solution"

    ```dockerfile title="Dockerfile (lab 6, main changes)"
    # --- stage 1: building the dependencies. pip is needed only here, it does not go into the final image.
    FROM python:3.12-slim AS builder
    ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
        PIP_ROOT_USER_ACTION=ignore
    RUN python -m venv /opt/venv
    COPY requirements.txt .
    RUN /opt/venv/bin/pip install --no-cache-dir -r requirements.txt \
        && /opt/venv/bin/pip uninstall -y pip

    # --- stage 2: what actually runs.
    FROM python:3.12-slim

    ENV PYTHONDONTWRITEBYTECODE=1 \
        PYTHONUNBUFFERED=1 \
        PATH=/opt/venv/bin:$PATH

    # No package installer and no setuid/setgid: a hacked process has nothing to install and no way to raise its rights.
    RUN python -m pip uninstall -y pip \
        && find / -xdev -type f -perm /6000 -exec chmod a-s {} + \
        && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
        && mkdir /data && chown app /data

    COPY --from=builder /opt/venv /opt/venv

    WORKDIR /app
    # --chmod: the code is read-only whatever permissions the files had on the build machine (NTFS/WSL gives 777)
    COPY --chmod=u=rwX,go=rX . .

    USER app
    ENV DATABASE_URL=sqlite+aiosqlite:////data/news_hub.db
    EXPOSE 8000

    HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
        CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

    # Labels go last: a version change does not invalidate the layers with dependencies and code.
    ARG APP_VERSION=dev
    LABEL org.opencontainers.image.title="news_hub" \
          org.opencontainers.image.source="https://github.com/NikoriakViktor/news_hub" \
          org.opencontainers.image.version="${APP_VERSION}"

    CMD ["uvicorn", "news_hub.api:app", "--host", "0.0.0.0", "--port", "8000"]
    ```

    What is worth noticing:

    - `PATH=/opt/venv/bin:$PATH`: `python`, `uvicorn` and `alembic` come from the venv. `HEALTHCHECK` and `CMD` did not change;
    - the venv is built on the same `python:3.12-slim` as the final stage. The `/opt/venv/bin/python` link leads
      to `/usr/local/bin/python`, and in both stages it is the same interpreter;
    - the image size hardly changed (460 → 461 MB in `docker image ls`): the goal of this lab is fewer possibilities
      for an attacker, not a smaller image.

    A manual check:

    ```bash
    docker build --build-arg APP_VERSION=1.0.0 -t news_hub:hard .
    docker run --rm news_hub:hard sh -c 'ls -la /app/news_hub/api.py; which python uvicorn'
    docker image inspect news_hub:hard -f '{{json .Config.Labels}}'
    ```

    ```text
    -rwxr-xr-x 1 root root 154862 Dec 16 12:41 /app/news_hub/api.py
    /opt/venv/bin/python
    /opt/venv/bin/uvicorn
    {"org.opencontainers.image.source":"https://github.com/NikoriakViktor/news_hub","org.opencontainers.image.title":"news_hub","org.opencontainers.image.version":"1.0.0"}
    ```

## Check it yourself { #self-check }

- [ ] `pytest -m docker -q` is green: both the new tests and `tests/docker/test_image.py` from step 10.
- [ ] You can explain why the step 10 test "the code cannot be changed" is red if the image is built from `/mnt/c/...`, and
      why `COPY --chmod` fixes this without an extra layer.
- [ ] You know what the setuid bit does and why `passwd` with it is a risk in a container where nobody needs to change a password.
- [ ] You can explain why `ARG`/`LABEL` with the version stand at the end of the Dockerfile.
- [ ] You checked by hand: `docker run --read-only --tmpfs /tmp -v news_data:/data news_hub:hard` becomes `healthy`.
      Now remove `--tmpfs /tmp` and see whether anything breaks. If nothing does, explain why it is still
      worth giving `/tmp`.
- [ ] Think about what else can be removed from the image (the `sh` shell, `apt`) and what stops working then
      (`docker exec ... sh`, `command -v` in the tests).

**Official documentation:** [Dockerfile reference](https://docs.docker.com/reference/dockerfile/) — `USER`, `CMD`, `HEALTHCHECK`; [Docker: Building best practices](https://docs.docker.com/build/building/best-practices/) — layers and image size; [FastAPI in Containers](https://fastapi.tiangolo.com/deployment/docker/) — the image and the start command.
