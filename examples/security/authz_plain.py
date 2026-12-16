"""Авторизація без фреймворку: словник нотаток і функції доступу на чистому Python.

python authz_plain.py — жодних залежностей, лише стандартна бібліотека.
"""
NOTES = {
    1: {"owner": "olena", "title": "Пароль від Wi-Fi"},
    2: {"owner": "olena", "title": "Подарунок Тарасу"},
    3: {"owner": "taras", "title": "Список Тараса"},
}


def get_note_naive(user: str, note_id: int) -> tuple[int, object]:
    """Перевіряє лише, що запис є. Хто питає — не важливо."""
    note = NOTES.get(note_id)
    if note is None:
        return 404, "нотатки немає"
    return 200, note["title"]


def get_note_checked(user: str, note_id: int) -> tuple[int, object]:
    """Та сама функція з правилом «лише свою»."""
    note = NOTES.get(note_id)
    if note is None or note["owner"] != user:
        return 404, "нотатки немає"                    # чужа = її немає
    return 200, note["title"]


def rename_note(user: str, note_id: int, title: str) -> tuple[int, object]:
    """Друга функція. Правило власника треба написати ще раз — і його забули."""
    note = NOTES.get(note_id)
    if note is None:
        return 404, "нотатки немає"
    note["title"] = title
    return 200, note["title"]


print("--- 1. без перевірки власника")
for user, note_id in (("olena", 2), ("taras", 2), ("taras", 999)):
    print(f"   {user:6} get_note_naive({note_id:3})   -> {get_note_naive(user, note_id)}")

print("--- 2. з перевіркою власника")
for user, note_id in (("olena", 2), ("taras", 2), ("taras", 999)):
    print(f"   {user:6} get_note_checked({note_id:3}) -> {get_note_checked(user, note_id)}")

print("--- 3. друга функція, правило забули")
print(f"   taras  rename_note(2, 'Зламано') -> {rename_note('taras', 2, 'Зламано')}")
print(f"   olena  get_note_checked(2)       -> {get_note_checked('olena', 2)}")
