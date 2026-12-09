"""
Imagen de fondo del visor: el ortomosaico reproyectado a EPSG:5367 y reducido.

El visor (OpenLayers, `ImageStatic`) necesita una imagen que el navegador sepa dibujar,
en CRTM05 y que calce exactamente con la envolvente que ya publica la API
(`extension`). Un GeoTIFF de cientos de MB en otro CRS no sirve para eso. Lo que queda
fuera del ortomosaico va transparente.

Pendiente (Fase 3 del front): servir un COG y leerlo por rangos con la fuente GeoTIFF de
OpenLayers, para ver la resolución completa al acercarse.
"""

from pathlib import Path

import numpy as np
from PIL import Image
from rasterio import open as abrir
from rasterio.enums import ColorInterp, Resampling
from rasterio.transform import from_bounds
from rasterio.vrt import WarpedVRT

from app.dominio.modelos import Extension

LADO_MAX = 4096
CALIDAD_WEBP = 85


def _a_8_bits(bandas: np.ndarray, validos: np.ndarray) -> np.ndarray:
    if bandas.dtype == np.uint8:
        return bandas
    datos = bandas[:, validos] if validos.any() else bandas.reshape(bandas.shape[0], -1)
    bajo, alto = np.percentile(datos, 2), np.percentile(datos, 98)
    escala = 255.0 / max(alto - bajo, 1e-9)
    return np.clip((bandas.astype(np.float32) - bajo) * escala, 0, 255).astype(np.uint8)


def _overview(ruta: Path, paso: float) -> dict:
    """Abre la reducción interna (overview) más chica que todavía tiene la resolución
    pedida. Sin esto GDAL lee el archivo completo: 40 s en vez de unos pocos."""
    with abrir(ruta) as src:
        factores = src.overviews(1)
        tam = abs(src.transform.a) * (src.crs.linear_units_factor[1] if src.crs and
                                      src.crs.is_projected else 1)
        if not factores or not src.crs or not src.crs.is_projected:
            return {}
    utiles = [i for i, f in enumerate(factores) if tam * f <= paso * 1.25]
    return {"overview_level": utiles[-1]} if utiles else {}


def generar_fondo(ruta_orto: Path, extension: Extension, destino: Path,
                  lado_max: int = LADO_MAX) -> None:
    ancho_m = extension.max_x - extension.min_x
    alto_m = extension.max_y - extension.min_y
    paso = max(ancho_m, alto_m) / lado_max
    ancho, alto = max(1, round(ancho_m / paso)), max(1, round(alto_m / paso))
    transformacion = from_bounds(extension.min_x, extension.min_y, extension.max_x,
                                 extension.max_y, ancho, alto)
    with abrir(ruta_orto, **_overview(ruta_orto, paso)) as src:
        # Sin banda alfa ni nodata, lo de afuera saldría negro: se pide un alfa al warp.
        agregar_alfa = ColorInterp.alpha not in src.colorinterp and src.nodata is None
        with WarpedVRT(src, crs="EPSG:5367", transform=transformacion, width=ancho,
                       height=alto, resampling=Resampling.bilinear,
                       add_alpha=agregar_alfa) as vrt:
            bandas = vrt.read(indexes=[1, 2, 3] if src.count >= 3 else [1, 1, 1])
            mascara = vrt.dataset_mask()
    rgb = _a_8_bits(bandas, mascara > 0)
    imagen = np.dstack([rgb[0], rgb[1], rgb[2], mascara])
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_suffix(".tmp")
    Image.fromarray(imagen, "RGBA").save(temporal, "WEBP", quality=CALIDAD_WEBP, method=0)
    temporal.replace(destino)   # se publica completo o no se publica
