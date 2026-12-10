import Feature from "ol/Feature";
import GeoJSON from "ol/format/GeoJSON";
import type { Geometry } from "ol/geom";
import Draw from "ol/interaction/Draw";
import Modify from "ol/interaction/Modify";
import VectorLayer from "ol/layer/Vector";
import VectorSource from "ol/source/Vector";
import CircleStyle from "ol/style/Circle";
import Fill from "ol/style/Fill";
import Stroke from "ol/style/Stroke";
import Style from "ol/style/Style";
import { useEffect, useRef } from "react";
import { useMapa } from "./contextoMapa";
import { tokenColor, tokenColorAlpha } from "@/shared/lib/colores";
import { CRTM05 } from "@/shared/lib/geo";

/**
 * - `poligono`: trazar una copa nueva (RF-20).
 * - `linea`: trazar la linea de corte de una division (RF-21).
 * - `contorno`: mover los vertices de una copa existente (RF-22).
 */
export type ModoEdicion = "ninguno" | "poligono" | "linea" | "contorno";

export interface PropsCapaEdicion {
  modo: ModoEdicion;
  /** Copa a editar en el modo `contorno`, en EPSG:5367. */
  contorno?: GeoJSON.Polygon | null;
  onPoligono?: (geometria: GeoJSON.Polygon) => void;
  onLinea?: (linea: GeoJSON.LineString) => void;
  onContorno?: (geometria: GeoJSON.Polygon) => void;
}

const formato = new GeoJSON({ dataProjection: CRTM05, featureProjection: CRTM05 });

function estilo(): Style[] {
  const color = tokenColor("foreground");
  return [
    new Style({
      stroke: new Stroke({ color, width: 2, lineDash: [6, 4] }),
      fill: new Fill({ color: tokenColorAlpha("foreground", 0.12) }),
      image: new CircleStyle({
        radius: 4,
        fill: new Fill({ color }),
        stroke: new Stroke({ color: tokenColor("background"), width: 1 }),
      }),
    }),
  ];
}

function aGeoJSON<T extends GeoJSON.Geometry>(geometria: Geometry | undefined): T | null {
  return geometria ? (formato.writeGeometryObject(geometria) as T) : null;
}

/**
 * Interacciones de dibujo y edicion de OpenLayers sobre una capa temporal. No
 * guarda nada: entrega la geometria terminada y la pagina decide que hacer.
 * Las coordenadas del mapa ya estan en CRTM05, igual que las copas.
 */
export function CapaEdicion({ modo, contorno, onPoligono, onLinea, onContorno }: PropsCapaEdicion) {
  const mapa = useMapa();

  // Los callbacks cambian en cada render; las interacciones no deben rehacerse por eso.
  const refs = useRef({ onPoligono, onLinea, onContorno });
  useEffect(() => {
    refs.current = { onPoligono, onLinea, onContorno };
  }, [onPoligono, onLinea, onContorno]);

  useEffect(() => {
    if (!mapa || modo === "ninguno") return;
    if (modo === "contorno" && !contorno) return;

    const fuente = new VectorSource<Feature<Geometry>>();
    const capa = new VectorLayer({ source: fuente, style: estilo(), zIndex: 20 });
    mapa.addLayer(capa);

    let interaccion: Draw | Modify;
    if (modo === "contorno" && contorno) {
      const rasgo = new Feature(formato.readGeometry(contorno));
      fuente.addFeature(rasgo);
      const modificar = new Modify({ source: fuente, style: estilo() });
      modificar.on("modifyend", () => {
        const g = aGeoJSON<GeoJSON.Polygon>(rasgo.getGeometry());
        if (g) refs.current.onContorno?.(g);
      });
      interaccion = modificar;
    } else {
      const dibujar = new Draw({
        source: fuente,
        type: modo === "linea" ? "LineString" : "Polygon",
        style: estilo(),
      });
      dibujar.on("drawend", (evento) => {
        const g = evento.feature.getGeometry();
        if (modo === "linea") {
          const linea = aGeoJSON<GeoJSON.LineString>(g);
          if (linea) refs.current.onLinea?.(linea);
        } else {
          const poligono = aGeoJSON<GeoJSON.Polygon>(g);
          if (poligono) refs.current.onPoligono?.(poligono);
        }
        // El trazo se borra: la copa definitiva llega del servidor.
        setTimeout(() => fuente.clear(), 0);
      });
      interaccion = dibujar;
    }
    mapa.addInteraction(interaccion);
    const elemento = mapa.getTargetElement();
    if (elemento) elemento.style.cursor = "crosshair";

    return () => {
      mapa.removeInteraction(interaccion);
      interaccion.dispose();
      mapa.removeLayer(capa);
      capa.dispose();
      if (elemento) elemento.style.cursor = "";
    };
  }, [mapa, modo, contorno]);

  return null;
}
