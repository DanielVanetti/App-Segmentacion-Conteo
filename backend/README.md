# Segmentación de copas de árboles (YOLO y detectree2)

Recibe un ortomosaico de dron (GeoTIFF) y devuelve cada copa de árbol como polígono
georreferenciado en un archivo GeoJSON, con conteo y área en m².

Todos los comandos son para **PowerShell** y se corren desde la carpeta del proyecto.

---

## 1. Instalación (solo la primera vez)

```powershell
cd C:\Users\Ale\Desktop\api_copas_yolo
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

El modelo inicial va en `modelos\best.pt`. Otros modelos (YOLO o detectree2) se suben con la
API o desde el front (ver §7) y se elige uno en cada detección.

> Usamos directamente `.\.venv\Scripts\python.exe` para no tener que activar el entorno
> (en Windows, `Activate.ps1` a veces está bloqueado por la política de ejecución).

---

## 2. Procesar un ortomosaico

```powershell
cd C:\Users\Ale\Desktop\api_copas_yolo
.\.venv\Scripts\python.exe procesar.py C:\ruta\ortomosaico.tif
```

Salida esperada:

```
Cargando modelo best.pt ...
Procesando teselas: 100.0%  (6 s)
Copas encontradas: 11
Área total: 23.67 m²
CRS de origen: EPSG:5367
Resultado guardado en: C:\ruta\ortomosaico_copas.geojson
```

El resultado se guarda junto al `.tif` como `<nombre>_copas.geojson`. Al lado quedan
`<nombre>_copas_vista.png` (el ortomosaico reducido con las copas dibujadas) y
`<nombre>_copas_mascara.tif` (cada píxel tiene el `id` de su copa; se superpone en QGIS).
Para no generarlos: `--sin_imagenes`.

También acepta una foto PNG/JPG sin georreferencia. Hay que indicar su resolución en m/px
(`--gsd 0.05`); si se omite en un JPG de dron DJI, se estima de los metadatos (altura de vuelo
y focal). El resultado queda en píxeles, no en un mapa, y no se genera máscara.

Para elegir otro nombre o carpeta de salida:

```powershell
.\.venv\Scripts\python.exe procesar.py C:\ruta\ortomosaico.tif -o C:\resultados\copas.geojson
```

Para ver la ayuda:

```powershell
.\.venv\Scripts\python.exe procesar.py -h
```

Para detener un proceso a la mitad: **Ctrl + C**.

---

## 3. Antes de procesar: revisar que el `.tif` sea GeoTIFF

```powershell
.\.venv\Scripts\python.exe -c "import rasterio; d=rasterio.open(r'C:\ruta\ortomosaico.tif'); print('CRS:', d.crs); print('Tamaño:', d.width, 'x', d.height, '| bandas:', d.count, '| tipo:', d.dtypes[0]); print('Pixel:', d.res)"
```

- Si `CRS` sale `None`: el archivo **no está georreferenciado** y no se puede procesar.
- Si `CRS` sale `EPSG:4326` (grados): se cuentan las copas pero **no se calculan áreas**.
  Hay que reproyectarlo a CRTM05 (paso 4).
- Hace falta que tenga al menos 3 bandas (RGB).

---

## 4. Reproyectar a CRTM05 (solo si está en EPSG:4326)

```powershell
.\.venv\Scripts\rio.exe warp C:\ruta\ortomosaico.tif C:\ruta\ortomosaico_crtm05.tif --dst-crs EPSG:5367
```

Después se procesa el archivo nuevo (`ortomosaico_crtm05.tif`) con el paso 2.

---

## 5. Ver el resultado

Abran el `.geojson` en **QGIS** junto con el ortomosaico (basta con arrastrar los dos
archivos a QGIS). Cada polígono trae:

| Campo       | Qué es                                         |
|-------------|------------------------------------------------|
| `id`        | número de la copa                              |
| `clase`     | clase predicha (`tree`)                        |
| `confianza` | qué tan seguro está el modelo (0 a 1)          |
| `area_m2`   | área de la copa en m² (vacío si el CRS no es proyectado) |

---

## 6. Ajustes opcionales

Se escriben en la misma terminal **antes** del paso 2:

```powershell
$env:CONFIANZA_MIN = "0.15"   # confianza mínima para aceptar una copa (por defecto 0.25)
$env:AREA_MIN_PX   = "50"     # descarta polígonos más pequeños que esto, en píxeles (por defecto 20)
$env:RUTA_MODELO   = "C:\ruta\otro_modelo.pt"   # modelo inicial (si no hay ninguno registrado)
$env:MAX_MB_MODELO = "2000"   # tamaño máximo del zip o .pt que se sube como modelo
$env:DISPOSITIVO   = "cpu"    # detectree2: "cpu" o "cuda"
$env:SIMPLIFICAR_PX = "0.7"   # simplifica los bordes del polígono (0 = sin simplificar)
$env:MAX_MB        = "20000"  # tamaño máximo de subida en la API
$env:TRABAJADORES  = "1"      # trabajos que la API procesa a la vez
$env:GSD_OBJETIVO  = "0.05"   # m/px con que se entrenó el modelo (por defecto 0.05; 0 = no reescalar)
$env:CLASES        = "arbol"  # clases que se detectan y cuentan (por defecto arbol; 'grupo' se ignora)
$env:GENERAR_VISTA   = "1"    # vista previa PNG (0 = no generar)
$env:GENERAR_MASCARA = "1"    # máscara GeoTIFF con el id de cada copa (0 = no generar)
$env:VISTA_LADO_MAX  = "3000" # lado mayor de la vista previa, en px
```

No cambien `TESELA` ni `IMGSZ` (1024): tienen que ser iguales a los usados al entrenar.

**Resolución (`GSD_OBJETIVO`).** El modelo actual se entrenó con teselas de 1024 px a **5 cm/px**
(51 m por tesela). Si el ortomosaico es más fino (p. ej. 1,22 cm/px), la API lo reduce a 5 cm
antes de segmentar y devuelve los polígonos en las coordenadas originales. Si el ortomosaico
es más grueso que 5 cm no se amplía y se avisa. Si se reentrena a otra resolución, cambien
este valor (`$env:GSD_OBJETIVO = "0.03"`). Con `0` no se reescala (se usa la resolución original).

**Clases (`CLASES`).** El modelo tiene dos clases, `arbol` y `grupo`. Solo se detecta y cuenta `arbol`;
`grupo` se descarta en la predicción, así que no aparece en el GeoJSON ni suma al conteo ni al área.
Para ver ambas: `$env:CLASES = "arbol,grupo"`. Con un modelo de una sola clase llamada `tree`
(el modelo anterior) no se filtra nada y se muestra un aviso.

---

## 7. (Opcional) Correrlo como API

Si en algún momento se necesita como servicio web:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Y abrir <http://127.0.0.1:8000/docs> en el navegador. Para apagarlo: **Ctrl + C**.

| Endpoint | Qué hace |
|---|---|
| `POST /trabajos` | sube el `.tif` (o un PNG/JPG con el campo `gsd`) y devuelve un `id` |
| `GET /trabajos/{id}` | estado, progreso y resumen (conteo y área) |
| `GET /trabajos/{id}/resultado` | descarga el GeoJSON |
| `GET /trabajos/{id}/imagen` | vista previa PNG con las copas dibujadas |
| `GET /trabajos/{id}/mascara` | máscara GeoTIFF (404 si la imagen no tiene georreferencia) |
| `GET /salud` | confirma que la API está lista y lista los modelos |
| `GET /api/modelos` | modelos registrados (motor, clases, disponible y motivo) |
| `POST /api/modelos` | sube un modelo: `archivo` (`best.pt` o `<exp>_run.zip`), `nombre`, `descripcion?`, `motor?` |
| `PATCH /api/modelos/{id}` | renombrar o marcar como predeterminado |
| `DELETE /api/modelos/{id}` | retirar (409 si una detección en curso lo usa) |

**Modelos.** Se sube lo que deja Colab en Drive, sin descomprimir: el `best.pt` suelto o el
`<exp>_run.zip`. De un zip de YOLO se toma `weights/best.pt` (se ignora `last.pt`); de uno de
detectree2, `model_api.pth`, `config.yaml` y `clases.json`. El modelo se carga para validarlo
(422 si no carga) y queda en memoria: cada modelo se carga **una sola vez**. Se guarda en
`datos/modelos/<id>/` y en la tabla `modelo` (migración 0003). Retirar uno no borra el historial:
las ejecuciones hechas con él siguen diciendo su nombre.

Desde la consola: `procesar.py orto.tif --modelo C:\Descargasinal_run.zip` (acepta `.pt`,
zip o carpeta de detectree2).

**detectree2 (Detectron2) solo funciona en Linux.** En Windows los modelos de detectree2 se
registran pero quedan "no disponibles". Para usarlos: `docker compose --profile detectree2 up -d
--build` desde la raíz (API en el puerto 8001 con YOLO y detectree2; imagen
`Dockerfile.detectree2`, dependencia extra en `requirements-detectree2.txt`).

---

## 8. Pruebas automáticas

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt   # solo la primera vez
.\.venv\Scripts\python.exe -m pytest -q
```

Las pruebas usan un segmentador falso, así que no necesitan el modelo ni GPU.

---

## 9. Arquitectura

Capas con "puertos y adaptadores": el núcleo solo conoce interfaces, y las piezas
concretas (rasterio, YOLO, disco, hilos) se pueden cambiar sin tocarlo.

```
API (HTTP)  →  Servicios (núcleo)  →  Puertos (interfaces)  ←  Adaptadores
```

```
app/
├─ main.py              # crea la API; traduce errores a códigos HTTP
├─ config.py            # variables de entorno
├─ contenedor.py        # ÚNICO lugar donde se eligen las clases concretas
├─ api/                 # endpoints y esquemas (solo HTTP, sin lógica)
├─ dominio/             # modelos, errores e interfaces (puertos.py)
├─ servicios/           # núcleo: casos de uso, pipeline y teselado
└─ adaptadores/         # rasterio, YOLO, GeoJSON, memoria, disco, cola de hilos
   └─ lectores/         # un lector por formato + fábrica que elige por extensión
procesar.py             # consola: usa el mismo servicio que la API
tests/                  # pruebas
```

**Cómo se extiende (sin tocar el núcleo):**

| Quiero... | Hago... |
|---|---|
| Otro formato de entrada | crear un lector y registrarlo en `adaptadores/lectores/fabrica.py` |
| Otra salida (p. ej. KML) | crear un generador con `generar(lector, copas, info, ruta)` y agregarlo en `construir_generadores` |
| Detectar maleza | entrenar otro modelo y subirlo en `/api/modelos`; las clases salen del propio modelo |
| Guardar trabajos en PostgreSQL | crear `repositorio_postgres.py` con `guardar/obtener/actualizar` y cambiarlo en `contenedor.py` |
| Usar Celery/RQ | crear `ejecutor_celery.py` con `enviar/cerrar` y cambiarlo en `contenedor.py` |
| Otro motor (además de YOLO y detectree2) | crear un adaptador con `segmentar(imagen) -> list[Deteccion]`, agregarlo en `MotorModelo` y en `construir_fabricas` (`contenedor.py`), y reconocer su paquete en `paquete_modelo.py` |

---

## Problemas comunes

| Mensaje                                   | Solución                                                     |
|-------------------------------------------|--------------------------------------------------------------|
| `No existe el archivo`                    | Revisen la ruta; si tiene espacios, pónganla entre comillas: `"C:\mi carpeta\orto.tif"` |
| `no tiene CRS (no está georreferenciado)` | Exporten el ortomosaico como GeoTIFF desde el software de fotogrametría |
| `no se calcularon áreas`                  | El CRS está en grados: reproyecten a EPSG:5367 (paso 4)      |
| `No se encontró el modelo` / `No hay ningún modelo registrado` | Copien `best.pt` a la carpeta `modelos\` o suban uno en la pantalla Modelos |
| Modelo de detectree2 "no disponible"      | detectron2 no se instala en Windows: usen la API de Docker (`--profile detectree2`) |
| `No module named 'app'`                   | Corran los comandos desde la carpeta del proyecto (`cd C:\Users\Ale\Desktop\api_copas_yolo`) |
| `python` no se reconoce                   | Instalen Python y marquen "Add Python to PATH"               |
