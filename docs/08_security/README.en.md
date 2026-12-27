---
title: "FastAPI Security: How to Protect an API Step by Step"
description: "FastAPI security step by step: password storage, login and JWT, permissions, SSRF, webhook checks, secrets, security headers and the OWASP API Top 10."
---

# FastAPI Security: How to Protect an API Step by Step

**In short.** API protection has several layers: store passwords only as a hash, check every request by a token or session, check permissions for every record, do not follow a user's address without a check, and keep secrets outside the code. The OWASP API Top 10 list helps you forget nothing.

> **What you will take away from this part.** You will follow one request through all the "doors" of an API: how the server stores a password, how it finds out who has come, what that person is allowed to do, where the server itself goes, how to tell a real request from another system apart from a forged one, and what to set up around the code so that none of this breaks on the server. Most chapters start with plain Python (the standard library: `hashlib`, `hmac`, `base64`, `ipaddress`, `secrets`), then show what hurts, and only then how FastAPI or a library does it. The examples are in [`examples/security/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/security).

## Story: Dmytro Prepares a Release { #story }

Dmytro is writing the News Hub backend. Everything works, the tests are green. Before publishing he asks himself: "And what will happen when an attacker sees this server?"

??? question "Think: where do you start if "security" is everything at once?"
    With the path of one request. A request comes in → the server finds out **who** it is (authentication; but first passwords have to be stored correctly) → decides **what they are allowed to do** (authorization) → does something, sometimes going to other systems itself (SSRF) or accepting requests from them (webhook) → answers. Around it are secrets, headers and proxies. The chapters of this part go in exactly that order, and the last one gathers everything into the OWASP risk map.

## Chapters { #chapters }

| # | Chapter | What's inside | Code |
|---|---|---|---|
| 1 | [Password Hashing in Python: bcrypt vs Argon2, Salt](passwords.md) | why not sha256, bcrypt and Argon2id, 72 bytes, `pwdlib`, constant-time comparison | `passwords_demo.py`, `pwdlib_demo.py`; `steps/08/news_hub/security.py` |
| 2 | [Authentication: Sessions and JWT](authentication.md) | a token in plain Python; the steps of the FastAPI tutorial: `OAuth2PasswordBearer` → current user → form login → JWT; refresh, revocation, cookie, CSRF | `token_plain_demo.py`, `auth_steps_demo.py`, `auth_demo.py` |
| 3 | [Authorization: Roles, Scopes, Objects](authorization.md) | function, object, fields (BFLA, BOLA, BOPLA); scopes; two entrances, one set of rules | `authz_plain.py`, `authz_demo.py` |
| 4 | [SSRF Attack Explained: How to Prevent It in Python](ssrf_and_outbound.md) | which addresses are internal, why a denylist of strings does not work, DNS rebinding, blind SSRF | `ssrf_plain.py`, `ssrf_demo.py`; `steps/08/news_hub/safe_fetch.py` |
| 5 | [Webhook Signature Verification in Python with HMAC](webhooks_and_signatures.md) | HMAC of the raw bytes, time in the signature, replays, key rotation, Telegram | `webhooks_plain.py`, `webhooks_demo.py`; `steps/08/news_hub/webhooks.py` |
| 6 | [Secrets and Security Headers](secrets_and_headers.md) | a weak JWT secret, `kid`, security headers, `TrustedHost`, `X-Forwarded-For`, logs, login limit | `headers_plain_demo.py`, `headers_demo.py` |
| 7 | [OWASP API Top 10](owasp_api_top10.md) | all the chapters on one risk map: what News Hub covers and what it does not | `owasp_demo.py` |

Chapters 1–3 follow the [Security](https://fastapi.tiangolo.com/tutorial/security/) section of the official FastAPI tutorial (token in a header → current user → login → JWT and password hash → scopes) and add what is not there: refresh, revocation, cookies and CSRF, checks on objects and fields. Chapters 4–6 are topics the tutorial does not cover at all, but without which an API will not survive on a server.

```bash
cd examples/security
pip install -r requirements.txt
python token_plain_demo.py      # start here: a login token in plain Python
```

## Practice: Zero to Hero { #practice }

- [Step 8. Security: JWT, SSRF, Webhooks](../tutorials/08_security/index.md) — `steps/08_security`: everything from this part on the real News Hub application, with attack tests.
- The notes route: [chapters 15–16](../notes_tutorial/15_auth.md): passwords, JWT, the note's owner and a limit on login attempts.

A separate short question: [JWT vs REST API: the difference](jwt_vs_rest_api.md).

Next: [Password Hashing in Python: bcrypt vs Argon2, Salt](passwords.md) — the first door on the request's path.
