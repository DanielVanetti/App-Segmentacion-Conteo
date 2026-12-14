import { Pencil } from "lucide-react";
import { useId, useState, type FormEvent } from "react";
import type { Modelo } from "@/shared/api/types";
import { useActualizarModelo } from "@/entities/modelo";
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
  DialogTrigger,
} from "@/shared/ui/dialog";
import { Input } from "@/shared/ui/input";
import { Label } from "@/shared/ui/label";
import { Textarea } from "@/shared/ui/textarea";

function Formulario({ modelo, onCerrar }: { modelo: Modelo; onCerrar: () => void }) {
  const [nombre, setNombre] = useState(modelo.nombre);
  const [descripcion, setDescripcion] = useState(modelo.descripcion);
  const actualizar = useActualizarModelo(modelo.id);
  const idNombre = useId();
  const idDescripcion = useId();

  function alEnviar(evento: FormEvent) {
    evento.preventDefault();
    actualizar.mutate({ nombre, descripcion }, { onSuccess: onCerrar });
  }

  return (
    <form onSubmit={alEnviar}>
      <DialogHeader>
        <DialogTitle>Editar modelo</DialogTitle>
        <DialogDescription>
          El nombre es el que se ve al elegir el modelo y en el historial de
          detecciones. Los pesos no cambian.
        </DialogDescription>
      </DialogHeader>
      <div className="my-4 space-y-4">
        <div className="space-y-1.5">
          <Label htmlFor={idNombre}>Nombre</Label>
          <Input
            id={idNombre}
            value={nombre}
            onChange={(e) => setNombre(e.target.value)}
            required
            autoFocus
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={idDescripcion}>Descripcion</Label>
          <Textarea
            id={idDescripcion}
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
  );
}

/** Cambia nombre y descripcion de un modelo ya subido. */
export function EditarModelo({ modelo }: { modelo: Modelo }) {
  const [abierto, setAbierto] = useState(false);
  return (
    <Dialog open={abierto} onOpenChange={setAbierto}>
      <DialogTrigger asChild>
        <Button size="xs" variant="ghost" aria-label={`Editar ${modelo.nombre}`}>
          <Pencil aria-hidden />
          Editar
        </Button>
      </DialogTrigger>
      <DialogContent>
        {abierto ? <Formulario modelo={modelo} onCerrar={() => setAbierto(false)} /> : null}
      </DialogContent>
    </Dialog>
  );
}
