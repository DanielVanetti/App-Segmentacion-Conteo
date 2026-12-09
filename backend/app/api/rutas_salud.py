from fastapi import APIRouter, Depends

from app.api.dependencias import obtener_contenedor
from app.api.esquemas import ModeloSalud, SaludSalida
from app.contenedor import Contenedor

router = APIRouter(tags=["salud"])


@router.get("/salud", response_model=SaludSalida, summary="¿La API y los modelos están listos?")
def salud(contenedor: Contenedor = Depends(obtener_contenedor)):
    cfg, servicio = contenedor.config, contenedor.servicio
    modelos = contenedor.modelos.listar()
    predeterminado = next((m for m in modelos if m.modelo.predeterminado), None)
    return SaludSalida(
        ok=True,
        modelo=predeterminado.modelo.nombre if predeterminado else "",
        clases=servicio.segmentador.nombres_clases,
        tesela=cfg.tesela,
        traslape=cfg.traslape,
        imgsz=cfg.imgsz,
        formatos=sorted(servicio.extensiones),
        clases_contadas=getattr(servicio.segmentador, "clases_activas",
                                list(servicio.segmentador.nombres_clases.values())),
        gsd_objetivo=cfg.gsd_objetivo,
        persistencia=contenedor.persistencia,
        salidas_extra=sorted(servicio.generadores),
        modelos=[ModeloSalud(id=m.modelo.id, nombre=m.modelo.nombre, motor=m.modelo.motor.value,
                             predeterminado=m.modelo.predeterminado, disponible=m.disponible,
                             motivo=m.motivo) for m in modelos],
    )
