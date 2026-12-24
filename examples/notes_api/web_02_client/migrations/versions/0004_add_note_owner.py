"""add note owner

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-18 13:00:00

Колонка notes.owner_id → users.id. Нотатки, які вже є, отримують власника 1 (olena) — server_default.
Плюс одна нотатка taras, щоб було видно: чужого не бачиш.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0004'
down_revision: Union[str, Sequence[str], None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('notes', schema=None) as batch_op:
        batch_op.add_column(sa.Column('owner_id', sa.Integer(), server_default='1', nullable=False))
        batch_op.create_foreign_key('fk_notes_owner_id_users', 'users', ['owner_id'], ['id'])
    notes = sa.table('notes', sa.column('title', sa.String), sa.column('done', sa.Boolean),
                     sa.column('content', sa.Text), sa.column('owner_id', sa.Integer))
    op.bulk_insert(notes, [{"title": "Купити корм коту", "done": False, "content": "", "owner_id": 2}])


def downgrade() -> None:
    op.execute("DELETE FROM notes WHERE owner_id <> 1")
    with op.batch_alter_table('notes', schema=None) as batch_op:
        batch_op.drop_constraint('fk_notes_owner_id_users', type_='foreignkey')
        batch_op.drop_column('owner_id')
