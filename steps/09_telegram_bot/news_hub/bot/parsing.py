"""Що людина хотіла сказати (крок 9): текст → дія бота. Чиста функція — без aiogram, тестується напряму.

Раніше бот розумів лише точні команди aiogram `Command("news")`: `/news/3` чи «новини 5» отримували
«Не знаю такої команди». Людина не мусить знати синтаксис: команда, кнопка меню і слово працюють однаково.

- `/news 3`, `/news/3`, `/news3`, `/news@news_hub_bot 3`, «новини 5», «news 5», «📰 Новини» → ("news", "3")
- `/search бюджет`, «пошук бюджет», «🔎 Пошук» → ("search", "бюджет")
- текст зі знаком питання в кінці → ("ask", текст)
- решта → ("unknown", текст)
"""
import re

NEWS = re.compile(r"^(?:/news(?:@\w+)?|news|новини)(?![^\W\d_])[\s/:]*(.*)$", re.IGNORECASE | re.DOTALL)
COMMAND = re.compile(r"^(/?)(\w+)(?:@\w+)?(?:\s+(.*))?$", re.DOTALL)
LEADING_SYMBOLS = re.compile(r"^[^\w/]+")

# слово чи команда → дія; True — після слова можна дописати аргумент («пошук бюджет»)
ALIASES: dict[str, tuple[str, bool]] = {
    "/start": ("start", False), "старт": ("start", False), "/menu": ("menu", False), "меню": ("menu", False),
    "/help": ("help", False), "допомога": ("help", False), "help": ("help", False),
    "/digest": ("digest", False), "дайджест": ("digest", False),
    "/world": ("world", False), "світ": ("world", False), "world": ("world", False),
    "/search": ("search", True), "пошук": ("search", True), "знайти": ("search", True),
    "/ask": ("ask", True), "запитати": ("ask", True),
    "/subscriptions": ("subs", False), "підписки": ("subs", False),
    "/subscribe": ("subscribe", True), "/unsubscribe": ("unsubscribe", True),
    "/stats": ("stats", False), "статистика": ("stats", False),
    "/admin": ("admin", False), "адмін": ("admin", False), "/scrape": ("scrape", True),
    "/cancel": ("cancel", False), "скасувати": ("cancel", False),
    "/app": ("app", False), "застосунок": ("app", False),
}
MENU_ACTIONS = frozenset(action for action, _ in ALIASES.values()) | {"news"}


def parse_input(text: str) -> tuple[str, str]:
    """Текст повідомлення → (дія, аргумент). Емодзі кнопок і регістр не важать."""
    clean = LEADING_SYMBOLS.sub("", text.strip())
    if match := NEWS.match(clean):
        rest = match.group(1).strip()
        if not rest or clean.startswith("/") or rest.isdecimal():
            return "news", rest
    if match := COMMAND.match(clean):
        key = (match.group(1) + match.group(2)).casefold()
        args = (match.group(3) or "").strip()
        if key in ALIASES:
            action, takes_args = ALIASES[key]
            if takes_args or not args or key.startswith("/"):
                return action, args if takes_args else ""
    if clean.startswith("/"):
        return "unknown", text.strip()
    if text.strip().endswith("?"):
        return "ask", text.strip()
    return "unknown", text.strip()


def news_count(args: str, default: int = 5, maximum: int = 10) -> int | None:
    """Аргумент /news → скільки новин на сторінці; None — це не число (показати підказку)."""
    if not args:
        return default
    if not (args.isascii() and args.isdecimal()):        # не isdigit(): "²".isdigit() — True, а int("²") падає
        return None
    return max(1, min(int(args), maximum))


def is_menu_input(text: str) -> bool:
    """Кнопка меню чи команда — а не відповідь на питання бота (для станів FSM)."""
    action, _ = parse_input(text)
    return action in MENU_ACTIONS or text.strip().startswith("/")
