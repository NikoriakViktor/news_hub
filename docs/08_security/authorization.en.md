---
title: "FastAPI Authorization: Roles, Scopes and Object Access"
description: "FastAPI authorization with examples: role-based access control, scopes, checking who owns a record, the IDOR (BOLA) vulnerability and extra fields."
---

# FastAPI Authorization: Roles, Scopes and Object Access

**In short.** Authentication says who sent the request, and authorization says what they may do. In FastAPI check three things: whether this endpoint is allowed (a role in `Depends`), whether this record belongs to the user (an `owner_id` condition in the database query), and which fields may be changed (a separate input model).

> **What you will take away from this chapter.** You already know how the server finds out **who** sent a request ([Authentication](authentication.md)). Now comes the second question: **what is this person allowed to do**. First you will see it in pure Python, on a dictionary with three notes, and understand why the rule "only your own" is so easy to forget. Then we will go through three levels of authorization in FastAPI, from simple to complex: may you use this **endpoint**, may you touch this **record**, which **fields** may be set and seen. Finally, scopes (permissions inside a token, the "Advanced" section of the FastAPI documentation) and an application with two entrances, an API and a Telegram bot, with the same rules. Code: [`examples/security/authz_plain.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/authz_plain.py), [`authz_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/authz_app.py), [`authz_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/authz_demo.py); versions: FastAPI 0.168.1, PyJWT 2.15.

## Story: Taras Reads Someone Else's Note { #story }

Dmytro is writing the backend of the notes app. It has two users: **Olena** and **Taras**. Both can log in: the server issues a token, and it recognizes every request that carries a token. Olena wrote herself note number `2`, "Подарунок Тарасу" ("A present for Taras"). It is a surprise.

In the app Taras sees his own note: the address `GET /notes/3`. He has a habit of putting his friend to the test, and tries `GET /notes/2`. The server answers `200` and shows "Подарунок Тарасу".

??? question "Think: Taras's token is real, the server checked it. What went wrong then?"
    The server answered the question "**who** are you?": "Taras, the token is correct". But it did not ask the second question: "is Taras **allowed** to see this particular note?". The first question is **authentication**, the second is **authorization**. Checking the token is not enough: it lets you into the application, not into every record in it.

## First, Plain Python { #plain-python }

No FastAPI and no tokens. A user is just a string with a name, the notes are a dictionary. The function `get_note_naive` returns a note by its number and only checks that it exists:

```python title="authz_plain.py (fragment)"
NOTES = {
    1: {"owner": "olena", "title": "Пароль від Wi-Fi"},
    2: {"owner": "olena", "title": "Подарунок Тарасу"},
    3: {"owner": "taras", "title": "Список Тараса"},
}


def get_note_naive(user: str, note_id: int) -> tuple[int, object]:
    """Only checks that the record exists. Who asks does not matter."""
    note = NOTES.get(note_id)
    if note is None:
        return 404, "нотатки немає"
    return 200, note["title"]


def get_note_checked(user: str, note_id: int) -> tuple[int, object]:
    """The same function with the rule "only your own"."""
    note = NOTES.get(note_id)
    if note is None or note["owner"] != user:
        return 404, "нотатки немає"                    # someone else's = it does not exist
    return 200, note["title"]
```

```text
--- 1. без перевірки власника
   olena  get_note_naive(  2)   -> (200, 'Подарунок Тарасу')
   taras  get_note_naive(  2)   -> (200, 'Подарунок Тарасу')
   taras  get_note_naive(999)   -> (404, 'нотатки немає')
--- 2. з перевіркою власника
   olena  get_note_checked(  2) -> (200, 'Подарунок Тарасу')
   taras  get_note_checked(  2) -> (404, 'нотатки немає')
   taras  get_note_checked(999) -> (404, 'нотатки немає')
```

(In the output: `без перевірки власника` is "without an owner check", `з перевіркою власника` "with an owner check", `нотатки немає` "there is no such note".)

`get_note_naive` has a `user` parameter, but the function does not use it. This is exactly what the vulnerability from the story looks like: we know "who is asking", but there is no check. The second version adds one condition, `note["owner"] != user`, and Taras gets the same answer as for a note that does not exist.

Now Dmytro adds a second function, renaming a note:

```python title="authz_plain.py (fragment)"
def rename_note(user: str, note_id: int, title: str) -> tuple[int, object]:
    """A second function. The owner rule has to be written again, and it was forgotten."""
    note = NOTES.get(note_id)
    if note is None:
        return 404, "нотатки немає"
    note["title"] = title
    return 200, note["title"]
```

```text
--- 3. друга функція, правило забули
   taras  rename_note(2, 'Зламано') -> (200, 'Зламано')
   olena  get_note_checked(2)       -> (200, 'Зламано')
```

(`друга функція, правило забули` means "a second function, the rule was forgotten"; `Зламано` means "Hacked".)

??? question "Think: reading is already protected. What hurts in this approach when there are twenty functions?"
    Three things.

    1. **The rule is repeated in every function.** Reading, renaming, deleting, listing, and each one has its own `if owner != user`. The third line of output shows what happens when one of them forgot it: Taras renamed Olena's note, although he cannot read it.
    2. **Nothing hints at a forgotten check.** The code works, the "Olena reads her own note" tests are green. The mistake shows only when somebody deliberately tries someone else's number.
    3. **Which code to return is a decision too.** For someone else's note `get_note_checked` returns `404`, the same as for a missing one. Why not `403 Forbidden`? Because `403` would confirm that note number `2` exists, it just is not yours. Details are in the [BOLA](#bola) section.

    FastAPI will help with the first two: the rule can be moved into a **dependency** that returns an already checked object, and without it the endpoint simply does not get the note.

## The Problem { #problem }

Back to a real API. Taras has logged in, the token is real. `GET /api/notes/2` returns Olena's note, because the endpoint checked **that** the request comes from someone logged in, but did not check **whose** note it is.

This is the most common API vulnerability. In the OWASP API Security Top 10 2023 list (OWASP is an open security community that keeps lists of the most common vulnerabilities) it is first, API1:2023: there is authentication, there is no authorization.

Why it is so hard to notice:

- it is **not visible in `/docs`**: the endpoint looks protected, because it requires a token;
- the "no token → `401`" tests **do not catch it**: with a token everything works;
- it **comes back** every time somebody adds a new endpoint, a new version of the API or a new entrance into the application. For example, a Telegram bot does the same as the API, but the rule "who may change" was forgotten in it.

## Mental Model { #mental-model }

An everyday analogy. A pass to a business center is checked by the guard at the entrance: "do you work here?" That is **authentication**. But with the pass you cannot open any office you like: the key to office `214` is held only by those who work there. That is **authorization**. And in the office there may be a cabinet with documents that only the accountant opens.

Authentication answers "who are you", authorization "what may you do". The second has three levels, and each is checked separately:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    R["request<br>PATCH /notes/1"] --> A{"who are you?<br>token"}
    A -- "unknown" --> E401["401"]
    A -- "Taras" --> F{"function:<br>may you PATCH?"}
    F -- "no" --> E403a["403<br>(BFLA)"]
    F -- "yes" --> O{"object:<br>may you, this note?"}
    O -- "does not see it" --> E404["404<br>(BOLA)"]
    O -- "sees, cannot change" --> E403b["403"]
    O -- "yes" --> P{"fields:<br>which can be set?"}
    P -- "owner_id" --> E422["422<br>(BOPLA)"]
    P -- "title" --> OK["200"]

    class R step
    class A,F,O,P decision
    class E401,E403a,E404,E403b,E422 error
    class OK success
```

The three abbreviations in the diagram are names of OWASP items. Let us decode them right away:

- **BFLA** (Broken Function Level Authorization): broken authorization at the **function** level: an ordinary user calls an admin endpoint. As in the business center: the pass opened the server room.
- **BOLA** (Broken Object Level Authorization): at the **object** level: a user gets someone else's record by its number. The key to your office fits the neighbor's one.
- **BOPLA** (Broken Object Property Level Authorization): at the **property** (field) level: a user sets or sees a field they should not. You entered your own office legally, but rewrote the plate with the owner's name on the door.

| Level | Question | OWASP API Top 10 2023 | In FastAPI |
|---|---|---|---|
| function | may you use this **endpoint** (an admin one, a writing one)? | API5 Broken Function Level Authorization | `Security(..., scopes=[...])`, `dependencies=[...]` on a route or router |
| object | may you touch **this record** (someone else's note by id)? | API1 Broken Object Level Authorization | filtering by owner in the database query, a dependency that returns an allowed object |
| property | which **fields** may be set and seen? | API3 Broken Object Property Level Authorization | separate request and response models, `extra="forbid"`, `response_model` |

The first level is visible from the route. The second and third only from the data, which is why they get forgotten.

??? question "Think: in the diagram `401` and `403` are two different refusals. How do they differ for the client?"
    `401 Unauthorized` means "I do not know who you are": there is no token or it is invalid. The client can log in again and retry. `403 Forbidden` means "I know who you are, and you may not". Logging in again changes nothing. The name `401` is historically unfortunate: in essence it is "unauthenticated". The difference between the codes is in [HTTP Status Codes for REST APIs: List and When to Use](../01_http_and_rest/status_codes.md).

### The Example on This Page { #example }

All the steps below work on one application, [`authz_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/authz_app.py). It has three users (Olena, Taras and an admin), three notes and group `10`, in which Olena and Taras are together. Each vulnerability is shown next to its fix: `/v1` is how it happens, `/v2` is how it should be. The script [`authz_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/authz_demo.py) sends requests through `TestClient`, without a network.

Who the user is gets decided by one dependency, `current_user`: it reads the token from the header `Authorization: Bearer …`, checks it and returns a `User`. How this works you saw on the [Authentication](authentication.md) page. Here an alias is enough for us:

```python title="authz_app.py (fragment)"
Anyone = Annotated[User, Depends(current_user)]      # anyone who has logged in
```

## Step 1. Checking the Function: BFLA { #bfla }

The simplest level. The application has an admin action, deleting a user. Dmytro's thinking went: "the route is hidden, it is not visible in `/docs`, an ordinary user does not know about it".

```python title="authz_app.py (fragment)"
@app.delete("/v1/users/{user_id}", include_in_schema=False)            # "it is not visible in /docs anyway"
def delete_user_v1(user_id: int, user: Anyone) -> dict[str, int]:
    ...

@app.delete("/v2/users/{user_id}")
def delete_user_v2(user_id: int, user: Annotated[User, Security(current_user, scopes=["users:delete"])]):
    ...
```

`/v1` requires only a login (`Anyone`). `/v2` also requires the permission `users:delete`. For now read `Security(current_user, scopes=["users:delete"])` as "the same `current_user`, but demand the permission `users:delete` in the token". What permissions (scopes) are and how they work is in [step 4](#scopes).

??? question "Think: Taras is an ordinary user. What will he get on `DELETE /v1/users/1` if the route is not in `/docs`?"
    `200`. `include_in_schema=False` removes the route only from the documentation, not from the application:

    ```text
    --- 6. API5 BFLA: адмін-функція звичайному користувачу
       /v1/users/{id} в OpenAPI: False
       Тарас DELETE /v1/users/1                 → 200 {'deleted': 1}
       Тарас DELETE /v2/users/1                 → 403 {'detail': 'бракує scope: users:delete'}
       адмін DELETE /v2/users/2                 → 200 {'deleted': 2}
    ```

    (`адмін-функція звичайному користувачу` means "an admin function for an ordinary user", `бракує scope` "scope missing".)

- **A hidden route is not a protected one.** `include_in_schema=False` hides it from `/docs` but not from the network. Admin paths get guessed by pattern (`/admin/...`, `DELETE` instead of `GET`, `/v1/` next to `/v2/`).
- **Put rights on the router level**, not on each route: `APIRouter(prefix="/admin", dependencies=[Security(current_user, scopes=["admin"])])`, and a new route in the router is protected automatically. Dependencies in `dependencies=[...]` run for every route but pass nothing into the function: it is enough for them to raise `401` or `403`. About this technique: [Dependencies](../03_fastapi_core/dependencies.md).
- **A test that nothing is forgotten**: walk through all routes of the application and compare them with an explicit list of public ones. News Hub does this ([API Security Testing in Python: Attacks as pytest Tests](../tutorials/08_security/security_tests.md#public)), and so does the [OWASP API9 inventory](owasp_api_top10.md#api9).

The simplest form of a function check is a role: "admin or not". News Hub does it this way: one dependency `require_admin` and `dependencies=[AdminDep]` on the admin operations ([below](#news-hub)).

## Step 2. Checking the Object: BOLA { #bola }

Now the story from the top of the page, already in FastAPI. `/v1` repeats `get_note_naive` from plain Python: there is a user `user`, but nobody asks about them. `/v2` moves the rule into the dependency `readable_note`:

```python title="authz_app.py (fragment)"
@app.get("/v1/notes/{note_id}", response_model=NoteOut)
def get_note_v1(note_id: int, user: Reader) -> Note:
    return note_or_404(note_id)                                         # there is authentication, there is no authorization


def readable_note(note_id: int, user: Reader) -> Note:
    note = notes.get(note_id)
    if note is None or not can_read(user, note, groups[user.id]):
        raise HTTPException(404, detail="нотатки немає")               # someone else's = it does not exist
    return note


@app.get("/v2/notes/{note_id}", response_model=NoteOut)
def get_note_v2(note: Annotated[Note, Depends(readable_note)]) -> Note:
    return note
```

`Reader` is the same user as `Anyone`, with the permission to read (we will look at it in [step 4](#scopes)). `can_read` is the rule "who sees a note": the author, a member of the note's group, or anyone if the note is public:

```python title="authz_app.py (fragment)"
def can_read(user: User, note: Note, user_groups: frozenset[int]) -> bool:
    return note.owner_id == user.id or bool(note.group_ids & user_groups) or note.is_public
```

??? question "Think: note `2` is Olena's private note, `1` is a note of group `10`, `999` does not exist at all. What will Taras get from `/v1` and `/v2`?"
    ```text
    --- 1. API1 BOLA: чужа нотатка за id
       Тарас GET /v1/notes/2 (особиста Олени)   → 200 {'id': 2, 'title': 'Подарунок Тарасу'}
       Тарас GET /v2/notes/2 (особиста Олени)   → 404 {'detail': 'нотатки немає'}
       Тарас GET /v2/notes/1 (нотатка групи)    → 200 {'id': 1, 'title': 'Пароль від Wi-Fi'}
       Тарас GET /v2/notes/999 (немає)          → 404 {'detail': 'нотатки немає'}
    ```

    (`особиста Олени` means "Olena's private one", `нотатка групи` "a group note", `немає` "does not exist".)

    `/v1` handed out the surprise. `/v2` answers the same way for someone else's note and for a nonexistent one, and shows the group note: Taras is in group `10`.

- **The dependency returns an already allowed object.** The endpoint cannot "forget" the check: without `readable_note` it does not get the note at all. It is the same technique as `get_news_or_404` in News Hub, only with an access condition. This also cures the first pain of plain Python: the rule is written once, and every endpoint asks for a ready note.
- **Someone else's note is `404`, like a nonexistent one.** A `403` would confirm that the note with id `2` exists, which is already a leak: by trying ids you can see how many records there are and which numbers are taken.
- **In a real database the check is in the query**, not after it: `select(NoteRow).where(NoteRow.id == note_id, NoteRow.owner_id == user.id)`. The list too: `GET /notes` filters by owner in SQL, not "load everything and throw away the others".
- **UUID instead of `int` does not cure BOLA.** It is harder to guess, but ids get into links, logs, emails. The access check is needed all the same.

### Sees It but Cannot Change It { #read-vs-write }

When several people see a record (a group note), the rule splits into two: who **sees** and who **changes**. Remember `rename_note` from plain Python: reading was protected, changing was not. So the rule for changing is a separate function:

| Who | Sees | Changes and deletes |
|---|---|---|
| the author | yes | yes |
| a member of the note's group | yes | no, `403` |
| another user | no, `404` | no, `404` |

```python title="authz_app.py (fragment)"
def can_edit(user: User, note: Note) -> bool:
    """ONE rule for all entrances: the author or an admin changes. A group member only reads."""
    return note.owner_id == user.id or user.role == "admin"
```

`PATCH /v2/notes/{note_id}` first takes the note through `readable_note`, then asks `can_edit`:

```python title="authz_app.py (fragment)"
@app.patch("/v2/notes/{note_id}", response_model=NoteOut)
def patch_note_v2(body: NoteUpdate, user: Writer, note: Annotated[Note, Depends(readable_note)]) -> Note:
    if not can_edit(user, note):
        raise HTTPException(403, detail="змінювати може лише автор")   # they see it, so 403 is honest
    note.title = body.title
    return note
```

??? question "Think: we have just said "someone else's is `404`". Why then does Taras get `403` on `PATCH /v2/notes/1`?"
    Because Taras sees note `1` (the group one) anyway: `GET /v2/notes/1` returned it with `200`. There is nothing to hide, so `403` is honest and more useful: the client knows the problem is the rights, not the number.

    ```text
    --- 3. учасник групи бачить, але не змінює
       Тарас PATCH /v2/notes/1                  → 403 {'detail': 'змінювати може лише автор'}
       Олена PATCH /v2/notes/1                  → 200 {'id': 1, 'title': 'Wi-Fi (новий)'}
    ```

    (`змінювати може лише автор` means "only the author can change it".)

    A stranger gets `404`, because `readable_note` fires before `can_edit`.

### Step by Step: `PATCH /v2/notes/1` from Taras { #trace }

Here is what happens to this request inside FastAPI, step by step. First the dependencies run (user, body, note), and only then the body of the endpoint function:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. current_user: scopes notes:write + notes:read"]
        direction LR
        a1["Taras's token<br>scope: notes:read notes:write"] --> a2{"all required<br>scopes there?"}
        a2 -- "yes" --> a3["user = taras"]
    end
    subgraph S2 ["2. NoteUpdate: the body"]
        direction LR
        b1["title: Hacked"] --> b2{"extra fields?<br>extra=forbid"}
        b2 -- "no" --> b3["body.title"]
    end
    subgraph S3 ["3. readable_note: the object"]
        direction LR
        c1{"note 1 exists and<br>can_read(taras)?"} -- "yes, group 10" --> c2["note 1"]
    end
    subgraph S4 ["4. can_edit: the action"]
        direction LR
        d1{"owner_id = taras<br>or admin?"} -- "no, owner = olena" --> d2["403 only the author<br>can change it"]
    end
    S1 --> S2 --> S3 --> S4

    class a1,b1 step
    class a2,b2,c1,d1 decision
    class a3,b3,c2 success
    class d2 error
```

## Step 3. Checking the Properties: BOPLA { #bopla }

The object is yours, the endpoint is allowed, and a problem is still possible. Two sides of one risk: the client **sets** a field they should not (mass assignment) or **sees** a field they should not (excessive data in the response).

`/v1` checks the owner for `PATCH` honestly, but takes the request body as a dictionary and copies **every** field into the note:

```python title="authz_app.py (fragment)"
@app.patch("/v1/notes/{note_id}", response_model=NoteOut)
async def patch_note_v1(note_id: int, request: Request, user: Writer) -> Note:
    note = note_or_404(note_id)
    if note.owner_id != user.id:
        raise HTTPException(403, detail="не твоя нотатка")
    for key, value in (await request.json()).items():                   # any field from the body
        setattr(note, key, value)
    return note
```

`/v2` accepts the body as a model with one field and forbids extra ones:

```python title="authz_app.py (fragment)"
class NoteUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
```

??? question "Think: Taras sends the body `{"title": "x", "owner_id": 1}` into his own note `3`. What happens in `/v1` and in `/v2`?"
    ```text
    --- 4. API3 масове присвоєння: owner_id у тілі
       Тарас PATCH /v1/notes/3 + owner_id=1     → 200 {'id': 3, 'title': 'x'}
       власник нотатки 3 тепер: 1 | Тарас її більше не змінить: 403
       Тарас PATCH /v2/notes/3 + owner_id=1     → 422 extra_forbidden ['body', 'owner_id']
    ```

    (`власник нотатки 3 тепер` means "the owner of note 3 is now", `Тарас її більше не змінить` "Taras can no longer change it".)

    `/v1` silently rewrote the owner: the note is now Olena's, and Taras will not change it any more. In the same way one could "plant" a note with an offensive title on a stranger. `/v2` answered `422` with the exact place: an extra field `owner_id` in the body.

The other side is what the server **gives back**. `/v1` returns the whole user, `/v2` goes through the response model `UserOut` with two fields:

```python title="authz_app.py (fragment)"
@app.get("/v1/users/me")
def me_v1(user: Anyone) -> dict[str, Any]:
    return user.__dict__


@app.get("/v2/users/me", response_model=UserOut)
def me_v2(user: Anyone) -> User:
    return user
```

```text
--- 5. API3 надмірні дані у відповіді
   GET /v1/users/me                         → 200 {'id': 2, 'name': 'taras', 'role': 'user', 'password_hash': '$argon2id$…taras', 'telegram_id': 1002}
   GET /v2/users/me                         → 200 {'id': 2, 'name': 'taras'}
```

(`надмірні дані у відповіді` means "excessive data in the response".)

- **`/v1` checked the owner and is vulnerable all the same.** `setattr` for every field of `request.json()` allowed `owner_id` to be changed. The response did not even show the change: `NoteOut` filters the fields. This is often how mass assignment stays unnoticed.
- **The request model is an allowlist of fields**; `extra="forbid"` makes the attempt visible (`422`). Analysis: [Mass assignment](../02_typing_and_pydantic/config_dict.md#mass-assignment).
- **The response model is an allowlist of what the client sees.** `return user.__dict__` gave away the password hash and the Telegram link. `response_model=UserOut` left two fields. Filtering on the client ("the frontend does not show it anyway") is not protection: the response is visible in DevTools. How `response_model` works: [Response and errors](../03_fastapi_core/responses_and_errors.md#response-model).
- **One model for both request and response** (`User` both ways) is the road to both mistakes at once.

## Step 4. Roles and Scopes { #scopes }

So far "may or may not" was decided in two ways: by the user's role (`user.role == "admin"`) and by the aliases `Reader`, `Writer`. Now let us see what is behind them. This is already the **Advanced** section of the FastAPI documentation, OAuth2 scopes.

A **role** describes a person ("admin", "user"). A **scope** (literally "extent", here a permission) is a string in the token that says what **this token** may do: "read notes", "delete users". At login the server turns the role into a set of scopes, and the endpoint checks the scope, not the role. That way you can issue the same user a token with fewer rights, for example to a script that only reads.

The business center analogy: the role is your job, a scope is the set of keys you took today. A courier who collects the mail gets the key to the mailbox from you, not the key to the office, although you have both.

```python title="authz_app.py (fragment)"
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token", scopes=SCOPES)


def current_user(security_scopes: SecurityScopes, token: Annotated[str, Depends(oauth2_scheme)]) -> User:
    authenticate = f'Bearer scope="{security_scopes.scope_str}"' if security_scopes.scopes else "Bearer"
    ...                                                       # decode → user, as on the "Authentication" page
    granted = set(claims.get("scope", "").split())
    missing = [s for s in security_scopes.scopes if s not in granted]
    if missing:
        raise HTTPException(403, detail=f"бракує scope: {' '.join(missing)}",
                            headers={"WWW-Authenticate": authenticate})
    return user


Reader = Annotated[User, Security(current_user, scopes=["notes:read"])]
Writer = Annotated[User, Security(current_user, scopes=["notes:write"])]
```

The new words in this code:

- **`SCOPES`** is a dictionary "permission name → description", for example `"notes:read": "читати свої нотатки"` ("read your own notes"). `OAuth2PasswordBearer(..., scopes=SCOPES)` describes these permissions in OpenAPI.
- **`SecurityScopes`** is a special parameter of a dependency. FastAPI itself puts into it the list of scopes required by the endpoint and all dependencies above it. `security_scopes.scopes` is a list, `security_scopes.scope_str` the same names separated by spaces.
- **`scope` in the token** is a space-separated string (`"notes:read notes:write"`), as OAuth2 requires. Hence `claims.get("scope", "").split()`.

- **`Security(dep, scopes=[...])`** is a `Depends` that also passes the list of required scopes into the `SecurityScopes` parameter of the dependency. Scopes **accumulate** along the dependency tree: `PATCH /v2/notes/{id}` takes `Writer` and `readable_note` (with `Reader`), so it requires both.
- **These scopes appear in OpenAPI**: `/docs` shows what each operation needs.
- **`401` or `403`.** No token or an invalid one: `401`. The token is real but a scope is missing: `403`, with `WWW-Authenticate: Bearer scope="..."` (RFC 6750 advises `error="insufficient_scope"` for this).

??? question "Think: Taras has a token with only `notes:read`. What will he get on `PATCH` of his own note `3` and on `GET` of the same note?"
    ```text
    --- 2. scopes: токен лише на читання
       PATCH з notes:read                       → 403 {'detail': 'бракує scope: notes:write'} | WWW-Authenticate: Bearer scope="notes:write"
       GET з notes:read                         → 200 {'id': 3, 'title': 'Список Тараса'}
       OpenAPI scopes: {'notes:read': 'читати свої нотатки', 'notes:write': 'змінювати свої нотатки', 'users:delete': 'видаляти користувачів (адмін)'}
       PATCH /v2/notes/{note_id} security: [{'OAuth2PasswordBearer': ['notes:write', 'notes:read']}]
    ```

    (`токен лише на читання` means "a read-only token".)

    The note is his own, but the token is "read only": `403`. The last line shows the accumulation: `PATCH` requires both `notes:write` (from `Writer`) and `notes:read` (from `readable_note`), although `notes:read` is not written in the endpoint's code.

### The Client Asks for Scopes, the Server Grants Them { #grant-scopes }

The OAuth2 login form has a `scope` field: the client **asks** for permissions. The example in the FastAPI documentation puts `form_data.scopes` into the token as it is and separately warns that you must not do this in a real application. If you copy the example without that warning:

```python title="authz_app.py (fragment)"
ROLE_SCOPES = {"user": {"notes:read", "notes:write"}, "admin": set(SCOPES)}


def grant_scopes(user: User, requested: list[str]) -> list[str]:
    """The client ASKS for scopes (login form, field scope), the server GRANTS only those the role allows."""
    return sorted(set(requested) & ROLE_SCOPES[user.role])
```

??? question "Think: in the login form Taras writes `scope=notes:read users:delete`. What happens if the server puts it into the token as it is?"
    ```text
    --- 7. scopes з форми входу: просить клієнт, дає сервер
       токен = запитані scopes; DELETE /v2/users/1 → 200 {'deleted': 1}
       grant_scopes(taras, ...): ['notes:read']
       токен = grant_scopes; DELETE /v2/users/1 → 403 {'detail': 'бракує scope: users:delete'}
    ```

    (`scopes з форми входу: просить клієнт, дає сервер` means "scopes from the login form: the client asks, the server grants".)

    An ordinary user wrote `scope=users:delete` in the form and got admin rights. The check in the endpoint was right, the **granting** was wrong. `grant_scopes` takes the intersection of what was asked for and what the role allows.

## Two Entrances, One Set of Rules { #two-entry-points }

The API is not the only way into the data. A Telegram bot, an admin panel, a background task from a queue, a CLI command: each of them performs the same actions. If the rule "who may change" lives in the endpoint, the bot will not have it. It is the same pain as with `rename_note` in plain Python, only now the second function lives in another file and is written by another person:

```python title="authz_app.py (fragment)"
def bot_edit_v1(app: FastAPI, telegram_id: int, note_id: int, title: str) -> str:
    """The bot checks only "is this our user?": the author rule was forgotten."""
    ...
    note.title = title


def bot_edit_v2(app: FastAPI, telegram_id: int, note_id: int, title: str) -> str:
    """The same as PATCH /v2: can_read → can_edit → NoteUpdate validation."""
    ...
    if not can_edit(user, note):
        return "змінювати може лише автор"
    note.title = NoteUpdate(title=title).title
```

??? question "Think: the API does not let Taras change the group note. And bot `v1`?"
    ```text
    --- 8. два входи: API і бот
       API: Тарас PATCH /v2/notes/1 → 403
       бот v1: Тарас /edit 1 → змінено: Зламано через бота
       бот v2: Тарас /edit 1 → змінювати може лише автор
       бот v2: Тарас /edit 2 → не знайдено
       бот v2: Олена /edit 1 → змінено: Wi-Fi (з бота)
    ```

    (`два входи: API і бот` means "two entrances: the API and the bot", `змінено` "changed", `не знайдено` "not found".)

    Bot `v1` recognized Taras by `telegram_id`, so there is authentication, and changed the note. `v2` calls the same `can_read` and `can_edit` as the API and answers the same way: someone else's is "not found", a group one "only the author".

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    W["browser / script<br>Authorization: Bearer"] --> API["FastAPI<br>current_user + scopes"]
    B["Telegram<br>update with from.id"] --> BOT["bot<br>telegram_id → user"]
    API --> R["can_read<br>(what you see)"]
    BOT --> R
    R --> E{"changing?<br>can_edit"}
    E -- "no" --> X["API: 403<br>bot: a message"]
    E -- "yes" --> S["NoteUpdate → write"]
    S --> DB[("data")]

    class W,B,API,BOT step
    class R,E decision
    class X error
    class S,DB success
```

- **Each entrance has its own authentication** (a token, `from.id` from a Telegram update), **authorization is shared**: `can_read`, `can_edit`, `NoteUpdate`.
- **The rule is in one function**: it can be tested separately, and it cannot be forgotten in one of the entrances if both entrances call exactly it. A rule written twice will some day drift apart.
- The same approach in a Django application with groups: the site and the DRF API read through the same selectors, and the author rule is moved into one permission class: [Permissions in the Django book](https://nikoriak.dev/notes_chat_app/en/07_auth_and_security/permissions_full/).

## In News Hub { #news-hub }

News Hub has one role, admin, and no objects that belong to individual users. So there is no BOLA in its classic form; there is a function check and two entrances with one rule.

| Level | News Hub |
|---|---|
| function | `dependencies=[AdminDep]` on 14 operations; `require_admin`: `401` for a missing/forged token, `403` when `role` is not `admin` ([Step 8](../tutorials/08_security/admin_jwt.md#admin-dep)) |
| "nothing forgotten" | a test walks all routes and compares them with `PUBLIC` ([API Security Testing in Python: Attacks as pytest Tests](../tutorials/08_security/security_tests.md#public)) |
| properties, writing | `NewsPatch` with two fields, default `extra`: `{"id": 5}` in `PATCH` is ignored ([ConfigDict in News Hub](../02_typing_and_pydantic/config_dict.md#news-hub)) |
| properties, response | `NewsOut`, `SourceOut`, `SourceFetchReport`: the `fetch` response contains a summary, not the body of the other server |
| user objects | bot subscriptions: `SubscriptionRepository` takes `message.chat.id` from the Telegram update (in webhook mode, after checking the secret header), not from the text of the command, so you cannot set someone else's chat |

### Before → After: Two Entrances, One Rule { #news-hub-two-entries }

**Before.** "Who is an admin" was written down twice in News Hub. In the API it was `role: admin` in the JWT, in the bot its own list `BOT_ADMIN_IDS` in `BotSettings` (`cmd_scrape` in `bot/handlers.py`, step 9). Both decided the same thing, "may you start a collection run", but with different data. The bot with `BOT_ADMIN_IDS` allowed `/scrape` even when admin access to the API was not configured at all. The limits differed too: the API had `rate_limit` on `POST /api/scrape*` (`RATE_LIMIT_REQUESTS` = 5 per 60 s), the bot had only the general `RateLimitMiddleware`, 20 messages per minute for all commands. That is 20 collection runs per minute.

**After.**

- `BOT_ADMIN_IDS` is part of the same `AdminSettings` (`telegram_ids`, parsed by `parse_telegram_ids` in `security.py`). The bot takes the list through `telegram_admin_ids(load_admin_settings())`: if admin access is not configured, there is no admin anywhere.
- A mistake in the list stops the start with a message saying exactly what is wrong. Before, there was a bare `int()`: a `ValueError` without explanation, and it silently accepted digits of other scripts (`"١٠٠١"`).
- `/scrape` in the bot takes its limit from the same `LIMITS["scrape"]` table as `POST /api/scrape*`. The counter is its own per Telegram user: `rate:scrape:tg<id>` instead of `rate:scrape:<ip>`. Over the limit the bot answers «Забагато зборів: N за W с; спробуй через T с.» ("Too many collection runs: N in W s; try again in T s."). The general 20 messages per minute remained as a second layer.

A check on the new code, `load_admin_settings` with different variables:

```text
API і бот            → [1001, 2002]
лише BOT_ADMIN_IDS   → RuntimeError: BOT_ADMIN_IDS задано, а адмін-доступ — ні: задай JWT_SECRET і ADMIN_PASSWORD_HASH (адмін один для API і бота)
не число             → RuntimeError: BOT_ADMIN_IDS — числові id Telegram через кому, наприклад 1001,2002
нічого               → []
```

(In the output, `лише` means "only", `задано, а адмін-доступ — ні` "is set, but admin access is not", `не число` "not a number", `нічого` "nothing".)

This is proved by the tests `test_bot_admins_are_part_of_admin_settings` and `test_bad_bot_admins_fail_at_start` (`tests/unit/test_security.py`), and also `test_scrape_uses_the_same_rate_limit_as_api` (`tests/integration/test_bot.py`): with the limit `(1, 60)` the first `/scrape snapshot` collects 168 news items, the second gets «Забагато зборів: 1 за 60 с» ("Too many collection runs: 1 in 60 s").

## Common Mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `get(note_id)` without an owner condition | anyone reads anything by id (BOLA) | filter by owner in the query; a dependency that returns an allowed object |
| checking the owner after loading the whole list | slow and easy to forget in one place | `WHERE owner_id = :user` in SQL |
| `403` for someone else's object | confirms that the id exists | `404` if the user must not see the record |
| there is a read rule, there is no change rule | someone else's record cannot be read but can be changed (`rename_note`) | a separate `can_edit` function in every action that changes |
| scopes from the login form go into the token as they are | the user grants themselves `admin` | the intersection of the requested and the role's allowed ones |
| checking the role by hand in every endpoint | it gets forgotten in one | `Security`/`dependencies` on the router + a route test |
| `include_in_schema=False` as protection | the route works for everyone | a real rights check |
| `setattr` from `request.json()` or `model_dump()` of a model with `extra="allow"` | the client sets `owner_id`, `role` | a separate request model with an allowlist of fields |
| `return row.__dict__` or an ORM model without `response_model` | hashes, internal ids, email in the response | a separate response model |
| the access rule only in the API endpoint | the bot, CLI, queue do not have it | a rule function called by all entrances |
| a role in the token without checking that the user still has it | a demoted admin stays an admin until `exp` | a short lifetime or reading the role from the database |

## Debugging { #debugging }

- **Who sees what?** A test matrix: every user × every endpoint × own/foreign/group object → the expected code. The matrix from the example is the 3 × 3 rows in `authz_demo.py`.
- **Which scopes does a route require?** `app.openapi()["paths"][path][method]["security"]`: FastAPI collects them from the whole dependency tree.
- **What is inside the token?** `scope` in the payload is a space-separated string (as OAuth2 requires), not a list.
- **A `403` without explanation.** The `WWW-Authenticate` header with `scope="…"` says which scope is missing; the scope name may be written in `detail`, it is not a secret.

## Security and Limits { #security }

- **Authorization is checked by the server, on every request.** Hidden buttons in the frontend, `include_in_schema=False`, complicated ids are not protection.
- **Deny by default.** A new route without an explicit rights dependency must be a test failure, not an open endpoint.
- **A role in the token is a snapshot at the moment of login.** Rights were taken away, but they work until `exp`. For critical rights (deleting, money) the role is read from the database on every request.
- **Log refusals.** A series of `403`s and `404`s on other people's ids from one user is a sign of enumeration; it is a signal for a limit or a block.

## Check Yourself { #questions }

1. How does authentication differ from authorization? Give a mistake where the first is there and the second is not.
2. How does `Security(dep, scopes=[...])` differ from `Depends(dep)`?
3. Why is someone else's object `404` and not `403`? When is `403` honest?
4. How can you get BOLA if the endpoint has `user: CurrentUser`?
5. Why does `include_in_schema=False` not protect an admin route?
6. How can a client get an admin scope if the endpoint checks scopes correctly?
7. How can a `PATCH` with an owner check still change the owner?
8. How do you keep the bot and the API from drifting apart in access rules?
9. How does a role differ from a scope, and why have both?

??? success "Answers"

    1. Authentication is "who are you" (token, session), authorization is "what may you do". The mistake: `GET /notes/{id}` requires a token but returns the note by id without checking the owner.
    2. `Security` is a `Depends` that additionally passes the required scopes into the dependency's `SecurityScopes` and describes them in OpenAPI; scopes accumulate along the dependency tree.
    3. `403` confirms that a record with that id exists. `403` is honest when the user sees the record anyway (a group member) but the action is forbidden to them.
    4. `CurrentUser` only authenticates; if the record is taken with `get(id)` without the condition `owner_id == user.id`, anyone with a token reads anything.
    5. It hides the route from OpenAPI but not from the network: a request to that path is handled as usual.
    6. If at login the server puts the scopes requested by the client (`form_data.scopes`) into the token without intersecting them with what the role allows.
    7. If the body fields are copied into the object without an allowlist: `setattr` for every key of `request.json()`, and `owner_id` is among them.
    8. The rule is one function (`can_read`, `can_edit`) and one model (`NoteUpdate`), called by all entrances; plus a test for each entrance.
    9. A role describes a person and lives on the server; a scope is the permission of a specific token. The server turns the role into scopes at login, so the same user can get a token with fewer rights (a read-only script).

## What's Next { #next }

[SSRF Attack Explained: How to Prevent It in Python](ssrf_and_outbound.md): so far we checked who comes to the server; now, where the server itself goes on behalf of the user.

**Sources:** FastAPI — [OAuth2 scopes](https://fastapi.tiangolo.com/advanced/security/oauth2-scopes/), [Dependencies in path operation decorators](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-in-path-operation-decorators/); OWASP API Security Top 10 2023 — [API1 Broken Object Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/), [API3 Broken Object Property Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa3-broken-object-property-level-authorization/), [API5 Broken Function Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa5-broken-function-level-authorization/); [OWASP — Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html); [RFC 6750 — Bearer Token Usage](https://datatracker.ietf.org/doc/html/rfc6750); the Django book — [Permissions](https://nikoriak.dev/notes_chat_app/en/07_auth_and_security/permissions_full/), [Authentication, sessions and permissions: IDOR](https://nikoriak.dev/notes_chat_app/en/07_auth_and_security/auth_sessions_permissions/).
