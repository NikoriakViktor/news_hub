"""Підміна залежності без unittest.mock. Сторінка «Підміни», розділ «Спершу — простий Python».

python demos/plain_doubles.py       # SMTP-сервера на 127.0.0.1:2525 немає — так і задумано
"""
import smtplib
import time
from email.message import EmailMessage


# 1. Функція сама ходить у мережу
def send_digest_smtp(subscribers: list[str], titles: list[str]) -> dict[str, list[str]]:
    report: dict[str, list[str]] = {"sent": [], "failed": []}
    for email in subscribers:
        message = EmailMessage()
        message["To"], message["Subject"] = email, f"Дайджест новин: {len(titles)}"
        message.set_content("\n".join(f"• {t}" for t in titles))
        try:
            with smtplib.SMTP("127.0.0.1", 2525, timeout=5) as smtp:
                smtp.send_message(message)
        except ConnectionError:
            report["failed"].append(email)
        else:
            report["sent"].append(email)
    return report


# 2. Відправник приходить параметром
def send_digest(subscribers: list[str], titles: list[str], mailer) -> dict[str, list[str]]:  # type: ignore[no-untyped-def]
    report: dict[str, list[str]] = {"sent": [], "failed": []}
    body = "\n".join(f"• {t}" for t in titles)
    for email in subscribers:
        try:
            mailer.send(email, subject=f"Дайджест новин: {len(titles)}", body=body)
        except ConnectionError:
            report["failed"].append(email)
        else:
            report["sent"].append(email)
    return report


class InMemoryMailer:
    """Саморобна підміна: листи — у списку, адреси з down «не відповідають»."""

    def __init__(self, down: set[str] | None = None) -> None:
        self.outbox: list[tuple[str, str, str]] = []
        self.down = down or set()

    def send(self, to: str, subject: str, body: str) -> str:
        if to in self.down:
            raise ConnectionError(f"{to}: сервер не відповідає")
        self.outbox.append((to, subject, body))
        return f"id-{len(self.outbox)}"


class CallRecorder:
    """Саморобний «мок»: нічого не робить, лише записує, як його викликали."""

    def __init__(self) -> None:
        self.calls: list[tuple[tuple, dict]] = []  # type: ignore[type-arg]

    def send(self, *args, **kwargs) -> str:  # type: ignore[no-untyped-def]
        self.calls.append((args, kwargs))
        return "id-1"


READERS = ["olena@example.com", "taras@example.com"]

print("1. справжня пошта")
start = time.perf_counter()
print("  ", send_digest_smtp(READERS, ["Новина"]))
print(f"   час: {time.perf_counter() - start:.3f} с; що було в листі — невідомо")

print("2. саморобний фейк")
fake = InMemoryMailer(down={"taras@example.com"})
print("  ", send_digest(READERS, ["Перша", "Друга"], fake))
print("   outbox:", fake.outbox)

print("3. саморобний записувач викликів")
recorder = CallRecorder()
send_digest(["olena@example.com"], ["Новина"], recorder)
print("   calls:", recorder.calls)
