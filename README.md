# ⚡ Kit DataOps para Power BI en Python (Arquitectura en 7 Capas)

Este repositorio reúne la arquitectura completa de automatización, refresco en la nube, auditoría de calidad de datos (Data Quality) y observabilidad en Microsoft Teams para **Power BI Service**, construida 100% en Python y compatible con licencias estándar **Power BI Pro**.

Olvídate de abrir archivos `.pbix` a mano, de los archivos corruptos copiados a medias desde carpetas compartidas, de la incertidumbre de *"¿ya se actualizó el reporte?"* o de enterarte en plena junta de que faltan datos.

---

## 🏗️ Arquitectura del Pipeline en 7 Capas

```text
[1] Ingesta de Red UNC (gestor_descargas.py)
       └─► Copia atómica con archivos .part, detección de bloqueos y Smart Skip
[2] Guardián del Insumo (actualiza_powerbi.py)
       └─► Validación de frescura (<10 min) y fecha del día con espera inteligente
[3] Autenticación Silenciosa 2FA (MSAL + token_cache.bin)
       └─► Apruebas Microsoft Authenticator 1 sola vez; luego corre desatendido
[4] Refresco en Nube + Polling Activo (actualiza_powerbi.py)
       └─► POST /refreshes + GET /refreshes?$top=1 cada 20s hasta Completed/Failed
[5] Consulta DAX en la Nube (valida_data.py)
       └─► POST /executeQueries (VertiPaq) directo a DataFrame de Pandas
[6] Reconciliación Cruzada de Data Quality (valida_data.py)
       └─► Esquema, llaves zfill, filas, conjuntos set(), sumatorias < $0.01 y fecha máx.
[7] Observabilidad Activa (notificaciones_teams.py)
       └─► Adaptive Cards v1.4 en Microsoft Teams (Verde / Ámbar / Rojo) + fallback
```

Todo el flujo puede ejecutarse módulo por módulo o encadenado de extremo a extremo mediante **`orquestador_pipeline.py`**.

---

## 📂 Estructura de Archivos del Kit

| Archivo | Función Principal | Guía Detallada |
| :--- | :--- | :--- |
| `gestor_descargas.py` | Descarga segura y atómica de insumos desde carpetas de red (UNC) o locales. | [Ver guía 01](docs/01_gestor_descargas.md) |
| `actualiza_powerbi.py` | Valida frescura del insumo, autentica con MSAL 2FA, dispara el refresco en Power BI y hace polling hasta terminar. | [Ver guía 02](docs/02_actualiza_powerbi.md) |
| `valida_data.py` | Ejecuta DAX (`executeQueries`) contra Power BI Service y audita integridad vs. tu CSV local. | [Ver guía 03](docs/03_valida_data.md) |
| `notificaciones_teams.py` | Envía tarjetas enriquecidas (`AdaptiveCard` v1.4 y fallback `MessageCard`) a Microsoft Teams. | [Ver guía 04](docs/04_notificaciones_teams.md) |
| `orquestador_pipeline.py` | Orquesta los 3 pasos en secuencia, registra log local y notifica por Toast + Teams. | — |
| `requirements.txt` | Dependencias de Python requeridas (`msal`, `requests`, `pandas`). | — |
| `.env.example` | Plantilla de variables de entorno para configurar sin tocar el código. | — |
| `.gitignore` | Evita subir tokens (`token_cache.bin`), `.env`, logs o archivos `.part`. | — |

---

## 🛠️ 1. Requisitos Previos e Instalación

1. **Python 3.10 o superior.**
2. **Licencia de Power BI Pro (se puede utilizar la version que ya viene incluida en tu suscripcion gratuita)** (o PPU / capacidad Fabric) con permisos para actualizar y consultar el dataset.
   > **Nota sobre cuota:** Power BI Pro permite hasta **8 refrescos programados/API diarios** por dataset (en capacidad Premium/Fabric hasta 48).
3. **Instalar dependencias:**

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

---

## ⚙️ 2. Configuración Paso a Paso

Puedes configurar el kit mediante **variables de entorno** (ver `.env.example`) o editando directamente las constantes en la parte superior de cada script.

### Paso A: Obtener `workspace_id` y `dataset_id` desde Power BI

1. Inicia sesión en [app.powerbi.com](https://app.powerbi.com) y abre la configuración o vista de tu **Modelo semántico (Dataset)**.
2. Observa la URL en tu navegador:
   - **Si está en un Workspace compartido:**
     `https://app.powerbi.com/groups/<WORKSPACE_ID>/datasets/<DATASET_ID>/details`
     - `PBI_WORKSPACE_ID` = el GUID después de `/groups/`
     - `PBI_DATASET_ID` = el GUID después de `/datasets/`
   - **Si está en "Mi área de trabajo" (*My Workspace*):**
     `https://app.powerbi.com/groups/me/datasets/<DATASET_ID>/details`
     - Deja `PBI_WORKSPACE_ID` vacío (`None`).
     - `PBI_DATASET_ID` = el GUID después de `/datasets/`.

### Paso B: Configurar tu correo y archivo insumo

- `PBI_CORREO_USUARIO`: Tu correo corporativo de Microsoft 365 (`tu.correo@tuempresa.com`).
- `PBI_ARCHIVO_INSUMO`: Ruta al archivo CSV local que alimenta o valida tu tablero (por ejemplo, `C:\DataOps_PowerBI\Data\insumo_diario.csv`).
- `PBI_TABLA`: Nombre exacto de la tabla en tu modelo semántico de Power BI (para `valida_data.py`).

### Paso C: Crear el Webhook en Microsoft Teams (Workflows)

1. En Microsoft Teams, ve al canal donde deseas recibir alertas.
2. Haz clic en `...` > **Workflows** (Flujos de trabajo).
3. Elige la plantilla **"Publicar en un canal cuando se recibe una solicitud de webhook"**.
4. Copia la URL generada y asígnala a `TEAMS_WEBHOOK_URL` (en variable de entorno o en `notificaciones_teams.py`).
5. Prueba que funciona ejecutando:
6. 
   ```bash
   python notificaciones_teams.py
   ```

### Paso D: Primer Inicio de Sesión 2FA (`token_cache.bin`)

Los scripts utilizan el **Client ID público oficial de Microsoft Power BI** (`ea0616ba-638b-4df5-95b9-636659ae5121`) y `msal.SerializableTokenCache()`, por lo que **no necesitas registrar aplicaciones en Azure AD ni pedir permisos de administrador**.

1. Ejecuta por primera vez de forma manual:

   ```bash
   python actualiza_powerbi.py
   ```

2. Se abrirá tu navegador para iniciar sesión y aprobar el **2FA** (Microsoft Authenticator).
3. Al completar, se creará automáticamente `token_cache.bin` en la carpeta del proyecto.
4. A partir de la segunda ejecución, el token se renovará en silencio sin abrir ventanas.

> [!CAUTION]
> **`token_cache.bin` contiene tus tokens de sesión.** Nunca lo compartas ni lo subas a Git (ya viene bloqueado en `.gitignore`).

---

## ▶️ 3. Ejecución

### Ejecutar cada módulo de forma independiente

```bash
# 1. Probar notificaciones en Teams
python notificaciones_teams.py

# 2. Probar descarga de insumos desde red (edita tus rutas en el __main__ o impórtalo)
python gestor_descargas.py

# 3. Validar insumo, disparar actualización en Power BI y monitorear hasta terminar
python actualiza_powerbi.py

# 4. Auditar datos en la nube (DAX) contra archivo local
python valida_data.py
```

### Ejecutar el pipeline completo orquestado
```bash
python orquestador_pipeline.py
```
Si alguno de los 3 pasos retorna un código distinto de `0`, el orquestador **detiene la secuencia de inmediato**, registra el evento en `pipeline_ejecucion.log`, lanza una notificación Toast en Windows y envía una alerta roja a Microsoft Teams.

---

## 🕒 4. Automatización Desatendida (Windows Task Scheduler)

Para ejecutar el pipeline en segundo plano en un servidor o PC sin que se quede colgado esperando el navegador si la sesión expira:

1. Define la variable de entorno `PBI_UNATTENDED=true` (en la tarea programada o en un `.bat` lanzador).
2. Ejemplo de script `.bat` lanzador:
   ```bat
   @echo off
   cd /d C:\DataOps_PowerBI
   set PBI_UNATTENDED=true
   set PBI_CORREO_USUARIO=tu.correo@tuempresa.com
   set PBI_DATASET_ID=TU_DATASET_ID_AQUI
   set TEAMS_WEBHOOK_URL=https://tu-webhook-url
   call .venv\Scripts\activate.bat
   python orquestador_pipeline.py
   ```
3. Programa el `.bat` en el **Programador de tareas de Windows** (Task Scheduler) en el horario posterior a la generación de tus insumos.
   - Si el token de `token_cache.bin` llega a expirar tras semanas sin uso, `MODO_DESATENDIDO` fallará rápido con código `1` y enviará una alerta a Teams avisando que se requiere renovar sesión manualmente.

---

## 🤝 Personalización para tus Propios Modelos

- En **`gestor_descargas.py`**: Importa `descargar_archivo`, `descargar_archivos`, `descargar_carpeta` o `descargar_parecidos` en tu script de ingesta.
- En **`valida_data.py`**: Edita `COLUMNAS_REQUERIDAS` y el diccionario `consultas` con la sentencia `EVALUATE SELECTCOLUMNS(...)` de tu tabla real en Power BI, cuidando de no traer tablas enteras innecesariamente para respetar el límite de 15 MB de la API REST.
