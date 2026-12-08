# Entrenar con varias parcelas (SC, P32, P27...)

Herramienta **offline**: arma los datasets de entrenamiento en la PC. La API no la usa; para
detectar copas, la API corta el ortomosaico por su cuenta.

Archivos de este procedimiento:

| Archivo | Para qué |
|---|---|
| `hacer_teselas_multi.py` | junta varias parcelas en un solo teselado y escribe los datasets en YOLO, COCO y/o detectree2 |
| `escenas.ejemplo.json` | plantilla para describir cada parcela (ortomosaico, copas, zonas). Cópienla como `escenas.json` con sus rutas; `escenas.json` no se sube a git |
| `revisar_anotaciones.py` | informe de calidad de las anotaciones (solo lectura): genera `informe_anotaciones\`. **Todavía no está en el repo** |
| `preparar_drive.py` | arma en Drive la estructura de carpetas que leen los cuadernos. **Todavía no está en el repo** |
| `entrenamiento/cuadernos/SCDA_YOLO_multiescena_v2.ipynb` | Colab: entrena YOLO y mide **por parcela** |
| `entrenamiento/cuadernos/SCDA_detectree2_multiescena.ipynb` | Colab: entrena Mask R-CNN (detectree2) con las mismas métricas |

Los comandos de abajo se corren desde `backend/herramientas/hacer_teselas_multi/` con el Python
del entorno del backend (por ejemplo `..\..\.venv\Scripts\python.exe`). Necesita
`numpy rasterio shapely pillow`, que ya están en el entorno.

---

## 1. Anotar cada parcela

Una parcela = un GeoPackage de **copas** y otro de **zonas** (pueden ser capas de un mismo archivo; las capas se eligen con `archivo.gpkg:capa`).

| Capa | Campos | Notas |
|---|---|---|
| copas | `clase` (`arbol`/`grupo`), `conjunto` (`train`/`val`/`test`) | los demás campos no se usan |
| zonas | `zona`, `conjunto` | rectángulos que delimitan el terreno de cada conjunto |

**El `conjunto` de cada copa sale del campo `conjunto` de la copa, no de la zona donde cae.** El teselado solo usa una copa dentro de las zonas de su mismo conjunto: si una copa dice `train` pero cae en una zona `val`, se pierde (el informe de calidad la marca como ERROR). Por eso hay que mantener copa y zona coherentes.

Reglas que no se pueden saltar:
- **Mismo criterio en todas las parcelas** (tamaño mínimo de copa, qué es `grupo`). Escribilo antes de empezar.
- **Anotar TODO lo que haya dentro de cada zona**; lo no anotado se aprende como "fondo".
- **Mismo CRS que el ortomosaico** (el script lo comprueba y se detiene si no coincide).
- **Nombres de zona únicos** y con el nombre de la escena como prefijo (`p32_t1`, `sc_v1`...); así las teselas no repiten el prefijo.
- Zonas de conjuntos distintos separadas (el script deja una franja de 10 m).

## 2. Repartir train / val / test

- **Cada parcela debe tener zonas en train y en val**, repartidas por el terreno (con una sola zona de cada, la medida depende de un solo trozo).
- **Test:** poné `conjunto = test` en una o dos zonas que no vas a tocar hasta el final. Hoy **no hay test**: se evalúa con `fold1`, `fold2` y `loso_*`.
- Mínimos orientativos: val con **≥ 80–100 `arbol`** sumando parcelas; `grupo` solo se puede evaluar si hay ≥ 20–30 en val.

## 3. Describir las parcelas (`escenas.json`)

Ejemplo con los archivos reales (V2). Las rutas pueden ser absolutas o relativas a la carpeta del JSON (ver `escenas.ejemplo.json`):

```json
{"gsd": 0.05, "escenas": [
  {"nombre": "sc",
   "tif": ".../SEGMENTACION PARCELAS/Mario_BLion_Santa_Cruz.tif",
   "gpkg": ".../DATOS DE ENTRNAMIENTO/anotacionV2/santa_cruz/anotacionV2Base_p_santa_cruz.gpkg:capas_base_sc_v2",
   "zonas": ".../DATOS DE ENTRNAMIENTO/anotacionV2/santa_cruz/zonas_p_sc.gpkg:zonas_p_sc"},
  {"nombre": "p32",
   "tif": ".../SEGMENTACION PARCELAS/Ortomosaicos_parcelas_Qgis/parcela_32/parcela_32.tif",
   "gpkg": ".../DATOS DE ENTRNAMIENTO/anotacionV2/p32/Copa_parcela_32_base.gpkg:parcela_32_base",
   "zonas": ".../DATOS DE ENTRNAMIENTO/anotacionV2/p32/zonas_p_32.gpkg:zonas_p_32"}
]}
```

(en el archivo real las rutas están completas.) Notas:
- Los nombres de escena van en minúscula (`sc`, `p32`) para coincidir con el prefijo de las zonas.
- Las zonas también pueden ser un `.geojson`. Cada parcela se reescala a `gsd` por su cuenta (se puede poner `"gsd"` dentro de una escena; usá el mismo para todas).
- **SC:** se usa `anotacionV2Base_p_santa_cruz.gpkg` (tiene `clase` y `conjunto`). `anotaciones_p_santa_cruz_v2.gpkg` (capa `capas_sc_v2`) es una copia con las mismas geometrías pero **sin atributos**; no se usa.
- **P27 queda fuera por ahora.** Le falta: los campos `clase` y `conjunto` en las copas (`anotacionV2Base_p_27.gpkg`), un gpkg de zonas con `zona` y `conjunto`, el ortomosaico y una entrada en `escenas.json`.
- Los valores por defecto (`tile=1024`, `gsd=0.05`, `solape=0.25`, `franja=10` m, `min_visible=0.30`, `previas=6`) se pueden poner también en el JSON, igual que `formato` y `variantes_dt2` (ej.: `"formato": "yolo,coco"`). Lo que se escribe en la línea de comandos manda sobre el JSON.

## 4. Revisar la calidad de las anotaciones

```powershell
python revisar_anotaciones.py --config escenas.json
python revisar_anotaciones.py --config escenas.json --extra "p27=RUTA/anotacionV2Base_p_27.gpkg:anotacionV2Base_p_27"
```

Escribe `informe_anotaciones\` junto al JSON: `informe.md` (resumen ERROR / AVISO / INFO), `copas.csv`, `zonas.csv`, `pares_solapados.csv`, `problemas.geojson` (abrilo en QGIS) y `resumen.json`. No modifica ningún dato. Con `--extra` se revisan parcelas que todavía no están en el JSON (el informe dice qué les falta). `--con_raster` además mira si las copas caen sobre zonas sin datos del ortomosaico. Revisá los ERROR antes de generar los datasets.

## 5. Generar los datasets

Primero solo contar (no lee imágenes):

```powershell
python hacer_teselas_multi.py --config escenas.json --solo_resumen
```

Revisá por parcela y conjunto: copas anotadas, cuántas entraron en alguna tesela, avisos. Cuando esté bien:

```powershell
python hacer_teselas_multi.py --config escenas.json --zip                                  # solo YOLO (como siempre)
python hacer_teselas_multi.py --config escenas.json --formato yolo,coco,detectree2 --zip   # los tres
```

Revisá las `previas\` (polígonos sobre la imagen) de **cada parcela**. Todo sale en `dataset_multi\` (o `--out`). Las **mismas teselas, splits y folds** sirven a todos los formatos, así se comparan modelos de forma justa:

| Dataset | Entrena con | Valida con |
|---|---|---|
| `fold1` | zonas `train` de todas las parcelas | zonas `val` de todas |
| `fold2` | zonas `val` | zonas `train` |
| `loso_<ESC>` | las demás parcelas | toda la parcela `<ESC>` (**no la vio**) |
| `final` | todo | (ya visto; sus métricas **no sirven**) |

Si hay zonas `test`, van a `images/test` en todos. Cada dataset trae su lista de val por parcela (`val_<ESC>.txt` en YOLO, `annotations/val_<ESC>.json` en COCO).

### Formatos y variantes

| Flag | Valores | Por defecto |
|---|---|---|
| `--formato` | `yolo`, `coco`, `detectree2` (separados por coma) | `yolo` |
| `--variantes_dt2` | `2clases`, `1clase` (valen para `coco` y `detectree2`) | `2clases,1clase` |

Decisiones de clases:
- **YOLO: siempre 2 clases** (`arbol`=0, `grupo`=1). Con solo `--formato yolo` la salida es idéntica a la de siempre.
- **COCO / detectree2, variante `2clases`:** `arbol`=1, `grupo`=2.
- **COCO / detectree2, variante `1clase`:** solo `arbol`=1. Las copas `grupo` se **descartan**: en la imagen quedan como fondo sin etiquetar (el modelo aprende a no detectarlas). El informe de calidad cuantifica cuánto área anotada son grupos.

Carpetas que se escriben (`dataset_multi\`):

| Carpeta | Contenido |
|---|---|
| `teselas\images`, `teselas\labels` | PNG y etiquetas YOLO (siempre) |
| `teselas\instancias\<tesela>.json` | las instancias de cada tesela (solo con `coco`/`detectree2`): misma fuente para los tres formatos |
| `teselas\geotiff\<tesela>.tif` | tesela de 3 bandas georreferenciada (solo con `detectree2`) |
| `teselas\geojson_mapa\<tesela>.geojson` | polígonos en coordenadas de mapa (CRS del ortomosaico), con `clase`, `fid`, `parcial`; sirve para revisar en QGIS (solo con `detectree2`) |
| `dataset_yolo\<ds>\` | `images`/`labels` por split, `data.yaml`, `val_<ESC>.txt` |
| `dataset_coco\<variante>\<ds>\` | `images\{train,val[,test]}`, `annotations\{train,val[,test]}.json`, `annotations\val_<ESC>.json`, `escenas.json` |
| `dataset_detectree2\<variante>\<ds>\{train,val[,test]}\` | `<tesela>.tif` + `<tesela>.geojson` (coordenadas de mapa, ya filtrado por variante) |

Cada carpeta de dataset es **autocontenida** (las imágenes se enlazan o copian dentro), así que `--zip` genera un `.zip` por dataset que se sube tal cual a Colab (`dataset_coco\<variante>\<ds>.zip`, etc.).

Detalle de COCO: `segmentation` en píxeles de la tesela (`pts*1024`, 2 decimales), `bbox` [x, y, w, h] del polígono, `area` por la fórmula de Gauss, `iscrowd`=0, ids únicos por JSON, teselas sin copas incluidas (sin anotaciones). `file_name` es el nombre del PNG, relativo a `images/<split>`. Los extras `fid`, `escena`, `zona` y `parcial` (copa recortada por el borde de la tesela) no molestan a `register_coco_instances`.

El `manifiesto.csv` gana tres columnas **al final** (`tif`, `crs`, `n_inst`) solo cuando se pide `coco` o `detectree2`. El resumen gana un bloque con conteos por formato, variante y split.

> **PENDIENTE (detectree2 nativo):** `dataset_detectree2` está implementado pero **no se confirmó la convención de `get_tree_dicts` de la versión de detectree2 usada en Colab** (coordenadas en píxeles o en CRS, inversión del eje y, campo de clase). Hay que fijar la versión, leer su `get_tree_dicts` y, si hace falta, adaptar la escritura. **La ruta principal para entrenar detectree2 es `dataset_coco`** (con `register_coco_instances`), que no depende de la versión.

## 6. Entrenar y medir (Colab)

**YOLO:** subí los `.zip` de `dataset_yolo` a Drive y abrí `SCDA_YOLO_multiescena_v2.ipynb`. Cambiá solo `FOLD` y `MODELOS` en la celda de configuración.

| Orden | `FOLD` | Qué responde |
|---|---|---|
| 1 | `fold1` y `fold2` | rendimiento en general (promediá los dos) |
| 2 | `loso_sc`, `loso_p32` | ¿funciona en una parcela que nunca vio? |
| 3 | `final` | el modelo definitivo (sus métricas **no sirven**) |

**detectree2 (Mask R-CNN):** subí los `.zip` de `dataset_coco\<variante>`; registrá `train` y `val` con `register_coco_instances` (`image_root` = `images/train` o `images/val`). Medí por parcela con los `val_<ESC>.json`. Usá los mismos `fold1`, `fold2` y `loso_*` que en YOLO.

Compará los modelos con la tabla por parcela, no con el promedio general: un promedio puede esconder que en bosque denso falla. Con una semilla, los resultados son exploratorios. Con tan pocas copas en `loso_sc` (entrena solo con P32) esperá resultados malos: es un dato sobre la cantidad de anotaciones, no sobre el modelo.

## 7. Después del entrenamiento

1. Elegí el modelo por los resultados de `fold1`, `fold2` y `loso_*`.
2. Evaluá **una sola vez** en `test` (si lo tenés) con el modelo elegido.
3. Entrená `final` con ese modelo y copiá su `best.pt` a `backend/modelos/`. Para detectree2, `model_best.pth` junto con `config.yaml` y `clases.json` (los guarda el cuaderno); son pesados: van en Drive, no en git.
4. En la API dejá `GSD_OBJETIVO=0.05` (la resolución de las teselas) y `CLASES=arbol`.
5. Elegí `CONFIANZA_MIN` con val (curva F1 de la carpeta de la corrida), no con la parcela de prueba.
6. Probá la API en una parcela que **no** entró al entrenamiento.
7. La API ya reduce el ortomosaico a 0.05 m/px y lo corta en mosaicos de 1024 px; lo que no tiene datos se rellena con gris 114, igual que en estas teselas. Eso vale para YOLO y para detectree2.

## 8. Cuidados

- **Ortomosaicos de 16 bits:** el script los pasa a 8 bits con los mismos percentiles que usa la API.
- **Más de 3 bandas:** se usan las 3 primeras; la 4.ª se toma como transparencia.
- **Orden de los pasos:** si cambiás zonas o anotaciones, volvé a generar los datasets y a subir los zips. Cada corrida borra y rehace las carpetas de los **formatos que pedís** (`dataset_yolo`, `dataset_coco`, `dataset_detectree2`); las de los demás formatos quedan como estaban.
- **`--out` distinto** si querés conservar una corrida anterior.
- **Memoria:** el Colab gratuito aguanta bien `batch=8` a 1024 px con YOLO n; con modelos `s` bajá a 4 si falla.
- **Reescalado:** SC (0.0122 m/px) se reduce ~4.1× y P32 (0.0294 m/px) ~1.7× para llegar a 0.05 m/px; las copas de cada parcela no tienen la misma nitidez.
