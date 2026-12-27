---
title: "Deploy FastAPI to the Cloud: What Changes after a VPS"
description: "What to check before moving FastAPI from your own server to the cloud: project files, the schedule, a Telegram bot, the database URL and sleeping apps."
---

# Deploy FastAPI to the Cloud: What Changes after a VPS

**In short.** FastAPI code in the cloud is the same, but the conditions change: the application falls asleep without requests, files next to it disappear, and the database lives in another service. So before moving take the schedule outside, switch the bot to a webhook, connect an external PostgreSQL and check which files will go.

> **Step code:** [`steps/15_cloud`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/15_cloud).
>
> **Before you start:** [Step 11. Docker Compose and Deployment](../11_compose_deploy/index.md) and the [signed webhooks of step 8](../08_security/webhooks.md).

## Where We Are Now { #where }

News Hub lives on a server, and Dmytro does not touch Mum's feed without need. But Taras wants to try the new version in his app before Olena sees it.

"Give me an address with the new code. For one evening."

Dmytro runs `fastapi dev` on his laptop and opens a tunnel to it. Taras gets on the underground, and everything works. At nine Dmytro closes the lid and goes to bed. At one minute past nine a message arrives:

"I have nothing. Did I break it or did you?"

The next evening the lid is open, but the power goes out in the building. The laptop holds on battery, the router does not.

??? question "Think: why not put a second copy on the same server, next to Mum's?"
    You can, and many do. But then two versions share memory and disk, the second needs its own database, address and certificate, and a mistake in the new version may hit the old one. For a copy "for one evening" that is a lot of work. Dmytro looks for a way to get an address without setting up one more household.

## The Idea: a Rented Kitchen { #idea }

Your own server is your own restaurant. The kitchen is yours, the keys are yours, and the stove that broke at night is yours too.

There is another way: hand the recipe to a **rented kitchen**. You bring the recipe and the shopping list. The owner provides the stove, the sign and the lock on the door. Many orders, and they put on more cooks. No orders, and the cooks go home and the light goes out.

For FastAPI applications the FastAPI team itself keeps such a kitchen. It is called **FastAPI Cloud**, and one command delivers the recipe:

```bash
fastapi deploy
```

It sounds like the end of the step. In fact everything starts with it: the News Hub recipe has a few things written in it that do not work in someone else's kitchen.

## What Will Break { #what }

| A habit from your own server | What happens in the cloud | Section |
|---|---|---|
| the project folder is at home, with everything in it | it goes whole, together with people's database | [fastapi deploy: Which Files Are Uploaded, How to Ignore](upload.md) |
| the process runs around the clock, the schedule is inside it | without requests the application falls asleep, and the schedule with it | [Python Cold Start: Scheduled Tasks When an App Sleeps](sleep.md) |
| the bot asks Telegram for news itself (polling) | there is nobody to ask: there is no process | [Cold Start and Schedule](sleep.md#bot) |
| the database address is written by hand | the hosting provides it, in its own format | [asyncpg sslmode Error: Cloud PostgreSQL URL, Migrations](database.md) |

## Before → After { #architecture }

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph B["Before: your own server"]
        direction LR
        B1["nginx"] --> B2["API +<br>schedule"] --> B3["PostgreSQL<br>and Redis nearby"]
    end
    subgraph C["After: the cloud"]
        direction LR
        C0["external<br>scheduler"] -- "signed<br>request" --> C2
        C1["cloud entry<br>with HTTPS"] --> C2["API: from 0<br>to several copies"] --> C3["PostgreSQL and Redis<br>at other hosting providers"]
    end
    B --> C

    class B1,B2,B3,C1 step
    class C2 warning
    class C0,C3 success
```

## What Is Checked Here and What Is Not { #honest }

!!! warning "There was no real deployment for these pages"
    We **did not run** the `fastapi deploy` command: it needs an account. What the cloud itself does is retold from its documentation, with links next to it.

    The rest is checked. The list of files comes from the same function with which `fastapi deploy` picks them. From these files, and only from them, an image was built, and PostgreSQL with TLS and Redis were started next to it. All outputs and seconds on these pages come from there.

Next: [fastapi deploy: Which Files Are Uploaded, How to Ignore](upload.md).

**Official documentation:** [FastAPI: FastAPI Cloud](https://fastapi.tiangolo.com/deployment/fastapicloud/): deployment with one command; [FastAPI Cloud: How It Works](https://fastapicloud.com/docs/builds-and-deployments/how-it-works/): what happens after it.
