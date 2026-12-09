"""Copas que cruzan el borde entre mosaicos: se cuentan una vez y enteras."""

import cv2
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box

from app.adaptadores.lectores.fabrica import abrir_lector
from app.dominio.modelos import Deteccion
from app.servicios.pipeline import segmentar_imagen
from app.servicios.teselado import rejilla
from app.servicios.union_mosaicos import DeteccionMosaico, esta_cortada, unir_entre_mosaicos

TAM_PIXEL = 0.1


class SegmentadorComponentes:
    """Como un modelo real: una detección por mancha blanca, recortada al mosaico."""
    nombres_clases = {0: "arbol"}

    def segmentar(self, imagen_bgr):
        blanco = (imagen_bgr[:, :, 0] == 255).astype(np.uint8)
        n, _, stats, _ = cv2.connectedComponentsWithStats(blanco)
        return [Deteccion(box(x, y, x + w, y + h), 0.9, "arbol")
                for x, y, w, h, _ in stats[1:n]]


def _raster(ruta, cuadros, ancho=2500, alto=1800):
    """`cuadros`: (x, y, lado) en píxeles."""
    datos = np.zeros((3, alto, ancho), dtype=np.uint8)
    for x, y, lado in cuadros:
        datos[:, y:y + lado, x:x + lado] = 255
    with rasterio.open(ruta, "w", driver="GTiff", width=ancho, height=alto, count=3,
                       dtype="uint8", crs="EPSG:5367",
                       transform=from_origin(470000, 1100000, TAM_PIXEL, TAM_PIXEL)) as d:
        d.write(datos)
    return ruta


def _copas(ruta, tesela=1024, traslape=192):
    with abrir_lector(ruta) as lector:
        return segmentar_imagen(lector, SegmentadorComponentes(), tesela, traslape)


# --- de punta a punta con el pipeline ------------------------------------------------
def test_copa_mas_grande_que_el_traslape_sale_entera(tmp_path):
    # Mosaicos en x: [0, 1024) y [832, 1856). La copa va de 700 a 1200: ningún mosaico la
    # ve entera. Antes salía en dos pedazos.
    copas = _copas(_raster(tmp_path / "a.tif", [(700, 300, 500)]))
    assert len(copas) == 1
    assert copas[0].poligono.area == pytest.approx((500 * TAM_PIXEL) ** 2, rel=0.01)


def test_copa_en_la_esquina_de_cuatro_mosaicos(tmp_path):
    ventanas = rejilla(2500, 1800, 1024, 192)
    assert len({(v.x0, v.y0) for v in ventanas}) >= 4
    copas = _copas(_raster(tmp_path / "b.tif", [(750, 700, 400)]))   # cruza x≈1000 y y≈1000
    assert len(copas) == 1
    assert copas[0].poligono.area == pytest.approx((400 * TAM_PIXEL) ** 2, rel=0.01)


def test_copa_chica_en_el_traslape_se_cuenta_una_vez(tmp_path):
    copas = _copas(_raster(tmp_path / "c.tif", [(900, 100, 40), (2000, 1000, 40)]))
    assert len(copas) == 2
    assert all(c.poligono.area == pytest.approx((40 * TAM_PIXEL) ** 2) for c in copas)


def test_copas_vecinas_a_cada_lado_del_corte_no_se_unen(tmp_path):
    # Dos copas separadas por 4 px justo en la franja del traslape.
    copas = _copas(_raster(tmp_path / "d.tif", [(850, 400, 70), (924, 400, 70)]))
    assert len(copas) == 2


def test_area_total_no_cuenta_dos_veces_el_traslape(tmp_path):
    cuadros = [(700, 300, 500), (750, 1100, 300), (100, 100, 50), (1700, 1500, 200)]
    copas = _copas(_raster(tmp_path / "e.tif", cuadros))
    assert len(copas) == 4
    esperado = sum((lado * TAM_PIXEL) ** 2 for _, _, lado in cuadros)
    assert sum(c.poligono.area for c in copas) == pytest.approx(esperado, rel=0.01)


# --- la regla sola -------------------------------------------------------------------
def _d(poligono, mosaico, cortada, confianza=0.8, en_nucleo=True):
    return DeteccionMosaico(poligono, confianza, "arbol", mosaico, cortada, en_nucleo)


def test_entera_gana_a_los_pedazos():
    entera = _d(box(900, 0, 1000, 100), mosaico=2, cortada=False, confianza=0.7)
    pedazo = _d(box(900, 0, 1024, 100).intersection(box(900, 0, 1000, 100)), 1, True, 0.9)
    [r] = unir_entre_mosaicos([pedazo, entera])
    assert r.poligono.equals(entera.poligono) and r.confianza == 0.7


def test_pedazos_se_unen_y_toman_la_mayor_confianza():
    a = _d(box(700, 0, 1024, 100), 1, True, 0.6)
    b = _d(box(832, 0, 1200, 100), 2, True, 0.9)
    [r] = unir_entre_mosaicos([a, b])
    assert r.poligono.equals(box(700, 0, 1200, 100)) and r.confianza == 0.9


def test_mismo_mosaico_no_se_une():
    a = _d(box(0, 0, 100, 100), 1, False)
    b = _d(box(50, 0, 150, 100), 1, False)
    assert len(unir_entre_mosaicos([a, b])) == 2


def test_solape_chico_entre_vecinas_no_las_une():
    a = _d(box(0, 0, 100, 100), 1, False)
    b = _d(box(90, 0, 190, 100), 2, False)          # 10 % del área
    assert len(unir_entre_mosaicos([a, b])) == 2


def test_astilla_sin_pareja_fuera_del_nucleo_se_descarta():
    # El vecino no vio el resto de la copa: la astilla de su franja no se cuenta...
    astilla = _d(box(1000, 0, 1023, 80), 1, cortada=True, en_nucleo=False)
    assert unir_entre_mosaicos([astilla]) == []
    # ...pero un pedazo cortado con el centroide en su núcleo sí (como antes).
    pedazo = _d(box(700, 0, 1023, 80), 1, cortada=True, en_nucleo=True)
    assert len(unir_entre_mosaicos([pedazo])) == 1
    # Y una copa entera en la franja que solo vio un mosaico tampoco se pierde.
    entera = _d(box(950, 0, 1000, 50), 1, cortada=False, en_nucleo=False)
    assert len(unir_entre_mosaicos([entera])) == 1


def test_borde_de_la_imagen_no_corta():
    # Toca el borde izquierdo de la imagen, no el de otro mosaico.
    assert not esta_cortada(box(0, 10, 50, 60), 0, 0, 1024, 1024, 2500, 1800, 3)
    assert esta_cortada(box(980, 10, 1023, 60), 0, 0, 1024, 1024, 2500, 1800, 3)
    assert esta_cortada(box(834, 10, 900, 60), 832, 0, 1024, 1024, 2500, 1800, 3)
    assert not esta_cortada(box(1400, 1700, 1500, 1800), 832, 776, 1024, 1024, 2500, 1800, 3)
