"""SSRF кроку 8: наївний захист рядком, check_url, PolicyResolver, перенаправлення на локальних серверах, API.

python ssrf_step_demo.py — усі сервери на 127.0.0.1; в інтернет скрипт не ходить (лише getaddrinfo для імен
на кшталт localhost, які резолвляться локально).
"""
import asyncio
import ipaddress
import secrets
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse

from aiohttp import web
from aiohttp.test_utils import TestServer

from _step import STEP, open_api, title
from news_hub.safe_fetch import (DEFAULT_POLICY, FetchError, FetchPolicy, PolicyResolver, UnsafeURL,
                                 check_url, is_public_ip, safe_fetch)

FEED = (STEP / "tests" / "fixtures" / "pravda_rss.xml").read_bytes()
RSS = "application/rss+xml"


def plain_python() -> None:
    title("1. Простий Python: allowlist рядка + urllib іде за перенаправленням сам")

    class Internal(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            self.send_response(200); self.end_headers()
            self.wfile.write(b"INTERNAL: aws_secret_access_key=...")

        def log_message(self, *args: object) -> None: ...

    internal = HTTPServer(("127.0.0.1", 0), Internal)
    target = f"http://localhost:{internal.server_port}/latest/meta-data/"

    class Allowed(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            self.send_response(302); self.send_header("Location", target); self.end_headers()

        def log_message(self, *args: object) -> None: ...

    allowed = HTTPServer(("127.0.0.1", 0), Allowed)
    for server in (internal, allowed):
        threading.Thread(target=server.serve_forever, daemon=True).start()

    ALLOWED_HOSTS_FOR_FETCH = ["127.0.0.1"]          # «дозволений сайт» у цій демонстрації

    def is_safe_url(url: str) -> bool:
        return urlparse(url).hostname in ALLOWED_HOSTS_FOR_FETCH

    url = f"http://127.0.0.1:{allowed.server_port}/avatar.png"
    print("is_safe_url:", is_safe_url(url))
    with urllib.request.urlopen(url, timeout=5) as resp:
        print("фінальна адреса:", resp.geturl())
        print("відповідь:", resp.read().decode())
    for server in (internal, allowed):
        server.shutdown()


def check_url_table() -> None:
    title("2. check_url — перевірки без DNS")
    for url in ["file:///etc/passwd", "gopher://example.com/", "http://example.com:6379/", "http://example.com:22/",
                "https://user:pass@example.com/", "http://127.0.0.1/", "http://[::1]/", "http://[::ffff:127.0.0.1]/",
                "http://169.254.169.254/latest/meta-data/", "http://10.0.0.5/", "http://192.168.1.1/",
                "http://0.0.0.0/", "http://100.64.0.1/", "http://2130706433/", "http://0x7f.1/", "http://127.1/",
                "http://localhost/admin", "https://www.pravda.com.ua/rss/view_news/"]:
        try:
            print(f"{url:45} → пройшов, host={check_url(url).host}")
        except UnsafeURL as error:
            print(f"{url:45} → UnsafeURL: {error}")
    title("межі is_global (NAT64, IPv4-сумісний запис)")
    for raw in ["64:ff9b::a9fe:a9fe", "::127.0.0.1"]:
        print(f"{raw:25} public={is_public_ip(ipaddress.ip_address(raw))}")


async def resolver_table() -> None:
    title("3. PolicyResolver — ті самі імена після DNS (лише getaddrinfo)")
    resolver = PolicyResolver(DEFAULT_POLICY)
    for host in ["localhost", "2130706433", "0x7f.1", "127.1", "017700000001"]:
        try:
            await resolver.resolve(host, 80)
            print(f"{host:15} → дозволено")
        except UnsafeURL as error:
            print(f"{host:15} → UnsafeURL: {error}")
    await resolver.close()


async def redirects() -> None:
    title("4. safe_fetch проти двох локальних серверів")
    hits: list[str] = []

    async def secret(request: web.Request) -> web.Response:
        hits.append(request.path)
        return web.Response(body=FEED, content_type=RSS)

    internal_app = web.Application()
    internal_app.router.add_get("/{tail:.*}", secret)
    async with TestServer(internal_app) as internal:
        port = 0

        def redirect(target):  # type: ignore[no-untyped-def]
            async def handler(request: web.Request) -> web.Response:
                return web.Response(status=302, headers={"Location": target()})
            return handler

        async def rss(request: web.Request) -> web.Response:
            return web.Response(body=FEED, content_type=RSS)

        async def html(request: web.Request) -> web.Response:
            return web.Response(text="<html>не стрічка</html>", content_type="text/html")

        feed_app = web.Application()
        feed_app.router.add_get("/rss", rss)
        feed_app.router.add_get("/page", html)
        feed_app.router.add_get("/moved", redirect(lambda: "/rss"))
        feed_app.router.add_get("/to-internal", redirect(lambda: str(internal.make_url("/admin"))))
        feed_app.router.add_get("/to-metadata", redirect(lambda: f"http://169.254.169.254:{port}/latest/meta-data/"))
        feed_app.router.add_get("/to-file", redirect(lambda: "file:///etc/passwd"))
        feed_app.router.add_get("/loop", redirect(lambda: "/loop"))
        async with TestServer(feed_app) as feed:
            port = feed.port
            local = FetchPolicy(allow_ip=lambda ip: ip.is_loopback, allowed_ports=frozenset({feed.port}))
            for path in ["/moved", "/to-internal", "/to-metadata", "/to-file", "/page", "/loop"]:
                try:
                    result = await safe_fetch(str(feed.make_url(path)), local)
                    chain = [str(Path(u.split(str(feed.port))[-1])) for u in result.chain]
                    print(f"{path:13} → OK redirects={result.redirects} chain={chain} bytes={len(result.body)}")
                except (UnsafeURL, FetchError) as error:
                    print(f"{path:13} → {type(error).__name__}: {error}")
            try:
                await safe_fetch("http://localhost/rss")
            except UnsafeURL as error:
                print(f"DEFAULT localhost → UnsafeURL: {error}")
            print("запитів до внутрішнього сервера:", len(hits))


def api() -> None:
    title("5. Ендпоінти /api/sources (адмін з токеном)")
    from news_hub.security import hash_password

    password = secrets.token_urlsafe(12)
    env = {"JWT_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD_HASH": hash_password(password, rounds=4)}
    with open_api(env) as client:
        token = client.post("/api/admin/token", json={"username": "admin", "password": password}).json()
        client.headers["Authorization"] = f"Bearer {token['access_token']}"
        for url in ["http://169.254.169.254/latest/meta-data/", "http://localhost:6379/", "file:///etc/passwd",
                    "http://[::ffff:127.0.0.1]/", "http://localhost/admin", "http://2130706433/"]:
            r = client.post("/api/sources", json={"url": url, "name": "джерело"})
            body = r.json()
            print(f"POST /api/sources {url} → {r.status_code}",
                  {k: body[k] for k in ("id", "url")} if r.status_code == 201 else body)
            if r.status_code == 201:
                f = client.post(f"/api/sources/{body['id']}/fetch")
                print(f"   POST /api/sources/{body['id']}/fetch → {f.status_code} {f.json()}")


plain_python()
check_url_table()
asyncio.run(resolver_table())
asyncio.run(redirects())
api()
