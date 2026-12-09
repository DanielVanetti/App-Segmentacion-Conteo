"""
Catálogo de segmentadores en memoria: un segmentador cargado por modelo.

Cada modelo se carga UNA vez (al arrancar, o la primera vez que se usa si se registró
después) y queda en memoria. Si no se puede cargar (detectron2 ausente, archivo dañado),
se recuerda el motivo y el modelo figura como no disponible.
"""

import logging
import threading
from typing import Callable

from app.dominio.errores import ModeloNoDisponible
from app.dominio.modelos import SIN_DETECTRON2, Modelo, MotorModelo
from app.dominio.puertos import Segmentador

log = logging.getLogger(__name__)

Fabrica = Callable[[Modelo], Segmentador]


class CatalogoSegmentadoresMemoria:
    def __init__(self, fabricas: dict[MotorModelo, Fabrica]):
        self._fabricas = fabricas
        self._cargados: dict[str, Segmentador] = {}
        self._fallas: dict[str, str] = {}
        self._candado = threading.Lock()

    def obtener(self, modelo: Modelo) -> Segmentador:
        with self._candado:
            if modelo.id in self._cargados:
                return self._cargados[modelo.id]
            if modelo.id in self._fallas:
                raise ModeloNoDisponible(self._fallas[modelo.id])
            try:
                fabrica = self._fabricas.get(modelo.motor)
                if fabrica is None:
                    raise ModeloNoDisponible(f"Este servidor no sabe usar modelos «{modelo.motor.value}».")
                log.info("Cargando el modelo «%s» (%s).", modelo.nombre, modelo.motor.value)
                segmentador = fabrica(modelo)
            except Exception as exc:
                motivo = self._motivo(modelo, exc)
                log.warning("No se pudo cargar el modelo «%s»: %s", modelo.nombre, motivo)
                self._fallas[modelo.id] = motivo
                raise ModeloNoDisponible(motivo) from exc
            self._cargados[modelo.id] = segmentador
            return segmentador

    @staticmethod
    def _motivo(modelo: Modelo, exc: Exception) -> str:
        if isinstance(exc, ModeloNoDisponible):
            return str(exc)
        if isinstance(exc, ImportError):
            if modelo.motor == MotorModelo.DETECTREE2:
                return SIN_DETECTRON2
            return f"Falta una librería para cargar el modelo: {exc}."
        if isinstance(exc, FileNotFoundError):
            return f"No se encontraron los archivos del modelo: {exc}."
        return f"No se pudo cargar el modelo: {exc}"

    def estado(self, modelo: Modelo) -> tuple[bool, str | None]:
        try:
            self.obtener(modelo)
            return True, None
        except ModeloNoDisponible as exc:
            return False, str(exc)

    def cargado(self, id_modelo: str) -> Segmentador | None:
        """El segmentador si ya está en memoria (no intenta cargarlo)."""
        with self._candado:
            return self._cargados.get(id_modelo)

    def descargar(self, id_modelo: str) -> None:
        with self._candado:
            self._cargados.pop(id_modelo, None)
            self._fallas.pop(id_modelo, None)


class SegmentadorPredeterminado:
    """Segmentador que delega en el modelo predeterminado del momento. Lo usan las rutas
    sin proyecto (`/trabajos`) y `procesar.py`, que no eligen modelo."""

    def __init__(self, modelos, catalogo: CatalogoSegmentadoresMemoria):
        self._modelos = modelos       # RepositorioModelos
        self._catalogo = catalogo

    def actual(self) -> Segmentador:
        m = self._modelos.predeterminado()
        if m is None:
            raise ModeloNoDisponible("No hay ningún modelo registrado. Suba uno en /api/modelos "
                                     "o deje el best.pt en RUTA_MODELO.")
        return self._catalogo.obtener(m)

    def _o_nada(self):
        try:
            return self.actual()
        except ModeloNoDisponible:
            return None

    @property
    def nombres_clases(self) -> dict[int, str]:
        s = self._o_nada()
        return dict(s.nombres_clases) if s else {}

    @property
    def clases_activas(self) -> list[str]:
        s = self._o_nada()
        return list(getattr(s, "clases_activas", s.nombres_clases.values())) if s else []

    def segmentar(self, imagen_bgr):
        return self.actual().segmentar(imagen_bgr)
