import { useMutation, useQueryClient } from "@tanstack/react-query";
import { subirOrtomosaico } from "@/shared/api/endpoints";
import { claveProyecto, claveProyectos } from "@/shared/api/claves";
import type { Ortomosaico } from "@/shared/api/types";
import { claveCopas } from "@/entities/copa";
import { claveOrtomosaico } from "@/entities/ortomosaico";
import { claveTrabajos } from "@/entities/trabajo";

/**
 * Sube el GeoTIFF del proyecto. Una imagen nueva reemplaza a la anterior, y con
 * ella dejan de valer las copas y la ultima deteccion: se refresca todo eso.
 */
export function useSubirOrtomosaico(proyectoId: string) {
  const cliente = useQueryClient();
  return useMutation<Ortomosaico, Error, File>({
    mutationFn: (archivo) => subirOrtomosaico(proyectoId, archivo),
    onSuccess: (ortomosaico) => {
      cliente.setQueryData(claveOrtomosaico(proyectoId), ortomosaico);
      void cliente.invalidateQueries({ queryKey: claveProyecto(proyectoId) });
      void cliente.invalidateQueries({ queryKey: claveProyectos });
      void cliente.invalidateQueries({ queryKey: claveCopas(proyectoId) });
      void cliente.invalidateQueries({ queryKey: claveTrabajos(proyectoId) });
    },
  });
}
