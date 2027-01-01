---
title: "FastAPI Cloud vs VPS: Comparison and a Final Check"
description: "What to choose for FastAPI, the cloud or your own server with Docker Compose: a comparison table, the first deploy order, common errors and exercises."
---

# FastAPI Cloud vs VPS: Comparison and a Final Check

**In short.** If the application only answers requests, the cloud is more convenient: you do not look after the server and the certificate. If it works on a schedule, has a bot with polling or needs other programs nearby, your own server with Docker Compose is simpler. You can check that it is ready for the cloud without deploying.

> **Why this page.** You will check that the application is ready for the cloud without deploying it, and decide whether you need it.

## Check That the Step Works { #check }

From the folder `steps/15_cloud`:

```text
$ pytest -q
662 passed, 8 deselected
$ mypy --strict news_hub
Success: no issues found in 45 source files
```

Now ring the application from outside. You need two terminals, no Docker:

```bash
# 1. the application with a schedule
export DATABASE_URL=sqlite+aiosqlite:///demo.db REDIS_URL=fakeredis://
export SCRAPE_INTERVAL_MINUTES=60 WEBHOOK_SECRET=only-for-this-experiment-0123456789
alembic upgrade head
fastapi run
```

```bash
# 2. the alarm clock
export NEWS_HUB_URL=http://127.0.0.1:8000 WEBHOOK_SECRET=only-for-this-experiment-0123456789
python scripts/tick.py
```

- [ ] The script writes `Collector: гаразд` ("fine"), and the log of the first terminal says how many news items were collected.
- [ ] A second run is instant: the slot is taken.
- [ ] With a changed `WEBHOOK_SECRET`: `401` and exit code `1`.
- [ ] The function from the page [Files fastapi deploy Takes](upload.md#look) shows neither `*.db` nor `backups`.

The first collection goes to the real network, to the news sites.

## If You Decide to Deploy { #deploy }

The order in which nothing starts with empty settings. **We did not go through it**: it is put together from the documentation and `--help`.

1. `fastapi cloud login`, then `fastapi cloud apps create --name … --link`: the application exists, there is no deployment yet.
2. Connect the database and Redis in the panel.
3. The other variables: `fastapi cloud env set … --no-redeploy`.
4. `alembic upgrade head` with the address of the new database.
5. `fastapi deploy`.

Right after that, check three things the documentation is silent about:

- **How long waking up takes.** Let the application fall asleep and open it from a phone.
- **Whose address is in the log.** The login attempt limit counts them [by IP](../11_compose_deploy/nginx_real_ip.md). If all clients have the same one, it is the proxy address, and one attacker will block login for everyone.
- **How long a WebSocket lives.** The live update of the Mini App keeps a connection open.

## Your Own Server or the Cloud { #compare }

| Question | Own server, Compose (step 11) | FastAPI Cloud |
|---|---|---|
| Who updates the system and the certificate | you | the cloud |
| Deployment | `git pull`, `docker compose up --build`, a few seconds of downtime | `fastapi deploy`, without downtime according to the documentation |
| Database and Redis | next to it, in the same Compose | separate hosting providers, separate accounts and backups |
| Nobody visits | runs and waits | falls asleep, the first request is slow |
| Suddenly many people | hits the limit of one server | adds copies up to a set limit |
| Schedule inside the process | works | needs a ring from outside |
| Bot with polling | works | no, webhook only |
| Your own programs nearby: nginx, Jaeger | any | only the FastAPI application |
| Where the data lies | on a disk you chose | where the hosting providers keep it |
| Moving away from there | copy the folder and the volume | the code is ordinary, but connect the schedule and database again |

Dmytro decides this way. **Mum's feed stays on the server**: it must collect news every hour, ring at eight in the morning and remember what it did yesterday. The copy "for one evening" for Taras is exactly for the cloud: woke up, showed, fell asleep.

If the application only answered requests, with no schedule and bot, the choice would be different. And that is the more common case.

## Typical Mistakes { #mistakes }

| What you see | Cause | What to do |
|---|---|---|
| `No module named 'psycopg'` | a database address without a driver name | `async_url` in `news_hub/db.py` |
| `unexpected keyword argument 'sslmode'` | a parameter from the `psql` format | the same |
| news is collected only in the daytime | the schedule sleeps together with the application | `scripts/tick.py` on a schedule |
| `tick` answers `503` | `WEBHOOK_SECRET` is not set | the same secret in the application and the scheduler |
| `tick` answers `401` | different secrets, or the clock is off by more than 5 minutes | compare both |
| the bot on the server suddenly went silent | the copy started with the same `BOT_TOKEN` | a separate bot for the copy |
| `no such table` after deployment | there were no migrations | `alembic upgrade head` before `fastapi deploy` |

## Practice { #practice }

**1.** The application imports both model clients although only one ever works. Find in `news_hub/llm.py` how to load the needed one, and measure the start before and after.

??? success "Hint"

    `python -X importtime -c "import news_hub.api" 2> imports.txt` shows the time of every import. Move `import anthropic` into the constructor of `AnthropicClient`, and the type annotations under `if TYPE_CHECKING:`. The library's exception handling will have to move inside too.

**2.** Make a list of the variables without which the copy for Taras will not work, and mark which of them are secret. The hint is `.env.example`.

??? success "Answer"

    Secret: `DATABASE_URL` and `REDIS_URL` (they hold passwords), `JWT_SECRET`, `ADMIN_PASSWORD_HASH`, `WEBHOOK_SECRET`, the model key. Ordinary: `ADMIN_USERNAME`, `SCRAPE_INTERVAL_MINUTES`, `LLM_PROVIDER`. We do not set `BOT_TOKEN`: this is a copy, and it must not touch Mum's bot.

## Self-Check { #self-check }

1. What do `news_hub.db` in the list of files and `.env` in git have in common?
2. Why does a copy "for one evening" suit the cloud, and Mum's feed does not?
3. Two copies got `tick` at the same time. Why will the digest not come twice?
4. The previous deployment was brought back. What happens to the database?

??? success "Answers"

    1. Other people's data ends up where it cannot be taken back from.
    2. The copy is needed when it is opened. Mum's feed works exactly when nobody is looking.
    3. The database decides whose turn it is with one `UPDATE … RETURNING`: each chat goes to only one copy.
    4. Nothing, it stays with the new schema. So a migration must be understandable to the old code too.

## What Next { #next }

The next evening Dmytro calmly closes the laptop lid. The address Taras has is no longer the laptop.

## Years later. Six and two { #six-and-two }

The evening after breakfast with Anna at Smachno, Maksym finally called Dmytro. They’d been friends since their first year at university. Since Maksym had come home wounded from the front, they’d only heard each other’s voices in recordings.

“Dima, can I help you put that shelf up on Saturday?”

“Sure. If you can find something that’ll drill through concrete. Have you still got my drill?”

“Am I getting the whole list today?”

“Hardly. I haven’t even finished first year yet.”

While Dmytro looked for a tape measure, Maksym could hear drawers opening and closing.

“Dima, show me how your mum gets her news.”

“I’ll send you an example. Want me to set it up for you too?”

“Let me work it out first. I’m learning FastAPI.”

Dmytro sent a link to the News Hub tutorial code and a separate one-reader example with a single dispatch time. Maksym opened the project on his laptop.

“I’d like one edition at six in the evening. I can see where you’ve got eight in the morning in your example. I’ll change it to six p.m.”

“And when will Mum get hers if I use your change in our bot?”

“Eight, same as always. I’m only changing it for myself…”

Maksym read the line again.

“There’s no ‘for myself’ here. There’s one time for everybody. Where do the bot’s settings end and mine begin?”

> Try answering Maksym. One bot sends two editions. What do you need to know about each reader even if both editions have identical content?

“How many buns did you order for yourself this morning?” Dmytro asked.

“Six.”

“And then?”

“Two more for Anna. We could’ve just said eight if you were going to eat them all yourself.”

Maksym picked up a pencil. He wrote “Olena — 08:00” and below it “Maksym — 18:00”.

“The time belongs next to the person getting the news. Look, I can change mine now without touching your mum’s.”

“There’s a name for that,” Dmytro said. “Subscription preferences.”

Maksym added a third line. “Anna — ”

“What time for her?” Dmytro asked.

“She asked me to show her how it works. She didn’t ask me to sign her up.”

He crossed out the third line.

**Try it in the exercise.** Both readers live in Lviv. Only Olena is due an edition at 08:00 and only Maksym at 18:00. Move Maksym’s to 19:00. Which checks will prove that nobody gets anything at 18:00 now and Olena still gets hers at eight? Add a check for Anna.

After they’d made plans for Saturday, Maksym sat with the piece of paper a little longer. At the bottom he wrote “Bring drill”. He called back.

“Dima, you picked it up yourself that spring.”

“I know. I found it earlier. It’d been so long since you called, I thought I’d leave us something else to talk about.”

### Further reading

- [News Hub Deep Dive](../../deep_dive/README.md): how the whole system works (the step 12 version is taken apart).
- [Practice](../../labs/README.md): labs for the steps.

The previous step: [Step 14. Telemetry](../14_telemetry/index.md).

**Official documentation:** [FastAPI Cloud: Migrate an Existing Project](https://fastapicloud.com/docs/getting-started/existing-project/): a checklist for a finished application; [Deploy Command](https://fastapicloud.com/docs/fastapi-cloud-cli/deploy/): all flags; [FastAPI: Deployment](https://fastapi.tiangolo.com/deployment/): other ways to deploy.
