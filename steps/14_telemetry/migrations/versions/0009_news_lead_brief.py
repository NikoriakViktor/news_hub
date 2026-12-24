"""news.lead і news.brief — короткий опис новини в стрічці (крок 9)

lead — опис зі стрічки сайту чи сторінки статті (без моделі), brief — одне речення від моделі.
Заповнити наявні новини тут нема з чого: опис зі стрічки раніше не зберігався, а модель у міграції не
викликаємо. Тож обидва стовпці — NULL, і їх поступово дозаповнює збирач (collector.py): лід — коли стрічка
знову показує ту саму новину чи зі сторінки статті rbc.ua, опис — кілька новин за кожен збір.

Звірено з моделями: `alembic upgrade head` + `alembic check`.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-10 19:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0009'
down_revision: Union[str, Sequence[str], None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('news', schema=None) as batch_op:
        batch_op.add_column(sa.Column('lead', sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column('brief', sa.String(length=200), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('news', schema=None) as batch_op:
        batch_op.drop_column('brief')
        batch_op.drop_column('lead')
