"""Copas de un proyecto para el visor (RF-13). Las correcciones (RF-19 a RF-22) llegan después."""

from fastapi import APIRouter, Depends

from app.api.dependencias import obtener_copas
from app.api.esquemas_copas import CopaSalida
from app.api.esquemas_proyectos import RespuestaError
from app.servicios.servicio_copas import ServicioCopas

router = APIRouter(prefix="/api/proyectos", tags=["copas"])


@router.get("/{id_proyecto}/copas", response_model=list[CopaSalida],
            response_model_by_alias=True,
            responses={404: {"model": RespuestaError}},
            summary="Copas de la última detección completada (EPSG:5367)",
            description="Copas de la última detección completada sobre el ortomosaico actual, "
                        "con geometría y centroide en CRTM05 (EPSG:5367). Incluye todas las que "
                        "superan la confianza del modelo: el filtro de confianza lo aplica el "
                        "visor. Sin detección completada devuelve una lista vacía.")
def listar_copas(id_proyecto: str, servicio: ServicioCopas = Depends(obtener_copas)):
    return [CopaSalida.desde(v) for v in servicio.listar(id_proyecto)]
