---
title: "SSRF Attack Explained: How to Prevent It in Python"
description: "SSRF explained: how a user's link opens the internal network, why a denylist fails, DNS rebinding, and checking addresses in Python and FastAPI."
---

# SSRF Attack Explained: How to Prevent It in Python

**In short.** SSRF is an attack in which a user gives the server an address and the server itself goes where an outsider has no access: into the internal network or to cloud metadata. Protection: allow only known hosts, check the IP after DNS resolution and after every redirect, and set a timeout and a size limit.

> **What you will take away from this chapter.** So far we checked **who comes** to the server. Now, where the server **goes by itself** when a user gave it the address. You will see how an ordinary "download the RSS by this link" function becomes a way into the internal network. First in plain Python: ten lines, and an attacker reads the "secret" of an internal service. Then why a list of forbidden addresses does not save you, why two URL parsers see different hosts, how DNS "changes its mind" between the check and the connection, and how a server that returns no body at all turns into a port scanner. Finally, how all of this is closed in News Hub. Code: [`examples/security/ssrf_plain.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/ssrf_plain.py) (standard library only) and [`examples/security/ssrf_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/ssrf_demo.py) (aiohttp, httpx, FastAPI). Versions: Python 3.12, FastAPI 0.168.1, aiohttp 3.14. None of the examples goes to the internet: the "internal service" is a local server on `127.0.0.1`.

## Story: "Add a Source by Link" { #story }

Dmytro is writing the News Hub backend. The news comes from RSS feeds, XML files that sites publish at a certain address. He is the admin himself and wants to add new sources without editing the code: he pastes a link into a form, the server downloads the feed, shows a preview, saves it.

Dmytro does the simplest thing: takes the URL from the request and downloads it. He checks it on a real feed: it works.

A week later a strange request appears in the log. Somebody sent this as a "source":

```text
http://169.254.169.254/latest/meta-data/iam/security-credentials/
```

This is not a news site. `169.254.169.254` is the service address of the **cloud metadata service** (IMDS, Instance Metadata Service). A virtual machine in AWS, Google Cloud or Azure asks at this address "who am I, what are my settings", and among the answers there can be temporary access keys to the whole cloud account.

??? question "Think: the attacker cannot open `169.254.169.254` themselves, this address is unreachable from the internet. So where is the danger?"
    In the fact that the request is made not by the attacker but by the **server**. The server stands inside the network and sees what nobody outside sees: `169.254.169.254`, `localhost`, the database, Redis without a password, internal admin panels. The attacker only **asks** the server to go there. If the server obediently goes and returns the answer in the "preview", then whoever asked gets the cloud keys.

This is **SSRF**, Server-Side Request Forgery. Forgery, because formally the server makes the request in its own name, while in fact somebody else designed it.

**An analogy.** You cannot go into the staff room of a hotel, only personnel are let in. But you can ask the receptionist: "please bring me the box from shelf number 3". The receptionist has the key, goes and brings it. They did not check **whose** box it is and whether it may be handed out to guests. A server that downloads a URL from a user is such a receptionist: the keys to the internal doors are theirs, not yours.

Where else this happens, besides RSS:

- an avatar or a picture "by link";
- a link preview in a chat;
- a callback address for outgoing webhooks ("where should we send events?");
- rendering a PDF from a page;
- "check whether the site is alive".

Any function "the server itself goes to an address given by a user" is a potential SSRF.

## First, Plain Python { #plain-python }

Let us reproduce the story without a framework, only the standard library. Instead of a cloud there is a small "internal service" on `127.0.0.1` that gives the "secret" to everyone who reaches it. And "News Hub" is one function:

```python title="ssrf_plain.py (fragment)"
def fetch_preview(url: str) -> str:
    """Version 1: the server itself goes to the address the user gave."""
    with urllib.request.urlopen(url, timeout=2) as response:
        return response.read(60).decode()
```

```text
--- 1. версія 1: будь-який URL
   http://127.0.0.1:<порт>/latest/meta-data/ → 'INTERNAL: aws_secret_access_key=...'
```

Dmytro's first idea is to forbid the "bad" addresses with a list:

```python title="ssrf_plain.py (fragment)"
DENY = {"localhost", "127.0.0.1", "169.254.169.254"}


def fetch_preview_checked(url: str) -> str:
    """Version 2: a forbidden list of strings."""
    host = urlparse(url).hostname or ""
    if host in DENY:
        return "заборонено"
    return fetch_preview(url)
```

??? question "Think: `127.0.0.1` is now forbidden. Can the same address be written differently, so that the string is not in the list?"
    Yes, and in more than one way. `2130706433` is `127.0.0.1` written as one decimal number (127·2²⁴ + 1). `LOCALHOST.` is the same name in capital letters and with a dot at the end. The strings are different, but the connection goes to the same place:

    ```text
    --- 2. версія 2: denylist рядків
       http://127.0.0.1:<порт>/     → 'заборонено'
       http://2130706433:<порт>/    → 'INTERNAL: aws_secret_access_key=...'
       http://LOCALHOST.:<порт>/    → 'INTERNAL: aws_secret_access_key=...'
       звернень до внутрішнього сервісу: 3
    ```

    (`заборонено` means "forbidden", `звернень до внутрішнього сервісу` "calls to the internal service".)

    Only one spelling out of three is blocked. The "internal service" answered three times, because two of the attacker's requests reached it plus the first one from version 1.

What hurts here:

1. **The server goes anywhere.** An address from the user means a request in the server's name, with its access to the internal network.
2. **The check looks at a string, the connection at an address.** Between them there is URL parsing and DNS, and each has its own opinion about what the string means.
3. **A list of bans is never complete.** You forbid what you remembered. The attacker looks for what you forgot.

## The Problem { #problem }

The server stands **inside** the network and sees what the attacker does not: `localhost`, the database, Redis without a password, internal admin panels, the cloud metadata address with temporary keys to the whole account. A URL from a user is a request to the server to go there in its own name.

The defense "check the URL string" is almost always bypassed. The address is written differently. DNS answers differently. An allowed site redirects to an internal one. Further down the page: **why** this is so and what to check instead. We will go from simple to complex: what an "internal" address is → why a list of strings does not work → two parsers → allowlist and redirects → DNS rebinding → blind SSRF → hygiene of outgoing requests.

## Mental Model { #mental-model }

First a few words we will need.

- **DNS** (Domain Name System) is the "phone book" of the internet: it turns a name (`example.com`) into an IP address (`93.184.215.14`). The DNS records of a domain are set by its owner, **including an attacker for their own domain**.
- **TTL** (time to live) is how many seconds a DNS answer may be remembered. TTL 0 means "do not remember, ask every time", and every answer can be different.
- A **resolver** is the part of a program or OS that asks DNS and returns addresses. An HTTP client connects to exactly the addresses the resolver returned.

Now the trickiest attack on this page, one of timing. The check and the connection ask DNS **separately**, and the attacker's DNS answers them differently:

```mermaid
sequenceDiagram
    participant X as Attacker
    participant A as API (inside the network)
    participant D as DNS
    participant I as 169.254.169.254 /<br>Redis / admin panel

    X->>A: POST /preview url=http://rebind.attacker.test/
    A->>D: rebind.attacker.test?
    D-->>A: 93.184.215.14 (public): the check passed
    A->>D: rebind.attacker.test? (connecting, TTL 0)
    D-->>A: 127.0.0.1
    A->>I: GET /latest/meta-data/
    I-->>A: aws_secret_access_key=...
    A-->>X: response, error text or timing
```

Three conclusions:

1. **You have to check the address of the connection**, not the URL string: between the string and the connection there is a parser, DNS and redirects, and each of them can "change its mind".
2. **Every redirect is a new URL** with the same checks.
3. **Even without a response body** the attacker learns a lot: the code, the error text, the time. This is "blind" SSRF.

Where attackers aim and why it is dangerous: the table in [step 8](../tutorials/08_security/ssrf.md#task).

A separate note about cloud metadata (IMDS). AWS IMDSv2, the second version of the service, requires first getting a token with a `PUT` request and then sending it in the header `X-aws-ec2-metadata-token`. GCP requires the header `Metadata-Flavor: Google`, Azure `Metadata: true`. A simple SSRF through `GET` without control over headers usually cannot get it. But IMDSv1 (without a token) is still enabled on many machines, and some functions ("send a webhook with my headers") give the attacker headers too. Do not count on this: it is a layer of protection, not the protection.

## Step 1. Which Addresses Are "Internal" { #addresses }

Before forbidding anything you need to be able to answer: "is this IP address from the internet or from an internal network?". By hand that is dozens of ranges. Python already knows the classes of addresses: the `ipaddress` module of the standard library. [`examples/security/ssrf_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/ssrf_demo.py):

```python title="ssrf_demo.py (fragment)"
def normalize(ip):
    return ip.ipv4_mapped if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped else ip


def is_public(address: str) -> bool:
    ip = normalize(ipaddress.ip_address(address))
    return ip.is_global and not ip.is_multicast
```

??? question "Think: `ipaddress` has the property `is_private`. Why does the function ask `is_global` and not `not is_private`?"
    Because "not private" and "public" are not the same. There are addresses that are not in the private ranges but are not routed on the internet either. Look at `100.64.0.1` below: `private=False`, `global=False`. A `not is_private` check would let it through as "external".

```text
--- 1. які адреси публічні: ipaddress
   127.0.0.1                private=True  global=False → публічна: False
   10.0.0.5                 private=True  global=False → публічна: False
   172.16.0.1               private=True  global=False → публічна: False
   192.168.1.1              private=True  global=False → публічна: False
   169.254.169.254          private=True  global=False → публічна: False
   100.64.0.1               private=False global=False → публічна: False
   0.0.0.0                  private=True  global=False → публічна: False
   ::1                      private=True  global=False → публічна: False
   fe80::1                  private=True  global=False → публічна: False
   fd00::1                  private=True  global=False → публічна: False
   ::ffff:169.254.169.254   private=True  global=False → публічна: False
   64:ff9b::a9fe:a9fe       private=False global=True  → публічна: True
   93.184.215.14            private=False global=True  → публічна: True
```

(`публічна` means "public".)

- **`is_private` is the wrong question.** `100.64.0.1` belongs to a provider's network, **CGNAT** (Carrier-Grade NAT: the provider hides many clients behind one public address and hands out `100.64.0.0/10` addresses inside). It is not "private", but it is not public either. You need to ask `is_global`, "is it routed on the internet".
- **`::ffff:169.254.169.254`** is IPv4 inside IPv6 (IPv4-mapped), the connection will go to `169.254.169.254`. That is why the normalized address is checked: `normalize` takes the IPv4 out of it.
- **`64:ff9b::a9fe:a9fe`** is the NAT64 spelling of `169.254.169.254`. **NAT64** is a mechanism that lets IPv6-only machines reach IPv4 addresses: the IPv4 is "embedded" into the special IPv6 prefix `64:ff9b::/96`. `is_global` is `True` for it. In a network with NAT64 it leads to the metadata. Whether this is your case depends on the network; see the [limits of step 8](../tutorials/08_security/ssrf.md#limits).

The module only classifies an address. Where the address comes from is the question of the next sections.

## Step 2. A Denylist of Strings Does Not Work { #denylist }

A **denylist** is a list of forbidden values ("everything is allowed except this"). We have already seen in [plain Python](#plain-python) that a list of strings gets bypassed. Now let us see **how many** ways there are to write `127.0.0.1`, and check where the connection really goes. `socket.getaddrinfo` shows this, an OS function that turns a host into addresses to connect to:

```python title="ssrf_demo.py (fragment)"
DENY = {"localhost", "127.0.0.1", "169.254.169.254", "::1"}


def naive_allowed(url: str) -> bool:
    host = urlparse(url).hostname or ""
    return host not in DENY and not host.startswith("127.")
```

```text
--- 2. denylist рядків проти getaddrinfo
   http://127.0.0.1/            denylist пропускає: False → з'єднання з ['127.0.0.1']
   http://2130706433/           denylist пропускає: True  → з'єднання з ['127.0.0.1']
   http://0x7f.1/               denylist пропускає: True  → з'єднання з ['127.0.0.1']
   http://0177.0.0.1/           denylist пропускає: True  → з'єднання з ['127.0.0.1']
   http://[::ffff:127.0.0.1]/   denylist пропускає: True  → з'єднання з ['::ffff:127.0.0.1']
   http://LOCALHOST./           denylist пропускає: True  → з'єднання з ['127.0.0.1', '::1']
   http://0/                    denylist пропускає: True  → з'єднання з ['0.0.0.0']
```

(`denylist пропускає` means "the denylist lets it through", `з'єднання з` "connects to".)

Even with an additional `startswith("127.")` the list let six spellings out of seven through.

`getaddrinfo` (called by `requests`, `httpx` and `aiohttp`) accepts:

- the decimal form of IPv4 (`2130706433`);
- hexadecimal (`0x7f.1`);
- octal (`0177.0.0.1`);
- shortened (`127.1` has two parts instead of four; `0x7f.1` above is shortened the same way);
- a name with a dot at the end (`LOCALHOST.`) and any letter case.

A string that is not in the list leads to the same place.

??? question "Think: what if we add all these forms to the list? Is that enough then?"
    No. Besides the spellings of addresses there are **names you do not control**: any domain can have a DNS record `A 127.0.0.1`, the domain owner writes there whatever they like. There are even public services that do this for any subdomain. The string `notes.attacker.test` does not look like `localhost` in any form, but the connection will go to `127.0.0.1`.

A check that sees only the string always loses. You have to check the **IP address** you connect to, with the function `is_public` from step 1.

## Step 3. Two Parsers, Two Different Hosts { #parsers }

A **URL parser** is the code that splits an address string into parts: scheme, login, host, port, path. It seems a URL can be parsed only one way. In fact different libraries see different hosts in "strange" strings:

```text
--- 3. два парсери — два різні хости
   http://evil.example@127.0.0.1/     {'urlparse': '127.0.0.1', 'httpx': '127.0.0.1', 'yarl': '127.0.0.1'}
   http://127.0.0.1#@evil.example/    {'urlparse': '127.0.0.1', 'httpx': '127.0.0.1', 'yarl': '127.0.0.1'}
   http://127.0.0.1\@evil.example/    {'urlparse': 'evil.example', 'httpx': 'evil.example', 'yarl': "ValueError: Invalid URL: backslash ('\\')"}
```

(`urlparse` is from the standard library, `httpx` is an HTTP client, `yarl` is the parser `aiohttp` uses.)

- **`user@host`**: everything before `@` is the login, the host comes after. An "allowed" `evil.example` at the start of the string means nothing. It is simpler to forbid a login in the URL altogether.
- **`#`** starts the fragment: everything after it is not the address.

??? question "Think: in the third line `urlparse` says "host `evil.example`". You checked it against the allowlist, but the request is made by a browser engine or another library. What will happen?"
    Another library may read the same string differently. The WHATWG URL standard (browsers follow it) reads `\` as `/`, and the host becomes `127.0.0.1`. `yarl` refuses to parse it at all. Checking with one parser and requesting with another is a classic bypass.

- **The backslash.** `urlparse` and `httpx` consider the host to be `evil.example`, `yarl` refuses to parse, and WHATWG URL reads `\` as `/`, so the host becomes `127.0.0.1`.
- **The rule:** parse the URL **once** with the same parser the HTTP client uses, and pass the already parsed object on to the client. Even more reliable is to check not the host from the URL but the IP the connection really goes to.

## Step 4. Allowlist or Denylist { #allowlist }

An **allowlist** is the opposite of a denylist: "only this is allowed, the rest is forbidden". When the set of sites is known, this is the strongest defense. When the URL is arbitrary (the RSS of any site), a denylist remains, but no longer of strings: of **IP addresses after DNS**.

| | Allowlist: "only these hosts" | Denylist of IPs after DNS: "anything but the internal" |
|---|---|---|
| when | the set of sites is known in advance (avatars from two CDNs, a partner's API) | the URL is arbitrary (RSS of any site, a client's callback) |
| what to check | the host after parsing with the same parser **and** every redirect | the IP of every address from DNS at the moment of connection, every redirect |
| weak spot | an open redirect on an allowed site | classes of addresses `ipaddress` does not know (NAT64, your own networks) |
| port, scheme | only `https`, `443` | only `http`/`https`, `80`/`443` |

An allowlist is stronger, and where you can, you take it.

??? question "Think: the allowlist is only `trusted-cdn.example`. There are no mistakes in it. How will an attacker still reach `127.0.0.1`?"
    Through a **redirect**. If the allowed site has an "open redirect" (a page like `/go?to=...` that answers `302 Location: <any address>`), then the first request goes to the allowed host, and the HTTP client **itself** follows `Location` to `http://127.0.0.1/`. The allowlist checked only the first URL.

Even an allowlist without a redirect check is bypassed with a single `302`: see the walkthrough with local servers in [step 8](../tutorials/08_security/ssrf.md#old). Both approaches need one thing: **turn off automatic redirects** and check every `Location` as a new URL ([step 8](../tutorials/08_security/ssrf.md#redirects)).

Whether a client follows redirects by itself depends on the library:

| Client | Redirects by default |
|---|---|
| `requests` | follows them (`allow_redirects=True`) |
| `aiohttp` | follows them (`allow_redirects=True`, up to 10) |
| `httpx` | does **not** (`follow_redirects=False`) |
| `urllib.request` | follows them |

`urllib.request` from our [plain Python](#plain-python) follows them too, so Dmytro's version 1 is vulnerable in this way as well.

## Step 5. DNS Rebinding { #dns-rebinding }

Suppose we did everything right: resolved the name through DNS, checked every IP with `is_public`, and only then gave the URL to the client. One gap remains: **one DNS answer is checked, the connection is made by another**. To connect, the client asks DNS **again**.

This is **DNS rebinding**. The attacker controls the DNS of their domain and sets TTL 0: the first query gets a public address, the second `127.0.0.1`. This is the situation from the [diagram above](#mental-model).

The example replaces DNS with a fake resolver with two answers; no connection to the public address is made:

```python title="ssrf_demo.py (fragment)"
dns = FakeDNS(["93.184.215.14", "127.0.0.1"])
checked = [r["host"] for r in await dns.resolve("rebind.attacker.test", port)]     # the check is separate
async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(resolver=dns, use_dns_cache=False)) as session:
    async with session.get(url) as resp:                                           # the connection asks DNS once more
        ...
```

??? question "Think: the check showed `93.184.215.14`, a public address. How many times is DNS asked during the whole request, and whom will the client connect to?"
    Twice: once for the check, once for the connection. To the second question the attacker's DNS answers `127.0.0.1`, and the client goes there:

    ```text
    --- 4. DNS rebinding: перевірили одну адресу, під'єдналися до іншої
       перевірка: rebind.attacker.test → ['93.184.215.14'] публічна: True
       запит: 200 'INTERNAL: aws_secret_access_key=...' | звернень до DNS: 2, до внутрішнього: 1
       перевірка в resolver з'єднання: Blocked — rebind.attacker.test → 127.0.0.1: не публічна адреса | до внутрішнього: 1
    ```

    (`перевірка` means "check", `запит` "request", `звернень до DNS` "DNS queries", `не публічна адреса` "not a public address".)

    The first two lines: the attack succeeded. The third is the fix below.

The fix is to check **at the place where the connection takes the address**. In `aiohttp` that is the connector's resolver (the connector is the part of the client that opens the TCP connection): whatever the resolver returns is what gets connected to. We wrap any resolver with a check:

```python title="ssrf_demo.py (fragment)"
class Blocked(ValueError):
    """Not OSError: aiohttp wraps an OSError from the resolver in ClientConnectorDNSError, and "forbidden" would become "DNS failure"."""


class CheckingResolver(AbstractResolver):
    async def resolve(self, host, port=0, family=socket.AF_INET):
        results = await self.inner.resolve(host, port, family)
        for result in results:
            if not is_public(result["host"]):
                raise Blocked(f"{host} → {result['host']}: не публічна адреса")
        return results
```

The "to the internal service" counter stayed at `1`, from the first, vulnerable attempt. The second, with the check in the resolver, did not get through.

### Step by Step: Two Attempts with the Same DNS { #trace }

On the left, the common start: the check in advance. Then two branches: a connection without a check (the attack succeeded) and a connection through `CheckingResolver` (the attack is stopped).

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph N1 ["1. check in advance: DNS query 1"]
        direction LR
        a1["rebind.attacker.test"] --> a2["93.184.215.14"] --> a3{"is_public?"}
        a3 -- "yes" --> a4["allowed"]
    end
    subgraph N2 ["2. connecting without a check: DNS query 2"]
        direction LR
        b1["TCPConnector(resolver=dns)"] --> b2["127.0.0.1"] --> b3["GET /latest/meta-data/<br>200 INTERNAL"]
    end
    subgraph F1 ["3. connecting through CheckingResolver: DNS query 2"]
        direction LR
        c1["TCPConnector(resolver=<br>CheckingResolver(dns))"] --> c2["127.0.0.1"] --> c3{"is_public?"}
        c3 -- "no" --> c4["Blocked<br>no connection"]
    end
    N1 --> N2
    N1 --> F1

    class a1,a2,b1,b2,c1,c2 step
    class a3,c3 decision
    class a4 warning
    class b3 error
    class c4 success
```

What follows from this for different clients:

- **`aiohttp`**: your own resolver (`AbstractResolver` or a subclass of `ThreadedResolver`) and `use_dns_cache=False` (otherwise the client remembers the answer and the check will not see a new one). `PolicyResolver` in News Hub is built this way.
- **`requests` / `httpx`** do not let you replace the connection resolver. The options: resolve DNS yourself, check, and connect **to the IP**, passing the name in `Host` (for `https` also SNI and certificate verification by name, which is hard to do right); or send all outgoing requests through a proxy that checks the address itself (for example, Smokescreen); or a network policy that does not let the downloading process into the internal network.
- **Proxies from environment variables.** `httpx` and `requests` take `HTTP_PROXY`/`HTTPS_PROXY` by default (`trust_env=True`), `aiohttp` does not (`trust_env=False`). Through a proxy the connection goes to the **proxy**, and your resolver does not see the target; then the proxy has to check the address.

## Step 6. Blind SSRF: the Body Is Not Visible { #blind }

"But we do not return the response" is a common wrong idea. Dmytro might decide: the preview will show only "the source is available" or the reason for the error, without the text of the page. The preview endpoint returns only the code or the reason of the error:

```python title="ssrf_demo.py (fragment)"
@app.get("/preview")
async def preview(url: str) -> dict[str, str]:
    try:
        async with httpx.AsyncClient(timeout=2) as client:
            response = await client.get(url)
        return {"result": f"HTTP {response.status_code}"}                 # we do not return the body…
    except httpx.HTTPError as error:
        return {"result": type(error).__name__}                          # …but we do return the reason for the refusal
```

??? question "Think: there is no body. What will the attacker still learn by going through the ports `127.0.0.1:1`, `:2`, … `:65535`?"
    Which ports are open, that is, which services run inside. `HTTP 200` means there is a service, `ConnectError` means there is no port:

    ```text
    --- 5. сліпий SSRF: тіла не видно, але текст помилки сканує порти
       /preview?url=http://127.0.0.1:<порт сервісу>/ → {'result': 'HTTP 200'}
       /preview?url=http://127.0.0.1:<порт без сервісу>/ → {'result': 'ConnectError'}
       звернень до внутрішнього сервісу: 2
    ```

    (`тіла не видно, але текст помилки сканує порти` means "the body is not visible, but the error text scans ports", `порт без сервісу` "a port without a service".)

The server has become a port scanner of the internal network: `200` means there is a service, `ConnectError` no port, a timeout a firewall. Such SSRF is called **blind**: the answer is not visible, but its consequences are. And the request still reached the internal service; for `GET /admin/delete?id=1` without authentication that is enough. So: do not return the body **and** do not tell the reasons apart to the outside ("the source is unavailable"), and above all, do not make the request where it is not allowed.

## Hygiene of Outgoing Requests { #outbound-hygiene }

Checking the address is the main thing but not everything. Every outgoing request to someone else's URL means someone else's server, which may answer slowly, at great length and with the wrong thing. **Egress** is all the traffic that leaves your server; it can also be restricted by the network.

| What | Why |
|---|---|
| a timeout for the whole request | a slow server (`slowloris` in reverse) does not hold a worker for minutes |
| a ceiling on the size, reading in chunks | `Content-Length` may be missing or lie; 10 GB into memory means the process crashes |
| the expected `Content-Type` | an "RSS" that turned out to be HTML or a binary goes no further |
| only `http`/`https`, ports 80/443 | `file://`, `gopher://`, `redis://`, port 6379 are other protocols and services |
| no login in the URL and no other people's headers | do not forward the user's `Authorization` to someone else's server |
| `trust_env` under control | a proxy from the environment bypasses the address check |
| the response is untrusted input | validation with a model, like any request body ([OWASP API10](owasp_api_top10.md#api10)) |
| a separate network or an egress proxy | if the check is bypassed, the process still does not see internal services |

??? question "Think: the address is checked, it really is public. Why are a timeout and a size limit also security and not just "convenience"?"
    Because a public server can belong to an attacker too. It can send the answer one byte per minute, and every such request occupies a server worker. Or send 10 GB without `Content-Length`, and the process crashes when memory runs out. A few such "sources", and the server serves nobody (denial of service).

!!! tip "Interactive diagram"
    [SSRF and signed webhooks: an allowed and a private address, a correct and a foreign signature](../interactive/ssrf_and_webhook_flow.html){ target=_blank }

## In News Hub { #news-hub }

The admin adds an RSS source by URL, and the server downloads it with the function `safe_fetch`: it is the same story of Dmytro from the top of the page, only with all the steps of protection. The full walkthrough of the code, the tests on two local servers and the limits: [Step 8. SSRF Prevention](../tutorials/08_security/ssrf.md).

| Idea from this page | `news_hub/safe_fetch.py` |
|---|---|
| address classes, IPv4 in IPv6 | `normalize`, `is_public_ip` (`is_global and not is_multicast`) |
| a check without DNS | `check_url`: scheme, host, no login, port; an IP literal in the URL at once |
| a check at the moment of connection (DNS rebinding) | `PolicyResolver(ThreadedResolver)`, `use_dns_cache=False` |
| redirects | `allow_redirects=False`, every `Location` goes through `check_url` again, no more than 3 |
| proxy from the environment | `trust_env=False` |
| timeout, size, type | `ClientTimeout(total=10)`, `_read_limited` (2 MB), `FEED_CONTENT_TYPES` |
| blind SSRF | outward there is `SourceFetchReport` (a summary), not the body; errors are `400 заборонена адреса` ("forbidden address") / `502 джерело недоступне` ("source unavailable") |
| the resolver's exception | `UnsafeURL(ValueError)`, not `OSError`, so aiohttp does not turn it into a DNS error |
| the policy as a parameter | `FetchPolicy` through `Depends(get_fetch_policy)`; tests widen it explicitly |

Limits worth knowing: `scraper.py` goes only to rbc.ua pages, but with an ordinary `aiohttp.ClientSession()`, and redirects from them are not checked ([limits of step 8](../tutorials/08_security/ssrf.md#limits)); `502` contains the text of the `aiohttp` error: convenient for the admin, and the endpoint is available only to the admin.

OWASP numbering: in the comments of step 8 SSRF is "OWASP Top 10, A10" (the 2021 edition). In the 2025 edition there is no separate item: SSRF (CWE-918) went into A01 Broken Access Control. In the OWASP API Security Top 10 2023 it is API7.

## Common Mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| checking `hostname in DENY` | `2130706433`, `0x7f.1`, `LOCALHOST.` get through | checking the IP after DNS |
| `ip.is_private` as "internal" | `100.64.0.0/10` gets through; the `is_private` lists also changed in Python patch versions (CVE-2024-4032) | `is_global`, with IPv4-in-IPv6 normalization |
| checking DNS separately from the connection | DNS rebinding | a check in the connection resolver |
| checking when the URL is **added** | DNS changes later | checking on **every** connection |
| `requests.get(url)` after a check | a redirect to an internal address | `allow_redirects=False`, every `Location` again |
| different parsers for the check and the request | `\`, `@`, `#` are parsed differently | one parsed object from check to request |
| the other server's answer passed out as it is | reading internal services | a summary, not the body |
| different errors to the outside | a port scanner | one message |
| no timeout and size limit | a worker hangs, memory runs out | `timeout`, reading in chunks with a ceiling |
| `httpx`/`requests` with `trust_env=True` on a server with `HTTP_PROXY` | the connection goes through the proxy past the check | `trust_env=False` or a check in the proxy |
| the resolver's exception is a subclass of `OSError` | aiohttp turns "forbidden" into "DNS error" | your own exception based on `ValueError` |

## Debugging { #debugging }

- **Where did the client really connect?** Your own resolver that logs every address it returned: `aiohttp` connects exactly to them. `TraceConfig` (`on_dns_resolvehost_start`/`_end`, `on_request_redirect`) shows when and for which host there was a DNS query and where a redirect led.
- **What does DNS return?** `python -c "import socket; print(socket.getaddrinfo('host', 443))"`: the same as the application sees (taking `/etc/hosts` and the container's DNS into account).
- **Tests without the internet.** A local server as the "internal" service and a counter of calls to it that must stay at zero; a fake resolver for rebinding. This is done in the examples (`ssrf_plain.py`, `ssrf_demo.py`) and in the News Hub tests ([API Security Testing in Python: Attacks as pytest Tests](../tutorials/08_security/security_tests.md#attacks)).

## Security and Limits { #security }

- **Several layers.** An IP check in the code, an egress firewall or a separate network for the process that downloads other people's URLs, IMDSv2 with a restricted hop limit in the cloud (the hop limit is how many network "hops" the response with the IMDSv2 token may pass; with a value of 1 the token will not reach a container behind an extra network layer), authentication on internal services (Redis with a password, not "it is inside anyway").
- **Not only HTTP.** SSRF also comes from XML with external entities (XXE), from libraries that "open" a URL (`PIL.Image.open(urlopen(...))`, rendering HTML to PDF with `<img src>`), and from SVG.
- **IPv6.** `getaddrinfo` returns both `A` and `AAAA` (DNS records with IPv4 and IPv6 addresses). **Every** address from the answer must be checked, not just the first.
- **The check does not replace rights.** Who may add URLs to download is also a question of authorization: in News Hub only the admin.

## Check Yourself { #questions }

1. Why does `hostname not in {"localhost", "127.0.0.1"}` not protect against SSRF?
2. Why is `is_private` the wrong check? Which one is right?
3. What is DNS rebinding, and why does checking DNS "in advance" not save you from it?
4. Where do you check the IP in `aiohttp` so that the checked address and the connection address are the same?
5. How is a host allowlist bypassed without a single mistake in the allowlist itself?
6. What is dangerous about an endpoint that returns only the response code of another server?
7. Why is it better to derive the resolver's exception from `ValueError` and not `OSError`?
8. What is dangerous about the `HTTPS_PROXY` variable on a server that checks addresses in a resolver?

??? success "Answers"

    1. `getaddrinfo` accepts decimal, hexadecimal, octal forms, a name with a dot at the end, any letter case, IPv4 in IPv6, and any domain can point to `127.0.0.1`.
    2. `is_private` does not cover, for example, `100.64.0.0/10`. The right one is `is_global` after IPv4-in-IPv6 normalization (and not multicast).
    3. The attacker's DNS with TTL 0 gives a public address for the check and an internal one for the connection. The check "in advance" looks at a different answer than the one used to connect.
    4. In the connector's resolver (`TCPConnector(resolver=...)`, `use_dns_cache=False`): the connection goes exactly to the addresses the resolver returned.
    5. With an open redirect on an allowed site: a `302` to an internal address, and the client follows it by itself.
    6. It is blind SSRF: the request to the internal service was made, and the code, the error text and the time give a port scanner.
    7. aiohttp wraps an `OSError` from the resolver into `ClientConnectorDNSError`: a forbidden address would look like a DNS failure and, for example, get into retries.
    8. A client with `trust_env=True` connects to the proxy, not to the target; the resolver sees the proxy's address, and the target is not checked.

## What's Next { #next }

[Webhook Signature Verification in Python with HMAC](webhooks_and_signatures.md): SSRF is requests from us; now, requests to us from other systems, and how to tell real ones from forged ones.

**Sources:** [OWASP — Server Side Request Forgery Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html); [OWASP API7:2023 Server Side Request Forgery](https://owasp.org/API-Security/editions/2023/en/0xa7-server-side-request-forgery/); [OWASP Top 10:2025 — A01 Broken Access Control](https://owasp.org/Top10/2025/A01_2025-Broken_Access_Control/) (CWE-918); Python — [`ipaddress`](https://docs.python.org/3/library/ipaddress.html), [`socket.getaddrinfo`](https://docs.python.org/3/library/socket.html#socket.getaddrinfo), [`urllib.request`](https://docs.python.org/3/library/urllib.request.html); aiohttp — [Client reference: resolvers](https://docs.aiohttp.org/en/stable/client_reference.html#resolvers), [Tracing](https://docs.aiohttp.org/en/stable/tracing_reference.html); httpx — [Redirects](https://www.python-httpx.org/quickstart/#redirection-and-history), [Environment variables](https://www.python-httpx.org/environment_variables/); [WHATWG URL Standard](https://url.spec.whatwg.org/); AWS — [Use IMDSv2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-service.html); [Smokescreen](https://github.com/stripe/smokescreen).
