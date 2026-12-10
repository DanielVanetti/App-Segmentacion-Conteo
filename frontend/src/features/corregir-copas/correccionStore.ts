import { create } from "zustand";

/**
 * Herramienta activa del visor y pila de deshacer (Fase 6 y 7).
 *
 * El historial es de la sesion: al recargar se pierde, pero nada se pierde en
 * el servidor (las copas reemplazadas siguen guardadas y las descartadas se
 * pueden restaurar con "Mostrar descartadas").
 */
export type Herramienta = "seleccionar" | "agregar" | "editar" | "dividir" | "unir";

export type EntradaHistorial =
  | { tipo: "eliminada"; copaId: string; antes: boolean; descripcion: string }
  | { tipo: "operacion"; operacionId: string; descripcion: string };

export const MAX_HISTORIAL = 50;

interface EstadoCorreccion {
  proyectoId: string | null;
  herramienta: Herramienta;
  historial: EntradaHistorial[];
  mostrarDescartadas: boolean;
  /** Copas marcadas con la herramienta Unir. */
  paraUnir: string[];
  /** Contorno movido con la herramienta Editar, todavia sin guardar (EPSG:5367). */
  contornoPendiente: GeoJSON.Polygon | null;
  /** Cambiar de proyecto vacia el historial: deshacer no cruza proyectos. */
  usarProyecto: (proyectoId: string) => void;
  /** Cambiar de herramienta descarta lo que estaba a medias. `semilla` es la
   * copa seleccionada: al pasar a Unir queda marcada. */
  fijarHerramienta: (herramienta: Herramienta, semilla?: string | null) => void;
  alternarParaUnir: (copaId: string) => void;
  fijarContorno: (contorno: GeoJSON.Polygon | null) => void;
  alternarDescartadas: () => void;
  apilar: (entrada: EntradaHistorial) => void;
  desapilar: () => EntradaHistorial | undefined;
}

export const useCorreccionStore = create<EstadoCorreccion>((set, get) => ({
  proyectoId: null,
  herramienta: "seleccionar",
  historial: [],
  mostrarDescartadas: false,
  paraUnir: [],
  contornoPendiente: null,
  usarProyecto: (proyectoId) => {
    if (get().proyectoId === proyectoId) return;
    set({
      proyectoId,
      herramienta: "seleccionar",
      historial: [],
      mostrarDescartadas: false,
      paraUnir: [],
      contornoPendiente: null,
    });
  },
  fijarHerramienta: (herramienta, semilla) =>
    set({
      herramienta,
      paraUnir: herramienta === "unir" && semilla ? [semilla] : [],
      contornoPendiente: null,
    }),
  alternarParaUnir: (copaId) =>
    set((e) => ({
      paraUnir: e.paraUnir.includes(copaId)
        ? e.paraUnir.filter((id) => id !== copaId)
        : [...e.paraUnir, copaId],
    })),
  fijarContorno: (contornoPendiente) => set({ contornoPendiente }),
  alternarDescartadas: () => set((e) => ({ mostrarDescartadas: !e.mostrarDescartadas })),
  apilar: (entrada) =>
    set((e) => ({ historial: [...e.historial, entrada].slice(-MAX_HISTORIAL) })),
  desapilar: () => {
    const { historial } = get();
    const ultima = historial[historial.length - 1];
    if (ultima) set({ historial: historial.slice(0, -1) });
    return ultima;
  },
}));
