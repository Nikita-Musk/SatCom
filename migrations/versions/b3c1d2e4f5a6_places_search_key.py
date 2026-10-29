"""places: search key (names without case, diacritics, apostrophes and spaces)

Revision ID: b3c1d2e4f5a6
Revises: 74a472ed3c75
Create Date: 2026-10-29 16:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.domain.catalog import normalize_name


# revision identifiers, used by Alembic.
revision: str = 'b3c1d2e4f5a6'
down_revision: Union[str, Sequence[str], None] = '74a472ed3c75'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema: add the key and fill it for the places already imported."""
    op.add_column('places', sa.Column('search_key', sa.String(length=420), nullable=False, server_default=''))
    connection = op.get_bind()
    places = sa.table('places', sa.column('id', sa.Integer), sa.column('name', sa.String), sa.column('name_en', sa.String), sa.column('search_key', sa.String))
    rows = connection.execute(sa.select(places.c.id, places.c.name, places.c.name_en)).all()
    if rows:
        connection.execute(
            places.update().where(places.c.id == sa.bindparam('row_id')).values(search_key=sa.bindparam('key')),
            [{'row_id': r.id, 'key': f"{normalize_name(r.name_en)} {normalize_name(r.name)}"} for r in rows],
        )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('places', 'search_key')
