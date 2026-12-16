"""Хто клієнт за проксі — лише стандартна бібліотека.

    python server/forwarded_plain.py

Застосунок бачить адресу того, хто відкрив TCP-з'єднання (peer). За nginx це завжди nginx.
Справжню адресу nginx передає заголовком X-Forwarded-For. Але заголовок може написати будь-хто.
Три версії функції client_ip(): ігнорувати заголовок, вірити всім, вірити лише проксі.
"""

NGINX = "10.231.7.10"


def client_ip_peer(peer: str, headers: dict[str, str]) -> str:
    return peer                                                    # заголовків не дивимось


def client_ip_trust_all(peer: str, headers: dict[str, str]) -> str:
    return headers.get("x-forwarded-for", peer)                    # віримо будь-кому


def client_ip_trusted(peer: str, headers: dict[str, str], trusted: set[str]) -> str:
    if peer in trusted and "x-forwarded-for" in headers:           # заголовок — лише від проксі
        return headers["x-forwarded-for"].split(",")[-1].strip()
    return peer


CASES = [
    ("Олена через nginx", NGINX, {"x-forwarded-for": "93.184.216.34"}),
    ("Ірина через nginx", NGINX, {"x-forwarded-for": "198.51.100.7"}),
    ("зловмисник напряму, з підробкою", "203.0.113.66", {"x-forwarded-for": "6.6.6.6"}),
]

for label, peer, headers in CASES:
    print(f"--- {label}: peer={peer}, X-Forwarded-For={headers['x-forwarded-for']}")
    print(f"   лише peer          → {client_ip_peer(peer, headers)}")
    print(f"   вірити всім        → {client_ip_trust_all(peer, headers)}")
    print(f"   вірити лише nginx  → {client_ip_trusted(peer, headers, {NGINX})}")
