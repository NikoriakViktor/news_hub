"""news.event_id — одна подія з різних джерел (крок 9)

Звірено з моделями: `alembic upgrade head` + `alembic check`. Наявні новини лишаються з NULL:
кожна — сама собі подія; нові новини розбирає events.py після збору.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-10 12:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0007'
down_revision: Union[str, Sequence[str], None] = '0006'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('news', schema=None) as batch_op:
        batch_op.add_column(sa.Column('event_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_news_event_id'), ['event_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('news', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_news_event_id'))
        batch_op.drop_column('event_id')
