"""Copas para el visor (RF-13): se guardan al terminar la detección y se entregan en EPSG:5367."""

import io
import math

import pytest
from PIL import Image
from shapely.geometry import Point, shape

from tests.conftest import crear_geotiff
from tests.test_ejecuciones import _cliente, _esperar, _lanzar, _proyecto, seg  # noqa: F401


@pytest.fixture
def cliente(tmp_path, monkeypatch, seg):  # noqa: F811
    with _cliente(tmp_path, monkeypatch, seg) as c:
        try:
            yield c
        finally:
            seg.paso.set()


def _repo_copas(cliente):
    return cliente.app.state.contenedor.copas.copas


def _detectar(cliente, pid, **parametros):
    t = _lanzar(cliente, pid, **parametros).json()
    t = _esperar(cliente, pid, t["id"])
    assert t["estado"] == "completado", t["bitacora"]
    return t


def _subir(cliente, pid, ruta):
    with open(ruta, "rb") as f:
        r = cliente.post(f"/api/proyectos/{pid}/ortomosaico", files={"archivo": (ruta.name, f)})
    assert r.status_code == 201, r.json()
    return r.json()


def test_copas_de_la_ultima_deteccion(cliente, tmp_path):
    pid = _proyecto(cliente, tmp_path)
    assert cliente.get(f"/api/proyectos/{pid}/copas").json() == []   # todavía sin detección

    t = _detectar(cliente, pid)
    copas = cliente.get(f"/api/proyectos/{pid}/copas").json()
    assert len(copas) == t["copasGuardadas"] == 2
    for c in copas:
        assert set(c) == {"id", "proyectoId", "geometria", "confianza", "areaM2", "diametroM",
                          "centroide", "origen", "eliminada"}
        assert c["proyectoId"] == pid and c["origen"] == "automatico" and not c["eliminada"]
        assert c["geometria"]["type"] == "Polygon" and c["confianza"] == 0.9
        assert c["areaM2"] == pytest.approx(16, rel=0.05)                  # 4 m × 4 m
        assert c["diametroM"] == pytest.approx(2 * math.sqrt(c["areaM2"] / math.pi), abs=0.01)
        assert shape(c["geometria"]).contains(Point(c["centroide"]))
    # Las copas son las mismas del GeoJSON: igual cantidad y mismas áreas.
    geo = cliente.get(t["urlResultado"]).json()["features"]
    assert sorted(f["properties"]["area_m2"] for f in geo) == sorted(c["areaM2"] for c in copas)


def test_ortomosaico_en_utm_se_entrega_en_crtm05(cliente, tmp_path):
    pid = cliente.post("/api/proyectos", json={"nombre": "UTM"}).json()["id"]
    orto = _subir(cliente, pid, crear_geotiff(tmp_path / "utm.tif", crs="EPSG:32616"))
    _detectar(cliente, pid)
    copas = cliente.get(f"/api/proyectos/{pid}/copas").json()
    e = orto["extension"]                                           # envolvente en EPSG:5367
    assert len(copas) == 2
    for c in copas:
        x, y = c["centroide"]
        assert e["minX"] <= x <= e["maxX"] and e["minY"] <= y <= e["maxY"]
        assert c["areaM2"] == pytest.approx(16, rel=0.05)           # medida en el CRS de origen
        assert shape(c["geometria"]).area == pytest.approx(16, rel=0.05)
    # En la base quedan en el CRS del ortomosaico (DD-04).
    ej = cliente.get(f"/api/proyectos/{pid}/trabajos").json()[0]["id"]
    assert {c.crs for c in _repo_copas(cliente).listar(ej)} == {"EPSG:32616"}


def test_cancelada_no_deja_copas(cliente, tmp_path, seg):  # noqa: F811
    seg.paso.clear()
    pid = _proyecto(cliente, tmp_path)
    t = _lanzar(cliente, pid).json()
    _esperar(cliente, pid, t["id"], lambda x: x["estado"] == "ejecutando")
    cliente.post(f"/api/proyectos/{pid}/trabajos/{t['id']}/cancelacion", json={})
    seg.paso.set()
    assert _esperar(cliente, pid, t["id"])["estado"] == "cancelado"
    assert _repo_copas(cliente).listar(t["id"]) == []
    assert cliente.get(f"/api/proyectos/{pid}/copas").json() == []


def test_ejecucion_anterior_a_la_tabla_se_importa_del_geojson(cliente, tmp_path):
    pid = _proyecto(cliente, tmp_path)
    t = _detectar(cliente, pid)
    repo = _repo_copas(cliente)
    repo.borrar_ejecucion(t["id"])               # como una ejecución de antes de la 0004
    copas = cliente.get(f"/api/proyectos/{pid}/copas").json()
    assert len(copas) == 2 and all(c["areaM2"] == pytest.approx(16, rel=0.05) for c in copas)
    assert len(repo.listar(t["id"])) == 2        # quedaron guardadas: no se importa otra vez
    assert len(cliente.get(f"/api/proyectos/{pid}/copas").json()) == 2


def test_otro_ortomosaico_deja_sin_copas(cliente, tmp_path):
    pid = _proyecto(cliente, tmp_path)
    _detectar(cliente, pid)
    _subir(cliente, pid, crear_geotiff(tmp_path / "nuevo.tif"))
    assert cliente.get(f"/api/proyectos/{pid}/copas").json() == []


def test_copas_de_proyecto_inexistente(cliente):
    r = cliente.get("/api/proyectos/no-existe/copas")
    assert r.status_code == 404 and "no existe" in r.json()["mensaje"]


def test_fondo_del_visor(cliente, tmp_path):
    pid = cliente.post("/api/proyectos", json={"nombre": "Fondo"}).json()["id"]
    orto = _subir(cliente, pid, crear_geotiff(tmp_path / "utm.tif", crs="EPSG:32616"))
    assert orto["urlFondo"].startswith(f"/api/proyectos/{pid}/ortomosaico/fondo?v=")
    r = cliente.get(orto["urlFondo"])
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    img = Image.open(io.BytesIO(r.content))
    assert img.mode == "RGBA" and max(img.size) == 4096
    # Proporción de la envolvente en CRTM05 (es la que usa el visor para ubicarla).
    e = orto["extension"]
    assert img.size[0] / img.size[1] == pytest.approx(
        (e["maxX"] - e["minX"]) / (e["maxY"] - e["minY"]), rel=0.01)
    alfa = img.getchannel("A")
    assert alfa.getextrema() == (0, 255)        # fuera del ortomosaico (UTM girado) es transparente
    assert cliente.get(orto["urlFondo"]).content == r.content   # la segunda vez sale del disco
    assert cliente.get("/api/proyectos/no-existe/ortomosaico/fondo").status_code == 404
