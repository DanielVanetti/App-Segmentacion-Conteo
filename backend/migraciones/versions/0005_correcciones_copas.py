"""Correcciones de copas como operaciones (DD-07, RF-19 a RF-22)

Editar, dividir y unir reemplazan copas: la vieja queda con `reemplazada_por` y las nuevas
con `operacion_id`. Así se puede deshacer y se conserva lo que dio el modelo.

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("copa", sa.Column("operacion_id", sa.String(36)))
    op.add_column("copa", sa.Column("reemplazada_por", sa.String(36)))
    op.create_index("ix_copa_operacion", "copa", ["operacion_id"])
    op.create_index("ix_copa_reemplazada_por", "copa", ["reemplazada_por"])


def downgrade() -> None:
    op.drop_index("ix_copa_reemplazada_por", "copa")
    op.drop_index("ix_copa_operacion", "copa")
    op.drop_column("copa", "reemplazada_por")
    op.drop_column("copa", "operacion_id")
