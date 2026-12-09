import { http, HttpResponse } from "msw";
import type { Modelo, MotorModelo, RespuestaError } from "@/shared/api/types";
import { MODELOS, registrarModelo } from "../modelos";
import { BASE, noEncontrado } from "./estado";

function error(status: number, mensaje: string) {
  const cuerpo: RespuestaError = { mensaje, detalle: null };
  return HttpResponse.json(cuerpo, { status });
}

export const handlersModelos = [
  http.get(`${BASE}/modelos`, () => HttpResponse.json<Modelo[]>(MODELOS)),

  http.post(`${BASE}/modelos`, async ({ request }) => {
    const datos = await request.formData();
    const archivo = datos.get("archivo");
    const nombre = String(datos.get("nombre") ?? "").trim();
    // En jsdom el archivo no siempre es instancia del File global: se mira la forma.
    if (archivo === null || typeof archivo === "string") {
      return error(422, "Falta el archivo del modelo.");
    }
    if (!nombre) return error(422, "El nombre del modelo es obligatorio.");
    // En jsdom (pruebas) el nombre del archivo llega como "blob": sin extension no se revisa.
    const extension = archivo.name.includes(".")
      ? archivo.name.toLowerCase().split(".").pop()
      : null;
    if (extension !== null && extension !== "zip" && extension !== "pt") {
      return error(
        400,
        "Suba el best.pt de YOLO o el <exp>_run.zip que deja el cuaderno en Drive.",
      );
    }
    const motor = (String(datos.get("motor") ?? "") || "yolo") as MotorModelo;
    if (extension === "pt" && motor === "detectree2") {
      return error(422, "Eligio «detectree2» pero el archivo es un modelo de «yolo».");
    }
    const modelo = registrarModelo({
      nombre,
      descripcion: String(datos.get("descripcion") ?? ""),
      motor,
      archivo,
    });
    return HttpResponse.json(modelo, { status: 201 });
  }),

  http.patch(`${BASE}/modelos/:modeloId`, async ({ request, params }) => {
    const modelo = MODELOS.find((m) => m.id === params.modeloId);
    if (!modelo) return noEncontrado("El modelo solicitado no existe.");
    const cambios = (await request.json()) as Partial<Modelo>;
    if (cambios.predeterminado) {
      if (!modelo.disponible) {
        return error(409, `No se puede usar como predeterminado: ${modelo.motivo}`);
      }
      for (const m of MODELOS) m.predeterminado = m.id === modelo.id;
    }
    if (cambios.nombre !== undefined) modelo.nombre = cambios.nombre;
    if (cambios.descripcion !== undefined) modelo.descripcion = cambios.descripcion;
    return HttpResponse.json(modelo);
  }),

  http.delete(`${BASE}/modelos/:modeloId`, ({ params }) => {
    const i = MODELOS.findIndex((m) => m.id === params.modeloId);
    if (i < 0) return noEncontrado("El modelo solicitado no existe.");
    const [retirado] = MODELOS.splice(i, 1);
    if (retirado.predeterminado) {
      const siguiente = [...MODELOS].reverse().find((m) => m.disponible);
      if (siguiente) siguiente.predeterminado = true;
    }
    return new HttpResponse(null, { status: 204 });
  }),
];
