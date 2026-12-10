"""Correcciones de copas en el visor (RF-19 a RF-22, DD-07).

Las copas sintéticas son cuadrados de 4 m × 4 m (ver conftest)."""

import pytest
from shapely.geometry import box, mapping, shape

from tests.conftest import crear_geotiff
from tests.test_copas import _detectar, _repo_copas, _subir, cliente  # noqa: F401
from tests.test_ejecuciones import _proyecto, seg  # noqa: F401


def _copas(cliente, pid):
    return cliente.get(f"/api/proyectos/{pid}/copas").json()


def _activas(cliente, pid):
    return [c for c in _copas(cliente, pid) if not c["eliminada"]]


@pytest.fixture
def pid(cliente, tmp_path):  # noqa: F811
    p = _proyecto(cliente, tmp_path)
    _detectar(cliente, p)
    return p


def _cuadrado(c, lado=2.0, dx=0.0):
    x, y = c["centroide"]
    return mapping(box(x + dx - lado / 2, y - lado / 2, x + dx + lado / 2, y + lado / 2))


def test_descartar_y_restaurar(cliente, pid):  # noqa: F811
    c = _copas(cliente, pid)[0]
    r = cliente.patch(f"/api/proyectos/{pid}/copas/{c['id']}", json={"eliminada": True})
    assert r.status_code == 200 and r.json()["eliminada"] is True
    assert len(_activas(cliente, pid)) == 1
    assert len(_copas(cliente, pid)) == 2         # se conserva, marcada
    cliente.patch(f"/api/proyectos/{pid}/copas/{c['id']}", json={"eliminada": False})
    assert len(_activas(cliente, pid)) == 2


def test_agregar_copa_manual(cliente, pid):  # noqa: F811
    otra = _copas(cliente, pid)[0]
    r = cliente.post(f"/api/proyectos/{pid}/copas", json={"geometria": _cuadrado(otra, 3, dx=20)})
    assert r.status_code == 201, r.json()
    op = r.json()
    assert op["reemplazadas"] == [] and len(op["creadas"]) == 1
    nueva = op["creadas"][0]
    assert nueva["origen"] == "manual" and nueva["confianza"] is None
    assert nueva["areaM2"] == pytest.approx(9, rel=0.01)
    assert len(_activas(cliente, pid)) == 3

    assert cliente.post(f"/api/proyectos/{pid}/copas/operaciones/{op['operacionId']}/deshacer"
                        ).json() == {"borradas": [nueva["id"]], "restauradas": []}
    assert len(_activas(cliente, pid)) == 2


def test_agregar_rechaza_geometrias_invalidas(cliente, pid):  # noqa: F811
    c = _copas(cliente, pid)[0]
    url = f"/api/proyectos/{pid}/copas"
    assert cliente.post(url, json={"geometria": _cuadrado(c, 0.1)}).status_code == 422  # 0,01 m²
    linea = {"type": "LineString", "coordinates": [[0, 0], [1, 1]]}
    assert cliente.post(url, json={"geometria": linea}).status_code == 422
    assert cliente.post(url, json={"geometria": {"type": "Nada"}}).status_code == 422
    # Un moño (se cruza a sí mismo) se repara: queda un polígono válido.
    x, y = c["centroide"]
    mono = {"type": "Polygon", "coordinates": [[[x, y], [x + 3, y + 3], [x + 3, y], [x, y + 3],
                                                [x, y]]]}
    r = cliente.post(url, json={"geometria": mono})
    assert r.status_code == 201 and shape(r.json()["creadas"][0]["geometria"]).is_valid


def test_editar_contorno_y_deshacer(cliente, pid):  # noqa: F811
    c = _copas(cliente, pid)[0]
    r = cliente.put(f"/api/proyectos/{pid}/copas/{c['id']}/geometria",
                    json={"geometria": _cuadrado(c, 5)})
    assert r.status_code == 200, r.json()
    op = r.json()
    assert op["reemplazadas"] == [c["id"]]
    editada = op["creadas"][0]
    assert editada["origen"] == "corregido" and editada["areaM2"] == pytest.approx(25, rel=0.01)
    ids = {x["id"] for x in _copas(cliente, pid)}
    assert c["id"] not in ids and editada["id"] in ids and len(ids) == 2
    # La copa del modelo se conserva en la base, marcada como reemplazada.
    vieja = _repo_copas(cliente).obtener(c["id"])
    assert vieja.reemplazada_por == op["operacionId"] and vieja.confianza == 0.9

    d = cliente.post(f"/api/proyectos/{pid}/copas/operaciones/{op['operacionId']}/deshacer").json()
    assert d == {"borradas": [editada["id"]], "restauradas": [c["id"]]}
    assert {x["id"] for x in _copas(cliente, pid)} == {c["id"]} | (ids - {editada["id"]})
    # Deshacer dos veces: ya no existe.
    assert cliente.post(f"/api/proyectos/{pid}/copas/operaciones/{op['operacionId']}/deshacer"
                        ).status_code == 404


def test_dividir_con_una_linea(cliente, pid):  # noqa: F811
    c = _copas(cliente, pid)[0]
    x, y = c["centroide"]
    url = f"/api/proyectos/{pid}/copas/{c['id']}/division"
    corte = {"type": "LineString", "coordinates": [[x, y - 5], [x, y + 5]]}
    r = cliente.post(url, json={"linea": corte})
    assert r.status_code == 200, r.json()
    partes = r.json()["creadas"]
    assert len(partes) == 2 and all(p["origen"] == "corregido" for p in partes)
    assert sum(p["areaM2"] for p in partes) == pytest.approx(c["areaM2"], abs=0.05)
    assert all(shape(p["geometria"]).is_valid for p in partes)
    assert len(_activas(cliente, pid)) == 3


def test_dividir_sin_atravesar_no_cambia_nada(cliente, pid):  # noqa: F811
    c = _copas(cliente, pid)[0]
    x, y = c["centroide"]
    antes = _copas(cliente, pid)
    for coords in ([[x, y], [x + 10, y]],              # empieza adentro
                   [[x + 10, y - 5], [x + 10, y + 5]]):  # pasa por afuera
        r = cliente.post(f"/api/proyectos/{pid}/copas/{c['id']}/division",
                         json={"linea": {"type": "LineString", "coordinates": coords}})
        assert r.status_code == 422 and "atravesar" in r.json()["mensaje"]
    assert _copas(cliente, pid) == antes


def test_unir_copas_separadas(cliente, pid):  # noqa: F811
    a, b = _copas(cliente, pid)
    r = cliente.post(f"/api/proyectos/{pid}/copas/union", json={"copaIds": [a["id"], b["id"]]})
    assert r.status_code == 200, r.json()
    op = r.json()
    assert sorted(op["reemplazadas"]) == sorted([a["id"], b["id"]])
    unida = op["creadas"][0]
    assert unida["origen"] == "corregido"
    assert unida["areaM2"] > a["areaM2"] + b["areaM2"]      # envolvente convexa: cubre el hueco
    assert [x["id"] for x in _copas(cliente, pid)] == [unida["id"]]

    cliente.post(f"/api/proyectos/{pid}/copas/operaciones/{op['operacionId']}/deshacer")
    assert {x["id"] for x in _copas(cliente, pid)} == {a["id"], b["id"]}


def test_unir_copas_que_se_tocan_suma_sus_areas(cliente, pid):  # noqa: F811
    c = _copas(cliente, pid)[0]
    x, y = c["centroide"]
    corte = {"type": "LineString", "coordinates": [[x, y - 5], [x, y + 5]]}
    partes = cliente.post(f"/api/proyectos/{pid}/copas/{c['id']}/division",
                          json={"linea": corte}).json()["creadas"]
    unida = cliente.post(f"/api/proyectos/{pid}/copas/union",
                         json={"copaIds": [p["id"] for p in partes]}).json()["creadas"][0]
    assert unida["areaM2"] == pytest.approx(c["areaM2"], abs=0.05)


def test_deshacer_en_desorden_da_conflicto(cliente, pid):  # noqa: F811
    c = _copas(cliente, pid)[0]
    editar = cliente.put(f"/api/proyectos/{pid}/copas/{c['id']}/geometria",
                         json={"geometria": _cuadrado(c, 5)}).json()
    editada = editar["creadas"][0]
    cliente.patch(f"/api/proyectos/{pid}/copas/{editada['id']}", json={"eliminada": False})
    x, y = editada["centroide"]
    dividir = cliente.post(f"/api/proyectos/{pid}/copas/{editada['id']}/division",
                           json={"linea": {"type": "LineString",
                                           "coordinates": [[x, y - 9], [x, y + 9]]}}).json()
    r = cliente.post(f"/api/proyectos/{pid}/copas/operaciones/{editar['operacionId']}/deshacer")
    assert r.status_code == 409 and "más reciente" in r.json()["mensaje"]
    for op in (dividir, editar):     # en orden inverso sí se puede
        assert cliente.post(f"/api/proyectos/{pid}/copas/operaciones/{op['operacionId']}"
                            "/deshacer").status_code == 200
    assert c["id"] in {x["id"] for x in _copas(cliente, pid)}


def test_no_se_corrige_una_copa_reemplazada_ni_descartada(cliente, pid):  # noqa: F811
    c = _copas(cliente, pid)[0]
    cliente.put(f"/api/proyectos/{pid}/copas/{c['id']}/geometria",
                json={"geometria": _cuadrado(c, 5)})
    r = cliente.put(f"/api/proyectos/{pid}/copas/{c['id']}/geometria",
                    json={"geometria": _cuadrado(c, 4)})
    assert r.status_code == 409
    otra = _copas(cliente, pid)[1]
    cliente.patch(f"/api/proyectos/{pid}/copas/{otra['id']}", json={"eliminada": True})
    r = cliente.put(f"/api/proyectos/{pid}/copas/{otra['id']}/geometria",
                    json={"geometria": _cuadrado(otra, 4)})
    assert r.status_code == 409 and "restáurela" in r.json()["mensaje"]


def test_errores_de_contexto(cliente, tmp_path, pid):  # noqa: F811
    otro = _proyecto(cliente, tmp_path, nombre="Sin deteccion")
    c = _copas(cliente, pid)[0]
    assert cliente.patch(f"/api/proyectos/{otro}/copas/{c['id']}",
                         json={"eliminada": True}).status_code == 409   # sin detección
    assert cliente.patch(f"/api/proyectos/{pid}/copas/no-existe",
                         json={"eliminada": True}).status_code == 404
    assert cliente.patch("/api/proyectos/no-existe/copas/x",
                         json={"eliminada": True}).status_code == 404
    assert cliente.post(f"/api/proyectos/{pid}/copas/union",
                        json={"copaIds": [c["id"]]}).status_code == 422


def test_una_nueva_deteccion_deja_atras_las_correcciones(cliente, pid):  # noqa: F811
    c = _copas(cliente, pid)[0]
    cliente.patch(f"/api/proyectos/{pid}/copas/{c['id']}", json={"eliminada": True})
    _detectar(cliente, pid)
    assert len(_activas(cliente, pid)) == 2
    r = cliente.patch(f"/api/proyectos/{pid}/copas/{c['id']}", json={"eliminada": False})
    assert r.status_code == 409 and "anterior" in r.json()["mensaje"]


def test_en_utm_se_guarda_en_el_crs_de_origen(cliente, tmp_path):  # noqa: F811
    p = cliente.post("/api/proyectos", json={"nombre": "UTM"}).json()["id"]
    _subir(cliente, p, crear_geotiff(tmp_path / "utm.tif", crs="EPSG:32616"))
    _detectar(cliente, p)
    c = _copas(cliente, p)[0]
    nueva = cliente.post(f"/api/proyectos/{p}/copas",
                         json={"geometria": _cuadrado(c, 3, dx=20)}).json()["creadas"][0]
    assert nueva["areaM2"] == pytest.approx(9, rel=0.02)
    guardada = _repo_copas(cliente).obtener(nueva["id"])
    assert guardada.crs == "EPSG:32616" and 470_000 <= guardada.geometria.bounds[0] < 471_000
