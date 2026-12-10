"""
Segmentador con Detectron2 (Mask R-CNN), para los modelos de detectree2.

El cuaderno `entrenamiento/cuadernos/SCDA_detectree2_multiescena.ipynb` deja en una carpeta:
  - model_api.pth : los pesos ({'model': state_dict})
  - config.yaml   : la configuración completa de Detectron2 (arquitectura, NUM_CLASSES...)
  - clases.json   : {"nombres": [...], "idx_arbol": 0, "tam_entrada_px": 1024,
                     "formato_entrada": "BGR", ...}

detectron2 NO se instala en Windows: se importa al construir esta clase, así la API con
solo YOLO no lo necesita. Para usarlo, la API corre en Linux (ver Dockerfile.detectree2).
"""

import json
import logging
import threading
from pathlib import Path

import numpy as np

from app.adaptadores.segmentacion_comun import mascara_a_poligono, resolver_ids_clases
from app.dominio.modelos import Deteccion

log = logging.getLogger(__name__)

ARCHIVOS_DETECTREE2 = ("model_api.pth", "config.yaml", "clases.json")
# Arquitectura con que entrena el cuaderno (los pesos de detectree2 y los de COCO).
YAML_BASE = "COCO-InstanceSegmentation/mask_rcnn_R_101_FPN_3x.yaml"


def leer_clases_json(ruta: Path) -> dict:
    """Lee clases.json y devuelve {'nombres': {id: nombre}, 'idx_arbol', 'tam_entrada_px',
    'formato_entrada'}. Lanza ValueError si no tiene el formato esperado."""
    try:
        datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
        nombres = {i: str(n) for i, n in enumerate(datos["nombres"])}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"clases.json no tiene el formato esperado ({exc}).") from None
    if not nombres:
        raise ValueError("clases.json no trae ninguna clase.")
    idx = datos.get("idx_arbol")
    tam = datos.get("tam_entrada_px")
    return {"nombres": nombres,
            "idx_arbol": int(idx) if isinstance(idx, int) and idx in nombres else None,
            "tam_entrada_px": int(tam) if isinstance(tam, int) and tam > 0 else None,
            "formato_entrada": str(datos.get("formato_entrada") or "BGR").upper(),
            "yaml_base": str(datos["yaml_base"]) if datos.get("yaml_base") else None}


class SegmentadorDetectron2:
    def __init__(self, carpeta: Path, confianza_min: float, area_min_px: float,
                 clases: tuple[str, ...] = (), dispositivo: str = "cpu"):
        # Import aquí: pesado y no existe en Windows.
        from detectron2.config import get_cfg
        from detectron2.engine import DefaultPredictor

        carpeta = Path(carpeta)
        faltan = [n for n in ARCHIVOS_DETECTREE2 if not (carpeta / n).exists()]
        if faltan:
            raise FileNotFoundError(f"Faltan archivos del modelo en {carpeta}: {', '.join(faltan)}")
        meta = leer_clases_json(carpeta / "clases.json")

        cfg = get_cfg()
        cfg.set_new_allowed(True)    # por si el config.yaml trae claves propias de detectree2
        if meta["yaml_base"]:
            # Primero la arquitectura del model zoo. Un config.yaml completo (el que exporta el
            # cuaderno) la pisa entera; uno parcial (el que arma la API) solo cambia lo suyo.
            from detectron2 import model_zoo
            cfg.merge_from_file(model_zoo.get_config_file(meta["yaml_base"]))
        cfg.merge_from_file(str(carpeta / "config.yaml"))
        cfg.MODEL.WEIGHTS = str(carpeta / "model_api.pth")
        cfg.MODEL.DEVICE = dispositivo
        cfg.MODEL.ROI_HEADS.SCORE_THRESH_TEST = confianza_min
        self._predictor = DefaultPredictor(cfg)

        self.nombres_clases: dict[int, str] = meta["nombres"]
        self.tam_entrada_px: int | None = meta["tam_entrada_px"]
        # La imagen llega en BGR. Si el modelo se entrenó en RGB hay que invertirla.
        self._invertir = str(cfg.INPUT.FORMAT).upper() == "RGB"
        self._area_min = area_min_px
        # Qué clases se cuentan: las pedidas en CLASES; si ninguna coincide, la de idx_arbol.
        ids = resolver_ids_clases(self.nombres_clases, clases)
        if ids is None and meta["idx_arbol"] is not None and len(self.nombres_clases) > 1:
            ids = [meta["idx_arbol"]]
        self._ids_clases = ids
        self.clases_activas: list[str] = (
            [self.nombres_clases[i] for i in ids] if ids is not None
            else list(self.nombres_clases.values()))
        self._candado = threading.Lock()

    def segmentar(self, imagen_bgr: np.ndarray) -> list[Deteccion]:
        imagen = imagen_bgr[:, :, ::-1] if self._invertir else imagen_bgr
        with self._candado:
            instancias = self._predictor(np.ascontiguousarray(imagen))["instances"].to("cpu")
        if not len(instancias) or not instancias.has("pred_masks"):
            return []
        clases = instancias.pred_classes.numpy()
        confianzas = instancias.scores.numpy()
        mascaras = instancias.pred_masks.numpy()
        return convertir_instancias(mascaras, confianzas, clases, self.nombres_clases,
                                    self._ids_clases, self._area_min)


def convertir_instancias(mascaras: np.ndarray, confianzas: np.ndarray, clases: np.ndarray,
                         nombres: dict[int, str], ids_clases: list[int] | None,
                         area_min: float) -> list[Deteccion]:
    """Salida de Mask R-CNN (máscaras booleanas) -> detecciones con polígono. Se prueba sin
    detectron2."""
    detecciones = []
    for mascara, conf, cls in zip(mascaras, confianzas, clases):
        cls = int(cls)
        if ids_clases is not None and cls not in ids_clases:
            continue
        poligono = mascara_a_poligono(mascara, area_min)
        if poligono is not None:
            detecciones.append(Deteccion(poligono, float(conf), nombres.get(cls, str(cls))))
    return detecciones
