"""Copas en memoria: para pruebas y para arrancar sin base de datos."""

import threading
from dataclasses import replace

from app.dominio import errores
from app.dominio.modelos import CopaGuardada


class RepositorioCopasMemoria:
    def __init__(self):
        self._copas: dict[str, CopaGuardada] = {}
        self._candado = threading.Lock()

    def guardar(self, copas: list[CopaGuardada]) -> None:
        with self._candado:
            for c in copas:
                self._copas[c.id] = replace(c)

    def listar(self, id_ejecucion: str) -> list[CopaGuardada]:
        with self._candado:
            copas = [c for c in self._copas.values()
                     if c.ejecucion_id == id_ejecucion and c.reemplazada_por is None]
            return [replace(c) for c in sorted(copas, key=lambda c: c.numero)]

    def borrar_ejecucion(self, id_ejecucion: str) -> None:
        with self._candado:
            for id_copa in [i for i, c in self._copas.items() if c.ejecucion_id == id_ejecucion]:
                del self._copas[id_copa]

    def obtener(self, id_copa: str) -> CopaGuardada | None:
        with self._candado:
            c = self._copas.get(id_copa)
            return replace(c) if c else None

    def marcar_eliminada(self, id_copa: str, eliminada: bool) -> None:
        with self._candado:
            if id_copa in self._copas:
                self._copas[id_copa] = replace(self._copas[id_copa], eliminada=eliminada)

    def siguiente_numero(self, id_ejecucion: str) -> int:
        with self._candado:
            return max((c.numero for c in self._copas.values()
                        if c.ejecucion_id == id_ejecucion), default=0) + 1

    def aplicar_operacion(self, id_operacion: str, reemplazar: list[str],
                          nuevas: list[CopaGuardada]) -> None:
        with self._candado:
            for id_copa in reemplazar:
                c = self._copas.get(id_copa)
                if c is None or c.reemplazada_por is not None:
                    raise errores.Conflicto("La copa ya fue modificada. Recargue el visor.")
            for id_copa in reemplazar:
                self._copas[id_copa] = replace(self._copas[id_copa], reemplazada_por=id_operacion)
            for c in nuevas:
                self._copas[c.id] = replace(c, operacion_id=id_operacion)

    def deshacer_operacion(self, id_operacion: str, id_ejecucion: str
                           ) -> tuple[list[str], list[str]]:
        with self._candado:
            creadas = [c for c in self._copas.values() if c.operacion_id == id_operacion
                       and c.ejecucion_id == id_ejecucion]
            if any(c.reemplazada_por is not None for c in creadas):
                raise errores.Conflicto(
                    "Después de esta corrección se hizo otra sobre las mismas copas: "
                    "deshaga primero la más reciente.")
            for c in creadas:
                del self._copas[c.id]
            restauradas = [c.id for c in self._copas.values()
                           if c.reemplazada_por == id_operacion
                           and c.ejecucion_id == id_ejecucion]
            for id_copa in restauradas:
                self._copas[id_copa] = replace(self._copas[id_copa], reemplazada_por=None)
            return [c.id for c in creadas], restauradas
