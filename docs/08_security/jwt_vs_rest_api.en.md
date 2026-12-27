---
title: "JWT vs REST API: What Is the Difference and What to Choose"
description: "JWT and REST API are not alternatives: REST describes addresses and methods, JWT proves who sent the request. When to use a JWT, a session or an API key."
---

# JWT vs REST API: What Is the Difference and What to Choose

> **The short answer.** They are not two alternatives. A **REST API** is a way to arrange addresses, methods and responses: *what* can be done. A **JWT** is a pass that the client adds to a request: *who* is making it. A REST API can work with a JWT, with a session in a cookie, with an API key, or with no login at all. The real choice is **JWT, session or API key**.
> Code: [`jwt_vs_rest_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/jwt_vs_rest_demo.py).

## Story: a strange question from Taras { #story }

Taras starts on the mobile app for the notes and writes to Dmytro:

— I read that REST is outdated and everyone does JWT now. What do you have: REST or JWT?

Dmytro opens his code and gets lost. He has `GET /notes`, and he has a token. So what does he have?

??? question "Think: can you remove the token from an API and keep REST? And remove REST and keep the token?"
    The first: yes. A public list of news answers anybody, there is no token in it, and it is still REST.

    The second: also yes. The same token can be sent to GraphQL or over a WebSocket. So they do not replace each other: they answer different questions.

## Three pains hidden in this question { #pains }

1. "What should I choose: REST or JWT?" compares things from different shelves.
2. "I will take JWT because it is for APIs." But why not a cookie or a key?
3. "Logged out means no access." With a JWT this is not true, and people find out too late.

## The idea: shelves and a pass { #idea }

Imagine a library. **REST** is how everything in it is arranged: the shelves have addresses, a book can be taken, returned, ordered. **JWT** is the pass at the entrance. The shelves do not change if you hand out numbered tags instead of passes.

| | REST API | JWT |
|---|---|---|
| What it is | a style of building an API | a format of a signed token |
| What it answers | which resources exist and what can be done with them | who sent the request |
| What it looks like | `GET /notes`, `201 Created` | `Authorization: Bearer eyJ…` |
| Where it is described | [Roy Fielding's dissertation](https://ics.uci.edu/~fielding/pubs/dissertation/rest_arch_style.htm) | [RFC 7519](https://www.rfc-editor.org/rfc/rfc7519) |
| Can it live without the other | yes | yes |

More about each: [REST in practice](../01_http_and_rest/README.md) and [JWT step by step](authentication.md).

## Checking it with code { #code }

Let one resource, `/notes`, have **three** ways to recognise a person. The whole difference lives in one dependency:

```python title="jwt_vs_rest_demo.py (fragment)"
def current_user(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
    x_api_key: Annotated[str | None, Header()] = None,
) -> str:
    user = None
    if authorization and authorization.startswith("Bearer "):
        try:
            user = jwt.decode(authorization.removeprefix("Bearer "), DEMO_KEY, algorithms=["HS256"],
                              options={"require": ["exp", "sub"]})["sub"]
        except jwt.InvalidTokenError:
            pass
    elif x_api_key:
        user = find(api_keys, x_api_key)
    else:
        user = find(sessions, request.cookies.get("sid"))
    if user is None:
        raise HTTPException(401, "увійдіть")
    return user


UserDep = Annotated[str, Depends(current_user)]


@app.get("/notes")
def list_notes(user: UserDep) -> list[str]:                 # the resource does not know how the person logged in
    return NOTES[user]
```

(`"увійдіть"` means "log in".)

??? question "Think: what changes in `list_notes` if a cookie arrives instead of a JWT?"
    Nothing. The endpoint asks for a user and gets a user. In the output below the lines are: no pass, session cookie, JWT in a header, API key.

    ```text
    --- 1. REST без посвідчення
       GET /notes             → 401 {'detail': 'увійдіть'}
    --- 2. той самий GET /notes, три посвідчення
       cookie сесії           → 200 ['Купити молоко']
       JWT у заголовку        → 200 ['Купити молоко']
       API-ключ               → 200 ['Купити молоко']
    ```

    The address, the method and the response are the same. This is the proof that REST and JWT do not compete. The first pain is closed.

A real project does not keep so many ways in one API: it chooses one or two. Here they stand side by side only for comparison.

## Why JWT so often stands next to REST { #stateless }

One of the rules of REST is **no state**: every request carries everything needed to understand it, and the server does not remember the conversation. A JWT fits this rule well, because the data about the person is in the token itself.

??? question "Think: Olena made a hundred requests. How many times did the server look her up in storage, with a session and with a JWT?"
    The first line is the session cookie, the second is the JWT:

    ```text
    --- 3. скільки разів сервер ходив у сховище за 100 запитів
       cookie сесії           → 100
       JWT у заголовку        → 0
    ```

    A session is a numbered tag: every time you have to look up whose it is. A JWT is checked by its signature, without storage. That is convenient when there are several services and they have no shared database.

But zero lookups have a price. The server asks nobody, so nobody can tell it that the pass is no longer valid.

## What happens after logout { #logout }

Olena presses "Log out". Earlier somebody managed to copy both her cookie and her token (the old cookie is the first line, the old JWT is the second):

```text
--- 4. Олена вийшла
   стара cookie           → 401 {'detail': 'увійдіть'}
   старий JWT             → 200 ['Купити молоко']
```

The session record has been deleted, and the tag no longer means anything. The token works until its `exp`, in the example for up to 15 more minutes. The app can erase its own copy, but the copy in somebody else's hands works.

This is not a bug in the code but a property of the method. It is reduced by a short `exp` and a [list of revoked tokens](authentication.md#revocation). As soon as such a list appears, the server goes to storage again, and the main advantage of JWT shrinks.

## So what to choose { #choose }

Start not with the name but with **who the client is**:

| Client | What to take | Why |
|---|---|---|
| a website in a browser on your domain | **a session in a cookie** (`HttpOnly`, `Secure`, `SameSite`) | logout works at once, JavaScript does not see the pass; you need [protection against CSRF](authentication.md#csrf) |
| a mobile app | **JWT**: a short access token and a refresh token | cookies are awkward there, and a header is simple; refresh gives [logout and revocation](authentication.md#refresh) |
| a script or another program of one person | **an API key** | there is no login form; a key is issued and cancelled separately |
| several of your own services talking to each other | **JWT** with `aud` | each checks the signature itself, without a shared session database |
| login through Google or GitHub | **OAuth2 / OpenID Connect** | this is a login protocol; a JWT in it is only the format of one of the tokens |
| open data | nothing | a public REST API is a REST API too; do not forget [a request limit](../06_middleware_cache_jobs/rate_limiting.md) |

So the answer to Taras is: "A REST API with JWT, because you have a mobile app." If Dmytro were making a website for Olena on the same domain, the answer would be "a REST API with a session". The second pain is closed.

## What FastAPI does not solve here { #limits }

- **The choice of method.** `OAuth2PasswordBearer`, `APIKeyCookie` and `APIKeyHeader` are equally easy to plug in. FastAPI will not tell you that a session is better for your site.
- **Logout.** Revoking tokens is your code and your storage.
- **Permissions.** The pass says *who* came. Whether this person may see somebody else's note is decided by [authorization](authorization.md).
- **Protecting the channel.** In all three methods whoever brings the pass is its owner. Without HTTPS they are equally easy to steal.

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| treating JWT as encryption | an e-mail or a role in the payload is visible to everyone | only an id in the token; [anyone can read the payload](authentication.md#jwt-checks) |
| "REST requires JWT" | needless complexity on an ordinary website | REST requires you not to keep the state of a conversation, and you choose the login method |
| a token for a week, "so as not to log in again" | a stolen token works for a week | access for minutes, refresh separately |
| `401` and `403` used at random | the client does not know whether to log in again | `401`: I do not know who you are; `403`: I know, but you may not |

## Check yourself { #questions }

??? question "A service accepts `POST /login` and returns a JWT, and then `POST /getNotes`, `POST /deleteNote`. Is it a REST API?"
    The token has nothing to do with it. The addresses are named after actions, and the method is always the same, so these are function calls over HTTP, not resources. A JWT does not make an API RESTful.

??? question "Olena changed her password. Will the old JWT stop working?"
    By itself, no: the signature and the expiry are still correct. You need a check that knows about the change, for example [a token version number on the user](authentication.md#revocation).

??? question "Why did the cookie give 401 after logout, although its value did not change?"
    The value itself means nothing, it only points to a record in storage. The record was deleted, and there is nothing to point to.

## Run it { #run }

```bash
cd examples/security
pip install -r requirements.txt
python jwt_vs_rest_demo.py
```

**Change one thing.** Make `exp` five seconds, put `time.sleep(6)` before the last line and see what the "old JWT" answers now.

Next: [Authentication: sessions, JWT and OAuth2](authentication.md), the same token built by hand and then with checks, refresh and revocation. The official tutorial: [FastAPI Security](https://fastapi.tiangolo.com/tutorial/security/). OWASP also gives advice on sessions: [Session Management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).
