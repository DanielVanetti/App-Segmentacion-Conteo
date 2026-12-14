import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  actualizarModelo,
  listarModelos,
  retirarModelo,
  subirModelo,
} from "@/shared/api/endpoints";
import type { Modelo, MotorModelo, NuevoModelo } from "@/shared/api/types";
import { claveModelos } from "@/shared/api/claves";

/** Catalogo de modelos entrenados que se pueden elegir al lanzar la deteccion. */
export function useModelos() {
  return useQuery<Modelo[]>({
    queryKey: claveModelos,
    queryFn: listarModelos,
  });
}

export const ETIQUETA_MOTOR: Record<MotorModelo, string> = {
  yolo: "YOLO",
  detectree2: "detectree2",
};

/** El que el servidor usa si no se elige otro. */
export function modeloPredeterminado(modelos: Modelo[] | undefined): Modelo | null {
  return modelos?.find((m) => m.predeterminado) ?? null;
}

export function useSubirModelo() {
  const cliente = useQueryClient();
  return useMutation<Modelo, Error, NuevoModelo>({
    mutationFn: subirModelo,
    onSuccess: () => {
      void cliente.invalidateQueries({ queryKey: claveModelos });
    },
  });
}

export function useMarcarPredeterminado() {
  const cliente = useQueryClient();
  return useMutation<Modelo, Error, string>({
    mutationFn: (modeloId) => actualizarModelo(modeloId, { predeterminado: true }),
    onSuccess: () => {
      void cliente.invalidateQueries({ queryKey: claveModelos });
    },
  });
}

export function useRetirarModelo() {
  const cliente = useQueryClient();
  return useMutation<void, Error, string>({
    mutationFn: retirarModelo,
    onSuccess: () => {
      void cliente.invalidateQueries({ queryKey: claveModelos });
    },
  });
}

export function useActualizarModelo(modeloId: string) {
  const cliente = useQueryClient();
  return useMutation<Modelo, Error, { nombre: string; descripcion: string }>({
    mutationFn: (cambios) => actualizarModelo(modeloId, cambios),
    onSuccess: () => {
      void cliente.invalidateQueries({ queryKey: claveModelos });
    },
  });
}
