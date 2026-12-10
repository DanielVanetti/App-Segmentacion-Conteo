import { AlertTriangle, Upload } from "lucide-react";
import { useId, useRef, useState, type FormEvent } from "react";
import type { Modelo, MotorModelo } from "@/shared/api/types";
import { ETIQUETA_MOTOR, useSubirModelo } from "@/entities/modelo";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { Label } from "@/shared/ui/label";
import { Textarea } from "@/shared/ui/textarea";
import { formatearBytes } from "@/shared/lib/formato";

const AYUDA_MOTOR: Record<MotorModelo, string> = {
  yolo: "Suba el best.pt o el <exp>_run.zip del cuaderno de YOLO (se toma weights/best.pt).",
  detectree2:
    "Suba el <exp>_run.zip del cuaderno de detectree2 tal cual: con model_api.pth, config.yaml y clases.json, o solo con model_best.pth (version anterior del cuaderno). Pesa unos 450 MB: la subida tarda unos minutos.",
};

/**
 * Formulario para registrar un modelo con lo que sale de Colab, tal cual se
 * descarga de Drive (resultados/). El servidor reconoce el contenido, carga el
 * modelo para validarlo y lo deja listo sin reiniciar.
 */
export function SubirModelo({ onSubido }: { onSubido?: (m: Modelo) => void }) {
  const subir = useSubirModelo();
  const [motor, setMotor] = useState<MotorModelo>("yolo");
  const [nombre, setNombre] = useState("");
  const [descripcion, setDescripcion] = useState("");
  const [archivo, setArchivo] = useState<File | null>(null);
  const entradaArchivo = useRef<HTMLInputElement>(null);
  const ids = { archivo: useId(), nombre: useId(), descripcion: useId() };

  function enviar(evento: FormEvent) {
    evento.preventDefault();
    if (!archivo || !nombre.trim()) return;
    subir.mutate(
      { archivo, nombre: nombre.trim(), descripcion, motor },
      {
        onSuccess: (modelo) => {
          setNombre("");
          setDescripcion("");
          setArchivo(null);
          if (entradaArchivo.current) entradaArchivo.current.value = "";
          onSubido?.(modelo);
        },
      },
    );
  }

  return (
    <form onSubmit={enviar} className="space-y-4">
      <fieldset className="space-y-1.5">
        <legend className="text-sm font-medium">Motor</legend>
        <div className="flex gap-4">
          {(Object.keys(ETIQUETA_MOTOR) as MotorModelo[]).map((m) => (
            <label key={m} className="flex items-center gap-1.5 text-sm">
              <input
                type="radio"
                name="motor"
                value={m}
                checked={motor === m}
                onChange={() => setMotor(m)}
              />
              {ETIQUETA_MOTOR[m]}
            </label>
          ))}
        </div>
        <p className="text-xs text-muted-foreground">{AYUDA_MOTOR[motor]}</p>
      </fieldset>

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor={ids.nombre}>Nombre</Label>
          <Input
            id={ids.nombre}
            value={nombre}
            onChange={(e) => setNombre(e.target.value)}
            placeholder="p. ej. YOLOv8n final 8-dic"
            required
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={ids.archivo}>Archivo (.zip o .pt)</Label>
          <Input
            id={ids.archivo}
            ref={entradaArchivo}
            type="file"
            accept=".zip,.pt"
            onChange={(e) => setArchivo(e.target.files?.[0] ?? null)}
          />
        </div>
      </div>

      <div className="space-y-1.5">
        <Label htmlFor={ids.descripcion}>Descripcion (opcional)</Label>
        <Textarea
          id={ids.descripcion}
          value={descripcion}
          onChange={(e) => setDescripcion(e.target.value)}
          placeholder="Fold, semilla, epocas, metricas..."
          rows={2}
        />
      </div>

      {subir.error ? (
        <Alert variant="destructive">
          <AlertTriangle aria-hidden />
          <AlertDescription>{subir.error.message}</AlertDescription>
        </Alert>
      ) : null}

      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" disabled={subir.isPending || !archivo || !nombre.trim()}>
          <Upload aria-hidden />
          {subir.isPending ? "Subiendo y cargando el modelo…" : "Subir modelo"}
        </Button>
        {subir.isPending && archivo ? (
          <p className="text-xs text-muted-foreground" role="status">
            {formatearBytes(archivo.size)}.{" "}
            {archivo.size > 100 * 1024 * 1024
              ? "Con un archivo de este tamaño puede tardar varios minutos; no cierre la pagina."
              : "Tarda unos segundos."}
          </p>
        ) : null}
      </div>
    </form>
  );
}
