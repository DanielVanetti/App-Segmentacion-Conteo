"""
Casos de uso del catálogo de modelos: registrar (subir), listar, editar, elegir el
predeterminado y retirar.

Al registrar, el modelo se CARGA para validarlo: si YOLO o Detectron2 no lo pueden abrir,
se rechaza (422) y no queda nada en disco. La excepción es un modelo de detectree2 en un
servidor sin detectron2 (Windows): se registra igual, como no disponible, para usarlo
cuando la API corra con la imagen Docker de detectree2.
"""

import asyncio
import logging
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from app.dominio import errores
from app.dominio.modelos import SIN_DETECTRON2, Modelo, MotorModelo
from app.dominio.puertos import (ArchivoSubido, CatalogoSegmentadores, RepositorioEjecuciones,
                                 RepositorioModelos)

log = logging.getLogger(__name__)

EXTENSIONES_MODELO = {".zip", ".pt"}


@dataclass(frozen=True)
class ModeloConEstado:
    modelo: Modelo
    disponible: bool
    motivo: str | None
    clases_activas: list[str]


class ServicioModelos:
    def __init__(self, repositorio: RepositorioModelos, catalogo: CatalogoSegmentadores,
                 ejecuciones: RepositorioEjecuciones, dir_modelos: Path,
                 guardar_temporal: Callable, descartar_temporal: Callable[[Path], None],
                 instalar: Callable, max_bytes: int, gsd_por_defecto: float,
                 tam_por_defecto: int):
        self.repositorio = repositorio
        self.catalogo = catalogo
        self.ejecuciones = ejecuciones
        self.dir_modelos = Path(dir_modelos)
        self._guardar_temporal = guardar_temporal      # ArchivosProyecto.guardar_temporal
        self._descartar_temporal = descartar_temporal
        self._instalar = instalar                      # paquete_modelo.instalar_paquete
        self.max_bytes = max_bytes
        self.gsd_por_defecto = gsd_por_defecto
        self.tam_por_defecto = tam_por_defecto

    # --- consultas -----------------------------------------------------------------
    def _con_estado(self, m: Modelo) -> ModeloConEstado:
        if m.retirado:
            return ModeloConEstado(m, False, "El modelo fue retirado.", [])
        ok, motivo = self.catalogo.estado(m)
        seg = self.catalogo.obtener(m) if ok else None
        activas = list(getattr(seg, "clases_activas", m.clases.values())) if seg else []
        return ModeloConEstado(m, ok, motivo, activas)

    def listar(self) -> list[ModeloConEstado]:
        return [self._con_estado(m) for m in self.repositorio.listar()]

    def obtener(self, id_modelo: str) -> ModeloConEstado:
        return self._con_estado(self._modelo(id_modelo))

    def _modelo(self, id_modelo: str, permitir_retirado: bool = False) -> Modelo:
        m = self.repositorio.obtener(id_modelo)
        if m is None or (m.retirado and not permitir_retirado):
            raise errores.ModeloNoEncontrado("El modelo solicitado no existe.")
        return m

    def todos_por_id(self) -> dict[str, Modelo]:
        """Incluye los retirados: para decir con qué modelo se hizo cada ejecución vieja."""
        return {m.id: m for m in self.repositorio.listar(incluir_retirados=True)}

    def para_ejecutar(self, id_modelo: str | None) -> Modelo:
        """El modelo pedido (o el predeterminado), comprobando que se pueda usar."""
        if id_modelo:
            m = self._modelo(id_modelo)
        else:
            m = self.repositorio.predeterminado()
            if m is None:
                raise errores.ModeloNoDisponible(
                    "No hay ningún modelo registrado. Suba uno en la pantalla «Modelos».")
        ok, motivo = self.catalogo.estado(m)
        if not ok:
            raise errores.ModeloNoDisponible(f"El modelo «{m.nombre}» no se puede usar: {motivo}")
        return m

    # --- registrar -------------------------------------------------------------------
    async def registrar(self, nombre: str, archivo: ArchivoSubido, nombre_archivo: str,
                        descripcion: str = "", motor: str | None = None,
                        gsd_m: float | None = None) -> ModeloConEstado:
        nombre = (nombre or "").strip()
        if not nombre:
            raise errores.DatosNoValidos("El nombre del modelo es obligatorio.")
        extension = Path(nombre_archivo or "").suffix.lower()
        if extension not in EXTENSIONES_MODELO:
            raise errores.ArchivoNoValido(
                "Suba el best.pt de YOLO o el <exp>_run.zip que deja el cuaderno en Drive.")
        esperado = None
        if motor:
            try:
                esperado = MotorModelo(motor)
            except ValueError:
                raise errores.DatosNoValidos("El motor debe ser «yolo» o «detectree2».") from None
        if gsd_m is not None and not 0 < gsd_m < 10:
            raise errores.DatosNoValidos("La resolución del modelo debe estar en m/px (p. ej. 0.05).")

        temporal = await self._guardar_temporal(archivo, extension, self.max_bytes)
        try:
            # Cargar el modelo tarda unos segundos: fuera del bucle de eventos de la API.
            return await asyncio.to_thread(self._registrar_archivo, nombre, temporal,
                                           nombre_archivo, descripcion, esperado, gsd_m)
        finally:
            self._descartar_temporal(temporal)

    def registrar_ruta(self, nombre: str, ruta: Path, descripcion: str = "",
                       predeterminado: bool = False) -> ModeloConEstado:
        """Registra un archivo o carpeta que ya está en el servidor (lo copia)."""
        return self._registrar_archivo(nombre, Path(ruta), Path(ruta).name, descripcion,
                                       None, None, predeterminado)

    def _registrar_archivo(self, nombre: str, origen: Path, nombre_archivo: str,
                           descripcion: str, esperado: MotorModelo | None, gsd_m: float | None,
                           predeterminado: bool = False) -> ModeloConEstado:
        id_modelo = str(uuid.uuid4())
        carpeta = self.dir_modelos / id_modelo
        try:
            paquete = self._instalar(origen, nombre_archivo, carpeta)
            if esperado is not None and paquete.motor != esperado:
                raise errores.PaqueteModeloInvalido(
                    f"Eligió «{esperado.value}» pero el archivo es un modelo de "
                    f"«{paquete.motor.value}».")
            tamano = sum(f.stat().st_size for f in carpeta.rglob("*") if f.is_file())
            modelo = Modelo(
                id=id_modelo, nombre=nombre, motor=paquete.motor, ruta=self._relativa(paquete.ruta),
                descripcion=(descripcion or "").strip(), clases=dict(paquete.clases),
                tam_entrada_px=paquete.tam_entrada_px, gsd_m=gsd_m or self.gsd_por_defecto,
                archivo_origen=nombre_archivo, tamano_bytes=tamano,
                predeterminado=predeterminado or self.repositorio.predeterminado() is None)
            self._validar_carga(modelo)
        except Exception:
            self.catalogo.descargar(id_modelo)
            shutil.rmtree(carpeta, ignore_errors=True)
            raise
        self.repositorio.crear(modelo)
        log.info("Modelo «%s» registrado (%s).", modelo.nombre, modelo.motor.value)
        return self._con_estado(modelo)

    def _relativa(self, ruta: Path) -> str:
        """Relativa a DIR_DATOS (p. ej. modelos/<id>/best.pt): así la misma base sirve a la
        API en Windows y a la de Docker, cada una con su propia carpeta de datos."""
        try:
            return Path(ruta).relative_to(self.dir_modelos.parent).as_posix()
        except ValueError:
            return str(ruta)

    def _validar_carga(self, modelo: Modelo) -> None:
        """Carga el modelo. Si no carga se rechaza, salvo detectree2 sin detectron2."""
        ok, motivo = self.catalogo.estado(modelo)
        if not ok:
            if modelo.motor == MotorModelo.DETECTREE2 and motivo == SIN_DETECTRON2:
                return   # queda registrado como no disponible en este servidor
            raise errores.PaqueteModeloInvalido(f"El modelo no se pudo cargar: {motivo}")
        seg = self.catalogo.obtener(modelo)
        modelo.clases = dict(seg.nombres_clases)
        if getattr(seg, "tam_entrada_px", None):
            modelo.tam_entrada_px = seg.tam_entrada_px
        if modelo.tam_entrada_px is None:
            modelo.tam_entrada_px = self.tam_por_defecto

    def asegurar_inicial(self, ruta: Path, exigir_archivo: bool = True) -> None:
        """Si no hay ningún modelo, registra RUTA_MODELO (backend/modelos/best.pt) como
        predeterminado. Así la API sigue funcionando como antes del catálogo.

        Se copia a DIR_DATOS/modelos/<id>/ como cualquier subida: con la ruta original
        (absoluta y de Windows) la API de Docker, que comparte la base, no lo encontraría."""
        if self.repositorio.listar():
            return
        ruta = Path(ruta)
        if exigir_archivo and not ruta.exists():
            log.warning("No hay modelos registrados ni existe %s: suba uno en /api/modelos.", ruta)
            return
        nombre = ruta.stem if ruta.stem != "best" else f"{ruta.parent.name}/{ruta.name}"
        descripcion = "Registrado al arrancar desde RUTA_MODELO."
        if ruta.is_file():
            try:
                self._registrar_archivo(nombre, ruta, ruta.name, descripcion, None, None,
                                        predeterminado=True)
                return
            except errores.PaqueteModeloInvalido as e:
                log.warning("El modelo inicial %s no carga: %s", ruta, e)
        modelo = Modelo(id=str(uuid.uuid4()), nombre=nombre, motor=MotorModelo.YOLO,
                        ruta=str(ruta), descripcion=descripcion,
                        gsd_m=self.gsd_por_defecto, archivo_origen=ruta.name,
                        tamano_bytes=ruta.stat().st_size if ruta.exists() else 0,
                        predeterminado=True)
        ok, motivo = self.catalogo.estado(modelo)
        if ok:
            self._validar_carga(modelo)
        else:
            log.warning("El modelo inicial %s no carga: %s", ruta, motivo)
            modelo.tam_entrada_px = self.tam_por_defecto
        self.repositorio.crear(modelo)

    # --- editar y retirar ------------------------------------------------------------
    def actualizar(self, id_modelo: str, nombre: str | None = None,
                   descripcion: str | None = None,
                   predeterminado: bool | None = None) -> ModeloConEstado:
        m = self._modelo(id_modelo)
        campos = {}
        if nombre is not None:
            if not nombre.strip():
                raise errores.DatosNoValidos("El nombre del modelo no puede quedar vacío.")
            campos["nombre"] = nombre.strip()
        if descripcion is not None:
            campos["descripcion"] = descripcion.strip()
        if campos:
            self.repositorio.actualizar(id_modelo, **campos)
        if predeterminado:
            ok, motivo = self.catalogo.estado(m)
            if not ok:
                raise errores.Conflicto(f"No se puede usar como predeterminado: {motivo}")
            self.repositorio.marcar_predeterminado(id_modelo)
        elif predeterminado is False and m.predeterminado:
            raise errores.Conflicto("Siempre tiene que haber un modelo predeterminado: marque "
                                    "otro como predeterminado en su lugar.")
        return self.obtener(id_modelo)

    def retirar(self, id_modelo: str) -> None:
        m = self._modelo(id_modelo)
        if self.ejecuciones.activas_con_modelo(id_modelo):
            raise errores.Conflicto("El modelo se está usando en una detección en curso. "
                                    "Espere a que termine o cancélela.")
        self.repositorio.retirar(id_modelo)
        self.catalogo.descargar(id_modelo)
        # El predeterminado pasa al más reciente que se pueda usar.
        if m.predeterminado:
            for otro in reversed(self.repositorio.listar()):
                if self.catalogo.estado(otro)[0]:
                    self.repositorio.marcar_predeterminado(otro.id)
                    break
        # Los archivos subidos se borran; el que vino de RUTA_MODELO no (está fuera de datos/).
        carpeta = self.dir_modelos / id_modelo
        if carpeta.exists():
            shutil.rmtree(carpeta, ignore_errors=True)
