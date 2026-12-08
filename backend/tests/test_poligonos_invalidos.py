"""Contornos de YOLO que se cruzan consigo mismos: antes se perdían las copas grandes."""

from shapely.geometry import GeometryCollection, LineString, MultiPolygon, Polygon, box
from shapely.validation import make_valid

from app.adaptadores.segmentador_yolo import SegmentadorYOLO, _poligonos

# Moño con una espina: make_valid devuelve GeometryCollection -> MultiPolygon (+ LineString).
MONO = [(0, 0), (100, 100), (100, 0), (0, 100), (0, 0), (-50, 50), (0, 0)]


def _segmentador(area_min=20):
    s = SegmentadorYOLO.__new__(SegmentadorYOLO)   # sin cargar YOLO
    s._area_min = area_min
    return s


def test_el_caso_reproduce_la_coleccion_anidada():
    g = make_valid(Polygon(MONO))
    assert g.geom_type == "GeometryCollection"
    assert "MultiPolygon" in [x.geom_type for x in g.geoms]


def test_poligonos_baja_por_todos_los_niveles():
    a, b = box(0, 0, 1, 1), box(5, 5, 7, 7)
    g = GeometryCollection([MultiPolygon([a, b]), LineString([(0, 0), (9, 9)])])
    assert sorted(p.area for p in _poligonos(g)) == [1, 4]
    assert _poligonos(GeometryCollection()) == []


def test_contorno_que_se_cruza_no_pierde_la_copa():
    p = _segmentador()._a_poligono(MONO)
    assert p is not None and p.geom_type == "Polygon"
    assert p.area == 2500   # uno de los dos triángulos del moño


def test_area_minima_sigue_descartando():
    assert _segmentador(area_min=10_000)._a_poligono(MONO) is None
