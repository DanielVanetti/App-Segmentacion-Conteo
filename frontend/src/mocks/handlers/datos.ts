import { http, HttpResponse } from "msw";
import type { AreaInteres, Copa, Ortomosaico, RespuestaError } from "@/shared/api/types";
import { AREA_DE_INTERES, COPAS, ORTOMOSAICO, PROYECTO_CON_DATOS } from "../fixtures";
import { ortomosaicoSubido, registrarOrtomosaico } from "../ortomosaicos";
import { BASE, PROYECTOS, noEncontrado } from "./estado";

function rechazo(mensaje: string, status: number) {
  return HttpResponse.json<RespuestaError>({ mensaje, detalle: null }, { status });
}

export const handlersDatos = [
  /* Ortomosaico — RF-02 a RF-05 */
  http.get(`${BASE}/proyectos/:proyectoId/ortomosaico`, ({ params }) => {
    const id = String(params.proyectoId);
    const subido = ortomosaicoSubido(id);
    if (subido) return HttpResponse.json<Ortomosaico>(subido);
    return id === PROYECTO_CON_DATOS
      ? HttpResponse.json<Ortomosaico>(ORTOMOSAICO)
      : noEncontrado("El proyecto no tiene una imagen cargada.");
  }),

  /* Como el back end: solo GeoTIFF; la validacion del contenido no se simula. */
  http.post(`${BASE}/proyectos/:proyectoId/ortomosaico`, async ({ params, request }) => {
    const proyecto = PROYECTOS.find((p) => p.id === params.proyectoId);
    if (!proyecto) return noEncontrado("El proyecto solicitado no existe.");
    const archivo = (await request.formData()).get("archivo");
    // En jsdom el archivo no es instancia del File global y su nombre llega como
    // "blob": se mira la forma, y la extension solo si la trae.
    if (archivo === null || typeof archivo === "string") {
      return rechazo("Falta el archivo.", 400);
    }
    if (archivo.name.includes(".") && !/\.tiff?$/i.test(archivo.name)) {
      return rechazo("El ortomosaico debe ser un GeoTIFF (.tif o .tiff).", 400);
    }
    const ortomosaico = registrarOrtomosaico(proyecto.id, archivo);
    proyecto.estado = "ortomosaico_cargado";
    proyecto.ortomosaicoId = ortomosaico.id;
    return HttpResponse.json<Ortomosaico>(ortomosaico, { status: 201 });
  }),

  /* Copas — RF-13. Solo el proyecto con deteccion ejecutada tiene copas. */
  http.get(`${BASE}/proyectos/:proyectoId/copas`, ({ params }) =>
    HttpResponse.json<Copa[]>(
      params.proyectoId === PROYECTO_CON_DATOS ? COPAS : [],
    ),
  ),

  /* Area de interes — denominador de la densidad de RF-18. */
  http.get(`${BASE}/proyectos/:proyectoId/area-interes`, ({ params }) =>
    params.proyectoId === PROYECTO_CON_DATOS
      ? HttpResponse.json<AreaInteres>(AREA_DE_INTERES)
      : noEncontrado("El proyecto no tiene un area de interes definida."),
  ),
];
