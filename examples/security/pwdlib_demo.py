"""pwdlib — хешування паролів, яке радить документація FastAPI (замість passlib).

python pwdlib_demo.py        # потрібен pip install "pwdlib[argon2,bcrypt]"

Паролі вигадані. Показано: recommended() = Argon2id, verify повертає bool, verify_and_update
перехешовує старий bcrypt-хеш в Argon2id при вході.
"""
import time

import bcrypt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from pwdlib.hashers.bcrypt import BcryptHasher


def title(text: str) -> None:
    print(f"--- {text}")


title("1. PasswordHash.recommended()")
password_hash = PasswordHash.recommended()
print("   хешери:", [type(h).__name__ for h in password_hash.hashers])
stored = password_hash.hash("Kyiv2024!")
print("   hash('Kyiv2024!') →", stored[:40] + "…")
start = time.perf_counter()
print("   verify(правильний) →", password_hash.verify("Kyiv2024!", stored),
      f"за {time.perf_counter() - start:.3f} с")
print("   verify(неправильний) →", password_hash.verify("kyiv2024!", stored), "(без винятку)")

title("2. кілька алгоритмів: старі bcrypt-хеші + нові Argon2id")
mixed = PasswordHash((Argon2Hasher(), BcryptHasher()))           # перший — для нових хешів
old_bcrypt = bcrypt.hashpw(b"Kyiv2024!", bcrypt.gensalt(10)).decode()
print("   у базі старий хеш:", old_bcrypt[:7] + "…")
valid, updated = mixed.verify_and_update("Kyiv2024!", old_bcrypt)
print("   verify_and_update →", valid, "| новий хеш:", (updated or "None")[:30] + "…")
valid, updated = mixed.verify_and_update("Kyiv2024!", updated)
print("   вдруге (уже Argon2id) →", valid, "| новий хеш:", updated)
