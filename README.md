# App-Segmentacion-Conteo

Segmentación por instancia y conteo de copas de árboles en ortomosaicos de VANT
(bosque tropical seco, Región Chorotega). TFG G51 — Licenciatura en Informática, UNA.

## Estructura

```
App_Segmentacion_Conteo/
├── backend/                  API FastAPI + YOLO / detectree2 (Python)
│   ├── app/                  servicio: subir GeoTIFF → teselar → predecir → GeoJSON
│   ├── herramientas/
│   │   ├── hacer_teselas_multi/  offline: varias parcelas → datasets YOLO, COCO y detectree2
│   │   └── hacer_teselas/        versión anterior, de una sola parcela
│   ├── modelos/best.pt       modelo inicial (los demás se suben desde la pantalla Modelos)
│   └── tests/
├── entrenamiento/
│   └── cuadernos/            Colab: YOLO (v2) y detectree2 / Mask R-CNN, mismas métricas
└── frontend/                 interfaz web (Vite + React + OpenLayers)
```

Para **detectar** copas no hace falta teselar por aparte: la API corta el ortomosaico sola.
Las herramientas de `hacer_teselas*` solo arman los datasets para **entrenar**
(ver `backend/herramientas/hacer_teselas_multi/README.md`).

Cada carpeta tiene su propio `README.md` con instrucciones de instalación y uso.

## Arranque rápido

Base de datos (PostgreSQL 17 + PostGIS en Docker, puerto **5434**; desde la raíz):

```powershell
docker compose up -d db
```

Backend (PowerShell, desde `backend/`):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload   # lee backend/.env sola
```

- Documentación interactiva de la API: http://127.0.0.1:8000/docs
- `GET /salud` muestra `"persistencia": "postgis"`. Si dice `"memoria"`, falta `DATABASE_URL`
  y los proyectos se pierden al reiniciar.
- Pruebas: `.\.venv\Scripts\python.exe -m pytest -q`. Las de PostGIS usan
  `DATABASE_URL_PRUEBAS` del `.env` y se saltan si la base no responde (Docker apagado).
- En la URL de la base use `127.0.0.1`, no `localhost` (en Windows puede colgarse por IPv6).

### Endpoints disponibles (`/api`)

| Método | Ruta | Requerimiento |
|---|---|---|
| GET / POST | `/api/proyectos` | RF-01 |
| GET / DELETE | `/api/proyectos/{id}` | RF-01 |
| POST | `/api/proyectos/{id}/ortomosaico` (multipart, campo `archivo`) | RF-02 a RF-04 |
| GET | `/api/proyectos/{id}/ortomosaico` | RF-02 |
| GET | `/api/proyectos/{id}/ortomosaico/archivo` (admite `Range`) | DD-03 |
| GET / POST | `/api/proyectos/{id}/trabajos` (lanzar detección: responde 202 y queda en cola) | RF-06 a RF-11 |
| GET | `/api/proyectos/{id}/trabajos/{idTrabajo}` (avance, mosaico actual, bitácora) | RF-10 |
| POST | `/api/proyectos/{id}/trabajos/{idTrabajo}/cancelacion` | RF-12 |
| GET | `/api/proyectos/{id}/trabajos/{idTrabajo}/resultado` (GeoJSON) | RF-13 |
| GET | `/api/proyectos/{id}/trabajos/{idTrabajo}/vista` (PNG) y `/mascara` (GeoTIFF con el id de cada copa) | — |
| GET / POST | `/api/modelos` (subir el `best.pt` o el `<exp>_run.zip` de Colab) | — |
| GET / PATCH / DELETE | `/api/modelos/{id}` (renombrar, predeterminado, retirar) | — |
| GET | `/api/proyectos/{id}/copas` (copas de la última detección, en EPSG:5367) | RF-13 |
| GET | `/api/proyectos/{id}/ortomosaico/fondo` (imagen del visor: WebP en EPSG:5367) | — |

Los errores responden `{"mensaje": "...", "detalle": ...}` en español (RNF-11).

**Modelos (YOLO y detectree2).** Se suben desde la pantalla **Modelos** del front (o
`POST /api/modelos`) tal como salen de Colab: el `best.pt` suelto o el `<exp>_run.zip` que
el cuaderno deja en Drive (`resultados/`). La API reconoce el motor (YOLO: `weights/best.pt`;
detectree2: `model_api.pth` + `config.yaml` + `clases.json`), lo carga para validarlo y lo deja
listo sin reiniciar. Al lanzar cada detección se elige el modelo (`modeloId`; sin él, el
predeterminado) y el trabajo guarda cuál se usó. Si no hay modelos, `modelos/best.pt` se
registra solo como predeterminado.

**detectree2 necesita Linux** (detectron2 no se instala en Windows). En Windows esos modelos
se registran pero quedan "no disponibles". Para usarlos, la API con detectron2 corre en Docker
(puerto **8001**, misma base y mismos `datos/`):

```powershell
docker compose --profile detectree2 up -d --build
```

y el front apunta a ella con `VITE_PROXY_API=http://127.0.0.1:8001`. Ahí funcionan los dos
motores. Si las dos APIs corren a la vez, cada procesador solo toma las detecciones de los
modelos que puede cargar.

**Procesamiento.** Por defecto la API corre el procesador en un hilo. Para tenerlo aparte
(DD-01: si se cae o se reinicia, la API sigue respondiendo), en dos terminales:

```powershell
$env:PROCESADOR_INTEGRADO = "0"; .\.venv\Scripts\python.exe -m uvicorn app.main:app
```

```powershell
.\.venv\Scripts\python.exe -m app.procesador
```

La cola es la tabla `ejecucion` de PostgreSQL (DD-02). `/trabajos` (sin proyecto) se mantiene
solo para la consola y pruebas rápidas.

Frontend (desde `frontend/`):

```powershell
npm install
npm run dev
```

Con `VITE_USE_MOCKS=true` en `frontend/.env` la interfaz usa la API simulada (MSW).
Con `VITE_USE_MOCKS=false`, Vite reenvía `/api` al backend en `http://127.0.0.1:8000`
(se cambia con `VITE_PROXY_API`). Con el backend real funcionan proyectos, ortomosaico,
modelos, detección, visor de copas y exportación (GeoJSON y CSV). Las correcciones
(dibujar, dividir, unir, eliminar copas) todavía solo existen en MSW, y la densidad del
visor sale en 0 porque falta el área de interés (`/area-interes`).
