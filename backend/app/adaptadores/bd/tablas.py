"""
Tablas de PostgreSQL/PostGIS (modelo de datos del informe, Tabla 27).

Por ahora: proyecto, ortomosaico, modelo, ejecucion y copa. Las siguientes (correccion)
se agregan con nuevas migraciones de Alembic en `migraciones/versions/`.

Geometrías: la huella del ortomosaico se guarda en el sistema de referencia del archivo
(DD-04), con su SRID. La columna no fija un SRID porque cada ortomosaico puede traer el
suyo. La envolvente en CRTM05 se guarda aparte porque es la que usa el visor.
"""

from geoalchemy2 import Geometry
from sqlalchemy import (BigInteger, Boolean, Column, Date, DateTime, Double, ForeignKey, Integer,
                        Index, MetaData, String, Table, Text, func, text)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()

proyecto = Table(
    "proyecto", metadata,
    Column("id", String(36), primary_key=True),
    Column("nombre", Text, nullable=False),
    Column("descripcion", Text, nullable=False, server_default=""),
    Column("sitio", Text, nullable=False, server_default=""),
    Column("fecha_vuelo", Date, nullable=True),
    Column("creado_en", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("actualizado_en", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

ortomosaico = Table(
    "ortomosaico", metadata,
    Column("id", String(36), primary_key=True),
    Column("proyecto_id", String(36), ForeignKey("proyecto.id", ondelete="CASCADE"),
           nullable=False, unique=True),
    Column("nombre_archivo", Text, nullable=False),
    Column("ruta", Text, nullable=False),
    Column("tamano_bytes", BigInteger, nullable=False),
    Column("formato", String(16), nullable=False),
    Column("crs", Text, nullable=True),
    Column("epsg", Integer, nullable=True),
    Column("proyectado", Boolean, nullable=False),
    Column("gsd_m", Double, nullable=True),
    Column("ancho", Integer, nullable=False),
    Column("alto", Integer, nullable=False),
    Column("bandas", Integer, nullable=False),
    Column("tipo_dato", String(16), nullable=False),
    Column("huella", Geometry(geometry_type="POLYGON", srid=-1, spatial_index=False),
           nullable=True),
    Column("ext_crtm05_min_x", Double), Column("ext_crtm05_min_y", Double),
    Column("ext_crtm05_max_x", Double), Column("ext_crtm05_max_y", Double),
    Column("validacion", JSONB, nullable=False),
    Column("subido_en", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# Modelos entrenados que se pueden elegir al lanzar una detección (migración 0003).
# Los archivos pesados quedan en disco (`ruta`); aquí solo los datos. Retirar = borrado
# lógico (`retirado_en`), así el historial de ejecuciones conserva el nombre del modelo.
modelo = Table(
    "modelo", metadata,
    Column("id", String(36), primary_key=True),
    Column("nombre", Text, nullable=False),
    Column("descripcion", Text, nullable=False, server_default=""),
    Column("motor", String(16), nullable=False),
    Column("ruta", Text, nullable=False),
    Column("clases", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("tam_entrada_px", Integer),
    Column("gsd_m", Double),
    Column("archivo_origen", Text, nullable=False, server_default=""),
    Column("tamano_bytes", BigInteger, nullable=False, server_default="0"),
    Column("predeterminado", Boolean, nullable=False, server_default="false"),
    Column("creado_en", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("retirado_en", DateTime(timezone=True)),
    # Un solo predeterminado, garantizado por la base.
    Index("ux_modelo_predeterminado", "predeterminado", unique=True,
          postgresql_where=text("predeterminado")),
)

# Cola de procesamiento (DD-02): el procesador toma filas 'en_cola' con
# SELECT ... FOR UPDATE SKIP LOCKED. `latido` se renueva en cada mosaico; si deja de
# moverse, el procesador se cayó y la ejecución se marca como fallida.
ESTADOS_ACTIVOS = "estado IN ('en_cola', 'ejecutando')"

ejecucion = Table(
    "ejecucion", metadata,
    Column("id", String(36), primary_key=True),
    Column("proyecto_id", String(36), ForeignKey("proyecto.id", ondelete="CASCADE"),
           nullable=False),
    # Sin llave foránea: al reemplazar el ortomosaico cambia su id y el historial se conserva.
    Column("ortomosaico_id", String(36), nullable=False),
    Column("estado", String(16), nullable=False),
    Column("parametros", JSONB, nullable=False),
    Column("progreso", Double, nullable=False, server_default="0"),
    Column("etapa", Text, nullable=False, server_default=""),
    Column("mosaico_actual", Integer, nullable=False, server_default="0"),
    Column("mosaicos_totales", Integer, nullable=False, server_default="0"),
    Column("cancelacion_solicitada", Boolean, nullable=False, server_default="false"),
    Column("creado_en", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("iniciado_en", DateTime(timezone=True)),
    Column("finalizado_en", DateTime(timezone=True)),
    Column("latido", DateTime(timezone=True)),
    Column("copas_detectadas", Integer),
    Column("copas_guardadas", Integer),
    Column("area_total_m2", Double),
    Column("bitacora", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    # Modelo con que se detectó (NULL en las ejecuciones anteriores a la migración 0003).
    Column("modelo_id", String(36), ForeignKey("modelo.id", ondelete="SET NULL")),
    Index("ix_ejecucion_cola", "estado", "creado_en"),
    # Una sola ejecución activa por proyecto, garantizado por la base.
    Index("ux_ejecucion_activa", "proyecto_id", unique=True,
          postgresql_where=text(ESTADOS_ACTIVOS)),
)

# Copas de cada ejecución (migración 0004), en el CRS del ortomosaico con su SRID (DD-04).
# `numero` es el id de la copa en el GeoJSON y en la máscara de esa ejecución.
copa = Table(
    "copa", metadata,
    Column("id", String(36), primary_key=True),
    Column("proyecto_id", String(36), ForeignKey("proyecto.id", ondelete="CASCADE"),
           nullable=False),
    Column("ejecucion_id", String(36), ForeignKey("ejecucion.id", ondelete="CASCADE"),
           nullable=False),
    Column("numero", Integer, nullable=False),
    Column("geom", Geometry(geometry_type="GEOMETRY", srid=-1, spatial_index=False),
           nullable=False),
    Column("crs", Text),
    Column("clase", Text, nullable=False, server_default=""),
    Column("confianza", Double),
    Column("area_m2", Double),
    Column("origen", String(16), nullable=False, server_default="automatico"),
    Column("eliminada", Boolean, nullable=False, server_default="false"),
    Column("creado_en", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("operacion_id", String(36)),      # la corrección que la creó (0005)
    Column("reemplazada_por", String(36)),   # la corrección que la sustituyó (0005)
    Index("ix_copa_ejecucion", "ejecucion_id", "numero"),
    Index("ix_copa_operacion", "operacion_id"),
    Index("ix_copa_reemplazada_por", "reemplazada_por"),
)
