"""Pydantic 2.14: що змінилось і що це означає для API.

Запуск:  python pydantic_214_demo.py
"""
import json
import warnings

import pydantic
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic.alias_generators import to_camel

print("Pydantic", pydantic.VERSION)


# 1. JSON і Python тепер однаково трактують зайві ключі (2.14.2) -----------------------------------
class NewsIn(BaseModel):
    """Клієнт шле camelCase (newsId), Python-ім'я (news_id) — не аліас, тож воно «зайвий» ключ."""
    model_config = ConfigDict(extra="forbid", alias_generator=to_camel, validate_by_name=False)
    news_id: int


raw = '{"news_id": 1}'
for how in ("JSON  ", "Python"):
    try:
        if how == "JSON  ":
            NewsIn.model_validate_json(raw)
        else:
            NewsIn.model_validate(json.loads(raw))
    except ValidationError as error:
        print(f"1) {how} {raw} → {[(e['type'], e['loc']) for e in error.errors()]}")


# 2. MISSING більше не експериментальний ------------------------------------------------------------
from pydantic import MISSING  # noqa: E402


class NewsPatch(BaseModel):
    title: str | None | MISSING = MISSING          # «не надіслано» ≠ «надіслано null»


for body in ({}, {"title": None}, {"title": "Новий"}):
    print(f"2) {json.dumps(body, ensure_ascii=False):<20} → model_dump() = {NewsPatch.model_validate(body).model_dump()}")

with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    from pydantic.experimental.missing_sentinel import MISSING as OLD  # noqa: F401
print("   старий імпорт →", caught[0].category.__name__ if caught else "без попередження")


# 3. multiple_of має бути додатним — помилка тепер при оголошенні моделі ----------------------------
try:
    class Price(BaseModel):
        cents: int = Field(multiple_of=0)
except Exception as error:  # noqa: BLE001
    print(f"3) Field(multiple_of=0) → {type(error).__name__} при оголошенні класу")
