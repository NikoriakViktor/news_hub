---
title: "FastAPI Integrations: WebSocket, LLM API, Telegram Bot"
description: "How to connect FastAPI to other systems: a WebSocket chat, a language model call and protection from its failures, a Telegram bot, and an AI agent."
---

# FastAPI Integrations: WebSocket, LLM API, Telegram Bot

**In short.** FastAPI can do more than answer requests. Through WebSocket the server sends messages to the client by itself, through an HTTP client it calls a language model, and through a webhook it receives events from Telegram. One rule is shared: check everything that comes from outside, and always limit the waiting time.

> **What you will take away from this part.** So far News Hub has lived on its own: the client asked, the server answered. Here the application starts talking to other systems. You will see a connection into which the server writes on its own (WebSocket); a language model that the application calls over HTTP and whose answer it has to check; reliability around such a call (timeouts, retries, a breaker, a cache, protection against injections); a Telegram bot to which someone else's server brings events. The last chapter is about a developer's tool: an AI agent that works in the repository. Each chapter starts with plain Python, shows what hurts, and only then introduces the library. The examples are in [`examples/integrations/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/integrations); no network or keys are needed.

## Story: News Hub goes outside { #story }

Dmytro writes the News Hub backend. The feed is already read through the API and the browser, and now requests come from all sides: Olena and Taras want a chat where a new message appears by itself; Dmytro himself wants a model to write a summary and a topic for every news item; readers want to receive news in Telegram without visiting the site.

??? question "Think: in each of the three requests, who calls whom: the client the server, the server someone else's system, or someone else's system the server?"
    - **Chat**: the server writes to the client on its own as soon as there is something new. Ordinary HTTP cannot do that: you need a long-lived connection (WebSocket).
    - **Model**: the News Hub server becomes a client of someone else's API itself: it sends a request and gets back text that cannot be trusted without checking. And someone else's API is slow, costs money and is sometimes unavailable.
    - **Telegram**: the other way round: someone else's server brings events to News Hub, and News Hub calls its API in response.

    Three different directions of conversation mean three different sets of problems. The chapters of this part go in exactly this order.

## Chapters { #chapters }

| # | Chapter | What is inside | Code |
|---|---|---|---|
| 1 | [FastAPI WebSocket Example: Chat, Authentication, Redis](websockets.md) | polling in plain Python, WebSocket in ten lines, `Origin`, a token, permissions mid-conversation, a slow client, several workers | `ws_basics_demo.py`, `ws_app.py`, `ws_demo.py`, `test_ws.py` |
| 2 | [LLM API in Python: Messages and Structured JSON Output](llm_api.md) | a request to a model by hand, roles, `system` separate from data, an answer that follows a schema and a Pydantic check, `stop_reason`, tokens and cost | `llm_plain_demo.py`, `llm_api_demo.py`; `steps/07/news_hub/llm.py`, `analysis.py` |
| 3 | [LLM API Errors: Timeouts, Retries and Prompt Injection](llm_reliability.md) | a "head-on" call and its pains, which error means which action, backoff and jitter, a model pool, a circuit breaker, a cache with the prompt version, prompt injection, `FakeLLM` and contract tests | `llm_reliability_plain_demo.py`, `llm_kit.py`, `llm_reliability_demo.py`, `test_llm_kit.py` |
| 4 | [Telegram Bot in Python: aiogram 3 Tutorial with FastAPI](telegram_bots.md) | a bot in plain Python, the aiogram router and filters, middleware, FSM, buttons, a webhook in FastAPI with a secret and redelivery, tests without Telegram | `telegram_plain_demo.py`, `telegram_demo.py`, `test_telegram.py`; `steps/09/news_hub/bot/` |
| 5 | [Claude Code Guide: CLAUDE.md, Permissions, Hooks, MCP](ai_dev_tools.md) | an agent as a new colleague: rules, permissions, sandbox, hooks in Python, skills, MCP, running in CI, reviewing the agent's code with tests | `claude_hooks/` |

Chapters 2 and 3 are a pair: first one model call that works, then everything that happens to it on a bad day. Chapter 5 depends on nothing, and you can read it any time.

```bash
cd examples/integrations
pip install -r requirements.txt
python ws_basics_demo.py        # start here: polling versus WebSocket
```

## In practice: Zero to Hero { #practice }

- [Step 6. AI Developer Tools](../tutorials/06_ai_dev_tools/index.md): `steps/06_ai_dev_tools`
- [Step 7. Analyzing News through an LLM API](../tutorials/07_llm_api/index.md): `steps/07_llm_api`: a model pool, a breaker in Redis, a cache, markers in the prompt, `FakeLLM`.
- [Step 9. Telegram Bot](../tutorials/09_telegram_bot/index.md): `steps/09_telegram_bot`: subscriptions, broadcasting, a webhook.
- The notes route, [chapters 18–19](../notes_tutorial/18_ai_agent.md): an AI agent in the notes project and a language model in the application itself.

Next: [WebSocket in FastAPI](websockets.md), the first case where the server writes to the client on its own.

**Official documentation:** [Lifespan Events](https://fastapi.tiangolo.com/advanced/events/) (application start and stop); [Claude: Messages API](https://platform.claude.com/docs/en/build-with-claude/working-with-messages) (request and response); [aiogram](https://docs.aiogram.dev/en/latest/) (handlers and routers).
