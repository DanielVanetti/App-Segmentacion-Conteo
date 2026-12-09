"""
Catálogo de modelos: subir lo que sale de Colab (best.pt o el <exp>_run.zip), listar,
renombrar, elegir el predeterminado y retirar. Al lanzar una detección se elige uno.
"""

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile

from app.api.dependencias import obtener_modelos
from app.api.esquemas_modelos import CambiosModelo, ModeloSalida
from app.api.esquemas_proyectos import RespuestaError
from app.api.rutas_proyectos import PREFIJO
from app.servicios.servicio_modelos import ServicioModelos

router = APIRouter(prefix=f"{PREFIJO}/modelos", tags=["modelos"])
ERRORES = {c: {"model": RespuestaError} for c in (400, 404, 409, 413, 422)}


@router.get("", response_model=list[ModeloSalida], summary="Modelos registrados")
def listar(servicio: ServicioModelos = Depends(obtener_modelos)):
    return [ModeloSalida.desde(m) for m in servicio.listar()]


@router.post("", status_code=201, response_model=ModeloSalida, responses=ERRORES,
             summary="Subir un modelo entrenado",
             description="Acepta el `best.pt` de YOLO o el `<exp>_run.zip` que los cuadernos "
                         "dejan en Drive (`resultados/`): de YOLO se toma `weights/best.pt`; de "
                         "detectree2, `model_api.pth` + `config.yaml` + `clases.json`. El motor "
                         "se reconoce solo; si se envía `motor` y no coincide, 422. El modelo se "
                         "carga para validarlo y queda listo sin reiniciar. Un modelo de "
                         "detectree2 en un servidor sin detectron2 se registra como no disponible.")
async def subir(archivo: UploadFile = File(..., description=".zip o .pt"),
                nombre: str = Form(..., examples=["YOLOv8n final 8-dic"]),
                descripcion: str = Form(""),
                motor: str | None = Form(None, description="yolo | detectree2 (opcional)"),
                gsd_m: float | None = Form(None, alias="gsdM",
                                           description="m/px con que se entrenó (por defecto GSD_OBJETIVO)"),
                servicio: ServicioModelos = Depends(obtener_modelos)):
    try:
        m = await servicio.registrar(nombre, archivo, archivo.filename or "", descripcion,
                                     motor or None, gsd_m)
    finally:
        await archivo.close()
    return ModeloSalida.desde(m)


@router.get("/{id_modelo}", response_model=ModeloSalida, responses={404: ERRORES[404]},
            summary="Un modelo")
def obtener(id_modelo: str, servicio: ServicioModelos = Depends(obtener_modelos)):
    return ModeloSalida.desde(servicio.obtener(id_modelo))


@router.patch("/{id_modelo}", response_model=ModeloSalida, responses=ERRORES,
              summary="Renombrar, describir o marcar como predeterminado")
def actualizar(id_modelo: str, cambios: CambiosModelo,
               servicio: ServicioModelos = Depends(obtener_modelos)):
    return ModeloSalida.desde(servicio.actualizar(id_modelo, cambios.nombre, cambios.descripcion,
                                                  cambios.predeterminado))


@router.delete("/{id_modelo}", status_code=204, responses={404: ERRORES[404], 409: ERRORES[409]},
               summary="Retirar un modelo",
               description="Ya no se puede elegir, pero las ejecuciones hechas con él siguen "
                           "diciendo su nombre. 409 si una detección en curso lo usa.")
def retirar(id_modelo: str, servicio: ServicioModelos = Depends(obtener_modelos)):
    servicio.retirar(id_modelo)
    return Response(status_code=204)
