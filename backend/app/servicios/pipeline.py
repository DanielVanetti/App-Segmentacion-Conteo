"""
Pipeline de segmentación: teselas -> segmentar -> unir entre mosaicos -> georreferenciar.
Solo conoce interfaces (LectorImagen, Segmentador): no sabe de HTTP, disco ni YOLO.

Escala: el modelo se entrena con teselas de `tesela` px a una resolución fija
(p. ej. 5 cm/px). Si el ortomosaico tiene otra resolución, cada ventana se lee
con un tamaño mayor y se reduce a `tesela` px, de modo que el modelo vea las copas
con el mismo tamaño que al entrenar. Los polígonos se devuelven a la escala original.
"""

import logging
from typing import Callable

import numpy as np
from shapely.affinity import affine_transform, scale, translate

from app.dominio.escala import TOLERANCIA_ESCALA, factor_escala  # noqa: F401  (se re-exporta)
from app.dominio.modelos import RELLENO, Copa
from app.dominio.puertos import LectorImagen, Segmentador
from app.servicios.teselado import rejilla
from app.servicios.union_mosaicos import DeteccionMosaico, esta_cortada, unir_entre_mosaicos

log = logging.getLogger(__name__)

# Una detección a menos de esto (en px del modelo) de un borde interno del mosaico se
# considera cortada por el borde.
MARGEN_BORDE_PX = 3


def _rellenar(imagen: np.ndarray, tam: int) -> np.ndarray:
    """Completa con gris RELLENO hasta tam x tam (misma escala y mismo relleno que al entrenar)."""
    alto, ancho = imagen.shape[:2]
    if alto == tam and ancho == tam:
        return imagen
    lienzo = np.full((tam, tam, 3), RELLENO, dtype=np.uint8)
    lienzo[:alto, :ancho] = imagen
    return lienzo


def segmentar_imagen(
    lector: LectorImagen,
    segmentador: Segmentador,
    tesela: int,
    traslape: int,
    simplificar_px: float = 0.0,
    al_avanzar: Callable[[float], None] | None = None,
    gsd_objetivo: float = 0.0,
    al_mosaico: Callable[[int, int], None] | None = None,
) -> list[Copa]:
    """`tesela`, `traslape` y `simplificar_px` están en píxeles DEL MODELO (a `gsd_objetivo`).

    `al_mosaico(n, total)` se llama antes de empezar (n = 0) y después de cada mosaico.
    Si lanza una excepción (p. ej. porque se pidió cancelar), el proceso se detiene ahí.
    """
    info = lector.info()
    f = factor_escala(info, gsd_objetivo)
    # Ventana en píxeles de la imagen original (si f = 1 es igual a `tesela`).
    tam_origen = max(1, round(tesela * f))
    traslape_origen = min(round(traslape * f), tam_origen - 1)
    ventanas = rejilla(info.ancho, info.alto, tam_origen, traslape_origen)
    # (a, b, c, d, e, f) de rasterio -> [a, b, d, e, c, f] de shapely
    matriz = None
    if info.transform is not None:
        a, b, c, d, e, f_ = info.transform
        matriz = [a, b, d, e, c, f_]

    margen = MARGEN_BORDE_PX * max(f, 1.0)   # en px de la imagen original
    detecciones: list[DeteccionMosaico] = []
    if al_mosaico:
        al_mosaico(0, len(ventanas))
    for n, v in enumerate(ventanas, start=1):
        salida = None
        if f > 1:
            salida = (min(tesela, max(1, round(v.alto / f))),
                      min(tesela, max(1, round(v.ancho / f))))
        imagen = lector.leer_ventana(v.x0, v.y0, v.ancho, v.alto, salida) if salida \
            else lector.leer_ventana(v.x0, v.y0, v.ancho, v.alto)
        if imagen is not None:
            for det in segmentador.segmentar(_rellenar(imagen, tesela)):
                poligono = det.poligono
                if salida is not None:  # de píxeles del modelo a píxeles de la imagen original
                    poligono = scale(poligono, v.ancho / salida[1], v.alto / salida[0],
                                     origin=(0, 0))
                poligono = translate(poligono, v.x0, v.y0)  # px de la imagen completa
                cortada = esta_cortada(poligono, v.x0, v.y0, v.ancho, v.alto,
                                       info.ancho, info.alto, margen)
                centro = poligono.centroid
                detecciones.append(DeteccionMosaico(poligono, det.confianza, det.clase,
                                                    n, cortada,
                                                    v.contiene(centro.x, centro.y)))
        if al_avanzar:
            al_avanzar(round(n / len(ventanas), 3))
        if al_mosaico:
            al_mosaico(n, len(ventanas))

    # Una copa que cae en el traslape sale en varios mosaicos (entera o en pedazos): se une.
    unidas = unir_entre_mosaicos(detecciones)
    if len(unidas) < len(detecciones):
        log.info("Unión entre mosaicos: %d detecciones -> %d copas.",
                 len(detecciones), len(unidas))
    copas: list[Copa] = []
    for d in unidas:
        poligono = d.poligono
        if simplificar_px > 0:
            poligono = poligono.simplify(simplificar_px * f, preserve_topology=True)
        if matriz is not None:
            poligono = affine_transform(poligono, matriz)
        copas.append(Copa(poligono, d.confianza, d.clase))
    return copas
