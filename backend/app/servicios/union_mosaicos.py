"""
Unión de las detecciones de mosaicos vecinos (lógica pura, en píxeles de la imagen completa).

Los mosaicos se traslapan, así que una copa cerca de un borde aparece en dos o más mosaicos:
entera en uno y cortada en otro, o cortada en todos si es más grande que el traslape. Antes
cada mosaico se quedaba con las copas cuyo centroide caía en su "núcleo", pero una copa cortada
deja un pedazo en cada mosaico, cada pedazo con el centroide en su propio núcleo: salían dos o
cuatro copas con bordes rectos donde había una.

Ahora:
1. Se marcan las detecciones "cortadas": las que tocan un borde del mosaico que da a otro
   mosaico (los bordes de la imagen no cuentan).
2. Se agrupan las detecciones de mosaicos DISTINTOS que se solapan bastante (al menos
   `UMBRAL_SOLAPE` del área de la más chica): son la misma copa vista dos veces.
3. De cada grupo queda una copa: si algún mosaico la vio entera, esa (la de mayor confianza);
   si solo hay pedazos, su unión.
4. Un pedazo cortado que no se juntó con nada (el mosaico vecino no vio el resto de la copa)
   sigue la regla anterior: queda solo si su centroide cae en el núcleo de su mosaico. Así no
   quedan astillas de la franja que le tocaba al vecino.
"""

from dataclasses import dataclass

from shapely import STRtree
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

# Fracción del área de la detección más chica que tiene que solaparse para considerarlas la
# misma copa. Dos pedazos de una copa cortada comparten toda la franja del traslape; dos copas
# vecinas distintas casi no se solapan.
UMBRAL_SOLAPE = 0.3


@dataclass(frozen=True)
class DeteccionMosaico:
    poligono: BaseGeometry      # en píxeles de la imagen completa
    confianza: float
    clase: str
    mosaico: int                # índice del mosaico que la detectó
    cortada: bool               # toca un borde del mosaico que da a otro mosaico
    en_nucleo: bool = True      # su centroide cae en el núcleo del mosaico (ver teselado.py)


def esta_cortada(poligono: BaseGeometry, x0: int, y0: int, ancho: int, alto: int,
                 ancho_imagen: int, alto_imagen: int, margen: float) -> bool:
    """True si el polígono llega a menos de `margen` px de un borde interno del mosaico."""
    minx, miny, maxx, maxy = poligono.bounds
    return ((x0 > 0 and minx <= x0 + margen)
            or (y0 > 0 and miny <= y0 + margen)
            or (x0 + ancho < ancho_imagen and maxx >= x0 + ancho - margen)
            or (y0 + alto < alto_imagen and maxy >= y0 + alto - margen))


def _grupos(dets: list[DeteccionMosaico]) -> list[list[int]]:
    padre = list(range(len(dets)))

    def raiz(i: int) -> int:
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    arbol = STRtree([d.poligono for d in dets])
    for i, d in enumerate(dets):
        for j in arbol.query(d.poligono, predicate="intersects"):
            j = int(j)
            if j <= i or dets[j].mosaico == d.mosaico:
                continue   # dentro de un mismo mosaico ya decidió el modelo (NMS)
            otra = dets[j].poligono
            menor = min(d.poligono.area, otra.area)
            if menor > 0 and d.poligono.intersection(otra).area >= UMBRAL_SOLAPE * menor:
                padre[raiz(j)] = raiz(i)

    grupos: dict[int, list[int]] = {}
    for i in range(len(dets)):
        grupos.setdefault(raiz(i), []).append(i)
    return list(grupos.values())


def _mayor(g: BaseGeometry) -> BaseGeometry:
    """La unión de pedazos que apenas no se tocan puede dar varias partes: queda la mayor."""
    if isinstance(g, Polygon):
        return g
    partes = [p for p in getattr(g, "geoms", []) if isinstance(p, Polygon)]
    return max(partes, key=lambda p: p.area) if partes else g


def unir_entre_mosaicos(dets: list[DeteccionMosaico]) -> list[DeteccionMosaico]:
    """Una detección por copa. Conserva el orden en que aparecieron (por mosaico)."""
    if not dets:
        return []
    resultado: list[tuple[int, DeteccionMosaico]] = []
    for grupo in _grupos(dets):
        miembros = [dets[i] for i in grupo]
        if len(miembros) == 1:
            unica = miembros[0]
            if unica.cortada and not unica.en_nucleo:
                continue   # astilla de la franja que le tocaba al mosaico vecino
            resultado.append((grupo[0], unica))
            continue
        enteras = [m for m in miembros if not m.cortada]
        if enteras:
            mejor = max(enteras, key=lambda m: (m.confianza, m.poligono.area))
        else:
            mayor = max(miembros, key=lambda m: m.poligono.area)
            union = _mayor(unary_union([m.poligono for m in miembros]).buffer(0))
            mejor = DeteccionMosaico(union, max(m.confianza for m in miembros), mayor.clase,
                                     mayor.mosaico, cortada=False, en_nucleo=True)
        resultado.append((min(grupo), mejor))
    return [d for _, d in sorted(resultado, key=lambda par: par[0])]
