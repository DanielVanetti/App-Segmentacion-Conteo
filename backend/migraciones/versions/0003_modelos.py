"""Catálogo de modelos (YOLO y detectree2) y el modelo de cada ejecución

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "modelo",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("nombre", sa.Text, nullable=False),
        sa.Column("descripcion", sa.Text, nullable=False, server_default=""),
        sa.Column("motor", sa.String(16), nullable=False),
        sa.Column("ruta", sa.Text, nullable=False),
        sa.Column("clases", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("tam_entrada_px", sa.Integer),
        sa.Column("gsd_m", sa.Double),
        sa.Column("archivo_origen", sa.Text, nullable=False, server_default=""),
        sa.Column("tamano_bytes", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("predeterminado", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("retirado_en", sa.DateTime(timezone=True)),
    )
    op.create_index("ux_modelo_predeterminado", "modelo", ["predeterminado"], unique=True,
                    postgresql_where=sa.text("predeterminado"))
    op.add_column("ejecucion", sa.Column("modelo_id", sa.String(36),
                                         sa.ForeignKey("modelo.id", ondelete="SET NULL")))


def downgrade() -> None:
    op.drop_column("ejecucion", "modelo_id")
    op.drop_table("modelo")
