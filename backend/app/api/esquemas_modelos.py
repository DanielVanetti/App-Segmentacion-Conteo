"""Esquemas del catálogo de modelos (contrato `Modelo` en frontend/src/shared/api/types.ts)."""

from typing import Literal

from pydantic import Field

from app.api.esquemas_proyectos import _Camel
from app.servicios.servicio_modelos import ModeloConEstado

MotorModelo = Literal["yolo", "detectree2"]


class ModeloSalida(_Camel):
    id: str
    nombre: str
    descripcion: str
    motor: MotorModelo
    clases: list[str] = Field(description="Clases del modelo, en orden de id.")
    clases_contadas: list[str] = Field(description="Las que se detectan y cuentan (CLASES).")
    tam_entrada_px: int | None = Field(description="Lado de las teselas con que se entrenó.")
    gsd_m: float | None = Field(description="Resolución (m/px) con que se entrenó.")
    archivo_origen: str
    tamano_bytes: int
    predeterminado: bool
    disponible: bool = Field(description="Si se puede usar en este servidor.")
    motivo: str | None = Field(description="Por qué no está disponible.")
    creado_en: str

    @classmethod
    def desde(cls, e: ModeloConEstado) -> "ModeloSalida":
        m = e.modelo
        return cls(id=m.id, nombre=m.nombre, descripcion=m.descripcion, motor=m.motor.value,
                   clases=[m.clases[i] for i in sorted(m.clases)],
                   clases_contadas=e.clases_activas, tam_entrada_px=m.tam_entrada_px,
                   gsd_m=m.gsd_m, archivo_origen=m.archivo_origen, tamano_bytes=m.tamano_bytes,
                   predeterminado=m.predeterminado, disponible=e.disponible, motivo=e.motivo,
                   creado_en=m.creado_en)


class CambiosModelo(_Camel):
    nombre: str | None = None
    descripcion: str | None = None
    predeterminado: bool | None = Field(None, description="true = usarlo cuando no se elige modelo.")


class ModeloResumen(_Camel):
    """El modelo con que se hizo una ejecución."""
    id: str
    nombre: str
    motor: MotorModelo
