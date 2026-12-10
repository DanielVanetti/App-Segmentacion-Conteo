/**
 * Copas mutables de la API simulada: descartar, agregar, editar, dividir, unir
 * y deshacer (RF-19 a RF-22). Imita al servidor: cada correccion reemplaza
 * copas y guarda las viejas para poder deshacerla. La geometria es una
 * aproximacion sencilla (corte por semiplano, union por envolvente convexa);
 * la de verdad la hace el back end con Shapely.
 *
 * `reiniciarCopas()` lo devuelve al punto de partida entre pruebas.
 */
import type { Copa, CopasDeshechas, OperacionCopas } from "@/shared/api/types";
import {
  areaAnilloM2,
  centroideAnillo,
  diametroEquivalenteM,
} from "@/shared/lib/geometriaPlana";
import { COPAS, PROYECTO_CON_DATOS } from "./fixtures";

type Punto = [number, number];

interface Operacion {
  proyectoId: string;
  creadas: string[];
  reemplazadas: Copa[];
}

const POR_PROYECTO = new Map<string, Copa[]>();
const OPERACIONES = new Map<string, Operacion>();
let contador = 0;

export class ErrorCopas extends Error {
  readonly status: number;

  constructor(mensaje: string, status: number) {
    super(mensaje);
    this.status = status;
  }
}

export function reiniciarCopas(): void {
  POR_PROYECTO.clear();
  OPERACIONES.clear();
  contador = 0;
}

export function copasDe(proyectoId: string): Copa[] {
  let copas = POR_PROYECTO.get(proyectoId);
  if (!copas) {
    copas = proyectoId === PROYECTO_CON_DATOS ? COPAS.map((c) => ({ ...c })) : [];
    POR_PROYECTO.set(proyectoId, copas);
  }
  return copas;
}

function buscar(proyectoId: string, copaId: string): Copa {
  const copa = copasDe(proyectoId).find((c) => c.id === copaId);
  if (!copa) throw new ErrorCopas("La copa no existe en este proyecto.", 404);
  return copa;
}

function activa(proyectoId: string, copaId: string): Copa {
  const copa = buscar(proyectoId, copaId);
  if (copa.eliminada) {
    throw new ErrorCopas(
      "La copa esta descartada: restaurela antes de corregirla.",
      409,
    );
  }
  return copa;
}

function cerrar(puntos: Punto[]): Punto[] {
  const [x0, y0] = puntos[0];
  const [xn, yn] = puntos[puntos.length - 1];
  return x0 === xn && y0 === yn ? puntos : [...puntos, puntos[0]];
}

function nuevaCopa(
  proyectoId: string,
  anillo: Punto[],
  origen: Copa["origen"],
): Copa {
  const cerrado = cerrar(anillo);
  const areaM2 = areaAnilloM2(cerrado);
  contador += 1;
  return {
    id: `copa-sim-${contador}`,
    proyectoId,
    geometria: { type: "Polygon", coordinates: [cerrado] },
    confianza: null,
    areaM2: Math.round(areaM2 * 100) / 100,
    diametroM: Math.round(diametroEquivalenteM(areaM2) * 100) / 100,
    centroide: centroideAnillo(cerrado) as Punto,
    origen,
    eliminada: false,
  };
}

function aplicar(
  proyectoId: string,
  viejas: Copa[],
  nuevas: Copa[],
): OperacionCopas {
  const copas = copasDe(proyectoId);
  const ids = new Set(viejas.map((c) => c.id));
  const restantes = copas.filter((c) => !ids.has(c.id));
  copas.splice(0, copas.length, ...restantes, ...nuevas);
  contador += 1;
  const operacionId = `op-sim-${contador}`;
  OPERACIONES.set(operacionId, {
    proyectoId,
    creadas: nuevas.map((c) => c.id),
    reemplazadas: viejas,
  });
  return { operacionId, creadas: nuevas, reemplazadas: [...ids] };
}

function anilloDe(geometria: GeoJSON.Polygon): Punto[] {
  return geometria.coordinates[0].map(([x, y]) => [x, y] as Punto);
}

/* --- Operaciones ---------------------------------------------------------- */

export function marcarEliminada(
  proyectoId: string,
  copaId: string,
  eliminada: boolean,
): Copa {
  const copa = buscar(proyectoId, copaId);
  copa.eliminada = eliminada;
  return { ...copa };
}

export function agregar(
  proyectoId: string,
  geometria: GeoJSON.Polygon,
): OperacionCopas {
  const copa = nuevaCopa(proyectoId, anilloDe(geometria), "manual");
  if (copa.areaM2 < 0.05) {
    throw new ErrorCopas("El poligono es demasiado chico (minimo 0.05 m2).", 422);
  }
  return aplicar(proyectoId, [], [copa]);
}

export function editar(
  proyectoId: string,
  copaId: string,
  geometria: GeoJSON.Polygon,
): OperacionCopas {
  const vieja = activa(proyectoId, copaId);
  const origen = vieja.origen === "manual" ? "manual" : "corregido";
  return aplicar(proyectoId, [vieja], [
    nuevaCopa(proyectoId, anilloDe(geometria), origen),
  ]);
}

/** Sutherland–Hodgman contra el semiplano izquierdo (signo +1) o derecho (-1). */
function recortar(anillo: Punto[], a: Punto, b: Punto, signo: number): Punto[] {
  const lado = ([x, y]: Punto) =>
    signo * ((b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]));
  const salida: Punto[] = [];
  const abierto = anillo.slice(0, -1);
  abierto.forEach((p, i) => {
    const q = abierto[(i + 1) % abierto.length];
    const lp = lado(p);
    const lq = lado(q);
    if (lp >= 0) salida.push(p);
    if (lp * lq < 0) {
      const t = lp / (lp - lq);
      salida.push([p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])]);
    }
  });
  return salida.length >= 3 ? cerrar(salida) : [];
}

function dentro([x, y]: Punto, anillo: Punto[]): boolean {
  let adentro = false;
  for (let i = 0, j = anillo.length - 1; i < anillo.length; j = i++) {
    const [xi, yi] = anillo[i];
    const [xj, yj] = anillo[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) {
      adentro = !adentro;
    }
  }
  return adentro;
}

export function dividir(
  proyectoId: string,
  copaId: string,
  linea: GeoJSON.LineString,
): OperacionCopas {
  const vieja = activa(proyectoId, copaId);
  const anillo = anilloDe(vieja.geometria);
  const a = linea.coordinates[0] as Punto;
  const b = linea.coordinates[linea.coordinates.length - 1] as Punto;
  const partes = [recortar(anillo, a, b, 1), recortar(anillo, a, b, -1)];
  const minimo = areaAnilloM2(anillo) * 0.02;
  if (
    dentro(a, anillo) ||
    dentro(b, anillo) ||
    partes.some((p) => p.length === 0 || areaAnilloM2(p) < minimo)
  ) {
    throw new ErrorCopas(
      "La linea de corte debe atravesar la copa de lado a lado.",
      422,
    );
  }
  return aplicar(
    proyectoId,
    [vieja],
    partes.map((p) => nuevaCopa(proyectoId, p, "corregido")),
  );
}

/** Cadena monotona de Andrew. */
function envolventeConvexa(puntos: Punto[]): Punto[] {
  const p = [...puntos].sort((u, v) => u[0] - v[0] || u[1] - v[1]);
  const cruz = (o: Punto, u: Punto, v: Punto) =>
    (u[0] - o[0]) * (v[1] - o[1]) - (u[1] - o[1]) * (v[0] - o[0]);
  const mitad = (lista: Punto[]) => {
    const h: Punto[] = [];
    for (const q of lista) {
      while (h.length >= 2 && cruz(h[h.length - 2], h[h.length - 1], q) <= 0) h.pop();
      h.push(q);
    }
    h.pop();
    return h;
  };
  return cerrar([...mitad(p), ...mitad([...p].reverse())]);
}

export function unir(proyectoId: string, copaIds: string[]): OperacionCopas {
  const ids = [...new Set(copaIds)];
  if (ids.length < 2) {
    throw new ErrorCopas("Elija al menos dos copas distintas para unir.", 422);
  }
  const viejas = ids.map((id) => activa(proyectoId, id));
  const puntos = viejas.flatMap((c) => anilloDe(c.geometria));
  const origen = viejas.every((c) => c.origen === "manual") ? "manual" : "corregido";
  return aplicar(proyectoId, viejas, [
    nuevaCopa(proyectoId, envolventeConvexa(puntos), origen),
  ]);
}

export function deshacer(proyectoId: string, operacionId: string): CopasDeshechas {
  const op = OPERACIONES.get(operacionId);
  if (!op || op.proyectoId !== proyectoId) {
    throw new ErrorCopas("La correccion no existe o ya se deshizo.", 404);
  }
  const copas = copasDe(proyectoId);
  const presentes = new Set(copas.map((c) => c.id));
  if (op.creadas.some((id) => !presentes.has(id))) {
    throw new ErrorCopas(
      "Despues de esta correccion se hizo otra sobre las mismas copas: deshaga primero la mas reciente.",
      409,
    );
  }
  const creadas = new Set(op.creadas);
  copas.splice(
    0,
    copas.length,
    ...copas.filter((c) => !creadas.has(c.id)),
    ...op.reemplazadas,
  );
  OPERACIONES.delete(operacionId);
  return {
    borradas: op.creadas,
    restauradas: op.reemplazadas.map((c) => c.id),
  };
}
