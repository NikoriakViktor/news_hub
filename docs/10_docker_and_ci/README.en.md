---
title: "FastAPI Deployment: Docker, nginx and CI/CD Step by Step"
description: "FastAPI deployment step by step: a Docker image, Docker Compose with a database and Redis, nginx and HTTPS, workers, GitHub Actions and microservices."
---

# FastAPI Deployment: Docker, nginx and CI/CD Step by Step

**In short.** To deploy FastAPI, pack the application into a Docker image, describe it together with the database, Redis and nginx in `compose.yaml`, and start it on a server with `docker compose up -d`. nginx takes care of HTTPS, and GitHub Actions checks every change and builds a new image.

> **What you will take away from this part.** Until now News Hub lived on a laptop: `fastapi dev`, SQLite, Redis started "somehow". Here the application moves to a server and lives there for months. You will pack it into an image that runs the same way everywhere; describe a system of several containers in one file; set up processes, a proxy and TLS on the server; make every change pass checks on a clean machine before it is merged; and work out when an application is worth splitting into services and when it is not. Each chapter starts with the manual way (commands by hand or plain Python), shows what hurts, and only then brings in the tool. The examples are in [`examples/docker_ci/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/docker_ci).

## Story: from the laptop to the server { #story }

Dmytro writes the backend of News Hub, a news aggregator built with FastAPI. Taras writes the mobile client and still connects to Dmytro's laptop: when Dmytro closes the lid, Taras's "server goes down". It is time to move.

Dmytro copies the code to a server and runs `fastapi dev`. It does not work: the server has a different Python and no packages. He installs the packages, and it works, but only while the SSH session is open. The server reboots, and everything has to be started again. And he also needs Redis, a database and HTTPS.

??? question "Think: what has to be true so that Taras can simply forget what News Hub runs on and how it is started?"
    The FastAPI documentation calls these **deployment concepts**. The list is short, but every item is a separate piece of work:

    1. **Security: HTTPS.** Someone has to get a certificate, renew it and terminate TLS.
    2. **Running on startup.** The application comes up by itself after a reboot, without SSH.
    3. **Restarts after a crash.** A process that has crashed comes up again.
    4. **Copies (replication).** How many processes or containers are running and who shares the requests between them.
    5. **Memory.** How much each process takes and what happens when it runs out.
    6. **Steps before starting.** Database migrations, once and before the API starts accepting requests.

    Two more things are not named in this list, but a server cannot live without them: **the same environment** everywhere (otherwise "it works on my machine") and **a check of every change** before it goes to the server.

## Deployment concepts and who covers what { #concepts }

No single tool covers all the items by itself. Docker packages the environment and restarts the container. Compose describes the system and the startup order. nginx takes on HTTPS and the first line of defense. uvicorn is responsible for processes and a clean shutdown. GitHub Actions checks and delivers. Here is how the items are spread over the chapters of this part:

| Concept | What covers it | Where it is explained |
|---|---|---|
| the same environment | the image: Python, packages and code together | [FastAPI Dockerfile](docker_image.md) |
| running on startup, restarts after a crash | `restart: unless-stopped` in Compose; the main uvicorn process restarts workers | [Docker Compose](compose.md), [uvicorn, nginx and HTTPS](production_server.md#process-manager) |
| steps before starting | a separate `migrate` service and `depends_on` with a condition | [Docker Compose](compose.md#depends-on), [step 11](../tutorials/11_compose_deploy/index.md) |
| copies | one worker per container, scaling by the number of containers | [uvicorn, nginx and HTTPS](production_server.md#workers) |
| memory | container limits; every worker is a separate copy of the application in memory | [uvicorn, nginx and HTTPS](production_server.md#workers) |
| HTTPS | nginx terminates TLS, uvicorn trusts only nginx | [uvicorn, nginx and HTTPS](production_server.md#tls) |
| clean shutdown | the exec form of `CMD`, `SIGTERM`, `lifespan shutdown` | [FastAPI Dockerfile](docker_image.md#signals), [uvicorn, nginx and HTTPS](production_server.md#graceful) |
| checking every change, delivery | GitHub Actions: tests, image, digest | [GitHub Actions for Python: CI/CD Pipeline Explained](ci_cd.md) |

??? question "Think: why do two things, Compose and uvicorn, cover "restarts after a crash" in the table?"
    Because different things crash. If the **whole container** has died (the main process has exited), Docker brings it up according to the `restart:` rule. If **one worker** of several has died inside the container, the container is still alive, and the main uvicorn or gunicorn process restarts the worker. In a container with one worker (as in News Hub) only the first case remains.

## Chapters { #chapters }

The chapters follow the order in which Dmytro solves the problems: first the same environment, then a system of several containers, then life on a server, then automatic checks. At the end comes the question that Taras is bound to ask: "maybe we should cut it into microservices?".

| # | Chapter | What's inside | Code |
|---|---|---|---|
| 1 | [FastAPI Dockerfile: slim Image, Multi-Stage Build, CMD](docker_image.md) | a server by hand (`fastapi run`, `uvicorn`, `--workers`), the image and layers, the base image, multi-stage builds, `ENTRYPOINT` and `CMD`, PID 1 and signals, `HEALTHCHECK`, scanning | `examples/docker_ci/app/`; `steps/10_docker/Dockerfile` |
| 2 | [FastAPI Docker Compose: PostgreSQL, Redis, healthcheck](compose.md) | the system by hand with `docker run`, names and networks, three ways to pass variables, startup order, volumes, profiles, several files | `examples/docker_ci/compose/`; `steps/11_compose_deploy/docker-compose.yml` |
| 3 | [FastAPI in Production: uvicorn Workers, nginx and HTTPS](production_server.md) | a process manager in plain Python, uvicorn and gunicorn, how many workers under `--cpus`, stopping in the middle of a request, whom to trust in `X-Forwarded-For`, `root_path`, TLS, logs, updates without downtime | `examples/docker_ci/server/`, `scripts/load.py` |
| 4 | [GitHub Actions for Python: CI/CD Pipeline Explained](ci_cd.md) | CI by hand in clean containers, events, the job graph, matrix, `services`, cache and artifacts, secrets and permissions, publishing the image, environments, the supply chain, `actionlint` | `examples/docker_ci/ci/`, `workflows/`; `.github/workflows/news_hub.yml` |
| 5 | [Microservices vs Monolith: When to Split a Python App](microservices.md) | a function call versus a network call in plain Python, the price of microservices, the distributed monolith, BFF, events and outbox, why News Hub is a modular monolith | `examples/docker_ci/microservices/`, `bff/` |

Chapters 1 and 2 are the base for the rest: without an image and Compose there is nothing to run on the server or check in CI. Chapter 5 builds on the previous ones, but you can also read it on its own.

```bash
cd examples/docker_ci
python microservices/call_vs_network.py     # only the standard library
python server/plain_supervisor.py           # a process manager by hand
python ci/ci_by_hand.py                     # CI by hand: Docker is required
```

## In practice: Zero to Hero { #practice }

- [Step 10. The Docker Image](../tutorials/10_docker/index.md) — `steps/10_docker`: what gets into the image, layers and cache, the user and the data, health and shutdown.
- [Step 11. Docker Compose and Deployment](../tutorials/11_compose_deploy/index.md) — `steps/11_compose_deploy`: startup order, variables and secrets, nginx and the real client address, deployment, backups.
- [Step 12. CI/CD on GitHub Actions](../tutorials/12_ci_cd/index.md) — `steps/12_ci_cd`: triggers, order and parallelism, what exactly to check, permissions and publishing.
- The notes route: [chapter 17](../notes_tutorial/17_testing.md#ci), the notes tests in CI.

**Sources:** FastAPI — [Deployment Concepts](https://fastapi.tiangolo.com/deployment/concepts/), [FastAPI in Containers — Docker](https://fastapi.tiangolo.com/deployment/docker/), [Server Workers](https://fastapi.tiangolo.com/deployment/server-workers/).

Next: [FastAPI Dockerfile](docker_image.md). The move from the laptop to the server begins with the image.
