"""Ендпоінт як звичайна функція: що перевіряє прямий виклик і чого він не бачить.
Сторінка «Тестування FastAPI», розділ «Спершу — простий Python».

python demos/plain_call_endpoint.py
"""
import sys

from sqlalchemy.orm import Session

sys.path.insert(0, ".")
from newsapp.api import ArticleIn, create_article, get_article, health, search_articles  # noqa: E402
from newsapp.storage import Base, make_engine  # noqa: E402

engine = make_engine("sqlite://")
Base.metadata.create_all(engine)

with Session(engine) as db:
    print("1. health()                       →", health())
    article = create_article(ArticleIn(title="Уряд ухвалив бюджет", source="rbc.ua"), db)
    print("2. create_article(...)            →", type(article).__name__, article.slug)
    print("3. search_articles(db, q='')      →", [a.slug for a in search_articles(db, q="")])
    try:
        get_article("немає-такої", db)
    except Exception as error:
        print("4. get_article('немає-такої', db) →", type(error).__name__, error)
    try:
        create_article({"title": "Коро", "source": "rbc.ua"}, db)  # type: ignore[arg-type]
    except Exception as error:
        print("5. create_article(dict, db)       →", type(error).__name__, error)
