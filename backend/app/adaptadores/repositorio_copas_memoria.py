"""Copas en memoria: para pruebas y para arrancar sin base de datos."""

import threading
from dataclasses import replace

from app.dominio.modelos import CopaGuardada


class RepositorioCopasMemoria:
    def __init__(self):
        self._por_ejecucion: dict[str, list[CopaGuardada]] = {}
        self._candado = threading.Lock()

    def guardar(self, copas: list[CopaGuardada]) -> None:
        with self._candado:
            for c in copas:
                self._por_ejecucion.setdefault(c.ejecucion_id, []).append(replace(c))

    def listar(self, id_ejecucion: str) -> list[CopaGuardada]:
        with self._candado:
            copas = self._por_ejecucion.get(id_ejecucion, [])
            return [replace(c) for c in sorted(copas, key=lambda c: c.numero)]

    def borrar_ejecucion(self, id_ejecucion: str) -> None:
        with self._candado:
            self._por_ejecucion.pop(id_ejecucion, None)
