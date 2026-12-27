---
title: "SSRF Prevention in Python: Check the IP and Redirects"
description: "How to protect a server from SSRF in Python with aiohttp: why checking the URL string is not enough, IP after DNS, redirects, ports, size and tests."
---

# SSRF Prevention in Python: Check the IP and Redirects

**In short.** Check not the address string but the IP the server really connects to, and do it after every redirect. In `aiohttp` this check goes into a custom resolver. Add a timeout, a size limit and a list of allowed schemes and ports. In a test prove that the request did not reach the internal server.

> Step 8 · chapter 2 of 4. Code: [`news_hub/safe_fetch.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/safe_fetch.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/api.py), [`migrations/versions/0003_sources_table.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/migrations/versions/0003_sources_table.py).
> Example: [`examples/security_step/ssrf_step_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security_step/ssrf_step_demo.py): all servers are on `127.0.0.1`, it does not go to the internet.
> Theory: [Part VIII. API Security](../../08_security/README.md): [SSRF Attack Explained: How to Prevent It in Python](../../08_security/ssrf_and_outbound.md).

!!! tip "Interactive diagram"
    [SSRF and signed webhooks: an allowed and a private address, a correct and a foreign signature](../../interactive/ssrf_and_webhook_flow.html){ target=_blank }

> **What you will take away from this chapter.** You will see how "protection by the URL string" is bypassed with a single redirect, and you will build a way out to the network that checks not the string but the **IP the connection really goes to**: before DNS, after DNS and on every redirect. And also why `400` in a test does not prove anything yet, while an empty request counter does.

## The task { #task }

Dmytro wants to take news not only from rbc.ua: the more trusted sources, the less he depends on the accents of one site. The new feature: the admin adds an RSS source by address (`POST /api/sources`), the server downloads the feed (`POST /api/sources/{id}/fetch`) and passes it through the same `parse_pravda_rss` → `NewsItem` → database. The sources live in a new table `sources` (migration `0003`, unique `url`).

This is where **SSRF** (Server-Side Request Forgery, OWASP Top 10, A10) appears. An attacker cannot reach the internal network themselves, but they can **ask the server**. Remember the [courier from the start of the step](index.md#idea): the office sends the courier to any address from a note. What hides behind "internal" addresses:

| Address | What can be there |
|---|---|
| `127.0.0.1`, `localhost`, `[::1]` | the server itself: Redis without a password, admin panels, debug panels |
| `10.x`, `172.16–31.x`, `192.168.x` | other services of the company |
| `169.254.169.254` | **cloud metadata** (AWS, GCP, Azure): temporary access keys to the whole account |
| `0.0.0.0`, `100.64.x` | "this host", the provider's network (CGNAT) |

??? question "Think: “only the admin can add sources”. Is SSRF then a threat at all?"
    Yes, for three reasons. First: the admin's password can be stolen, and then SSRF is the way from "someone broke into the news admin panel" to "someone got the keys to the cloud". Second: the admin is a human and can paste an address from an email without checking where it really leads (and only the server will see the redirect). Third: from step 9 sources can be added through the bot, and after that, who knows. Every entry point for a URL from outside is that same courier, so the check must be in one place, in the courier, not on every door.

The task: the server downloads **any** public RSS feed and **no** internal address, neither directly nor through a redirect.

## The old protection: check the string { #old }

The typical protection from the OWASP A10 examples is a list of allowed hosts:

```python title="приклад з OWASP Top 10, A10 (стартовий код)"
ALLOWED_HOSTS_FOR_FETCH = ['i.imgur.com', 'avatars.githubusercontent.com']

def is_safe_url(url):
    parsed = urlparse(url)
    return parsed.hostname in ALLOWED_HOSTS_FOR_FETCH

def upload_avatar(request):
    url = request.POST.get('avatar_url')
    if not is_safe_url(url):
        raise PermissionDenied
    response = requests.get(url)
```

(The title of the block says "an example from OWASP Top 10, A10 (starter code)".)

??? question "Think: `is_safe_url` lets through only two hosts. How can an attacker get the response of an internal service?"
    It is the URL **string** that was checked, while the connection goes wherever the network says. Whoever controls an allowed site (or finds an "open redirect" in it) answers `302` to an internal address, and `requests.get` or `urllib` follows the redirect on its own. The same trick in plain Python: an "allowed" server on `127.0.0.1` (it is in the list) answers `302` to the "internal" `localhost:<port>/latest/meta-data/`:

    ```text
    --- 1. Простий Python: allowlist рядка + urllib іде за перенаправленням сам
    is_safe_url: True
    фінальна адреса: http://localhost:45827/latest/meta-data/
    відповідь: INTERNAL: aws_secret_access_key=...
    ```

    The output says: an allowlist of the string plus `urllib`, which follows the redirect itself. The check passed, yet the response came from the "internal" service.

For our case an allowlist does not fit anyway: the admin must be able to add any RSS, not three sites known in advance.

## The idea: check not the address on the envelope, but the door you knock on { #idea }

The courier got a note "1 Khreshchatyk Street". You can check the writing: "Khreshchatyk is a public street, fine". But on the way there is a sign on the door, "we have moved to the basement of the bank, entrance from the yard", and the courier obediently goes there. You have to check not the writing on the note but the **door the courier knocks on**, every time they are told to go somewhere else.

On a network the "door" is the IP address to which a TCP connection is opened. Only the one who connects knows it: after DNS, after every redirect. So `safe_fetch` has three levels of checks:

1. **Before the network**: what is visible in the URL itself: the scheme, the port, a login, an IP literal.
2. **After DNS**: the IP that DNS returned is checked by the **resolver of the connection itself**.
3. **On every redirect**: the new address goes through points 1 and 2 again.

## Change 1: checks without DNS, `check_url` { #check-url }

Let us start with what is visible in the URL itself:

```python title="news_hub/safe_fetch.py"
def check_url(url: str | URL, policy: FetchPolicy = DEFAULT_POLICY) -> URL:
    """The checks that need no DNS. Returns the parsed URL."""
    parsed = URL(url)
    if parsed.scheme not in ("http", "https"):
        raise UnsafeURL(f"схема {parsed.scheme or '(немає)'}: дозволено лише http і https")
    if not parsed.host:
        raise UnsafeURL("в адресі немає хоста")
    if parsed.user or parsed.password:
        raise UnsafeURL("логін і пароль в адресі не дозволено")
    if parsed.port not in policy.allowed_ports:
        raise UnsafeURL(f"порт {parsed.port}: дозволено {sorted(policy.allowed_ports)}")
    try:
        literal = ipaddress.ip_address(parsed.host)
    except ValueError:
        return parsed                    # a host name — the resolver will check it after DNS
    check_ip(str(literal), policy)       # aiohttp does not resolve an IP in the address — we check it here
    return parsed
```

Which IP is "public" is decided by the standard `ipaddress` module, and what is allowed, by `FetchPolicy`:

```python title="news_hub/safe_fetch.py"
def normalize(ip: IPAddress) -> IPAddress:
    """::ffff:127.0.0.1 is 127.0.0.1: we check the IPv4 inside the IPv6."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def is_public_ip(ip: IPAddress) -> bool:
    """is_global: not private, not loopback, not link-local, not 0.0.0.0, not reserved, not 100.64/10."""
    ip = normalize(ip)
    return ip.is_global and not ip.is_multicast


@dataclass(frozen=True)
class FetchPolicy:
    """What is allowed. By default only the public internet; tests narrow or widen it explicitly."""
    allow_ip: Callable[[IPAddress], bool] = is_public_ip
    allowed_ports: frozenset[int] = frozenset({80, 443})
    max_redirects: int = 3
    max_bytes: int = 2_000_000
    timeout: float = 10.0
    content_types: tuple[str, ...] = FEED_CONTENT_TYPES


def check_ip(address: str, policy: FetchPolicy) -> None:
    ip = normalize(ipaddress.ip_address(address.split("%")[0]))      # fe80::1%eth0 → fe80::1
    if not policy.allow_ip(ip):
        raise UnsafeURL(f"адреса {ip} — {describe(ip)}: сервер туди не звертається")
```

Note that we do not write the list of "bad" networks ourselves. The list of private, reserved and special ranges is long and changes; `ipaddress.is_global` maintains it from the IANA registries. A home-made "denylist" with `127.`, `10.`, `192.168.` would miss half of them.

??? question "Think: which of these addresses will `check_url` let through: `http://127.0.0.1/`, `http://2130706433/`, `http://0x7f.1/`, `http://localhost/admin`?"
    ```text
    --- 2. check_url — перевірки без DNS
    file:///etc/passwd                            → UnsafeURL: схема file: дозволено лише http і https
    gopher://example.com/                         → UnsafeURL: схема gopher: дозволено лише http і https
    http://example.com:6379/                      → UnsafeURL: порт 6379: дозволено [80, 443]
    http://example.com:22/                        → UnsafeURL: порт 22: дозволено [80, 443]
    https://user:pass@example.com/                → UnsafeURL: логін і пароль в адресі не дозволено
    http://127.0.0.1/                             → UnsafeURL: адреса 127.0.0.1 — loopback: сервер туди не звертається
    http://[::1]/                                 → UnsafeURL: адреса ::1 — loopback: сервер туди не звертається
    http://[::ffff:127.0.0.1]/                    → UnsafeURL: адреса 127.0.0.1 — loopback: сервер туди не звертається
    http://169.254.169.254/latest/meta-data/      → UnsafeURL: адреса 169.254.169.254 — link-local: сервер туди не звертається
    http://10.0.0.5/                              → UnsafeURL: адреса 10.0.0.5 — приватна мережа: сервер туди не звертається
    http://192.168.1.1/                           → UnsafeURL: адреса 192.168.1.1 — приватна мережа: сервер туди не звертається
    http://0.0.0.0/                               → UnsafeURL: адреса 0.0.0.0 — 0.0.0.0 — «цей хост»: сервер туди не звертається
    http://100.64.0.1/                            → UnsafeURL: адреса 100.64.0.1 — не публічна: сервер туди не звертається
    http://2130706433/                            → пройшов, host=2130706433
    http://0x7f.1/                                → пройшов, host=0x7f.1
    http://127.1/                                 → пройшов, host=127.1
    http://localhost/admin                        → пройшов, host=localhost
    https://www.pravda.com.ua/rss/view_news/      → пройшов, host=www.pravda.com.ua
    ```

    In the output, "пройшов" means "passed"; the other lines say why the address is refused. `127.0.0.1` is stopped, but the last five passed: for `ipaddress` they are not IP addresses but **names**. Yet `2130706433` (decimal notation), `0x7f.1` (hexadecimal), `127.1` (short form) and `localhost` are all `127.0.0.1`. A name cannot be checked without DNS, so the resolver takes over from here. `check_url` is only the first filter, and it "knows" this: it returns a URL without promising that the address is safe.

## Change 2: the IP after DNS, `PolicyResolver` { #resolver }

```python title="news_hub/safe_fetch.py"
class PolicyResolver(ThreadedResolver):
    """DNS + a check: aiohttp connects only to the addresses that this resolver returned."""

    def __init__(self, policy: FetchPolicy) -> None:
        super().__init__()
        self._policy = policy

    async def resolve(self, host: str, port: int = 0,
                      family: socket.AddressFamily = socket.AF_INET) -> list[ResolveResult]:
        results = await super().resolve(host, port, family)
        for result in results:           # "2130706433", "0x7f.1", "localhost" — getaddrinfo gives 127.0.0.1
            check_ip(result["host"], self._policy)
        return results
```

The same names through the resolver (only `getaddrinfo`, no connection):

```text
--- 3. PolicyResolver — ті самі імена після DNS (лише getaddrinfo)
localhost       → UnsafeURL: адреса 127.0.0.1 — loopback: сервер туди не звертається
2130706433      → UnsafeURL: адреса 127.0.0.1 — loopback: сервер туди не звертається
0x7f.1          → UnsafeURL: адреса 127.0.0.1 — loopback: сервер туди не звертається
127.1           → UnsafeURL: адреса 127.0.0.1 — loopback: сервер туди не звертається
017700000001    → UnsafeURL: адреса 127.0.0.1 — loopback: сервер туди не звертається
```

Each line says: the address is `127.0.0.1`, loopback, the server does not go there. If DNS returns **several** addresses, each one is checked: one internal address among public ones is already a refusal.

??? question "Think: why not do it more simply: first `socket.getaddrinfo(host)`, check the IP, and then an ordinary `session.get(url)`?"
    Because between "we asked DNS" and "we connected", DNS is asked **twice**: by us, for the check, and by the library, for the connection. An attacker's DNS server can answer differently: the first time a public IP (the check passed), the second time `127.0.0.1` (the connection went inside). This is **DNS rebinding**, and such a record with a short TTL is not hard to make.

    `PolicyResolver` is the resolver **of the connection itself**: aiohttp connects exactly to the addresses it returned and checked. And `use_dns_cache=False` does not allow taking an old answer from the cache. Nothing changes between the check and the connection, because it is one and the same DNS answer.

**Why `check_url` checks an IP literal itself.** For `http://169.254.169.254/` aiohttp **does not call** the resolver: the address is already there. So an IP in a URL is checked right away, without DNS.

## Change 3: every redirect goes through the checks again { #redirects }

```python title="news_hub/safe_fetch.py"
async def safe_fetch(url: str, policy: FetchPolicy = DEFAULT_POLICY) -> FetchResult:
    """GET of a foreign address with all checks. UnsafeURL — the address is forbidden; FetchError — it failed."""
    current = check_url(url, policy)
    chain = [str(current)]
    connector = aiohttp.TCPConnector(resolver=PolicyResolver(policy), use_dns_cache=False)
    timeout = aiohttp.ClientTimeout(total=policy.timeout)
    # trust_env=False: no HTTP_PROXY from the environment — otherwise the connection would go through a proxy, past our resolver
    async with aiohttp.ClientSession(connector=connector, timeout=timeout, trust_env=False) as session:
        for redirects in range(policy.max_redirects + 1):
            try:
                async with session.get(current, headers=HEADERS, allow_redirects=False) as resp:
                    if resp.status in REDIRECT_STATUSES:
                        location = resp.headers.get("Location")
                        if not location:
                            raise FetchError(f"HTTP {resp.status} без Location")
                        current = check_url(current.join(URL(location)), policy)
                        chain.append(str(current))
                        continue
                    if resp.status != 200:
                        raise FetchError(f"HTTP {resp.status}")
                    if resp.content_type not in policy.content_types:
                        raise FetchError(f"тип вмісту {resp.content_type}: очікуємо RSS/XML")
                    body = await _read_limited(resp, policy.max_bytes)
                    return FetchResult(url=str(current), content_type=resp.content_type, body=body,
                                       redirects=redirects, charset=resp.charset, chain=chain)
            except (aiohttp.ClientError, asyncio.TimeoutError) as error:   # in 3.10 this is not yet TimeoutError
                raise FetchError(f"{type(error).__name__}: {error}") from error
    raise FetchError(f"більше {policy.max_redirects} перенаправлень")
```

`allow_redirects=False` is the key point: the redirect is followed not by aiohttp "on its own" but by our loop, and every new address from `Location` goes through `check_url`, and the connection to it through `PolicyResolver` again. `current.join(URL(location))` resolves relative addresses (`/rss` → `http://сайт/rss`).

All the checks together:

| Check | Why |
|---|---|
| only the `http`/`https` scheme | `file:///etc/passwd`, `gopher://` are other protocols |
| only port 80/443 | `http://example.com:6379/` is Redis, `:22` is SSH |
| no `user:pass@` in the URL | credentials of someone else's service in our request |
| an IP literal in the address is checked right away | for `http://169.254.169.254/` aiohttp **does not call** the resolver |
| name → IP through `PolicyResolver`, every address | `localhost`, `2130706433`, DNS rebinding |
| redirects by hand (`allow_redirects=False`), each one through `check_url` and the resolver again, at most 3 | this is exactly how the string protection was bypassed |
| a 10 s timeout, up to 2,000,000 bytes (read in chunks of 64 KB), the type `application/rss+xml`, `application/atom+xml`, `application/xml`, `text/xml` | a slow or endless server does not hold us; the response can only be a feed |
| `trust_env=False` | with `HTTP_PROXY` in the environment the connection would go through a proxy, past our resolver |

The size is read in chunks, because `Content-Length` may be absent or may lie:

```python title="news_hub/safe_fetch.py"
async def _read_limited(resp: aiohttp.ClientResponse, max_bytes: int) -> bytes:
    if resp.content_length is not None and resp.content_length > max_bytes:
        raise FetchError(f"відповідь {resp.content_length} байт — більше за {max_bytes}")
    body = bytearray()
    async for chunk in resp.content.iter_chunked(64 * 1024):        # Content-Length may be absent
        body += chunk
        if len(body) > max_bytes:
            raise FetchError(f"відповідь більша за {max_bytes} байт")
    return bytes(body)
```

??? question "Think: why limit the size and the type if the address is surely public?"
    Because public does not mean honest. A server at any public address can send an endless stream of bytes (the server runs out of memory), answer one byte a minute (the worker hangs forever) or return an HTML page that the RSS parser does not know what to do with. The timeout, the size ceiling and the content type protect the server's **resources**, and the IP checks protect the **network**. Both are needed.

Step by step: `feed` is an "external" site, `/to-metadata` answers `302` to the metadata address (the test `test_redirect_is_checked_again`):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph H0 ["redirect 0: http://feed/to-metadata"]
        direction LR
        h1{"check_url:<br>scheme, port"} -- "yes" --> h2["PolicyResolver:<br>DNS → IP"] --> h3{"is the IP allowed?"} -- "yes" --> h4["GET → 302<br>Location: 169.254.169.254"]
    end
    subgraph H1 ["redirect 1: http://169.254.169.254/latest/meta-data/"]
        direction LR
        k1{"check_url:<br>scheme, port"} -- "yes" --> k2{"is the IP literal<br>public?"} -- "no, link-local" --> k3["UnsafeURL →<br>400 forbidden address"]
    end
    subgraph R ["result"]
        direction LR
        r1["internal server:<br>0 requests"] ~~~ r2["in the database:<br>nothing new"]
    end
    H0 --> H1 --> R

    class h1,h3,k1,k2 decision
    class h2 step
    class h4 warning
    class k3 error
    class r1,r2 success
```

## The result: redirects on local servers { #result-redirects }

Two aiohttp servers on `127.0.0.1`: `feed` with redirect routes and an "internal" one that counts how many requests reached it. The policy is the same as in the tests: loopback is allowed, but **only the port** of `feed`:

```python title="examples/security_step/ssrf_step_demo.py (fragment)"
local = FetchPolicy(allow_ip=lambda ip: ip.is_loopback, allowed_ports=frozenset({feed.port}))
for path in ["/moved", "/to-internal", "/to-metadata", "/to-file", "/page", "/loop"]:
    await safe_fetch(str(feed.make_url(path)), local)
await safe_fetch("http://localhost/rss")            # the default policy
```

??? question "Think: `/to-internal` redirects to the “internal” server, and `/loop` to itself. What does each return, and how many requests reach the “internal” one?"
    ```text
    --- 4. safe_fetch проти двох локальних серверів
    /moved        → OK redirects=1 chain=['/moved', '/rss'] bytes=2776
    /to-internal  → UnsafeURL: порт 35269: дозволено [37849]
    /to-metadata  → UnsafeURL: адреса 169.254.169.254 — link-local: сервер туди не звертається
    /to-file      → UnsafeURL: схема file: дозволено лише http і https
    /page         → FetchError: тип вмісту text/html: очікуємо RSS/XML
    /loop         → FetchError: більше 3 перенаправлень
    DEFAULT localhost → UnsafeURL: адреса 127.0.0.1 — loopback: сервер туди не звертається
    запитів до внутрішнього сервера: 0
    ```

    The last line says "requests to the internal server: 0". The server ports are random and change with every run.

    - **An ordinary redirect** (`/moved → /rss`) works: `redirects=1`, the chain is visible.
    - **To the internal service, the metadata, `file://`**: refused at the **address from `Location`**, even before the connection. The counter of the "internal" server is 0.
    - **A loop** stops at the fourth step: `max_redirects=3`.
    - **`UnsafeURL` versus `FetchError`.** The first means "you may not go there" (`400`), the second "you may, but it did not work" (`502`).

## The source endpoints { #endpoints }

The policy is a dependency, not a global constant inside the endpoint: this way tests can **explicitly** substitute their own.

```python title="news_hub/api.py (fragment)"
def get_fetch_policy() -> FetchPolicy:
    """What may be downloaded. Tests override it: a local server only where it is explicitly needed."""
    return DEFAULT_POLICY


FetchPolicyDep = Annotated[FetchPolicy, Depends(get_fetch_policy)]


@app.post("/api/sources", response_model=SourceOut, status_code=status.HTTP_201_CREATED, tags=["admin"],
          summary="Додати RSS-джерело", description=CREATE_SOURCE_DOC, dependencies=[AdminDep], ...)
async def create_source(body: SourceCreate, sources: SourcesDep, policy: FetchPolicyDep) -> SourceRow:
    """A check without the network (scheme, port, IP in the address); DNS and the connection are checked at every fetch."""
    try:
        url = str(check_url(body.url, policy))
    except UnsafeURL as error:
        raise unsafe(error) from error
    try:
        return await sources.create(url, body.name)
    except IntegrityError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"джерело {url} уже є") from error


@app.post("/api/sources/{source_id}/fetch", response_model=SourceFetchReport, tags=["admin"],
          summary="Зібрати новини з RSS-джерела", description=FETCH_SOURCE_DOC, dependencies=[AdminDep], ...)
async def fetch_source(row: SourceDep, repo: RepoDep, policy: FetchPolicyDep) -> SourceFetchReport:
    """RSS → `parse_pravda_rss` (RSS 2.0) → `NewsItem` → database. We do not give the response content out — only a summary."""
    try:
        result = await safe_fetch(row.url, policy)
    except UnsafeURL as error:
        raise unsafe(error) from error
    except FetchError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=f"джерело недоступне: {error}") from error
    ...
```

`SourceCreate` requires `url` and `name`. Two more endpoints are `GET /api/sources` and `DELETE /api/sources/{source_id}`. All four work only with `AdminDep`. The API responses (the admin with a token, the same example):

```text
--- 5. Ендпоінти /api/sources (адмін з токеном)
POST /api/sources http://169.254.169.254/latest/meta-data/ → 400 {'detail': 'заборонена адреса: адреса 169.254.169.254 — link-local: сервер туди не звертається'}
POST /api/sources http://localhost:6379/ → 400 {'detail': 'заборонена адреса: порт 6379: дозволено [80, 443]'}
POST /api/sources file:///etc/passwd → 400 {'detail': 'заборонена адреса: схема file: дозволено лише http і https'}
POST /api/sources http://[::ffff:127.0.0.1]/ → 400 {'detail': 'заборонена адреса: адреса 127.0.0.1 — loopback: сервер туди не звертається'}
POST /api/sources http://localhost/admin → 201 {'id': 1, 'url': 'http://localhost/admin'}
   POST /api/sources/1/fetch → 400 {'detail': 'заборонена адреса: адреса 127.0.0.1 — loopback: сервер туди не звертається'}
POST /api/sources http://2130706433/ → 201 {'id': 2, 'url': 'http://2130706433/'}
   POST /api/sources/2/fetch → 502 {'detail': 'джерело недоступне: InvalidUrlClientError: 2130706433 - is not a canonical IPv4 address'}
```

In the responses, `заборонена адреса` means "forbidden address" and `джерело недоступне` means "the source is unavailable".

??? question "Think: `http://localhost/admin` got `201` when it was added. Would it not be better to check DNS right at adding time and refuse?"
    No, because DNS can change between "added" and "downloaded". Today `news.example.com` points to a public address, and tomorrow the owner of the domain switches it to `127.0.0.1`. A check at adding time would give **false confidence**: "we did check". So at adding time we check only what is visible in the string (scheme, port, IP literal), and the resolver checks the IP after DNS at **every** connection. That is what happened: `/fetch` for `localhost` → `400 … loopback`.

- **`http://2130706433/`** was stopped by aiohttp itself (3.14): it does not accept a non-canonical IPv4 notation in a URL. On versions that accept it, the resolver stops the address, see the output above. The protection does not rely on a single check.
- **The response is only a summary.** `SourceFetchReport` contains the number of news items found, saved and rejected, not the body of the response. Even if something gets through, the attacker will not see what was there. Such SSRF is called "blind".

## Tests: an "internal" server that must not be touched { #tests }

In the tests both servers are on `127.0.0.1`. The policy is widened **explicitly**, with a parameter through `dependency_overrides`, not with an environment variable: a variable can be forgotten on a server, while a parameter is visible in the test code.

```python title="tests/integration/test_sources_ssrf.py (fragment)"
@pytest.fixture
def local_policy(feed: TestServer) -> FetchPolicy:
    policy = FetchPolicy(allow_ip=lambda ip: ip.is_loopback, allowed_ports=frozenset({feed.port}),
                         max_bytes=1_000_000)
    app.dependency_overrides[get_fetch_policy] = lambda: policy
    return policy
```

The "internal" one is unreachable because only the port of `feed` is allowed, just as in a real network where there is no route to an internal service. The route `/to-metadata` redirects to `169.254.169.254` **with the same port** as `feed`, so that the IP check fires and not the port check. The full list of tests is in [API Security Testing in Python: Attacks as pytest Tests](security_tests.md#files).

## Limits { #limits }

- **The allowlist of news domains** (`NewsItem.only_allowed`: `rbc.ua`, `pravda.com.ua`, `epravda.com.ua`) is a **content** rule: whose news we store. `safe_fetch` is a **network** rule: where the server connects. One does not replace the other.
- **`scraper.py`** (step 2) goes only to rbc.ua pages (`is_rbc_host`), but through an ordinary `aiohttp.ClientSession()`: aiohttp follows redirects there on its own, without an IP check. This is the [Try it yourself](checkpoint.md#try-yourself) task.
- **`is_global` does not know everything.** For `64:ff9b::a9fe:a9fe` (the NAT64 form of `169.254.169.254`) and `::127.0.0.1` (an obsolete IPv4-compatible form) `is_public_ip` returns `True` (Python 3.12):

    ```text
    --- межі is_global (NAT64, IPv4-сумісний запис)
    64:ff9b::a9fe:a9fe        public=True
    ::127.0.0.1               public=True
    ```

    In a network with NAT64 the first address really does lead to the metadata. If the server runs in such a network, narrow `allow_ip`: your own function in `FetchPolicy`.

How to choose a protection when the server downloads a URL:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q1{"is the URL set by a human<br>or another system?"} -- "no, only the code" --> A1["a constant in the code<br>PAGES in scraper.py"]
    Q1 -- "yes" --> Q2{"is the set of sites<br>known in advance?"}
    Q2 -- "yes" --> A2["host allowlist<br>+ redirect checks"]
    Q2 -- "no" --> A3["safe_fetch: IP after DNS,<br>ports, size, type"]
    A2 --> W["in any case:<br>do not pass the response on as is"]
    A3 --> W

    class Q1,Q2 decision
    class A1,A2,A3 success
    class W warning
```

In depth: [OWASP — SSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html); Python: [`ipaddress`](https://docs.python.org/3/library/ipaddress.html); aiohttp: [Resolvers](https://docs.aiohttp.org/en/stable/client_reference.html#resolvers).

## The rule { #rule }

!!! tip "Rule"
    Check not the URL string but the **IP the server connects to**: in the resolver of the connection, for every address from DNS and for every redirect. The scheme, port and login in the URL are checked before the network; the timeout, size and type while reading. Give out a summary, not the response of a foreign server. Widen the policy only explicitly, with a parameter.

**Next:** [FastAPI Webhook Example: HMAC Signature, Replay Protection](webhooks.md).
