"""Крок 7, «спершу простий Python»: аналіз новини правилами і функція `ask`, що повертає рядок навіть при збої.

    python examples/llm_api/plain_python_demo.py

Без FastAPI, без SDK, без мережі. Показує дві болі, які крок 7 прибирає:
1) правила за основами слів не бачать, хто що робить;
2) збій, повернутий рядком, виглядає як відповідь і потрапляє в «базу».
"""
import json

POSITIVE = ("перемог", "реформ", "зріс")
NEGATIVE = ("дрон", "загин", "атак", "борг", "втрат")


def rule_sentiment(title: str) -> int:
    """+1 за кожну «позитивну» основу, −1 за кожну «негативну» — як у прототипі."""
    words = title.lower().split()
    score = 0
    for word in words:
        score += any(word.startswith(stem) for stem in POSITIVE)
        score -= any(stem in word for stem in NEGATIVE)
    return score


def ask(title: str, provider_up: bool) -> str:
    """Стара функція: відповідь моделі — рядок; збій — ТЕЖ рядок."""
    if not provider_up:
        return "AI сервіс тимчасово недоступний, спробуйте пізніше"
    return json.dumps({"sentiment": "позитивна"}, ensure_ascii=False)


def main() -> None:
    print("--- правила за основами слів ---")
    for title in ("Україна випробувала ШІ-турель для перехоплення російських дронів, - Федоров",
                  "Реформа ЗСУ",
                  "Ворог втратив 30 танків під Покровськом"):
        print(f"{rule_sentiment(title):+d}  {title}")

    print("\n--- ask(): збій виглядає як відповідь ---")
    database: dict[int, str] = {}
    for news_id, up in ((1, True), (2, False)):
        answer = ask("заголовок", provider_up=up)
        database[news_id] = answer                    # ніщо не заважає зберегти
        print(f"новина {news_id}: збережено {answer!r}")
    print("у «базі»:", database)


if __name__ == "__main__":
    main()
