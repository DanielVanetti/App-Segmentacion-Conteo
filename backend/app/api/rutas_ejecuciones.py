"""
Endpoints de las ejecuciones de detección (RF-06 a RF-12), bajo cada proyecto. En el
frontend se llaman "trabajos" (`/api/proyectos/{id}/trabajos`).

La API no procesa: deja la ejecución en la cola y responde 202. El avance se consulta
por sondeo con GET.
"""

from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from app.api.dependencias import obtener_ejecuciones
from app.api.esquemas_ejecuciones import LanzarInferencia, TrabajoInferenciaSalida
from app.api.esquemas_proyectos import RespuestaError
from app.api.rutas_proyectos import PREFIJO
from app.servicios.servicio_ejecuciones import ServicioEjecuciones

router = APIRouter(prefix=f"{PREFIJO}/proyectos/{{id_proyecto}}/trabajos", tags=["ejecuciones"])
ERRORES = {c: {"model": RespuestaError} for c in (404, 409, 422)}


def _salida(e, servicio: ServicioEjecuciones,
            modelos: dict | None = None) -> TrabajoInferenciaSalida:
    url = f"{PREFIJO}/proyectos/{e.proyecto_id}/trabajos/{e.id}/resultado"
    if modelos is None:
        modelos = servicio.modelos_por_id()
    return TrabajoInferenciaSalida.desde(e, url, modelos.get(e.modelo_id))


@router.post("", status_code=202, response_model=TrabajoInferenciaSalida, responses=ERRORES,
             summary="Lanzar la detección de copas",
             description="Deja la ejecución en cola y responde de inmediato. `modeloId` elige "
                         "el modelo (sin él, el predeterminado). 404 si el modelo no existe; "
                         "409 si no se puede usar en este servidor, si el proyecto no tiene "
                         "ortomosaico o si ya tiene una detección en curso.")
def lanzar(id_proyecto: str, parametros: LanzarInferencia | None = None,
           servicio: ServicioEjecuciones = Depends(obtener_ejecuciones)):
    parametros = parametros or LanzarInferencia()
    return _salida(servicio.lanzar(id_proyecto, parametros.a_dominio(), parametros.modelo_id),
                   servicio)


@router.get("", response_model=list[TrabajoInferenciaSalida], responses={404: ERRORES[404]},
            summary="Historial de ejecuciones del proyecto (la más reciente primero)")
def listar(id_proyecto: str, servicio: ServicioEjecuciones = Depends(obtener_ejecuciones)):
    modelos = servicio.modelos_por_id()
    return [_salida(e, servicio, modelos) for e in servicio.listar(id_proyecto)]


@router.get("/{id_trabajo}", response_model=TrabajoInferenciaSalida,
            responses={404: ERRORES[404]}, summary="Estado y avance de una ejecución")
def obtener(id_proyecto: str, id_trabajo: str,
            servicio: ServicioEjecuciones = Depends(obtener_ejecuciones)):
    return _salida(servicio.obtener(id_proyecto, id_trabajo), servicio)


@router.post("/{id_trabajo}/cancelacion", response_model=TrabajoInferenciaSalida,
             responses={404: ERRORES[404]}, summary="Cancelar una ejecución",
             description="Si está en cola se cancela al instante. Si se está ejecutando, se "
                         "detiene al terminar el mosaico en curso: `cancelacionSolicitada` "
                         "pasa a true y el estado cambia a `cancelado` poco después.")
def cancelar(id_proyecto: str, id_trabajo: str,
             servicio: ServicioEjecuciones = Depends(obtener_ejecuciones)):
    return _salida(servicio.cancelar(id_proyecto, id_trabajo), servicio)


@router.get("/{id_trabajo}/resultado", response_class=FileResponse,
            responses={404: ERRORES[404], 409: ERRORES[409],
                       200: {"content": {"application/geo+json": {}}}},
            summary="Descargar las copas detectadas (GeoJSON, EPSG:4326)")
def resultado(id_proyecto: str, id_trabajo: str,
              servicio: ServicioEjecuciones = Depends(obtener_ejecuciones)):
    ruta: Path = servicio.ruta_resultado(id_proyecto, id_trabajo)
    return FileResponse(ruta, media_type="application/geo+json",
                        filename=f"copas_{id_trabajo[:8]}.geojson")


@router.get("/{id_trabajo}/vista", response_class=FileResponse,
            responses={404: ERRORES[404], 409: ERRORES[409], 200: {"content": {"image/png": {}}}},
            summary="Vista previa PNG: el ortomosaico reducido con las copas dibujadas")
def vista(id_proyecto: str, id_trabajo: str,
          servicio: ServicioEjecuciones = Depends(obtener_ejecuciones)):
    ruta = servicio.ruta_salida(id_proyecto, id_trabajo, "vista")
    return FileResponse(ruta, media_type="image/png", filename=f"vista_{id_trabajo[:8]}.png")


@router.get("/{id_trabajo}/mascara", response_class=FileResponse,
            responses={404: ERRORES[404], 409: ERRORES[409], 200: {"content": {"image/tiff": {}}}},
            summary="Máscara GeoTIFF: el id de cada copa en sus píxeles (0 = fondo)",
            description="Mismo CRS que el ortomosaico, a la resolución del modelo. Los ids "
                        "coinciden con los del GeoJSON.")
def mascara(id_proyecto: str, id_trabajo: str,
            servicio: ServicioEjecuciones = Depends(obtener_ejecuciones)):
    ruta = servicio.ruta_salida(id_proyecto, id_trabajo, "mascara")
    return FileResponse(ruta, media_type="image/tiff", filename=f"mascara_{id_trabajo[:8]}.tif")
