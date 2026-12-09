/**
 * Catalogo de modelos simulado: uno de YOLO disponible y uno de detectree2 que
 * no se puede usar en este servidor, que son los dos casos que la pantalla
 * tiene que saber mostrar. No hay ningun modelo detras.
 */
import type { Modelo, MotorModelo } from "../shared/api/types";

const SIN_DETECTRON2 =
  "detectron2 no esta instalado en este servidor (no se instala en Windows). " +
  "Para usar modelos de detectree2, corra la API con la imagen Docker de detectree2.";

function iniciales(): Modelo[] {
  return [
    {
      id: "mo-001",
      nombre: "YOLO26n fold1",
      descripcion: "Santa Cruz, 2 clases. Registrado al arrancar desde RUTA_MODELO.",
      motor: "yolo",
      clases: ["arbol", "grupo"],
      clasesContadas: ["arbol"],
      tamEntradaPx: 1024,
      gsdM: 0.05,
      archivoOrigen: "best.pt",
      tamanoBytes: 6_291_456,
      predeterminado: true,
      disponible: true,
      motivo: null,
      creadoEn: "2026-12-01T15:00:00.000Z",
    },
    {
      id: "mo-002",
      nombre: "Mask R-CNN R101 fold1",
      descripcion: "detectree2, 2 clases.",
      motor: "detectree2",
      clases: ["arbol", "grupo"],
      clasesContadas: [],
      tamEntradaPx: 1024,
      gsdM: 0.05,
      archivoOrigen: "d2_fold1_run.zip",
      tamanoBytes: 251_658_240,
      predeterminado: false,
      disponible: false,
      motivo: SIN_DETECTRON2,
      creadoEn: "2026-12-05T10:30:00.000Z",
    },
  ];
}

export const MODELOS: Modelo[] = iniciales();

export function reiniciarModelos(): void {
  MODELOS.splice(0, MODELOS.length, ...iniciales());
}

/** Lo que el servidor real deduce del archivo; aqui se decide por la extension. */
export function registrarModelo(datos: {
  nombre: string;
  descripcion: string;
  motor: MotorModelo;
  archivo: { name: string; size: number };
}): Modelo {
  const detectree2 = datos.motor === "detectree2";
  const modelo: Modelo = {
    id: `mo-${Date.now().toString(36)}`,
    nombre: datos.nombre,
    descripcion: datos.descripcion,
    motor: datos.motor,
    clases: ["arbol", "grupo"],
    clasesContadas: detectree2 ? [] : ["arbol"],
    tamEntradaPx: 1024,
    gsdM: 0.05,
    archivoOrigen: datos.archivo.name,
    tamanoBytes: datos.archivo.size,
    predeterminado: !MODELOS.some((m) => m.predeterminado),
    disponible: !detectree2,
    motivo: detectree2 ? SIN_DETECTRON2 : null,
    creadoEn: new Date().toISOString(),
  };
  MODELOS.push(modelo);
  return modelo;
}
