import { http, HttpResponse } from "msw";
import type {
  Copa,
  CopasDeshechas,
  OperacionCopas,
  RespuestaError,
} from "@/shared/api/types";
import {
  ErrorCopas,
  agregar,
  copasDe,
  deshacer,
  dividir,
  editar,
  marcarEliminada,
  unir,
} from "../copas";
import { BASE } from "./estado";

/** Convierte los errores de la simulacion en la misma respuesta que da el servidor. */
function responder<T extends object>(accion: () => T, status = 200): Response {
  try {
    return HttpResponse.json<T>(accion(), { status });
  } catch (e) {
    if (!(e instanceof ErrorCopas)) throw e;
    return HttpResponse.json<RespuestaError>(
      { mensaje: e.message, detalle: null },
      { status: e.status },
    );
  }
}

const p = (params: Record<string, unknown>, clave: string) => String(params[clave]);

export const handlersCopas = [
  /* RF-13. Incluye las descartadas; no las reemplazadas por una correccion. */
  http.get(`${BASE}/proyectos/:proyectoId/copas`, ({ params }) =>
    HttpResponse.json<Copa[]>(copasDe(p(params, "proyectoId"))),
  ),

  http.post(`${BASE}/proyectos/:proyectoId/copas`, async ({ params, request }) => {
    const { geometria } = (await request.json()) as { geometria: GeoJSON.Polygon };
    return responder<OperacionCopas>(() => agregar(p(params, "proyectoId"), geometria), 201);
  }),

  http.post(`${BASE}/proyectos/:proyectoId/copas/union`, async ({ params, request }) => {
    const { copaIds } = (await request.json()) as { copaIds: string[] };
    return responder<OperacionCopas>(() => unir(p(params, "proyectoId"), copaIds));
  }),

  http.post(
    `${BASE}/proyectos/:proyectoId/copas/operaciones/:operacionId/deshacer`,
    ({ params }) =>
      responder<CopasDeshechas>(() =>
        deshacer(p(params, "proyectoId"), p(params, "operacionId")),
      ),
  ),

  http.patch(`${BASE}/proyectos/:proyectoId/copas/:copaId`, async ({ params, request }) => {
    const { eliminada } = (await request.json()) as { eliminada: boolean };
    return responder<Copa>(() =>
      marcarEliminada(p(params, "proyectoId"), p(params, "copaId"), eliminada),
    );
  }),

  http.put(
    `${BASE}/proyectos/:proyectoId/copas/:copaId/geometria`,
    async ({ params, request }) => {
      const { geometria } = (await request.json()) as { geometria: GeoJSON.Polygon };
      return responder<OperacionCopas>(() =>
        editar(p(params, "proyectoId"), p(params, "copaId"), geometria),
      );
    },
  ),

  http.post(
    `${BASE}/proyectos/:proyectoId/copas/:copaId/division`,
    async ({ params, request }) => {
      const { linea } = (await request.json()) as { linea: GeoJSON.LineString };
      return responder<OperacionCopas>(() =>
        dividir(p(params, "proyectoId"), p(params, "copaId"), linea),
      );
    },
  ),
];
