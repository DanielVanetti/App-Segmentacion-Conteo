"""Copas de un proyecto para el visor (RF-13) y sus correcciones (RF-19 a RF-22, DD-07)."""

from fastapi import APIRouter, Depends

from app.api.dependencias import obtener_copas, obtener_correcciones
from app.api.esquemas_copas import (CopaSalida, DeshacerSalida, DivisionEntrada,
                                    EliminadaEntrada, GeometriaEntrada, OperacionSalida,
                                    UnionEntrada)
from app.api.esquemas_proyectos import RespuestaError
from app.servicios.servicio_copas import ServicioCopas
from app.servicios.servicio_correcciones import ServicioCorrecciones

router = APIRouter(prefix="/api/proyectos", tags=["copas"])
ERRORES = {c: {"model": RespuestaError} for c in (404, 409, 422)}


@router.get("/{id_proyecto}/copas", response_model=list[CopaSalida],
            response_model_by_alias=True,
            responses={404: {"model": RespuestaError}},
            summary="Copas de la última detección completada (EPSG:5367)",
            description="Copas de la última detección completada sobre el ortomosaico actual, "
                        "con geometría y centroide en CRTM05 (EPSG:5367). Incluye todas las que "
                        "superan la confianza del modelo y las descartadas a mano "
                        "(`eliminada`); el filtro de confianza lo aplica el visor. No incluye "
                        "las reemplazadas por una corrección. Sin detección completada devuelve "
                        "una lista vacía.")
def listar_copas(id_proyecto: str, servicio: ServicioCopas = Depends(obtener_copas)):
    return [CopaSalida.desde(v) for v in servicio.listar(id_proyecto)]


@router.post("/{id_proyecto}/copas", status_code=201, response_model=OperacionSalida,
             response_model_by_alias=True, responses=ERRORES,
             summary="Agregar una copa trazada a mano (RF-20)",
             description="Polígono en EPSG:5367. La copa queda con `origen = manual`.")
def agregar_copa(id_proyecto: str, cuerpo: GeometriaEntrada,
                 servicio: ServicioCorrecciones = Depends(obtener_correcciones)):
    return OperacionSalida.desde(servicio.agregar(id_proyecto, cuerpo.geometria))


@router.post("/{id_proyecto}/copas/union", response_model=OperacionSalida,
             response_model_by_alias=True, responses=ERRORES,
             summary="Unir copas que fragmentaron un árbol (RF-21)",
             description="Si no se tocan, queda la envolvente convexa del conjunto.")
def unir_copas(id_proyecto: str, cuerpo: UnionEntrada,
               servicio: ServicioCorrecciones = Depends(obtener_correcciones)):
    return OperacionSalida.desde(servicio.unir(id_proyecto, cuerpo.copa_ids))


@router.post("/{id_proyecto}/copas/operaciones/{id_operacion}/deshacer",
             response_model=DeshacerSalida, response_model_by_alias=True, responses=ERRORES,
             summary="Deshacer una corrección",
             description="Borra las copas que creó y devuelve las que reemplazó. 409 si "
                         "después se corrigieron esas mismas copas.")
def deshacer(id_proyecto: str, id_operacion: str,
             servicio: ServicioCorrecciones = Depends(obtener_correcciones)):
    r = servicio.deshacer(id_proyecto, id_operacion)
    return DeshacerSalida(borradas=r.borradas, restauradas=r.restauradas)


@router.patch("/{id_proyecto}/copas/{id_copa}", response_model=CopaSalida,
              response_model_by_alias=True, responses=ERRORES,
              summary="Descartar o restaurar una copa (RF-19)",
              description="Borrado lógico: la copa se conserva marcada.")
def marcar_eliminada(id_proyecto: str, id_copa: str, cuerpo: EliminadaEntrada,
                     servicio: ServicioCorrecciones = Depends(obtener_correcciones)):
    return CopaSalida.desde(servicio.marcar_eliminada(id_proyecto, id_copa, cuerpo.eliminada))


@router.put("/{id_proyecto}/copas/{id_copa}/geometria", response_model=OperacionSalida,
            response_model_by_alias=True, responses=ERRORES,
            summary="Cambiar el contorno de una copa (RF-22)",
            description="Una copa automática pasa a `origen = corregido`.")
def editar_copa(id_proyecto: str, id_copa: str, cuerpo: GeometriaEntrada,
                servicio: ServicioCorrecciones = Depends(obtener_correcciones)):
    return OperacionSalida.desde(servicio.editar(id_proyecto, id_copa, cuerpo.geometria))


@router.post("/{id_proyecto}/copas/{id_copa}/division", response_model=OperacionSalida,
             response_model_by_alias=True, responses=ERRORES,
             summary="Dividir una copa con una línea de corte (RF-21)",
             description="La línea (EPSG:5367) debe atravesar la copa de lado a lado.")
def dividir_copa(id_proyecto: str, id_copa: str, cuerpo: DivisionEntrada,
                 servicio: ServicioCorrecciones = Depends(obtener_correcciones)):
    return OperacionSalida.desde(servicio.dividir(id_proyecto, id_copa, cuerpo.linea))
