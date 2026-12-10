import { beforeEach, describe, expect, it } from "vitest";
import { areaAnilloM2 } from "@/shared/lib/geometriaPlana";
import { PROYECTO_CON_DATOS } from "./fixtures";
import {
  ErrorCopas,
  agregar,
  copasDe,
  deshacer,
  dividir,
  editar,
  marcarEliminada,
  reiniciarCopas,
  unir,
} from "./copas";

const P = PROYECTO_CON_DATOS;

function cuadrado(x: number, y: number, lado: number): GeoJSON.Polygon {
  return {
    type: "Polygon",
    coordinates: [[[x, y], [x + lado, y], [x + lado, y + lado], [x, y + lado], [x, y]]],
  };
}

describe("correcciones simuladas", () => {
  beforeEach(reiniciarCopas);

  it("descartar no borra: la copa queda marcada", () => {
    const [c] = copasDe(P);
    const total = copasDe(P).length;
    marcarEliminada(P, c.id, true);
    expect(copasDe(P)).toHaveLength(total);
    expect(copasDe(P).find((x) => x.id === c.id)?.eliminada).toBe(true);
  });

  it("agregar y deshacer", () => {
    const total = copasDe(P).length;
    const op = agregar(P, cuadrado(0, 0, 3));
    expect(op.creadas[0]).toMatchObject({ origen: "manual", confianza: null, areaM2: 9 });
    expect(copasDe(P)).toHaveLength(total + 1);
    deshacer(P, op.operacionId);
    expect(copasDe(P)).toHaveLength(total);
  });

  it("dividir un poligono concavo conserva el area", () => {
    // Una "L": concava a proposito.
    const l: GeoJSON.Polygon = {
      type: "Polygon",
      coordinates: [[[0, 0], [4, 0], [4, 2], [2, 2], [2, 4], [0, 4], [0, 0]]],
    };
    const base = agregar(P, l).creadas[0];
    const op = dividir(P, base.id, {
      type: "LineString",
      coordinates: [[1, -1], [1, 5]],
    });
    expect(op.creadas).toHaveLength(2);
    const suma = op.creadas.reduce((s, c) => s + areaAnilloM2(c.geometria.coordinates[0] as [number, number][]), 0);
    expect(suma).toBeCloseTo(12, 5);
    expect(op.creadas.every((c) => c.origen === "corregido")).toBe(true);
  });

  it("una linea que no atraviesa la copa se rechaza sin cambiar nada", () => {
    const base = agregar(P, cuadrado(0, 0, 4)).creadas[0];
    const antes = copasDe(P).map((c) => c.id);
    for (const coordinates of [
      [[2, 2], [9, 2]], // empieza adentro
      [[9, -1], [9, 5]], // pasa por afuera
    ]) {
      expect(() => dividir(P, base.id, { type: "LineString", coordinates })).toThrow(
        /atravesar/,
      );
    }
    expect(copasDe(P).map((c) => c.id)).toEqual(antes);
  });

  it("unir dos copas separadas da su envolvente convexa", () => {
    const a = agregar(P, cuadrado(0, 0, 2)).creadas[0];
    const b = agregar(P, cuadrado(4, 0, 2)).creadas[0];
    const op = unir(P, [a.id, b.id]);
    expect(op.creadas[0].areaM2).toBe(12); // 6 m × 2 m
    expect(copasDe(P).some((c) => c.id === a.id)).toBe(false);
    deshacer(P, op.operacionId);
    expect(copasDe(P).filter((c) => [a.id, b.id].includes(c.id))).toHaveLength(2);
  });

  it("deshacer en desorden da conflicto", () => {
    const base = agregar(P, cuadrado(0, 0, 4)).creadas[0];
    const primera = editar(P, base.id, cuadrado(0, 0, 5));
    const segunda = dividir(P, primera.creadas[0].id, {
      type: "LineString",
      coordinates: [[2.5, -1], [2.5, 6]],
    });
    expect(() => deshacer(P, primera.operacionId)).toThrow(ErrorCopas);
    deshacer(P, segunda.operacionId);
    deshacer(P, primera.operacionId);
    expect(copasDe(P).some((c) => c.id === base.id)).toBe(true);
  });

  it("no se corrige una copa descartada", () => {
    const base = agregar(P, cuadrado(0, 0, 4)).creadas[0];
    marcarEliminada(P, base.id, true);
    expect(() => editar(P, base.id, cuadrado(0, 0, 3))).toThrow(/restaurela/);
  });
});
