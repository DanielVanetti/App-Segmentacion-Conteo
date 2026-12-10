"""
Correcciones de copas en el visor (RF-19 a RF-22, DD-07).

- Borrar y restaurar: borrado lógico (`eliminada`); la copa se conserva.
- Agregar, editar el contorno, dividir y unir son **operaciones**: no cambian una copa,
  la reemplazan. Las viejas quedan guardadas (con `reemplazada_por`) y las nuevas llevan el
  id de la operación. Así cada operación se puede deshacer y lo que dio el modelo no se
  pierde (sirve para medir su error y para reentrenar).

La geometría llega del visor en EPSG:5367 y se guarda en el CRS del ortomosaico (DD-04).
El corte y la unión se hacen aquí con Shapely: el resultado siempre es un polígono válido.
"""

import uuid
from dataclasses import dataclass, replace

from shapely import make_valid
from shapely.geometry import LineString, MultiPolygon, Polygon, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import split, unary_union

from app.dominio import errores
from app.dominio.modelos import CopaGuardada, Ejecucion, OrigenCopa, Ortomosaico
from app.dominio.puertos import RepositorioCopas, RepositorioProyectos
from app.servicios.servicio_copas import CRS_VISOR, CopaVisor, ServicioCopas, poligono_mayor

AREA_MIN_M2 = 0.05            # una copa más chica que esto es un clic accidental
FRACCION_MIN_CORTE = 0.02     # pedazos de un corte menores al 2 % se descartan (astillas)


@dataclass(frozen=True)
class ResultadoOperacion:
    operacion_id: str
    creadas: list[CopaVisor]
    reemplazadas: list[str]


@dataclass(frozen=True)
class ResultadoDeshacer:
    borradas: list[str]
    restauradas: list[str]


class ServicioCorrecciones:
    def __init__(self, copas: RepositorioCopas, proyectos: RepositorioProyectos,
                 visor: ServicioCopas):
        self.copas = copas
        self.proyectos = proyectos
        self.visor = visor            # reusa la última ejecución y la conversión a EPSG:5367

    # --- contexto ----------------------------------------------------------------
    def _ejecucion_actual(self, id_proyecto: str) -> tuple[Ortomosaico, Ejecucion]:
        if self.proyectos.obtener(id_proyecto) is None:
            raise errores.ProyectoNoEncontrado("El proyecto solicitado no existe.")
        orto = self.proyectos.obtener_ortomosaico(id_proyecto)
        ejecucion = self.visor.ultima_completada(id_proyecto, orto) if orto else None
        if orto is None or ejecucion is None:
            raise errores.Conflicto("El proyecto no tiene una detección completada que corregir.")
        return orto, ejecucion

    def _copa(self, id_proyecto: str, ejecucion: Ejecucion, id_copa: str) -> CopaGuardada:
        c = self.copas.obtener(id_copa)
        if c is None or c.proyecto_id != id_proyecto:
            raise errores.CopaNoEncontrada("La copa no existe en este proyecto.")
        if c.ejecucion_id != ejecucion.id:
            raise errores.Conflicto("La copa es de una detección anterior: ya no se puede corregir.")
        if c.reemplazada_por is not None:
            raise errores.Conflicto("La copa ya fue modificada. Recargue el visor.")
        return c

    def _visor(self, c: CopaGuardada) -> CopaVisor:
        v = self.visor._para_visor(c)
        if v is None:
            raise errores.DatosNoValidos("La geometría resultante quedó vacía.")
        return v

    # --- geometría ---------------------------------------------------------------
    def _a_origen(self, g: BaseGeometry, orto: Ortomosaico) -> BaseGeometry:
        crs = orto.metadatos.crs
        return self.visor.reproyectar(g, CRS_VISOR, crs) if crs else g

    @staticmethod
    def _area(g: BaseGeometry, orto: Ortomosaico) -> float | None:
        return round(g.area, 2) if orto.metadatos.proyectado else None

    def _poligono(self, geojson: dict, orto: Ortomosaico) -> Polygon:
        try:
            g = shape(geojson)
        except Exception as e:
            raise errores.DatosNoValidos("La geometría no es un GeoJSON válido.") from e
        if g.geom_type != "Polygon":
            raise errores.DatosNoValidos("La copa debe ser un polígono.")
        p = poligono_mayor(make_valid(self._a_origen(g, orto)))
        if p is None or (orto.metadatos.proyectado and p.area < AREA_MIN_M2):
            raise errores.DatosNoValidos(
                f"El polígono es demasiado chico (mínimo {AREA_MIN_M2} m²) o no es válido.")
        return p

    def _nueva(self, base: CopaGuardada | None, ejecucion: Ejecucion, orto: Ortomosaico,
               g: Polygon, numero: int, origen: OrigenCopa) -> CopaGuardada:
        return CopaGuardada(id=str(uuid.uuid4()), proyecto_id=ejecucion.proyecto_id,
                            ejecucion_id=ejecucion.id, numero=numero, geometria=g,
                            crs=orto.metadatos.crs, clase=base.clase if base else "arbol",
                            confianza=None, area_m2=self._area(g, orto), origen=origen)

    def _aplicar(self, reemplazar: list[CopaGuardada], nuevas: list[CopaGuardada]
                 ) -> ResultadoOperacion:
        operacion = str(uuid.uuid4())
        self.copas.aplicar_operacion(operacion, [c.id for c in reemplazar], nuevas)
        return ResultadoOperacion(
            operacion_id=operacion,
            creadas=[self._visor(replace(c, operacion_id=operacion)) for c in nuevas],
            reemplazadas=[c.id for c in reemplazar])

    # --- operaciones ---------------------------------------------------------------
    def marcar_eliminada(self, id_proyecto: str, id_copa: str, eliminada: bool) -> CopaVisor:
        """RF-19. Borrar o restaurar: no es operación, se revierte con el mismo PATCH."""
        _, ejecucion = self._ejecucion_actual(id_proyecto)
        c = self._copa(id_proyecto, ejecucion, id_copa)
        self.copas.marcar_eliminada(c.id, eliminada)
        return self._visor(replace(c, eliminada=eliminada))

    def agregar(self, id_proyecto: str, geometria: dict) -> ResultadoOperacion:
        """RF-20. Copa trazada a mano: `origen = manual`, sin confianza."""
        orto, ejecucion = self._ejecucion_actual(id_proyecto)
        p = self._poligono(geometria, orto)
        nueva = self._nueva(None, ejecucion, orto, p,
                            self.copas.siguiente_numero(ejecucion.id), OrigenCopa.MANUAL)
        return self._aplicar([], [nueva])

    def editar(self, id_proyecto: str, id_copa: str, geometria: dict) -> ResultadoOperacion:
        """RF-22. Nuevo contorno. Una automática pasa a `corregido`; una manual sigue manual."""
        orto, ejecucion = self._ejecucion_actual(id_proyecto)
        c = self._activa(id_proyecto, ejecucion, id_copa)
        p = self._poligono(geometria, orto)
        origen = OrigenCopa.MANUAL if c.origen == OrigenCopa.MANUAL else OrigenCopa.CORREGIDO
        nueva = self._nueva(c, ejecucion, orto, p, c.numero, origen)
        return self._aplicar([c], [nueva])

    def dividir(self, id_proyecto: str, id_copa: str, linea: dict) -> ResultadoOperacion:
        """RF-21. Una copa que juntó dos árboles se corta con una línea."""
        orto, ejecucion = self._ejecucion_actual(id_proyecto)
        c = self._activa(id_proyecto, ejecucion, id_copa)
        try:
            corte = shape(linea)
        except Exception as e:
            raise errores.DatosNoValidos("La línea de corte no es un GeoJSON válido.") from e
        if not isinstance(corte, LineString) or len(corte.coords) < 2:
            raise errores.DatosNoValidos("El corte debe ser una línea de al menos dos puntos.")
        corte = self._a_origen(corte, orto)
        original = poligono_mayor(make_valid(c.geometria))
        if original is None:
            raise errores.DatosNoValidos("La copa no tiene una geometría válida.")
        partes = [p for p in split(original, corte).geoms
                  if isinstance(p, Polygon) and p.area >= original.area * FRACCION_MIN_CORTE]
        if len(partes) < 2:
            raise errores.DatosNoValidos(
                "La línea de corte debe atravesar la copa de lado a lado.")
        primero = self.copas.siguiente_numero(ejecucion.id)
        nuevas = [self._nueva(c, ejecucion, orto, p, primero + i, OrigenCopa.CORREGIDO)
                  for i, p in enumerate(sorted(partes, key=lambda p: -p.area))]
        return self._aplicar([c], nuevas)

    def unir(self, id_proyecto: str, ids: list[str]) -> ResultadoOperacion:
        """RF-21. Varias copas que fragmentaron un árbol se juntan en una. Si no se tocan,
        queda la envolvente convexa del conjunto (cubre el hueco entre los pedazos)."""
        if len(set(ids)) < 2:
            raise errores.DatosNoValidos("Elija al menos dos copas distintas para unir.")
        orto, ejecucion = self._ejecucion_actual(id_proyecto)
        viejas = [self._activa(id_proyecto, ejecucion, i) for i in dict.fromkeys(ids)]
        union = make_valid(unary_union([c.geometria for c in viejas]))
        if isinstance(union, MultiPolygon) or poligono_mayor(union) is None:
            union = union.convex_hull
        p = poligono_mayor(union)
        if p is None:
            raise errores.DatosNoValidos("No se pudieron unir las copas.")
        origen = (OrigenCopa.MANUAL if all(c.origen == OrigenCopa.MANUAL for c in viejas)
                  else OrigenCopa.CORREGIDO)
        nueva = self._nueva(viejas[0], ejecucion, orto, p,
                            min(c.numero for c in viejas), origen)
        return self._aplicar(viejas, [nueva])

    def deshacer(self, id_proyecto: str, id_operacion: str) -> ResultadoDeshacer:
        _, ejecucion = self._ejecucion_actual(id_proyecto)
        borradas, restauradas = self.copas.deshacer_operacion(id_operacion, ejecucion.id)
        if not borradas and not restauradas:
            raise errores.OperacionNoEncontrada("La corrección no existe o ya se deshizo.")
        return ResultadoDeshacer(borradas=borradas, restauradas=restauradas)

    def _activa(self, id_proyecto: str, ejecucion: Ejecucion, id_copa: str) -> CopaGuardada:
        c = self._copa(id_proyecto, ejecucion, id_copa)
        if c.eliminada:
            raise errores.Conflicto("La copa está descartada: restáurela antes de corregirla.")
        return c
