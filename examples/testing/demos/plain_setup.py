"""Підготовка й прибирання без pytest. Сторінка «Фікстури», розділ «Спершу — простий Python».

python demos/plain_setup.py
"""
import os
import shutil
import tempfile
from pathlib import Path


class FakeMailer:
    def __init__(self) -> None:
        self.outbox: list[str] = []

    def send(self, to: str) -> None:
        self.outbox.append(to)


SHARED = FakeMailer()                     # «підготуємо раз для всіх» — глобальна змінна модуля


def check_olena() -> None:
    SHARED.send("olena@example.com")
    assert SHARED.outbox == ["olena@example.com"], SHARED.outbox


def check_taras() -> None:
    SHARED.send("taras@example.com")
    assert SHARED.outbox == ["taras@example.com"], SHARED.outbox


def check_smtp_host() -> None:
    os.environ["SMTP_HOST"] = "mail.test"          # змінили середовище… і забули повернути
    assert os.environ["SMTP_HOST"] == "mail.test"


def check_default_host() -> None:
    assert os.getenv("SMTP_HOST", "127.0.0.1") == "127.0.0.1", os.getenv("SMTP_HOST")


def check_file_with_cleanup() -> None:
    folder = Path(tempfile.mkdtemp())              # підготовка
    try:
        (folder / "digest.txt").write_text("Перша\n", encoding="utf-8")
        assert (folder / "digest.txt").read_text(encoding="utf-8") == "Перша\n"
    finally:
        shutil.rmtree(folder)                      # прибирання — у кожній перевірці своє try/finally
    print(f"    папка після прибирання існує: {folder.exists()}")


def run(*checks) -> None:  # type: ignore[no-untyped-def]
    for check in checks:
        try:
            check()
            print(f"  {check.__name__}: ok")
        except AssertionError as error:
            print(f"  {check.__name__}: ВПАЛА, бачимо {error}")


os.environ.pop("SMTP_HOST", None)
print("1. порядок: olena, taras")
run(check_olena, check_taras)
print("2. лише taras (новий старт — новий SHARED)")
SHARED = FakeMailer()
run(check_taras)
print("3. порядок: default_host, smtp_host, default_host")
run(check_default_host, check_smtp_host, check_default_host)
print("4. файл з try/finally")
run(check_file_with_cleanup)
