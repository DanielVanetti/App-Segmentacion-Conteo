"""Copas para el visor. Contrato `Copa` de frontend/src/shared/api/types.ts (camelCase)."""

from typing import Any, Literal

from shapely.geometry import mapping

from app.api.esquemas_proyectos import _Camel
from app.servicios.servicio_copas import CopaVisor
from app.servicios.servicio_correcciones import ResultadoOperacion


class CopaSalida(_Camel):
    id: str
    proyecto_id: str
    geometria: dict[str, Any]           # GeoJSON Polygon en EPSG:5367
    confianza: float | None
    area_m2: float
    diametro_m: float
    centroide: tuple[float, float]
    origen: Literal["automatico", "manual", "corregido"]
    eliminada: bool

    @classmethod
    def desde(cls, v: CopaVisor) -> "CopaSalida":
        c = v.copa
        return cls(id=c.id, proyecto_id=c.proyecto_id, geometria=mapping(v.geometria),
                   confianza=c.confianza, area_m2=v.area_m2, diametro_m=v.diametro_m,
                   centroide=v.centroide, origen=c.origen.value, eliminada=c.eliminada)


# --- correcciones (RF-19 a RF-22) ---------------------------------------------------


class GeometriaEntrada(_Camel):
    geometria: dict[str, Any]           # GeoJSON Polygon en EPSG:5367


class EliminadaEntrada(_Camel):
    eliminada: bool


class DivisionEntrada(_Camel):
    linea: dict[str, Any]               # GeoJSON LineString en EPSG:5367


class UnionEntrada(_Camel):
    copa_ids: list[str]


class OperacionSalida(_Camel):
    """Resultado de agregar, editar, dividir o unir. `operacionId` sirve para deshacerla."""
    operacion_id: str
    creadas: list[CopaSalida]
    reemplazadas: list[str]

    @classmethod
    def desde(cls, r: ResultadoOperacion) -> "OperacionSalida":
        return cls(operacion_id=r.operacion_id, creadas=[CopaSalida.desde(v) for v in r.creadas],
                   reemplazadas=r.reemplazadas)


class DeshacerSalida(_Camel):
    borradas: list[str]
    restauradas: list[str]
