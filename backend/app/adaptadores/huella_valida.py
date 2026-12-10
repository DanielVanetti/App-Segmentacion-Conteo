"""
Huella del ortomosaico: el contorno de los píxeles que tienen imagen.

Un ortomosaico de dron casi nunca llena su rectángulo: las esquinas y los bordes van
transparentes (banda alfa) o sin datos (nodata). La densidad (copas/ha) se divide entre lo
que de verdad se voló; con el rectángulo saldría más baja de lo real.

Se lee la máscara de validez reducida (lado máximo `LADO_MAX` px, usando las overviews del
TIFF si las tiene) y se vectoriza. Con 2048 px de lado, en una parcela de 600 m cada píxel
mide unos 30 cm: el error del contorno es despreciable frente al área total.
"""

from pathlib import Path

import numpy as np
from rasterio import open as abrir
from rasterio.features import shapes
from rasterio.transform import Affine
from shapely.geometry import MultiPolygon, Polygon, shape
from shapely.ops import unary_union

from app.dominio import errores
from app.dominio.modelos import Huella

LADO_MAX = 2048
FRACCION_MIN = 0.01    # partes y huecos menores al 1 % del total son ruido de la máscara


def _overview(ruta: Path, lado_max: int) -> dict:
    """La overview más chica que todavía tiene al menos `lado_max` px de lado."""
    with abrir(ruta) as src:
        lado = max(src.width, src.height)
        factores = src.overviews(1)
    utiles = [i for i, f in enumerate(factores) if lado / f >= lado_max]
    return {"overview_level": utiles[-1]} if utiles else {}


def _limpiar(g, area_total: float) -> Polygon | MultiPolygon:
    minimo = area_total * FRACCION_MIN
    partes = g.geoms if isinstance(g, MultiPolygon) else [g]
    limpias = [Polygon(p.exterior, [h for h in p.interiors if Polygon(h).area >= minimo])
               for p in partes if isinstance(p, Polygon) and p.area >= minimo]
    return limpias[0] if len(limpias) == 1 else MultiPolygon(limpias)


def calcular_huella(ruta: Path, lado_max: int = LADO_MAX) -> Huella:
    try:
        with abrir(ruta, **_overview(ruta, lado_max)) as src:
            if src.crs is None:
                raise errores.ImagenInvalida("El ortomosaico no tiene sistema de referencia.")
            escala = max(1.0, max(src.width, src.height) / lado_max)
            ancho, alto = max(1, round(src.width / escala)), max(1, round(src.height / escala))
            validos = src.dataset_mask(out_shape=(alto, ancho)) > 0
            transformacion = src.transform @ Affine.scale(src.width / ancho, src.height / alto)
            crs = src.crs
    except errores.ErrorDominio:
        raise
    except Exception as e:   # archivo dañado o ilegible
        raise errores.ImagenInvalida(f"No se pudo leer el ortomosaico: {e}") from e
    if not validos.any():
        raise errores.ImagenInvalida("El ortomosaico no tiene ningún píxel con imagen.")

    piezas = [shape(g) for g, _ in shapes(validos.astype(np.uint8), mask=validos,
                                           transform=transformacion)]
    huella = unary_union(piezas)
    paso = max(abs(transformacion.a), abs(transformacion.e))
    huella = _limpiar(huella.simplify(paso, preserve_topology=True).buffer(0), huella.area)

    if crs.is_projected:
        factor = crs.linear_units_factor[1]
        area = huella.area * factor * factor
    else:   # grados: se mide en CRTM05
        from app.adaptadores.reproyeccion import reproyectar
        area = reproyectar(huella, crs.to_string(), "EPSG:5367").area
    return Huella(geometria=huella, crs=crs.to_string(), area_m2=area)
