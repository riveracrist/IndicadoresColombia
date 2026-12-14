# Indicadores económicos de Colombia

Aplicación Python para recopilar TRM, precios promedio ponderados de acciones e IPC desde publicaciones oficiales, guardar históricos CSV en Google Drive y generar un informe semanal HTML.

## Fuentes implementadas

- **TRM:** API REST SDMX oficial del Banco de la República, flujo `DF_TRM`, serie diaria COP/USD en CSV. La observación de prueba del 2026-12-11 (3.530,93 COP/USD) se cotejó con la SFC y la extracción real local del 2026-12-14 guardó 3.507,07 COP/USD. El extractor valida fecha y dimensiones de serie antes de guardar.
- **Acciones:** páginas y series Excel publicadas por la SFC para Ecopetrol, Grupo Nutresa y Grupo ISA. Se usa el precio promedio ponderado diario y se conserva la última fecha reportada de cada semana.
- **IPC:** boletín técnico PDF enlazado desde la página de información técnica del DANE. Se extraen las variaciones mensual y anual del total nacional; el proceso falla de forma cerrada si no puede verificar periodo, publicación y ambas cifras.

Las URLs de origen se guardan con cada registro. No se consultan plataformas comerciales ni agregadores.

## Requisitos

- Python 3.14 (el entorno local validado usa esa versión), o Docker. Docker y todos los workflows de GitHub Actions usan Python 3.14.
- Para almacenamiento remoto: credenciales OAuth de escritorio de Google Cloud y acceso institucional a una carpeta de Drive.
- El desarrollo local puede ejecutarse sin Drive y guardar datos en `data/`. Las tareas de GitHub Actions requieren Drive.

## Instalación local

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
python -m pip install -e '.[dev]'
```

La aplicación lee directamente el entorno del proceso. Exporta las variables requeridas en la terminal o configura las variables en tu entorno. `.env.example` es una plantilla de referencia; no guardes credenciales en un archivo versionado.

## Comandos

```bash
indicadores-co run trm
indicadores-co run actions
indicadores-co run ipc
indicadores-co run all
indicadores-co backfill ipc
indicadores-co report
indicadores-co auth
```

`indicadores-co backfill ipc` carga la serie mensual del anexo histórico DANE guardado en `data/anex-IPC-Variacion-nov2026.xlsx` y recupera las variaciones anuales desde los boletines oficiales de enero de 2025 hasta el último mes del anexo. Es una carga idempotente; el comando mensual `run ipc` sigue procesando únicamente el boletín más reciente.

Para retomar el desarrollo desde el estado actual, empieza por [`CONTINUIDAD_SESION.md`](CONTINUIDAD_SESION.md). La ejecución local no necesita Drive. Para evitar que credenciales OAuth existentes redirijan las escrituras, el documento incluye los comandos de modo local.

También se puede ejecutar sin instalar el entrypoint:

```bash
PYTHONPATH=src python -m colombia_indicators.cli run all
```

`run all` recolecta TRM, acciones e IPC y luego genera el informe. Los errores de una fuente terminan la tarea con código distinto de cero; no se reemplazan datos válidos por valores ausentes.

## Google Drive

Drive se autoriza mediante OAuth en nombre del usuario institucional. En Google Cloud habilita Drive API, configura la pantalla de consentimiento según las políticas de tu organización y crea credenciales OAuth de tipo **Aplicación de escritorio**. Guarda el JSON fuera del repositorio. Configura `GOOGLE_OAUTH_CLIENT_FILE` con esa ruta y `GOOGLE_DRIVE_FOLDER_ID` con el ID de una carpeta a la que tu usuario ya tenga acceso.

Ejecuta `indicadores-co auth`: se abrirá el navegador para autorizar tu cuenta y se comprobará que puede crear archivos en la carpeta. El token se guarda por defecto en `~/.config/indicadores-co/token.json` con permisos privados; puedes cambiar la ruta con `GOOGLE_OAUTH_TOKEN_FILE`. El permiso solicitado es `https://www.googleapis.com/auth/drive` porque el programa necesita localizar, leer y actualizar sus CSV e informes dentro de la carpeta. Trata el token como una credencial secreta. La aplicación mantiene allí `trm_diaria.csv`, `acciones_semanales.csv`, `inflacion_mensual.csv` e informes HTML.

Para ejecuciones sin navegador, como GitHub Actions, guarda el JSON del token autorizado en el secreto `GOOGLE_OAUTH_TOKEN_JSON` y el ID de carpeta en la variable/secreto `GOOGLE_DRIVE_FOLDER_ID`; las tareas requieren `REQUIRE_GOOGLE_DRIVE=true`. No imprimas ni publiques el token. Si la política institucional bloquea la autorización de aplicaciones OAuth o el permiso de Drive, solicita al administrador que autorice el cliente OAuth.

## Docker

```bash
docker build -t indicadores-co .
docker run --rm \
  -e GOOGLE_OAUTH_TOKEN_JSON \
  -e GOOGLE_DRIVE_FOLDER_ID \
  -e REQUIRE_GOOGLE_DRIVE=true \
  indicadores-co run all
```

## Desarrollo y pruebas

```bash
python -m pytest
```

Las pruebas unitarias usan respuestas guardadas/simuladas y no dependen de internet o de Drive. La comprobación de servicios reales debe ejecutarse manualmente en un entorno autorizado y con secretos configurados.

## Documentación del proyecto

- [Propuesta inicial](PROPUESTA_INICIAL.html)
- [Plan de trabajo](PLAN_TRABAJO.html)
- [Bitácora](BITACORA.html)
- [Continuidad para retomar en otra sesión](CONTINUIDAD_SESION.md)

La bitácora registra decisiones, tareas realizadas, bloqueos y el estado vigente del desarrollo.
