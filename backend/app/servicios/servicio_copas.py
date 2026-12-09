"""
Copas de un proyecto para el visor (RF-13 a RF-22).

Se guardan en el CRS del ortomosaico (DD-04) y se entregan en EPSG:5367, que es el sistema
del visor (frontend: todo se calcula en CRTM05). El proyecto muestra las copas de su última
detección completada sobre el ortomosaico actual.
"""

import json
import logging
import math
import threading
import uuid
from dataclasses import dataclass
from typing import Callable

import numpy as np
import shapely
from shapely.geometry import Polygon, shape
from shapely.geometry.base import BaseGeometry

from app.dominio import errores
from app.dominio.modelos import CopaGuardada, Ejecucion, EstadoEjecucion, Ortomosaico
from app.dominio.puertos import (ArchivosProyecto, RepositorioCopas, RepositorioEjecuciones,
                                 RepositorioProyectos)

log = logging.getLogger(__name__)

CRS_VISOR = "EPSG:5367"
Reproyector = Callable[[BaseGeometry, str, str], BaseGeometry]


@dataclass(frozen=True)
class CopaVisor:
    """Una copa lista para el visor: geometría y centroide en EPSG:5367."""
    copa: CopaGuardada
    geometria: Polygon
    centroide: tuple[float, float]
    area_m2: float
    diametro_m: float      # diámetro de círculo equivalente, 2·√(A/π)


def poligono_mayor(g: BaseGeometry) -> Polygon | None:
    """El visor trabaja con polígonos simples: de una geometría múltiple queda la parte
    más grande (las demás son astillas que deja make_valid)."""
    if isinstance(g, Polygon):
        return g if not g.is_empty else None
    partes = [p for p in getattr(g, "geoms", []) if isinstance(p, Polygon) and not p.is_empty]
    if not partes:
        partes = [q for p in getattr(g, "geoms", []) for q in getattr(p, "geoms", [])
                  if isinstance(q, Polygon)]
    return max(partes, key=lambda p: p.area) if partes else None


def _al_centimetro(g: Polygon) -> Polygon:
    return shapely.transform(g, lambda c: np.round(c, 2))


class ServicioCopas:
    def __init__(self, copas: RepositorioCopas, ejecuciones: RepositorioEjecuciones,
                 proyectos: RepositorioProyectos, archivos: ArchivosProyecto,
                 reproyectar: Reproyector):
        self.copas = copas
        self.ejecuciones = ejecuciones
        self.proyectos = proyectos
        self.archivos = archivos
        self.reproyectar = reproyectar
        self._candado = threading.Lock()   # para no importar dos veces el mismo GeoJSON

    def listar(self, id_proyecto: str) -> list[CopaVisor]:
        if self.proyectos.obtener(id_proyecto) is None:
            raise errores.ProyectoNoEncontrado("El proyecto solicitado no existe.")
        orto = self.proyectos.obtener_ortomosaico(id_proyecto)
        if orto is None:
            return []
        ejecucion = self.ultima_completada(id_proyecto, orto)
        if ejecucion is None:
            return []
        copas = self.copas.listar(ejecucion.id)
        if not copas and ejecucion.copas_guardadas:
            copas = self._importar_geojson(ejecucion, orto)
        return [v for v in (self._para_visor(c) for c in copas) if v is not None]

    def ultima_completada(self, id_proyecto: str, orto: Ortomosaico) -> Ejecucion | None:
        """Una detección hecha sobre un ortomosaico anterior ya no es resultado del proyecto."""
        return next((e for e in self.ejecuciones.listar(id_proyecto)
                     if e.estado == EstadoEjecucion.COMPLETADO and e.ortomosaico_id == orto.id),
                    None)

    def _para_visor(self, c: CopaGuardada) -> CopaVisor | None:
        g = self.reproyectar(c.geometria, c.crs, CRS_VISOR) if c.crs else c.geometria
        poligono = poligono_mayor(g)
        if poligono is None:
            return None
        poligono = _al_centimetro(poligono)
        area = c.area_m2 if c.area_m2 is not None else poligono.area
        centro = poligono.centroid
        return CopaVisor(copa=c, geometria=poligono,
                         centroide=(round(centro.x, 2), round(centro.y, 2)),
                         area_m2=round(area, 2),
                         diametro_m=round(2 * math.sqrt(area / math.pi), 2))

    def _importar_geojson(self, e: Ejecucion, orto: Ortomosaico) -> list[CopaGuardada]:
        """Ejecuciones anteriores a la tabla `copa` (migración 0004): sus copas se leen una
        vez del GeoJSON (EPSG:4326) y se guardan en el CRS del ortomosaico."""
        with self._candado:
            ya = self.copas.listar(e.id)
            if ya:
                return ya
            ruta = self.archivos.ruta_resultado(e.proyecto_id, e.id)
            if not ruta.exists():
                return []
            crs = orto.metadatos.crs
            with open(ruta, encoding="utf-8") as f:
                datos = json.load(f)
            copas = []
            for n, feat in enumerate(datos.get("features", []), start=1):
                props = feat.get("properties") or {}
                g = shape(feat["geometry"])
                if crs:
                    g = self.reproyectar(g, "EPSG:4326", crs)
                copas.append(CopaGuardada(
                    id=str(uuid.uuid4()), proyecto_id=e.proyecto_id, ejecucion_id=e.id,
                    numero=int(props.get("id") or n), geometria=g, crs=crs,
                    clase=str(props.get("clase") or ""), confianza=props.get("confianza"),
                    area_m2=props.get("area_m2")))
            self.copas.guardar(copas)
            log.info("Ejecución %s: %d copas importadas del GeoJSON.", e.id, len(copas))
            return copas
