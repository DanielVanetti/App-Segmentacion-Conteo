"""Copas de cada ejecución, en el CRS del ortomosaico (DD-04)

Revision ID: 0004
Revises: 0003
"""
import geoalchemy2
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "copa",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("proyecto_id", sa.String(36),
                  sa.ForeignKey("proyecto.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ejecucion_id", sa.String(36),
                  sa.ForeignKey("ejecucion.id", ondelete="CASCADE"), nullable=False),
        sa.Column("numero", sa.Integer, nullable=False),
        sa.Column("geom", geoalchemy2.Geometry(geometry_type="GEOMETRY", srid=-1,
                                               spatial_index=False), nullable=False),
        sa.Column("crs", sa.Text),
        sa.Column("clase", sa.Text, nullable=False, server_default=""),
        sa.Column("confianza", sa.Double),
        sa.Column("area_m2", sa.Double),
        sa.Column("origen", sa.String(16), nullable=False, server_default="automatico"),
        sa.Column("eliminada", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    )
    op.create_index("ix_copa_ejecucion", "copa", ["ejecucion_id", "numero"])


def downgrade() -> None:
    op.drop_table("copa")
