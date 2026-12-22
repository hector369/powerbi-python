# 🚀 Guía 02: Guardián de Insumo, MSAL 2FA y Refresco con Polling (`actualiza_powerbi.py`)

Este script automatiza la actualización de datasets (modelos semánticos) en **Power BI Service** vía REST API, asegurando tres garantías críticas antes de dar por bueno el proceso:

1. **No actualizar por reloj:** Verifica que el archivo insumo exista, sea del día en curso y tenga menos de `VENTANA_MAXIMA_MINUTOS` (10 min por defecto). Si aún no está listo, espera en bucle hasta el límite configurado.
2. **Autenticación 2FA sin fricción:** Usa `msal.SerializableTokenCache` (`token_cache.bin`) con el Client ID público oficial de Power BI. Apruebas el MFA en el navegador una vez y las siguientes ejecuciones renuevan el token en silencio (`acquire_token_silent`).
3. **Polling activo hasta el resultado real:** Dispara el refresco (`POST /refreshes` -> `202 Accepted`) y consulta `GET /refreshes?$top=1` cada 20 segundos hasta confirmar `Completed` o capturar el error exacto (`serviceExceptionJson`) si falla en la nube.

---

## ⚙️ Parámetros Configurables

Puedes configurarlos con variables de entorno (`.env.example`) o editando las constantes en `actualiza_powerbi.py`:

| Variable / Env | Descripción | Valor por defecto |
| :--- | :--- | :--- |
| `ARCHIVO_INSUMO` / `PBI_ARCHIVO_INSUMO` | Ruta del archivo local cuyo timestamp (`mtime`) valida la frescura | `C:\DataOps_PowerBI\Data\insumo_diario.csv` |
| `VENTANA_MAXIMA_MINUTOS` | Antigüedad máxima permitida del archivo respecto a la hora actual | `10` minutos |
| `INTERVALO_ESPERA_SEGUNDOS` | Pausa entre reintentos mientras se espera el archivo insumo | `30` segundos |
| `TIEMPO_MAXIMO_ESPERA_MINUTOS` | Tiempo límite esperando el insumo antes de cancelar y alertar | `15` minutos |
| `INTERVALO_MONITOREO_PBI_SEG` | Pausa entre consultas de polling a Power BI Service | `20` segundos |
| `TIEMPO_MAXIMO_MONITOREO_PBI_MIN` | Tiempo máximo esperando a que Power BI termine de refrescar | `15` minutos |
| `MODO_DESATENDIDO` / `PBI_UNATTENDED` | En `true`, falla rápido sin abrir navegador si expiró `token_cache.bin` | `false` |
| `correo_usuario` / `PBI_CORREO_USUARIO` | Cuenta corporativa asociada a Power BI | `"tu.correo@tuempresa.com"` |
| `workspace_id` / `PBI_WORKSPACE_ID` | GUID del Workspace compartido (`None` para *Mi área de trabajo*) | `None` |
| `dataset_id` / `PBI_DATASET_ID` | GUID del dataset a actualizar | `"TU_DATASET_ID_AQUI"` |

> [!NOTE]
> El valor `client_id = "ea0616ba-638b-4df5-95b9-636659ae5121"` es el **Client ID público oficial de Microsoft Power BI** para flujos interactivos/delegados. No requiere crear un App Registration en Azure AD.

---

## 🔄 Flujo de Ejecución

```text
Inicio actualiza_powerbi.py
  │
  ├─► [1] Guardián de Insumo: ¿Existe, es de hoy y mtime <= 10 min?
  │       ├─ No (dentro de timeout) ──► Espera 30s y reintenta
  │       └─ No (timeout agotado) ────► Alerta ERROR a Teams + exit(1)
  │
  ├─► [2] MSAL Token: acquire_token_silent() con token_cache.bin
  │       ├─ Token ausente/expirado y MODO_DESATENDIDO=True  ──► Alerta ERROR + exit(1)
  │       └─ Token ausente/expirado y MODO_DESATENDIDO=False ──► Abre navegador 2FA y guarda caché
  │
  ├─► [3] POST /datasets/{dataset_id}/refreshes
  │       ├─ HTTP != 202 ──► Alerta ERROR a Teams + exit(1)
  │       └─ HTTP 202 Accepted ──► Pasa a Polling
  │
  └─► [4] GET /datasets/{dataset_id}/refreshes?$top=1 (cada 20s)
          ├─ status == "Unknown"   ──► Sigue en curso, espera 20s
          ├─ status == "Completed" ──► Alerta SUCCESS a Teams + exit(0)
          └─ status == "Failed"    ──► Extrae serviceExceptionJson + Alerta ERROR + exit(1)
```

---

## 📋 Códigos HTTP y Solución de Problemas

| Código / Estado | Causa Probable | Acción Recomendada |
| :--- | :--- | :--- |
| **`202 Accepted`** | Solicitud aceptada por Power BI Service. | El script inicia el monitoreo por polling automáticamente. |
| **`400` / `404`** | `dataset_id` o `workspace_id` incorrectos, o el dataset fue eliminado. | Verifica ambos GUIDs en la URL de `app.powerbi.com`. |
| **`401` / `403`** | Token expirado o sin permisos de edición/refresco sobre el dataset. | Elimina `token_cache.bin` y ejecuta manualmente para reautenticar. |
| **`429 Too Many Requests`** | Se superó la cuota diaria de refrescos API. | En **Power BI Pro**, el límite es de **8 refrescos cada 24 horas** por dataset. |
| **`status: "Unknown"`** | En la API de Power BI, `"Unknown"` indica que el refresco sigue en progreso. | Normal: el script espera y vuelve a consultar en 20 segundos. |
| **`status: "Failed"`** | Error interno dentro de Power BI (ej. gateway caído, columna renombrada, timeout de origen). | Revisa el bloque JSON (`serviceExceptionJson`) enviado en la tarjeta roja de Teams. |
