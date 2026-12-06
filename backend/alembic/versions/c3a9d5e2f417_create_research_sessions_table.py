"""create research_sessions table

Revision ID: c3a9d5e2f417
Revises: b7c4e1f92a3d
Create Date: 2026-12-07 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'c3a9d5e2f417'
down_revision: Union[str, Sequence[str], None] = 'b7c4e1f92a3d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'research_sessions',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column(
            'data',
            sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_research_sessions_owner_id'), 'research_sessions', ['owner_id'], unique=False
    )
    op.create_index(
        op.f('ix_research_sessions_status'), 'research_sessions', ['status'], unique=False
    )
    op.create_index(
        op.f('ix_research_sessions_created_at'), 'research_sessions', ['created_at'], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_research_sessions_created_at'), table_name='research_sessions')
    op.drop_index(op.f('ix_research_sessions_status'), table_name='research_sessions')
    op.drop_index(op.f('ix_research_sessions_owner_id'), table_name='research_sessions')
    op.drop_table('research_sessions')
