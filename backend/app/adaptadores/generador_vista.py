"""
Vista previa PNG: el ortomosaico reducido con el contorno de cada copa dibujado encima.
Lee la imagen ya reducida (nunca el ortomosaico completo en memoria).
"""

from pathlib import Path

from affine import Affine
from PIL import Image, ImageDraw

from app.dominio.modelos import Copa, InfoImagen
from app.dominio.puertos import LectorImagen

RELLENO = (255, 60, 60, 70)       # rojo translúcido
CONTORNO = (255, 235, 0, 255)     # amarillo


class GeneradorVistaPrevia:
    def __init__(self, lado_max: int = 3000):
        self.lado_max = lado_max

    def generar(self, lector: LectorImagen, copas: list[Copa], info: InfoImagen, ruta: Path) -> bool:
        bgr = lector.leer_reducida(self.lado_max)
        base = Image.fromarray(bgr[:, :, ::-1]).convert("RGBA")
        escala = base.width / info.ancho            # píxeles de la vista por píxel de la imagen

        # coordenadas del CRS -> píxel de la imagen original (si no hay CRS ya son píxeles)
        inversa = ~Affine(*info.transform) if info.transform is not None else None

        capa = Image.new("RGBA", base.size, (0, 0, 0, 0))
        dib = ImageDraw.Draw(capa)
        grosor = 2 if max(base.size) >= 1500 else 1
        for c in copas:
            if inversa is not None:
                puntos = [inversa @ (x, y) for x, y in c.poligono.exterior.coords]
            else:
                puntos = list(c.poligono.exterior.coords)
            puntos = [(px * escala, py * escala) for px, py in puntos]
            if len(puntos) < 3:
                continue
            dib.polygon(puntos, fill=RELLENO)
            dib.line(puntos + [puntos[0]], fill=CONTORNO, width=grosor)

        vista = Image.alpha_composite(base, capa).convert("RGB")
        try:
            from PIL import ImageFont
            fuente = ImageFont.load_default(size=max(14, max(base.size) // 60))
        except Exception:      # Pillow antiguo: fuente fija y pequeña
            fuente = None
        ImageDraw.Draw(vista).text((10, 10), f"{len(copas)} copas", fill=(255, 255, 255), font=fuente)
        temporal = ruta.with_suffix(".tmp")
        vista.save(temporal, format="PNG", optimize=True)
        temporal.replace(ruta)
        return True
