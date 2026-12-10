"""Адмін-доступ: пароль (bcrypt) → JWT → `require_admin` на кожному ендпоінті запису. Крок 8.

Основа — стартовий шаблон бекенду (`backend/`):
`core/security.py` (хеш пароля, `create_access_token`, `decode_token`), `api/deps.py`
(`get_current_admin`: 401 — недійсний чи прострочений токен, 403 — не адмін) і `api/admin/auth.py`
(`POST /admin/auth/token`). Рефакторинг кроку 8:
- налаштування — `AdminSettings` з середовища, без значень «change-me» за замовчуванням: секрет JWT
  коротший за 32 символи — застосунок не стартує; нічого не задано — ендпоінти запису відповідають 503;
- у середовищі — **хеш** пароля (`ADMIN_PASSWORD_HASH`), а не сам пароль; згенерувати:
  `python -m news_hub.security`;
- bcrypt напряму: паролі довші за 72 байти bcrypt не приймає (ValueError) — такий пароль просто
  неправильний, а не помилка 500;
- ім'я порівнюється `hmac.compare_digest`, а пароль перевіряється завжди, навіть для чужого імені:
  за часом відповіді не видно, чи вгадали ім'я;
- алгоритм зафіксовано в коді (HS256), `decode` вимагає `exp`, `sub` і `role`.
Виправлення безпеки (після рецензії):
- `LoginGuard` — невдалі входи рахуються ще й на **ім'я**, а не лише на адресу (middleware): підбір пароля
  до єдиного адміна з тисячі адрес упирається в `LOGIN_FAIL_LIMIT` за `LOGIN_FAIL_WINDOW`, а не лише в bcrypt;
- адміни Telegram (`BOT_ADMIN_IDS`) — частина тих самих `AdminSettings`: одне місце, одне правило
  «адмін-доступ не налаштовано — адміна немає ніде», ні в API, ні в боті.

JWT: header.payload.signature, підпис — HMAC-SHA256(header.payload, JWT_SECRET). Сервер нічого не
зберігає: будь-хто, хто знає секрет, може випустити токен — тому секрет довгий, випадковий і лише в env.

Крок 9 — бот як клієнт API. Ролі в токені:
- `admin` — адмін (вхід паролем або адмін з `BOT_ADMIN_IDS`, токен для якого підписав бот);
- `bot` — сам бот: службові ендпоінти (підписки, налаштування чатів) і дії від імені користувача, чий id —
  у заголовку `X-Bot-User` (ліміти рахуються на людину, а не на весь бот);
- `user` — людина з Mini App після перевірки `initData` (`sub` = `tg<id>`).
Бот не знає пароля адміна: він сам підписує короткі токени ключем `JWT_SECRET` (`TokenSigner`).
"""
import argparse
import getpass
import hashlib
import hmac
import os
import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Literal

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis

JWT_ALGORITHM = "HS256"          # у коді, а не з env: алгоритм — не налаштування
# Годинники машин розходяться: токен, підписаний щойно (бот в іншому контейнері, процес на іншому ядрі, WSL,
# що підводить час назад на частку секунди), може мати iat «з майбутнього» — і PyJWT відхилив би його як
# ImmatureSignatureError → 401. 10 секунд допуску на iat/nbf/exp — не дірка: токен і так живе хвилини.
CLOCK_SKEW_SECONDS = 10
MIN_SECRET_LENGTH = 32
BCRYPT_HASH = re.compile(r"\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}")     # $2b$12$ + сіль і хеш (22 + 31)
BCRYPT_MAX_BYTES = 72
LOGIN_FAIL_LIMIT = int(os.getenv("LOGIN_FAIL_LIMIT", "20"))       # невдалих входів на одне ім'я за вікно
LOGIN_FAIL_WINDOW = int(os.getenv("LOGIN_FAIL_WINDOW", "900"))    # секунд


@dataclass(frozen=True)
class AdminSettings:
    jwt_secret: str
    username: str
    password_hash: str
    expire_minutes: int = 30
    telegram_ids: frozenset[int] = frozenset()     # адміни в боті: /scrape (крок 9)


def parse_telegram_ids(raw: str) -> frozenset[int]:
    """BOT_ADMIN_IDS=1001, 2002 → {1001, 2002}. Не число — помилка при старті, а не «адміна немає»."""
    items = [item for item in raw.replace(" ", "").split(",") if item]
    if not all(item.isascii() and item.isdecimal() for item in items):
        raise RuntimeError("BOT_ADMIN_IDS — числові id Telegram через кому, наприклад 1001,2002")
    return frozenset(int(item) for item in items)


def load_admin_settings(env: Mapping[str, str] = os.environ) -> AdminSettings | None:
    """None — адмінку не налаштовано (ендпоінти запису → 503). Налаштовано погано — RuntimeError при старті."""
    secret, password_hash = env.get("JWT_SECRET", ""), env.get("ADMIN_PASSWORD_HASH", "")
    telegram_ids = parse_telegram_ids(env.get("BOT_ADMIN_IDS", ""))
    if not secret and not password_hash:
        if telegram_ids:
            # Раніше бот мав власний список адмінів і працював без адмінки API: два правила «хто адмін».
            raise RuntimeError("BOT_ADMIN_IDS задано, а адмін-доступ — ні: задай JWT_SECRET і ADMIN_PASSWORD_HASH "
                               "(адмін один для API і бота)")
        return None
    if len(secret) < MIN_SECRET_LENGTH:
        raise RuntimeError(f"JWT_SECRET має бути не коротшим за {MIN_SECRET_LENGTH} символи; "
                           "згенеруй: python -m news_hub.security")
    if not BCRYPT_HASH.fullmatch(password_hash):
        # Крок 11: не лише «починається з $2» — Compose підставляє $змінні в .env без лапок, і обрізаний
        # хеш «$2b$12» проходив цю перевірку, а вхід відповідав 500. Тепер — помилка при старті.
        raise RuntimeError("ADMIN_PASSWORD_HASH — bcrypt-хеш ($2b$12$ + 53 символи), а не пароль і не обрізаний "
                           "рядок; у .env для Compose — в одинарних лапках; згенеруй: python -m news_hub.security")
    return AdminSettings(jwt_secret=secret, username=env.get("ADMIN_USERNAME", "admin"),
                         password_hash=password_hash,
                         expire_minutes=int(env.get("JWT_EXPIRE_MINUTES", "30")),
                         telegram_ids=telegram_ids)


def telegram_admin_ids(settings: AdminSettings | None) -> frozenset[int]:
    """Кому в боті можна /scrape: адмінку не налаштовано — нікому."""
    return settings.telegram_ids if settings is not None else frozenset()


# ---------------------------------------------------------------------------
# Пароль
# ---------------------------------------------------------------------------

def hash_password(password: str, rounds: int = 12) -> str:
    """bcrypt: сіль у самому хеші, 2^rounds ітерацій — навмисно повільно (~0,2 с при 12)."""
    data = password.encode()
    if len(data) > BCRYPT_MAX_BYTES:
        raise ValueError(f"пароль довший за {BCRYPT_MAX_BYTES} байти: bcrypt його не прийме")
    return bcrypt.hashpw(data, bcrypt.gensalt(rounds)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    data = password.encode()
    if len(data) > BCRYPT_MAX_BYTES:        # bcrypt ≥ 5 кидає ValueError — для нас це просто «не той пароль»
        return False
    return bcrypt.checkpw(data, password_hash.encode())


def authenticate(settings: AdminSettings, username: str, password: str) -> bool:
    name_ok = hmac.compare_digest(username.encode(), settings.username.encode())
    password_ok = verify_password(password, settings.password_hash)     # завжди — однаковий час
    return name_ok and password_ok


class LoginGuard:
    """Невдалі входи на одне ім'я — з будь-яких адрес разом.

    Ліміт middleware рахує спроби з однієї адреси: атака з тисячі адрес його не помічає. Тут лічильник —
    на ім'я: після LOGIN_FAIL_LIMIT невдач за вікно вхід під цим іменем закритий (429) до кінця вікна,
    і bcrypt навіть не запускається. Ціна — атакувальник може на ці хвилини закрити вхід і справжньому
    адміну; для єдиного адміна це краще, ніж необмежений підбір. Ім'я в ключі — хешем: у Redis не
    потрапляє довільний рядок від клієнта, а для чужих імен відповідь така сама — ім'я не вгадаєш.
    """

    def __init__(self, redis: Redis, limit: int = LOGIN_FAIL_LIMIT, window: int = LOGIN_FAIL_WINDOW) -> None:
        self._redis, self.limit, self.window = redis, limit, window

    @staticmethod
    def key(username: str) -> str:
        return "login:fail:" + hashlib.sha256(username.casefold().encode()).hexdigest()[:32]

    async def retry_after(self, username: str) -> int:
        """0 — можна пробувати; інакше — скільки секунд вхід під цим іменем закритий."""
        key = self.key(username)
        count = await self._redis.get(key)
        if count is None or int(count) < self.limit:
            return 0
        return max(int(await self._redis.ttl(key)), 1)

    async def failed(self, username: str) -> None:
        async with self._redis.pipeline(transaction=True) as pipe:      # INCR + EXPIRE NX — разом, як у RateLimiter
            pipe.incr(self.key(username))
            pipe.expire(self.key(username), self.window, nx=True)
            await pipe.execute()

    async def succeeded(self, username: str) -> None:
        await self._redis.delete(self.key(username))


# ---------------------------------------------------------------------------
# Токен
# ---------------------------------------------------------------------------

Role = Literal["admin", "bot", "user"]


def create_access_token(settings: AdminSettings, subject: str, now: datetime | None = None,
                        role: Role = "admin", minutes: int | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    payload = {"sub": subject, "role": role, "iat": now,
               "exp": now + timedelta(minutes=minutes or settings.expire_minutes)}
    return jwt.encode(payload, settings.jwt_secret, algorithm=JWT_ALGORITHM)


class TokenSigner:
    """Крок 9: короткі токени, які бот підписує сам (`JWT_SECRET`), — пароль адміна боту не потрібен.

    Токен живе `minutes` хвилин; новий підписується за хвилину до кінця старого (кеш у пам'яті процесу).
    """

    def __init__(self, settings: AdminSettings, minutes: int = 10) -> None:
        self._settings, self._minutes = settings, minutes
        self._cache: dict[tuple[str, str], tuple[str, datetime]] = {}

    def token(self, subject: str, role: Role) -> str:
        now = datetime.now(timezone.utc)
        cached = self._cache.get((subject, role))
        if cached is not None and cached[1] - now > timedelta(minutes=1):
            return cached[0]
        token = create_access_token(self._settings, subject, now=now, role=role, minutes=self._minutes)
        self._cache[(subject, role)] = (token, now + timedelta(minutes=self._minutes))
        return token


def decode_token(settings: AdminSettings, token: str) -> dict[str, Any]:
    """Підпис, строк дії і обов'язкові поля. Помилки — jwt.ExpiredSignatureError / jwt.InvalidTokenError."""
    payload: dict[str, Any] = jwt.decode(token, settings.jwt_secret, algorithms=[JWT_ALGORITHM],
                                         options={"require": ["exp", "sub", "role"]}, leeway=CLOCK_SKEW_SECONDS)
    return payload


# ---------------------------------------------------------------------------
# Залежності FastAPI
# ---------------------------------------------------------------------------

bearer_scheme = HTTPBearer(auto_error=False, description="POST /api/admin/token → access_token")


def get_admin_settings(request: Request) -> AdminSettings:
    settings: AdminSettings | None = request.app.state.admin
    if settings is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="адмін-доступ не налаштовано: задай JWT_SECRET і ADMIN_PASSWORD_HASH")
    return settings


AdminSettingsDep = Annotated[AdminSettings, Depends(get_admin_settings)]


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail=detail, headers={"WWW-Authenticate": "Bearer"})


CredentialsDep = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]


def _payload(settings: AdminSettings, credentials: HTTPAuthorizationCredentials | None) -> dict[str, Any]:
    """401 — немає токена, підроблений чи прострочений."""
    if credentials is None:
        raise _unauthorized("потрібен токен: Authorization: Bearer <access_token>")
    try:
        return decode_token(settings, credentials.credentials)
    except jwt.ExpiredSignatureError as error:
        raise _unauthorized("токен прострочений") from error
    except jwt.InvalidTokenError as error:
        raise _unauthorized("недійсний токен") from error


def require_admin(settings: AdminSettingsDep, credentials: CredentialsDep) -> str:
    """401 — немає токена, підроблений чи прострочений; 403 — токен справжній, але не адміна."""
    payload = _payload(settings, credentials)
    if payload["role"] != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="потрібні права адміністратора")
    subject: str = payload["sub"]
    return subject


def require_bot(settings: AdminSettingsDep, credentials: CredentialsDep) -> str:
    """Крок 9: службові ендпоінти бота (підписки, налаштування чатів) — лише токен ролі `bot`."""
    payload = _payload(settings, credentials)
    if payload["role"] != "bot":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="лише для Telegram-бота")
    subject: str = payload["sub"]
    return subject


def require_reader(settings: AdminSettingsDep, credentials: CredentialsDep) -> str:
    """Крок 9: дії з LLM (аналіз, «простіше», питання) — адмін, бот від імені людини або людина з Mini App.

    Анонімно — ні: кожен виклик моделі коштує грошей, і ліміт треба рахувати на когось.
    """
    payload = _payload(settings, credentials)
    if payload["role"] not in ("admin", "bot", "user"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="невідома роль токена")
    subject: str = payload["sub"]
    return subject


AdminDep = Depends(require_admin)
BotDep = Depends(require_bot)
ReaderDep = Depends(require_reader)


def env_lines(password: str, quoted: bool = True) -> list[str]:
    """Рядки ADMIN_PASSWORD_HASH і JWT_SECRET.

    quoted=True — для `export` у shell і `.env` Compose: у хеші є `$`, одинарні лапки не дають його підставити.
    quoted=False — для `docker run --env-file` (крок 10): там значення береться буквально, разом з лапками,
    і хеш у лапках уже не хеш — застосунок не стартує.
    """
    q = "'" if quoted else ""
    return [f"ADMIN_PASSWORD_HASH={q}{hash_password(password)}{q}", f"JWT_SECRET={q}{secrets.token_urlsafe(48)}{q}"]


def main(argv: list[str] | None = None) -> None:
    """python -m news_hub.security [--env-file] → рядки для .env: хеш пароля і випадковий секрет JWT."""
    parser = argparse.ArgumentParser(description="Хеш пароля адміна й секрет JWT для змінних середовища")
    parser.add_argument("--env-file", action="store_true", help="без лапок — для docker run --env-file")
    args = parser.parse_args(argv)
    password = getpass.getpass("Пароль адміністратора: ")
    print("\n".join(env_lines(password, quoted=not args.env_file)))


if __name__ == "__main__":
    main()
