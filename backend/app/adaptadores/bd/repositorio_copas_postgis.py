"""Copas en PostgreSQL/PostGIS. La geometría va en el CRS del ortomosaico con su SRID
(DD-04): la columna no fija un SRID porque cada ortomosaico puede traer el suyo."""

from geoalchemy2.shape import from_shape, to_shape
from sqlalchemy import Engine, delete, func, select, update

from app.adaptadores.bd.tablas import copa as t_copa
from app.dominio import errores
from app.dominio.modelos import CopaGuardada, OrigenCopa


def _srid(crs: str | None) -> int:
    if crs and crs.upper().startswith("EPSG:"):
        try:
            return int(crs.split(":", 1)[1])
        except ValueError:
            pass
    return 0


def _fila(c: CopaGuardada) -> dict:
    return dict(id=c.id, proyecto_id=c.proyecto_id, ejecucion_id=c.ejecucion_id,
                numero=c.numero, geom=from_shape(c.geometria, srid=_srid(c.crs)),
                crs=c.crs, clase=c.clase, confianza=c.confianza, area_m2=c.area_m2,
                origen=c.origen.value, eliminada=c.eliminada,
                operacion_id=c.operacion_id, reemplazada_por=c.reemplazada_por)


def _copa(f) -> CopaGuardada:
    return CopaGuardada(id=f.id, proyecto_id=f.proyecto_id, ejecucion_id=f.ejecucion_id,
                        numero=f.numero, geometria=to_shape(f.geom), crs=f.crs,
                        clase=f.clase, confianza=f.confianza, area_m2=f.area_m2,
                        origen=OrigenCopa(f.origen), eliminada=f.eliminada,
                        operacion_id=f.operacion_id, reemplazada_por=f.reemplazada_por)


class RepositorioCopasPostgis:
    def __init__(self, motor: Engine):
        self._motor = motor

    def guardar(self, copas: list[CopaGuardada]) -> None:
        if not copas:
            return
        with self._motor.begin() as cx:
            cx.execute(t_copa.insert(), [_fila(c) for c in copas])

    def listar(self, id_ejecucion: str) -> list[CopaGuardada]:
        with self._motor.connect() as cx:
            filas = cx.execute(select(t_copa).where(t_copa.c.ejecucion_id == id_ejecucion,
                                                    t_copa.c.reemplazada_por.is_(None))
                               .order_by(t_copa.c.numero))
            return [_copa(f) for f in filas]

    def borrar_ejecucion(self, id_ejecucion: str) -> None:
        with self._motor.begin() as cx:
            cx.execute(delete(t_copa).where(t_copa.c.ejecucion_id == id_ejecucion))

    def obtener(self, id_copa: str) -> CopaGuardada | None:
        with self._motor.connect() as cx:
            f = cx.execute(select(t_copa).where(t_copa.c.id == id_copa)).first()
            return _copa(f) if f else None

    def marcar_eliminada(self, id_copa: str, eliminada: bool) -> None:
        with self._motor.begin() as cx:
            cx.execute(update(t_copa).where(t_copa.c.id == id_copa).values(eliminada=eliminada))

    def siguiente_numero(self, id_ejecucion: str) -> int:
        with self._motor.connect() as cx:
            n = cx.execute(select(func.max(t_copa.c.numero))
                           .where(t_copa.c.ejecucion_id == id_ejecucion)).scalar()
            return (n or 0) + 1

    def aplicar_operacion(self, id_operacion: str, reemplazar: list[str],
                          nuevas: list[CopaGuardada]) -> None:
        with self._motor.begin() as cx:
            if reemplazar:
                # FOR UPDATE: dos correcciones a la vez sobre la misma copa no pasan las dos.
                filas = cx.execute(select(t_copa.c.id, t_copa.c.reemplazada_por)
                                   .where(t_copa.c.id.in_(reemplazar)).with_for_update()).all()
                if len(filas) != len(set(reemplazar)) or any(f.reemplazada_por for f in filas):
                    raise errores.Conflicto("La copa ya fue modificada. Recargue el visor.")
                cx.execute(update(t_copa).where(t_copa.c.id.in_(reemplazar))
                           .values(reemplazada_por=id_operacion))
            if nuevas:
                filas_nuevas = [_fila(c) | {"operacion_id": id_operacion} for c in nuevas]
                cx.execute(t_copa.insert(), filas_nuevas)

    def deshacer_operacion(self, id_operacion: str, id_ejecucion: str
                           ) -> tuple[list[str], list[str]]:
        with self._motor.begin() as cx:
            creadas = cx.execute(select(t_copa.c.id, t_copa.c.reemplazada_por)
                                 .where(t_copa.c.operacion_id == id_operacion,
                                        t_copa.c.ejecucion_id == id_ejecucion)
                                 .with_for_update()).all()
            if any(f.reemplazada_por for f in creadas):
                raise errores.Conflicto(
                    "Después de esta corrección se hizo otra sobre las mismas copas: "
                    "deshaga primero la más reciente.")
            cx.execute(delete(t_copa).where(t_copa.c.operacion_id == id_operacion,
                                           t_copa.c.ejecucion_id == id_ejecucion))
            restauradas = cx.execute(update(t_copa)
                                     .where(t_copa.c.reemplazada_por == id_operacion,
                                            t_copa.c.ejecucion_id == id_ejecucion)
                                     .values(reemplazada_por=None)
                                     .returning(t_copa.c.id)).scalars().all()
            return [f.id for f in creadas], list(restauradas)
