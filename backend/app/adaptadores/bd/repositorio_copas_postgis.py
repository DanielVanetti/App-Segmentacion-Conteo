"""Copas en PostgreSQL/PostGIS. La geometría va en el CRS del ortomosaico con su SRID
(DD-04): la columna no fija un SRID porque cada ortomosaico puede traer el suyo."""

from geoalchemy2.shape import from_shape, to_shape
from sqlalchemy import Engine, delete, select

from app.adaptadores.bd.tablas import copa as t_copa
from app.dominio.modelos import CopaGuardada, OrigenCopa


def _srid(crs: str | None) -> int:
    if crs and crs.upper().startswith("EPSG:"):
        try:
            return int(crs.split(":", 1)[1])
        except ValueError:
            pass
    return 0


class RepositorioCopasPostgis:
    def __init__(self, motor: Engine):
        self._motor = motor

    def guardar(self, copas: list[CopaGuardada]) -> None:
        if not copas:
            return
        filas = [dict(id=c.id, proyecto_id=c.proyecto_id, ejecucion_id=c.ejecucion_id,
                      numero=c.numero, geom=from_shape(c.geometria, srid=_srid(c.crs)),
                      crs=c.crs, clase=c.clase, confianza=c.confianza, area_m2=c.area_m2,
                      origen=c.origen.value, eliminada=c.eliminada) for c in copas]
        with self._motor.begin() as cx:
            cx.execute(t_copa.insert(), filas)

    def listar(self, id_ejecucion: str) -> list[CopaGuardada]:
        with self._motor.connect() as cx:
            filas = cx.execute(select(t_copa).where(t_copa.c.ejecucion_id == id_ejecucion)
                               .order_by(t_copa.c.numero))
            return [CopaGuardada(id=f.id, proyecto_id=f.proyecto_id, ejecucion_id=f.ejecucion_id,
                                 numero=f.numero, geometria=to_shape(f.geom), crs=f.crs,
                                 clase=f.clase, confianza=f.confianza, area_m2=f.area_m2,
                                 origen=OrigenCopa(f.origen), eliminada=f.eliminada)
                    for f in filas]

    def borrar_ejecucion(self, id_ejecucion: str) -> None:
        with self._motor.begin() as cx:
            cx.execute(delete(t_copa).where(t_copa.c.ejecucion_id == id_ejecucion))
