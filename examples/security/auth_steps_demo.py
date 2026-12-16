"""Автентифікація у FastAPI крок за кроком — у тому порядку, що й офіційний підручник FastAPI (Security).

python auth_steps_demo.py

Крок 1. OAuth2PasswordBearer: токен у заголовку, нічого не перевіряється.
Крок 2. get_current_user: з токена — користувач (поки «декодування» фейкове).
Крок 3. Простий вхід формою OAuth2: токен = ім'я користувача (так НЕ можна — показано чому).
Крок 4. JWT і хеш пароля (pwdlib, Argon2) — як радить документація FastAPI.

Паролі й ключ генеруються тут, запити — через TestClient, без мережі.
"""
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from fastapi.testclient import TestClient
from pwdlib import PasswordHash
from pydantic import BaseModel

PASSWORD = secrets.token_urlsafe(12)         # пароль Олени для цього запуску
SECRET_KEY = secrets.token_urlsafe(48)       # ключ підпису для цього запуску


def title(text: str) -> None:
    print(f"--- {text}")


def show(label: str, response) -> None:
    print(f"   {label:38} → {response.status_code} {response.json()}")


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# =============================================================================
# Крок 1. Токен у заголовку
# =============================================================================
step1 = FastAPI()
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")


@step1.get("/items")
def read_items(token: Annotated[str, Depends(oauth2_scheme)]) -> dict[str, str]:
    return {"token": token}


title("крок 1. OAuth2PasswordBearer лише читає заголовок")
api = TestClient(step1)
r = api.get("/items")
print(f"   {'GET /items без заголовка':38} → {r.status_code} {r.json()} | WWW-Authenticate: {r.headers['www-authenticate']}")
show("GET /items, Bearer abc", api.get("/items", headers=bearer("abc")))
show("GET /items, Bearer not-a-token-at-all", api.get("/items", headers=bearer("not-a-token-at-all")))


# =============================================================================
# Крок 2. Поточний користувач
# =============================================================================
class User(BaseModel):
    username: str
    full_name: str | None = None
    disabled: bool = False


def fake_decode_token(token: str) -> User:
    return User(username=token + "fakedecoded", full_name="Олена Коваль")


def get_current_user_step2(token: Annotated[str, Depends(oauth2_scheme)]) -> User:
    return fake_decode_token(token)


step2 = FastAPI()


@step2.get("/users/me")
def read_me_step2(current_user: Annotated[User, Depends(get_current_user_step2)]) -> User:
    return current_user


title("крок 2. get_current_user: з токена — користувач")
show("GET /users/me, Bearer olena", TestClient(step2).get("/users/me", headers=bearer("olena")))


# =============================================================================
# Крок 3. Простий вхід формою: токен = ім'я (НЕБЕЗПЕЧНО)
# =============================================================================
class UserInDB(User):
    hashed_password: str


def fake_hash_password(password: str) -> str:
    return "fakehashed" + password


fake_users_db = {
    "olena": UserInDB(username="olena", full_name="Олена Коваль", hashed_password=fake_hash_password(PASSWORD)),
    "taras": UserInDB(username="taras", full_name="Тарас Бондар", hashed_password=fake_hash_password("taras-pw"),
                      disabled=True),
}


def get_current_user_step3(token: Annotated[str, Depends(oauth2_scheme)]) -> User:
    user = fake_users_db.get(token)                   # «декодування»: токен і є ім'я
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication credentials",
                            headers={"WWW-Authenticate": "Bearer"})
    return user


def get_current_active_user_step3(current_user: Annotated[User, Depends(get_current_user_step3)]) -> User:
    if current_user.disabled:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Inactive user")
    return current_user


step3 = FastAPI()


@step3.post("/token")
def login_step3(form_data: Annotated[OAuth2PasswordRequestForm, Depends()]) -> dict[str, str]:
    user = fake_users_db.get(form_data.username)
    if user is None or fake_hash_password(form_data.password) != user.hashed_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Incorrect username or password")
    return {"access_token": user.username, "token_type": "bearer"}


@step3.get("/users/me")
def read_me_step3(current_user: Annotated[User, Depends(get_current_active_user_step3)]) -> User:
    return current_user


title("крок 3. вхід формою; токен = ім'я")
api = TestClient(step3)
show("POST /token olena + пароль", api.post("/token", data={"username": "olena", "password": PASSWORD}))
show("POST /token olena + чужий пароль", api.post("/token", data={"username": "olena", "password": "guess"}))
show("GET /users/me, Bearer olena", api.get("/users/me", headers=bearer("olena")))
show("GET /users/me, Bearer taras (вимкнений)", api.get("/users/me", headers=bearer("taras")))
print("   у базі лежить:", fake_users_db["taras"].hashed_password)


# =============================================================================
# Крок 4. JWT + хеш пароля (pwdlib, Argon2)
# =============================================================================
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30
password_hash = PasswordHash.recommended()                          # Argon2id
DUMMY_HASH = password_hash.hash("dummypassword")                    # для невідомих імен — той самий час

users_db = {
    "olena": UserInDB(username="olena", full_name="Олена Коваль", hashed_password=password_hash.hash(PASSWORD)),
}


class Token(BaseModel):
    access_token: str
    token_type: str


def authenticate_user(username: str, password: str) -> UserInDB | None:
    user = users_db.get(username)
    if user is None:
        password_hash.verify(password, DUMMY_HASH)                  # хеш рахується завжди
        return None
    if not password_hash.verify(password, user.hashed_password):
        return None
    return user


def create_access_token(data: dict, expires_delta: timedelta) -> str:
    to_encode = data | {"exp": datetime.now(timezone.utc) + expires_delta}
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


credentials_exception = HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Could not validate credentials",
                                      headers={"WWW-Authenticate": "Bearer"})


def get_current_user(token: Annotated[str, Depends(oauth2_scheme)]) -> UserInDB:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.InvalidTokenError:
        raise credentials_exception from None
    user = users_db.get(payload.get("sub", ""))
    if user is None:
        raise credentials_exception
    return user


CurrentUserDep = Annotated[UserInDB, Depends(get_current_user)]

step4 = FastAPI()


@step4.post("/token")
def login(form_data: Annotated[OAuth2PasswordRequestForm, Depends()]) -> Token:
    user = authenticate_user(form_data.username, form_data.password)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Incorrect username or password",
                            headers={"WWW-Authenticate": "Bearer"})
    access_token = create_access_token({"sub": user.username}, timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    return Token(access_token=access_token, token_type="bearer")


@step4.get("/users/me", response_model=User)
def read_me(current_user: CurrentUserDep) -> UserInDB:
    return current_user


title("крок 4. JWT і хеш пароля")
print("   хеш у базі:", users_db["olena"].hashed_password[:31] + "…")
api = TestClient(step4)
r = api.post("/token", data={"username": "olena", "password": PASSWORD})
token = r.json()["access_token"]
print(f"   {'POST /token olena + пароль':38} → {r.status_code} token_type={r.json()['token_type']}, "
      f"токен {token[:20]}…")
show("GET /users/me з JWT", api.get("/users/me", headers=bearer(token)))
show("GET /users/me, Bearer olena", api.get("/users/me", headers=bearer("olena")))
forged = jwt.encode({"sub": "olena", "exp": 9999999999}, "attacker-key-that-is-long-enough-32b", algorithm=ALGORITHM)
show("GET /users/me, чужий ключ підпису", api.get("/users/me", headers=bearer(forged)))
expired = create_access_token({"sub": "olena"}, timedelta(minutes=-1))
show("GET /users/me, прострочений", api.get("/users/me", headers=bearer(expired)))
show("POST /token nobody", api.post("/token", data={"username": "nobody", "password": "x"}))
