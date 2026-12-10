/**
 * Ortomosaicos subidos durante la sesion simulada (RF-02). El fixture sigue
 * siendo la imagen del proyecto con datos; los demas proyectos reciben una copia
 * con el nombre y el tamano del archivo que se subio.
 */
import type { Ortomosaico } from "@/shared/api/types";
import { ORTOMOSAICO } from "./fixtures";

const SUBIDOS = new Map<string, Ortomosaico>();

export function ortomosaicoSubido(proyectoId: string): Ortomosaico | undefined {
  return SUBIDOS.get(proyectoId);
}

export function registrarOrtomosaico(
  proyectoId: string,
  archivo: { name: string; size: number },
): Ortomosaico {
  const ortomosaico: Ortomosaico = {
    ...ORTOMOSAICO,
    id: `om-subido-${SUBIDOS.size + 1}`,
    proyectoId,
    nombreArchivo: archivo.name,
    tamanoBytes: archivo.size,
    vuelo: null,
    subidoEn: new Date().toISOString(),
  };
  SUBIDOS.set(proyectoId, ortomosaico);
  return ortomosaico;
}

export function reiniciarOrtomosaicos(): void {
  SUBIDOS.clear();
}
