"""Modelos de respuesta de la API (documentan Swagger y validan la salida)."""

from pydantic import BaseModel, ConfigDict

from app.dominio.modelos import EstadoTrabajo


class _Base(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class InfoImagenSalida(_Base):
    ancho: int
    alto: int
    bandas: int
    crs: str | None
    tam_pixel: tuple[float, float] | None
    nota_resolucion: str | None = None


class ResumenSalida(_Base):
    conteo: int
    area_total_m2: float | None
    crs_origen: str | None
    aviso: str | None


class TrabajoCreado(BaseModel):
    id: str
    estado: EstadoTrabajo


class TrabajoSalida(_Base):
    id: str
    archivo: str
    estado: EstadoTrabajo
    progreso: float
    creado: str
    inicio: str | None
    fin: str | None
    error: str | None
    info: InfoImagenSalida
    resumen: ResumenSalida | None


class ModeloSalud(BaseModel):
    id: str
    nombre: str
    motor: str
    predeterminado: bool
    disponible: bool
    motivo: str | None = None


class SaludSalida(BaseModel):
    ok: bool
    modelo: str                       # nombre del modelo predeterminado ("" si no hay)
    clases: dict[int, str]
    tesela: int
    traslape: int
    imgsz: int
    formatos: list[str]
    clases_contadas: list[str] = []   # clases que se detectan y cuentan (las demás se ignoran)
    gsd_objetivo: float = 0.0         # m/px a la que se reescala el ortomosaico (0 = no reescala)
    persistencia: str = "memoria"     # "postgis" o "memoria" (proyectos)
    salidas_extra: list[str] = []     # salidas adicionales al GeoJSON que se generan (vista, mascara)
    modelos: list[ModeloSalud] = []   # catálogo: los que se pueden elegir al lanzar una detección
