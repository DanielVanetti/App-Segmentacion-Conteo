"""Área de interés (RF-18): la huella con imagen del ortomosaico, denominador de la densidad."""

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import shape

from app.adaptadores.huella_valida import calcular_huella
from app.dominio import errores
from tests.conftest import TAM_PIXEL, crear_geotiff
from tests.test_copas import _subir, cliente  # noqa: F401
from tests.test_ejecuciones import seg  # noqa: F401


def _con_alfa(ruta, crs="EPSG:5367", ancho=2000, alto=1000):
    """Solo la mitad izquierda tiene imagen; la derecha es transparente."""
    datos = np.full((4, alto, ancho), 120, dtype=np.uint8)
    datos[3] = 0
    datos[3, :, : ancho // 2] = 255
    perfil = dict(driver="GTiff", width=ancho, height=alto, count=4, dtype="uint8", crs=crs,
                  transform=from_origin(470000, 1100000, TAM_PIXEL, TAM_PIXEL),
                  photometric="RGB", alpha="YES")
    with rasterio.open(ruta, "w", **perfil) as d:
        d.write(datos)
    return ruta


def test_huella_sin_mascara_es_el_rectangulo(tmp_path):
    h = calcular_huella(crear_geotiff(tmp_path / "o.tif"))
    assert h.crs == "EPSG:5367"
    assert h.area_m2 == pytest.approx(2500 * 1800 * TAM_PIXEL ** 2, rel=0.01)


def test_huella_descarta_lo_transparente(tmp_path):
    h = calcular_huella(_con_alfa(tmp_path / "a.tif"))
    assert h.area_m2 == pytest.approx(1000 * 1000 * TAM_PIXEL ** 2, rel=0.01)
    assert h.geometria.geom_type == "Polygon"


def test_huella_reducida_mide_lo_mismo(tmp_path):
    completa = calcular_huella(_con_alfa(tmp_path / "a.tif"))
    reducida = calcular_huella(tmp_path / "a.tif", lado_max=200)
    assert reducida.area_m2 == pytest.approx(completa.area_m2, rel=0.02)


def test_sin_pixeles_validos(tmp_path):
    ruta = _con_alfa(tmp_path / "vacio.tif")
    with rasterio.open(ruta, "r+") as d:
        d.write(np.zeros((1000, 2000), dtype=np.uint8), 4)
    with pytest.raises(errores.ImagenInvalida):
        calcular_huella(ruta)


def test_area_interes_por_la_api(cliente, tmp_path):  # noqa: F811
    pid = cliente.post("/api/proyectos", json={"nombre": "Densidad"}).json()["id"]
    r = cliente.get(f"/api/proyectos/{pid}/area-interes")
    assert r.status_code == 404 and "ortomosaico" in r.json()["mensaje"]

    orto = _subir(cliente, pid, _con_alfa(tmp_path / "utm.tif", crs="EPSG:32616"))
    a = cliente.get(f"/api/proyectos/{pid}/area-interes").json()
    assert set(a) == {"id", "proyectoId", "geometria", "areaHa"}
    assert a["proyectoId"] == pid and a["geometria"]["type"] == "Polygon"
    assert a["areaHa"] == pytest.approx(1000 * 1000 * TAM_PIXEL ** 2 / 10_000, rel=0.01)
    # La geometría va en CRTM05, dentro de la envolvente del ortomosaico.
    e = orto["extension"]
    x0, y0, x1, y1 = shape(a["geometria"]).bounds
    assert e["minX"] - 1 <= x0 and x1 <= e["maxX"] + 1 and e["minY"] - 1 <= y0 and y1 <= e["maxY"] + 1
    # Queda guardada: la segunda vez no se recalcula.
    contenedor = cliente.app.state.contenedor
    contenedor.area_interes.calcular_huella = lambda ruta: pytest.fail("no debía recalcular")
    assert cliente.get(f"/api/proyectos/{pid}/area-interes").json() == a


def test_area_interes_proyecto_inexistente(cliente):  # noqa: F811
    assert cliente.get("/api/proyectos/no-existe/area-interes").status_code == 404
