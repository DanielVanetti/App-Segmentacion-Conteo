import { AlertTriangle, Upload } from "lucide-react";
import { useId, useRef, useState, type FormEvent } from "react";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/shared/ui/card";
import { Input } from "@/shared/ui/input";
import { Label } from "@/shared/ui/label";
import { formatearBytes } from "@/shared/lib/formato";
import { useSubirOrtomosaico } from "./useSubirOrtomosaico";

/** A partir de aqui la subida tarda lo suficiente como para avisarlo. */
const GRANDE_BYTES = 200 * 1024 * 1024;

/**
 * Carga del ortomosaico (RF-02). El servidor valida formato, CRS, bandas y
 * resolucion: si el archivo no sirve responde con el motivo y no reemplaza la
 * imagen anterior.
 */
export function SubirOrtomosaico({
  proyectoId,
  reemplaza,
}: {
  proyectoId: string;
  /** El proyecto ya tiene imagen: la nueva la reemplaza. */
  reemplaza: boolean;
}) {
  const subir = useSubirOrtomosaico(proyectoId);
  const [archivo, setArchivo] = useState<File | null>(null);
  const entrada = useRef<HTMLInputElement>(null);
  const idArchivo = useId();

  function enviar(evento: FormEvent) {
    evento.preventDefault();
    if (!archivo) return;
    subir.mutate(archivo, {
      onSuccess: () => {
        setArchivo(null);
        if (entrada.current) entrada.current.value = "";
      },
    });
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{reemplaza ? "Reemplazar la imagen" : "Subir la imagen"}</CardTitle>
        <CardDescription>
          Ortomosaico GeoTIFF (.tif) con sistema de referencia y al menos tres
          bandas.
          {reemplaza
            ? " La imagen nueva reemplaza a la actual; las detecciones hechas sobre la anterior dejan de mostrarse en el visor."
            : null}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={enviar} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor={idArchivo}>Archivo GeoTIFF</Label>
            <Input
              id={idArchivo}
              ref={entrada}
              type="file"
              accept=".tif,.tiff"
              disabled={subir.isPending}
              onChange={(e) => {
                setArchivo(e.target.files?.[0] ?? null);
                subir.reset();
              }}
            />
          </div>

          {subir.error ? (
            <Alert variant="destructive">
              <AlertTriangle aria-hidden />
              <AlertDescription>{subir.error.message}</AlertDescription>
            </Alert>
          ) : null}

          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" disabled={subir.isPending || !archivo}>
              <Upload aria-hidden />
              {subir.isPending ? "Subiendo y validando…" : "Subir imagen"}
            </Button>
            {archivo ? (
              <p className="text-xs text-muted-foreground" role="status">
                {archivo.name} · {formatearBytes(archivo.size)}
                {subir.isPending && archivo.size > GRANDE_BYTES
                  ? ". Con un archivo de este tamaño puede tardar varios minutos; no cierre la pagina."
                  : null}
              </p>
            ) : null}
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
