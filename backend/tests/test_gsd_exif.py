"""Estimación de la resolución de una foto de dron DJI a partir de sus metadatos."""

import numpy as np
import pytest
from PIL import Image

from app.adaptadores.lectores.gsd_exif import estimar_gsd
from app.adaptadores.lectores.lector_imagen_simple import LectorImagenSimple
from app.dominio.errores import ImagenInvalida

# DJI Zenmuse P1: sensor 35,9 mm, 8192 px de ancho, focal 35 mm. A 52 m da ≈ 0,0065 m/px.
SENSOR_MM, ANCHO_ORIG, ALTO_ORIG, FOCAL, ALTURA = 35.9, 8192, 5460, 35.0, 52.0
GSD_P1 = SENSOR_MM * ALTURA / (FOCAL * ANCHO_ORIG)


def _foto(ruta, ancho=820, alto=546, altura=ALTURA, focal=FOCAL, inclinacion=-90.0,
          con_sensor=True, focal_35=None, orig=(ANCHO_ORIG, ALTO_ORIG)):
    """JPG con el EXIF y el XMP que guarda un dron DJI (el XMP va como comentario: solo
    importa que esté en la cabecera)."""
    exif = Image.Exif()
    sub = exif.get_ifd(0x8769)
    if focal:
        sub[0x920A] = focal
    if con_sensor:
        sub[0xA20E] = ANCHO_ORIG / SENSOR_MM   # píxeles por mm del plano focal
        sub[0xA210] = 4                        # unidad: mm
    if focal_35:
        sub[0xA405] = focal_35
    if orig:
        sub[0xA002], sub[0xA003] = orig
    xmp = ""
    if altura is not None:
        xmp += f'drone-dji:RelativeAltitude="+{altura}" '
    if inclinacion is not None:
        xmp += f'drone-dji:GimbalPitchDegree="{inclinacion}"'
    Image.fromarray(np.full((alto, ancho, 3), 90, np.uint8)).save(
        ruta, exif=exif.tobytes(), comment=xmp.encode())
    return ruta


def test_estima_el_gsd_de_una_foto_reducida(tmp_path):
    # 820 px de ancho = la foto de 8192 px reducida 10 veces: cada píxel abarca 10 veces más
    e = estimar_gsd(_foto(tmp_path / "f.jpg"), 820, 546)
    assert e.gsd == pytest.approx(GSD_P1 * ANCHO_ORIG / 820, rel=1e-3)
    assert "reducida" in e.detalle


def test_foto_a_tamano_original(tmp_path):
    ruta = _foto(tmp_path / "f.jpg", ancho=819, alto=546, orig=(819, 546))
    e = estimar_gsd(ruta, 819, 546)
    # sin reducir: el sensor se calcula con los 819 px declarados, la resolución por píxel sube
    assert e.gsd == pytest.approx(SENSOR_MM * 819 / ANCHO_ORIG * ALTURA / (FOCAL * 819), rel=1e-3)
    assert "Ojo" not in e.detalle


def test_foto_recortada_avisa(tmp_path):
    e = estimar_gsd(_foto(tmp_path / "f.jpg", ancho=500, alto=500), 500, 500)
    assert "recortada" in e.detalle


def test_foto_oblicua_avisa(tmp_path):
    e = estimar_gsd(_foto(tmp_path / "f.jpg", inclinacion=-45.0), 820, 546)
    assert "oblicua" in e.detalle


def test_sensor_por_focal_equivalente(tmp_path):
    ruta = _foto(tmp_path / "f.jpg", con_sensor=False, focal_35=FOCAL * 36 / SENSOR_MM)
    assert estimar_gsd(ruta, 820, 546).gsd == pytest.approx(GSD_P1 * ANCHO_ORIG / 820, rel=1e-3)


@pytest.mark.parametrize("faltante", [{"altura": None}, {"focal": None},
                                      {"con_sensor": False}])
def test_sin_metadatos_no_estima(tmp_path, faltante):
    assert estimar_gsd(_foto(tmp_path / "f.jpg", **faltante), 820, 546) is None


def test_el_lector_usa_la_estimacion(tmp_path):
    with LectorImagenSimple(_foto(tmp_path / "f.jpg")) as lector:
        info = lector.info()
    assert info.tam_pixel[0] == pytest.approx(GSD_P1 * ANCHO_ORIG / 820, rel=1e-3)
    assert "estimada" in info.nota_resolucion


def test_el_gsd_del_usuario_manda(tmp_path):
    with LectorImagenSimple(_foto(tmp_path / "f.jpg"), gsd=0.05) as lector:
        info = lector.info()
    assert info.tam_pixel == (0.05, 0.05) and info.nota_resolucion is None


def test_png_sin_gsd_ni_metadatos_pide_la_resolucion(tmp_path):
    ruta = tmp_path / "f.png"
    Image.fromarray(np.zeros((10, 10, 3), np.uint8)).save(ruta)
    with pytest.raises(ImagenInvalida, match="gsd"):
        LectorImagenSimple(ruta)
