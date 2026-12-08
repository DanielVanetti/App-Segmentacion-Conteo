"""
Casos de uso de la aplicación: crear un trabajo, consultarlo, obtener su resultado
y procesar un archivo (también lo usa la consola, procesar.py).

Recibe todas sus dependencias por el constructor (inversión de dependencias):
no sabe qué clases concretas hay detrás.
"""

import logging
import uuid
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

from app.dominio.errores import (
    ArchivoNoValido, ResultadoNoDisponible, TrabajoFallido, TrabajoNoEncontrado,
    TrabajoNoTerminado,
)
from app.dominio.modelos import ARCHIVOS_SALIDA, EstadoTrabajo, Resumen, Trabajo, ahora
from app.dominio.puertos import (
    Almacenamiento, ArchivoSubido, Ejecutor, Exportador, GeneradorImagen, LectorImagen,
    RepositorioTrabajos, Segmentador,
)
from app.servicios.pipeline import segmentar_imagen

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ParametrosPipeline:
    tesela: int
    traslape: int
    simplificar_px: float
    gsd_objetivo: float = 0.0   # m/px del modelo; 0 = no reescalar


class ServicioTrabajos:
    def __init__(
        self,
        repositorio: RepositorioTrabajos,
        almacenamiento: Almacenamiento,
        ejecutor: Ejecutor,
        segmentador: Segmentador,
        exportador: Exportador,
        abrir_lector: Callable[..., LectorImagen],
        extensiones: set[str],
        parametros: ParametrosPipeline,
        max_bytes: int,
        generadores: dict[str, GeneradorImagen] | None = None,
    ):
        self.repositorio = repositorio
        self.almacenamiento = almacenamiento
        self.ejecutor = ejecutor
        self.segmentador = segmentador
        self.exportador = exportador
        self.abrir_lector = abrir_lector
        self.extensiones = extensiones
        self.parametros = parametros
        self.max_bytes = max_bytes
        self.generadores = generadores or {}   # claves de ARCHIVOS_SALIDA

    # --- Casos de uso para la API -------------------------------------------
    async def crear(self, nombre_archivo: str, archivo: ArchivoSubido,
                    gsd: float | None = None) -> Trabajo:
        """`gsd` (m/px) es obligatorio para PNG/JPG; un GeoTIFF ya trae su resolución."""
        extension = Path(nombre_archivo or "").suffix.lower()
        if extension not in self.extensiones:
            raise ArchivoNoValido(
                f"Extensión no permitida. Use: {', '.join(sorted(self.extensiones))}")

        id_trabajo = uuid.uuid4().hex
        ruta = await self.almacenamiento.guardar_subida(
            id_trabajo, archivo, extension, self.max_bytes)
        try:
            with self.abrir_lector(ruta, gsd) as lector:
                info = lector.info()  # valida (CRS, bandas, gsd...) antes de encolar
        except Exception:
            self.almacenamiento.eliminar(id_trabajo)
            raise

        trabajo = Trabajo(id=id_trabajo, archivo=nombre_archivo, info=info)
        self.repositorio.guardar(trabajo)
        creado = replace(trabajo)  # copia: el hilo de trabajo modifica el original
        self.ejecutor.enviar(self._procesar_trabajo, id_trabajo, ruta, gsd)
        return creado

    def obtener(self, id_trabajo: str) -> Trabajo:
        trabajo = self.repositorio.obtener(id_trabajo)
        if trabajo is None:
            raise TrabajoNoEncontrado("Trabajo no encontrado")
        return trabajo

    def ruta_resultado(self, id_trabajo: str) -> Path:
        trabajo = self.obtener(id_trabajo)
        if trabajo.estado == EstadoTrabajo.ERROR:
            raise TrabajoFallido(trabajo.error or "Error desconocido")
        if trabajo.estado != EstadoTrabajo.TERMINADO:
            raise TrabajoNoTerminado(f"El trabajo aún no termina (estado: {trabajo.estado.value})")
        return self.almacenamiento.ruta_resultado(id_trabajo)

    def ruta_salida(self, id_trabajo: str, tipo: str) -> Path:
        """Ruta de una salida adicional (`vista` o `mascara`) de un trabajo terminado."""
        if tipo not in ARCHIVOS_SALIDA:
            raise ResultadoNoDisponible(f"Salida desconocida: {tipo}")
        self.ruta_resultado(id_trabajo)  # valida que exista y haya terminado
        ruta = self.almacenamiento.ruta_salida(id_trabajo, ARCHIVOS_SALIDA[tipo])
        if not ruta.exists():
            raise ResultadoNoDisponible(
                "Este trabajo no generó esa salida (desactivada, o la imagen no tiene "
                "georreferencia y no admite máscara).")
        return ruta

    # --- Procesamiento (API en segundo plano y consola) ---------------------
    def procesar_archivo(self, ruta: Path, salida: Path,
                         al_avanzar: Callable[[float], None] | None = None,
                         gsd: float | None = None,
                         extras: dict[str, Path] | None = None) -> Resumen:
        """`extras` = {nombre: ruta} de las salidas adicionales a generar (claves de
        ARCHIVOS_SALIDA). Son opcionales: si una falla se avisa en el log y el GeoJSON se conserva."""
        p = self.parametros
        with self.abrir_lector(ruta, gsd) as lector:
            info = lector.info()
            copas = segmentar_imagen(lector, self.segmentador, p.tesela, p.traslape,
                                     p.simplificar_px, al_avanzar, gsd_objetivo=p.gsd_objetivo)
            resumen = self.exportador.exportar(copas, info, salida)
            for nombre, destino in (extras or {}).items():
                generador = self.generadores.get(nombre)
                if generador is None:
                    continue
                try:
                    generador.generar(lector, copas, info, destino)
                except Exception:
                    log.exception("No se pudo generar la salida '%s'", nombre)
        return resumen

    def rutas_extras(self, id_trabajo: str) -> dict[str, Path]:
        """Salidas adicionales activas, con su ruta dentro de la carpeta del trabajo."""
        return {n: self.almacenamiento.ruta_salida(id_trabajo, ARCHIVOS_SALIDA[n])
                for n in self.generadores if n in ARCHIVOS_SALIDA}

    def _procesar_trabajo(self, id_trabajo: str, ruta: Path, gsd: float | None = None) -> None:
        repo = self.repositorio
        repo.actualizar(id_trabajo, estado=EstadoTrabajo.PROCESANDO, inicio=ahora())
        try:
            resumen = self.procesar_archivo(
                ruta, self.almacenamiento.ruta_resultado(id_trabajo),
                al_avanzar=lambda prog: repo.actualizar(id_trabajo, progreso=prog),
                gsd=gsd, extras=self.rutas_extras(id_trabajo))
            repo.actualizar(id_trabajo, estado=EstadoTrabajo.TERMINADO, progreso=1.0,
                            resumen=resumen, fin=ahora())
        except Exception as e:  # cualquier fallo queda registrado en el estado
            repo.actualizar(id_trabajo, estado=EstadoTrabajo.ERROR,
                            error=f"{type(e).__name__}: {e}", fin=ahora())
