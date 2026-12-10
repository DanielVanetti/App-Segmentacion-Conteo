"""
Composition root: el ÚNICO lugar donde se eligen las clases concretas.
Para cambiar una pieza (otro modelo, PostgreSQL, Celery...) se cambia aquí.
"""

import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from app.adaptadores.almacenamiento_local import AlmacenamientoLocal
from app.adaptadores.archivos_proyecto_local import ArchivosProyectoLocal
from app.adaptadores.catalogo_segmentadores import (CatalogoSegmentadoresMemoria, Fabrica,
                                                    SegmentadorPredeterminado)
from app.adaptadores.ejecutor_local import EjecutorLocal
from app.adaptadores.exportador_geojson import ExportadorGeoJSON
from app.adaptadores.generador_fondo import generar_fondo
from app.adaptadores.huella_valida import calcular_huella
from app.adaptadores.generador_mascara import GeneradorMascara
from app.adaptadores.generador_vista import GeneradorVistaPrevia
from app.adaptadores.lectores.fabrica import EXTENSIONES, abrir_lector
from app.adaptadores.lectores.inspector_raster import inspeccionar_geotiff
from app.adaptadores.repositorio_copas_memoria import RepositorioCopasMemoria
from app.adaptadores.repositorio_ejecuciones_memoria import RepositorioEjecucionesMemoria
from app.adaptadores.paquete_modelo import instalar_paquete
from app.adaptadores.repositorio_memoria import RepositorioMemoria
from app.adaptadores.repositorio_modelos_memoria import RepositorioModelosMemoria
from app.adaptadores.repositorio_proyectos_memoria import RepositorioProyectosMemoria
from app.adaptadores.reproyeccion import reproyectar
from app.adaptadores.segmentador_yolo import SegmentadorYOLO
from app.config import Config
from app.dominio.modelos import Modelo, MotorModelo
from app.dominio.puertos import (GeneradorImagen, RepositorioCopas, RepositorioEjecuciones,
                                 RepositorioModelos, RepositorioProyectos, Segmentador)
from app.servicios.procesador import AjustesProcesador, Procesador
from app.servicios.servicio_area_interes import ServicioAreaInteres
from app.servicios.servicio_copas import ServicioCopas
from app.servicios.servicio_correcciones import ServicioCorrecciones
from app.servicios.servicio_ejecuciones import ServicioEjecuciones
from app.servicios.servicio_modelos import ServicioModelos
from app.servicios.servicio_proyectos import ServicioProyectos
from app.servicios.servicio_trabajos import ParametrosPipeline, ServicioTrabajos
from app.servicios.validacion_ortomosaico import RangoResolucion

log = logging.getLogger(__name__)


@dataclass
class Contenedor:
    config: Config
    servicio: ServicioTrabajos
    proyectos: ServicioProyectos
    ejecuciones: ServicioEjecuciones
    modelos: ServicioModelos
    copas: ServicioCopas
    area_interes: ServicioAreaInteres
    correcciones: ServicioCorrecciones
    persistencia: str = "memoria"     # "postgis" o "memoria"
    procesador: Procesador | None = None   # solo si corre integrado en la API
    _al_cerrar: list[Callable[[], None]] = field(default_factory=list)

    def cerrar(self) -> None:
        self.servicio.ejecutor.cerrar()
        for accion in self._al_cerrar:
            accion()


@dataclass
class Repositorios:
    proyectos: RepositorioProyectos
    ejecuciones: RepositorioEjecuciones
    modelos: RepositorioModelos
    copas: RepositorioCopas
    persistencia: str
    al_cerrar: list[Callable[[], None]]


def construir_repositorios(config: Config) -> Repositorios:
    if not config.database_url:
        log.warning("Sin DATABASE_URL: proyectos y ejecuciones se guardan en memoria y se "
                    "pierden al reiniciar. Configure PostgreSQL/PostGIS (ver README).")
        return Repositorios(RepositorioProyectosMemoria(), RepositorioEjecucionesMemoria(),
                            RepositorioModelosMemoria(), RepositorioCopasMemoria(), "memoria", [])
    # Import aquí: así las pruebas y el modo memoria no necesitan el driver de PostgreSQL.
    from sqlalchemy import create_engine
    from app.adaptadores.bd.repositorio_copas_postgis import RepositorioCopasPostgis
    from app.adaptadores.bd.repositorio_ejecuciones_postgis import RepositorioEjecucionesPostgis
    from app.adaptadores.bd.repositorio_modelos_postgis import RepositorioModelosPostgis
    from app.adaptadores.bd.repositorio_proyectos_postgis import RepositorioProyectosPostgis
    motor = create_engine(config.database_url, pool_pre_ping=True,
                          connect_args={"connect_timeout": 10})
    return Repositorios(RepositorioProyectosPostgis(motor), RepositorioEjecucionesPostgis(motor),
                        RepositorioModelosPostgis(motor), RepositorioCopasPostgis(motor),
                        "postgis", [motor.dispose])


def construir_fabricas(config: Config) -> dict[MotorModelo, Fabrica]:
    """Cómo se carga un modelo de cada motor. Los imports pesados van dentro."""
    def ruta(m: Modelo) -> Path:
        # Los modelos subidos guardan la ruta relativa a DIR_DATOS (ver ServicioModelos).
        r = Path(m.ruta)
        return r if r.is_absolute() else config.dir_datos / r

    def yolo(m: Modelo) -> Segmentador:
        return SegmentadorYOLO(ruta(m), m.tam_entrada_px or config.imgsz,
                               config.confianza_min, config.area_min_px, clases=config.clases)

    def detectree2(m: Modelo) -> Segmentador:
        # Importa detectron2: en Windows falla con ImportError y el modelo queda no disponible.
        from app.adaptadores.segmentador_detectron2 import SegmentadorDetectron2
        return SegmentadorDetectron2(ruta(m), config.confianza_min, config.area_min_px,
                                     clases=config.clases, dispositivo=config.dispositivo)

    return {MotorModelo.YOLO: yolo, MotorModelo.DETECTREE2: detectree2}


def construir_catalogo(config: Config, repos: Repositorios,
                       fabricas: dict[MotorModelo, Fabrica] | None = None,
                       precargar: bool = True) -> CatalogoSegmentadoresMemoria:
    catalogo = CatalogoSegmentadoresMemoria(fabricas or construir_fabricas(config))
    if precargar:   # todos al arrancar: nunca se carga un modelo por solicitud
        for m in repos.modelos.listar():
            catalogo.estado(m)
    return catalogo


def construir_servicio_modelos(config: Config, repos: Repositorios,
                               catalogo: CatalogoSegmentadoresMemoria,
                               archivos: ArchivosProyectoLocal) -> ServicioModelos:
    return ServicioModelos(
        repositorio=repos.modelos, catalogo=catalogo, ejecuciones=repos.ejecuciones,
        dir_modelos=config.dir_datos / "modelos",
        guardar_temporal=archivos.guardar_temporal, descartar_temporal=archivos.descartar,
        instalar=instalar_paquete, max_bytes=config.max_mb_modelo * 1024 * 1024,
        gsd_por_defecto=config.gsd_objetivo, tam_por_defecto=config.tesela)


def construir_generadores(config: Config) -> dict[str, GeneradorImagen]:
    """Salidas adicionales al GeoJSON (claves de servicio_trabajos.ARCHIVOS_SALIDA)."""
    generadores: dict[str, GeneradorImagen] = {}
    if config.generar_vista:
        generadores["vista"] = GeneradorVistaPrevia(config.vista_lado_max)
    if config.generar_mascara:
        generadores["mascara"] = GeneradorMascara(config.gsd_objetivo)
    return generadores


def construir_procesador(config: Config, repos: Repositorios,
                         catalogo: CatalogoSegmentadoresMemoria,
                         archivos: ArchivosProyectoLocal) -> Procesador:
    return Procesador(
        ejecuciones=repos.ejecuciones, proyectos=repos.proyectos, archivos=archivos,
        modelos=repos.modelos, catalogo=catalogo,
        exportador=ExportadorGeoJSON(), abrir_lector=abrir_lector,
        generadores=construir_generadores(config),
        copas=repos.copas,
        ajustes=AjustesProcesador(simplificar_px=config.simplificar_px,
                                  gsd_objetivo=config.gsd_objetivo,
                                  confianza_modelo=config.confianza_min,
                                  espera_s=config.espera_cola_s,
                                  interrupcion_s=config.interrupcion_s))


def _arrancar_en_hilo(procesador: Procesador) -> Callable[[], None]:
    hilo = threading.Thread(target=procesador.ciclo, name="procesador", daemon=True)
    hilo.start()

    def detener() -> None:
        procesador.detener.set()
        hilo.join(timeout=10)
    return detener


def construir(config: Config, segmentador: Segmentador | None = None,
              fabricas: dict[MotorModelo, Fabrica] | None = None) -> Contenedor:
    """Las pruebas pasan `segmentador` (lo usan todos los modelos) o `fabricas` para no
    cargar YOLO ni Detectron2."""
    if segmentador is not None and fabricas is None:
        fabricas = {motor: (lambda m: segmentador) for motor in MotorModelo}
    repos = construir_repositorios(config)
    archivos = ArchivosProyectoLocal(config.dir_datos)
    catalogo = construir_catalogo(config, repos, fabricas, precargar=False)
    modelos = construir_servicio_modelos(config, repos, catalogo, archivos)
    # Sin modelos registrados: RUTA_MODELO (backend/modelos/best.pt) pasa a ser el predeterminado.
    modelos.asegurar_inicial(config.ruta_modelo, exigir_archivo=segmentador is None)
    for m in repos.modelos.listar():   # todos al arrancar
        catalogo.estado(m)

    servicio = ServicioTrabajos(
        repositorio=RepositorioMemoria(),
        almacenamiento=AlmacenamientoLocal(config.dir_trabajos),
        ejecutor=EjecutorLocal(config.trabajadores),
        segmentador=SegmentadorPredeterminado(repos.modelos, catalogo),
        exportador=ExportadorGeoJSON(),
        abrir_lector=abrir_lector,
        extensiones=EXTENSIONES,
        parametros=ParametrosPipeline(config.tesela, config.traslape, config.simplificar_px,
                                      config.gsd_objetivo),
        max_bytes=config.max_mb * 1024 * 1024,
        generadores=construir_generadores(config),
    )
    proyectos = ServicioProyectos(
        repositorio=repos.proyectos,
        archivos=archivos,
        inspeccionar=inspeccionar_geotiff,
        rango=RangoResolucion(config.gsd_min, config.gsd_max),
        max_bytes=config.max_mb * 1024 * 1024,
        ejecuciones=repos.ejecuciones,
        generar_fondo=generar_fondo,
    )
    copas = ServicioCopas(repos.copas, repos.ejecuciones, repos.proyectos, archivos,
                          reproyectar=reproyectar)
    correcciones = ServicioCorrecciones(repos.copas, repos.proyectos, copas)
    area_interes = ServicioAreaInteres(repos.proyectos, archivos,
                                       calcular_huella=calcular_huella, reproyectar=reproyectar)
    ejecuciones = ServicioEjecuciones(repos.ejecuciones, repos.proyectos, archivos,
                                      tesela_modelo=config.tesela,
                                      confianza_modelo=config.confianza_min,
                                      elegir_modelo=modelos.para_ejecutar,
                                      modelos_por_id=modelos.todos_por_id)

    al_cerrar: list[Callable[[], None]] = []
    procesador = None
    integrado = config.procesador_integrado
    if not integrado and repos.persistencia == "memoria":
        log.warning("PROCESADOR_INTEGRADO=0 necesita DATABASE_URL (la cola vive en la base); "
                    "sin base de datos el procesador corre dentro de la API.")
        integrado = True
    if integrado:
        procesador = construir_procesador(config, repos, catalogo, archivos)
        al_cerrar.append(_arrancar_en_hilo(procesador))
    else:
        log.info("Procesador externo: ejecute `python -m app.procesador` para atender la cola.")
    al_cerrar += repos.al_cerrar   # el motor se cierra después de detener el procesador

    return Contenedor(config=config, servicio=servicio, proyectos=proyectos,
                      ejecuciones=ejecuciones, modelos=modelos, copas=copas,
                      area_interes=area_interes, correcciones=correcciones,
                      persistencia=repos.persistencia,
                      procesador=procesador, _al_cerrar=al_cerrar)
