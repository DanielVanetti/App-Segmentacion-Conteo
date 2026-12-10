"""Catálogo de modelos (YOLO y detectree2): subir, elegir al lanzar, guardar cuál se usó.

No carga YOLO ni Detectron2: las fábricas son falsas. La de detectree2 lanza ImportError
como en Windows, donde detectron2 no se instala.
"""

import io
import json
import os
import time
import zipfile
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.adaptadores.catalogo_segmentadores import CatalogoSegmentadoresMemoria
from app.adaptadores.paquete_modelo import instalar_paquete
from app.adaptadores.segmentacion_comun import mascara_a_poligono
from app.adaptadores.segmentador_detectron2 import convertir_instancias
from app.contenedor import construir
from app.dominio.errores import ModeloNoDisponible, PaqueteModeloInvalido
from app.dominio.modelos import Modelo, MotorModelo
from app.main import crear_app
from tests.conftest import SegmentadorFalso, crear_geotiff

FINALES = {"completado", "fallido", "cancelado"}
CLASES_JSON = {"nombres": ["arbol", "grupo"], "idx_arbol": 0, "variante": "2clases",
               "tam_entrada_px": 1024, "formato_entrada": "BGR"}


class SegmentadorDeModelo(SegmentadorFalso):
    """Como SegmentadorFalso, pero recuerda de qué modelo es y cuántas veces se usó."""
    nombres_clases = {0: "arbol", 1: "grupo"}
    clases_activas = ["arbol"]
    tam_entrada_px = 1024

    def __init__(self, modelo: Modelo):
        self.modelo = modelo
        self.usos = 0

    def segmentar(self, imagen_bgr):
        self.usos += 1
        return super().segmentar(imagen_bgr)


class Fabricas:
    """Fábricas falsas: un .pt con el texto 'roto' no carga; detectree2 no está instalado."""

    def __init__(self):
        self.cargados: dict[str, SegmentadorDeModelo] = {}
        self.llamadas = 0

    def yolo(self, m: Modelo):
        self.llamadas += 1
        ruta = Path(m.ruta)
        if not ruta.is_absolute():         # los subidos guardan la ruta relativa a DIR_DATOS
            ruta = Path(os.environ["DIR_DATOS"]) / ruta
        with open(ruta, "rb") as f:
            if f.read() == b"roto":
                raise RuntimeError("archivo .pt dañado")
        s = SegmentadorDeModelo(m)
        self.cargados[m.id] = s
        return s

    def detectree2(self, m: Modelo):
        raise ModuleNotFoundError("No module named 'detectron2'")

    def como_dict(self):
        return {MotorModelo.YOLO: self.yolo, MotorModelo.DETECTREE2: self.detectree2}


@pytest.fixture
def fabricas():
    return Fabricas()


@pytest.fixture
def cliente(tmp_path, monkeypatch, fabricas):
    inicial = tmp_path / "modelos" / "best.pt"
    inicial.parent.mkdir()
    inicial.write_bytes(b"pesos")
    monkeypatch.setenv("RUTA_MODELO", str(inicial))
    monkeypatch.setenv("DIR_TRABAJOS", str(tmp_path / "trabajos"))
    monkeypatch.setenv("DIR_DATOS", str(tmp_path / "datos"))
    monkeypatch.setenv("ESPERA_COLA_S", "0.05")
    monkeypatch.delenv("PROCESADOR_INTEGRADO", raising=False)
    app = crear_app(lambda cfg: construir(cfg, fabricas=fabricas.como_dict()))
    with TestClient(app) as c:
        yield c


# --- utilidades ------------------------------------------------------------------------
def _zip(archivos: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for nombre, datos in archivos.items():
            zf.writestr(nombre, datos)
    return buf.getvalue()


def _zip_yolo() -> bytes:
    return _zip({"weights/best.pt": b"pesos nuevos", "weights/last.pt": b"ultimo",
                 "results.csv": b"epoch,map"})


def _zip_detectree2(sin: str | None = None) -> bytes:
    archivos = {"model_api.pth": b"pesos", "config.yaml": b"MODEL: {}",
                "clases.json": json.dumps(CLASES_JSON).encode(), "metricas_por_epoca.csv": b""}
    archivos.pop(sin, None)
    return _zip(archivos)


def _subir(cliente, datos: bytes, nombre_archivo="final_run.zip", nombre="Modelo nuevo", **form):
    return cliente.post("/api/modelos", files={"archivo": (nombre_archivo, datos)},
                        data={"nombre": nombre, **form})


def _proyecto(cliente, tmp_path, nombre="Parcela"):
    p = cliente.post("/api/proyectos", json={"nombre": nombre}).json()
    ruta = crear_geotiff(tmp_path / f"{nombre}.tif")
    with open(ruta, "rb") as f:
        assert cliente.post(f"/api/proyectos/{p['id']}/ortomosaico",
                            files={"archivo": (ruta.name, f)}).status_code == 201
    return p["id"]


def _esperar(cliente, pid, tid, segundos=20):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        t = cliente.get(f"/api/proyectos/{pid}/trabajos/{tid}").json()
        if t["estado"] in FINALES:
            return t
        time.sleep(0.05)
    raise AssertionError(f"no terminó: {t}")


# --- catálogo y subida -------------------------------------------------------------------
def test_modelo_inicial_es_el_predeterminado(cliente):
    modelos = cliente.get("/api/modelos").json()
    assert len(modelos) == 1
    m = modelos[0]
    assert m["predeterminado"] and m["disponible"] and m["motor"] == "yolo"
    assert m["clases"] == ["arbol", "grupo"] and m["clasesContadas"] == ["arbol"]
    assert m["tamEntradaPx"] == 1024 and m["gsdM"] == 0.05
    salud = cliente.get("/salud").json()
    assert salud["modelo"] == m["nombre"] and salud["modelos"][0]["disponible"]


def test_modelo_inicial_se_copia_a_datos(cliente, tmp_path):
    """Con la ruta original (absoluta, de Windows) la API de Docker no lo encontraría."""
    m = cliente.get("/api/modelos").json()[0]
    copia = tmp_path / "datos" / "modelos" / m["id"] / "best.pt"
    assert copia.read_bytes() == b"pesos" and m["nombre"] == "modelos/best.pt"


def test_modelo_inicial_danado_queda_no_disponible(tmp_path, monkeypatch, fabricas):
    inicial = tmp_path / "best.pt"
    inicial.write_bytes(b"roto")
    monkeypatch.setenv("RUTA_MODELO", str(inicial))
    monkeypatch.setenv("DIR_DATOS", str(tmp_path / "datos"))
    monkeypatch.delenv("PROCESADOR_INTEGRADO", raising=False)
    app = crear_app(lambda cfg: construir(cfg, fabricas=fabricas.como_dict()))
    with TestClient(app) as c:
        [m] = c.get("/api/modelos").json()
    assert m["predeterminado"] and not m["disponible"] and "dañado" in m["motivo"]
    assert not list((tmp_path / "datos" / "modelos").glob("*/best.pt"))


def test_subir_pt_suelto(cliente, fabricas, tmp_path):
    r = _subir(cliente, b"otros pesos", "best.pt", nombre="  YOLOv8n final  ",
               descripcion="8-dic")
    assert r.status_code == 201, r.json()
    m = r.json()
    assert m["nombre"] == "YOLOv8n final" and m["motor"] == "yolo" and m["disponible"]
    assert not m["predeterminado"]        # el inicial sigue siendo el predeterminado
    assert m["archivoOrigen"] == "best.pt" and m["descripcion"] == "8-dic"
    assert (tmp_path / "datos" / "modelos" / m["id"] / "best.pt").read_bytes() == b"otros pesos"
    assert fabricas.cargados[m["id"]].modelo.ruta == f"modelos/{m['id']}/best.pt"   # relativa
    assert m["id"] in fabricas.cargados    # quedó cargado sin reiniciar


def test_subir_zip_de_yolo_toma_solo_best(cliente, tmp_path):
    m = _subir(cliente, _zip_yolo()).json()
    assert m["motor"] == "yolo"
    carpeta = tmp_path / "datos" / "modelos" / m["id"]
    assert [p.name for p in carpeta.iterdir()] == ["best.pt"]
    assert (carpeta / "best.pt").read_bytes() == b"pesos nuevos"


def test_subir_detectree2_sin_detectron2_queda_no_disponible(cliente, tmp_path):
    r = _subir(cliente, _zip_detectree2(), nombre="Mask R-CNN fold1", motor="detectree2")
    assert r.status_code == 201, r.json()
    m = r.json()
    assert m["motor"] == "detectree2" and not m["disponible"]
    assert "detectron2" in m["motivo"] and "Docker" in m["motivo"]
    assert m["clases"] == ["arbol", "grupo"] and m["tamEntradaPx"] == 1024
    carpeta = tmp_path / "datos" / "modelos" / m["id"]
    assert sorted(p.name for p in carpeta.iterdir()) == ["clases.json", "config.yaml",
                                                         "model_api.pth"]
    # No se puede usar para detectar en este servidor.
    pid = _proyecto(cliente, tmp_path)
    r = cliente.post(f"/api/proyectos/{pid}/trabajos", json={"modeloId": m["id"]})
    assert r.status_code == 409 and "detectron2" in r.json()["mensaje"]
    # Ni como predeterminado.
    r = cliente.patch(f"/api/modelos/{m['id']}", json={"predeterminado": True})
    assert r.status_code == 409


def _checkpoint_detectron2(n_clases: int, mascara: bool = True) -> bytes:
    """Como el model_best.pth de Detectron2: pesos + estado del entrenador (mínimo)."""
    import torch
    pesos = {"backbone.bottom_up.stem.conv1.weight": torch.zeros(2, 3, 1, 1),
             "roi_heads.box_predictor.cls_score.weight": torch.zeros(n_clases + 1, 4)}
    if mascara:
        pesos["roi_heads.mask_head.predictor.weight"] = torch.zeros(n_clases, 4, 1, 1)
    b = io.BytesIO()
    torch.save({"model": pesos, "trainer": {"iteration": 10}, "iteration": 10}, b)
    return b.getvalue()


@pytest.mark.parametrize("n_clases, nombres", [(1, ["arbol"]), (2, ["arbol", "grupo"])])
def test_zip_viejo_de_detectree2_con_model_best(cliente, tmp_path, n_clases, nombres):
    """Versión anterior del cuaderno: el zip trae model_best.pth y no los archivos para la API."""
    zip_viejo = _zip({"model_best.pth": _checkpoint_detectron2(n_clases),
                      "eval_final/TODAS/instances_predictions.pth": b"no es el modelo",
                      "metricas_por_epoca.csv": b"epoca\n1\n"})
    r = _subir(cliente, zip_viejo, "fold1_1clase_detectree2_e50_s0_run.zip", motor="detectree2")
    assert r.status_code == 201, r.json()
    m = r.json()
    assert m["motor"] == "detectree2" and m["clases"] == nombres and m["tamEntradaPx"] == 1024
    carpeta = tmp_path / "datos" / "modelos" / m["id"]
    assert sorted(p.name for p in carpeta.iterdir()) == ["clases.json", "config.yaml",
                                                         "model_api.pth"]
    import torch
    api = torch.load(carpeta / "model_api.pth", weights_only=True)
    assert list(api) == ["model"]                       # sin el estado del entrenador
    config = (carpeta / "config.yaml").read_text(encoding="utf-8")
    assert f"NUM_CLASSES: {n_clases}" in config and "MIN_SIZE_TEST: 1024" in config
    meta = json.loads((carpeta / "clases.json").read_text(encoding="utf-8"))
    assert meta["yaml_base"].endswith("mask_rcnn_R_101_FPN_3x.yaml") and meta["idx_arbol"] == 0


def test_model_best_que_no_es_mask_rcnn_se_rechaza(cliente, tmp_path):
    r = _subir(cliente, _zip({"model_best.pth": _checkpoint_detectron2(1, mascara=False)}))
    assert r.status_code == 422 and "Mask R-CNN" in r.json()["mensaje"]
    r = _subir(cliente, _zip({"model_best.pth": b"no es un checkpoint"}))
    assert r.status_code == 422 and "No se pudo leer" in r.json()["mensaje"]


@pytest.mark.parametrize("archivo, nombre_archivo, codigo, texto", [
    (_zip({"leeme.txt": b"hola"}), "x_run.zip", 422, "no trae un modelo"),
    (_zip({"weights/last.pt": b"x"}), "x_run.zip", 422, "last.pt"),
    (_zip_detectree2(sin="clases.json"), "x_run.zip", 422, "clases.json"),
    (_zip({"a/weights/best.pt": b"x", "model_api.pth": b"x", "config.yaml": b"x",
           "clases.json": json.dumps(CLASES_JSON).encode()}), "x.zip", 422, "uno a la vez"),
    (b"no es un zip", "x_run.zip", 422, "Suba"),
    (b"roto", "best.pt", 422, "no se pudo cargar"),
    (b"pesos", "model_api.pth", 400, "Suba"),
])
def test_paquetes_invalidos(cliente, tmp_path, archivo, nombre_archivo, codigo, texto):
    r = _subir(cliente, archivo, nombre_archivo)
    assert r.status_code == codigo, r.json()
    assert texto in r.json()["mensaje"]
    [inicial] = cliente.get("/api/modelos").json()
    carpetas = [p.name for p in (tmp_path / "datos" / "modelos").iterdir()]
    assert carpetas == [inicial["id"]]                          # no queda basura
    assert not any((tmp_path / "datos" / "temporales").iterdir())


def test_motor_equivocado_y_nombre_vacio(cliente):
    r = _subir(cliente, _zip_yolo(), motor="detectree2")
    assert r.status_code == 422 and "yolo" in r.json()["mensaje"]
    assert _subir(cliente, _zip_yolo(), nombre="   ").status_code == 422
    assert _subir(cliente, _zip_yolo(), motor="sam").status_code == 422


def test_zip_con_rutas_peligrosas_no_escapa(tmp_path):
    origen = tmp_path / "malo.zip"
    origen.write_bytes(_zip({"../../afuera/weights/best.pt": b"x"}))
    paquete = instalar_paquete(origen, "malo.zip", tmp_path / "destino")
    assert paquete.motor == MotorModelo.YOLO
    assert paquete.ruta == tmp_path / "destino" / "best.pt"
    assert not (tmp_path.parent / "afuera").exists()


# --- lanzar con un modelo elegido ----------------------------------------------------------
def test_lanzar_con_modelo_elegido_y_con_el_predeterminado(cliente, fabricas, tmp_path):
    inicial = cliente.get("/api/modelos").json()[0]
    nuevo = _subir(cliente, _zip_yolo(), nombre="YOLOv8n final").json()
    pid = _proyecto(cliente, tmp_path)

    t = cliente.post(f"/api/proyectos/{pid}/trabajos", json={"modeloId": nuevo["id"]}).json()
    assert t["modelo"] == {"id": nuevo["id"], "nombre": "YOLOv8n final", "motor": "yolo"}
    t = _esperar(cliente, pid, t["id"])
    assert t["estado"] == "completado" and t["copasDetectadas"] == 2
    assert any("«YOLOv8n final» (yolo)" in b["mensaje"] for b in t["bitacora"])
    assert fabricas.cargados[nuevo["id"]].usos > 0
    assert fabricas.cargados[inicial["id"]].usos == 0

    t2 = _esperar(cliente, pid, cliente.post(f"/api/proyectos/{pid}/trabajos", json={}).json()["id"])
    assert t2["modelo"]["id"] == inicial["id"]
    historial = cliente.get(f"/api/proyectos/{pid}/trabajos").json()
    assert {x["id"]: x["modelo"]["id"] for x in historial} == {t["id"]: nuevo["id"],
                                                                t2["id"]: inicial["id"]}


def test_modelo_inexistente_es_404(cliente, tmp_path):
    pid = _proyecto(cliente, tmp_path)
    r = cliente.post(f"/api/proyectos/{pid}/trabajos", json={"modeloId": "nada"})
    assert r.status_code == 404 and "modelo" in r.json()["mensaje"]


def test_cada_modelo_se_carga_una_sola_vez(cliente, fabricas, tmp_path):
    llamadas = fabricas.llamadas
    pid = _proyecto(cliente, tmp_path)
    for _ in range(2):
        _esperar(cliente, pid, cliente.post(f"/api/proyectos/{pid}/trabajos", json={}).json()["id"])
    cliente.get("/api/modelos")
    assert fabricas.llamadas == llamadas


# --- editar y retirar ---------------------------------------------------------------------
def test_cambiar_predeterminado_y_renombrar(cliente):
    inicial = cliente.get("/api/modelos").json()[0]
    nuevo = _subir(cliente, _zip_yolo()).json()
    r = cliente.patch(f"/api/modelos/{nuevo['id']}",
                      json={"predeterminado": True, "nombre": "Final"})
    assert r.status_code == 200 and r.json()["predeterminado"] and r.json()["nombre"] == "Final"
    por_id = {m["id"]: m for m in cliente.get("/api/modelos").json()}
    assert not por_id[inicial["id"]]["predeterminado"]
    r = cliente.patch(f"/api/modelos/{nuevo['id']}", json={"predeterminado": False})
    assert r.status_code == 409          # siempre tiene que haber uno
    assert cliente.patch(f"/api/modelos/{nuevo['id']}", json={"nombre": " "}).status_code == 422


def test_retirar_conserva_el_historial(cliente, tmp_path):
    inicial = cliente.get("/api/modelos").json()[0]
    nuevo = _subir(cliente, _zip_yolo(), nombre="Viejo").json()
    pid = _proyecto(cliente, tmp_path)
    t = _esperar(cliente, pid, cliente.post(f"/api/proyectos/{pid}/trabajos",
                                            json={"modeloId": nuevo["id"]}).json()["id"])

    assert cliente.delete(f"/api/modelos/{nuevo['id']}").status_code == 204
    assert [m["id"] for m in cliente.get("/api/modelos").json()] == [inicial["id"]]
    assert not (tmp_path / "datos" / "modelos" / nuevo["id"]).exists()
    t = cliente.get(f"/api/proyectos/{pid}/trabajos/{t['id']}").json()
    assert t["modelo"]["nombre"] == "Viejo"          # el historial dice con qué se hizo
    assert cliente.get(f"/api/modelos/{nuevo['id']}").status_code == 404
    r = cliente.post(f"/api/proyectos/{pid}/trabajos", json={"modeloId": nuevo["id"]})
    assert r.status_code == 404


def test_retirar_el_predeterminado_pasa_al_siguiente(cliente):
    inicial = cliente.get("/api/modelos").json()[0]
    nuevo = _subir(cliente, _zip_yolo()).json()
    assert cliente.delete(f"/api/modelos/{inicial['id']}").status_code == 204
    assert cliente.get(f"/api/modelos/{nuevo['id']}").json()["predeterminado"]


def test_retirar_un_modelo_en_uso_es_409(tmp_path, monkeypatch):
    import threading

    paso = threading.Event()

    class Lento(SegmentadorDeModelo):
        def segmentar(self, imagen_bgr):
            assert paso.wait(15)
            return super().segmentar(imagen_bgr)

    fab = Fabricas()
    fab.yolo = lambda m: Lento(m)
    inicial = tmp_path / "best.pt"
    inicial.write_bytes(b"pesos")
    monkeypatch.setenv("RUTA_MODELO", str(inicial))
    monkeypatch.setenv("DIR_DATOS", str(tmp_path / "datos"))
    monkeypatch.setenv("DIR_TRABAJOS", str(tmp_path / "trabajos"))
    monkeypatch.setenv("ESPERA_COLA_S", "0.05")
    with TestClient(crear_app(lambda cfg: construir(cfg, fabricas=fab.como_dict()))) as cliente:
        try:
            mid = cliente.get("/api/modelos").json()[0]["id"]
            pid = _proyecto(cliente, tmp_path)
            t = cliente.post(f"/api/proyectos/{pid}/trabajos", json={}).json()
            r = cliente.delete(f"/api/modelos/{mid}")
            assert r.status_code == 409 and "en curso" in r.json()["mensaje"]
        finally:
            paso.set()
        assert _esperar(cliente, pid, t["id"])["estado"] == "completado"


def test_sin_modelos_lanzar_es_409(tmp_path, monkeypatch, fabricas):
    monkeypatch.setenv("RUTA_MODELO", str(tmp_path / "no_existe.pt"))
    monkeypatch.setenv("DIR_DATOS", str(tmp_path / "datos"))
    monkeypatch.setenv("DIR_TRABAJOS", str(tmp_path / "trabajos"))
    with TestClient(crear_app(lambda cfg: construir(cfg, fabricas=fabricas.como_dict()))) as c:
        assert c.get("/api/modelos").json() == []
        assert c.get("/salud").json()["modelo"] == ""
        pid = _proyecto(c, tmp_path)
        r = c.post(f"/api/proyectos/{pid}/trabajos", json={})
        assert r.status_code == 409 and "Modelos" in r.json()["mensaje"]


# --- piezas sueltas -------------------------------------------------------------------------
def test_catalogo_carga_al_primer_uso_y_recuerda_las_fallas():
    llamadas = []

    def yolo(m):
        llamadas.append(m.id)
        if m.id == "malo":
            raise RuntimeError("archivo dañado")
        return SegmentadorDeModelo(m)

    catalogo = CatalogoSegmentadoresMemoria({MotorModelo.YOLO: yolo})
    bueno = Modelo(id="bueno", nombre="b", motor=MotorModelo.YOLO, ruta="b.pt")
    malo = Modelo(id="malo", nombre="m", motor=MotorModelo.YOLO, ruta="m.pt")
    d2 = Modelo(id="d2", nombre="d", motor=MotorModelo.DETECTREE2, ruta="carpeta")

    assert catalogo.obtener(bueno) is catalogo.obtener(bueno)
    for _ in range(2):
        with pytest.raises(ModeloNoDisponible, match="dañado"):
            catalogo.obtener(malo)
    assert llamadas == ["bueno", "malo"]
    assert catalogo.estado(d2) == (False, "Este servidor no sabe usar modelos «detectree2».")
    catalogo.descargar("malo")
    assert catalogo.estado(malo)[0] is False and llamadas == ["bueno", "malo", "malo"]


def test_carpeta_de_detectree2_y_pth_suelto(tmp_path):
    carpeta = tmp_path / "run"
    carpeta.mkdir()
    for nombre, datos in {"model_api.pth": b"x", "config.yaml": b"x",
                          "clases.json": json.dumps(CLASES_JSON).encode()}.items():
        (carpeta / nombre).write_bytes(datos)
    p = instalar_paquete(carpeta, "run", tmp_path / "destino")
    assert p.motor == MotorModelo.DETECTREE2 and p.clases == {0: "arbol", 1: "grupo"}
    with pytest.raises(PaqueteModeloInvalido, match="config.yaml"):
        instalar_paquete(carpeta / "model_api.pth", "model_api.pth", tmp_path / "otro")
    (carpeta / "clases.json").write_text("{malo", encoding="utf-8")
    with pytest.raises(PaqueteModeloInvalido, match="clases.json"):
        instalar_paquete(carpeta, "run", tmp_path / "otro2")


def test_mascara_a_poligono():
    m = np.zeros((100, 100), bool)
    m[10:40, 20:60] = True            # copa de 30 x 40
    m[70:72, 70:72] = True            # manchita
    p = mascara_a_poligono(m, area_min=20)
    assert p is not None and p.area == pytest.approx(29 * 39, rel=0.01)
    assert mascara_a_poligono(np.zeros((10, 10), bool), 0) is None
    chica = np.zeros((10, 10), bool)
    chica[2:4, 2:4] = True
    assert mascara_a_poligono(chica, area_min=20) is None


def test_convertir_instancias_filtra_por_clase():
    m = np.zeros((3, 50, 50), bool)
    m[0, 5:25, 5:25] = True
    m[1, 30:45, 30:45] = True
    m[2, 0:10, 30:45] = True
    dets = convertir_instancias(m, np.array([0.9, 0.8, 0.7]), np.array([0, 1, 0]),
                                {0: "arbol", 1: "grupo"}, [0], area_min=10)
    assert [(d.clase, d.confianza) for d in dets] == [("arbol", 0.9), ("arbol", 0.7)]
    assert all(d.poligono.is_valid for d in dets)


def test_procesador_no_toma_ejecuciones_de_modelos_que_no_puede_cargar():
    from app.adaptadores.repositorio_ejecuciones_memoria import RepositorioEjecucionesMemoria
    from app.dominio.modelos import Ejecucion, ParametrosEjecucion

    repo = RepositorioEjecucionesMemoria()
    for i, modelo in (("e1", "d2"), ("e2", "yolo"), ("e3", None)):
        repo.crear(Ejecucion(id=i, proyecto_id=i, ortomosaico_id="o",
                             parametros=ParametrosEjecucion(), modelo_id=modelo))
    assert repo.tomar_siguiente({"yolo"}).id == "e2"
    assert repo.tomar_siguiente({"yolo"}).id == "e3"     # las viejas, sin modelo, sí
    assert repo.tomar_siguiente({"yolo"}) is None        # la de detectree2 queda en cola
    assert repo.tomar_siguiente({"d2"}).id == "e1"
