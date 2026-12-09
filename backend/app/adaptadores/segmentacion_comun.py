"""Piezas que comparten los segmentadores (YOLO y Detectron2): elegir clases y pasar
contornos o máscaras a polígonos válidos. No importan ningún framework de IA."""

import logging

import cv2
import numpy as np
from shapely.geometry import Polygon
from shapely.validation import make_valid

log = logging.getLogger(__name__)


def resolver_ids_clases(nombres_clases: dict[int, str], clases: tuple[str, ...]) -> list[int] | None:
    """Convierte nombres de clase (p. ej. ("arbol",)) en los ids del modelo.

    Devuelve None (= no filtrar, se aceptan todas las clases) si no se pidió ninguna
    o si ninguna coincide con las del modelo (p. ej. un modelo viejo con la clase 'tree').
    """
    if not clases:
        return None
    por_nombre = {nombre: i for i, nombre in nombres_clases.items()}
    ids = [por_nombre[c] for c in clases if c in por_nombre]
    faltan = [c for c in clases if c not in por_nombre]
    if faltan:
        log.warning("El modelo no tiene la(s) clase(s) %s (tiene: %s).",
                    faltan, list(nombres_clases.values()))
    if not ids:
        log.warning("Ninguna clase pedida existe en el modelo: no se filtra por clase.")
        return None
    return ids


def poligonos(geometria) -> list[Polygon]:
    """Todos los polígonos que contiene una geometría, sin importar cuán anidada esté."""
    if geometria.is_empty:
        return []
    if geometria.geom_type == "Polygon":
        return [geometria]
    return [p for g in getattr(geometria, "geoms", []) for p in poligonos(g)]


def contorno_a_poligono(puntos: np.ndarray, area_min: float) -> Polygon | None:
    """Convierte el contorno de una máscara en un polígono válido (o None si no sirve)."""
    if len(puntos) < 3:
        return None
    p = Polygon(puntos)
    if not p.is_valid:
        # make_valid puede devolver una GeometryCollection con un MultiPolygon dentro:
        # hay que bajar por todos los niveles hasta los polígonos (antes se perdían las copas grandes).
        partes = poligonos(make_valid(p))
        if not partes:
            return None
        p = max(partes, key=lambda g: g.area)  # nos quedamos con la parte más grande
    if p.is_empty or p.area < area_min:
        return None
    return p


def mascara_a_poligono(mascara: np.ndarray, area_min: float) -> Polygon | None:
    """Máscara booleana (alto x ancho) -> polígono del contorno externo más grande.

    Es lo que hace Ultralytics con `masks.xy`; Detectron2 entrega la máscara y hay que
    sacar el contorno aquí. Los huecos internos se ignoran (una copa no tiene huecos)."""
    m = np.ascontiguousarray(mascara, dtype=np.uint8)
    if not m.any():
        return None
    contornos, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contornos:
        return None
    mayor = max(contornos, key=cv2.contourArea)
    return contorno_a_poligono(mayor.reshape(-1, 2).astype(float), area_min)
