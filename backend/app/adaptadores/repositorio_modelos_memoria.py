"""Modelos en memoria: para pruebas y para arrancar sin base de datos."""

import copy
import threading
from dataclasses import replace

from app.dominio.modelos import Modelo, ahora


class RepositorioModelosMemoria:
    def __init__(self):
        self._datos: dict[str, Modelo] = {}   # en orden de creación
        self._candado = threading.Lock()

    @staticmethod
    def _copia(m: Modelo) -> Modelo:
        return replace(m, clases=dict(m.clases))

    def crear(self, modelo: Modelo) -> None:
        with self._candado:
            if modelo.predeterminado:
                for m in self._datos.values():
                    m.predeterminado = False
            self._datos[modelo.id] = self._copia(modelo)

    def listar(self, incluir_retirados: bool = False) -> list[Modelo]:
        with self._candado:
            return [self._copia(m) for m in self._datos.values()
                    if incluir_retirados or not m.retirado]

    def obtener(self, id_modelo: str) -> Modelo | None:
        with self._candado:
            m = self._datos.get(id_modelo)
            return self._copia(m) if m else None

    def actualizar(self, id_modelo: str, **campos) -> None:
        with self._candado:
            m = self._datos.get(id_modelo)
            if m is not None:
                for k, v in campos.items():
                    setattr(m, k, copy.copy(v))

    def marcar_predeterminado(self, id_modelo: str) -> None:
        with self._candado:
            for m in self._datos.values():
                m.predeterminado = m.id == id_modelo

    def retirar(self, id_modelo: str) -> None:
        with self._candado:
            m = self._datos.get(id_modelo)
            if m is not None and not m.retirado:
                m.retirado_en, m.predeterminado = ahora(), False

    def predeterminado(self) -> Modelo | None:
        with self._candado:
            m = next((m for m in self._datos.values() if m.predeterminado and not m.retirado), None)
            return self._copia(m) if m else None
