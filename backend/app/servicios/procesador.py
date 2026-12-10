"""
Procesador de ejecuciones (DD-01, DD-02). Toma la siguiente ejecución en cola, corre el
pipeline (teselas -> modelo elegido -> unir -> GeoJSON) e informa el avance mosaico por mosaico.

Puede correr dentro de la API (un hilo, PROCESADOR_INTEGRADO=1) o como proceso aparte
(`python -m app.procesador`). Como solo se comunica por el repositorio, la API sigue
respondiendo aunque el procesador esté ocupado o se caiga.

Cancelar (RF-12): la API marca la fila; el procesador lo nota al terminar el mosaico en
curso y se detiene. Lo que ya se procesó se descarta.
"""

import logging
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from app.dominio.errores import EjecucionCancelada, ErrorDominio
from app.dominio.modelos import (ARCHIVOS_SALIDA, Copa, CopaGuardada, Ejecucion,
                                 EstadoEjecucion as E, InfoImagen, Modelo)
from app.dominio.puertos import (ArchivosProyecto, CatalogoSegmentadores, Exportador,
                                 GeneradorImagen, LectorImagen, RepositorioCopas,
                                 RepositorioEjecuciones, RepositorioModelos,
                                 RepositorioProyectos)
from app.servicios.pipeline import segmentar_imagen

log = logging.getLogger(__name__)

# Reparto del avance: preparar 0-3 %, mosaicos 3-92 %, unir y guardar 92-100 %.
INICIO_MOSAICOS, FIN_MOSAICOS = 0.03, 0.92


class ServicioDetenido(Exception):
    """El procesador se está apagando: la ejecución queda como fallida, no cancelada."""


@dataclass(frozen=True)
class AjustesProcesador:
    simplificar_px: float
    gsd_objetivo: float
    confianza_modelo: float
    espera_s: float = 2.0          # cada cuánto mira la cola cuando está vacía
    interrupcion_s: float = 300.0  # sin latido por más de esto = el procesador se cayó


class Procesador:
    def __init__(self, ejecuciones: RepositorioEjecuciones, proyectos: RepositorioProyectos,
                 archivos: ArchivosProyecto, modelos: RepositorioModelos,
                 catalogo: CatalogoSegmentadores, exportador: Exportador,
                 abrir_lector: Callable[..., LectorImagen], ajustes: AjustesProcesador,
                 generadores: dict[str, GeneradorImagen] | None = None,
                 copas: RepositorioCopas | None = None):
        self.ejecuciones = ejecuciones
        self.proyectos = proyectos
        self.archivos = archivos
        self.modelos = modelos
        self.catalogo = catalogo     # cada modelo se carga una sola vez y queda en memoria
        self.exportador = exportador
        self.abrir_lector = abrir_lector
        self.ajustes = ajustes
        self.generadores = generadores or {}   # vista previa y máscara (claves de ARCHIVOS_SALIDA)
        self.copas = copas           # copas de cada ejecución, para el visor
        self.detener = threading.Event()

    # --- bucle -----------------------------------------------------------------
    def ciclo(self) -> None:
        """Procesa la cola hasta que se active `detener`."""
        log.info("Procesador de ejecuciones iniciado.")
        while not self.detener.is_set():
            try:
                if not self.procesar_siguiente():
                    self.detener.wait(self.ajustes.espera_s)
            except Exception:   # p. ej. la base no responde: se reintenta
                log.exception("Error en el ciclo del procesador; se reintenta.")
                self.detener.wait(self.ajustes.espera_s * 5)
        log.info("Procesador de ejecuciones detenido.")

    def procesar_siguiente(self) -> bool:
        """Procesa una ejecución si hay alguna en cola. True si procesó algo."""
        for i in self.ejecuciones.recuperar_interrumpidas(self.ajustes.interrupcion_s):
            log.warning("Ejecución %s marcada como interrumpida.", i)
        # Solo las de modelos que este procesador puede cargar: si la API de Windows y la de
        # Docker (con detectron2) comparten la base, cada una toma lo suyo.
        e = self.ejecuciones.tomar_siguiente(self._modelos_disponibles())
        if e is None:
            return False
        self.procesar(e)
        return True

    # --- una ejecución -------------------------------------------------------------
    def procesar(self, e: Ejecucion) -> None:
        repo, p = self.ejecuciones, e.parametros
        log.info("Procesando ejecución %s (proyecto %s).", e.id, e.proyecto_id)
        salida: Path | None = None
        extras: list[Path] = []
        try:
            orto = self.proyectos.obtener_ortomosaico(e.proyecto_id)
            if orto is None or orto.id != e.ortomosaico_id:
                raise ErrorDominio("El ortomosaico del proyecto cambió o ya no existe. "
                                   "Lance la detección de nuevo.")
            modelo = self._modelo(e)
            self._seguir(e.id, 0.01, "Cargando el modelo")
            segmentador = self.catalogo.obtener(modelo)   # ModeloNoDisponible -> falla con el motivo
            gsd = modelo.gsd_m if modelo.gsd_m is not None else self.ajustes.gsd_objetivo
            repo.anotar(e.id, "info", f"Modelo «{modelo.nombre}» ({modelo.motor.value}), "
                                      f"resolución del modelo {gsd:g} m/px.")
            self._seguir(e.id, 0.02, "Preparando el ortomosaico")
            tesela = p.tamano_mosaico_px
            traslape = min(round(tesela * p.traslape_pct / 100), tesela - 1)

            def al_mosaico(n: int, total: int) -> None:
                avance = INICIO_MOSAICOS + (FIN_MOSAICOS - INICIO_MOSAICOS) * (n / total if total else 1)
                self._seguir(e.id, round(avance, 4), "Detectando copas", n, total)

            ruta_orto = self.archivos.resolver(orto.ruta)
            with self.abrir_lector(ruta_orto) as lector:
                info = lector.info()
                repo.anotar(e.id, "info", f"Ortomosaico «{orto.nombre_archivo}»: {info.ancho} × "
                                          f"{info.alto} px. Mosaicos de {tesela} px con "
                                          f"{traslape} px de traslape.")
                copas = segmentar_imagen(lector, segmentador, tesela, traslape,
                                         self.ajustes.simplificar_px,
                                         gsd_objetivo=gsd,
                                         al_mosaico=al_mosaico)

            self._seguir(e.id, FIN_MOSAICOS, "Uniendo y guardando resultados")
            mpu = info.metros_por_unidad
            areas = [c.poligono.area * mpu * mpu if mpu else None for c in copas]
            if mpu is None and p.area_minima_m2 > 0:
                repo.anotar(e.id, "advertencia", "El sistema de referencia no está en metros: "
                                                 "no se aplicó el área mínima.")
            elif p.area_minima_m2 > 0:
                antes = len(copas)
                pares = [(c, a) for c, a in zip(copas, areas) if a >= p.area_minima_m2]
                copas, areas = [c for c, _ in pares], [a for _, a in pares]
                if antes - len(copas):
                    repo.anotar(e.id, "info", f"Se descartaron {antes - len(copas)} detecciones "
                                              f"menores a {p.area_minima_m2:g} m².")

            salida = self.archivos.ruta_resultado(e.proyecto_id, e.id)
            resumen = self.exportador.exportar(copas, info, salida)
            if resumen.aviso:
                repo.anotar(e.id, "advertencia", resumen.aviso)
            if self.generadores:
                self._seguir(e.id, 0.95, "Generando vista previa y máscara")
                extras = self._generar_extras(e, ruta_orto, copas, info)
            self._guardar_copas(e, copas, areas, info)
            contadas = [a for c, a in zip(copas, areas) if c.confianza >= p.confianza_minima]
            area_total = round(sum(contadas), 2) if mpu else None
            if not self.ejecuciones.avanzar(e.id, 0.99, "Terminando"):
                raise EjecucionCancelada()
            repo.anotar(e.id, "info", f"{len(contadas)} copas con confianza ≥ "
                                      f"{p.confianza_minima:g} ({len(copas)} guardadas en total).")
            repo.terminar(e.id, E.COMPLETADO, "Terminado", copas_detectadas=len(contadas),
                          copas_guardadas=len(copas), area_total_m2=area_total)
            log.info("Ejecución %s terminada: %d copas.", e.id, len(contadas))
        except EjecucionCancelada:
            self._borrar(salida, *extras)
            self._borrar_copas(e.id)
            repo.anotar(e.id, "advertencia", "Detección cancelada; se descartó lo procesado.")
            repo.terminar(e.id, E.CANCELADO, "Cancelado")
            log.info("Ejecución %s cancelada.", e.id)
        except ServicioDetenido:
            self._borrar(salida, *extras)
            self._borrar_copas(e.id)
            repo.anotar(e.id, "error", "El servicio de procesamiento se detuvo. "
                                       "Lance la detección de nuevo.")
            repo.terminar(e.id, E.FALLIDO, "Interrumpida")
        except Exception as exc:
            self._borrar(salida, *extras)
            self._borrar_copas(e.id)
            log.exception("Ejecución %s falló.", e.id)
            mensaje = str(exc) if isinstance(exc, ErrorDominio) else (
                "Ocurrió un error al procesar el ortomosaico. Revise la bitácora del servidor.")
            repo.anotar(e.id, "error", mensaje)
            repo.terminar(e.id, E.FALLIDO, "Falló")

    def _modelos_disponibles(self) -> set[str]:
        return {m.id for m in self.modelos.listar() if self.catalogo.estado(m)[0]}

    def _modelo(self, e: Ejecucion) -> Modelo:
        """El modelo de la ejecución; las anteriores al catálogo usan el predeterminado."""
        modelo = self.modelos.obtener(e.modelo_id) if e.modelo_id else self.modelos.predeterminado()
        if modelo is None:
            raise ErrorDominio("El modelo elegido ya no existe. Lance la detección de nuevo.")
        if modelo.retirado:
            raise ErrorDominio(f"El modelo «{modelo.nombre}» fue retirado. Lance la detección "
                               "con otro modelo.")
        return modelo

    def _seguir(self, id_ejecucion: str, progreso: float, etapa: str,
                n: int | None = None, total: int | None = None) -> None:
        """Informa el avance y se detiene si se pidió cancelar o apagar."""
        if self.detener.is_set():
            raise ServicioDetenido()
        if not self.ejecuciones.avanzar(id_ejecucion, progreso, etapa, n, total):
            raise EjecucionCancelada()

    def _generar_extras(self, e: Ejecucion, ruta_orto: Path, copas: list[Copa],
                        info: InfoImagen) -> list[Path]:
        """Vista previa y máscara. Son opcionales: si una falla se anota y el GeoJSON se conserva."""
        escritas = []
        with self.abrir_lector(ruta_orto) as lector:
            for nombre, generador in self.generadores.items():
                destino = self.archivos.ruta_salida(e.proyecto_id, e.id, ARCHIVOS_SALIDA[nombre])
                escritas.append(destino)
                try:
                    generador.generar(lector, copas, info, destino)
                except Exception:
                    log.exception("Ejecución %s: no se pudo generar '%s'.", e.id, nombre)
                    self.ejecuciones.anotar(e.id, "advertencia",
                                            f"No se pudo generar la salida «{nombre}».")
        return escritas

    def _guardar_copas(self, e: Ejecucion, copas: list[Copa], areas: list[float | None],
                       info: InfoImagen) -> None:
        """Con el mismo número que en el GeoJSON y la máscara (empieza en 1)."""
        if self.copas is None:
            return
        self.copas.guardar([
            CopaGuardada(id=str(uuid.uuid4()), proyecto_id=e.proyecto_id, ejecucion_id=e.id,
                         numero=i, geometria=c.poligono, crs=info.crs, clase=c.clase,
                         confianza=round(c.confianza, 4),
                         area_m2=round(a, 2) if a is not None else None)
            for i, (c, a) in enumerate(zip(copas, areas), start=1)])

    def _borrar_copas(self, id_ejecucion: str) -> None:
        if self.copas is None:
            return
        try:
            self.copas.borrar_ejecucion(id_ejecucion)
        except Exception:
            log.exception("Ejecución %s: no se pudieron borrar sus copas.", id_ejecucion)

    @staticmethod
    def _borrar(*rutas: Path | None) -> None:
        for ruta in rutas:
            if ruta is not None:
                ruta.unlink(missing_ok=True)

