import os
import sys
import time
import json
import atexit
from datetime import datetime
from pathlib import Path
import msal
import requests
from notificaciones_teams import notificar_error, notificar_exito, notificar_advertencia

# =============================================================================
# 0. VALIDACIÓN DEL ARCHIVO INSUMO (GUARDIÁN DE FRESCURA)
# =============================================================================
ARCHIVO_INSUMO = Path(os.getenv("PBI_ARCHIVO_INSUMO", r"C:\DataOps_PowerBI\Data\insumo_diario.csv"))
VENTANA_MAXIMA_MINUTOS = 10          # Debe haberse actualizado hace menos de 10 minutos
INTERVALO_ESPERA_SEGUNDOS = 30       # Si no está actualizado, espera 30s para volver a validar
TIEMPO_MAXIMO_ESPERA_MINUTOS = 15    # Tiempo máximo de espera antes de cancelar por timeout

# Parámetros de monitoreo de la actualización en Power BI Service (Polling)
INTERVALO_MONITOREO_PBI_SEG = 20     # Cada cuántos segundos consultar el estado en Power BI
TIEMPO_MAXIMO_MONITOREO_PBI_MIN = 15 # Tiempo máximo esperando a que Power BI termine de actualizar

# Cambiar a True (o definir env PBI_UNATTENDED=true) en servidor/Task Scheduler para no colgarse esperando navegador
MODO_DESATENDIDO = os.getenv("PBI_UNATTENDED", "false").lower() == "true"


def esperar_insumo_actualizado(
    ruta_archivo: Path,
    max_antiguedad_min: float = VENTANA_MAXIMA_MINUTOS,
    intervalo_espera_seg: int = INTERVALO_ESPERA_SEGUNDOS,
    max_espera_min: float = TIEMPO_MAXIMO_ESPERA_MINUTOS
):
    """
    Verifica que el archivo exista y haya sido modificado hace menos de N minutos
    respecto a la hora actual de ejecución. Si no, espera y reintenta hasta el timeout.
    """
    print("=" * 70)
    print(" VALIDACIÓN DE ARCHIVO INSUMO")
    print(f"📁 Archivo: {ruta_archivo}")
    print(f" Criterio: Modificado hoy hace menos de {max_antiguedad_min} min.")
    print("=" * 70)

    inicio_espera = time.time()

    while True:
        tiempo_esperado_min = (time.time() - inicio_espera) / 60.0
        if tiempo_esperado_min > max_espera_min:
            print(f"\n[!] ⏳ ERROR: Tiempo de espera agotado ({max_espera_min} min).")
            print("❌ El archivo insumo no fue actualizado a tiempo. Proceso cancelado.")
            notificar_error(
                titulo="Archivo Insumo no Actualizado (Timeout)",
                mensaje=f"El archivo insumo no fue actualizado hoy dentro del tiempo de espera permitido ({max_espera_min} min).",
                detalle_error=f"Ruta: {ruta_archivo}\nTiempo esperado: {tiempo_esperado_min:.1f} minutos.\nProceso cancelado antes de actualizar Power BI.",
                proceso="actualiza_powerbi.py",
                datos_adicionales={
                    "Archivo Insumo": str(ruta_archivo),
                    "Máx Antigüedad": f"{max_antiguedad_min} min",
                    "Tiempo Espera": f"{max_espera_min} min"
                }
            )
            sys.exit(1)

        hora_actual = datetime.now()

        if not ruta_archivo.exists():
            print(f"[{hora_actual.strftime('%H:%M:%S')}] ❌ El archivo no existe o la ruta no está disponible.")
            print(f"          ⏳ Esperando {intervalo_espera_seg} segundos para reintentar...")
            time.sleep(intervalo_espera_seg)
            continue

        try:
            mtime = os.path.getmtime(ruta_archivo)
            fecha_mod = datetime.fromtimestamp(mtime)
            antiguedad_seg = time.time() - mtime
            antiguedad_min = antiguedad_seg / 60.0
            es_hoy = fecha_mod.date() == hora_actual.date()

            # Cumple: es de hoy y fue modificado dentro de la ventana permitida
            if es_hoy and 0 <= antiguedad_min <= max_antiguedad_min:
                print("\n[OK] ✅ ¡Archivo actualizado detectado!")
                print(f"     Última modificación: {fecha_mod.strftime('%Y-%m-%d %H:%M:%S')}")
                print(f"     Antigüedad: {antiguedad_min:.2f} minutos (dentro de los {max_antiguedad_min} min permitidos).")
                print("=" * 70 + "\n")
                break
            else:
                motivo = "no es de hoy" if not es_hoy else f"antigüedad de {antiguedad_min:.1f} min (mayor a {max_antiguedad_min} min)"
                print(f"[{hora_actual.strftime('%H:%M:%S')}] ⚠️ Archivo aún no actualizado ({motivo}).")
                print(f"          Última mod: {fecha_mod.strftime('%Y-%m-%d %H:%M:%S')}. Esperando {intervalo_espera_seg}s...")
                time.sleep(intervalo_espera_seg)

        except Exception as e:
            print(f"[{hora_actual.strftime('%H:%M:%S')}] Advertencia al verificar archivo: {e}")
            time.sleep(intervalo_espera_seg)


def monitorear_actualizacion_pbi(
    url_refreshes: str,
    headers: dict,
    intervalo_seg: int = INTERVALO_MONITOREO_PBI_SEG,
    max_espera_min: float = TIEMPO_MAXIMO_MONITOREO_PBI_MIN
) -> tuple[bool, str, dict]:
    """
    Consulta el historial de actualizaciones en Power BI Service hasta que el
    refresco en curso termine ('Completed') o falle ('Failed' / 'Disabled' / 'Cancelled').
    """
    print("\n" + "=" * 70)
    print(" MONITOREO DE ACTUALIZACIÓN EN POWER BI SERVICE")
    print("=" * 70)

    url_historial = f"{url_refreshes}?$top=1"
    inicio = time.time()

    # Pausa breve inicial para que Power BI registre la ejecución en el historial
    time.sleep(5)

    while True:
        transcurrido_min = (time.time() - inicio) / 60.0
        if transcurrido_min > max_espera_min:
            mensaje_timeout = (
                f"Tiempo de monitoreo agotado ({max_espera_min} min). "
                "La actualización sigue en curso o tardó demasiado en Power BI Service."
            )
            return False, mensaje_timeout, {"status": "Timeout"}

        try:
            resp = requests.get(url_historial, headers=headers, timeout=30)
        except Exception as ex:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] ⚠️ Error de red al consultar estado: {ex}. Reintentando...")
            time.sleep(intervalo_seg)
            continue

        if resp.status_code != 200:
            return (
                False,
                f"Error al consultar el historial de refrescos (HTTP {resp.status_code}): {resp.text}",
                {"status": f"HTTP {resp.status_code}"}
            )

        lista_refrescos = resp.json().get("value", [])
        if not lista_refrescos:
            return False, "No se encontraron registros de actualización para este dataset.", {"status": "Sin registros"}

        ultimo = lista_refrescos[0]
        estado = ultimo.get("status", "Unknown")
        tipo_refresco = ultimo.get("refreshType", "Desconocido")
        hora_inicio = ultimo.get("startTime", "N/A")
        hora_fin = ultimo.get("endTime", "N/A")

        # En la API de Power BI, 'Unknown' significa que la actualización está en progreso
        if estado == "Unknown":
            print(
                f"[{datetime.now().strftime('%H:%M:%S')}] 🔄 Actualización en curso en Power BI Service "
                f"({transcurrido_min:.1f} min transcurridos)... esperando {intervalo_seg}s"
            )
            time.sleep(intervalo_seg)
            continue

        if estado == "Completed":
            mensaje_exito = (
                f"Actualización completada sin errores en Power BI Service "
                f"(Duración: {transcurrido_min:.1f} min)."
            )
            return True, mensaje_exito, {
                "status": estado,
                "refreshType": tipo_refresco,
                "startTime": hora_inicio,
                "endTime": hora_fin
            }

        # Si el estado es 'Failed', 'Disabled' o 'Cancelled'
        detalle_json_raw = ultimo.get("serviceExceptionJson")
        if detalle_json_raw:
            try:
                detalle_parsed = json.loads(detalle_json_raw)
                detalle_formateado = json.dumps(detalle_parsed, indent=2, ensure_ascii=False)
            except Exception:
                detalle_formateado = detalle_json_raw
        else:
            detalle_formateado = "Power BI no devolvió un detalle adicional en serviceExceptionJson."

        mensaje_error = (
            f"La actualización falló dentro de Power BI Service con estado '{estado}'.\n"
            f"Inicio: {hora_inicio} | Fin: {hora_fin}\n"
            f"Detalle del error de Power BI:\n{detalle_formateado}"
        )
        return False, mensaje_error, {
            "status": estado,
            "refreshType": tipo_refresco,
            "startTime": hora_inicio,
            "endTime": hora_fin,
            "serviceExceptionJson": detalle_formateado
        }


# Ejecutar la validación del insumo antes de proceder
esperar_insumo_actualizado(ARCHIVO_INSUMO)

# =============================================================================
# 1. CONFIGURACIÓN DE MSAL Y AUTENTICACIÓN SILENCIOSA (2FA)
# =============================================================================
# Client ID público oficial de la aplicación cliente de Microsoft Power BI
client_id = "ea0616ba-638b-4df5-95b9-636659ae5121"
authority = "https://login.microsoftonline.com/organizations"
scopes = ["https://analysis.windows.net/powerbi/api/.default"]
correo_usuario = os.getenv("PBI_CORREO_USUARIO", "tu.correo@tuempresa.com")

# Manejo de caché local para guardar la sesión y evitar pedir 2FA en cada ejecución
cache_file = os.path.join(os.path.dirname(__file__), "token_cache.bin")
cache = msal.SerializableTokenCache()

if os.path.exists(cache_file):
    with open(cache_file, "r", encoding="utf-8") as f:
        cache.deserialize(f.read())


def guardar_cache():
    if cache.has_state_changed:
        with open(cache_file, "w", encoding="utf-8") as f:
            f.write(cache.serialize())


atexit.register(guardar_cache)

# 2. Obtención del Token (Silencioso o Interactivo)
app = msal.PublicClientApplication(client_id, authority=authority, token_cache=cache)

# Primero intenta obtener el token sin abrir navegador (si ya iniciaste sesión antes)
cuentas = app.get_accounts(username=correo_usuario)
result = None

if cuentas:
    result = app.acquire_token_silent(scopes=scopes, account=cuentas[0])

# Si no hay sesión previa guardada o expiró, abre el navegador para autenticar con 2FA
if not result:
    if MODO_DESATENDIDO:
        msg_exp = "Sesión MSAL expirada o inexistente en modo desatendido. Se requiere reautenticación manual."
        print(f"❌ {msg_exp}")
        notificar_error(
            titulo="Sesión MSAL Expirada en Power BI",
            mensaje=msg_exp,
            detalle_error="Ejecuta el script manualmente una vez para renovar token_cache.bin.",
            proceso="actualiza_powerbi.py",
            datos_adicionales={"Usuario": correo_usuario}
        )
        sys.exit(1)

    print("Abriendo navegador para iniciar sesión... Por favor aprueba la autenticación y el 2FA.")
    notificar_advertencia(
        titulo="Se abrió el navegador para autenticarte",
        mensaje="Se necesita iniciar o renovar sesión para actualizar el dataset de Power BI.",
        detalle_error="Aprueba la autenticación en el navegador para continuar el proceso.",
        proceso="actualiza_powerbi.py",
        datos_adicionales={
            "Usuario": correo_usuario,
            "Client ID": client_id
        }
    )
    result = app.acquire_token_interactive(scopes=scopes, prompt="select_account")

if "access_token" in result:
    token_acceso = result["access_token"]
    print("¡Token obtenido con éxito!")
else:
    error_msg = f"{result.get('error')}: {result.get('error_description')}"
    print(f"Error de autenticación: {result.get('error')}")
    print(f"Detalle: {result.get('error_description')}")
    notificar_advertencia(
        titulo="Error de Autenticación en Power BI",
        mensaje="No fue posible obtener el token de acceso para la cuenta.",
        detalle_error=error_msg,
        proceso="actualiza_powerbi.py",
        datos_adicionales={
            "Usuario": correo_usuario,
            "Client ID": client_id
        }
    )
    sys.exit(1)

# 3. Identificadores de Power BI (los obtienes de la URL en app.powerbi.com)
workspace_id = os.getenv("PBI_WORKSPACE_ID") or None  # Deja None si usas 'Mi área de trabajo'
dataset_id = os.getenv("PBI_DATASET_ID", "TU_DATASET_ID_AQUI")  # Reemplaza con tu GUID de Dataset

# 4. Petición de actualización vía REST API
if workspace_id and workspace_id != "TU_WORKSPACE_ID":
    # Para áreas de trabajo compartidas / grupales
    url = f"https://api.powerbi.com/v1.0/myorg/groups/{workspace_id}/datasets/{dataset_id}/refreshes"
else:
    # Para 'Mi área de trabajo' (My Workspace)
    url = f"https://api.powerbi.com/v1.0/myorg/datasets/{dataset_id}/refreshes"

headers = {
    "Authorization": f"Bearer {token_acceso}",
    "Content-Type": "application/json"
}

try:
    response = requests.post(url, headers=headers, timeout=30)
except Exception as ex:
    print(f"❌ Error de conexión con la API de Power BI: {ex}")
    notificar_error(
        titulo="Fallo de Conexión con Power BI",
        mensaje="Ocurrió un error al enviar la petición HTTP a la API de Power BI.",
        detalle_error=str(ex),
        proceso="actualiza_powerbi.py",
        datos_adicionales={
            "Dataset ID": dataset_id,
            "URL API": url
        }
    )
    sys.exit(1)

if response.status_code == 202:
    print("🚀 Petición aceptada (202). La actualización ha iniciado en Power BI Service.")
    exito_pbi, detalle_pbi, info_refresco = monitorear_actualizacion_pbi(url, headers)

    if exito_pbi:
        print(f"\n✅ ¡Excelente! {detalle_pbi}")
        notificar_exito(
            titulo="Actualización Completada en Power BI 🚀",
            mensaje="El modelo se ha actualizado y completado sin errores en Power BI Service tras validar el archivo insumo.",
            proceso="actualiza_powerbi.py",
            datos_adicionales={
                "Dataset ID": dataset_id,
                "Insumo Validado": str(ARCHIVO_INSUMO.name),
                "Usuario": correo_usuario,
                "Estado PBI": info_refresco.get("status", "Completed"),
                "Inicio Refresco": info_refresco.get("startTime", "N/A"),
                "Fin Refresco": info_refresco.get("endTime", "N/A")
            }
        )
    else:
        print(f"\n❌ ERROR EN POWER BI SERVICE:\n{detalle_pbi}")
        notificar_error(
            titulo="Error Durante la Actualización en Power BI Service",
            mensaje="La actualización se inició (202), pero falló durante su ejecución dentro de Power BI Service.",
            detalle_error=detalle_pbi,
            proceso="actualiza_powerbi.py",
            datos_adicionales={
                "Dataset ID": dataset_id,
                "Insumo Validado": str(ARCHIVO_INSUMO.name),
                "Estado PBI": info_refresco.get("status", "Failed"),
                "Inicio Refresco": info_refresco.get("startTime", "N/A"),
                "Fin Refresco": info_refresco.get("endTime", "N/A"),
                "Usuario": correo_usuario
            }
        )
        sys.exit(1)
else:
    print(f"❌ Error en Power BI API: {response.status_code} - {response.text}")
    notificar_error(
        titulo="Fallo al Disparar Refresco en Power BI",
        mensaje=f"La API de Power BI rechazó la actualización con código HTTP {response.status_code}.",
        detalle_error=response.text,
        proceso="actualiza_powerbi.py",
        datos_adicionales={
            "Dataset ID": dataset_id,
            "Status Code": response.status_code,
            "Usuario": correo_usuario
        }
    )
    sys.exit(1)
