"""analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)

Одна стрічка на день (за Києвом): скільки новин, теми, тон за темою й групою сайтів, ключові слова, години —
JSON `analytics.DayStats`. Пише збирач раз на день за вчора (і за пропущені дні тижня, якщо новини ще є).
Навіщо: лінії трендів за 7–14 днів не мають зникати, коли старі новини почистять. Заповнити минулі дні в
міграції нема з чого — їх дописує збирач, поки новини ще в базі.

Звірено з моделями: `alembic upgrade head` + `alembic check`.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-10 23:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0010'
down_revision: Union[str, Sequence[str], None] = '0009'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('analytics_days',
                    sa.Column('day', sa.Date(), nullable=False),
                    sa.Column('stats', sa.JSON(), nullable=False),
                    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(),
                              nullable=False),
                    sa.PrimaryKeyConstraint('day'))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('analytics_days')
