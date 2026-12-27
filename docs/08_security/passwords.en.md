---
title: "Password Hashing in Python: bcrypt vs Argon2, Salt"
description: "Password hashing in Python explained: why sha256 is not enough, what a salt is, bcrypt vs Argon2, the 72-byte limit, rehashing and a safe login."
---

# Password Hashing in Python: bcrypt vs Argon2, Salt

**In short.** A password is not stored; its hash is: a string from which the password cannot be restored, but an attempt can be checked. Take a slow algorithm with a salt, Argon2id or bcrypt. `sha256` does not fit because it is fast, and a graphics card tries billions of passwords a second.

> **What you will take away from this chapter.** You will see what happens to passwords when a database is stolen, and why "I'll hash it with sha256" helps very little. Then, step by step, you will build correct storage: a one-way function, salt, cost, the 72-byte limit of bcrypt, rehashing at login. Finally, leaks through **time**: comparing secrets, and a login that gives away who is registered. Code: [`examples/security/passwords_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/passwords_demo.py) and [`pwdlib_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/pwdlib_demo.py), versions: bcrypt 5, argon2-cffi, pwdlib 0.4; timings depend on the machine.

## Story: the Database Leaked { #story }

Dmytro is writing the backend of the notes app. Users sign up, log in, write notes. The `users` table has the columns `username` and `password`, and the password sits there as it is: `qwerty123`. One night somebody finds an old database dump in an open storage.

??? question "Think: what will an attacker do with a table where the passwords are stored as they are?"
    Not only log in to the app as every user. People use **one password everywhere**: mail, bank, social networks. The attacker will try the pair `email + password` on other sites (this is called *credential stuffing*: "stuffing" other people's login data into them), and some of the attempts will work.

    So a leak of your database breaks other services too. That is why storing a password as it is is a mistake even for a "small learning" project.

Some day the database will be stolen: through SQL injection, a forgotten backup, a hacked server, an old dump in an open bucket. The question is not "whether" but "**what will they read then**". This page is about making sure that nobody can read the passwords from a stolen table.

## The Idea in Simple Words { #idea }

Imagine a meat grinder. It is easy to turn meat into mince, but you cannot put the meat back together from mince. Still, if you are given another piece of meat, you can check: will it give **the same** mince?

A **hash function** is a meat grinder for data: from a password it makes a string of fixed length (the **hash**), and the password cannot be recovered from the hash. The server stores only the hash. When a person logs in, the server hashes the password they typed and compares it with what is in the database.

We add two more things to this idea:

- **Salt** is a random seasoning, different for every user. Identical passwords give different hashes.
- **Cost** means the grinder is slow on purpose. For one login you do not notice it, but for an attacker's million attempts it means years.

## First, Plain Python { #plain-python }

Let us take only the standard library: `hashlib.sha256`. It is a hash function, so "you cannot get the password from the hash" is true. Here is a "leaked database" with four users, where the passwords are stored as `sha256(password)`, and a dictionary of a hundred thousand words:

```python title="passwords_demo.py (fragment)"
leaked = {name: hashlib.sha256(pw.encode()).hexdigest() for name, pw in users.items()}
table = {hashlib.sha256(word.encode()).hexdigest(): word for word in wordlist}       # computed ONCE
cracked = {name: table[d] for name, d in leaked.items() if d in table}
```

The attacker does not "turn the mince back". They take a dictionary of popular passwords, hash every word **once** and look for matches. This is a *dictionary attack*.

```text
--- 1. sha256 без солі: «злита база» і словник
   olena  daaad6e5604e8e17…
   taras  daaad6e5604e8e17…
   ivan   780b5eeb150fb2bb…
   maria  daa2669394262fe9…
   однакові паролі видно без злому: True
   словник 100006 слів → зламано ['ivan', 'olena', 'taras'] за 0.08 с
```

??? question "Think: what hurts here? Find two different problems."
    1. **Identical passwords are visible at once.** Olena and Taras have the same string: without breaking anything you can see that they share a password. Crack one and you know both.
    2. **Guessing is cheap.** The "hash → word" table is computed once for all users and all databases in the world (*rainbow tables* are the same thing, only more compact). Three passwords out of four in 0.08 s.

    Only `maria`'s truly random password held out. But most passwords are not like that. The first problem is cured by **salt**, the second by **cost**.

## The Problem { #problem }

An ordinary hash function (sha256, md5) gives passwords almost nothing: it was created to be **fast**, and speed is exactly what helps guessing. We need a function that:

- is **slow** on purpose, with a cost that can be raised over the years;
- takes a **random salt** for every password;
- keeps everything needed for checking in one string.

And one more thing: secrets have to be compared so that the **response time gives no hints**. We will get to that in the second half of the page.

## Mental Model { #mental-model }

The server **never stores the password**. It stores a string from which the password cannot be recovered, but which can be used to check an attempt: compute the same function of the typed password with the same salt and compare.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    P["password<br>qwerty123"] --> H["slow function<br>bcrypt / Argon2id"]
    S["random salt<br>(new for each one)"] --> H
    C["cost<br>rounds / m, t, p"] --> H
    H --> R["string in the database<br>$algorithm$cost$salt$hash"]
    R --> V{"login: the same<br>result?"}
    V -- "yes" --> OK["password is correct"]
    V -- "no" --> NO["401"]

    class P,S,C step
    class H warning
    class R,OK success
    class V decision
    class NO error
```

The three properties all of this is for:

| Property | What it gives | Without it |
|---|---|---|
| **one-way** | you cannot get the password from the hash, only check an attempt | the password is read from the database |
| **salt** | identical passwords give different strings; precomputed tables are useless | one leaked hash, and you know everyone with that password |
| **cost** | every attempt is expensive: hundreds of milliseconds and megabytes of memory | millions of attempts per second on one core |

## Step 1. Why Not sha256: Speed { #why-not-sha256 }

The first problem from the [plain Python](#plain-python) section, identical strings, seems to be the main one. But the second one, **speed**, matters more. One attempt with each function on the same machine:

```text
--- 2. швидкість одного хешу: sha256, bcrypt, Argon2id
   sha256                           0.0005 мс   ≈    1,925,037 спроб/с на ядро
   bcrypt rounds=12               237.1164 мс   ≈            4 спроб/с на ядро
   argon2id (за замовчуванням)     89.3802 мс   ≈           11 спроб/с на ядро
   bcrypt повільніший за sha256 у ~456,458 разів
```

Almost two million attempts per second on one Python core, and a graphics card computes sha256 thousands of times faster. For checking the integrity of a file this is a virtue, for a password it is a death sentence.

??? question "Think: what if we add salt, `sha256(salt + password)`? Is that enough?"
    No. Salt breaks ready-made tables: now the attacker cannot run the dictionary once for everybody. But they go through **every** hash separately, at the same speed, millions of attempts per second. For a weak password that is seconds.

!!! warning "sha256(salt + password) is a no, too"
    Salt removes the first problem (identical strings and ready-made tables) but not the second: every salted hash is attacked separately at the same speed of millions of attempts per second. For passwords use only functions made for passwords: Argon2id, bcrypt, scrypt, PBKDF2 with a large number of iterations.

## Step 2. Salt and the Structure of the String { #salt }

**bcrypt** and **Argon2id** are functions made specifically for passwords. Let us hash the same password twice:

```text
--- 3. сіль: той самий пароль — різні хеші
   bcrypt : $2b$04$c2b9Po08JDTpUvAv/zIM.u9T7YDEm5dwM8Wpc1mz.0fCMV4Y2pVBi
   bcrypt : $2b$04$POLo30pDLl13hRhCmX1DDOG8uyiPLjYUFbhb7QMUFPSfGyvceXIy.
   різні: True | обидва перевіряються: True True
   будова : алгоритм '2b', вартість '04', сіль 'c2b9Po08JDTpUvAv/zIM.u' (22), хеш '9T7YDEm5dwM8Wpc1mz.0fCMV4Y2pVBi' (31)
   argon2 : $argon2id$v=19$m=65536,t=3,p=4$du3YM/OpkM1eg2NhqOos0w$F/PBUBCQjAPNearfOxr5RTT49lV3l0tooSzFpaxz7Rk
   параметри в рядку: m=65536,t=3,p=4
```

??? question "Think: the hashes are different. How then does the server check the password at login, where does it get the salt?"
    From the string itself. Look at the "structure" line: algorithm `2b`, cost `04`, 22 characters of salt, 31 characters of hash, all glued together with `$`. `bcrypt.checkpw` takes the string apart, gets the salt and the cost from it, hashes the typed password with them and compares.

Everything needed for checking lies **in the string itself**: algorithm, cost, salt, hash. You do not need a separate column for the salt, and `checkpw` / `verify` take the parameters from there themselves. A practical consequence: a database can hold hashes with different costs and even different algorithms at the same time, and each is checked with its own parameters.

The same principle in Django: `pbkdf2_sha256$1000000$<salt>$<hash>` is PBKDF2 with a million iterations in Django 5.2; the number is written in the string and grows with new versions. How it works there: [Authentication in the Django book](https://nikoriak.dev/notes_chat_app/en/07_auth_and_security/auth_basics_full/).

## Step 3. Cost { #cost }

**Cost** is how much work the function does per attempt. In bcrypt it is set by the number `rounds`:

```text
--- 4. вартість bcrypt: +1 раунд — удвічі довше
   rounds=10: 0.060 с
   rounds=11: 0.121 с
   rounds=12: 0.248 с
   rounds=13: 0.466 с
```

`rounds` in bcrypt is an exponent: `2^rounds` iterations. Every +1 doubles the time, both for the server and for the attacker. The cost is chosen so that one check on **your** server takes tens to hundreds of milliseconds: the user will not notice, and guessing becomes millions of times more expensive.

??? question "Think: why not set `rounds=20`, "just to be sure"?"
    Because the server pays too. `rounds=13` is already almost half a second, and every +1 doubles it. With `rounds=20` one login would take a minute, and a hundred simultaneous login attempts would take up the whole processor. Cost is a balance: unnoticeable for a person, expensive for guessing. There is a warning about this below.

| Algorithm | Parameters | What it makes harder |
|---|---|---|
| **Argon2id** | `m` memory (KiB), `t` passes, `p` threads | time **and memory**: a graphics card does not have enough memory for thousands of parallel attempts |
| **bcrypt** | `rounds` (4–31) | time; needs little memory |
| **scrypt** | `N`, `r`, `p` | time and memory |
| **PBKDF2-HMAC-SHA256** | iterations (OWASP advises 600,000) | only time: the weakest of the four, but available everywhere (FIPS) |

The OWASP Password Storage Cheat Sheet advises Argon2id, where it is not available scrypt, for old systems bcrypt, for FIPS PBKDF2. The `argon2-cffi` defaults are `m=65536` (64 MiB), `t=3`, `p=4`; this is the RFC 9106 profile for limited memory.

!!! warning "A slow hash is a price for the server too"
    Every login attempt costs the server 0.1–0.25 s of processor time. Without a limit on attempts, the login endpoint is a handy way to knock the server over. The limit is in [Secrets and Headers](secrets_and_headers.md#login-rate-limit).

## Step 4. The 72 Bytes of bcrypt { #bcrypt-72 }

bcrypt has an old peculiarity you need to know:

```text
--- 5. межа bcrypt — 72 байти; Argon2 її не має
   len(str) = 37 | len(bytes) = 74
   bcrypt.hashpw: ValueError — password cannot be longer than 72 bytes, truncate manually if necessary (e.g. my_password[:72])
   argon2: True
```

??? question "Think: the password is only 37 letters. Why does bcrypt say "longer than 72 bytes"?"
    Because the limit is in **bytes**, not characters. The letter `я` takes 2 bytes in UTF-8, so 37 letters are 74 bytes. Latin letters take 1 byte each, Cyrillic ones 2, emoji 4. The length for bcrypt is checked as `len(password.encode())`.

By its algorithm bcrypt takes only the first 72 **bytes** of the password. Old versions of the library silently cut off a longer password, and two passwords with the same first 72 bytes were treated as identical. `bcrypt` 5 raises `ValueError` in both `hashpw` and `checkpw`. The limit is in bytes, not characters: Cyrillic takes 2 bytes per letter, so 37 letters are already 74 bytes. How News Hub handles this (a long password is "the wrong password", not a `500`) is shown in [step 8](../tutorials/08_security/admin_jwt.md#bcrypt).

Argon2 has no such limit. The workaround for bcrypt, "sha256 first, then bcrypt", has its own traps (null bytes in the raw digest, "password shucking" if the same sha256 of the password has leaked somewhere else), so if the 72 bytes get in your way, it is simpler to take Argon2id.

## Step 5. Checking and Rehashing { #rehash }

A cost chosen five years ago is too small today: computers get faster. The hashes in the database have to be "pulled up" to the new parameters.

??? question "Think: to rehash you need the password itself. The server does not store it. When does the server have the password after all?"
    **At the moment of a successful login.** The person has just typed the password, and the server has checked it against the old hash. That is exactly when you can compute a new hash with new parameters and write it in place of the old one.

```python title="passwords_demo.py, section 6 (simplified)"
old = PasswordHasher(time_cost=1, memory_cost=8 * 1024)                    # "old" parameters
stored = old.hash("Kyiv2024!")
ph.verify(stored, "Kyiv2024!")                                             # True: the parameters are taken from the string
if ph.check_needs_rehash(stored):                                          # parameters of the string ≠ current ones
    stored = ph.hash("Kyiv2024!")                                          # after a successful login: a new hash
```

```text
--- 6. перевірка і «перехешування» при вході
   неправильний пароль: VerifyMismatchError
   правильний: True | check_needs_rehash: True
   після перехешування: m=65536,t=3,p=4 | needs_rehash: False
   bcrypt: вартість у хеші 10 < 12 → перехешувати: True
```

- **`argon2-cffi` raises an exception** on a wrong password (`VerifyMismatchError`) instead of returning `False`. Forget the `except` and a wrong password gives a `500`.
- **`check_needs_rehash`** compares the parameters in the string with the parameters of the `PasswordHasher`. bcrypt has no such function, but the cost is visible in the string: `int(hash.split("$")[2])`.
- **Migration from another algorithm** works the same way: at login, check with the old one, write with the new one. Users who have not logged in for years stay on the old hash; for them, force a password reset.

## Step 6. Which Library to Take { #libraries }

So far we have called `bcrypt` and `argon2-cffi` directly. There are also wrappers that hide the difference between algorithms:

| | What it is | When |
|---|---|---|
| `bcrypt` (pyca) | only bcrypt, two calls: `hashpw`, `checkpw` | one algorithm, a minimum of dependencies, as in News Hub |
| `argon2-cffi` | Argon2 with `verify`, `check_needs_rehash` | a new project |
| `pwdlib` | a wrapper over argon2-cffi and bcrypt with rehashing between algorithms | the FastAPI documentation shows it |
| `passlib` | the former standard, `CryptContext` | **not updated since 2020**; with `bcrypt` 5 it crashes on the first hashing |

`passlib` is still in many tutorials and in the old FastAPI documentation. With `bcrypt` 5 it already breaks when the application is imported, and the error message is about 72 bytes, although the password is short. This error is analyzed on a real installation in [step 8](../tutorials/08_security/admin_jwt.md#bcrypt).

### pwdlib: What the FastAPI Documentation Advises { #pwdlib }

The FastAPI tutorial ([OAuth2 with Password (and hashing), Bearer with JWT tokens](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/)) now installs `pip install "pwdlib[argon2]"` and takes `PasswordHash.recommended()`. [`pwdlib_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/pwdlib_demo.py):

```python title="pwdlib_demo.py (fragment)"
password_hash = PasswordHash.recommended()
stored = password_hash.hash("Kyiv2024!")
password_hash.verify("Kyiv2024!", stored)        # True / False

mixed = PasswordHash((Argon2Hasher(), BcryptHasher()))           # the first one is for new hashes
valid, updated = mixed.verify_and_update("Kyiv2024!", old_bcrypt)
```

```text
--- 1. PasswordHash.recommended()
   хешери: ['Argon2Hasher']
   hash('Kyiv2024!') → $argon2id$v=19$m=65536,t=3,p=4$ZUKco2GPK…
   verify(правильний) → True за 0.041 с
   verify(неправильний) → False (без винятку)
--- 2. кілька алгоритмів: старі bcrypt-хеші + нові Argon2id
   у базі старий хеш: $2b$10$…
   verify_and_update → True | новий хеш: $argon2id$v=19$m=65536,t=3,p=4…
   вдруге (уже Argon2id) → True | новий хеш: None
```

- **`recommended()` is Argon2id** with the same parameters as the `argon2-cffi` defaults (`m=65536,t=3,p=4`).
- **`verify` returns `False`** instead of raising an exception as `argon2-cffi` does. One reason less for a `500`.
- **`verify_and_update`** is [rehashing](#rehash) in one function: if the password is correct and the hash is outdated (another algorithm or parameters), it returns a new hash that you have to write to the database; if the hash is current, `None`.

??? question "Think: News Hub takes `bcrypt` directly, and the FastAPI documentation takes `pwdlib`. Who is right?"
    Both. News Hub has one administrator and one hash in an environment variable: there is no rehashing and no migration between algorithms, so two calls, `hashpw` / `checkpw`, are enough, with no wrappers. For an application with a user table that will live for years, `pwdlib` is more convenient: Argon2id by default and `verify_and_update` for gradual migration. There is only one wrong choice here: `passlib` with `bcrypt` 5.

## Step 7. Constant-Time Comparison { #constant-time }

Password hashes are compared by the library itself. But there are other secrets that we compare: the admin name, a webhook token, a signature, an API key. It seems that `==` is the simplest way. Let us see how long it takes:

```python title="passwords_demo.py (fragment)"
secret = secrets.token_bytes(1_000_000)                                     # a large string, so the difference is visible
early = b"X" + secret[1:]                                                  # differs in the first byte
late = secret[:-1] + b"X"                                                  # differs in the last one
```

```text
--- 7. == проти hmac.compare_digest: час залежить від першої розбіжності
   ==              перший байт:     0.04 мкс | останній:    34.27 мкс
   compare_digest  перший байт:   525.15 мкс | останній:   505.08 мкс
```

??? question "Think: the result of `==` is correct, `False` in both cases. What is wrong then?"
    Time. `==` stops at the **first** byte that differs: a string with a longer matching beginning takes longer to compare. The server's response time becomes a hint, "how many bytes you have guessed". This is a *timing attack*.

- **`==` gives away the position of the difference.** The longer the matching beginning, the longer the comparison. An attacker guesses the secret byte by byte: tries the first one until the time grows, then the second. For short strings the difference is nanoseconds, but it can be measured statistically over thousands of requests.
- **`hmac.compare_digest`** always compares the whole string, no matter where the difference is. It is slower, and that is fine.
- **Both arguments are `bytes`** (or both ASCII `str`). For text, use `.encode()` on both sides.

A test will not catch this: `==` and `compare_digest` give **the same** result. In News Hub, replacing `compare_digest` with `!=` leaves all tests green: [API Security Testing in Python: Attacks as pytest Tests](../tutorials/08_security/security_tests.md#mutations). Such things are checked in code review.

## Step 8. Login: the Same Time for "No Such User" { #enumeration }

The most common leak through time is not a byte comparison but an **early exit** from a function:

```python title="passwords_demo.py (fragment)"
def login_leaky(username: str, password: str) -> bool:
    stored = db.get(username)
    if stored is None:
        return False                                                       # instantly, and this gives away that the name does not exist
    return bcrypt.checkpw(password.encode(), stored)


def login_even(username: str, password: str) -> bool:
    stored = db.get(username)
    ok = bcrypt.checkpw(password.encode(), stored or DUMMY_HASH)          # bcrypt always
    return ok and stored is not None
```

??? question "Think: `login_leaky` returns `False` both for an unknown name and for a wrong password. How will an attacker tell them apart?"
    By time. For a known name the server computes bcrypt (~0.2 s), for an unknown one it answers instantly:

    ```text
    --- 8. вхід: «немає такого користувача» за часом
       login_leaky  відоме ім'я: 0.189 с | невідоме: 0.000 с
       login_even   відоме ім'я: 0.213 с | невідоме: 0.208 с
    ```

0.19 s against zero: you can see it without any statistics. By trying names, an attacker learns who is registered, and then guesses passwords only for those people (*user enumeration*). `DUMMY_HASH` is the hash of a random string with the same cost: the check always runs, and the time is the same. The error message is the same too: "wrong name or password", not "no such user".

The same technique is in the FastAPI tutorial: `authenticate_user` still calls `verify_password(password, DUMMY_HASH)` for an unknown name ([Authentication, step 4](authentication.md#step-jwt)).

## Step by Step: Checking a Password at Login { #trace }

`login_even("olena", "guess")` and `login_even("nobody", "guess")` from the example above:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. find the hash"]
        direction LR
        a1["db.get(username)"] --> a2{"exists?"}
        a2 -- "yes" --> a3["stored = $2b$12$…"]
        a2 -- "no" --> a4["DUMMY_HASH<br>the same cost"]
    end
    subgraph S2 ["2. bcrypt always"]
        direction LR
        b1["checkpw(guess, hash)<br>≈ 0.21 s"] --> b2{"matched?"}
    end
    subgraph S3 ["3. one answer"]
        direction LR
        c1{"ok and stored<br>not None?"} -- "yes" --> c2["login"]
        c1 -- "no" --> c3["401 wrong<br>name or password"]
    end
    S1 --> S2 --> S3

    class a1,a3,a4 step
    class a2,b2,c1 decision
    class b1 warning
    class c2 success
    class c3 error
```

## In News Hub { #news-hub }

One administrator, the hash is in the environment variable `ADMIN_PASSWORD_HASH`. The full walkthrough is in [Step 8. Admin Login](../tutorials/08_security/admin_jwt.md#bcrypt); here is what from this page is applied there:

| Idea | Where in `security.py` and `api.py` |
|---|---|
| bcrypt directly, no passlib | `hash_password`, `verify_password` |
| cost 12 (~0.23 s), 4 in tests | `hash_password(password, rounds=12)` |
| 72 bytes is "the wrong password", not a `500` | `BCRYPT_MAX_BYTES`, early `return False` in `verify_password` |
| the same time for an unknown name | `authenticate`: `hmac.compare_digest` for the name, `verify_password` always |
| one answer | `POST /api/admin/token` → `401 неправильне ім'я або пароль` ("wrong name or password") |
| a hash in the environment, not a password | `python -m news_hub.security` prints `ADMIN_PASSWORD_HASH='$2b$12$…'` |
| the hash is checked at startup | step 12: `BCRYPT_HASH.fullmatch`: a hash cut short by Compose stops the start ([`$` in `.env`](../02_typing_and_pydantic/settings.md#dollar)) |
| bcrypt not in the event loop | `admin_token`: `await run_in_threadpool(authenticate, settings, body.username, body.password)` |
| a limit on online guessing | per IP: 5 attempts in 300 s; per name: `LoginGuard`, 20 failures in 900 s from all addresses; past the limit bcrypt does not run ([login limit](secrets_and_headers.md#news-hub-fixes)) |

What News Hub does not have, because it has no user table: rehashing at login, Argon2, password reset. The admin password is changed by generating a new hash and restarting the application.

**Before → after.** One detail from [debugging below](#debugging) used to apply to News Hub too: `admin_token` is `async def`, and `authenticate` called `bcrypt.checkpw` right in the event loop. Every login attempt stopped the processing of **all** requests of the process for ~0.2 s. The limit per IP held this back, but attempts from many addresses added up. Now the check runs in the thread pool (`run_in_threadpool`), and the counter per name cuts off guessing before bcrypt. This is proved by `test_login_lockout_counts_failures_per_name_from_any_address`: after 20 failures even the correct password gets `429`.

## Common Mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| password in the database as it is | a database leak gives away the users' mail and bank passwords | only a hash made by a password function |
| `sha256(password)` / `md5(password)` | identical passwords are visible; a dictionary breaks most of them in seconds | Argon2id or bcrypt |
| `sha256(salt + password)` | millions of attempts per second on each hash | a password function with a cost |
| one salt for everyone (a "pepper" instead of salt) | identical passwords are identical again | a random salt for every hash; the library does this itself |
| `passlib` with `bcrypt` 5 | the application crashes on the first hashing | `bcrypt` directly, `argon2-cffi` or `pwdlib` |
| password > 72 bytes in bcrypt 5 without a check | `ValueError` → `500` at login | check the length in bytes, or use Argon2 |
| `ph.verify` without `except VerifyMismatchError` | wrong password → `500` | `try/except` → `False` (or `pwdlib`, which returns `False`) |
| early `return` for an unknown name | the time shows who is registered | a dummy hash, always check |
| "no such user" / "wrong password" | names can be enumerated through the messages | one message for both cases |
| `token == expected` | guessing byte by byte through the response time | `hmac.compare_digest(a.encode(), b.encode())` |
| a cost chosen once and for all | over the years hashes get cheap | `check_needs_rehash` / `verify_and_update` at login |
| cost 14+ "for reliability" without a login limit | every attempt is a second of processor time, an easy DoS | 0.1–0.3 s per check + a limit on attempts |

## Debugging { #debugging }

- **What was the password hashed with?** The prefix of the string: `$2b$` is bcrypt, `$argon2id$` is Argon2id, `pbkdf2_sha256$` is Django PBKDF2. 64 hex characters without a prefix is most likely bare sha256: time to migrate.
- **`checkpw` returns `False` for the correct password.** Most often the hash got damaged on the way: Compose substituted `$12` in an unquoted `.env`. A bcrypt hash must be exactly 60 characters long. The second cause is different encodings: hashed with `password.encode("latin-1")`, checked with `utf-8`.
- **How long does one check take on the server?** `python -c "import bcrypt,time; h=bcrypt.hashpw(b'x', bcrypt.gensalt(12)); t=time.perf_counter(); bcrypt.checkpw(b'x', h); print(time.perf_counter()-t)"`: on a weak VPS it can be three times longer than on a laptop.
- **Login "hangs" under load.** bcrypt and Argon2 occupy the processor; in `async def` a synchronous `checkpw` blocks the event loop for 0.2 s. The login handler should be a plain `def` (FastAPI runs it in the thread pool) or use `await asyncio.to_thread(...)` ([Part IV](../04_async/README.md)).

## Security and Limits { #security }

- **A hash protects only against reading the database.** Against online guessing (through the login endpoint) you are protected by a limit on attempts and, for people, a second factor (TOTP, passkeys).
- **A slow hash will not save a weak password.** `qwerty123` is in every dictionary, so it will be found, even if it takes hours instead of milliseconds. Check the password at sign-up: a minimum length (NIST SP 800-63B-4: at least 15 characters for a password used as the only factor, at least 8 if there is a second one) and a list of leaked passwords, not rules like "one capital letter and one digit".
- **Constant-time comparison is for all secrets**, not only passwords: tokens, signatures, API keys.
- **The password does not get into logs.** A request model with `password: SecretStr`, or at least no `print(body)`; in the text of a `422` FastAPI returns the `input` of the field that failed validation, and for a password field that is the password itself ([Types and Pydantic](../02_typing_and_pydantic/settings.md#secret)).

## Check Yourself { #questions }

1. Why is sha256 not suitable for passwords, even with salt?
2. Where does bcrypt keep the salt, and why does it not need a separate column?
3. What happens to the checking time if you raise `rounds` from 12 to 14?
4. What will `bcrypt` 5 do with a password of 40 Cyrillic letters?
5. How can you raise the cost of a hash if the server does not know the users' passwords?
6. Why is `==` for tokens a problem if its result is correct?
7. How can a login endpoint give away that a user is registered, even with the same error message?
8. Why is Argon2id better than bcrypt against guessing on graphics cards?
9. How does `pwdlib.verify` differ from `argon2.PasswordHasher.verify` on a wrong password?

??? success "Answers"

    1. sha256 was created to be fast: millions of attempts per second per core. Salt breaks ready-made tables, but every hash on its own is attacked at the same speed.
    2. In the hash string itself: `$2b$12$` + 22 characters of salt + 31 characters of hash. `checkpw` takes the salt and the cost from there.
    3. Four times longer: each round doubles the number of iterations (0.25 s → ~1 s).
    4. 40 × 2 = 80 bytes > 72: `ValueError` in both `hashpw` and `checkpw`. The length has to be checked in bytes.
    5. At every successful login: the password is known at that moment, so check it against the old hash and write a new one (`check_needs_rehash`, in `pwdlib` `verify_and_update`).
    6. `==` stops at the first difference, and the response time shows how many bytes matched; the secret is guessed byte by byte. A test does not see this, only a review does.
    7. Through the response time: for an unknown name the server does not compute a hash and answers instantly. The defense is a dummy hash and always checking.
    8. Argon2id requires a lot of memory for each attempt (64 MiB by default), and a graphics card has thousands of cores but limited memory for each.
    9. `pwdlib` returns `False`; `argon2-cffi` raises `VerifyMismatchError`, and without `except` that is a `500`.

## What's Next { #next }

[Authentication: Sessions, JWT, OAuth2 in FastAPI](authentication.md): the password has been checked; now, how the server remembers who has logged in between requests.

**Sources:** [OWASP — Password Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html); [RFC 9106 — Argon2](https://datatracker.ietf.org/doc/html/rfc9106); [argon2-cffi](https://argon2-cffi.readthedocs.io/en/stable/); [pyca/bcrypt](https://github.com/pyca/bcrypt); [pwdlib](https://frankie567.github.io/pwdlib/); FastAPI — [OAuth2 with Password (and hashing), Bearer with JWT tokens](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/); Python — [`hmac.compare_digest`](https://docs.python.org/3/library/hmac.html#hmac.compare_digest), [`secrets`](https://docs.python.org/3/library/secrets.html); [NIST SP 800-63B](https://pages.nist.gov/800-63-4/sp800-63b.html); Django — [Password management](https://docs.djangoproject.com/en/5.2/topics/auth/passwords/).
