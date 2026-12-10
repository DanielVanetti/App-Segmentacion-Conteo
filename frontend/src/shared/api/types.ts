/**
 * Modelos de dominio. Fuente unica de verdad (CLAUDE.md, seccion 5).
 * Si un tipo cambia, cambia aqui y se propaga. No dupliqueis definiciones.
 *
 * Toda coordenada de este archivo esta en EPSG:5367 (CR05 / CRTM05), en metros.
 */

/* ------------------------------------------------------------------ */
/* Geometria compartida                                                */
/* ------------------------------------------------------------------ */

/** Envolvente en EPSG:5367, en metros. */
export interface ExtensionGeografica {
  minX: number;
  minY: number;
  maxX: number;
  maxY: number;
}

/* ------------------------------------------------------------------ */
/* Copa                                                                */
/* ------------------------------------------------------------------ */

export type OrigenCopa = "automatico" | "manual" | "corregido";

export interface Copa {
  id: string;
  proyectoId: string;
  geometria: GeoJSON.Polygon; // coordenadas en EPSG:5367
  confianza: number | null; // null cuando origen !== "automatico"
  areaM2: number;
  diametroM: number;
  centroide: [number, number];
  origen: OrigenCopa;
  /**
   * Borrado logico (seccion 5). El registro se conserva marcado para que la
   * exportacion pueda reportar cuantas detecciones se descartaron.
   */
  eliminada: boolean;
}

/**
 * Resultado de agregar, editar, dividir o unir copas (RF-20 a RF-22, DD-07).
 * Esas correcciones no cambian una copa: la reemplazan. `operacionId` sirve
 * para deshacerla; la copa original queda guardada en el servidor.
 */
export interface OperacionCopas {
  operacionId: string;
  creadas: Copa[];
  reemplazadas: string[];
}

export interface CopasDeshechas {
  borradas: string[];
  restauradas: string[];
}

/** Area de interes del levantamiento. Denominador de la densidad de RF-18. */
export interface AreaInteres {
  id: string;
  proyectoId: string;
  geometria: GeoJSON.Polygon;
  areaHa: number;
}

/* ------------------------------------------------------------------ */
/* Proyecto                                                            */
/* ------------------------------------------------------------------ */

export type EstadoProyecto =
  | "sin_ortomosaico"
  | "ortomosaico_cargado"
  | "procesando"
  | "completado"
  | "error_georreferencia";

export interface Proyecto {
  id: string;
  nombre: string;
  descripcion: string;
  /** Sitio del levantamiento, p. ej. "Lote Norte, Nicoya, Guanacaste". */
  sitio: string;
  creadoEn: string; // ISO 8601
  actualizadoEn: string; // ISO 8601
  estado: EstadoProyecto;
  ortomosaicoId: string | null;
  /** null mientras no se haya ejecutado la deteccion. */
  totalCopas: number | null;
  /** Miniatura para la lista de proyectos. */
  urlMiniatura: string | null;
}

export interface NuevoProyecto {
  nombre: string;
  descripcion: string;
  sitio: string;
}

/* ------------------------------------------------------------------ */
/* Ortomosaico                                                         */
/* ------------------------------------------------------------------ */

export type ResultadoValidacion = "valido" | "advertencia" | "invalido";

/** Validacion simulada de formato, CRS y resolucion (RF-03 a RF-05). */
export interface ValidacionOrtomosaico {
  formato: ResultadoValidacion;
  crs: ResultadoValidacion;
  resolucion: ResultadoValidacion;
  mensajes: string[];
}

/**
 * Metadatos del vuelo, leidos del EXIF y el XMP de los fotogramas originales.
 * Es lo que permite auditar la georreferenciacion sin abrir los archivos.
 */
export interface MetadatosVuelo {
  camara: string;
  distanciaFocalMm: number;
  /** Altura sobre el terreno, en metros. */
  alturaVueloM: number;
  latitud: number;
  longitud: number;
  gsdCmPorPixel: number;
  /** Huella en el suelo de un fotograma: [ancho, alto] en metros. */
  huellaM: [number, number];
  /** Fotograma de muestra del vuelo. */
  urlFotograma: string;
  urlMiniatura: string;
}

export interface Ortomosaico {
  id: string;
  proyectoId: string;
  nombreArchivo: string;
  tamanoBytes: number;
  formato: "GeoTIFF" | "COG";
  /** Codigo EPSG declarado en el archivo, p. ej. "EPSG:5367". */
  crs: string;
  resolucionCmPorPixel: number;
  extension: ExtensionGeografica;
  /** URL del COG servido con soporte de rangos HTTP. */
  urlCog: string;
  /**
   * Imagen liviana (WebP) del ortomosaico ya reproyectada a EPSG:5367 y recortada
   * a `extension`: la que dibuja el visor. Solo la da el back end real; la API
   * simulada no la tiene y el visor usa `urlCog`.
   */
  urlFondo?: string | null;
  validacion: ValidacionOrtomosaico;
  vuelo: MetadatosVuelo | null;
  subidoEn: string; // ISO 8601
}

/* ------------------------------------------------------------------ */
/* Trabajo de inferencia                                               */
/* ------------------------------------------------------------------ */

export type EstadoTrabajo =
  | "en_cola"
  | "ejecutando"
  | "completado"
  | "fallido"
  | "cancelado";

export type NivelBitacora = "info" | "advertencia" | "error";

export interface EntradaBitacora {
  momento: string; // ISO 8601
  nivel: NivelBitacora;
  mensaje: string;
}

/**
 * Parametros con los que se lanza la deteccion.
 *
 * El teselado no es un detalle de implementacion: el ortomosaico no cabe en
 * memoria, hay que recortarlo, y el traslape es la razon por la que despues hay
 * que unir los poligonos que quedan partidos en los bordes de los mosaicos.
 */
export interface ParametrosInferencia {
  tamanoMosaicoPx: number;
  /** Traslape entre mosaicos, en porcentaje. */
  traslapePct: number;
  /** Umbral inicial. Se puede mover despues sin reprocesar (RF-16). */
  confianzaMinima: number;
  areaMinimaM2: number;
}

export const PARAMETROS_POR_DEFECTO: ParametrosInferencia = {
  tamanoMosaicoPx: 1024,
  traslapePct: 20,
  confianzaMinima: 0.5,
  areaMinimaM2: 1.5,
};

/* ------------------------------------------------------------------ */
/* Modelos entrenados (catalogo)                                       */
/* ------------------------------------------------------------------ */

/** yolo: un best.pt de Ultralytics. detectree2: Mask R-CNN de Detectron2. */
export type MotorModelo = "yolo" | "detectree2";

/**
 * Un modelo entrenado que se puede elegir al lanzar la deteccion. Se sube desde
 * la pantalla Modelos con lo que sale de Colab (best.pt o el <exp>_run.zip).
 */
export interface Modelo {
  id: string;
  nombre: string;
  descripcion: string;
  motor: MotorModelo;
  /** Clases del modelo, en orden de id. */
  clases: string[];
  /** Las que se detectan y cuentan; las demas (p. ej. "grupo") se ignoran. */
  clasesContadas: string[];
  /** Lado de las teselas con que se entreno. */
  tamEntradaPx: number | null;
  /** Resolucion (m/pixel) con que se entreno. */
  gsdM: number | null;
  archivoOrigen: string;
  tamanoBytes: number;
  /** El que se usa si no se elige otro. Siempre hay uno solo. */
  predeterminado: boolean;
  /** Falso si este servidor no lo puede usar (p. ej. detectree2 sin detectron2). */
  disponible: boolean;
  motivo: string | null;
  creadoEn: string;
}

/** El modelo con que se hizo un trabajo. */
export interface ModeloResumen {
  id: string;
  nombre: string;
  motor: MotorModelo;
}

export interface NuevoModelo {
  archivo: File;
  nombre: string;
  descripcion?: string;
  /** Si se indica y el archivo es de otro motor, el servidor responde 422. */
  motor?: MotorModelo;
}

export interface TrabajoInferencia {
  id: string;
  proyectoId: string;
  ortomosaicoId: string;
  estado: EstadoTrabajo;
  /** Porcentaje de avance, 0 a 100. */
  progreso: number;
  /** Etapa legible, p. ej. "Teselando el ortomosaico". */
  etapa: string;
  /** Mosaico en curso y total, para el detalle del progreso. */
  mosaicoActual: number;
  mosaicosTotales: number;
  parametros: ParametrosInferencia;
  iniciadoEn: string | null;
  finalizadoEn: string | null;
  copasDetectadas: number | null;
  /** Null en los trabajos anteriores al catalogo de modelos. */
  modelo: ModeloResumen | null;
  bitacora: EntradaBitacora[];
}

/* ------------------------------------------------------------------ */
/* Errores                                                             */
/* ------------------------------------------------------------------ */

/** Cuerpo de error que devuelve el back end (real y simulado). */
export interface RespuestaError {
  mensaje: string;
  detalle: string | null;
}
