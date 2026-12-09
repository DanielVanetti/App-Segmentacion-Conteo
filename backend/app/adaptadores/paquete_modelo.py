"""
Reconoce e instala lo que sale de Colab como modelo de la API.

Se acepta:
  - un `.pt` suelto de YOLO (el `best.pt`);
  - el `<exp>_run.zip` que los cuadernos dejan en Drive (`resultados/`):
      YOLO       -> se toma `weights/best.pt` (se ignora `last.pt`);
      detectree2 -> se toman `model_api.pth`, `config.yaml` y `clases.json`;
  - una carpeta con esos mismos archivos (para `procesar.py --modelo`).

Del zip solo se extrae lo necesario, con nombres fijos en la carpeta del modelo (los nombres
de dentro del zip nunca se usan como ruta de destino).
"""

import shutil
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from app.adaptadores.segmentador_detectron2 import ARCHIVOS_DETECTREE2, leer_clases_json
from app.dominio.errores import PaqueteModeloInvalido
from app.dominio.modelos import MotorModelo

MAX_DESCOMPRIMIDO = 8 * 1024 ** 3   # 8 GB: más que eso no es un modelo, es un error (o un zip bomba)


@dataclass
class PaqueteModelo:
    motor: MotorModelo
    ruta: Path                           # el .pt (YOLO) o la carpeta (detectree2)
    clases: dict[int, str] = field(default_factory=dict)   # detectree2: de clases.json
    tam_entrada_px: int | None = None


def _detectree2(carpeta: Path) -> PaqueteModelo:
    try:
        meta = leer_clases_json(carpeta / "clases.json")
    except ValueError as exc:
        raise PaqueteModeloInvalido(f"El modelo de detectree2 no sirve: {exc}") from None
    return PaqueteModelo(MotorModelo.DETECTREE2, carpeta, meta["nombres"], meta["tam_entrada_px"])


def _elegir_en_zip(nombres: list[str]) -> tuple[MotorModelo, dict[str, str]]:
    """Devuelve el motor y {nombre_destino: miembro_del_zip}."""
    archivos = [n for n in nombres if not n.endswith("/")]
    por_base: dict[str, list[str]] = {}
    for n in archivos:
        por_base.setdefault(PurePosixPath(n).name, []).append(n)

    # detectree2: los tres archivos en la misma carpeta del zip.
    carpetas = {str(PurePosixPath(n).parent) for n in por_base.get("model_api.pth", [])}
    d2 = [c for c in carpetas
          if all(any(str(PurePosixPath(m).parent) == c for m in por_base.get(a, []))
                 for a in ARCHIVOS_DETECTREE2)]
    bests = por_base.get("best.pt", [])

    if d2 and bests:
        raise PaqueteModeloInvalido("El zip trae un modelo de YOLO (best.pt) y uno de detectree2 "
                                    "(model_api.pth): suba uno a la vez.")
    if len(d2) > 1:
        raise PaqueteModeloInvalido("El zip trae más de un modelo de detectree2: suba uno a la vez.")
    if d2:
        c = d2[0]
        return MotorModelo.DETECTREE2, {
            a: next(m for m in por_base[a] if str(PurePosixPath(m).parent) == c)
            for a in ARCHIVOS_DETECTREE2}
    if bests:
        # Lo normal es <exp>/weights/best.pt. Si hay varios, se toma el de weights/ más corto.
        en_weights = [b for b in bests if PurePosixPath(b).parent.name == "weights"]
        candidatos = en_weights or bests
        if len(candidatos) > 1 and len({PurePosixPath(b).parent for b in candidatos}) > 1:
            raise PaqueteModeloInvalido("El zip trae varios best.pt: suba solo el del "
                                        "experimento que quiere usar.")
        return MotorModelo.YOLO, {"best.pt": min(candidatos, key=len)}

    if "model_api.pth" in por_base or any(a in por_base for a in ARCHIVOS_DETECTREE2[1:]):
        faltan = [a for a in ARCHIVOS_DETECTREE2 if a not in por_base]
        raise PaqueteModeloInvalido(
            "Parece un modelo de detectree2 pero le faltan archivos: " + ", ".join(faltan) +
            ". El cuaderno los exporta juntos (model_api.pth, config.yaml y clases.json).")
    if "last.pt" in por_base:
        raise PaqueteModeloInvalido("El zip trae last.pt pero no best.pt. Suba el best.pt.")
    raise PaqueteModeloInvalido(
        "El zip no trae un modelo reconocible. Se espera weights/best.pt (YOLO) o "
        "model_api.pth + config.yaml + clases.json (detectree2).")


def instalar_paquete(origen: Path, nombre_original: str, destino: Path) -> PaqueteModelo:
    """Copia a `destino` (carpeta nueva) solo lo que la API necesita y dice qué motor es.
    Lanza PaqueteModeloInvalido si no se reconoce."""
    origen, destino = Path(origen), Path(destino)
    extension = Path(nombre_original or origen.name).suffix.lower()
    destino.mkdir(parents=True, exist_ok=True)

    if origen.is_dir():
        if all((origen / a).exists() for a in ARCHIVOS_DETECTREE2):
            for a in ARCHIVOS_DETECTREE2:
                shutil.copyfile(origen / a, destino / a)
            return _detectree2(destino)
        if (origen / "best.pt").exists() or (origen / "weights" / "best.pt").exists():
            pt = origen / "best.pt" if (origen / "best.pt").exists() else origen / "weights" / "best.pt"
            shutil.copyfile(pt, destino / "best.pt")
            return PaqueteModelo(MotorModelo.YOLO, destino / "best.pt")
        raise PaqueteModeloInvalido(f"La carpeta {origen} no tiene best.pt ni los archivos de "
                                    "detectree2 (model_api.pth, config.yaml, clases.json).")

    if extension == ".pt":
        shutil.copyfile(origen, destino / "best.pt")
        return PaqueteModelo(MotorModelo.YOLO, destino / "best.pt")

    if extension == ".pth":
        raise PaqueteModeloInvalido("Un .pth suelto no alcanza: detectree2 necesita también "
                                    "config.yaml y clases.json. Suba el <exp>_run.zip completo.")
    if extension != ".zip" or not zipfile.is_zipfile(origen):
        raise PaqueteModeloInvalido("Suba el best.pt de YOLO o el <exp>_run.zip que deja el "
                                    "cuaderno en Drive (resultados/).")

    with zipfile.ZipFile(origen) as zf:
        motor, elegidos = _elegir_en_zip(zf.namelist())
        total = sum(zf.getinfo(m).file_size for m in elegidos.values())
        if total > MAX_DESCOMPRIMIDO:
            raise PaqueteModeloInvalido("Los archivos del modelo pesan demasiado al descomprimir.")
        for nombre, miembro in elegidos.items():
            with zf.open(miembro) as src, open(destino / nombre, "wb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
    if motor == MotorModelo.DETECTREE2:
        return _detectree2(destino)
    return PaqueteModelo(MotorModelo.YOLO, destino / "best.pt")
