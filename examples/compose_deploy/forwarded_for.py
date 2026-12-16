"""Хто клієнт за проксі: спершу простий Python, потім справжній ProxyHeadersMiddleware з uvicorn.

    pip install uvicorn
    python examples/compose_deploy/forwarded_for.py

peer — адреса того, хто відкрив TCP-з'єднання. За nginx це завжди nginx (10.28.0.10).
X-Forwarded-For — заголовок, який може написати будь-хто: і nginx, і клієнт.
"""
import asyncio

from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

NGINX = "10.28.0.10"

# (хто, peer, X-Forwarded-For, що відбулося насправді)
CASES = [
    ("Олена через nginx", NGINX, "93.184.216.34"),
    ("зловмисник через nginx, nginx ДОПИСУЄ", NGINX, "6.6.6.6, 203.0.113.66"),
    ("зловмисник через nginx, nginx ПЕРЕЗАПИСУЄ", NGINX, "203.0.113.66"),
    ("зловмисник напряму на api:8000", "10.28.0.3", "6.6.6.6"),
]


# --- 1. Простий Python: три способи визначити клієнта
def peer_only(peer: str, xff: str) -> str:
    return peer                                                  # заголовок ігноруємо


def trust_all(peer: str, xff: str) -> str:
    return xff.split(",")[0].strip()                             # крайній лівий — «як написано»


def trust_proxy(peer: str, xff: str, trusted: set[str]) -> str:
    if peer not in trusted:
        return peer                                              # не проксі — заголовку не віримо
    for address in reversed([a.strip() for a in xff.split(",")]):
        if address not in trusted:
            return address                                       # крайній правий, якому не довіряємо
    return peer


print("--- 1. простий Python")
for label, peer, xff in CASES:
    print(f"{label}: peer={peer}, X-Forwarded-For: {xff}")
    print(f"    лише peer → {peer_only(peer, xff):<14} вірити всім → {trust_all(peer, xff):<14} "
          f"вірити лише nginx → {trust_proxy(peer, xff, {NGINX})}")


# --- 2. Те саме робить uvicorn: ProxyHeadersMiddleware і FORWARDED_ALLOW_IPS (--forwarded-allow-ips)
async def app(scope, receive, send):                             # ASGI-застосунок: запам'ятати, кого він бачить
    scope["state"]["client"] = scope["client"][0]


async def client_seen_by_app(trusted: str, peer: str, xff: str) -> str:
    middleware = ProxyHeadersMiddleware(app, trusted_hosts=trusted)
    scope = {"type": "http", "client": (peer, 50000), "headers": [(b"x-forwarded-for", xff.encode())],
             "scheme": "http", "state": {}}
    await middleware(scope, None, None)
    return scope["state"]["client"]


async def main() -> None:
    print("--- 2. uvicorn ProxyHeadersMiddleware: request.client.host")
    for trusted in ("127.0.0.1", "*", NGINX):
        print(f"FORWARDED_ALLOW_IPS={trusted}")
        for label, peer, xff in CASES:
            print(f"    {label:<42} → {await client_seen_by_app(trusted, peer, xff)}")


asyncio.run(main())
