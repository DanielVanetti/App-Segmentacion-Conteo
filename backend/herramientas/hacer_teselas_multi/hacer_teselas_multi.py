# -*- coding: utf-8 -*-
"""
hacer_teselas_multi.py  --  VARIAS parcelas (ortomosaico + copas + zonas)  ->  dataset YOLOv8-seg

Cada "escena" es una parcela con su ortomosaico, sus copas anotadas y sus zonas. Se describen en un
archivo JSON (ver escenas.json, en esta misma carpeta) y el programa:

  1. Procesa cada escena igual que hacer_teselas.py: franja de seguridad entre conjuntos, teselas
     de --tile px a --gsd m/px (cada escena se reescala por su cuenta), copas recortadas, etc.
  2. Junta todas las teselas, con el nombre de la escena como prefijo (no se pisan).
  3. Arma los datasets de entrenamiento:
        fold1      : entrena con las zonas 'train' de TODAS las escenas, valida con las 'val'
        fold2      : al reves
        final      : entrena con train + val de todas (su val NO sirve para medir)
        loso_<ESC> : "dejar una escena fuera": entrena con las DEMAS escenas y valida con <ESC>
                     (mide si el modelo generaliza a una parcela que nunca vio; hace falta >= 2 escenas)
     Si alguna zona tiene conjunto 'test', sus teselas van a images/test en todos los datasets
     (no se usan para entrenar ni validar; se evaluan al final con split='test').
  4. En cada dataset escribe val_<ESCENA>.txt (lista de teselas de val de esa escena) para medir por
     parcela, y escenas.json.

Formatos de salida (--formato, lista separada por comas; por defecto solo yolo = igual que siempre):
  yolo        dataset_yolo/<ds>/                 YOLOv8-seg, 2 clases (arbol=0, grupo=1)
  coco        dataset_coco/<variante>/<ds>/      images/{train,val[,test]} + annotations/{train,val}.json
                                                 (+ val_<ESC>.json por escena). RUTA PRINCIPAL para detectree2
                                                 con register_coco_instances; cada carpeta es autocontenida.
  detectree2  dataset_detectree2/<variante>/<ds>/{train,val[,test]}/<tesela>.tif + <tesela>.geojson
                                                 (coordenadas de mapa). SECUNDARIO / PENDIENTE: confirmar la
                                                 convencion de get_tree_dicts de la version de detectree2
                                                 usada en Colab antes de entrenar con este formato.
Variantes (--variantes_dt2, por defecto "2clases,1clase"; valen para coco y detectree2):
  2clases     arbol=1, grupo=2
  1clase      solo arbol; las copas 'grupo' se DESCARTAN (quedan como fondo sin etiquetar en la imagen)
Con coco o detectree2 tambien se escribe teselas/instancias/<tesela>.json (las mismas instancias que
usa YOLO) y, con detectree2, teselas/geotiff/<tesela>.tif y teselas/geojson_mapa/<tesela>.geojson.

Formato de las rutas del JSON:
   "gpkg":  "ruta.gpkg"  o  "ruta.gpkg:capa"   (por defecto la capa se llama `copas`)
   "zonas": "ruta.geojson"  o  "ruta.gpkg:capa"  (por defecto la capa se llama `zonas`)
Las copas necesitan los campos `clase` (arbol/grupo) y `conjunto` (train/val/test);
las zonas, `zona` y `conjunto`.

Requisitos:   pip install numpy rasterio shapely pillow

Uso:
    python hacer_teselas_multi.py --config escenas.json --solo_resumen     # solo cuenta
    python hacer_teselas_multi.py --config escenas.json --zip              # genera todo y los .zip
    python hacer_teselas_multi.py --config escenas.json --formato yolo,coco,detectree2 --zip
"""
import argparse, csv, json, os, shutil, sqlite3, sys, tempfile
import numpy as np
import shapely.wkb
from shapely.geometry import shape, box, Polygon, MultiPolygon
from shapely.ops import unary_union
from shapely.validation import make_valid
from PIL import Image, ImageDraw

AQUI = os.path.dirname(os.path.abspath(__file__))
CLASES = {"arbol": 0, "grupo": 1}
CONJUNTOS = ("train", "val", "test")
FORMATOS = ("yolo", "coco", "detectree2")
VARIANTES = ("2clases", "1clase")
DEFECTOS_TXT = dict(formato="yolo", variantes_dt2="2clases,1clase")
DEFECTOS = dict(tile=1024, gsd=0.05, solape=0.25, franja=10.0, min_visible=0.30,
                min_valido=0.5, min_cobertura=0.2, previas=6)


# ----------------------------------------------------------------------------- lectura
def separar_ruta(spec, capa_defecto):
    """'archivo.gpkg:capa' -> (archivo, capa).  Cuidado con 'C:\\ruta': solo se parte despues de .gpkg."""
    bajo = spec.lower()
    i = bajo.rfind(".gpkg:")
    if i >= 0:
        return spec[:i + 5], spec[i + 6:] or capa_defecto
    return spec, capa_defecto


def columnas_capa(gpkg, tabla):
    """-> (columnas, n_filas, srs_id) de una capa, sin leer geometrias. Para el informe de calidad."""
    tmp = tempfile.mkdtemp()
    base = os.path.basename(gpkg)
    for suf in ("", "-wal", "-shm"):
        if os.path.exists(gpkg + suf):
            shutil.copy(gpkg + suf, os.path.join(tmp, base + suf))
    con = sqlite3.connect(os.path.join(tmp, base))
    try:
        existentes = [t[0] for t in con.execute("select table_name from gpkg_geometry_columns")]
        if tabla not in existentes:
            sys.exit("%s no tiene la capa '%s'. Capas con geometria: %s" % (os.path.basename(gpkg), tabla, existentes))
        cols = [c[1] for c in con.execute('pragma table_info("%s")' % tabla)]
        n = con.execute('select count(*) from "%s"' % tabla).fetchone()[0]
        srs = con.execute("select srs_id from gpkg_geometry_columns where table_name=?", (tabla,)).fetchone()[0]
        return cols, n, srs
    finally:
        con.close()


def leer_tabla_gpkg(gpkg, tabla, campos, campos_opc=(), reparar=True):
    """Lee una capa de un GeoPackage desde una COPIA temporal (incluye -wal/-shm). -> (filas, srs_id)
    campos      : obligatorios (si faltan, el programa se detiene)
    campos_opc  : opcionales (si la capa no los tiene, valen None)
    reparar     : True (por defecto) repara con make_valid las geometrias invalidas; False las deja tal cual
                  (para revisarlas). Cada fila trae ademas '_valida' (bool, de la geometria ORIGINAL)."""
    tmp = tempfile.mkdtemp()
    base = os.path.basename(gpkg)
    for suf in ("", "-wal", "-shm"):
        if os.path.exists(gpkg + suf):
            shutil.copy(gpkg + suf, os.path.join(tmp, base + suf))
    con = sqlite3.connect(os.path.join(tmp, base))
    try:
        existentes = [t[0] for t in con.execute("select table_name from gpkg_geometry_columns")]
        if tabla not in existentes:
            sys.exit("%s no tiene la capa '%s'. Capas con geometria: %s" % (os.path.basename(gpkg), tabla, existentes))
        cols = [c[1] for c in con.execute('pragma table_info("%s")' % tabla)]
        for need in campos:
            if need not in cols:
                sys.exit("La capa '%s' de %s no tiene el campo '%s' (tiene: %s)." % (tabla, os.path.basename(gpkg), need, cols))
        opc_presentes = [c for c in campos_opc if c in cols and c not in campos]
        todos = list(campos) + opc_presentes
        geom_col = con.execute("select column_name from gpkg_geometry_columns where table_name=?", (tabla,)).fetchone()[0]
        srs = con.execute("select srs_id from gpkg_geometry_columns where table_name=?", (tabla,)).fetchone()[0]
        out = []
        sql = 'select fid, "%s"%s from "%s"' % (geom_col, "".join(', "%s"' % c for c in todos), tabla)
        for fid, blob, *vals in con.execute(sql):
            if blob is None or (blob[3] & 0x10):      # geometria vacia
                continue
            env = (blob[3] >> 1) & 7
            tam = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[env]
            g = shapely.wkb.loads(bytes(blob[8 + tam:]))
            valida = bool(g.is_valid)
            if reparar and not valida:
                g = make_valid(g)
            fila = dict(fid=fid, geom=g, _valida=valida, **dict(zip(todos, vals)))
            for c in campos_opc:
                fila.setdefault(c, None)
            out.append(fila)
        return out, srs
    finally:
        con.close()


def leer_copas(spec):
    gpkg, capa = separar_ruta(spec, "copas")
    filas, srs = leer_tabla_gpkg(gpkg, capa, ("clase", "conjunto"))
    for c in filas:
        if c["clase"] not in CLASES:
            sys.exit("Copa fid=%s con clase '%s': solo se admiten %s." % (c["fid"], c["clase"], list(CLASES)))
    return filas, srs


def leer_zonas(spec):
    arch, capa = separar_ruta(spec, "zonas")
    if arch.lower().endswith(".gpkg"):
        filas, srs = leer_tabla_gpkg(arch, capa, ("zona", "conjunto"))
        return [dict(zona=f["zona"], conjunto=f["conjunto"], geom=f["geom"]) for f in filas], srs
    gj = json.load(open(arch, encoding="utf-8"))
    srs = None
    nombre = (gj.get("crs") or {}).get("properties", {}).get("name", "")
    if "EPSG" in nombre.upper():
        try:
            srs = int(nombre.upper().split("EPSG")[-1].strip(":").strip().split()[0].strip(":"))
        except ValueError:
            srs = None
    zs = []
    for f in gj["features"]:
        p = f["properties"]
        g = shape(f["geometry"])
        if not g.is_valid:
            g = make_valid(g)
        zs.append(dict(zona=p["zona"], conjunto=p["conjunto"], geom=g))
    return zs, srs


def poligonos(g):
    """Solo las partes poligonales de una geometria."""
    if g.is_empty:
        return []
    if isinstance(g, Polygon):
        return [g]
    if isinstance(g, MultiPolygon):
        return list(g.geoms)
    return [p for geom in getattr(g, "geoms", []) for p in poligonos(geom)]


def posiciones(lo, hi, tam, paso):
    if hi - lo <= tam:
        return [lo]
    pos, p = [], lo
    while p + tam < hi:
        pos.append(p)
        p += paso
    pos.append(hi - tam)
    return pos


def limites_8bits(src, Resampling):
    """Percentiles 2-98 por banda para ortomosaicos que no son de 8 bits (igual que la API)."""
    if src.dtypes[0] == "uint8":
        return None
    escala = max(1.0, max(src.width, src.height) / 2048)
    forma = (max(1, int(src.height / escala)), max(1, int(src.width / escala)))
    datos = src.read([1, 2, 3], out_shape=(3, *forma), resampling=Resampling.average)
    mascara = src.dataset_mask(out_shape=forma) > 0
    lims = []
    for b in range(3):
        v = datos[b][mascara] if mascara.any() else datos[b].ravel()
        lo, hi = np.percentile(v, [2, 98])
        lims.append((float(lo), float(hi if hi > lo else lo + 1)))
    return lims


def a_8bits(arr3, lims):
    if lims is None:
        return arr3.astype(np.uint8, copy=False)
    out = np.empty(arr3.shape, np.uint8)
    for b, (lo, hi) in enumerate(lims):
        out[b] = np.clip((arr3[b].astype(np.float32) - lo) / (hi - lo) * 255, 0, 255)
    return out


# ----------------------------------------------------------------------------- una escena
def procesar_escena(esc, P, dirs, solo_resumen):
    nombre = esc["nombre"]
    print("\n=== escena %s ===" % nombre)
    copas, srs_copas = leer_copas(esc["gpkg"])
    zonas, srs_zonas = leer_zonas(esc["zonas"])
    for z in zonas:
        if z["conjunto"] not in CONJUNTOS:
            sys.exit("[%s] zona '%s' con conjunto '%s': use %s." % (nombre, z["zona"], z["conjunto"], CONJUNTOS))
    print("copas:", len(copas), "| zonas:", [(z["zona"], z["conjunto"]) for z in zonas])

    src, gsd0, lims = None, None, None
    try:
        import rasterio
        import rasterio.transform
        from rasterio.windows import from_bounds
        from rasterio.enums import Resampling
        src = rasterio.open(esc["tif"])
        gsd0 = abs(src.transform.a)
        epsg = src.crs.to_epsg() if src.crs else None
        for etiqueta, srs in (("copas", srs_copas), ("zonas", srs_zonas)):
            if epsg and srs and srs not in (0, -1) and srs != epsg:
                sys.exit("[%s] El CRS de las %s (EPSG:%s) no coincide con el del ortomosaico (EPSG:%s). "
                         "Reproyecta la capa en QGIS antes de seguir." % (nombre, etiqueta, srs, epsg))
        if not solo_resumen:
            lims = limites_8bits(src, Resampling)
    except Exception as e:
        if not solo_resumen:
            sys.exit("[%s] No pude abrir el ortomosaico con rasterio: %s" % (nombre, e))
        print("(aviso) sin rasterio/tif (%s): solo se cuenta" % e)
    gsd_cfg = esc.get("gsd", P["gsd"])
    gsd = gsd_cfg if gsd_cfg and gsd_cfg > 0 else (gsd0 or 0.05)
    if gsd0 and gsd < gsd0 * 0.98:
        print("(AVISO) el ortomosaico (%.4f m/px) es mas grueso que --gsd (%.4f): las teselas saldran ampliadas." % (gsd0, gsd))
    tile = P["tile"]
    tile_m = tile * gsd
    paso = tile_m * (1 - P["solape"])
    print("GSD original %s | GSD de las teselas %.4f m/px | tesela %d px = %.1f m" %
          ("%.4f" % gsd0 if gsd0 else "?", gsd, tile, tile_m))

    piezas = []
    for z in zonas:
        otros = [o["geom"] for o in zonas if o["conjunto"] != z["conjunto"]]
        g = z["geom"]
        if otros and P["franja"] > 0:
            g = g.difference(unary_union(otros).buffer(P["franja"]))
        for p in poligonos(g):
            piezas.append(dict(zona=z["zona"], conjunto=z["conjunto"], geom=p))
    por_conj = {c: [x for x in copas if x["conjunto"] == c] for c in CONJUNTOS}
    sin_conj = [x for x in copas if x["conjunto"] not in CONJUNTOS]

    ventanas = []
    for pz in piezas:
        minx, miny, maxx, maxy = pz["geom"].bounds
        xs = posiciones(minx, maxx, tile_m, paso)
        ys = posiciones(miny, maxy, tile_m, paso)
        for i, yb in enumerate(sorted(ys, reverse=True)):
            for j, xl in enumerate(xs):
                w = box(xl, yb, xl + tile_m, yb + tile_m)
                if w.intersection(pz["geom"]).area / (tile_m ** 2) < P["min_cobertura"]:
                    continue
                ventanas.append(dict(pz=pz, i=i, j=j, x0=xl, yb=yb, win=w))
    print("ventanas candidatas:", len(ventanas))

    filas = []
    usadas = {c: set() for c in CONJUNTOS}
    inst = {(c, k): 0 for c in CONJUNTOS for k in CLASES}
    n_prev = {c: 0 for c in CONJUNTOS}
    n_sin_datos = n_recortadas = n_descartadas = con_huecos = 0

    for v in ventanas:
        pz, win = v["pz"], v["win"]
        conj = pz["conjunto"]
        area_win = tile_m ** 2
        lineas, dibujo, instancias = [], [], []
        recort = desc = 0
        cnt = {"arbol": 0, "grupo": 0}
        for c in por_conj[conj]:
            g = c["geom"]
            if not g.intersects(win):
                continue
            parte = g.intersection(win).intersection(pz["geom"])
            if parte.is_empty:
                continue
            visible = parte.area / g.area
            if visible < P["min_visible"] and parte.area < 0.25 * area_win:
                desc += 1
                continue
            if visible < 0.999:
                recort += 1
            for p in poligonos(parte):
                if p.area < (6 * gsd) ** 2:
                    continue
                if len(p.interiors):
                    con_huecos += 1
                p = p.simplify(0.4 * gsd, preserve_topology=True)
                pts = [((x - v["x0"]) / tile_m, (v["yb"] + tile_m - y) / tile_m) for x, y in p.exterior.coords[:-1]]
                if len(pts) < 3:
                    continue
                pts = [(min(1.0, max(0.0, x)), min(1.0, max(0.0, y))) for x, y in pts]
                lineas.append("%d " % CLASES[c["clase"]] + " ".join("%.6f %.6f" % q for q in pts))
                dibujo.append((c["clase"], pts))
                # misma instancia para YOLO, COCO y detectree2 (pts normalizados 0-1, y hacia abajo)
                instancias.append(dict(fid=c["fid"], clase=c["clase"], pts=pts, parcial=bool(visible < 0.999)))
                cnt[c["clase"]] += 1
            usadas[conj].add(c["fid"])

        zona = pz["zona"]
        base = zona if zona.startswith(nombre + "_") else "%s_%s" % (nombre, zona)
        tesela = "%s_%02d_%02d" % (base, v["i"], v["j"])
        vfrac = float("nan")
        if not solo_resumen:
            win_r = from_bounds(v["x0"], v["yb"], v["x0"] + tile_m, v["yb"] + tile_m, src.transform)
            arr = src.read(window=win_r, out_shape=(src.count, tile, tile), boundless=True,
                           fill_value=0, resampling=Resampling.average)
            m = Image.new("L", (tile, tile), 0)
            dr = ImageDraw.Draw(m)
            for p in poligonos(win.intersection(pz["geom"])):
                dr.polygon([((x - v["x0"]) / gsd, (v["yb"] + tile_m - y) / gsd) for x, y in p.exterior.coords], fill=255)
            en_zona = np.array(m) > 0
            if src.count >= 4:
                alfa = arr[3] > 0
            else:
                try:
                    alfa = src.read_masks(1, window=win_r, out_shape=(tile, tile), boundless=True,
                                          resampling=Resampling.nearest) > 0
                except Exception:
                    alfa = np.ones((tile, tile), bool)
            valido = alfa & en_zona
            vfrac = valido.sum() / max(1, en_zona.sum())
            if vfrac < P["min_valido"]:
                n_sin_datos += 1
                continue
            rgb = np.transpose(a_8bits(arr[:3], lims), (1, 2, 0))
            rgb[~valido] = 114
            im = Image.fromarray(rgb)
            im.save(os.path.join(dirs["img"], tesela + ".png"), compress_level=3)
            with open(os.path.join(dirs["lab"], tesela + ".txt"), "w") as f:
                f.write("\n".join(lineas) + ("\n" if lineas else ""))
            if "inst" in dirs:                                # coco y/o detectree2
                transf = rasterio.transform.from_origin(v["x0"], v["yb"] + tile_m, gsd, gsd)
                crs_txt = src.crs.to_string() if src.crs else ""
                with open(os.path.join(dirs["inst"], tesela + ".json"), "w", encoding="utf-8") as fi:
                    json.dump(dict(tesela=tesela, escena=nombre, zona=zona, conjunto=conj, px=tile, gsd_m=gsd,
                                   lado_m=tile_m, x_izq_m=v["x0"], y_sup_m=v["yb"] + tile_m, crs=crs_txt,
                                   transform=list(transf)[:6], instancias=instancias), fi)
            if "tif" in dirs:                                 # solo detectree2
                with rasterio.open(os.path.join(dirs["tif"], tesela + ".tif"), "w", driver="GTiff", height=tile,
                                   width=tile, count=3, dtype="uint8", crs=src.crs, transform=transf,
                                   compress="deflate") as dst:
                    dst.write(np.ascontiguousarray(np.transpose(rgb, (2, 0, 1))))
                feats = []
                for ins in instancias:
                    anillo = [[round(v["x0"] + x * tile_m, 3), round(v["yb"] + tile_m - y * tile_m, 3)] for x, y in ins["pts"]]
                    anillo.append(anillo[0])
                    feats.append(dict(type="Feature", properties=dict(clase=ins["clase"], fid=ins["fid"], parcial=ins["parcial"]),
                                      geometry=dict(type="Polygon", coordinates=[anillo])))
                gj = dict(type="FeatureCollection", features=feats)
                if crs_txt:
                    gj["crs"] = dict(type="name", properties=dict(name="urn:ogc:def:crs:%s" % crs_txt.replace(":", "::")))
                with open(os.path.join(dirs["gj"], tesela + ".geojson"), "w", encoding="utf-8") as fg:
                    json.dump(gj, fg)
            if n_prev[conj] < P["previas"] and lineas:
                pv = im.copy(); dd = ImageDraw.Draw(pv)
                for cl, pts in dibujo:
                    col = (255, 60, 60) if cl == "arbol" else (60, 120, 255)
                    dd.line([(x * tile, y * tile) for x, y in pts + [pts[0]]], fill=col, width=3)
                pv.resize((tile // 2, tile // 2)).save(os.path.join(dirs["pre"], "%s.jpg" % tesela), quality=90)
                n_prev[conj] += 1
        n_recortadas += recort
        n_descartadas += desc
        for k in cnt:
            inst[(conj, k)] += cnt[k]
        filas.append(dict(tesela=tesela, escena=nombre, zona=zona, conjunto=conj, x_izq_m=round(v["x0"], 2),
                          y_sup_m=round(v["yb"] + tile_m, 2), px=tile, gsd_m=round(gsd, 5), lado_m=round(tile_m, 2),
                          n_arbol=cnt["arbol"], n_grupo=cnt["grupo"], recortadas=recort, descartadas=desc,
                          frac_valida=round(vfrac, 3) if vfrac == vfrac else ""))
        if "inst" in dirs and not solo_resumen:               # columnas nuevas SIEMPRE al final
            filas[-1].update(tif=("teselas/geotiff/%s.tif" % tesela) if "tif" in dirs else "",
                             crs=(src.crs.to_string() if src.crs else ""), n_inst=len(instancias))
    if src is not None:
        src.close()

    L = ["--- %s (GSD teselas %.4f m/px, tesela %.1f m) ---" % (nombre, gsd, tile_m)]
    for c in CONJUNTOS:
        n_t = sum(1 for f in filas if f["conjunto"] == c)
        if not n_t and not por_conj[c]:
            continue
        n_v = sum(1 for f in filas if f["conjunto"] == c and f["n_arbol"] + f["n_grupo"] == 0)
        tot = {k: sum(1 for x in por_conj[c] if x["clase"] == k) for k in CLASES}
        uso = {k: sum(1 for x in por_conj[c] if x["clase"] == k and x["fid"] in usadas[c]) for k in CLASES}
        L.append("%-5s teselas %4d (vacias %d) | copas anotadas: arbol %d, grupo %d | que quedaron en alguna tesela: "
                 "arbol %d, grupo %d | instancias (con repeticion por solape): arbol %d, grupo %d"
                 % (c, n_t, n_v, tot["arbol"], tot["grupo"], uso["arbol"], uso["grupo"],
                    inst[(c, "arbol")], inst[(c, "grupo")]))
    L.append("copas recortadas por el borde: %d | etiquetas descartadas (<%.0f%% visibles): %d | teselas sin datos: %d"
             % (n_recortadas, 100 * P["min_visible"], n_descartadas, n_sin_datos))
    perdidas = {}
    for c in CONJUNTOS:
        for x in por_conj[c]:
            if x["fid"] not in usadas[c]:
                perdidas[(c, x["clase"])] = perdidas.get((c, x["clase"]), 0) + 1
    L.append("copas que no entraron en ninguna tesela (franja, bordes o sin datos): %s" % (perdidas or "ninguna"))
    if sin_conj:
        L.append("AVISO: %d copas sin `conjunto` valido (no se usan)" % len(sin_conj))
    if con_huecos:
        L.append("poligonos con huecos internos (se ignoran los huecos): %d" % con_huecos)
    return filas, "\n".join(L)


def lista_csv(valor, validos, nombre):
    """'yolo,coco' (o una lista del JSON) -> ('yolo', 'coco'), validando contra `validos`."""
    items = valor if isinstance(valor, (list, tuple)) else str(valor).split(",")
    items = [str(x).strip().lower() for x in items if str(x).strip()]
    for x in items:
        if x not in validos:
            sys.exit("--%s: '%s' no es valido. Use alguno de %s (separados por coma)." % (nombre, x, list(validos)))
    return tuple(dict.fromkeys(items))


# ---- escritura de anotaciones COCO
def area_shoelace(pts):
    """Area de un poligono (lista de (x, y)) por la formula de Gauss."""
    n = len(pts)
    return abs(sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))) / 2.0


def armar_coco_json(lista_filas, dir_inst, variante, tile):
    """Un JSON COCO con las teselas de `lista_filas`. 2clases: arbol=1, grupo=2. 1clase: solo arbol (grupo se descarta)."""
    cats = [dict(id=1, name="arbol"), dict(id=2, name="grupo")] if variante == "2clases" else [dict(id=1, name="arbol")]
    ids_cat = {"arbol": 1, "grupo": 2}
    imgs, anns = [], []
    for k, f in enumerate(lista_filas, 1):
        imgs.append(dict(id=k, file_name=f["tesela"] + ".png", width=tile, height=tile,
                         escena=f["escena"], zona=f["zona"]))
        d = json.load(open(os.path.join(dir_inst, f["tesela"] + ".json"), encoding="utf-8"))
        for ins in d["instancias"]:
            if variante == "1clase" and ins["clase"] != "arbol":
                continue
            pts = [(round(x * tile, 2), round(y * tile, 2)) for x, y in ins["pts"]]
            xs, ys = [q[0] for q in pts], [q[1] for q in pts]
            seg = [c for q in pts for c in q]
            anns.append(dict(id=len(anns) + 1, image_id=k, category_id=ids_cat[ins["clase"]], segmentation=[seg],
                             bbox=[round(min(xs), 2), round(min(ys), 2), round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2)],
                             area=round(area_shoelace(pts), 2), iscrowd=0, fid=ins["fid"], escena=f["escena"],
                             zona=f["zona"], parcial=ins["parcial"]))
    return dict(info=dict(description="teselas multiparcela (hacer_teselas_multi.py) - variante %s" % variante),
                licenses=[], categories=cats, images=imgs, annotations=anns)


# ----------------------------------------------------------------------------- principal
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, help="JSON con la lista de escenas (ver escenas.json)")
    ap.add_argument("--out", help="carpeta de salida (por defecto <carpeta del JSON>/dataset_multi)")
    for k, v in DEFECTOS.items():
        ap.add_argument("--" + k, type=type(v), help="por defecto %s (o el valor del JSON)" % v)
    ap.add_argument("--formato", help="formatos de salida separados por coma: yolo, coco, detectree2 "
                    "(por defecto yolo, o el valor del JSON). coco y detectree2 escriben tambien teselas/instancias/")
    ap.add_argument("--variantes_dt2", help="variantes para coco/detectree2 separadas por coma: 2clases (arbol, grupo) y/o "
                    "1clase (solo arbol; grupo se descarta). Por defecto 2clases,1clase (o el valor del JSON)")
    ap.add_argument("--zip", action="store_true", help="ademas crea un .zip de cada dataset (dentro de la carpeta de cada formato)")
    ap.add_argument("--solo_resumen", action="store_true", help="contar sin leer ni escribir imagenes")
    a = ap.parse_args()

    cfg_path = os.path.abspath(a.config)
    base = os.path.dirname(cfg_path)
    cfg = json.load(open(cfg_path, encoding="utf-8"))
    P = {k: (getattr(a, k) if getattr(a, k) is not None else cfg.get(k, d)) for k, d in DEFECTOS.items()}
    formatos = lista_csv(a.formato if a.formato is not None else cfg.get("formato", DEFECTOS_TXT["formato"]), FORMATOS, "formato")
    variantes = lista_csv(a.variantes_dt2 if a.variantes_dt2 is not None else cfg.get("variantes_dt2", DEFECTOS_TXT["variantes_dt2"]),
                          VARIANTES, "variantes_dt2")
    if not formatos:
        sys.exit("--formato vacio: use al menos uno de %s" % list(FORMATOS))
    if ("coco" in formatos or "detectree2" in formatos) and not variantes:
        sys.exit("--variantes_dt2 vacio: use al menos uno de %s" % list(VARIANTES))
    escenas = cfg["escenas"]
    nombres = [e["nombre"] for e in escenas]
    if len(set(nombres)) != len(nombres):
        sys.exit("Los nombres de escena deben ser unicos: %s" % nombres)

    def ruta(spec):
        arch, capa = separar_ruta(spec, "")
        arch = arch if os.path.isabs(arch) else os.path.join(base, arch)
        return arch + (":" + capa if capa and arch.lower().endswith(".gpkg") else "")
    for e in escenas:
        e["tif"] = e["tif"] if os.path.isabs(e["tif"]) else os.path.join(base, e["tif"])
        e["gpkg"], e["zonas"] = ruta(e["gpkg"]), ruta(e["zonas"])

    out = os.path.abspath(a.out) if a.out else os.path.join(base, "dataset_multi")
    dirs = dict(img=os.path.join(out, "teselas", "images"), lab=os.path.join(out, "teselas", "labels"),
                pre=os.path.join(out, "previas"))
    extra = "coco" in formatos or "detectree2" in formatos
    if extra:
        dirs["inst"] = os.path.join(out, "teselas", "instancias")
    if "detectree2" in formatos:
        dirs["tif"] = os.path.join(out, "teselas", "geotiff")
        dirs["gj"] = os.path.join(out, "teselas", "geojson_mapa")
    if not a.solo_resumen:
        for d in dirs.values():
            os.makedirs(d, exist_ok=True)
    print("parametros:", P)
    if formatos != ("yolo",):
        print("formatos:", formatos, "| variantes:", variantes)

    filas, resumenes = [], []
    for e in escenas:
        f, r = procesar_escena(e, P, dirs, a.solo_resumen)
        filas += f
        resumenes.append(r)
    nombres_t = [f["tesela"] for f in filas]
    if len(set(nombres_t)) != len(nombres_t):
        dup = sorted({n for n in nombres_t if nombres_t.count(n) > 1})[:5]
        sys.exit("Hay teselas con el mismo nombre (zonas repetidas dentro de una escena?): %s" % dup)

    T = ["=== RESUMEN (%d escenas: %s) ===" % (len(escenas), ", ".join(nombres)),
         "GSD teselas %s m/px | tesela %d px | solape %.0f%% | franja %.0f m" % (P["gsd"], P["tile"], 100 * P["solape"], P["franja"])]
    T += resumenes
    T.append("--- TOTAL (todas las escenas) ---")
    for c in CONJUNTOS:
        ft = [f for f in filas if f["conjunto"] == c]
        if ft:
            T.append("%-5s teselas %4d | instancias en teselas: arbol %d, grupo %d" %
                     (c, len(ft), sum(f["n_arbol"] for f in ft), sum(f["n_grupo"] for f in ft)))
    txt = "\n".join(T)
    print("\n" + txt)
    if a.solo_resumen:
        return
    with open(os.path.join(out, "resumen_teselas.txt"), "w", encoding="utf-8") as f:
        f.write(txt + "\n")
    with open(os.path.join(out, "manifiesto.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0].keys()))
        w.writeheader(); w.writerows(filas)

    # ---- datasets
    raices = dict(yolo=os.path.join(out, "dataset_yolo"), coco=os.path.join(out, "dataset_coco"),
                  detectree2=os.path.join(out, "dataset_detectree2"))
    for fm in formatos:                       # solo se rehacen los formatos pedidos
        if os.path.isdir(raices[fm]):
            shutil.rmtree(raices[fm])
    conteos = []                              # (formato, variante, dataset, split, teselas, arbol, grupo)

    def enlazar(srcf, dst_dir, nombre_arch):
        os.makedirs(dst_dir, exist_ok=True)
        dst = os.path.join(dst_dir, nombre_arch)
        try:
            os.link(srcf, dst)
        except OSError:
            shutil.copy2(srcf, dst)

    def poner(nombre_t, carpeta, split):
        for sub, d in (("images", dirs["img"]), ("labels", dirs["lab"])):
            ext = ".png" if sub == "images" else ".txt"
            enlazar(os.path.join(d, nombre_t + ext), os.path.join(carpeta, sub, split), nombre_t + ext)

    def escribir_yolo(nombre, splits, val_por_escena):
        carpeta = os.path.join(raices["yolo"], nombre)
        for split, lista in splits.items():
            for f in lista:
                poner(f["tesela"], carpeta, split)
        for esc, lista in val_por_escena.items():            # val_<ESCENA>.txt: './images/val/<tesela>.png'
            with open(os.path.join(carpeta, "val_%s.txt" % esc), "w", encoding="utf-8") as t:
                t.write("\n".join("./images/val/%s.png" % n for n in lista) + "\n")
        y = "path: %s\ntrain: images/train\nval: images/val\n" % carpeta.replace("\\", "/")
        if splits["test"]:
            y += "test: images/test\n"
        y += "names:\n  0: arbol\n  1: grupo\n"
        with open(os.path.join(carpeta, "data.yaml"), "w", encoding="utf-8") as fy:
            fy.write(y)
        n = {k: len(v) for k, v in splits.items()}
        with open(os.path.join(carpeta, "escenas.json"), "w", encoding="utf-8") as fj:
            json.dump(dict(dataset=nombre, escenas_val=sorted(val_por_escena), todas=nombres,
                           teselas=dict(train=n["train"], val=n["val"], test=n["test"])), fj, indent=1)

    def escribir_coco(nombre, variante, splits, val_por_escena):
        """dataset_coco/<variante>/<ds>/images/<split>/*.png + annotations/<split>.json (+ val_<ESC>.json)."""
        carpeta = os.path.join(raices["coco"], variante, nombre)
        os.makedirs(os.path.join(carpeta, "annotations"), exist_ok=True)
        for split, lista in splits.items():
            if not lista:
                continue
            for f in lista:
                enlazar(os.path.join(dirs["img"], f["tesela"] + ".png"), os.path.join(carpeta, "images", split), f["tesela"] + ".png")
            coco = armar_coco_json(lista, dirs["inst"], variante, P["tile"])
            with open(os.path.join(carpeta, "annotations", split + ".json"), "w", encoding="utf-8") as fj:
                json.dump(coco, fj)
            conteos.append(("coco", variante, nombre, split, len(lista),
                            sum(1 for x in coco["annotations"] if x["category_id"] == 1),
                            sum(1 for x in coco["annotations"] if x["category_id"] == 2)))
        sub = {f["tesela"]: f for f in splits["val"]}
        for esc, lista in val_por_escena.items():             # val_<ESC>.json: equivale a val_<ESC>.txt de YOLO
            coco = armar_coco_json([sub[n] for n in lista], dirs["inst"], variante, P["tile"])
            with open(os.path.join(carpeta, "annotations", "val_%s.json" % esc), "w", encoding="utf-8") as fj:
                json.dump(coco, fj)
        n = {k: len(v) for k, v in splits.items()}
        with open(os.path.join(carpeta, "escenas.json"), "w", encoding="utf-8") as fj:
            json.dump(dict(dataset=nombre, formato="coco", variante=variante,
                           categorias=["arbol", "grupo"] if variante == "2clases" else ["arbol"],
                           escenas_val=sorted(val_por_escena), todas=nombres, teselas=n), fj, indent=1)

    def escribir_dt2(nombre, variante, splits, val_por_escena):
        """dataset_detectree2/<variante>/<ds>/<split>/<tesela>.tif + <tesela>.geojson (coordenadas de MAPA).
        PENDIENTE: confirmar la convencion de get_tree_dicts de la version de detectree2 usada en Colab
        (coordenadas en pixeles o CRS, eje y, nombre del campo de clase) y adaptar si hace falta.
        Mientras tanto la ruta principal de entrenamiento es dataset_coco."""
        carpeta = os.path.join(raices["detectree2"], variante, nombre)
        for split, lista in splits.items():
            if not lista:
                continue
            na = ng = 0
            for f in lista:
                dst = os.path.join(carpeta, split)
                enlazar(os.path.join(dirs["tif"], f["tesela"] + ".tif"), dst, f["tesela"] + ".tif")
                gj = json.load(open(os.path.join(dirs["gj"], f["tesela"] + ".geojson"), encoding="utf-8"))
                if variante == "1clase":
                    gj["features"] = [x for x in gj["features"] if x["properties"]["clase"] == "arbol"]
                na += sum(1 for x in gj["features"] if x["properties"]["clase"] == "arbol")
                ng += sum(1 for x in gj["features"] if x["properties"]["clase"] == "grupo")
                with open(os.path.join(dst, f["tesela"] + ".geojson"), "w", encoding="utf-8") as fg:
                    json.dump(gj, fg)
            conteos.append(("detectree2", variante, nombre, split, len(lista), na, ng))
        n = {k: len(v) for k, v in splits.items()}
        with open(os.path.join(carpeta, "escenas.json"), "w", encoding="utf-8") as fj:
            json.dump(dict(dataset=nombre, formato="detectree2", variante=variante,
                           pendiente="confirmar la convencion de get_tree_dicts de la version de detectree2 usada en Colab",
                           escenas_val=sorted(val_por_escena), todas=nombres, teselas=n), fj, indent=1)

    def armar(nombre, sel_train, sel_val, sel_test):
        splits = {"train": [f for f in filas if sel_train(f)], "val": [f for f in filas if sel_val(f)],
                  "test": [f for f in filas if sel_test(f)]}           # los splits se calculan UNA sola vez
        n_tr, n_va, n_test = len(splits["train"]), len(splits["val"]), len(splits["test"])
        if not n_tr or not n_va:
            print("(aviso) dataset %s omitido: %d teselas de train, %d de val" % (nombre, n_tr, n_va))
            return
        val_por_escena = {}
        for f in splits["val"]:
            val_por_escena.setdefault(f["escena"], []).append(f["tesela"])
        if "yolo" in formatos:
            escribir_yolo(nombre, splits, val_por_escena)
            for split, lista in splits.items():
                if lista:
                    conteos.append(("yolo", "2clases", nombre, split, len(lista),
                                    sum(f["n_arbol"] for f in lista), sum(f["n_grupo"] for f in lista)))
        for variante in variantes:
            if "coco" in formatos:
                escribir_coco(nombre, variante, splits, val_por_escena)
            if "detectree2" in formatos:
                escribir_dt2(nombre, variante, splits, val_por_escena)
        print("dataset %-12s train %4d | val %4d | test %3d | val por escena: %s" %
              (nombre, n_tr, n_va, n_test, {k: len(v) for k, v in val_por_escena.items()}))

    es = lambda c: (lambda f: f["conjunto"] == c)
    sin_test = lambda f: f["conjunto"] in ("train", "val")
    armar("fold1", es("train"), es("val"), es("test"))
    armar("fold2", es("val"), es("train"), es("test"))
    armar("final", sin_test, es("val"), es("test"))
    if len(nombres) >= 2:
        for n in nombres:
            armar("loso_%s" % n, lambda f, n=n: f["escena"] != n and f["conjunto"] in ("train", "val"),
                  lambda f, n=n: f["escena"] == n, lambda f: False)

    if formatos != ("yolo",):                 # bloque de conteos por formato / variante / split (solo con formatos nuevos)
        B = ["", "--- CONTEOS POR FORMATO, VARIANTE Y SPLIT (teselas | arbol | grupo) ---"]
        for fm, va, ds, sp, nt, na, ng in conteos:
            B.append("%-10s %-8s %-12s %-5s teselas %4d | arbol %4d | grupo %4d" % (fm, va, ds, sp, nt, na, ng))
        if "1clase" in variantes:
            B.append("(1clase: los 'grupo' se descartan y quedan como fondo sin etiquetar)")
        if "detectree2" in formatos:
            B.append("(detectree2 nativo: PENDIENTE confirmar la convencion de get_tree_dicts de la version usada en Colab; "
                     "la ruta principal es dataset_coco)")
        print("\n".join(B))
        with open(os.path.join(out, "resumen_teselas.txt"), "a", encoding="utf-8") as f:
            f.write("\n".join(B) + "\n")

    if a.zip:
        carpetas_zip = []
        for fm in formatos:
            if fm == "yolo":
                carpetas_zip.append(raices["yolo"])
            else:
                carpetas_zip += [os.path.join(raices[fm], v) for v in variantes]
        for raiz in carpetas_zip:
            if not os.path.isdir(raiz):
                continue
            for d in sorted(os.listdir(raiz)):
                if os.path.isdir(os.path.join(raiz, d)):
                    z = shutil.make_archive(os.path.join(raiz, d), "zip", raiz, d)
                    print("zip:", z, "(%.0f MB)" % (os.path.getsize(z) / 1e6))
    print("\nListo. Revisa %s y las previas en %s" % (os.path.join(out, "resumen_teselas.txt"), dirs["pre"]))


if __name__ == "__main__":
    main()
