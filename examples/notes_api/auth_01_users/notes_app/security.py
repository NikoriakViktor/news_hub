"""Паролі: зберігаємо не пароль, а його хеш Argon2. Перевіряємо — хешуючи введений пароль тією самою сіллю.

    hash_password("Sup3r-secret!")  →  "$argon2id$v=19$m=65536,t=3,p=4$<сіль>$<хеш>"
    verify_password("Sup3r-secret!", той_рядок)  →  True
    verify_password("sup3r-secret!", той_рядок)  →  False

Рядок хешу містить усе для перевірки: алгоритм, налаштування, сіль. Сіль — випадкова для кожного пароля,
тому однаковий пароль у двох людей дає РІЗНІ хеші.

Django — те саме вбудованим: make_password / check_password, формат "pbkdf2_sha256$<ітерації>$<сіль>$<хеш>".
Офіційний туторіал FastAPI радить pwdlib з Argon2 (PasswordHash.recommended()).
"""
from pwdlib import PasswordHash

password_hash = PasswordHash.recommended()       # Argon2id з рекомендованими налаштуваннями


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return password_hash.verify(password, hashed)
