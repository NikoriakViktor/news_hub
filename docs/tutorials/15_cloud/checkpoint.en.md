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

## One minute to eight { #correction }

At one minute to eight Anna spotted Maksym through the window of Smachno. He was standing on the pavement looking at his watch. She tapped on the glass.

“Been out there long?” she asked when he sat down beside her.

“About ten minutes. I did say I’d be here at eight.”

“I’ve been here since half past seven.”

Maksym looked at her empty plate.

“Your turn for a second breakfast?”

Anna pushed the menu towards him.

“Today I’m stealing yours.”

He ordered two plates of syrnyky.

While they waited, Maksym opened the tutorial copy of News Hub that Dmytro had shown him the night before. He’d invented a bus service and set up two test readers. The bot wouldn’t send any real messages.

“Here’s what I asked the agent to do. ‘Make sure I only get each story once.’ It wrote a filter and a test. I loaded the same announcement three times. Look how many got through.”

“One. How does it recognise a story?”

“By the headline.”

“That’ll do for a timetable,” Anna said. “See, you’ve got the route and the day right there. I’d leave it.”

Maksym opened the log of messages from the bus operator. Both entries concerned the same Saturday service.

| Received on Friday | Headline | Text |
|---|---|---|
| 07:10 | Lviv to Yaremche, Saturday | Departs at 09:00 from bay 3. |
| 10:00 | Lviv to Yaremche, Saturday | Departure moved to 08:00. Bay 3. |

“And here’s what I got that evening.”

> **Lviv to Yaremche, Saturday**
>
> Departs at 09:00 from bay 3.

“What time would you have got to the station?”

“Quarter to nine.”

She looked at the second row again.

“It’d have been gone forty-five minutes.”

The agent’s filter had thrown away the correction. The test still counted one message.

“Switch them round,” Anna said. “Keep the last one.”

Maksym showed her a third entry. At eleven the collector had fetched the original announcement again from the archive.

Anna took his pencil. She crossed out “first”. Then “last”.

“Keep the first and I miss the bus. Keep the last and I still miss it. And if I send you all three, how’s that any better than those six identical stories you showed me yesterday?”

She put down the pencil.

“I don’t even know which of these three are the same any more.”

> Pause here. What would you ask the operator before deleting a single row?

Iryna brought the syrnyky. Maksym nudged the sour cream closer to Anna.

“What was on that note under the map?”

“Which note?”

“You spent half the evening recording a voice message for me. About the bread.”

Anna turned the receipt over.

*07:10. There’s bread.*

*10:00. No bread.*

“I nearly told Solomiia to keep the last entry. And all she wanted to know was where her words had gone.”

Anna slid the receipt under the screen.

“Hang on. Those times on the left… Is that when the operator changed their mind or when we found out?”

“When we fetched the page.”

“Show me what they actually sent. Including everything your agent left out.”

In the operator’s original data, a revision number sat beside the service ID. Maksym read them out.

“Service seventeen. Revision one, two, then one again.”

Anna drew a line between the first and third rows.

“That’s the repeat. Keep the second one. Same bus. Only now I have to leave home an hour earlier.”

“So how many stories do I get in the evening?”

“One. The bus leaves at eight. Now show me what your mum got that morning.”

“In the example? Nine. At eight that morning the correction hadn’t come in yet.”

“Does she still think it’s nine?”

Maksym stopped cutting his syrnyk.

“I was trying so hard not to send it to her twice…”

“Give me that.”

Anna wrote “Service 17” on the receipt and underneath it “Was 09:00 → now 08:00”. She covered the first half with her hand.

“This much will do for you. I’d show her the whole line. She might already have arranged a lift.”

They had three separate questions. **Event identity** — which service is this? **Version** — what did the operator announce this time? **Delivery policy** — what has this reader already seen and when have they agreed to receive updates?

“What if I’d told you yesterday I’d be here at nine and then changed it to eight?” Maksym asked.

“I’d have asked you to call.”

“Even if you’d turned off notifications?”

“Maksym, you have my number. I never gave it to the bot.”

He laughed. Anna stole the last syrnyk off his plate.

### Your turn to review the agent

Another site says “Morning bus to Yaremche” and gives the time as 08:00. There’s no service ID. What would you check before merging this with service 17? What if the site insists it’s 09:00?

Explain why a matching time alone proves very little. Keep both sources for review. Revision numbers from different publishers aren’t comparable.

### One message can still be wrong

Run this small example separately from the bot. One operator assigns a unique ID to each dated trip and increases the revision number with each change. A repeated revision always has the same content. The first and last rows both give the wrong departure if taken on their own.

The first function selects the current version. The second prepares text for one reader and one trip **when delivery is allowed**. It doesn’t send anything.

```python
from itertools import permutations

# service_id, revision, departure
rows = [(17, 1, "09:00"), (17, 2, "08:00"), (17, 1, "09:00")]


def latest_by_service(records):
    latest = {}
    for service, revision, departure in records:
        if service not in latest or revision > latest[service][0]:
            latest[service] = (revision, departure)
    return latest


def message(current, seen=None):
    if seen is None:
        return current[1]
    if seen[0] >= current[0]:
        return None
    return f"{seen[1]} → {current[1]}"


morning = latest_by_service(rows[:1])[17]
evening = latest_by_service(rows)[17]
assert morning == (1, "09:00")
for order in permutations(rows):
    assert latest_by_service(order)[17] == (2, "08:00")

assert message(evening) == "08:00"
assert message(evening, morning) == "09:00 → 08:00"
assert message(evening, evening) is None
assert message(morning, evening) is None
assert len(latest_by_service(rows + [(18, 1, "08:00")])) == 2

print(message(evening))
print(message(evening, morning))
```

```text
08:00
09:00 → 08:00
```

The second line is a preview for Olena. Her next regular edition is due at 08:00 on Saturday, just as the bus leaves. What would you offer her **before** she subscribes? Try designing an opt-in for schedule changes. The test checks the text, not permission to interrupt her.

## Saturday. While you’re still here { #saturday }

“Dima, the left side’s lower.”

“Mum, I’ve measured it three times.”

“Well, I can see it from here.”

Maksym stepped down from the stool and stood beside Olena. From here the shelf did look crooked.

“Dima, did you measure everything from the ceiling at university too?”

“Did you spend half an hour holding a plank upside down at university too?”

It was the first time Anna had heard them talk once they’d forgotten she was in the room. She’d have liked to listen a little longer. But she’d had a spirit level tucked under her arm for a good five minutes.

“Boys. Any use for this?”

At lunch Olena put six cabbage buns in a paper bag for Maksym and two in another for Anna. Then she wiped her hands and sat down between them.

“Now show me where you lot were taking me when I nearly missed my bus.”

Anna took the receipt from Smachno out of her pocket.

“We sent you to Yaremche in our example. We’ve made sure you’ll catch the bus this time. Want to try it?”

Dmytro opened a test page on his laptop. At the top was Olena’s usual eight o’clock edition. Below it Anna had added a separate button for a single trip.

**Tell me straight away if the departure time changes.**

“I like that. Let’s say I’m going next Saturday.”

Olena clicked. Maksym paused the part of the test bot that sent out messages. Dmytro moved the departure from nine to eight. One line appeared in the queue.

“Even if we lose the connection, we won’t lose the correction,” Anna said. “As soon as Maksym starts it up again, you’ll get it.”

“Wait a moment, Maksym.”

Olena clicked **Turn off**. The button offered to turn alerts on again.

“I’ve returned my ticket. Now go ahead.”

A message announcing the new departure time appeared on the test page.

“Anna, what exactly did I just turn off?”

“Future messages. This one was already in the queue.”

“When I clicked, did you still have it, or did I?”

“We did.”

“Then why did you give it to me?”

Anna glanced at Dmytro. He slid the laptop towards her. Maksym leaned in from the other side.

“Yesterday I was trying to convince Maksym we couldn’t possibly let this correction get lost,” she said. “Now I’m the one who wants to stop it reaching you.”

She opened the queue. Beside Olena’s name it said “Send”.

“If I’d just come on shift and that line was all I saw, I’d have sent it. I don’t know you’ve changed your mind. Where was I supposed to find out?”

> Pause before Maksym runs the experiment again. What changed when Olena clicked? What can the program taking jobs off the queue see?

Olena reached across the table for the bags.

“Anna, didn’t you say you’ve got a long walk from the tram? Shall we let Maksym carry your two as well?”

“Yes, please.”

Olena put both bags beside Maksym’s jacket.

“If you change your mind, just tell him while he’s still here.”

Anna looked at the bags.

“Dmytro, show me where you check whether she still wants the message.”

“When I put it in the queue.”

“And when you take it out?”

Dmytro scrolled down a few lines and stopped.

“Here I just pick up the address and the text.”

On the receipt Anna crossed out “Send” and wrote “Check before sending”.

“Let’s leave a note in the queue saying which trip and which reader. When it’s time, we’ll look up her subscription again. If she’s cancelled the alert, we’ll skip the job. Her eight o’clock edition stays as it is.”

“And the correction won’t disappear from the timetable?” Olena asked.

“No. If you open it yourself it’ll say eight.”

Maksym paused delivery again. This time Olena ran the whole experiment herself. Then she opened the timetable, checked the time and asked to see what had happened to the message.

The log read **“Skipped. Subscription cancelled.”**

“Now I know what I turned off.”

The program that takes jobs off the queue now **checks the subscription again before sending**. That program is often called a **worker**. The timetable can change, the reader can change her mind and the worker can pick up a job at different times. We need to be able to test each decision separately.

“What if I buy another ticket for the same bus five minutes later and turn the alerts back on?” Olena asked. “Will you send me all the old changes?”

Dmytro opened his mouth. Then he turned the laptop towards his mother.

“Let’s do it again. I’ll pause it myself this time.”

### Try it before Dmytro does

Olena wants to see the current timetable when she signs up again and get only subsequent changes. The old job is still waiting. The screen says “On” again. How can you tell her two decisions apart?

Write down your answer. Then try it against the example below.

Each new subscription gets a fresh ID. The job records that ID when it enters the queue. In this exercise only an actual change after signup creates a job. The timetable at signup is displayed separately. Run this example on its own.

```python
def decide(job, active, timetable):
    reader, trip, subscription_id, revision = job
    current = active.get((reader, trip))
    if current is None:
        return "cancelled"
    if current != subscription_id:
        return "old_subscription"
    if timetable[trip][0] != revision:
        return "old_revision"
    return "send"


key = ("Olena", 17)
active = {key: 41}
timetable = {17: (2, "08:00")}
waiting = ("Olena", 17, 41, 2)

assert decide(waiting, active, timetable) == "send"
del active[key]
assert decide(waiting, active, timetable) == "cancelled"
assert timetable[17] == (2, "08:00")

active[key] = 42
assert decide(waiting, active, timetable) == "old_subscription"

timetable[17] = (3, "08:15")
new_job = ("Olena", 17, 42, 3)
assert decide(new_job, active, timetable) == "send"
timetable[17] = (4, "08:20")
assert decide(new_job, active, timetable) == "old_revision"
```

Try removing the comparison with `subscription_id`. Which assertion fails even though Olena is subscribed?

**Where the promise ends.** This function makes a decision using the state it can see. It sends nothing. A cancellation might still happen between the check and the handoff to the messaging service. You can’t promise to recall a message the service already accepted. The daily edition has its own settings outside this exercise.

### A message for Dmytro

On Sunday morning Dmytro’s phone buzzed.

*Dima, what did you put Mum’s buns in to warm them up yesterday?*

*The oven. Why?*

*I’m taking two over to Anna’s. Thought I might bring them warm.*

Dmytro was still typing instructions when a second message arrived.

*Actually, if I bring them cold we’ll have to wait for them to warm up, won’t we?*

He deleted the instructions.

*You’ve learnt a thing or two since first year.*

[Sunday at Anna’s](https://nikoriak.dev/python-architecture-patterns/en/#sunday) · [Maksym’s Monday. Old Lviv on film](https://nikoriak.dev/python-architecture-patterns/en/monday/) · [Tuesday at Bread Basket. One more kilometre](https://nikoriak.dev/python-architecture-patterns/en/tuesday/)

[Wednesday. Who’s thirty hryvnias short?](https://nikoriak.dev/python-architecture-patterns/en/foundations/what_is_a_pattern/#wednesday) · [Thursday. Show me what it’ll look like](https://nikoriak.dev/python-architecture-patterns/en/foundations/solid/#thursday)

[Friday. Row seven](https://nikoriak.dev/python-architecture-patterns/en/friday/)

### Saturday. What would you charge? { #offer }

Dmytro called while Maksym was trying to smooth out the paper bag from the bakery on his kitchen table.

“Max, are you free on Monday?”

“What are we putting up this time?”

“Hang on. I wrote down what I wanted to say.”

Paper rustled at the other end.

“Are you seriously going to read it to me?”

“Otherwise I’ll say ‘Could you take a quick look?’ and you’ll disappear for three days and turn up on Wednesday with the whole thing done. I’ve got a job for you on News Hub. Paid work.”

Maksym ran a fingernail along the fold in the bag. A white line ran right through the station he and Anna had drawn on the tram last night.

“Go on.”

“Remember Mum switching her alerts off and back on? I want to open a job that’s waiting in the queue and see what would happen if the worker picked it up right now. And why. Without anything going out while I’m looking.”

“What have you got so far?”

“The rule that checks the job. And the agent’s proposal for adding a preview. I’ll send you an example with made-up data. What would you charge?”

It was the first offer of work Maksym had had since coming home from the front. Somehow he’d always been sure his first words would be ‘Oh, forget it, Dima.’ He even knew exactly how Dmytro would start haggling with him.

Instead he asked, “What if I can only work till noon on Monday?”

“Then you finish at noon. What can you do in that time?”

“From nine to twelve I can review the change itself. If I can break it, I’ll show you how. And I’ll give you an example you can run yourself. I’m not taking on the admin page yet.”

Maksym named his price. The other end went quiet.

“Dima?”

“I’m writing it down. Otherwise you’ll tell me we never agreed on it.”

“Can I show Anna the example?”

“The one with Mum’s bus? Of course. Ask her if she’s picked your next film yet.”

“How do you know about that?”

“At half past twelve last night you sent me a picture of a paper bag and said there was no way the sister could have seen the clock from the platform. Then you told me Anna gets to pick the next film.”

Maksym turned the bag over. On the blank side he wrote “Monday, 9–12”. His phone offered to repeat the appointment every week. He chose “Once”.

[Monday. What happens if I just look?](https://nikoriak.dev/python-architecture-patterns/en/foundations/clean_architecture/#preview)

## Wednesday. Which one do I take? { #two-workers }

On Monday afternoon Dmytro replied to Maksym’s proposal with one word. “Agreed.”

On Tuesday Maksym woke at half past six, checked the clock and rolled over. When he opened his eyes again, the woman next door was calling Roman in for lunch.

At three minutes to nine on Wednesday Dmytro was already sitting in his kitchen.

“You said nine.”

“I can stand out on the stairs for another three minutes.”

“Hand over the buns.”

Dmytro opened his laptop. The test inbox labelled “Olena” held two messages.

> 08:01 · Saturday departure moved to 08:00. Bay 3.
>
> 08:01 · Saturday departure moved to 08:00. Bay 3.

“I showed Mum a screenshot. Know what she asked?”

“What?”

“Which one do I take?”

Maksym stopped chewing.

“She thought there were two buses?”

“How was she to know?”

No real alerts went out to Olena. After Monday’s job preview, Dmytro brought a separate practice queue for urgent corrections. In this experiment Olena had opted in, her subscription was active and the revision was current.

“Hang on. Didn’t you already make sure two processes couldn’t claim the same chat in the scheduler?”

“For the morning edition we do it in a single query. Here I thought checking the status before sending would do. The first worker takes it, the second sees it’s busy.”

“Let me be the second one. No peeking at my screen.”

Both read the state of the same job and remembered their answers. Then they took turns finishing the work. Here’s that exact sequence without threads or random delays. The letters A and B appear only in the log.

```python
job = {"state": "ready"}
inbox = []
a = job["state"] == "ready"
b = job["state"] == "ready"

for worker, allowed in [("A", a), ("B", b)]:
    if allowed:
        job["state"] = "taken"
        inbox.append((worker, "17: 08:00"))

print(inbox)
```

```text
[('A', '17: 08:00'), ('B', '17: 08:00')]
```

“But I checked,” Dmytro said.

“So did I.”

“What if I check again just before I take it?”

Maksym pushed his chair over.

“Take both laptops. I’ll make tea.”

When Maksym came back, Dmytro was tracing a path with his finger from one screen to the other.

“I can put in ten more checks. Every time, you can still read ‘ready’ between my last check and my write. Where do I get a moment when you can’t squeeze in?”

> What single action could the keeper of the job’s state perform for you?

“When did you know the poppy seed bun was yours?”

“When I took it.”

“And what did I get?”

“The cherry one.”

Dmytro looked at the empty plate.

“I didn’t ask if it was available. I took it. Max, I’ve already done this with the morning edition!”

He crossed out the initial read and wrote “Change the status only if it’s still available. Tell me how many rows changed.”

This is a **race condition**. An **atomic conditional update** resolves it here. One changed row means the worker claimed the job. Zero means it must stop.

“Now I’m going to pull the plug the moment you change the status. Where will your mum’s message be?”

“Max, you do realise this is a laptop?”

“Dima.”

“Got it. If I save only the status change, nobody else will pick up the job and I haven’t passed it on yet.”

[Next. Two SQLite connections and one message for Olena](https://nikoriak.dev/python-architecture-patterns/en/architecture/unit_of_work/#olena)

### Further reading

- [News Hub Deep Dive](../../deep_dive/README.md): how the whole system works (the step 12 version is taken apart).
- [Practice](../../labs/README.md): labs for the steps.

The previous step: [Step 14. Telemetry](../14_telemetry/index.md).

**Official documentation:** [FastAPI Cloud: Migrate an Existing Project](https://fastapicloud.com/docs/getting-started/existing-project/): a checklist for a finished application; [Deploy Command](https://fastapicloud.com/docs/fastapi-cloud-cli/deploy/): all flags; [FastAPI: Deployment](https://fastapi.tiangolo.com/deployment/): other ways to deploy.
