import { PencilLine } from "lucide-react";
import { useState } from "react";
import { useParams } from "react-router-dom";
import { AccionesDePaso } from "@/widgets/layout";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/shared/ui/card";
import { Alert, AlertDescription, AlertTitle } from "@/shared/ui/alert";
import { Skeleton } from "@/shared/ui/skeleton";
import { useCopas } from "@/entities/copa";
import {
  useCancelarTrabajo,
  useIniciarInferencia,
  useTrabajos,
} from "@/entities/trabajo";
import { ConfiguracionInferencia } from "./ConfiguracionInferencia";
import { SeguimientoTrabajo } from "./SeguimientoTrabajo";

export function ProcesamientoPage() {
  const { proyectoId = "" } = useParams<{ proyectoId: string }>();
  const [forzarConfiguracion, setForzarConfiguracion] = useState(false);

  const trabajos = useTrabajos(proyectoId);
  const iniciar = useIniciarInferencia(proyectoId);
  const cancelar = useCancelarTrabajo(proyectoId);

  const ultimo = trabajos.data?.[0] ?? null;
  const mostrarConfiguracion = !ultimo || forzarConfiguracion;

  // Las correcciones pertenecen a la deteccion actual: una nueva las deja atras.
  const copas = useCopas(proyectoId);
  const corregidas = (copas.data ?? []).filter(
    (c) => c.eliminada || c.origen !== "automatico",
  ).length;

  return (
    <section className="space-y-4">
      <header>
        <h1 className="font-heading text-xl font-semibold tracking-tight">
          Procesamiento
        </h1>
        <p className="text-sm text-muted-foreground">
          Elija el modelo, configure el recorte y los umbrales, ejecute la
          deteccion y siga su avance. Puede navegar a otras pantallas sin perder el seguimiento.
        </p>
      </header>

      {trabajos.isPending ? (
        <Skeleton className="h-72 w-full rounded-lg" />
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>
              {mostrarConfiguracion ? "Parametros" : "Avance del trabajo"}
            </CardTitle>
            <CardDescription>
              {mostrarConfiguracion
                ? "Estos valores quedan registrados con el trabajo y se pueden citar en el informe."
                : "El avance se consulta por sondeo cada segundo hasta que el trabajo termina."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {mostrarConfiguracion && corregidas > 0 ? (
              <Alert className="mb-4">
                <PencilLine aria-hidden />
                <AlertTitle>
                  La deteccion actual tiene {corregidas}{" "}
                  {corregidas === 1 ? "copa corregida" : "copas corregidas"} a mano
                </AlertTitle>
                <AlertDescription>
                  Una deteccion nueva reemplaza los resultados del visor y esas
                  correcciones dejan de mostrarse (quedan guardadas con la deteccion
                  anterior). Exporte primero si las necesita.
                </AlertDescription>
              </Alert>
            ) : null}
            {mostrarConfiguracion ? (
              <ConfiguracionInferencia
                ejecutando={iniciar.isPending}
                error={iniciar.error}
                onEjecutar={(parametros, modeloId) => {
                  setForzarConfiguracion(false);
                  iniciar.mutate({ parametros, modeloId });
                }}
              />
            ) : ultimo ? (
              <SeguimientoTrabajo
                trabajo={ultimo}
                proyectoId={proyectoId}
                cancelando={cancelar.isPending}
                onCancelar={() => cancelar.mutate(ultimo.id)}
                onReiniciar={() => setForzarConfiguracion(true)}
              />
            ) : null}
          </CardContent>
        </Card>
      )}

      <AccionesDePaso proyectoId={proyectoId} paso="procesamiento" />
    </section>
  );
}
