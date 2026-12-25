"""news.search_text і news.original_title — пошук без регістру кирилиці, світові стрічки (крок 9)

search_text — заголовок, оригінал, підсумок і ключові слова, знижені в Python (`str.casefold`): SQLite у
lower()/LIKE знижує лише латиницю. Наявні новини заповнюємо тут же — тим самим `search_text_of`, що й
застосунок, частинами по 500 рядків.

Звірено з моделями: `alembic upgrade head` + `alembic check`.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-10 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from news_hub.search import search_text_of


# revision identifiers, used by Alembic.
revision: str = '0008'
down_revision: Union[str, Sequence[str], None] = '0007'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BATCH = 500


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('news', schema=None) as batch_op:
        batch_op.add_column(sa.Column('original_title', sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column('search_text', sa.Text(), server_default='', nullable=False))
    # backfill: таблиця описана тут, а не імпортом tables.py — міграція не залежить від майбутніх змін моделі
    news = sa.table('news', sa.column('id', sa.Integer), sa.column('title', sa.String),
                    sa.column('original_title', sa.String), sa.column('summary', sa.String),
                    sa.column('keywords', sa.JSON), sa.column('search_text', sa.Text))
    bind = op.get_bind()
    last = 0
    while True:
        rows = bind.execute(sa.select(news.c.id, news.c.title, news.c.original_title, news.c.summary,
                                      news.c.keywords).where(news.c.id > last).order_by(news.c.id)
                            .limit(BATCH)).all()
        if not rows:
            break
        for row in rows:
            bind.execute(news.update().where(news.c.id == row.id).values(
                search_text=search_text_of(row.title, row.original_title, row.summary, row.keywords)))
        last = rows[-1].id


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('news', schema=None) as batch_op:
        batch_op.drop_column('search_text')
        batch_op.drop_column('original_title')
