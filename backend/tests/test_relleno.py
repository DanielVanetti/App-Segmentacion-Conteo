"""El relleno de la API es el mismo gris (114) que usa hacer_teselas_multi.py al entrenar."""

import numpy as np
import rasterio
from rasterio.transform import from_origin

from app.adaptadores.lectores.fabrica import abrir_lector
from app.dominio.modelos import RELLENO
from app.servicios.pipeline import _rellenar


def test_borde_del_ultimo_mosaico_es_gris():
    imagen = np.full((10, 20, 3), 200, dtype=np.uint8)
    lienzo = _rellenar(imagen, 32)
    assert lienzo.shape == (32, 32, 3)
    assert (lienzo[:10, :20] == 200).all()
    assert (lienzo[10:, :] == RELLENO).all() and (lienzo[:, 20:] == RELLENO).all()


def test_pixeles_sin_datos_son_grises(tmp_path):
    ruta = tmp_path / "con_hueco.tif"
    datos = np.full((3, 64, 64), 200, dtype=np.uint8)
    datos[:, :, :32] = 0                       # mitad izquierda sin datos (nodata = 0)
    with rasterio.open(ruta, "w", driver="GTiff", width=64, height=64, count=3, dtype="uint8",
                       crs="EPSG:5367", transform=from_origin(360000, 1150000, 0.05, 0.05),
                       nodata=0) as d:
        d.write(datos)
    with abrir_lector(ruta) as lector:
        bgr = lector.leer_ventana(0, 0, 64, 64)
    assert (bgr[:, :32] == RELLENO).all() and (bgr[:, 32:] == 200).all()
