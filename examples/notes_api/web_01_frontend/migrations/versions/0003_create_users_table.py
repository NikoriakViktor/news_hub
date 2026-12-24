"""create users table

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-18 12:00:00

Таблиця users і два перші користувачі — olena і taras з паролем Sup3r-secret!
(як у прикладах Django-книги notes_chat_app). У базу йде лише хеш.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pwdlib import PasswordHash

revision: str = '0003'
down_revision: Union[str, Sequence[str], None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    users = op.create_table(
        'users',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('username', sa.String(length=50), nullable=False),
        sa.Column('password_hash', sa.String(length=200), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('username'),
    )
    hasher = PasswordHash.recommended()
    op.bulk_insert(users, [
        {"id": 1, "username": "olena", "password_hash": hasher.hash("Sup3r-secret!")},
        {"id": 2, "username": "taras", "password_hash": hasher.hash("Sup3r-secret!")},
    ])


def downgrade() -> None:
    op.drop_table('users')
