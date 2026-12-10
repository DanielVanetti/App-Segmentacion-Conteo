import { useQuery } from "@tanstack/react-query";
import { ErrorApi } from "@/shared/api/client";
import { obtenerOrtomosaico } from "@/shared/api/endpoints";
import type { Ortomosaico } from "@/shared/api/types";

export function claveOrtomosaico(proyectoId: string) {
  return ["ortomosaico", proyectoId] as const;
}

/** Un 4xx (p. ej. 404: el proyecto aun no tiene imagen) no cambia al reintentar. */
function reintentar(intentos: number, error: Error): boolean {
  if (error instanceof ErrorApi && error.status >= 400 && error.status < 500) return false;
  return intentos < 3;
}

export function useOrtomosaico(proyectoId: string) {
  return useQuery<Ortomosaico>({
    queryKey: claveOrtomosaico(proyectoId),
    queryFn: () => obtenerOrtomosaico(proyectoId),
    retry: reintentar,
  });
}
