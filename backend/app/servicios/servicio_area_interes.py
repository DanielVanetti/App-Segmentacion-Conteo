"""
Área de interés de un proyecto (RF-18): la superficie sobre la que se mide la densidad.

Por ahora es la huella del ortomosaico: lo que de verdad cubre la imagen, sin los bordes
transparentes. Se calcula la primera vez que se pide y queda guardada junto al ortomosaico
(`area_interes_<id>.geojson`, en el CRS de origen). Cambiar el ortomosaico cambia el id, así
que la huella vieja no se reutiliza.

Pendiente: dejar que el usuario dibuje o suba su propia área (p. ej. la zona de QGIS).
"""

import json
import threading
from dataclasses import dataclass
from pathlib import Path

from shapely.geometry import Polygon, mapping, shape

from app.dominio import errores
from app.dominio.modelos import Huella, Ortomosaico
from app.dominio.puertos import ArchivosProyecto, CalculadorHuella, RepositorioProyectos
from app.servicios.servicio_copas import CRS_VISOR, Reproyector, _al_centimetro, poligono_mayor

M2_POR_HA = 10_000


@dataclass(frozen=True)
class AreaInteresVisor:
    id: str
    proyecto_id: str
    geometria: Polygon      # EPSG:5367
    area_ha: float          # medida en el CRS de origen (DD-04), como el área de las copas


class ServicioAreaInteres:
    def __init__(self, proyectos: RepositorioProyectos, archivos: ArchivosProyecto,
                 calcular_huella: CalculadorHuella, reproyectar: Reproyector):
        self.proyectos = proyectos
        self.archivos = archivos
        self.calcular_huella = calcular_huella
        self.reproyectar = reproyectar
        self._candado = threading.Lock()

    def obtener(self, id_proyecto: str) -> AreaInteresVisor:
        if self.proyectos.obtener(id_proyecto) is None:
            raise errores.ProyectoNoEncontrado("El proyecto solicitado no existe.")
        orto = self.proyectos.obtener_ortomosaico(id_proyecto)
        if orto is None:
            raise errores.OrtomosaicoNoEncontrado(
                "El proyecto no tiene ortomosaico: sin imagen no hay área de interés.")
        huella = self._huella(orto)
        g = self.reproyectar(huella.geometria, huella.crs, CRS_VISOR)
        poligono = poligono_mayor(g)
        if poligono is None:
            raise errores.ImagenInvalida("No se pudo calcular el contorno del ortomosaico.")
        return AreaInteresVisor(id=f"huella-{orto.id}", proyecto_id=id_proyecto,
                                geometria=_al_centimetro(poligono),
                                area_ha=round(huella.area_m2 / M2_POR_HA, 4))

    def _huella(self, orto: Ortomosaico) -> Huella:
        ruta = self.archivos.resolver(orto.ruta)
        guardada = ruta.with_name(f"area_interes_{orto.id}.geojson")
        with self._candado:
            if guardada.exists():
                return _leer(guardada)
            if not ruta.exists():
                raise errores.OrtomosaicoNoEncontrado(
                    "El archivo del ortomosaico ya no está en el servidor. Cárguelo de nuevo.")
            huella = self.calcular_huella(ruta)
            _escribir(guardada, huella)
            return huella


def _leer(ruta: Path) -> Huella:
    with open(ruta, encoding="utf-8") as f:
        d = json.load(f)
    return Huella(geometria=shape(d["geometria"]), crs=d["crs"], area_m2=d["areaM2"])


def _escribir(ruta: Path, h: Huella) -> None:
    temporal = ruta.with_suffix(".tmp")
    with open(temporal, "w", encoding="utf-8") as f:
        json.dump({"crs": h.crs, "areaM2": h.area_m2, "geometria": mapping(h.geometria)}, f)
    temporal.replace(ruta)
