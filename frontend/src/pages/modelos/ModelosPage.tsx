import { Star, Trash2 } from "lucide-react";
import { useState } from "react";
import type { Modelo } from "@/shared/api/types";
import {
  ETIQUETA_MOTOR,
  useMarcarPredeterminado,
  useModelos,
  useRetirarModelo,
} from "@/entities/modelo";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/shared/ui/card";
import { Skeleton } from "@/shared/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/shared/ui/table";
import { formatearBytes, formatearFecha } from "@/shared/lib/formato";
import { EditarModelo } from "./EditarModelo";
import { SubirModelo } from "./SubirModelo";

function FilaModelo({ modelo }: { modelo: Modelo }) {
  const marcar = useMarcarPredeterminado();
  const retirar = useRetirarModelo();
  const [confirmando, setConfirmando] = useState(false);
  const error = marcar.error ?? retirar.error;

  return (
    <TableRow>
      <TableCell className="align-top">
        <p className="font-medium">{modelo.nombre}</p>
        {modelo.descripcion ? (
          <p className="text-xs text-muted-foreground">{modelo.descripcion}</p>
        ) : null}
        <p className="text-xs text-muted-foreground">
          {modelo.archivoOrigen} · {formatearBytes(modelo.tamanoBytes)} ·{" "}
          {formatearFecha(modelo.creadoEn)}
        </p>
        {error ? (
          <p className="text-xs text-destructive">{error.message}</p>
        ) : null}
      </TableCell>
      <TableCell className="align-top">{ETIQUETA_MOTOR[modelo.motor]}</TableCell>
      <TableCell className="align-top text-xs">
        {modelo.clases.length ? (
          <>
            {modelo.clases.join(", ")}
            <br />
            <span className="text-muted-foreground">
              cuenta: {modelo.clasesContadas.join(", ") || "—"}
            </span>
          </>
        ) : (
          "—"
        )}
      </TableCell>
      <TableCell className="align-top text-xs tabular-nums">
        {modelo.tamEntradaPx ? `${modelo.tamEntradaPx} px` : "—"}
        {modelo.gsdM ? ` · ${modelo.gsdM} m/pixel` : ""}
      </TableCell>
      <TableCell className="max-w-64 align-top">
        {modelo.disponible ? (
          <Badge variant="secondary">Disponible</Badge>
        ) : (
          <>
            <Badge variant="destructive">No disponible</Badge>
            <p className="mt-1 text-xs whitespace-normal text-muted-foreground">
              {modelo.motivo}
            </p>
          </>
        )}
      </TableCell>
      <TableCell className="align-top">
        <div className="flex flex-col items-end gap-1.5">
          {modelo.predeterminado ? (
            <Badge>Predeterminado</Badge>
          ) : (
            <Button
              size="xs"
              variant="outline"
              disabled={!modelo.disponible || marcar.isPending}
              onClick={() => marcar.mutate(modelo.id)}
            >
              <Star aria-hidden />
              Predeterminado
            </Button>
          )}
          <EditarModelo modelo={modelo} />
          {confirmando ? (
            <div className="flex gap-1">
              <Button
                size="xs"
                variant="destructive"
                disabled={retirar.isPending}
                onClick={() => retirar.mutate(modelo.id)}
              >
                Confirmar
              </Button>
              <Button size="xs" variant="ghost" onClick={() => setConfirmando(false)}>
                No
              </Button>
            </div>
          ) : (
            <Button
              size="xs"
              variant="ghost"
              onClick={() => setConfirmando(true)}
              aria-label={`Retirar ${modelo.nombre}`}
            >
              <Trash2 aria-hidden />
              Retirar
            </Button>
          )}
        </div>
      </TableCell>
    </TableRow>
  );
}

export function ModelosPage() {
  const modelos = useModelos();

  return (
    <section className="space-y-4">
      <header>
        <h1 className="font-heading text-xl font-semibold tracking-tight">
          Modelos
        </h1>
        <p className="text-sm text-muted-foreground">
          Modelos entrenados en Colab (YOLO o detectree2). Se elige uno al lanzar
          cada deteccion y el trabajo guarda cual se uso.
        </p>
      </header>

      <Card>
        <CardHeader>
          <CardTitle>Subir un modelo</CardTitle>
          <CardDescription>
            El archivo tal como queda en Drive (resultados/): el best.pt suelto o
            el &lt;exp&gt;_run.zip completo. No hace falta descomprimirlo.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <SubirModelo />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Modelos registrados</CardTitle>
          <CardDescription>
            Retirar un modelo lo saca de la lista; los trabajos hechos con el
            conservan su nombre.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {modelos.isPending ? (
            <Skeleton className="h-32 w-full" />
          ) : modelos.isError ? (
            <Alert variant="destructive">
              <AlertDescription>{modelos.error.message}</AlertDescription>
            </Alert>
          ) : modelos.data.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              Todavia no hay modelos. Suba el primero con el formulario de arriba.
            </p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Nombre</TableHead>
                  <TableHead>Motor</TableHead>
                  <TableHead>Clases</TableHead>
                  <TableHead>Entrenado con</TableHead>
                  <TableHead>Estado</TableHead>
                  <TableHead className="text-right">Acciones</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {modelos.data.map((m) => (
                  <FilaModelo key={m.id} modelo={m} />
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </section>
  );
}
