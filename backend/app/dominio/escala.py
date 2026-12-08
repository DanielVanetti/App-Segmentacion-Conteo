"""Relación entre la resolución de la imagen y la resolución con que se entrenó el modelo."""

import logging

from app.dominio.modelos import InfoImagen

log = logging.getLogger(__name__)

TOLERANCIA_ESCALA = 1.02  # por debajo de este factor no se reescala


def factor_escala(info: InfoImagen, gsd_objetivo: float) -> float:
    """Cuántos píxeles de la imagen original caben en 1 px del modelo.

    1.0 = no se reescala. Un valor mayor que 1 significa que la imagen es más fina que la
    resolución del modelo y se reduce. No se amplía nunca una imagen más gruesa.
    """
    if gsd_objetivo <= 0:
        return 1.0
    if info.tam_pixel is None or not info.metros_por_unidad:
        log.warning("No se conoce el tamaño del píxel en metros (CRS no proyectado o sin CRS): "
                    "se procesa a la resolución original. Reproyecte a un CRS proyectado.")
        return 1.0
    gsd_original = info.tam_pixel[0] * info.metros_por_unidad
    f = gsd_objetivo / gsd_original
    if f <= TOLERANCIA_ESCALA:
        if f < 1 / TOLERANCIA_ESCALA:
            log.warning("El ortomosaico (%.3f m/px) es más grueso que la resolución del modelo "
                        "(%.3f m/px): no se amplía, los resultados pueden ser peores.",
                        gsd_original, gsd_objetivo)
        return 1.0
    return f
