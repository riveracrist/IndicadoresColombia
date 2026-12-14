# Indicadores económicos de Colombia

[![CI](https://github.com/riveracrist/IndicadoresColombia/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/riveracrist/IndicadoresColombia/actions/workflows/ci.yml)
[![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Docker](https://img.shields.io/badge/Docker-supported-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)

> Aplicación para recopilar indicadores económicos oficiales de Colombia, mantener sus históricos y generar un informe semanal en HTML.

El proyecto obtiene la tasa de cambio representativa del mercado (TRM), precios de acciones e índice de precios al consumidor (IPC) desde fuentes oficiales. Valida y conserva la procedencia de los datos, los guarda en archivos CSV —localmente o en Google Drive— y genera reportes reproducibles.

## Contenido

- [Indicadores y fuentes](#indicadores-y-fuentes)
- [Funciones principales](#funciones-principales)
- [Aplicaciones](#aplicaciones)
- [Requisitos](#requisitos)
- [Instalación](#instalación)
- [Uso](#uso)
- [Almacenamiento](#almacenamiento)
- [Google Drive](#google-drive)
- [Docker](#docker)
- [Automatización](#automatización)
- [Pruebas](#pruebas)

## Indicadores y fuentes

| Indicador | Fuente | Datos recopilados |
|---|---|---|
| TRM | API SDMX del Banco de la República, flujo `DF_TRM` | Serie diaria COP/USD y fecha de vigencia publicada |
| Acciones | Publicaciones y archivos de la Superintendencia Financiera de Colombia (SFC) | Precio promedio ponderado de Ecopetrol, Grupo Nutresa y Grupo ISA; se conserva la última fecha negociada de cada semana |
| IPC | Boletines técnicos del Departamento Administrativo Nacional de Estadística (DANE) | Variaciones mensual y anual del total nacional |

Cada observación conserva información de la fuente oficial. El programa valida los campos y periodos antes de guardar; si no puede verificar los datos, la tarea termina con error.

## Funciones principales

- Recolección independiente por indicador o ejecución conjunta.
- Históricos CSV con claves para actualizar registros sin duplicarlos.
- Almacenamiento local o en una carpeta de Google Drive.
- Informe semanal HTML con datos recientes, periodos de referencia, comparaciones y enlaces a las fuentes.
- Carga histórica inicial del IPC mediante `backfill`.
- Interfaz de línea de comandos, imagen Docker y workflows de GitHub Actions.

## Aplicaciones

Los datos pueden servir como insumo para:

- Informes financieros y económicos de empresas o equipos de análisis.
- Seguimiento de presupuestos y costos de proyectos expuestos a variaciones de tasa de cambio o inflación.
- Monitoreo de precios de acciones para análisis internos y académicos.
- Flujos de datos que alimenten hojas de cálculo, tableros o reportes propios.
- Ejercicios de investigación, docencia y análisis histórico de la economía colombiana.

El proyecto recopila y organiza datos publicados por fuentes oficiales; no produce proyecciones ni recomendaciones de inversión.

## Requisitos

- Python 3.12 o superior. Docker y GitHub Actions usan Python 3.14.
- Acceso a internet para consultar las fuentes oficiales.
- Opcional: una cuenta de Google con acceso a una carpeta de Drive para almacenamiento remoto.

## Instalación

Desde la raíz del repositorio, crea un entorno virtual e instala la aplicación:

```bash
python -m venv .venv
```

Actívalo según tu sistema:

```bash
# Linux o macOS
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1
```

Instala el paquete y sus dependencias de desarrollo:

```bash
python -m pip install -e ".[dev]"
```

## Uso

El comando instalado es `indicadores-co`:

```bash
# Recolectar un indicador
indicadores-co run trm
indicadores-co run actions
indicadores-co run ipc

# Recolectar los tres indicadores y generar el informe
indicadores-co run all

# Generar o actualizar el informe a partir de los históricos existentes
indicadores-co report

# Cargar el histórico inicial del IPC
indicadores-co backfill ipc

# Autorizar Google Drive y comprobar el acceso a la carpeta
indicadores-co auth
```

`run ipc` procesa la publicación más reciente del DANE. `backfill ipc` carga el histórico inicial y necesita el archivo oficial `anex-IPC-Variacion-nov2026.xlsx` dentro de `data/`.

Si una fuente falla durante `run all`, la ejecución termina con error; el informe no se presenta como actualizado si la recolección no terminó correctamente.

## Almacenamiento

Sin configuración de Drive, los archivos se guardan localmente:

- `data/trm_diaria.csv`
- `data/acciones_semanales.csv`
- `data/inflacion_mensual.csv`
- Informes HTML en `reports/`

Las ejecuciones normales actualizan los históricos existentes y evitan duplicados. La tarea de acciones vuelve a procesar las series publicadas por la SFC y reemplaza la serie correspondiente para reflejar correcciones o semanas retiradas. El backfill de IPC es idempotente y se puede repetir.

Al configurar Drive, la aplicación busca y actualiza esos archivos en la carpeta indicada; los crea si todavía no existen. No crea una carpeta nueva por cada ejecución.

## Google Drive

Para usar almacenamiento remoto:

1. En Google Cloud, habilita Google Drive API y crea credenciales OAuth de tipo **Aplicación de escritorio**.
2. Guarda el archivo de credenciales fuera del repositorio.
3. Configura `GOOGLE_OAUTH_CLIENT_FILE` con la ruta de ese archivo y `GOOGLE_DRIVE_FOLDER_ID` con el ID de una carpeta a la que tu cuenta de Google tenga acceso.
4. Ejecuta `indicadores-co auth` y autoriza la cuenta de Google en el navegador.

El token se guarda por defecto en `~/.config/indicadores-co/token.json`; `GOOGLE_OAUTH_TOKEN_FILE` permite elegir otra ruta. Trata el token y el archivo de credenciales como secretos. No los agregues al repositorio.

### GitHub Actions

Para los workflows con acceso a Drive, configura estos **repository secrets** en GitHub:

- `GOOGLE_OAUTH_TOKEN_JSON`: contenido JSON del token OAuth autorizado.
- `GOOGLE_DRIVE_FOLDER_ID`: ID de la carpeta de Drive.

Los workflows configuran `REQUIRE_GOOGLE_DRIVE=true` para fallar si Drive no está disponible. Nunca imprimas los secretos en logs ni los incluyas en el código.

## Docker

Construye la imagen:

```bash
docker build -t indicadores-co .
```

Para probar una tarea en modo local y conservar los datos en la carpeta `data/` del proyecto, en Linux o macOS:

```bash
mkdir -p data
docker run --rm \
  --user "$(id -u):$(id -g)" \
  --mount "type=bind,src=$PWD/data,dst=/app/data" \
  -e DATA_DIR=/app/data \
  indicadores-co run trm
```

Para usar Drive desde Docker, proporciona las variables `GOOGLE_OAUTH_TOKEN_JSON`, `GOOGLE_DRIVE_FOLDER_ID` y `REQUIRE_GOOGLE_DRIVE=true` mediante el entorno o un archivo de variables guardado fuera del repositorio. El comando predeterminado de la imagen es `run all`; puedes reemplazarlo pasando otro comando, como `run trm`.

## Automatización

El repositorio incluye estos workflows:

| Workflow | Ejecución programada | Ejecución manual |
|---|---|---|
| CI | En cada push y pull request | Sí |
| TRM diaria | Todos los días | Sí |
| Acciones semanales | Viernes | Sí |
| IPC mensual | Día 15 de cada mes | Sí |
| Informe semanal | Domingos | Sí |

Los horarios cron están definidos en UTC. Las tareas usan Python 3.14. CI instala las dependencias de desarrollo y ejecuta las pruebas; los workflows operativos requieren los secretos de Google Drive.

## Pruebas

Instala las dependencias de desarrollo y ejecuta:

```bash
python -m pytest
```

Las pruebas unitarias usan respuestas guardadas o simuladas, por lo que no requieren acceso a internet ni a Google Drive.
