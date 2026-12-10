"""Área de interés de un proyecto (RF-18): el denominador de la densidad del visor."""

from typing import Any

from fastapi import APIRouter, Depends
from shapely.geometry import mapping

from app.api.dependencias import obtener_area_interes
from app.api.esquemas_proyectos import RespuestaError, _Camel
from app.servicios.servicio_area_interes import AreaInteresVisor, ServicioAreaInteres

router = APIRouter(prefix="/api/proyectos", tags=["copas"])


class AreaInteresSalida(_Camel):
    """Contrato `AreaInteres` de frontend/src/shared/api/types.ts."""
    id: str
    proyecto_id: str
    geometria: dict[str, Any]       # GeoJSON Polygon en EPSG:5367
    area_ha: float

    @classmethod
    def desde(cls, a: AreaInteresVisor) -> "AreaInteresSalida":
        return cls(id=a.id, proyecto_id=a.proyecto_id, geometria=mapping(a.geometria),
                   area_ha=a.area_ha)


@router.get("/{id_proyecto}/area-interes", response_model=AreaInteresSalida,
            response_model_by_alias=True,
            responses={404: {"model": RespuestaError}, 422: {"model": RespuestaError}},
            summary="Área de interés del proyecto (EPSG:5367)",
            description="La parte del ortomosaico que tiene imagen, sin los bordes "
                        "transparentes o sin datos. `areaHa` se mide en el sistema de "
                        "referencia del ortomosaico. Se calcula la primera vez que se pide "
                        "(unos segundos) y queda guardada. 404 si no hay ortomosaico.")
def area_interes(id_proyecto: str,
                 servicio: ServicioAreaInteres = Depends(obtener_area_interes)):
    return AreaInteresSalida.desde(servicio.obtener(id_proyecto))
