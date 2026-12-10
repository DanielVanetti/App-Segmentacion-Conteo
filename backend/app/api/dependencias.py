"""Inyección de dependencias de FastAPI: las rutas piden el servicio, no lo crean."""

from fastapi import Request

from app.contenedor import Contenedor
from app.servicios.servicio_area_interes import ServicioAreaInteres
from app.servicios.servicio_copas import ServicioCopas
from app.servicios.servicio_correcciones import ServicioCorrecciones
from app.servicios.servicio_ejecuciones import ServicioEjecuciones
from app.servicios.servicio_modelos import ServicioModelos
from app.servicios.servicio_proyectos import ServicioProyectos
from app.servicios.servicio_trabajos import ServicioTrabajos


def obtener_contenedor(request: Request) -> Contenedor:
    return request.app.state.contenedor


def obtener_servicio(request: Request) -> ServicioTrabajos:
    return request.app.state.contenedor.servicio


def obtener_proyectos(request: Request) -> ServicioProyectos:
    return request.app.state.contenedor.proyectos


def obtener_ejecuciones(request: Request) -> ServicioEjecuciones:
    return request.app.state.contenedor.ejecuciones


def obtener_modelos(request: Request) -> ServicioModelos:
    return request.app.state.contenedor.modelos


def obtener_copas(request: Request) -> ServicioCopas:
    return request.app.state.contenedor.copas


def obtener_correcciones(request: Request) -> ServicioCorrecciones:
    return request.app.state.contenedor.correcciones


def obtener_area_interes(request: Request) -> ServicioAreaInteres:
    return request.app.state.contenedor.area_interes
