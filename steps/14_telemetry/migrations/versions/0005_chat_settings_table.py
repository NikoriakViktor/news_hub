"""chat_settings — ранковий дайджест чатів Telegram (крок 9)

Звірено з моделями: `alembic upgrade head` + `alembic check` → «No new upgrade operations detected». chat_id — BigInteger і первинний ключ
(один рядок на чат), server_default=sa.func.now(), як у 0001–0004.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-10 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0005'
down_revision: Union[str, Sequence[str], None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('chat_settings',
    sa.Column('chat_id', sa.BigInteger(), autoincrement=False, nullable=False),
    sa.Column('digest_enabled', sa.Boolean(), nullable=False),
    sa.Column('digest_hour', sa.SmallInteger(), nullable=False),
    sa.Column('last_digest_on', sa.Date(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.PrimaryKeyConstraint('chat_id')
    )
    with op.batch_alter_table('chat_settings', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_chat_settings_digest_enabled'), ['digest_enabled'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('chat_settings', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_chat_settings_digest_enabled'))

    op.drop_table('chat_settings')
