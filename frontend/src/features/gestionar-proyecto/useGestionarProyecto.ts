import { useMutation, useQueryClient } from "@tanstack/react-query";
import { actualizarProyecto, eliminarProyecto } from "@/shared/api/endpoints";
import { claveProyecto, claveProyectos } from "@/shared/api/claves";
import type { NuevoProyecto, Proyecto } from "@/shared/api/types";

export function useActualizarProyecto(proyectoId: string) {
  const cliente = useQueryClient();
  return useMutation<Proyecto, Error, Partial<NuevoProyecto>>({
    mutationFn: (cambios) => actualizarProyecto(proyectoId, cambios),
    onSuccess: (proyecto) => {
      cliente.setQueryData(claveProyecto(proyectoId), proyecto);
      void cliente.invalidateQueries({ queryKey: claveProyectos });
    },
  });
}

/** Al borrar se olvida todo lo que el cliente tenia guardado de ese proyecto. */
export function useEliminarProyecto(proyectoId: string) {
  const cliente = useQueryClient();
  return useMutation<void, Error, void>({
    mutationFn: () => eliminarProyecto(proyectoId),
    onSuccess: () => {
      cliente.setQueryData<Proyecto[]>(claveProyectos, (lista) =>
        lista?.filter((p) => p.id !== proyectoId),
      );
      cliente.removeQueries({
        predicate: (q) => q.queryKey.includes(proyectoId),
      });
      void cliente.invalidateQueries({ queryKey: claveProyectos });
    },
  });
}
