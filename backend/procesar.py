r"""
Procesa un ortomosaico desde la consola, sin levantar la API.
Usa el mismo servicio y pipeline que la API.

Uso:
    .\.venv\Scripts\python.exe procesar.py C:\ruta\ortomosaico.tif
    .\.venv\Scripts\python.exe procesar.py C:\ruta\ortomosaico.tif -o copas.geojson
    .\.venv\Scripts\python.exe procesar.py C:\ruta\foto.jpg --gsd 0.05      # PNG/JPG exigen --gsd
    .\.venv\Scripts\python.exe procesar.py orto.tif --modelo C:\Descargas\final_run.zip
Sin --modelo usa RUTA_MODELO (backend/modelos/best.pt). --modelo acepta un best.pt, el
<exp>_run.zip de Colab (YOLO o detectree2) o una carpeta con los archivos de detectree2.
Además del GeoJSON genera <nombre>_copas_vista.png y <nombre>_copas_mascara.tif
(--sin_imagenes para omitirlos).
"""

import argparse
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from app.config import Config
from app.contenedor import construir, construir_fabricas
from app.dominio.errores import ErrorDominio
from app.dominio.modelos import Modelo


def run() -> int:
    p = argparse.ArgumentParser(description="Segmenta copas de árboles en un GeoTIFF.")
    p.add_argument("imagen", type=Path, help="ruta del ortomosaico GeoTIFF")
    p.add_argument("-o", "--salida", type=Path,
                   help="GeoJSON de salida (por defecto: <nombre>_copas.geojson)")
    p.add_argument("--gsd", type=float,
                   help="resolución en metros por píxel; obligatoria solo para PNG/JPG (p. ej. 0.05)")
    p.add_argument("--sin_imagenes", action="store_true",
                   help="no generar la vista previa PNG ni la máscara GeoTIFF")
    p.add_argument("--modelo", type=Path,
                   help="best.pt, <exp>_run.zip o carpeta de detectree2 (por defecto RUTA_MODELO)")
    a = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="modelo_") as tmp:
        return _procesar(a, Path(tmp))


def _cargar_modelo(ruta: Path, config: Config, tmp: Path):
    """Segmentador del modelo indicado con --modelo (YOLO o detectree2)."""
    from app.adaptadores.paquete_modelo import instalar_paquete
    paquete = instalar_paquete(ruta, ruta.name, tmp)
    modelo = Modelo(id="consola", nombre=ruta.name, motor=paquete.motor, ruta=str(paquete.ruta),
                    clases=paquete.clases, tam_entrada_px=paquete.tam_entrada_px)
    print(f"Cargando modelo {ruta.name} ({paquete.motor.value}) ...")
    return construir_fabricas(config)[paquete.motor](modelo)


def _procesar(a, tmp: Path) -> int:

    if not a.imagen.exists():
        print(f"No existe el archivo: {a.imagen}")
        return 1
    salida = a.salida or a.imagen.with_name(a.imagen.stem + "_copas.geojson")
    salida.parent.mkdir(parents=True, exist_ok=True)
    base = salida.with_suffix("")
    extras = {} if a.sin_imagenes else {"vista": Path(f"{base}_vista.png"),
                                        "mascara": Path(f"{base}_mascara.tif")}

    # La consola no usa la base de datos: ni proyectos ni la cola de ejecuciones.
    config = replace(Config.desde_entorno(), database_url=None)
    try:
        if a.modelo:
            if not a.modelo.exists():
                print(f"No existe el modelo: {a.modelo}")
                return 1
            contenedor = construir(config, segmentador=_cargar_modelo(a.modelo, config, tmp))
        else:
            print(f"Cargando modelo {config.ruta_modelo.name} ...")
            contenedor = construir(config)
            contenedor.servicio.segmentador.actual()   # falla aquí si el modelo no carga
    except ImportError as e:
        print(f"Falta una librería para este modelo: {e}. Los modelos de detectree2 necesitan "
              "detectron2 (Linux o la imagen Docker de detectree2).")
        return 1
    except (ErrorDominio, FileNotFoundError) as e:
        print(e)
        return 1

    activas = getattr(contenedor.servicio.segmentador, "clases_activas", None)
    print(f"Clases que se cuentan: {', '.join(activas) if activas else 'todas'}")
    if config.gsd_objetivo > 0:
        print(f"Resolución del modelo: {config.gsd_objetivo} m/px (el ortomosaico se reduce a esta resolución)")

    inicio = time.time()
    try:
        resumen = contenedor.servicio.procesar_archivo(
            a.imagen, salida,
            al_avanzar=lambda prog: print(f"\rProcesando teselas: {prog:6.1%}", end="", flush=True),
            gsd=a.gsd, extras=extras)
    except ErrorDominio as e:
        print(f"\nERROR: {e}")
        return 1
    finally:
        contenedor.cerrar()

    print(f"  ({time.time() - inicio:.0f} s)")
    print(f"Copas encontradas: {resumen.conteo}")
    if resumen.area_total_m2 is not None:
        print(f"Área total: {resumen.area_total_m2} m²")
    if resumen.aviso:
        print(resumen.aviso)
    print(f"CRS de origen: {resumen.crs_origen}")
    print(f"Resultado guardado en: {salida.resolve()}")
    for nombre, ruta in extras.items():
        if ruta.exists():
            print(f"  {'Vista previa' if nombre == 'vista' else 'Máscara GeoTIFF'}: {ruta.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(run())
