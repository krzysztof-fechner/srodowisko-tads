"""autor raportu

Revision ID: e99d8b5d4c72
Revises: 19bdce2d589c
Create Date: 2026-12-02 16:34:12.740511

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e99d8b5d4c72'
down_revision = '19bdce2d589c'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('raport', schema=None) as batch_op:
        batch_op.add_column(sa.Column('autor_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key('fk_raport_autor_id_uzytkownik', 'uzytkownik', ['autor_id'], ['id'])


def downgrade():
    with op.batch_alter_table('raport', schema=None) as batch_op:
        batch_op.drop_constraint('fk_raport_autor_id_uzytkownik', type_='foreignkey')
        batch_op.drop_column('autor_id')
