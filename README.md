# EPA RIN D4 — prueba de automatización v0.9.7c

Este repositorio contiene solamente código de extracción y datos públicos de EPA. No contiene credenciales ni datos de Soy Market Intelligence o de GRAVETAL. La descarga se realiza directamente desde EPA. No se incluye un histórico precargado.

1. Crear un repositorio público separado en GitHub, por ejemplo `epa-rin-d4`, con rama `main`. No usar el repositorio de trabajo privado.
2. Subir `extractor.py`, `actualizar.py`, `requirements.txt`, `README.md` y crear `.github/workflows/epa.yml` con el contenido incluido. Conservar la estructura de carpetas.
3. En Actions, elegir «Actualizar RIN D4 EPA» > Run workflow. El workflow debe estar en la rama predeterminada. Si la política del repositorio impide escribir con GITHUB_TOKEN, no deshabilitar protecciones sin revisarlas.
4. Si finaliza bien, aparecerá `data/EPA_RIN_D4.json` y `data/metadata.json`. Compartir solo la URL pública del repositorio, no tokens. El consumidor futuro Apps Script comprobará hash, fechas y esquema antes de escribir.
5. El cron consulta cada jueves a las 15:23 UTC (11:23 en Bolivia). Se registra fecha de consulta, no fecha de publicación EPA. Los commits guardan revisiones. Si se eliminan claves previas, la ejecución se detiene para revisar en lugar de perder información. No se publica un fallback Excel ni se sustituye el último snapshot por uno incompleto.

La ejecución en GitHub aún no fue probada. Si EPA restringe las conexiones desde el runner, habrá que evaluar una alternativa en Windows. Los workflows programados públicos pueden quedar deshabilitados tras 60 días sin actividad; los commits de consulta documentan actividad mientras el flujo funciona. No se requiere compartir credenciales de Google ni dar acceso a la hoja de monitoreo. El repositorio es opcional y no se ha creado/publicado desde este chat.
