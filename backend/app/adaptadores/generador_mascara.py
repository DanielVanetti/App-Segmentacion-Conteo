"""
Máscara raster GeoTIFF: cada píxel vale el `id` de la copa (el mismo del GeoJSON) o 0 si es fondo.

Se escribe por bloques (no se arma la imagen entera en memoria) y a la resolución del modelo
(p. ej. 5 cm/px) en vez de la original, para que el archivo sea manejable. Queda georreferenciada,
así que en QGIS se superpone exacta al ortomosaico.
"""

from pathlib import Path

import rasterio
from affine import Affine
from rasterio.features import rasterize
from rasterio.windows import Window, transform as transformar_ventana
from shapely.geometry import box
from shapely.strtree import STRtree

from app.dominio.escala import factor_escala
from app.dominio.modelos import Copa, InfoImagen
from app.dominio.puertos import LectorImagen

BLOQUE = 2048  # píxeles de la máscara que se procesan de una vez


class GeneradorMascara:
    def __init__(self, gsd_objetivo: float = 0.0):
        self.gsd_objetivo = gsd_objetivo

    def generar(self, lector: LectorImagen, copas: list[Copa], info: InfoImagen, ruta: Path) -> bool:
        if info.crs is None or info.transform is None:
            return False                        # sin georreferencia no hay máscara que superponer

        k = max(1, round(factor_escala(info, self.gsd_objetivo)))   # píxeles originales por píxel de máscara
        ancho, alto = -(-info.ancho // k), -(-info.alto // k)
        transform = Affine(*info.transform) @ Affine.scale(k)
        dtype = "uint16" if len(copas) < 65535 else "uint32"

        formas = [(c.poligono, i) for i, c in enumerate(copas, start=1)]
        arbol = STRtree([g for g, _ in formas]) if formas else None

        temporal = ruta.with_suffix(".tmp")
        perfil = dict(driver="GTiff", width=ancho, height=alto, count=1, dtype=dtype, crs=info.crs,
                      transform=transform, tiled=True, blockxsize=256, blockysize=256,
                      compress="deflate", nodata=0, sparse_ok=True)
        with rasterio.open(temporal, "w", **perfil) as dst:
            for y0 in range(0, alto, BLOQUE):
                for x0 in range(0, ancho, BLOQUE):
                    w, h = min(BLOQUE, ancho - x0), min(BLOQUE, alto - y0)
                    ventana = Window(x0, y0, w, h)
                    t_vent = transformar_ventana(ventana, transform)
                    if arbol is None:
                        continue
                    x_a, y_a = t_vent @ (0, 0)
                    x_b, y_b = t_vent @ (w, h)
                    cercanas = arbol.query(box(min(x_a, x_b), min(y_a, y_b), max(x_a, x_b), max(y_a, y_b)))
                    if len(cercanas) == 0:
                        continue                # bloque vacío: queda en 0 (sparse)
                    bloque = rasterize([formas[j] for j in cercanas], out_shape=(h, w),
                                       transform=t_vent, fill=0, dtype=dtype)
                    dst.write(bloque, 1, window=ventana)
        temporal.replace(ruta)
        return True
