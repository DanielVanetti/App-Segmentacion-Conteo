"""Modelos en PostgreSQL (tabla `modelo`, migración 0003)."""

from datetime import datetime

from sqlalchemy import Engine, func, select, update

from app.adaptadores.bd.repositorio_proyectos_postgis import _iso
from app.adaptadores.bd.tablas import modelo as t
from app.dominio.modelos import Modelo, MotorModelo


class RepositorioModelosPostgis:
    def __init__(self, motor: Engine):
        self._motor = motor

    @staticmethod
    def _a_modelo(f) -> Modelo:
        return Modelo(id=f.id, nombre=f.nombre, motor=MotorModelo(f.motor), ruta=f.ruta,
                      descripcion=f.descripcion,
                      clases={int(k): v for k, v in (f.clases or {}).items()},
                      tam_entrada_px=f.tam_entrada_px, gsd_m=f.gsd_m,
                      archivo_origen=f.archivo_origen, tamano_bytes=f.tamano_bytes,
                      predeterminado=f.predeterminado, creado_en=_iso(f.creado_en),
                      retirado_en=_iso(f.retirado_en))

    def crear(self, m: Modelo) -> None:
        with self._motor.begin() as cx:
            if m.predeterminado:
                cx.execute(update(t).where(t.c.predeterminado).values(predeterminado=False))
            cx.execute(t.insert().values(
                id=m.id, nombre=m.nombre, descripcion=m.descripcion, motor=m.motor.value,
                ruta=m.ruta, clases={str(k): v for k, v in m.clases.items()},
                tam_entrada_px=m.tam_entrada_px, gsd_m=m.gsd_m, archivo_origen=m.archivo_origen,
                tamano_bytes=m.tamano_bytes, predeterminado=m.predeterminado,
                creado_en=datetime.fromisoformat(m.creado_en)))

    def listar(self, incluir_retirados: bool = False) -> list[Modelo]:
        consulta = select(t).order_by(t.c.creado_en, t.c.id)
        if not incluir_retirados:
            consulta = consulta.where(t.c.retirado_en.is_(None))
        with self._motor.connect() as cx:
            return [self._a_modelo(f) for f in cx.execute(consulta)]

    def obtener(self, id_modelo: str) -> Modelo | None:
        with self._motor.connect() as cx:
            f = cx.execute(select(t).where(t.c.id == id_modelo)).first()
        return self._a_modelo(f) if f else None

    def actualizar(self, id_modelo: str, **campos) -> None:
        if "clases" in campos:
            campos["clases"] = {str(k): v for k, v in campos["clases"].items()}
        if not campos:
            return
        with self._motor.begin() as cx:
            cx.execute(update(t).where(t.c.id == id_modelo).values(**campos))

    def marcar_predeterminado(self, id_modelo: str) -> None:
        with self._motor.begin() as cx:   # en una transacción: nunca quedan dos
            cx.execute(update(t).where(t.c.predeterminado, t.c.id != id_modelo)
                       .values(predeterminado=False))
            cx.execute(update(t).where(t.c.id == id_modelo).values(predeterminado=True))

    def retirar(self, id_modelo: str) -> None:
        with self._motor.begin() as cx:
            cx.execute(update(t).where(t.c.id == id_modelo, t.c.retirado_en.is_(None))
                       .values(retirado_en=func.now(), predeterminado=False))

    def predeterminado(self) -> Modelo | None:
        with self._motor.connect() as cx:
            f = cx.execute(select(t).where(t.c.predeterminado,
                                           t.c.retirado_en.is_(None))).first()
        return self._a_modelo(f) if f else None
