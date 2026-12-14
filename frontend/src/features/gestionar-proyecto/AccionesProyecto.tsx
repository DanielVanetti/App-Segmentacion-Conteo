import { Pencil, Trash2 } from "lucide-react";
import { useId, useState, type FormEvent } from "react";
import { toast } from "sonner";
import type { Proyecto } from "@/shared/api/types";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/shared/ui/dialog";
import { Input } from "@/shared/ui/input";
import { Label } from "@/shared/ui/label";
import { Textarea } from "@/shared/ui/textarea";
import { useActualizarProyecto, useEliminarProyecto } from "./useGestionarProyecto";

function DialogoEditar({
  proyecto,
  onCerrar,
}: {
  proyecto: Proyecto;
  onCerrar: () => void;
}) {
  const [nombre, setNombre] = useState(proyecto.nombre);
  const [sitio, setSitio] = useState(proyecto.sitio);
  const [descripcion, setDescripcion] = useState(proyecto.descripcion);
  const actualizar = useActualizarProyecto(proyecto.id);
  const ids = { nombre: useId(), sitio: useId(), descripcion: useId() };

  function alEnviar(evento: FormEvent) {
    evento.preventDefault();
    actualizar.mutate(
      { nombre, sitio, descripcion },
      {
        onSuccess: (p) => {
          toast.success(`Proyecto "${p.nombre}" actualizado`);
          onCerrar();
        },
      },
    );
  }

  return (
    <DialogContent>
      <form onSubmit={alEnviar}>
        <DialogHeader>
          <DialogTitle>Editar proyecto</DialogTitle>
          <DialogDescription>
            Cambia solo los datos descriptivos: la imagen, las detecciones y
            las correcciones no se tocan.
          </DialogDescription>
        </DialogHeader>
        <div className="my-4 space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor={ids.nombre}>Nombre</Label>
            <Input
              id={ids.nombre}
              value={nombre}
              onChange={(e) => setNombre(e.target.value)}
              required
              autoFocus
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor={ids.sitio}>Sitio</Label>
            <Input id={ids.sitio} value={sitio} onChange={(e) => setSitio(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor={ids.descripcion}>Descripcion</Label>
            <Textarea
              id={ids.descripcion}
              value={descripcion}
              onChange={(e) => setDescripcion(e.target.value)}
              rows={3}
            />
          </div>
          {actualizar.isError ? (
            <Alert variant="destructive">
              <AlertDescription>{actualizar.error.message}</AlertDescription>
            </Alert>
          ) : null}
        </div>
        <DialogFooter>
          <DialogClose asChild>
            <Button type="button" variant="outline">
              Cancelar
            </Button>
          </DialogClose>
          <Button type="submit" disabled={actualizar.isPending || !nombre.trim()}>
            {actualizar.isPending ? "Guardando…" : "Guardar cambios"}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  );
}

function DialogoEliminar({
  proyecto,
  onCerrar,
}: {
  proyecto: Proyecto;
  onCerrar: () => void;
}) {
  const eliminar = useEliminarProyecto(proyecto.id);
  const [confirmacion, setConfirmacion] = useState("");
  const idConfirmacion = useId();
  const coincide = confirmacion.trim() === proyecto.nombre.trim();

  function alEnviar(evento: FormEvent) {
    evento.preventDefault();
    eliminar.mutate(undefined, {
      onSuccess: () => {
        toast.success(`Proyecto "${proyecto.nombre}" borrado`);
        onCerrar();
      },
    });
  }

  return (
    <DialogContent>
      <form onSubmit={alEnviar}>
        <DialogHeader>
          <DialogTitle>Borrar "{proyecto.nombre}"</DialogTitle>
          <DialogDescription>
            Se borran el ortomosaico, todas las detecciones y las correcciones
            hechas en el visor. No se puede deshacer.
          </DialogDescription>
        </DialogHeader>
        <div className="my-4 space-y-1.5">
          <Label htmlFor={idConfirmacion}>
            Escriba el nombre del proyecto para confirmar
          </Label>
          <Input
            id={idConfirmacion}
            value={confirmacion}
            onChange={(e) => setConfirmacion(e.target.value)}
            placeholder={proyecto.nombre}
            autoComplete="off"
            autoFocus
          />
          {eliminar.isError ? (
            <Alert variant="destructive" className="mt-3">
              <AlertDescription>{eliminar.error.message}</AlertDescription>
            </Alert>
          ) : null}
        </div>
        <DialogFooter>
          <DialogClose asChild>
            <Button type="button" variant="outline">
              Cancelar
            </Button>
          </DialogClose>
          <Button
            type="submit"
            variant="destructive"
            disabled={!coincide || eliminar.isPending}
          >
            {eliminar.isPending ? "Borrando…" : "Borrar proyecto"}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  );
}

/** Editar y borrar un proyecto desde su tarjeta (RF-01). */
export function AccionesProyecto({ proyecto }: { proyecto: Proyecto }) {
  const [abierto, setAbierto] = useState<"editar" | "eliminar" | null>(null);
  const cerrar = () => setAbierto(null);

  return (
    <div className="flex gap-0.5">
      <Button
        size="icon-xs"
        variant="ghost"
        aria-label={`Editar ${proyecto.nombre}`}
        title="Editar"
        onClick={() => setAbierto("editar")}
      >
        <Pencil aria-hidden />
      </Button>
      <Button
        size="icon-xs"
        variant="ghost"
        aria-label={`Borrar ${proyecto.nombre}`}
        title="Borrar"
        onClick={() => setAbierto("eliminar")}
      >
        <Trash2 aria-hidden />
      </Button>
      <Dialog open={abierto !== null} onOpenChange={(v) => !v && cerrar()}>
        {abierto === "editar" ? <DialogoEditar proyecto={proyecto} onCerrar={cerrar} /> : null}
        {abierto === "eliminar" ? (
          <DialogoEliminar proyecto={proyecto} onCerrar={cerrar} />
        ) : null}
      </Dialog>
    </div>
  );
}
