# 🔔 Guía 04: Notificaciones Inteligentes en Microsoft Teams (`notificaciones_teams.py`)

Módulo independiente en Python para enviar **Adaptive Cards v1.4** enriquecidas directamente a un canal o chat de **Microsoft Teams** mediante un Webhook de **Workflows / Power Automate**, con conmutación automática (*fallback*) a `MessageCard` clásico si la política corporativa lo requiere.

---

## ✨ Características Principales

- **Sin permisos de Administrador en Azure AD:** Funciona únicamente con la URL de un Webhook estándar de Workflows en Teams.
- **Trazabilidad automática:** Captura automáticamente el usuario del sistema operativo (`getpass.getuser()`), el nombre del equipo (`socket.gethostname()`) y la fecha/hora exacta de ejecución.
- **Doble barra visual con avatar:** Muestra barra superior de color para el **PROCESO**, barra secundaria para **EJECUTADO POR** con avatar circular generado dinámicamente, cuerpo con `FactSet` y bloque monoespaciado para tracebacks técnicos (truncado automáticamente a 2,500 caracteres).
- **Cintillo de Seguimiento en `WARNING` y `ERROR`:** Solicita reacción de confirmación (**👀** Revisando / **✅** Resuelto) y permite asignar un responsable visual.
- **Resiliencia con Fallback:** Si el endpoint rechaza el formato `AdaptiveCard` v1.4, intenta automáticamente con el payload clásico `MessageCard`.
- **No bloqueante:** Si hay un fallo de red o el webhook no está configurado, captura la excepción, imprime un aviso en consola y retorna `False` sin detener tu script principal.

---

## ⚙️ Cómo Configurar el Webhook en Microsoft Teams

1. Abre **Microsoft Teams** y entra al canal donde quieres recibir las alertas.
2. Haz clic en los tres puntos `...` junto al nombre del canal y selecciona **Workflows** (Flujos de trabajo).
3. Busca y selecciona la plantilla:  
   **"Publicar en un canal cuando se recibe una solicitud de webhook"** (*Post to a channel when a webhook request is received*).
4. Asigna un nombre al flujo (ej. `Alertas DataOps Power BI`), confirma el equipo/canal destino y haz clic en **Crear flujo**.
5. Copia la URL generada y configúrala mediante la variable de entorno `TEAMS_WEBHOOK_URL` o sustituyendo el valor por defecto en `notificaciones_teams.py`:

```python
TEAMS_WEBHOOK_URL = os.getenv(
    "TEAMS_WEBHOOK_URL",
    "https://tu-url-de-power-automate-o-workflows"
)
```

### Probar el módulo al instante

```bash
python notificaciones_teams.py
```

---

## 📖 Catálogo de Funciones

```python
from notificaciones_teams import (
    notificar_exito,
    notificar_advertencia,
    notificar_error,
    notificar_info
)
```

### 1. `notificar_exito(...)` 🟢

```python
notificar_exito(
    titulo="Actualización Finalizada con Éxito",
    mensaje="Todos los dashboards están al día.",
    proceso="Pipeline Power BI",
    color_proceso="verde",
    datos_adicionales={"Registros": "45,210", "Duración": "1.2 min"}
)
```

### 2. `notificar_advertencia(...)` 🟡

Activa automáticamente el cintillo para confirmar revisión con **✅**.

```python
notificar_advertencia(
    titulo="Discrepancia de Saldos Detectada",
    mensaje="Se encontró diferencia entre el CSV local y el modelo en la nube.",
    detalle_error="Cuenta 000000012345: Diferencia de $150.00",
    proceso="valida_data.py",
    responsable_verificacion="Equipo BI"
)
```

### 3. `notificar_error(...)` 🔴

Activa automáticamente el cintillo para atención de incidencia (**👀** / **✅**) y caja de error monoespaciada.

```python
notificar_error(
    titulo="Fallo al Disparar Refresco en Power BI",
    mensaje="La API devolvió código HTTP 429.",
    detalle_error="Too Many Requests: Límite diario alcanzado.",
    proceso="actualiza_powerbi.py",
    responsable_verificacion="Responsable de Datos"
)
```

### 4. `notificar_info(...)` ℹ️

```python
notificar_info(
    titulo="Inicio de Proceso",
    mensaje="Iniciando descarga y validación diaria.",
    proceso="orquestador_pipeline.py",
    color_proceso="turquesa"
)
```

---

## 🎨 Paleta de Colores Soportada

Puedes pasar `color_proceso` o `color_usuario` con cualquiera de estos nombres:

| Nombre | Ícono | HEX | Estilo Teams |
| :--- | :---: | :---: | :--- |
| `"azul"` | 🔷 | `#0078D4` | `accent` |
| `"verde"` | 🟢 | `#107C41` | `good` |
| `"amarillo"` | 🟡 | `#F7630C` | `warning` |
| `"rojo"` | 🔴 | `#E81123` | `attention` |
| `"turquesa"` / `"celeste"` | 🩵 | `#00B7C3` | `accent` |
| `"morado"` | 🟣 | `#8764B8` | `accent` |

> [!TIP]
> Si omites `color_proceso` o `color_usuario`, el módulo asigna un color determinista mediante un hash MD5 del nombre para que cada proceso mantenga siempre la misma identidad visual.
