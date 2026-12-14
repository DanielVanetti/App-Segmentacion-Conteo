# Contexto del proyecto: segmentación de copas de árboles con YOLO + API en FastAPI

## Qué queremos construir
Un sistema que reciba un **ortomosaico de dron (GeoTIFF)** y devuelva **cada copa de árbol segmentada** como polígono georreferenciado (GeoJSON), con conteo y área en m².

Flujo completo:
1. **Entrenamiento (Google Colab, GPU T4):** YOLOv8-seg (Ultralytics) sobre teselas anotadas → produce `best.pt`.
2. **Servicio (FastAPI):** carga `best.pt` una sola vez, recibe el GeoTIFF, lo corta en teselas con traslape, predice, une resultados sin duplicar copas, convierte píxeles a coordenadas y devuelve GeoJSON.

Este trabajo nace de un TFG de la Universidad Nacional (Costa Rica). También servirá como base para otro equipo que hará lo mismo para **detectar maleza en pasturas** (mismo flujo, otra clase).

## Equipo
Jose Alejandro Chaves, Daniel González y Josué Solórzano. Explicaciones en español, lenguaje simple.

## Estado actual

### Datos
- Material de práctica: DJI Zenmuse P1, parcela 10. **No son los datos finales de la ECA.**
- `dataset_v2.zip` (Drive, ID `1XhPZGAjrYtNCVMjcstexS3qLIYW49L0U`): carpetas `images/` y `labels/` con `train_v2` (7 teselas, 31 copas) y `val_v2` (7 teselas, 23 copas). Etiquetas en formato YOLO-seg (polígonos normalizados), una sola clase: `0: tree`.
- El ZIP se genera en la PC con `armar_dataset_v2.py` (corta y exporta; no está en este repo todavía).
- Anotación hecha en CVAT con polígonos. Criterio: solo copas completas, sin copas dudosas.
- Hay un ortomosaico `parcela_32.tif` en Drive (ID `1U9h9A98CfDYHqO2qqEXEbxpJMp54iWER`). **Falta confirmar si es GeoTIFF** (tiene CRS y transform). Se verifica con `rasterio.open(f).crs`.

### Entrenamiento (cuaderno `SCDA_ensayo2_YOLOv8seg.ipynb`)
- Configuración base: `yolov8n-seg.pt`, `epochs=60`, `imgsz=1024`, `batch=4`, `patience=20`.
- Repite cada experimento con 3 semillas, evalúa con pycocotools (mismo protocolo que detectree2) y guarda un CSV de registro en Drive.
- Regla del borde: copas que tocan el borde de la tesela (3 px) no cuentan ni como anotación ni como predicción.
- Pesos guardados en `MyDrive/SCDA_practica/ensayo2/yolo/pesos/base_s{semilla}.pt` (es el `best.pt` renombrado).
- **Resultado: mAP50 = 0,0, precisión 0 y exhaustividad 0.** Predice 1–2 copas donde hay 14. El early stopping cortó en la época 22–28. La causa principal es la falta de datos (31 copas), no el código.

### API (paquete `app/`, arquitectura por capas con puertos y adaptadores; ver README §9)
- Arranque: `python -m uvicorn app.main:app`. Consola: `python procesar.py <tif>`. Pruebas: `python -m pytest -q`.
- Clases concretas solo en `app/contenedor.py`; el núcleo (`app/servicios/`) depende de `app/dominio/puertos.py`.
- PNG/JPG (`lector_imagen_simple.py`): exigen `gsd` (m/px); sin él se estima de los metadatos DJI (`gsd_exif.py`: altura XMP, focal y sensor del EXIF) o 422. Coordenadas en píxeles, sin máscara. Se cargan enteros en memoria (máx. 100 Mpx). Solo en `/trabajos`: los proyectos exigen GeoTIFF.
- Salidas extra (`generador_vista.py`, `generador_mascara.py`, `GENERAR_VISTA`/`GENERAR_MASCARA`): vista previa PNG y máscara GeoTIFF con el id de cada copa (el mismo del GeoJSON), a la resolución del modelo. En `/trabajos/{id}/imagen|mascara` y en `/api/proyectos/{id}/trabajos/{id}/vista|mascara`. Si fallan se anota y el GeoJSON se conserva.
- Polígonos de YOLO que se cruzan: `make_valid` puede dar `GeometryCollection → MultiPolygon`; `_poligonos` baja por todos los niveles. Antes se perdían copas grandes: resultados viejos pueden tener menos copas.
- `POST /trabajos`: sube el .tif (a disco por partes), devuelve `id`, procesa con `BackgroundTasks`.
- `GET /trabajos/{id}`: estado (`en cola`, `procesando` + progreso, `terminado`, `error`).
- `GET /trabajos/{id}/resultado`: GeoJSON en EPSG:4326 con `id`, `confianza` y `area_m2` (si el CRS es proyectado o se dio `gsd`).
- Lee el ortomosaico por ventanas con Rasterio (`TESELA=1024`, `TRASLAPE=192`). Bandas 1-3, conversión a 8 bits por percentiles 2–98, RGB→BGR antes de `predict`.
- Copas en el traslape (`servicios/union_mosaicos.py`): las detecciones de mosaicos distintos que se solapan ≥ 30 % del área de la más chica son la misma copa. Queda la que algún mosaico vio entera (sin tocar un borde interno); si todas están cortadas, se unen. Un pedazo cortado sin pareja solo queda si su centroide cae en el núcleo de su mosaico (la regla anterior). Antes, una copa más grande que el traslape salía en 2 o 4 pedazos con bordes rectos: en `parcela_32` con el YOLO26n `final` se pasó de 79 a 68 copas.
- El estado de los trabajos vive en memoria (pendiente de pasar a base de datos).
- **Escala:** `GSD_OBJETIVO` (por defecto 0.05 m/px) = resolución con que se entrenó el modelo. El pipeline lee cada ventana más grande (`TESELA * factor`) y la reduce a `TESELA` px; los polígonos se devuelven a la escala original. Si el modelo se reentrena a otra resolución, cambiar este valor. Con `0` no reescala.
- **Clases:** `CLASES` (por defecto `arbol`) filtra en `predict(classes=...)`. El modelo de Santa Cruz en `modelos/best.pt` (`fold1`, YOLO26n-seg, 2 clases; hay un YOLOv8n `final` del 8-dic sin integrar) tiene `0: arbol` y `1: grupo`; `grupo` se ignora y no cuenta. Con un modelo cuya clase no coincide (p. ej. `tree`) no se filtra y se avisa.
- Incluye `requirements.txt` y `Dockerfile` (torch CPU).

### Proyectos y persistencia (RF-01 a RF-04)
- Prefijo `/api` (lo usa el frontend). Contrato del front en `frontend/src/shared/api/types.ts`: JSON en **camelCase**; errores `{"mensaje", "detalle"}` en español.
- PostgreSQL 17 + PostGIS en Docker (`docker compose up -d db`, puerto **5434**; el 5433 lo usa otro proyecto del equipo). URL en `backend/.env` (`DATABASE_URL`, con `127.0.0.1`, no `localhost`). `cargar_env()` (`config.py`) lo lee al importar `app.main` y en el procesador; la terminal manda. `procesar.py` no lo lee (no necesita base). En las pruebas, `conftest.py` borra `DATABASE_URL` para no tocar la base real.
- Esquema con **Alembic** (`migraciones/versions/`). Tablas nuevas = migración nueva; no editar la 0001.
- Puerto `RepositorioProyectos` con dos adaptadores: `bd/repositorio_proyectos_postgis.py` y `repositorio_proyectos_memoria.py` (pruebas, o si falta `DATABASE_URL`; `/salud` dice cuál se usa).
- CRUD completo: `POST`, `GET`, `PATCH` (nombre, sitio, descripción, fecha de vuelo; solo los campos enviados) y `DELETE /api/proyectos/{id}` (borra archivos, ejecuciones y copas; 409 con una detección en curso).
- Un ortomosaico por proyecto; cargar otro lo reemplaza. La subida va a `datos/temporales/`, se valida y solo entonces pasa a `datos/proyectos/<id>/`: un archivo inválido no borra el anterior.
- Validación (`servicios/validacion_ortomosaico.py`): sin CRS o con menos de 3 bandas se rechaza (422). Resolución fuera de `GSD_MIN`–`GSD_MAX` o CRS distinto de EPSG:5367 se acepta con advertencia.
- La huella se guarda en el CRS de origen con su SRID (DD-04) y la envolvente en EPSG:5367 aparte para el visor.
- Pruebas de PostGIS: `tests/test_repositorio_postgis.py`, con `DATABASE_URL_PRUEBAS` (base `copas_pruebas`, que se vacía; se lee del `.env`). Se saltan si la base no responde.

### Ejecuciones de detección (RF-06 a RF-12; DD-01, DD-02)
- Rutas `/api/proyectos/{id}/trabajos` (el front los llama "trabajos"; en la base es la tabla `ejecucion`, migración 0002). Contrato: `TrabajoInferencia` y `ParametrosInferencia` del front.
- La API **no procesa**: crea la fila `en_cola` y responde 202. El procesador (`servicios/procesador.py`) la toma con `FOR UPDATE SKIP LOCKED`, avanza mosaico por mosaico y renueva `latido`.
- `PROCESADOR_INTEGRADO=1` (por defecto): el procesador corre en un hilo de la API. Con `0` se corre aparte: `python -m app.procesador` (necesita `DATABASE_URL`). Sin base de datos siempre va integrado.
- Una ejecución activa por proyecto (índice único parcial en PostgreSQL). Con una activa no se puede borrar el proyecto ni cambiar el ortomosaico (409).
- Cancelar: en cola se cancela al instante; ejecutando se marca `cancelacion_solicitada` y el procesador se detiene al terminar el mosaico en curso. Se borra el resultado parcial.
- Si el procesador se cae, la ejecución queda sin latido y a los `INTERRUPCION_S` (300 s) se marca fallida ("Interrumpida").
- `confianzaMinima` solo decide `copasDetectadas`; el GeoJSON guarda todo lo que supera `CONFIANZA_MIN` del modelo (DD-05). `areaMinimaM2` sí descarta.
- Resultado: `datos/proyectos/<id>/ejecuciones/<id_ejecucion>.geojson` (EPSG:4326). Además, las copas quedan en la tabla `copa` (ver abajo).

### Entrenamiento con varias parcelas
- `herramientas/hacer_teselas_multi/`: arma `fold1`, `fold2`, `final` y `loso_<parcela>` en YOLO (2 clases), COCO (`2clases`/`1clase`) y detectree2. Teselas de 1024 px a 0,05 m/px, solape 25 %. Procedimiento en su README. `escenas.json` real no va a git.
- Cuadernos en `entrenamiento/cuadernos/` (sin salidas): YOLO v2 y detectree2 (Mask R-CNN R101-FPN, Detectron2). Comparten `emparejar_copas`: comparar frameworks por F1 y error de conteo; el mAP no es idéntico entre Ultralytics y COCOeval.
- El cuaderno de detectree2 exporta para la API `model_api.pth` (solo pesos), `config.yaml` y `clases.json`. Pesados: en Drive, no en git (`*.pth` está en `.gitignore`).
- Relleno: lo que no es imagen va en gris `RELLENO = 114` (`dominio/modelos.py`), igual en las teselas de entrenamiento y en la API.
### Copas y visor (RF-13; migración 0004)
- Tabla `copa`: una fila por copa de cada ejecución, en el CRS del ortomosaico con su SRID (DD-04). `numero` = id de la copa en el GeoJSON y en la máscara. `origen` y `eliminada` ya existen para las correcciones.
- El procesador las guarda al completar (`_guardar_copas`); si se cancela o falla, se borran. Las ejecuciones anteriores a la 0004 se importan una vez desde su GeoJSON al pedirlas.
- `GET /api/proyectos/{id}/copas` (`servicios/servicio_copas.py`): copas de la última ejecución completada sobre el ortomosaico actual, en **EPSG:5367** (contrato `Copa` del front), con `areaM2` medida en el CRS de origen, `diametroM` = 2·√(A/π) y el polígono más grande si la geometría es múltiple. Todas las que superan la confianza del modelo: el filtro lo hace el visor.
- `GET /api/proyectos/{id}/ortomosaico/fondo`: el ortomosaico reproyectado a EPSG:5367, lado máximo 4096 px, recortado a `extension`, WebP con transparencia (`adaptadores/generador_fondo.py`). Se genera la primera vez que se pide (unos 6 s con `parcela_32.tif`; usa las overviews del TIFF) y queda como `fondo_<id_orto>.webp` junto al ortomosaico. El front lo usa vía `urlFondo` porque `ImageStatic` no dibuja un GeoTIFF.
- **Correcciones (RF-19 a RF-22, DD-07; migración 0005, `servicios/servicio_correcciones.py`):** descartar/restaurar = `PATCH …/copas/{id}` (`eliminada`). Agregar (`POST …/copas`), editar el contorno (`PUT …/copas/{id}/geometria`), dividir con una línea (`POST …/copas/{id}/division`) y unir (`POST …/copas/union`) son **operaciones**: no modifican la copa, la reemplazan; la vieja queda con `reemplazada_por` (se conserva lo que dio el modelo, para medir su error) y las nuevas con `operacion_id`. `POST …/copas/operaciones/{op}/deshacer` las revierte (409 si después se corrigieron esas copas). El corte (`shapely.ops.split`) y la unión (`unary_union`; si no se tocan, envolvente convexa) se hacen aquí. Geometría de entrada en EPSG:5367, guardada en el CRS del ortomosaico. Solo se corrigen copas de la última detección completada; una detección nueva deja atrás las correcciones (el front avisa en Procesamiento).
- `GET /api/proyectos/{id}/area-interes` (RF-18, `servicios/servicio_area_interes.py`): la huella con imagen del ortomosaico (sin bordes transparentes ni nodata), denominador de la densidad del visor. `adaptadores/huella_valida.py` vectoriza la máscara de validez reducida a 2048 px (usa las overviews; < 1 s). `areaHa` se mide en el CRS de origen; la geometría va en EPSG:5367. Se guarda como `area_interes_<id_orto>.geojson` junto al ortomosaico. En `parcela_32` da 10,59 ha frente a 16,0 ha del rectángulo. Pendiente: que el usuario dibuje o suba su propia área.

### Catálogo de modelos (YOLO y detectree2; migración 0003)
- Tabla `modelo` y `ejecucion.modelo_id`. Se elige el modelo al lanzar cada detección (`modeloId`; sin él, el predeterminado) y la ejecución guarda cuál se usó. Retirar = borrado lógico (el historial conserva el nombre); 409 si una ejecución activa lo usa.
- Subida: `POST /api/modelos` (front: pantalla **Modelos**) con el `best.pt` o el `<exp>_run.zip` de Colab tal cual. `adaptadores/paquete_modelo.py` reconoce el motor (YOLO: `weights/best.pt`; detectree2: `model_api.pth` + `config.yaml` + `clases.json`) y copia solo eso a `datos/modelos/<id>/`. La ruta se guarda **relativa a `DIR_DATOS`** (la misma base sirve a la API de Windows y a la de Docker).
- `adaptadores/catalogo_segmentadores.py`: un segmentador por modelo, cargado **una sola vez** (al arrancar o al primer uso) y recordando el motivo si falla. Al subir se carga para validar (422 si no carga).
- `SegmentadorDetectron2` (`adaptadores/segmentador_detectron2.py`): importa detectron2 al construirse; máscara → polígono con `cv2.findContours` (`segmentacion_comun.mascara_a_poligono`); filtra por `CLASES` o, si no coincide, por `idx_arbol` de `clases.json`.
- **detectron2 no se instala en Windows**: ahí los modelos de detectree2 quedan "no disponibles" (se registran igual) y lanzar con ellos da 409. Para usarlos: `docker compose --profile detectree2 up -d --build` (API en 127.0.0.1:8001, `Dockerfile.detectree2`, `requirements-detectree2.txt`). Cada procesador solo toma de la cola las ejecuciones de modelos que puede cargar.
- Sin modelos registrados, `RUTA_MODELO` (`modelos/best.pt`) se registra solo como predeterminado. `/trabajos` y `procesar.py` usan el predeterminado; `procesar.py --modelo` acepta `.pt`, zip o carpeta.
- Probado de punta a punta en Docker (10-dic): `fold1_1clase_detectree2_e50_s0` en `parcela_32` dio 163 copas con confianza ≥ 0,5 (210 guardadas) en 17 min en CPU, unos 10 s por mosaico (YOLO26n: ~1,5 min). Para usarlo desde el front, este debe apuntar a la API de Docker (`VITE_PROXY_API=http://127.0.0.1:8001`): la de Windows marca esos modelos «no disponibles» y no deja lanzarlos.
- Zips de la versión anterior del cuaderno (solo `model_best.pth`): `paquete_modelo.convertir_checkpoint` arma `model_api.pth`, `config.yaml` (solo lo que cambia el cuaderno) y `clases.json` con `yaml_base`; el segmentador combina primero esa arquitectura del model zoo.
- Rutas en la base: ortomosaicos y modelos se guardan **relativos a `DIR_DATOS`** (`ArchivosProyecto.para_guardar` / `resolver`). Las rutas absolutas viejas de Windows se resuelven tomando lo que sigue a `proyectos/`. Sin esto la API de Docker no encuentra los ortomosaicos subidos desde Windows.
- `backend/.dockerignore` deja fuera `datos/`, `modelos/` y `.venv/` (varios GB): se montan como volúmenes.

## Próximos pasos (en orden)
1. Obtener `best.pt` y probar la API de punta a punta con `parcela_32.tif`.
2. Confirmar que `parcela_32.tif` es GeoTIFF; si está en EPSG:4326, reproyectar a CRTM05 (EPSG:5367) para medir áreas.
3. Mejorar el modelo: anotar **300–500 copas o más** de varias zonas; teselas de 640–1024 px con traslape del 15–20%; aumentos para imagen aérea (`flipud=0.5`, `degrees=90`); `epochs=150`, `patience=50`; probar `yolov8s-seg.pt`.
4. Separar entrenamiento y validación **por zonas geográficas**, no al azar, para no inflar las métricas.
5. Área de interés propia (dibujada o subida; hoy es la huella del ortomosaico); GeoPackage y PDF en el servidor. Fondo del visor con COG por rangos (Fase 3 del front).
6. `/trabajos` (sin proyecto) queda solo para la consola y pruebas rápidas; retirarlo cuando el front use solo `/api`.

## Reglas para trabajar en este proyecto
- `TESELA` e `IMGSZ` en la API deben coincidir con los usados al entrenar.
- No cargar el ortomosaico completo en memoria: siempre por ventanas.
- No reportar una mejora del modelo si no supera la variación entre semillas de la línea base.
- `test_v2` se usa una sola vez, al final.
- El modelo se carga una vez al iniciar la API, nunca por solicitud.
- Ultralytics tiene licencia AGPL-3.0: tenerlo en cuenta si el servicio se publica.
- Stack preferido: Python, FastAPI, Rasterio, Shapely, Ultralytics, PostgreSQL/PostGIS, Docker.