"""
Lector para PNG/JPG (imágenes sin georreferencia).

Como la imagen no trae resolución, el usuario debe indicarla (`gsd`, metros por píxel). Si no la
indica, se intenta ESTIMAR con los metadatos de la foto (JPG de dron DJI: altura de vuelo en el XMP
+ focal + sensor; ver gsd_exif.py). Con ella la API reescala a la resolución del modelo y calcula
las áreas en m². Las coordenadas del resultado quedan en PÍXELES (no hay CRS).

Ojo: Pillow carga la imagen completa en memoria (no hay lectura por ventanas como en un
GeoTIFF). Por eso se rechazan imágenes de más de MAX_PIXELES.
"""

from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from app.adaptadores.lectores.gsd_exif import estimar_gsd
from app.dominio.errores import ImagenInvalida
from app.dominio.modelos import RELLENO, InfoImagen

MAX_PIXELES = 100_000_000   # ~300 MB como RGB de 8 bits


class LectorImagenSimple:
    def __init__(self, ruta: Path, gsd: float | None = None):
        self._nota: str | None = None
        try:
            img = Image.open(ruta)
            ancho, alto = img.size          # solo lee la cabecera
            if ancho * alto > MAX_PIXELES:
                raise ImagenInvalida(
                    f"La imagen es demasiado grande ({ancho}x{alto} px); el máximo es "
                    f"{MAX_PIXELES // 1_000_000} millones de píxeles. Use un GeoTIFF.")
            if gsd is None or gsd <= 0:
                # sin `gsd` del usuario: se intenta estimar con los metadatos (fotos de dron DJI)
                estimacion = estimar_gsd(Path(ruta), ancho, alto)
                if estimacion is None:
                    raise ImagenInvalida(
                        "Indique la resolución de la imagen en metros por píxel (campo `gsd`, "
                        "p. ej. 0.05). No se pudo estimar desde los metadatos: la imagen no trae "
                        "la altura de vuelo (XMP de DJI) ni la focal. Sin la resolución no se puede "
                        "reescalar ni calcular áreas.")
                gsd, self._nota = estimacion.gsd, estimacion.detalle
            self._gsd = float(gsd)
            # Fotos con orientación EXIF (p. ej. de un teléfono): se enderezan antes de procesar.
            # La resolución no cambia al girar, así que la estimación de arriba sigue sirviendo.
            img = ImageOps.exif_transpose(img)
            self._rgb, self._valido = self._a_rgb(img)
        except ImagenInvalida:
            raise
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
            raise ImagenInvalida("El archivo no es una imagen PNG/JPG válida") from e
        self._alto, self._ancho = self._rgb.shape[:2]

    @staticmethod
    def _a_rgb(img: Image.Image) -> tuple[np.ndarray, np.ndarray | None]:
        """RGB uint8 y máscara de píxeles con datos (None si todos tienen datos)."""
        valido = None
        if img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info:
            alfa = np.asarray(img.convert("RGBA"))[:, :, 3]
            valido = alfa > 0
        if img.mode.startswith("I") or img.mode == "F":      # 16/32 bits: se estira a 8 bits
            datos = np.asarray(img).astype(np.float32)
            lo, hi = np.percentile(datos, [2, 98])
            gris = np.clip((datos - lo) / max(hi - lo, 1.0) * 255, 0, 255).astype(np.uint8)
            return np.stack([gris] * 3, axis=-1), valido
        return np.asarray(img.convert("RGB")), valido

    # --- interfaz LectorImagen ---------------------------------------------
    def info(self) -> InfoImagen:
        return InfoImagen(ancho=self._ancho, alto=self._alto, bandas=3, crs=None, transform=None,
                          tam_pixel=(self._gsd, self._gsd), metros_por_unidad=1.0,
                          nota_resolucion=self._nota)

    def leer_ventana(self, x0: int, y0: int, ancho: int, alto: int,
                     salida: tuple[int, int] | None = None) -> np.ndarray | None:
        y1, x1 = min(y0 + alto, self._alto), min(x0 + ancho, self._ancho)
        if self._valido is not None and not self._valido[y0:y1, x0:x1].any():
            return None
        bloque = np.array(self._rgb[y0:y1, x0:x1])
        if self._valido is not None:
            bloque[~self._valido[y0:y1, x0:x1]] = RELLENO   # mismo gris que al entrenar
        if salida is not None:
            bloque = np.asarray(Image.fromarray(bloque).resize((salida[1], salida[0]), Image.BOX))
        return np.ascontiguousarray(bloque[:, :, ::-1])      # RGB -> BGR

    def leer_reducida(self, lado_max: int) -> np.ndarray:
        escala = min(1.0, lado_max / max(self._ancho, self._alto))
        tam = (max(1, int(self._ancho * escala)), max(1, int(self._alto * escala)))
        img = Image.fromarray(self._rgb)
        if tam != img.size:
            img = img.resize(tam, Image.BOX)
        return np.ascontiguousarray(np.asarray(img)[:, :, ::-1])

    def cerrar(self) -> None:
        self._rgb = None
        self._valido = None

    def __enter__(self) -> "LectorImagenSimple":
        return self

    def __exit__(self, *args) -> None:
        self.cerrar()
