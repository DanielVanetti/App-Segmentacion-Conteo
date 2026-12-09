"""Configuración de la aplicación, leída de variables de entorno."""

import os
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def cargar_env() -> None:
    """Lee backend/.env si existe. Lo que ya esté definido en la terminal manda."""
    from dotenv import load_dotenv
    load_dotenv(RAIZ / ".env", override=False)


def _a_bool(valor: str) -> bool:
    return valor.strip().lower() not in ("0", "false", "no", "off", "")


@dataclass(frozen=True)
class Config:
    ruta_modelo: Path
    dir_trabajos: Path
    # OJO: tesela e imgsz deben coincidir con lo usado al entrenar (1024).
    tesela: int
    traslape: int
    imgsz: int
    confianza_min: float
    area_min_px: float      # descarta manchitas de pocos píxeles
    simplificar_px: float   # tolerancia para simplificar polígonos (0 = no simplificar)
    max_mb: int             # tamaño máximo de subida
    trabajadores: int       # trabajos procesados a la vez
    # Resolución (m/px) con que se entrenó el modelo. El ortomosaico se reduce a esta
    # resolución antes de segmentar. 0 = no reescalar (se usa la resolución original).
    gsd_objetivo: float = 0.0
    # Clases del modelo que se detectan y cuentan. Vacío = todas. 'grupo' se ignora.
    clases: tuple[str, ...] = ()
    # Salidas adicionales al GeoJSON.
    generar_vista: bool = True      # PNG con el ortomosaico reducido y las copas dibujadas
    generar_mascara: bool = True    # GeoTIFF con el id de la copa en cada píxel
    vista_lado_max: int = 3000      # lado mayor (px) de la vista previa
    # --- Proyectos (RF-01 a RF-04)
    # postgresql+psycopg://usuario:clave@host:puerto/bd. None = proyectos en memoria
    # (se pierden al reiniciar; solo para pruebas).
    database_url: str | None = None
    dir_datos: Path = RAIZ / "datos"   # ortomosaicos de cada proyecto
    # Rango de resolución (m/px) en que el modelo se usa sin advertencia (RF-04).
    gsd_min: float = 0.01
    gsd_max: float = 0.075
    # --- Ejecuciones (DD-01, DD-02)
    # True: la API corre el procesador en un hilo. False: se corre aparte con
    # `python -m app.procesador` (requiere DATABASE_URL, la cola vive en PostgreSQL).
    procesador_integrado: bool = True
    espera_cola_s: float = 2.0      # cada cuánto el procesador revisa la cola vacía
    interrupcion_s: float = 300.0   # sin avance por más de esto = procesador caído
    # --- Modelos (catálogo: YOLO y detectree2)
    max_mb_modelo: int = 2000       # tamaño máximo del zip o .pt que se sube
    dispositivo: str = "cpu"        # Detectron2: "cpu" o "cuda"

    @classmethod
    def desde_entorno(cls) -> "Config":
        cfg = cls(
            ruta_modelo=Path(os.getenv("RUTA_MODELO", RAIZ / "modelos" / "best.pt")),
            dir_trabajos=Path(os.getenv("DIR_TRABAJOS", RAIZ / "trabajos")),
            tesela=int(os.getenv("TESELA", 1024)),
            traslape=int(os.getenv("TRASLAPE", 192)),
            imgsz=int(os.getenv("IMGSZ", 1024)),
            confianza_min=float(os.getenv("CONFIANZA_MIN", 0.25)),
            area_min_px=float(os.getenv("AREA_MIN_PX", 20)),
            simplificar_px=float(os.getenv("SIMPLIFICAR_PX", 0.7)),
            max_mb=int(os.getenv("MAX_MB", 20_000)),
            trabajadores=int(os.getenv("TRABAJADORES", 1)),
            gsd_objetivo=float(os.getenv("GSD_OBJETIVO", 0.05)),
            clases=tuple(c.strip() for c in os.getenv("CLASES", "arbol").split(",") if c.strip()),
            database_url=os.getenv("DATABASE_URL") or None,
            dir_datos=Path(os.getenv("DIR_DATOS", RAIZ / "datos")),
            gsd_min=float(os.getenv("GSD_MIN", 0.01)),
            gsd_max=float(os.getenv("GSD_MAX", 0.075)),
            procesador_integrado=_a_bool(os.getenv("PROCESADOR_INTEGRADO", "1")),
            espera_cola_s=float(os.getenv("ESPERA_COLA_S", 2.0)),
            interrupcion_s=float(os.getenv("INTERRUPCION_S", 300.0)),
            generar_vista=_a_bool(os.getenv("GENERAR_VISTA", "1")),
            generar_mascara=_a_bool(os.getenv("GENERAR_MASCARA", "1")),
            vista_lado_max=int(os.getenv("VISTA_LADO_MAX", 3000)),
            max_mb_modelo=int(os.getenv("MAX_MB_MODELO", 2000)),
            dispositivo=os.getenv("DISPOSITIVO", "cpu"),
        )
        if not 0 <= cfg.traslape < cfg.tesela:
            raise ValueError("TRASLAPE debe ser mayor o igual a 0 y menor que TESELA")
        if cfg.gsd_objetivo < 0:
            raise ValueError("GSD_OBJETIVO no puede ser negativo (0 = no reescalar)")
        if not 0 < cfg.gsd_min < cfg.gsd_max:
            raise ValueError("GSD_MIN debe ser mayor que 0 y menor que GSD_MAX")
        if cfg.vista_lado_max < 100:
            raise ValueError("VISTA_LADO_MAX debe ser al menos 100 px")
        return cfg
