"""Vista previa PNG, máscara GeoTIFF y entrada PNG/JPG, en /trabajos y en las ejecuciones."""

import io
import json

import numpy as np
import pytest
import rasterio
from fastapi.testclient import TestClient
from PIL import Image

from app.adaptadores.lectores.lector_imagen_simple import LectorImagenSimple
from app.contenedor import construir
from app.dominio.modelos import RELLENO
from app.main import crear_app
from tests.conftest import COPAS, LADO, SegmentadorFalso
from tests.test_api import _esperar, _subir
from tests.test_ejecuciones import _esperar as _esperar_ejecucion, _lanzar, _proyecto


def _app(tmp_path, monkeypatch, **entorno):
    monkeypatch.setenv("DIR_TRABAJOS", str(tmp_path / "trabajos"))
    monkeypatch.setenv("DIR_DATOS", str(tmp_path / "datos"))
    monkeypatch.setenv("ESPERA_COLA_S", "0.05")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    for k, v in entorno.items():
        monkeypatch.setenv(k, v)
    return TestClient(crear_app(lambda cfg: construir(cfg, segmentador=SegmentadorFalso())))


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    with _app(tmp_path, monkeypatch) as c:
        yield c


def _png(tmp_path, nombre="foto.png", alfa=False):
    """Imagen sin georreferencia con las mismas dos copas blancas que el GeoTIFF de prueba."""
    datos = np.zeros((1800, 2500, 4 if alfa else 3), np.uint8)
    for x, y in COPAS:
        datos[y:y + LADO, x:x + LADO, :3] = 255
    if alfa:
        datos[:, :, 3] = 255
        datos[:, :100, 3] = 0          # franja transparente a la izquierda
    ruta = tmp_path / nombre
    Image.fromarray(datos).save(ruta)
    return ruta


# --- /trabajos ------------------------------------------------------------------------
def test_vista_y_mascara_de_un_geotiff(cliente, geotiff):
    t = _esperar(cliente, _subir(cliente, geotiff).json()["id"])
    assert t["estado"] == "terminado"
    assert cliente.get("/salud").json()["salidas_extra"] == ["mascara", "vista"]

    r = cliente.get(f"/trabajos/{t['id']}/imagen")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    vista = Image.open(io.BytesIO(r.content))
    assert max(vista.size) <= 3000

    r = cliente.get(f"/trabajos/{t['id']}/mascara")
    assert r.status_code == 200 and r.headers["content-type"] == "image/tiff"
    with rasterio.MemoryFile(r.content) as mf, mf.open() as m:
        assert m.crs.to_string() == "EPSG:5367"
        datos = m.read(1)
    geo = json.loads(cliente.get(f"/trabajos/{t['id']}/resultado").content)
    ids = {f["properties"]["id"] for f in geo["features"]}
    # cada copa ocupa sus píxeles con el mismo id que en el GeoJSON; el resto es 0
    assert set(np.unique(datos)) == {0} | ids
    for x, y in COPAS:
        assert datos[y + LADO // 2, x + LADO // 2] in ids


def test_png_con_gsd_da_areas_y_no_tiene_mascara(cliente, tmp_path):
    with open(_png(tmp_path), "rb") as f:
        r = cliente.post("/trabajos", files={"archivo": ("foto.png", f)}, data={"gsd": "0.1"})
    assert r.status_code == 202, r.json()
    t = _esperar(cliente, r.json()["id"])
    assert t["estado"] == "terminado", t
    assert t["resumen"]["conteo"] == 2
    assert t["resumen"]["area_total_m2"] == pytest.approx(32, rel=0.05)   # 2 copas de 4 m × 4 m
    assert "píxeles" in t["resumen"]["aviso"]
    assert cliente.get(f"/trabajos/{t['id']}/imagen").status_code == 200
    r = cliente.get(f"/trabajos/{t['id']}/mascara")
    assert r.status_code == 404 and "georreferencia" in r.json()["mensaje"]


def test_png_sin_gsd_responde_422(cliente, tmp_path):
    r = _subir(cliente, _png(tmp_path))
    assert r.status_code == 422 and "gsd" in r.json()["mensaje"]


def test_salidas_desactivadas(tmp_path, monkeypatch, geotiff):
    with _app(tmp_path, monkeypatch, GENERAR_VISTA="0", GENERAR_MASCARA="no") as c:
        assert c.get("/salud").json()["salidas_extra"] == []
        t = _esperar(c, _subir(c, geotiff).json()["id"])
        assert t["estado"] == "terminado"
        assert c.get(f"/trabajos/{t['id']}/imagen").status_code == 404
        assert c.get(f"/trabajos/{t['id']}/mascara").status_code == 404


# --- lector PNG/JPG --------------------------------------------------------------------
def test_pixeles_transparentes_van_en_gris(tmp_path):
    with LectorImagenSimple(_png(tmp_path, alfa=True), gsd=0.1) as lector:
        bloque = lector.leer_ventana(0, 0, 200, 200)
        assert (bloque[:, :100] == RELLENO).all()
        assert (bloque[:, 100:] == 0).all()
        assert lector.leer_ventana(0, 0, 100, 100) is None   # todo transparente: vacía


def test_foto_girada_por_exif_se_endereza(tmp_path):
    datos = np.zeros((100, 300, 3), np.uint8)          # 300 de ancho, 100 de alto
    exif = Image.Exif()
    exif[0x0112] = 6                                    # "girar 90° a la derecha al mostrar"
    ruta = tmp_path / "girada.jpg"
    Image.fromarray(datos).save(ruta, exif=exif.tobytes())
    with LectorImagenSimple(ruta, gsd=0.05) as lector:
        info = lector.info()
    assert (info.ancho, info.alto) == (100, 300)


# --- ejecuciones de proyectos ------------------------------------------------------------
def test_ejecucion_genera_vista_y_mascara(cliente, tmp_path):
    pid = _proyecto(cliente, tmp_path)
    t = _esperar_ejecucion(cliente, pid, _lanzar(cliente, pid).json()["id"])
    assert t["estado"] == "completado", t["bitacora"]
    base = f"/api/proyectos/{pid}/trabajos/{t['id']}"

    r = cliente.get(f"{base}/vista")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    r = cliente.get(f"{base}/mascara")
    assert r.status_code == 200
    with rasterio.MemoryFile(r.content) as mf, mf.open() as m:
        assert set(np.unique(m.read(1))) == {0, 1, 2}


def test_vista_de_ejecucion_inexistente_o_sin_terminar(cliente, tmp_path):
    pid = _proyecto(cliente, tmp_path)
    assert cliente.get(f"/api/proyectos/{pid}/trabajos/nada/vista").status_code == 404


def test_ejecucion_sin_salidas_extra(tmp_path, monkeypatch):
    with _app(tmp_path, monkeypatch, GENERAR_VISTA="0", GENERAR_MASCARA="0") as c:
        pid = _proyecto(c, tmp_path)
        t = _esperar_ejecucion(c, pid, _lanzar(c, pid).json()["id"])
        assert t["estado"] == "completado"
        r = c.get(f"/api/proyectos/{pid}/trabajos/{t['id']}/mascara")
        assert r.status_code == 404 and "no generó" in r.json()["mensaje"]


def test_si_falla_la_vista_la_ejecucion_termina_igual(tmp_path, monkeypatch):
    from app.adaptadores.generador_vista import GeneradorVistaPrevia

    def rota(*_):
        raise MemoryError("sin memoria")
    monkeypatch.setattr(GeneradorVistaPrevia, "generar", rota)
    with _app(tmp_path, monkeypatch) as c:
        pid = _proyecto(c, tmp_path)
        t = _esperar_ejecucion(c, pid, _lanzar(c, pid).json()["id"])
        assert t["estado"] == "completado"
        assert any("«vista»" in b["mensaje"] for b in t["bitacora"])
        base = f"/api/proyectos/{pid}/trabajos/{t['id']}"
        assert c.get(f"{base}/resultado").status_code == 200
        assert c.get(f"{base}/vista").status_code == 404
        assert c.get(f"{base}/mascara").status_code == 200
