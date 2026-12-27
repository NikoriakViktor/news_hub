---
title: "Безпека API на FastAPI: як захистити застосунок"
description: "Як захистити API на FastAPI: зберігання паролів, вхід і JWT, права доступу, SSRF, перевірка webhook, секрети, заголовки безпеки та OWASP API Top 10."
---

# Безпека API на FastAPI: як захистити застосунок

**Коротко.** Захист API складається з кількох шарів: паролі зберігай лише як хеш, кожен запит перевіряй за токеном чи сесією, права перевіряй для кожного запису, не ходи за адресою від користувача без перевірки, а секрети тримай поза кодом. Список OWASP API Top 10 допоможе нічого не забути.

> **Що ти винесеш з цієї частини.** Ти пройдеш шлях одного запиту крізь усі «двері» API: як сервер зберігає пароль, як дізнається, хто прийшов, що цій людині можна, куди сервер ходить сам, як відрізнити справжній запит іншої системи від підробленого — і що налаштувати навколо коду, щоб усе це не зламалося на сервері. Більшість розділів починається з простого Python (стандартна бібліотека: `hashlib`, `hmac`, `base64`, `ipaddress`, `secrets`), потім показує, що болить, і лише тоді — як це робить FastAPI чи бібліотека. Приклади — у [`examples/security/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/security).

## Історія: Дмитро готує реліз { #story }

Дмитро пише бекенд News Hub. Усе працює, тести зелені. Перед публікацією він питає себе: «А що станеться, коли цей сервер побачить зловмисник?»

??? question "Подумай: з чого почати, якщо «безпека» — це все одночасно?"
    З шляху одного запиту. Запит приходить → сервер з'ясовує, **хто** це (автентифікація; але спершу треба правильно зберігати паролі) → вирішує, **що йому можна** (авторизація) → щось робить, інколи сам ходить в інші системи (SSRF) або приймає запити від них (webhook) → відповідає. Навколо — секрети, заголовки й проксі. Розділи цієї частини йдуть саме в такому порядку, а останній збирає все в карту ризиків OWASP.

## Розділи { #chapters }

| # | Розділ | Що всередині | Код |
|---|---|---|---|
| 1 | [Хешування паролів у Python: Argon2, bcrypt і сіль](passwords.md) | чому не sha256, bcrypt і Argon2id, 72 байти, `pwdlib`, порівняння за сталий час | `passwords_demo.py`, `pwdlib_demo.py`; `steps/08/news_hub/security.py` |
| 2 | [Автентифікація: сесії і JWT](authentication.md) | токен на простому Python; кроки підручника FastAPI: `OAuth2PasswordBearer` → поточний користувач → вхід формою → JWT; refresh, відкликання, cookie, CSRF | `token_plain_demo.py`, `auth_steps_demo.py`, `auth_demo.py` |
| 3 | [Авторизація: ролі, scopes, об'єкти](authorization.md) | функція, об'єкт, поля (BFLA, BOLA, BOPLA); scopes; два входи — одні правила | `authz_plain.py`, `authz_demo.py` |
| 4 | [SSRF: що це за атака і як захистити API на Python](ssrf_and_outbound.md) | які адреси внутрішні, чому denylist рядків не працює, DNS rebinding, сліпий SSRF | `ssrf_plain.py`, `ssrf_demo.py`; `steps/08/news_hub/safe_fetch.py` |
| 5 | [Що таке webhook і як перевірити підпис HMAC](webhooks_and_signatures.md) | HMAC сирих байтів, час у підписі, повтори, ротація ключа, Telegram | `webhooks_plain.py`, `webhooks_demo.py`; `steps/08/news_hub/webhooks.py` |
| 6 | [Секрети і security headers](secrets_and_headers.md) | слабкий секрет JWT, `kid`, заголовки безпеки, `TrustedHost`, `X-Forwarded-For`, журнали, ліміт входу | `headers_plain_demo.py`, `headers_demo.py` |
| 7 | [OWASP API Top 10](owasp_api_top10.md) | усі розділи — в одну карту ризиків: що закрито в News Hub, що ні | `owasp_demo.py` |

Розділи 1–3 йдуть за розділом [Security](https://fastapi.tiangolo.com/tutorial/security/) офіційного підручника FastAPI (токен у заголовку → поточний користувач → вхід → JWT і хеш пароля → scopes) і доповнюють його тим, чого там немає: refresh, відкликання, cookie і CSRF, перевірка об'єктів і полів. Розділи 4–6 — теми, яких у підручнику немає зовсім, але без яких API на сервері не вистоїть.

```bash
cd examples/security
pip install -r requirements.txt
python token_plain_demo.py      # почни звідси: токен входу на простому Python
```

## На практиці — Zero to Hero { #practice }

- [Крок 8. Безпека: JWT, SSRF, webhook](../tutorials/08_security/index.md) — `steps/08_security`: усе з цієї частини на справжньому застосунку News Hub, з тестами атак.
- Маршрут нотаток — [розділи 15–16](../notes_tutorial/15_auth.md): паролі, JWT, власник нотатки і ліміт спроб входу.

Окреме коротке питання: [JWT чи REST API: у чому різниця](jwt_vs_rest_api.md).

Далі: [Хешування паролів у Python: Argon2, bcrypt і сіль](passwords.md) — перші двері на шляху запиту.
