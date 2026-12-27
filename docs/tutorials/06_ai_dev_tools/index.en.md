---
title: "AI Coding Agent in a Python Project: a Safe Workflow"
description: "How to add an AI coding agent to Python development: project rules, permissions, tests after every edit, a precise prompt and code review. Step 6."
---

# AI Coding Agent in a Python Project: a Safe Workflow

**In short.** For an AI agent to help rather than harm, give it three things: written project rules, limited permissions and fast tests to check itself. Set a task together with sample data and tests. Always review the agent's code: green tests that it wrote itself prove nothing yet.

> **Step code:** [`steps/06_ai_dev_tools`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/06_ai_dev_tools).
>
> **Before you start:** [Step 5. Testing the API](../05_api_testing/index.md): 92 tests, `unit` / `integration` markers, a "parser → model" pipeline test, `is_rbc_host` instead of `endswith("rbc.ua")`.

> **What you will take from this step.** You will set up `news_hub` for work with an AI agent (Claude Code): project rules, permissions, automatic tests after every edit and a command for repeated work. Then you will look at a real experiment (the agent adds a second news source twice, with a bare prompt and with a specification) and learn to review its code with tests, even when all of its tests are green. You do not need Claude Code itself for this step: all the code, tests and settings are already in the step's folder, and you can run the hook by hand.

## Where We Are Now { #where }

After step 5 the aggregator has 92 tests: `pytest -m unit` checks the parser, the model and the scraper without a database or network, and the integration tests check the API together with the database and Redis. A pipeline test on saved markup found that the model rejected news from containers, and branch coverage found that `endswith("rbc.ua")` let `fakerbc.ua` through.

But there is still only one news source, rbc.ua. And a human wrote all the code of the project.

One source is not enough for Dmytro's filter: the same point of view, the same accents. He needs other trusted sources, and his time after work and the night news is limited. So he gives the second source to an AI agent. But a filter that he trusts with his feed cannot take code on faith: what the agent wrote is checked by tests that Dmytro wrote himself.

## The Problem { #problem }

An **AI agent** joins the project: Claude Code, which reads files, edits them and runs commands on its own. It works fast, but:

- it sees only what is in the repository and in the prompt: it does not know that domains are not checked with `endswith` here, that tests do not go to the network, that `pytest -m unit` must be run after every change;
- it may "make the tests green" by changing the tests, not the code;
- it writes tests for its own assumptions, and then a green run proves nothing.

??? question "Think: the agent wrote the code and its tests, and all the tests are green. Who checked that the tests check the right thing?"
    Nobody. The code and the tests were born from the same assumptions of one author. If the agent decided that broken XML means an empty list, it will write that in the code, and the same in the test: `assert parse(...) == []`. The test is green, and the bug is locked in. A human developer has the same weakness, but an agent writes faster and more, so there are more bugs locked in by tests. That is why in this step a human writes the expectations (the specification tests), and the agent writes only the code.

The two questions of this step: how to set up the project so that the agent works **by its rules** and not by its own guesses, and how to check what the agent wrote, even when all of its tests are green. The answers come from a real experiment: the agent adds a second news source, the RSS feed of "Українська правда" (Ukrainska Pravda), twice: with a bare prompt, and with a configured project and specification tests.

## The Idea: a New Colleague on the Team { #idea }

It helps to picture the agent as a new colleague: fast, hard-working, but with no context at all. What will you do for such a colleague in the very first hour?

1. You give them a **note** with the project rules: `CLAUDE.md`.
2. You issue a **pass** only to the doors they need: `allow` / `ask` / `deny` permissions.
3. You install a **sensor** that runs the fast tests by itself after every edit: a hook.
4. You write a **process sheet** for repeated work: the `/add-news-source` skill.
5. You give a task with a **blueprint**: sample data and tests that must pass, which is the specification.
6. You accept the work **like a site foreman**: not "does it match the contract" but "what happens if…", which is a review with tests.

The first four points are [section 1](ai_ready_project.md), the fifth is [section 2](two_prompts.md), the sixth is [section 3](review_with_tests.md).

## What We Add { #what }

| What | Where | Section |
|---|---|---|
| instructions for the agent: commands, structure, rules you cannot see from the code | `CLAUDE.md` | [CLAUDE.md Example for Python: Permissions, Hook and Skill](ai_ready_project.md) |
| `allow` / `ask` / `deny` permissions, a hook with `pytest -m unit` after every edit | `.claude/settings.json`, `.claude/hooks/unit_tests.py` | [CLAUDE.md, Permissions, Hook](ai_ready_project.md#permissions) |
| the `/add-news-source` skill: the order of work with a new source | `.claude/skills/add-news-source/SKILL.md` | [CLAUDE.md, Permissions, Hook](ai_ready_project.md#skill) |
| specification of the new source: a sample feed and 18 tests written before the code | `tests/fixtures/pravda_rss.xml`, `tests/unit/test_pravda.py` | [Claude Code Prompt Example: a Bad and a Good Prompt](two_prompts.md) |
| RSS of "Українська правда" → `list[RawNews]`; allowed domains `is_allowed_host` | `news_hub/rss.py`, `news_hub/models.py` | [A Bad and a Good Prompt](two_prompts.md#run-b) |
| 3 reviewer's tests and a fix of the agent's code; `tzdata` for Windows | `tests/unit/test_pravda_review.py`, `requirements.txt` | [How to Review AI-Generated Code: Tests and a Checklist](review_with_tests.md) |

## Architecture: Before → After { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["step 5: one source, a human writes the code"]
        direction LR
        R0["parser.py<br>HTML rbc.ua"] --> M0["models.py<br>NewsItem, is_rbc_host"] --> D0["repository.py,<br>api.py"]
    end
    subgraph NEW ["step 6: two sources, the agent writes part of the code"]
        direction LR
        CFG["CLAUDE.md, .claude/<br>rules, permissions, hook"] --> AG["Claude Code"]
        SPEC["test_pravda.py<br>pravda_rss.xml"] --> AG
        AG --> RSS["rss.py<br>RSS → list[RawNews]"]
        R["parser.py<br>HTML rbc.ua"] --> M["models.py<br>NewsItem, is_allowed_host"]
        RSS --> M
        REV["test_pravda_review.py<br>human review"] --> RSS
        M --> D["repository.py,<br>api.py"]
    end
    OLD --> NEW

    class R0,M0,D0,R,D step
    class CFG warning
    class AG,SPEC decision
    class RSS,M success
    class REV error
```

- **New code stays inside the same boundaries.** `rss.py` returns the same raw `RawNews` as `parser.py`; only `NewsItem` checks them. The rest of the application does not know about the second source.
- **Two lists of domains.** `is_allowed_host` says where a news item may come from to reach the model (rbc.ua, pravda.com.ua, epravda.com.ua). `is_rbc_host` says which pages the server downloads for `POST /api/scrape`: as before, only rbc.ua. The new source does not open SSRF to new domains.
- **The agent works between the specification and the review.** At the input a human gives tests that must pass; at the output the human looks for what the tests did not ask about.
- **In step 6 RSS is not yet connected to the API.** Only the tests call `parse_pravda_rss`. Collecting from RSS through the API appears in [step 8](../08_security/index.md), together with full SSRF protection.

??? question "Think: why write an RSS parser if the API does not call it yet?"
    To separate two different tasks. The first is to turn the feed into `RawNews` correctly: time, domains, duplicates, broken data. Unit tests can check all of it without a network. The second is to allow the server to **go** to new addresses: that is a security question (SSRF), and it needs its own protection. If the agent did both at once, you would have to review both together, and run A of the [experiment](two_prompts.md#run-a) did exactly that: it widened the list of pages that the server downloads.

## Files of the Step { #files }

| File | What is in it | New? |
|---|---|---|
| [`CLAUDE.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/CLAUDE.md) | instructions for the agent: commands, structure, 7 rules | new |
| [`.claude/settings.json`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/.claude/settings.json) | `allow` / `ask` / `deny` permissions and a `PostToolUse` hook | new |
| [`.claude/hooks/unit_tests.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/.claude/hooks/unit_tests.py) | after a `.py` edit: `pytest -m unit`; failed → exit code 2 | new |
| [`.claude/skills/add-news-source/SKILL.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/.claude/skills/add-news-source/SKILL.md) | `/add-news-source`: fixture → failing tests → parser → domains → check | new |
| [`news_hub/rss.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/news_hub/rss.py) | `parse_pravda_rss`: RSS 2.0 → `list[RawNews]`, Kyiv time, broken XML → `ValueError` | new, written by the agent |
| [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/news_hub/models.py) | `ALLOWED_DOMAINS`, `is_allowed_host`, `lang` and category for a URL without `/ukr/`, the `only_allowed` validator | changed by the agent and the reviewer |
| [`tests/fixtures/pravda_rss.xml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/tests/fixtures/pravda_rss.xml) | a learning snapshot of a feed in RSS 2.0 format, 5 entries | new |
| [`tests/unit/test_pravda.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/tests/unit/test_pravda.py) | the specification: 18 tests written before the code | new |
| [`tests/unit/test_pravda_review.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/tests/unit/test_pravda_review.py) | 3 reviewer's tests: what the specification did not foresee | new |
| [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/requirements.txt) | `+ tzdata>=2024.1`: the time zone database for Windows | changed |
| `news_hub/api.py` | only documentation texts (step description, allowed domains in `POST /api/news`) and version `0.6.0` | changed |
| `parser.py`, `scraper.py`, `db.py`, `repository.py`, `cache.py`, `middleware.py`, `jobs.py`, the other tests | from step 5 | unchanged |

## Reading Order { #reading-order }

1. [CLAUDE.md Example for Python: Permissions, Hook and Skill](ai_ready_project.md): `CLAUDE.md`, permissions, folder trust, hook, skill.
2. [Claude Code Prompt Example: a Bad and a Good Prompt](two_prompts.md): a bare prompt against a specification on the same project.
3. [How to Review AI-Generated Code: Tests and a Checklist](review_with_tests.md): three flaws outside the specification, a review checklist, the case of an AI project that "worked".
4. [Checkpoint](checkpoint.md): tests, practice, self-check.

The theory for this step is [Part IX. Integrations: WebSocket, LLM, Telegram, AI Agent](../../09_integrations/README.md).

## Running It { #run }

From the step folder `steps/06_ai_dev_tools`:

```bash
pip install -r requirements.txt
pytest -q                                   # 113 passed
pytest -m unit -q                           # 60 passed, 53 deselected
pytest -q tests/unit/test_pravda.py tests/unit/test_pravda_review.py   # 21 passed
mypy --strict news_hub                      # Success: no issues found in 13 source files
```

Output (Python 3.12):

```text
$ pytest -q -p no:cacheprovider
........................................................................ [ 63%]
.........................................                                [100%]
113 passed in 3.19s
$ pytest -q -p no:cacheprovider -m unit
60 passed, 53 deselected in 0.79s
$ mypy --strict news_hub
Success: no issues found in 13 source files
```

You can run the hook without the agent too, in the same way Claude Code runs it, with the event JSON on stdin:

```bash
echo '{"tool_name": "Edit", "tool_input": {"file_path": "news_hub/rss.py"}}' | python .claude/hooks/unit_tests.py
echo $?                                     # 0 — the fast tests passed
```

The examples of the sections (time in different zones, domains, feed → model, order of JSON keys, the permission model) are in [`examples/ai_dev_tools/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/ai_dev_tools). Run the scripts that import `news_hub` from the step folder: `PYTHONPATH=. python ../../examples/ai_dev_tools/rss_demo.py`.

You do not need Claude Code itself for this step: all the code, tests and settings are already in the step folder. With it, run `claude` in the step folder and, the first time, answer the folder trust dialog ([why this matters](ai_ready_project.md#trust)).

## Comparison with Step 5 { #diff }

```bash
git diff --no-index --stat steps/05_api_testing steps/06_ai_dev_tools
git diff --no-index steps/05_api_testing/news_hub steps/06_ai_dev_tools/news_hub
```

The new files are `CLAUDE.md`, `.claude/` (3 files), `news_hub/rss.py`, a fixture and two test files. In the existing code only `models.py` (+27 / −7 lines), `api.py` (+5 / −4: documentation texts and version) and `requirements.txt` (`tzdata`) changed.

## What Next { #next }

Start with the section [CLAUDE.md Example for Python: Permissions, Hook and Skill](ai_ready_project.md) and follow the [reading order](#reading-order); the [checkpoint](checkpoint.md) closes the step. And after the step, here is what comes next.

[Step 7. Analyzing News through an LLM API](../07_llm_api/index.md): the LLM moves from a developer tool into the aggregator itself and gives a news item a summary, a topic and a sentiment. The model's answer is also "data from AI": Pydantic will check it, the way `NewsItem` checks data from the parser.

**Official documentation:** [Claude Code: Overview](https://code.claude.com/docs/en/overview): installation and first steps; [Claude Code: Best practices](https://code.claude.com/docs/en/best-practices): how to set a task.
