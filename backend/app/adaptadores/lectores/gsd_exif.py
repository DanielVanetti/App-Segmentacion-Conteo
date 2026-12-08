"""
Estimación de la resolución (GSD, m/px) de una foto de dron a partir de sus metadatos.

    GSD = ancho_del_sensor × altura_de_vuelo / (distancia_focal × ancho_en_píxeles)

Sirve para fotos sueltas (JPG) de drones DJI, que guardan la altura de vuelo en el XMP
(`RelativeAltitude`, sobre el punto de despegue). Es una ESTIMACIÓN: supone terreno plano al
nivel del despegue y foto casi vertical. Si el usuario indica `gsd`, ese valor manda.
"""

import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

LEER_BYTES = 262_144           # el XMP está en la cabecera del JPG
ANCHO_FOTOGRAMA_MM = 36.0      # ancho de un fotograma "35 mm" (para la focal equivalente)
UNIDAD_MM = {2: 25.4, 3: 10.0, 4: 1.0, 5: 0.001}   # unidades de FocalPlaneResolution -> mm
TOL_VERTICAL = 15.0            # grados respecto a -90° (cámara mirando hacia abajo)
TOL_ASPECTO = 0.01

_TAG_FOCAL, _TAG_FOCAL_35 = 0x920A, 0xA405
_TAG_RES_X, _TAG_UNIDAD = 0xA20E, 0xA210
_TAG_ANCHO_ORIG, _TAG_ALTO_ORIG = 0xA002, 0xA003     # PixelXDimension / PixelYDimension
_IFD_EXIF = 0x8769


@dataclass(frozen=True)
class EstimacionGSD:
    gsd: float            # m/px
    detalle: str          # texto para mostrar al usuario (incluye advertencias)


def _xmp(ruta: Path, nombre: str) -> float | None:
    with open(ruta, "rb") as f:
        cabecera = f.read(LEER_BYTES)
    m = re.search(rb'(?:drone-dji:)?' + nombre.encode() + rb'\s*=\s*"([^"]+)"', cabecera)
    if m is None:
        m = re.search(rb'<(?:drone-dji:)?' + nombre.encode() + rb'>([^<]+)<', cabecera)
    try:
        return float(m.group(1)) if m else None
    except ValueError:
        return None


def estimar_gsd(ruta: Path, ancho_px: int, alto_px: int) -> EstimacionGSD | None:
    """Devuelve la estimación, o None si la imagen no trae los datos necesarios."""
    try:
        with Image.open(ruta) as img:
            exif = img.getexif()
            sub = exif.get_ifd(_IFD_EXIF)
    except Exception:
        return None

    altura = _xmp(ruta, "RelativeAltitude")
    focal = _numero(sub.get(_TAG_FOCAL))
    if altura is None or altura <= 0 or not focal:
        return None

    ancho_orig = _numero(sub.get(_TAG_ANCHO_ORIG)) or ancho_px   # píxeles de la foto original
    alto_orig = _numero(sub.get(_TAG_ALTO_ORIG)) or alto_px

    # ancho del sensor (mm): primero por la resolución del plano focal, si no por la focal equivalente
    sensor_mm = None
    res_x, unidad = _numero(sub.get(_TAG_RES_X)), UNIDAD_MM.get(sub.get(_TAG_UNIDAD))
    if res_x and unidad:
        sensor_mm = ancho_orig / res_x * unidad
    if sensor_mm is None:
        focal_35 = _numero(sub.get(_TAG_FOCAL_35))
        if focal_35:
            sensor_mm = ANCHO_FOTOGRAMA_MM * focal / focal_35
    if sensor_mm is None:
        return None

    gsd = sensor_mm * altura / (focal * ancho_orig)       # m/px de la foto original
    avisos = []

    # ¿la imagen fue reducida o recortada respecto a la original?
    if (ancho_px, alto_px) != (round(ancho_orig), round(alto_orig)):
        mismo_aspecto = abs(ancho_px / alto_px - ancho_orig / alto_orig) / (ancho_orig / alto_orig) < TOL_ASPECTO
        if mismo_aspecto:
            gsd *= ancho_orig / ancho_px                   # reducida: cada píxel abarca más terreno
            avisos.append(f"la imagen está reducida respecto a la original ({round(ancho_orig)} px de ancho)")
        else:
            avisos.append("la imagen parece recortada: se asume que no fue reducida")

    inclinacion = _xmp(ruta, "GimbalPitchDegree")
    if inclinacion is not None and abs(inclinacion + 90) > TOL_VERTICAL:
        avisos.append(f"la foto es oblicua (cámara a {inclinacion:.0f}°): la resolución cambia dentro "
                      "de la imagen y la estimación no es fiable")

    detalle = (f"Resolución estimada de los metadatos: {gsd:.4f} m/px (altura {altura:.1f} m, focal "
               f"{focal:g} mm, sensor {sensor_mm:.1f} mm). Es aproximada: supone terreno plano "
               "al nivel del despegue.")
    if avisos:
        detalle += " Ojo: " + "; ".join(avisos) + "."
    return EstimacionGSD(gsd, detalle)


def _numero(valor) -> float | None:
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None
