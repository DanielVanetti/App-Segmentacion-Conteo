"""Cambio de sistema de referencia de una geometría (GDAL, vía rasterio)."""

from rasterio.warp import transform_geom
from shapely.geometry import mapping, shape
from shapely.geometry.base import BaseGeometry


def reproyectar(geometria: BaseGeometry, origen: str, destino: str) -> BaseGeometry:
    if origen.upper() == destino.upper():
        return geometria
    return shape(transform_geom(origen, destino, mapping(geometria)))
