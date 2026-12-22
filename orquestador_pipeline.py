"""
=============================================================================
ORQUESTADOR DE PIPELINE DATAOPS: INGESTA, POWER BI Y DATA QUALITY
=============================================================================
Ejecuta de manera secuencial y controlada los siguientes procesos:
  1. Descarga atómica y segura de insumos desde la red (gestor_descargas.py)
  2. Validación de frescura, refresco en Power BI Service y polling (actualiza_powerbi.py)
  3. Consulta DAX con executeQueries y auditoría de Data Quality (valida_data.py)

Validación:
  - Cada paso se ejecuta únicamente si el anterior finalizó con éxito (exit code 0).
  - Si algún paso falla, el pipeline se detiene inmediatamente y dispara
    una alerta a Microsoft Teams y notificación Toast en Windows.
  - Al completar todos los pasos exitosamente, envía una notificación de éxito.
=============================================================================
"""

import os
import sys
import time
import subprocess
from pathlib import Path
from datetime import datetime

# =============================================================================
# CONFIGURACIÓN DE RUTAS Y MÓDULO DE TEAMS
# =============================================================================
BASE_DIR = Path(__file__).resolve().parent
correo_usuario = os.getenv("PBI_CORREO_USUARIO", "tu.correo@tuempresa.com")

if str(BASE_DIR) not in sys.path:
    sys.path.append(str(BASE_DIR))

try:
    from notificaciones_teams import notificar_error, notificar_exito, notificar_advertencia
except Exception as _e:
    print(f"[!] Advertencia: No se pudo importar notificaciones_teams: {_e}")
    notificar_error = None
    notificar_exito = None
    notificar_advertencia = None

PASOS = [
    {
        "id": 1,
        "nombre": "Ingesta Segura de Insumos desde Red",
        "script": BASE_DIR / "gestor_descargas.py",
        "descripcion": "Verifica y descarga archivos nuevos o actualizados de forma atómica (.part)."
    },
    {
        "id": 2,
        "nombre": "Actualización y Monitoreo en Power BI Service",
        "script": BASE_DIR / "actualiza_powerbi.py",
        "descripcion": "Valida frescura del insumo, dispara el refresco vía REST API y hace polling hasta completar."
    },
    {
        "id": 3,
        "nombre": "Auditoría de Calidad de Datos (DAX vs Local)",
        "script": BASE_DIR / "valida_data.py",
        "descripcion": "Extrae datos del modelo con executeQueries y concilia filas, cuentas, saldos y fechas."
    }
]

LOG_FILE = BASE_DIR / "pipeline_ejecucion.log"


# =============================================================================
# SISTEMA DE NOTIFICACIONES (WINDOWS TOAST + MICROSOFT TEAMS)
# =============================================================================
def enviar_notificacion(
    titulo: str,
    mensaje: str,
    es_error: bool = False,
    detalle_error: str = None,
    datos_adicionales: dict = None
):
    """
    Envía notificaciones desatendidas:
    1. Registra en archivo de log local.
    2. Notificación Toast en la barra de tareas de Windows (sin bloquear).
    3. Alerta enriquecida a Microsoft Teams.
    """
    # 1. Escribir en archivo de log
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as log:
            log.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] [{'ERROR' if es_error else 'INFO'}] {titulo}: {mensaje}\n")
    except Exception:
        pass

    # 2. Notificación Toast de Windows (sin bloquear la ejecución)
    try:
        titulo_ps = titulo.replace("'", "''")
        mensaje_ps = mensaje.replace("'", "''")
        ps_script = f"""
        [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
        $template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
        $textNodes = $template.GetElementsByTagName('text')
        $textNodes.Item(0).AppendChild($template.CreateTextNode('{titulo_ps}')) > $null
        $textNodes.Item(1).AppendChild($template.CreateTextNode('{mensaje_ps}')) > $null
        $toast = [Windows.UI.Notifications.ToastNotification]::new($template)
        [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Pipeline DataOps Power BI').Show($toast)
        """
        subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], capture_output=True, timeout=5)
    except Exception:
        pass

    # 3. Notificación a Microsoft Teams
    try:
        if es_error and notificar_error:
            notificar_error(
                titulo=titulo,
                mensaje=mensaje,
                detalle_error=detalle_error,
                proceso="Pipeline DataOps Power BI",
                datos_adicionales=datos_adicionales
            )
        elif not es_error and notificar_exito:
            notificar_exito(
                titulo=titulo,
                mensaje=mensaje,
                proceso="Pipeline DataOps Power BI",
                datos_adicionales=datos_adicionales
            )
    except Exception as ex_teams:
        print(f"[!] Error al enviar notificación a Teams: {ex_teams}")


# =============================================================================
# EJECUCIÓN SECUENCIAL DEL PIPELINE
# =============================================================================
def ejecutar_pipeline():
    inicio_total = time.time()
    total_pasos = len(PASOS)
    print("=" * 75)
    print(" INICIO DEL PIPELINE DATAOPS PARA POWER BI")
    print(f" Fecha y Hora: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 75)

    for paso in PASOS:
        num = paso["id"]
        nombre = paso["nombre"]
        script_path = paso["script"]

        print(f"\n[PASO {num}/{total_pasos}] Iniciando: {nombre}")
        print(f" Script: {script_path.name}")
        print(f" Ruta:   {script_path}")
        print("-" * 75)

        # 1. Validar que el archivo exista antes de intentar ejecutarlo
        if not script_path.exists():
            error_msg = f"El script del Paso {num} no fue encontrado en la ruta:\n{script_path}"
            print(f"\n[!] ERROR CRÍTICO: {error_msg}")
            enviar_notificacion(
                titulo=f"Fallo en Pipeline - Paso {num}",
                mensaje=f"Error en: {nombre}\nNo se encontró el script: {script_path.name}",
                es_error=True,
                detalle_error=f"Ruta esperada:\n{script_path}",
                datos_adicionales={
                    "Paso": f"{num} de {total_pasos}",
                    "Script Faltante": script_path.name,
                    "Usuario": correo_usuario
                }
            )
            sys.exit(1)

        # 2. Ejecutar el script usando el mismo intérprete de Python
        inicio_paso = time.time()
        try:
            # Se ejecuta con cwd = directorio del script para evitar problemas de rutas relativas
            resultado = subprocess.run(
                [sys.executable, str(script_path)],
                cwd=str(script_path.parent),
                check=False
            )
            codigo_salida = resultado.returncode

        except Exception as e:
            error_msg = f"Excepción al ejecutar el Paso {num} ({nombre}):\n{str(e)}"
            print(f"\n[!] ERROR: {error_msg}")
            enviar_notificacion(
                titulo=f"Error en Pipeline - Paso {num}",
                mensaje=f"Falló {nombre}.",
                es_error=True,
                detalle_error=str(e),
                datos_adicionales={
                    "Paso": f"{num} de {total_pasos}",
                    "Script": script_path.name,
                    "Usuario": correo_usuario
                }
            )
            sys.exit(1)

        duracion_paso = time.time() - inicio_paso

        # 3. Validar código de retorno del paso
        if codigo_salida != 0:
            error_msg = (
                f"El Paso {num} ('{nombre}') falló con código de salida: {codigo_salida}.\n"
                "La secuencia ha sido DETENIDA para evitar inconsistencias en Power BI."
            )
            print("\n" + "!" * 75)
            print(f"[!] {error_msg}")
            print("!" * 75)

            enviar_notificacion(
                titulo=f"Error en Pipeline - Paso {num}",
                mensaje=(
                    f"Ha fallado el paso {num}: {nombre}\n"
                    f"Código de salida: {codigo_salida}\n\n"
                    "La ejecución posterior fue CANCELADA."
                ),
                es_error=True,
                detalle_error=f"El script {script_path.name} finalizó con error (returncode {codigo_salida}).",
                datos_adicionales={
                    "Paso Fallido": f"{num} de {total_pasos} ({nombre})",
                    "Script": script_path.name,
                    "Código de Salida": codigo_salida,
                    "Tiempo transcurrido": f"{duracion_paso:.1f} s",
                    "Usuario": correo_usuario
                }
            )
            sys.exit(codigo_salida)

        print(f"\n[OK] Paso {num} completado exitosamente en {duracion_paso:.2f} segundos.")

    duracion_total = time.time() - inicio_total
    print("\n" + "=" * 75)
    print(f" PIPELINE COMPLETADO EXITOSAMENTE EN {duracion_total / 60:.2f} MINUTOS ({duracion_total:.2f} s)")
    print("=" * 75)

    enviar_notificacion(
        titulo="Pipeline DataOps Completado con Éxito",
        mensaje=(
            "Los 3 procesos finalizaron correctamente:\n"
            " 1. Ingesta segura de insumos\n"
            " 2. Actualización y monitoreo de Power BI Service\n"
            " 3. Auditoría de calidad de datos (DAX vs Local)"
        ),
        es_error=False,
        datos_adicionales={
            "Duración Total": f"{duracion_total / 60:.2f} min ({duracion_total:.1f} s)",
            "Pasos Ejecutados": f"{total_pasos} de {total_pasos} exitosos",
            "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "Usuario": correo_usuario
        }
    )


if __name__ == "__main__":
    ejecutar_pipeline()
