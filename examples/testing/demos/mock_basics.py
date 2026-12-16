"""Що вміє unittest.mock.Mock: запис викликів, return_value, side_effect, autospec. Сторінка «Підміни».

python demos/mock_basics.py
"""
import sys
from unittest import mock

sys.path.insert(0, ".")
from newsapp.digest import send_digest  # noqa: E402
from newsapp.mail import SmtpMailer  # noqa: E402

print("1. Mock приймає будь-який виклик і запам'ятовує його")
mailer = mock.Mock()
print("  ", send_digest(["olena@example.com", "taras@example.com"], ["Новина"], mailer))
print("   call_count:", mailer.send.call_count)
print("   call_args: ", mailer.send.call_args)
print("   return_value:", mailer.send.return_value)

print("2. side_effect = виняток")
mailer.send.side_effect = ConnectionError("таймаут")
print("  ", send_digest(["olena@example.com"], ["Новина"], mailer))

print("3. одруківки звичайний Mock не помічає")
plain = mock.Mock()
plain.send("olena@example.com", subjekt="Дайджест")
plain.sned("olena@example.com")
print("   send.called:", plain.send.called, "| sned.called:", plain.sned.called)

print("4. autospec звіряє виклик з підписом SmtpMailer.send")
strict = mock.create_autospec(SmtpMailer, instance=True)
for call in (lambda: strict.send("olena@example.com", subjekt="Дайджест"), lambda: strict.sned("olena@example.com")):
    try:
        call()
    except (TypeError, AttributeError) as error:
        print(f"   {type(error).__name__}: {error}")

print("5. одруківка в assert-методі")
try:
    plain.send.assert_called_onse()
except AttributeError as error:
    print(f"   AttributeError: {error}")
