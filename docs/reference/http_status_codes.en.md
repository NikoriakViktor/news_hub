---
title: "FastAPI Status Codes in a Real API: 401, 403, 409, 422"
description: "Response codes of a finished FastAPI API: from 200 and 202 to 401, 403, 409, 422, 429, 502 and 503, who returns them, with which headers, how to check."
---

# FastAPI Status Codes in a Real API: 401, 403, 409, 422

**In short.** Created a record: `201`; accepted a long task: `202`; deleted: `204`. No token: `401`; not enough rights: `403`; the data did not pass the check: `422`; too many requests: `429`. The table below has every code a real API returns, with the condition and the headers.

Which codes the final version of the API (`steps/12_ci_cd`) returns, and exactly when. Collected from the code
([`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/api.py),
`security.py`, `middleware.py`, `webhooks.py`), the application's OpenAPI schema and a run through `TestClient`.
What each class of codes means in general: [HTTP Status Codes for REST APIs: List and When to Use](../01_http_and_rest/status_codes.md).

## Codes { #codes }

The API's error messages are in Ukrainian.

| Code | When in News Hub | Who answers | Headers |
|---|---|---|---|
| `200 OK` | reading, `POST /api/scrape`, `POST /api/news/{id}/analyze`, login, a source `fetch`, the Telegram webhook; a repeated webhook delivery (the same `X-Webhook-Delivery`), with the same job | the endpoint | `X-Cache: HIT/MISS` on `GET /api/news` and `/api/news/stats` |
| `201 Created` | `POST /api/news`, `POST /api/sources` | `status_code=` in the decorator | — |
| `202 Accepted` | `POST /api/scrape/jobs`, `POST /api/analyze/jobs`, `POST /api/webhooks/scrape`: the job is accepted, the response has a `job_id` | `status_code=` in the decorator | — |
| `204 No Content` | `DELETE /api/news/{id}`, `DELETE /api/sources/{id}` | `Response(status_code=204)` | — |
| `307 Temporary Redirect` | a path with a trailing `/`: `/api/news/` → `/api/news` | Starlette (`redirect_slashes`) | `Location` |
| `400 Bad Request` | a forbidden RSS source address (scheme, port, login in the URL, a non-public IP; also after redirects); the Telegram webhook body is not an update | `unsafe()`, `telegram_webhook` | — |
| `401 Unauthorized` | no token, or it is invalid or expired; wrong username or password; a webhook without a signature, with someone else's signature, stale, without `X-Webhook-Delivery` or with a wrong id; a wrong Telegram secret | `require_admin`, `admin_token`, `verify_signature`, `telegram_webhook` | `WWW-Authenticate: Bearer` for the token |
| `403 Forbidden` | the token is genuine but the role is not `admin` | `require_admin` | — |
| `404 Not Found` | no such news item, source or job (including a job older than a day); an unknown path; `/docs`, `/redoc`, `/openapi.json` with `DOCS_ENABLED=false` (the default in Compose) | `get_news_or_404`, `get_source_or_404`, `get_*_job`; the router | — |
| `405 Method Not Allowed` | a method the path does not have: `PUT /api/news/1` | the router | `Allow` |
| `409 Conflict` | a news item or source with this `url` already exists (`IntegrityError`); a webhook delivery with this id is still being processed (a rare race: the id is taken, the job is not created yet) | `create_news`, `create_source`, `scrape_webhook` | — |
| `413 Content Too Large` | the request body is larger than 1 MiB (`MAX_BODY_SIZE`), even before JSON parsing and token check | FastAPI (`max_body_size`, step 8); behind nginx, nginx itself (`client_max_body_size 1m`) | — |
| `422 Unprocessable Content` | parameters and body did not pass validation; `pages` not from rbc.ua; `null` in `PATCH`; the `POST /api/news` body did not pass `NewsItem`; the webhook body is not a `ScrapeRequest` | FastAPI; manual `HTTPException(422, ...)` | — |
| `429 Too Many Requests` | a limit: scraping is `RATE_LIMIT_REQUESTS` per `RATE_LIMIT_WINDOW`, analysis is `ANALYZE_RATE_LIMIT`, login is `LOGIN_RATE_LIMIT` per `LOGIN_RATE_WINDOW` from one address; login under one name is `LOGIN_FAIL_LIMIT` failures per `LOGIN_FAIL_WINDOW` from all addresses | the `rate_limit` middleware; `LoginGuard` in `admin_token` | `Retry-After`, `X-RateLimit-Limit`, `X-RateLimit-Remaining` |
| `500 Internal Server Error` | an unhandled exception; a failed `COMMIT` (exactly `500`, not `201`, thanks to `scope="function"`); the response did not pass `response_model` | FastAPI / Starlette; the body is `internal_error` (step 4) | `X-Request-ID` |
| `502 Bad Gateway` | the LLM provider did not answer or the answer did not pass the schema; the RSS source is unavailable, too large or not RSS | `llm_error_handler`, `fetch_source` | — |
| `503 Service Unavailable` | database or Redis unavailable (`/health/ready`); login while Redis is unavailable (the login limit is fail-closed); admin access not configured; LLM not configured; the breaker is open; the webhook is off; the bot is off or in polling mode | `ready`, `rate_limit`, `get_admin_settings`, `get_llm_client`, `llm_error_handler`, `get_webhook_secret`, `telegram_webhook` | `Retry-After` when the breaker is open and on login without Redis |

nginx stands in front of the API (`nginx/nginx.conf`, step 11): it answers `200 ok` on `/nginx-health` by itself, `413` for a
body larger than `client_max_body_size 1m` (without nginx the application gives the same `413`: `max_body_size`, step 8) and `502` if `api` is not ready yet
([depends_on and Migrations](../tutorials/11_compose_deploy/startup_order.md)).

## Codes in a run { #run }

A script in a temporary folder runs `news_hub.api:app` of step 12 (SQLite, fakeredis, a configured admin, no LLM,
webhook or bot). The request labels and messages in the output are in Ukrainian; in order they are: no token (`без токена`), an invalid token, a foreign host in `pages`, a trailing slash, a duplicate url, no LLM, a webhook without a secret, and the 6th login attempt:

```text
GET /health/ready                        200   {"status":"ok","checks":{"database":"ok","redis":"ok"}}
POST /api/scrape без токена              401 Bearer  {"detail":"потрібен токен: Authorization: Bearer <access_token>"}
POST /api/scrape недійсний токен         401 Bearer  {"detail":"недійсний токен"}
POST /api/scrape snapshot                200   {"source":"snapshot","mode":"async","total_time":0.0,"pages":[],"news_found":168,…
POST /api/scrape pages=чужий хост        422   {"detail":[{"type":"value_error","loc":["body","pages"],"msg":"Value error, сервер заванта…
GET /api/news/999                        404   {"detail":"новини 999 немає"}
GET /api/news/abc                        422   {"detail":[{"type":"int_parsing","loc":["path","news_id"],"msg":"Input should be a valid i…
GET /api/news/ (слеш)                    307
PUT /api/news/1                          405   {"detail":"Method Not Allowed"}
POST /api/news дублікат url              409   {"detail":"новина з url https://www.rbc.ua/rus/news/…
PATCH title=null                         422   {"detail":[{"type":"value_error","loc":["body","title"],"msg":"Value error, поле не може б…
DELETE /api/news/{id}                    204
POST /api/scrape/jobs                    202   {"job_id":"10ea3549f1f4","kind":"scrape","status":"queued","source":"snapshot",…
POST /api/news/1/analyze без LLM         503   {"detail":"LLM не налаштовано: задай GEMINI_API_KEY (або LLM_PROVIDER=anthropic + ANTHROPI…
POST /api/sources 127.0.0.1              400   {"detail":"заборонена адреса: адреса 127.0.0.1 — loopback: сервер туди не звертається"}
POST /api/webhooks/scrape без секрету    503   {"detail":"webhook вимкнено: задай WEBHOOK_SECRET"}
POST /api/telegram/webhook               503   {"detail":"бот вимкнений або працює через polling"}
6-та спроба входу                        429  300 {"detail":"забагато запитів: 5 за 300 с; спробуй через 300 с"}
```

The login limit counts **all** attempts, successful ones too: here the first attempt was successful, so the sixth gets `429`.

The second run is with `WEBHOOK_SECRET` (the same step 12, SQLite, fakeredis). A repeated webhook, the login counter
by name and the security headers. The lines show, in order: a new delivery, the same delivery with a new signature, the same `job_id`, a webhook without and with a bad `X-Webhook-Delivery`, the 6th login attempt from one address, 15 more failures (20 in total), the right password after 20 failures, another name, the headers:

```text
webhook, нова доставка                   202  {"job_id":"aaad7d8b273a","kind":"scrape","status":"queued","source":"snapshot","mode":"asy
webhook, та сама доставка, новий підпис  200  {"job_id":"aaad7d8b273a","kind":"scrape","status":"done","source":"snapshot","mode":"async
   той самий job_id: True
webhook без X-Webhook-Delivery           401  {"detail":"X-Webhook-Delivery: 8–64 символи A-Z a-z 0-9 _ -"}
webhook, X-Webhook-Delivery=abc          401  {"detail":"X-Webhook-Delivery: 8–64 символи A-Z a-z 0-9 _ -"}
6-та спроба входу з однієї адреси        429 300 {"detail":"забагато запитів: 5 за 300 с; спробуй через 300 с"}
   ще 15 невдалих (разом 20): [401]
правильний пароль після 20 невдач        429 900 {"detail":"забагато невдалих входів під цим іменем; спробуй через 900 с"}
інше ім'я                                401  {"detail":"неправильне ім'я або пароль"}
заголовки /api/news: {'x-content-type-options': 'nosniff', 'x-frame-options': 'DENY', 'referrer-policy': 'no-referrer', 'cross-origin-opener-policy': 'same-origin', 'content-security-policy': "default-src 'none'; frame-ancestors 'none'"}
/docs: 200 CSP: None | X-Frame-Options: DENY
```

- Before the "15 more failures" the script lifts the per-address limit (`LIMITS["login"] = (1000, 300)`): this is what an attack from
  many addresses looks like. The sixth attempt, rejected by the middleware, did not reach `admin_token` and does not count as a failure under the name:
  five before it plus fifteen make twenty.
- After the limit even the right password gets `429`, while another name still gets the ordinary `401`.
- Earlier, a repeat of the same delivery with a new signature started the scraping a second time, and only a byte-for-byte copy
  got `409` ([before → after](../08_security/webhooks_and_signatures.md#news-hub-replay)).

## By endpoint { #endpoints }

The "OpenAPI" column is what you see in `/docs` (`app.openapi()`); "also" lists codes the code produces but the schema does not describe:
`AdminDep` (`401`, `403`, `503`), middleware (`429`), manual `HTTPException`.

| Method and path | OpenAPI | Also | Admin |
|---|---|---|---|
| `GET /health` | 200 | — | — |
| `GET /health/ready` | 200, 503 | — | — |
| `GET /api/news` | 200, 422 | — | — |
| `DELETE /api/news` | 200 | 401, 403, 503 | yes |
| `POST /api/news` | 201, 409, 422 | 401, 403, 503 | yes |
| `GET /api/news/search` | 200, 422 | — | — |
| `GET /api/news/count` | 200 | — | — |
| `GET /api/news/stats` | 200 | — | — |
| `GET /api/news/{news_id}` | 200, 404, 422 | — | — |
| `PATCH /api/news/{news_id}` | 200, 404, 422 | 401, 403, 503 | yes |
| `DELETE /api/news/{news_id}` | 204, 404, 422 | 401, 403, 503 | yes |
| `POST /api/scrape` | 200, 422 | 401, 403, 429, 503 | yes |
| `POST /api/scrape/jobs` | 202, 422 | 401, 403, 429, 503 | yes |
| `GET /api/scrape/jobs/{job_id}` | 200, 404, 422 | 401, 403, 503 | yes |
| `POST /api/news/{news_id}/analyze` | 200, 404, 422, 502, 503 | 401, 403, 429 | yes |
| `POST /api/analyze/jobs` | 202, 422 | 401, 403, 429, 503 | yes |
| `GET /api/analyze/jobs/{job_id}` | 200, 404, 422 | 401, 403, 503 | yes |
| `POST /api/admin/token` | 200, 401, 422, 429 | 503 | — |
| `GET /api/sources` | 200 | 401, 403, 503 | yes |
| `POST /api/sources` | 201, 400, 409, 422 | 401, 403, 503 | yes |
| `DELETE /api/sources/{source_id}` | 204, 422 | 401, 403, 404, 503 | yes |
| `POST /api/sources/{source_id}/fetch` | 200, 400, 422, 502 | 401, 403, 404, 503 | yes |
| `POST /api/webhooks/scrape` | 200, 202, 401, 409 | 422, 503 | HMAC signature |
| `POST /api/telegram/webhook` | 200, 401, 503 | 400 | Telegram secret |

`POST /api/analyze/jobs` does not call the model: the analysis runs after the response, and provider failures end up in the
job status (`GET /api/analyze/jobs/{job_id}`), not in the response code.

## How to check yourself { #check }

```bash
cd steps/12_ci_cd
python -c "from news_hub.api import app
for p, ops in app.openapi()['paths'].items():
    for m, o in ops.items(): print(m.upper(), p, sorted(o['responses']))"
grep -n "HTTPException(\|status_code=" news_hub/*.py
```

Where this is covered: `401`/`403`: [FastAPI Admin Login: JWT, bcrypt and Attempt Limits](../tutorials/08_security/admin_jwt.md); `409`, `204`:
[CRUD](../tutorials/03_sqlalchemy_alembic/crud.md); `429`: [Rate limit](../tutorials/04_middleware_redis/rate_limit.md);
`202`: [Background scraping](../tutorials/04_middleware_redis/background_jobs.md); LLM `502`/`503`:
[Circuit breaker](../tutorials/07_llm_api/circuit_breaker.md); `400` SSRF: [SSRF](../tutorials/08_security/ssrf.md);
webhooks: [FastAPI Webhook Example: HMAC Signature, Replay Protection](../tutorials/08_security/webhooks.md); `/health/ready`:
[Docker Healthcheck without curl and Graceful Shutdown](../tutorials/10_docker/health_shutdown.md); `500` instead of `201`:
[A session per request](../tutorials/03_sqlalchemy_alembic/session_per_request.md#result).

**Official documentation:** [MDN: HTTP status codes](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Status): the meaning of each code; [Response Status Code](https://fastapi.tiangolo.com/tutorial/response-status-code/): which code to return; [Handling Errors](https://fastapi.tiangolo.com/tutorial/handling-errors/): `HTTPException` and your own handlers.
