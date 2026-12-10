"""Objetos del dominio. No dependen de FastAPI, rasterio ni Ultralytics."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry


# Gris con que se rellena lo que no es imagen (píxeles sin datos y el borde de los últimos
# mosaicos). Es el mismo valor que usa hacer_teselas_multi.py al armar las teselas de
# entrenamiento: así el modelo ve al detectar el mismo relleno que vio al entrenar.
RELLENO = 114

# Salidas adicionales al GeoJSON: nombre -> archivo.
ARCHIVOS_SALIDA = {"vista": "vista_previa.png", "mascara": "mascara.tif"}


def ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class EstadoTrabajo(str, Enum):
    EN_COLA = "en cola"
    PROCESANDO = "procesando"
    TERMINADO = "terminado"
    ERROR = "error"


@dataclass(frozen=True)
class InfoImagen:
    ancho: int
    alto: int
    bandas: int
    crs: str | None = None                       # p. ej. "EPSG:5367"; None = sin georreferencia
    transform: tuple[float, ...] | None = None   # (a, b, c, d, e, f) píxel -> CRS
    tam_pixel: tuple[float, float] | None = None   # tamaño del píxel en unidades del CRS
    metros_por_unidad: float | None = None         # metros por unidad del CRS (None si no es proyectado)
    nota_resolucion: str | None = None             # cómo se obtuvo la resolución (p. ej. estimada del EXIF)


@dataclass(frozen=True)
class Deteccion:
    """Lo que devuelve el segmentador: polígono en píxeles de la tesela."""
    poligono: Polygon
    confianza: float
    clase: str


@dataclass(frozen=True)
class Copa:
    """Detección final: polígono en coordenadas del CRS (o en píxeles si no hay CRS)."""
    poligono: Polygon
    confianza: float
    clase: str


@dataclass(frozen=True)
class Resumen:
    conteo: int
    area_total_m2: float | None
    crs_origen: str | None
    aviso: str | None = None


@dataclass
class Trabajo:
    id: str
    archivo: str
    info: InfoImagen
    estado: EstadoTrabajo = EstadoTrabajo.EN_COLA
    progreso: float = 0.0
    creado: str = field(default_factory=ahora)
    inicio: str | None = None
    fin: str | None = None
    error: str | None = None
    resumen: Resumen | None = None


# --- Proyectos y ortomosaicos (RF-01 a RF-04) ----------------------------------

class ResultadoValidacion(str, Enum):
    VALIDO = "valido"
    ADVERTENCIA = "advertencia"
    INVALIDO = "invalido"


@dataclass(frozen=True)
class Validacion:
    """Resultado de revisar formato, sistema de referencia y resolución (RF-03, RF-04).
    Si algo es INVALIDO el archivo se rechaza; las ADVERTENCIAS se guardan y se muestran."""
    formato: ResultadoValidacion
    crs: ResultadoValidacion
    resolucion: ResultadoValidacion
    mensajes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Extension:
    """Envolvente [min_x, min_y, max_x, max_y]."""
    min_x: float
    min_y: float
    max_x: float
    max_y: float


@dataclass(frozen=True)
class Huella:
    """Parte del ortomosaico con imagen (sin los bordes transparentes o sin datos).
    Es el área de interés del proyecto: el denominador de la densidad (RF-18)."""
    geometria: BaseGeometry      # en el CRS del ortomosaico (DD-04)
    crs: str
    area_m2: float


@dataclass(frozen=True)
class MetadatosRaster:
    """Lo que se lee del archivo al cargarlo, sin leer los píxeles."""
    ancho: int
    alto: int
    bandas: int
    tipo_dato: str
    crs: str | None              # p. ej. "EPSG:5367"
    epsg: int | None
    proyectado: bool
    gsd_m: float | None          # tamaño de píxel en metros (None si el CRS no es proyectado)
    extension_nativa: Extension | None    # en el CRS del archivo
    extension_crtm05: Extension | None    # en EPSG:5367, para el visor


@dataclass
class Ortomosaico:
    id: str
    proyecto_id: str
    nombre_archivo: str
    ruta: str
    tamano_bytes: int
    metadatos: MetadatosRaster
    validacion: Validacion
    formato: str = "GeoTIFF"
    subido_en: str = field(default_factory=ahora)


@dataclass
class Proyecto:
    id: str
    nombre: str
    descripcion: str = ""
    sitio: str = ""
    fecha_vuelo: str | None = None   # ISO 8601 (solo fecha)
    creado_en: str = field(default_factory=ahora)
    actualizado_en: str = field(default_factory=ahora)
    # Se completa al leer; no se guarda en la tabla de proyectos.
    ortomosaico_id: str | None = None


# --- Ejecuciones de detección (RF-06 a RF-12; DD-01, DD-02) -----------------------

class EstadoEjecucion(str, Enum):
    EN_COLA = "en_cola"
    EJECUTANDO = "ejecutando"
    COMPLETADO = "completado"
    FALLIDO = "fallido"
    CANCELADO = "cancelado"

    @property
    def activa(self) -> bool:
        return self in (EstadoEjecucion.EN_COLA, EstadoEjecucion.EJECUTANDO)


@dataclass(frozen=True)
class ParametrosEjecucion:
    tamano_mosaico_px: int = 1024
    traslape_pct: float = 20.0
    # Umbral inicial: se guarda todo lo que supera el mínimo del modelo y este valor solo
    # decide el conteo; se puede mover después sin reprocesar (DD-05, RF-16).
    confianza_minima: float = 0.5
    area_minima_m2: float = 1.5


@dataclass(frozen=True)
class EntradaBitacora:
    momento: str
    nivel: str          # "info" | "advertencia" | "error"
    mensaje: str


@dataclass
class Ejecucion:
    id: str
    proyecto_id: str
    ortomosaico_id: str
    parametros: ParametrosEjecucion
    estado: EstadoEjecucion = EstadoEjecucion.EN_COLA
    progreso: float = 0.0              # 0 a 1
    etapa: str = "En cola"
    mosaico_actual: int = 0
    mosaicos_totales: int = 0
    creado_en: str = field(default_factory=ahora)
    iniciado_en: str | None = None
    finalizado_en: str | None = None
    copas_detectadas: int | None = None   # las que pasan el umbral y el área mínima
    copas_guardadas: int | None = None    # todas las del resultado (DD-05)
    area_total_m2: float | None = None
    cancelacion_solicitada: bool = False
    bitacora: list[EntradaBitacora] = field(default_factory=list)
    modelo_id: str | None = None          # modelo con que se detectó (None = ejecuciones viejas)


# --- Modelos de detección (tabla `modelo` del informe) ---------------------------

class MotorModelo(str, Enum):
    YOLO = "yolo"                # Ultralytics YOLO-seg: un archivo .pt
    DETECTREE2 = "detectree2"    # Mask R-CNN (Detectron2): model_api.pth + config.yaml + clases.json


# Motivo con que un modelo de detectree2 queda "no disponible" en un servidor sin detectron2.
# Ese modelo se registra igual (se podrá usar con la imagen Docker de detectree2).
SIN_DETECTRON2 = ("detectron2 no está instalado en este servidor (no se instala en Windows). "
                  "Para usar modelos de detectree2, corra la API con la imagen Docker de "
                  "detectree2 (ver backend/README.md).")


@dataclass
class Modelo:
    """Un modelo entrenado que se puede elegir al lanzar una detección."""
    id: str
    nombre: str
    motor: MotorModelo
    ruta: str                    # YOLO: el .pt. detectree2: la carpeta con los tres archivos
    descripcion: str = ""
    clases: dict[int, str] = field(default_factory=dict)
    tam_entrada_px: int | None = None    # lado de las teselas con que se entrenó
    gsd_m: float | None = None           # resolución (m/px) con que se entrenó
    archivo_origen: str = ""             # nombre del archivo subido (zip o .pt)
    tamano_bytes: int = 0
    predeterminado: bool = False
    creado_en: str = field(default_factory=ahora)
    retirado_en: str | None = None       # borrado lógico: el historial conserva el nombre

    @property
    def retirado(self) -> bool:
        return self.retirado_en is not None


# --- Copas guardadas (tabla `copa`, migración 0004) -------------------------------

class OrigenCopa(str, Enum):
    AUTOMATICO = "automatico"    # la detectó el modelo
    MANUAL = "manual"            # la trazó una persona
    CORREGIDO = "corregido"      # la detectó el modelo y una persona la editó


@dataclass
class CopaGuardada:
    """Una copa de una ejecución, en el CRS del ortomosaico (DD-04).

    `numero` es el `id` de la copa en el GeoJSON y en la máscara de esa ejecución."""
    id: str
    proyecto_id: str
    ejecucion_id: str
    numero: int
    geometria: BaseGeometry
    crs: str | None              # p. ej. "EPSG:32616"
    clase: str
    confianza: float | None      # None si la trazó o corrigió una persona
    area_m2: float | None        # None si el CRS no está en metros
    origen: OrigenCopa = OrigenCopa.AUTOMATICO
    eliminada: bool = False      # borrado lógico
    # Correcciones (DD-07): editar, dividir y unir no cambian una copa, la reemplazan. La
    # copa vieja queda guardada con `reemplazada_por` = la operación que la sustituyó (así se
    # conserva lo que dio el modelo, para medir su error) y las nuevas llevan esa operación
    # en `operacion_id`. Deshacer una operación borra las nuevas y devuelve las viejas.
    operacion_id: str | None = None
    reemplazada_por: str | None = None
