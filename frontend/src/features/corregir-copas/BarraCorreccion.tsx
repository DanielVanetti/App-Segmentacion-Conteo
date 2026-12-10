import {
  AlertTriangle,
  Check,
  Combine,
  Eye,
  EyeOff,
  Loader2,
  MousePointer2,
  Pencil,
  Plus,
  RotateCcw,
  Scissors,
  Trash2,
  Undo2,
  X,
  type LucideIcon,
} from "lucide-react";
import { useEffect } from "react";
import type { Copa } from "@/shared/api/types";
import { Alert, AlertDescription, AlertTitle } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { useCorreccionStore, type Herramienta } from "./correccionStore";
import type { CorreccionCopas } from "./useCorregirCopas";

const HERRAMIENTAS: {
  id: Herramienta;
  etiqueta: string;
  icono: LucideIcon;
  necesitaCopa: boolean;
}[] = [
  { id: "seleccionar", etiqueta: "Seleccionar", icono: MousePointer2, necesitaCopa: false },
  { id: "agregar", etiqueta: "Agregar", icono: Plus, necesitaCopa: false },
  { id: "editar", etiqueta: "Editar contorno", icono: Pencil, necesitaCopa: true },
  { id: "dividir", etiqueta: "Dividir", icono: Scissors, necesitaCopa: true },
  { id: "unir", etiqueta: "Unir", icono: Combine, necesitaCopa: false },
];

const AYUDA: Record<Herramienta, string> = {
  seleccionar:
    "Haga clic en una copa para ver sus datos. Supr la descarta y Ctrl+Z deshace.",
  agregar:
    "Haga clic en cada vertice del contorno y doble clic para cerrarlo. Esc cancela.",
  editar:
    "Arrastre los vertices (clic en un borde agrega uno; Alt+clic quita uno) y guarde.",
  dividir:
    "Trace una linea que atraviese la copa de lado a lado: clic en cada punto y doble clic para terminar.",
  unir: "Haga clic en las copas que son un mismo arbol y pulse Unir.",
};

export interface PropsBarraCorreccion {
  correccion: CorreccionCopas;
  seleccionada: Copa | null;
  onGuardarContorno: () => void;
  onUnir: () => void;
  onCancelar: () => void;
}

function enCampoDeTexto(objetivo: EventTarget | null): boolean {
  return (
    objetivo instanceof HTMLElement &&
    (objetivo.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(objetivo.tagName))
  );
}

/** Herramientas de correccion del visor (RF-19 a RF-22). */
export function BarraCorreccion({
  correccion,
  seleccionada,
  onGuardarContorno,
  onUnir,
  onCancelar,
}: PropsBarraCorreccion) {
  const herramienta = useCorreccionStore((e) => e.herramienta);
  const fijarHerramienta = useCorreccionStore((e) => e.fijarHerramienta);
  const mostrarDescartadas = useCorreccionStore((e) => e.mostrarDescartadas);
  const alternarDescartadas = useCorreccionStore((e) => e.alternarDescartadas);
  const paraUnir = useCorreccionStore((e) => e.paraUnir);
  const contornoPendiente = useCorreccionStore((e) => e.contornoPendiente !== null);

  const { pendiente, error, proximoDeshacer } = correccion;
  const copaEditable = seleccionada !== null && !seleccionada.eliminada;

  // Atajos de teclado. Se leen los valores en cada pulsacion, sin cierres viejos.
  useEffect(() => {
    const alPulsar = (e: KeyboardEvent) => {
      if (enCampoDeTexto(e.target) || pendiente) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        void correccion.deshacer();
      } else if (e.key === "Escape") {
        onCancelar();
      } else if (
        (e.key === "Delete" || e.key === "Supr") &&
        herramienta === "seleccionar" &&
        copaEditable
      ) {
        void correccion.marcarEliminada(seleccionada, true);
      }
    };
    window.addEventListener("keydown", alPulsar);
    return () => window.removeEventListener("keydown", alPulsar);
  }, [correccion, pendiente, herramienta, copaEditable, seleccionada, onCancelar]);

  return (
    <div className="space-y-2 rounded-lg border p-2" aria-label="Correccion de copas">
      <div className="flex flex-wrap items-center gap-1.5">
        <div role="toolbar" aria-label="Herramientas" className="flex flex-wrap gap-1">
          {HERRAMIENTAS.map(({ id, etiqueta, icono: Icono, necesitaCopa }) => (
            <Button
              key={id}
              size="sm"
              variant={herramienta === id ? "default" : "ghost"}
              aria-pressed={herramienta === id}
              disabled={pendiente || (necesitaCopa && !copaEditable)}
              title={necesitaCopa && !copaEditable ? "Seleccione primero una copa" : undefined}
              onClick={() => fijarHerramienta(id, seleccionada?.id)}
            >
              <Icono aria-hidden />
              {etiqueta}
            </Button>
          ))}
        </div>

        <span aria-hidden className="mx-1 h-5 w-px bg-border" />

        {seleccionada?.eliminada ? (
          <Button
            size="sm"
            variant="outline"
            disabled={pendiente}
            onClick={() => void correccion.marcarEliminada(seleccionada, false)}
          >
            <RotateCcw aria-hidden />
            Restaurar
          </Button>
        ) : (
          <Button
            size="sm"
            variant="destructive"
            disabled={pendiente || !copaEditable || herramienta !== "seleccionar"}
            onClick={() => seleccionada && void correccion.marcarEliminada(seleccionada, true)}
          >
            <Trash2 aria-hidden />
            Descartar
          </Button>
        )}

        <Button
          size="sm"
          variant="outline"
          disabled={pendiente || proximoDeshacer === null}
          title={proximoDeshacer ? `Deshacer: ${proximoDeshacer} (Ctrl+Z)` : "Nada que deshacer"}
          onClick={() => void correccion.deshacer()}
        >
          <Undo2 aria-hidden />
          Deshacer
        </Button>

        <Button
          size="sm"
          variant="ghost"
          aria-pressed={mostrarDescartadas}
          onClick={alternarDescartadas}
          className="ml-auto"
        >
          {mostrarDescartadas ? <EyeOff aria-hidden /> : <Eye aria-hidden />}
          {mostrarDescartadas ? "Ocultar descartadas" : "Mostrar descartadas"}
        </Button>
      </div>

      <div className="flex min-h-7 flex-wrap items-center gap-2 px-1">
        {pendiente ? (
          <Loader2 aria-label="Guardando" className="size-3.5 animate-spin text-muted-foreground" />
        ) : null}
        <p className="text-xs text-muted-foreground">{AYUDA[herramienta]}</p>

        {herramienta === "editar" && contornoPendiente ? (
          <div className="ml-auto flex gap-1">
            <Button size="xs" disabled={pendiente} onClick={onGuardarContorno}>
              <Check aria-hidden />
              Guardar contorno
            </Button>
            <Button size="xs" variant="ghost" disabled={pendiente} onClick={onCancelar}>
              <X aria-hidden />
              Cancelar
            </Button>
          </div>
        ) : null}

        {herramienta === "unir" ? (
          <div className="ml-auto flex gap-1">
            <Button
              size="xs"
              disabled={pendiente || paraUnir.length < 2}
              onClick={onUnir}
            >
              <Combine aria-hidden />
              Unir {paraUnir.length} copas
            </Button>
            <Button size="xs" variant="ghost" disabled={pendiente} onClick={onCancelar}>
              <X aria-hidden />
              Cancelar
            </Button>
          </div>
        ) : null}
      </div>

      {error ? (
        <Alert variant="destructive">
          <AlertTriangle aria-hidden />
          <AlertTitle>No se aplico la correccion</AlertTitle>
          <AlertDescription className="flex items-start justify-between gap-2">
            <span>{error.message}</span>
            <Button size="xs" variant="ghost" onClick={correccion.limpiarError}>
              Cerrar
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}
    </div>
  );
}
