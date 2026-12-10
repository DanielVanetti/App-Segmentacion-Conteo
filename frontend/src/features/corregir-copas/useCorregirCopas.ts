import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import {
  crearCopa,
  deshacerOperacionCopas,
  dividirCopa,
  editarContornoCopa,
  marcarCopaEliminada,
  unirCopas,
} from "@/shared/api/endpoints";
import type { Copa, OperacionCopas } from "@/shared/api/types";
import { claveCopas } from "@/entities/copa";
import { useCorreccionStore, type EntradaHistorial } from "./correccionStore";

type Accion =
  | { tipo: "eliminada"; copa: Copa; eliminada: boolean }
  | { tipo: "agregar"; geometria: GeoJSON.Polygon }
  | { tipo: "editar"; copaId: string; geometria: GeoJSON.Polygon }
  | { tipo: "dividir"; copaId: string; linea: GeoJSON.LineString }
  | { tipo: "unir"; copaIds: string[] }
  | { tipo: "deshacer"; entrada: EntradaHistorial };

/** Lo que devuelve una correccion: las copas nuevas, para seleccionarlas. */
export interface Resultado {
  creadas: Copa[];
}

const DESCRIPCION: Record<Exclude<Accion["tipo"], "eliminada" | "deshacer">, string> = {
  agregar: "Agregar copa",
  editar: "Editar contorno",
  dividir: "Dividir copa",
  unir: "Unir copas",
};

async function ejecutar(proyectoId: string, a: Accion): Promise<OperacionCopas | Copa | null> {
  switch (a.tipo) {
    case "eliminada":
      return marcarCopaEliminada(proyectoId, a.copa.id, a.eliminada);
    case "agregar":
      return crearCopa(proyectoId, a.geometria);
    case "editar":
      return editarContornoCopa(proyectoId, a.copaId, a.geometria);
    case "dividir":
      return dividirCopa(proyectoId, a.copaId, a.linea);
    case "unir":
      return unirCopas(proyectoId, a.copaIds);
    case "deshacer":
      if (a.entrada.tipo === "eliminada") {
        await marcarCopaEliminada(proyectoId, a.entrada.copaId, a.entrada.antes);
      } else {
        await deshacerOperacionCopas(proyectoId, a.entrada.operacionId);
      }
      return null;
  }
}

/**
 * Correcciones de copas (RF-19 a RF-22). Cada una va al servidor, se apila para
 * deshacer y refresca las copas del visor (y con ellas las metricas).
 */
export function useCorregirCopas(proyectoId: string) {
  const cliente = useQueryClient();
  const apilar = useCorreccionStore((e) => e.apilar);
  const desapilar = useCorreccionStore((e) => e.desapilar);
  const historial = useCorreccionStore((e) => e.historial);

  const mutacion = useMutation<OperacionCopas | Copa | null, Error, Accion>({
    mutationFn: (accion) => ejecutar(proyectoId, accion),
    onSuccess: (respuesta, accion) => {
      if (accion.tipo === "eliminada") {
        apilar({
          tipo: "eliminada",
          copaId: accion.copa.id,
          antes: accion.copa.eliminada,
          descripcion: accion.eliminada ? "Descartar copa" : "Restaurar copa",
        });
      } else if (accion.tipo !== "deshacer" && respuesta && "operacionId" in respuesta) {
        apilar({
          tipo: "operacion",
          operacionId: respuesta.operacionId,
          descripcion: DESCRIPCION[accion.tipo],
        });
      }
    },
    onError: (_e, accion) => {
      // Si deshacer falla, la entrada vuelve a la pila para poder reintentar.
      if (accion.tipo === "deshacer") apilar(accion.entrada);
    },
    onSettled: () => cliente.invalidateQueries({ queryKey: claveCopas(proyectoId) }),
  });

  const correr = useCallback(
    async (accion: Accion): Promise<Resultado | null> => {
      try {
        const r = await mutacion.mutateAsync(accion);
        return { creadas: r && "operacionId" in r ? r.creadas : [] };
      } catch {
        return null; // el error queda en `error` para mostrarlo
      }
    },
    [mutacion],
  );

  const deshacer = useCallback(async () => {
    const entrada = desapilar();
    if (!entrada) return null;
    return correr({ tipo: "deshacer", entrada });
  }, [desapilar, correr]);

  return {
    marcarEliminada: (copa: Copa, eliminada: boolean) =>
      correr({ tipo: "eliminada", copa, eliminada }),
    agregar: (geometria: GeoJSON.Polygon) => correr({ tipo: "agregar", geometria }),
    editar: (copaId: string, geometria: GeoJSON.Polygon) =>
      correr({ tipo: "editar", copaId, geometria }),
    dividir: (copaId: string, linea: GeoJSON.LineString) =>
      correr({ tipo: "dividir", copaId, linea }),
    unir: (copaIds: string[]) => correr({ tipo: "unir", copaIds }),
    deshacer,
    proximoDeshacer: historial[historial.length - 1]?.descripcion ?? null,
    pendiente: mutacion.isPending,
    error: mutacion.error,
    limpiarError: mutacion.reset,
  };
}

export type CorreccionCopas = ReturnType<typeof useCorregirCopas>;
