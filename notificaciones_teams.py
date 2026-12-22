import os
import getpass
import hashlib
import socket
import urllib.parse
from datetime import datetime
import requests

# =============================================================================
# CONFIGURACIÓN DEL WEBHOOK DE TEAMS (Workflows / Power Automate)
# =============================================================================
# Configura la variable de entorno TEAMS_WEBHOOK_URL o reemplaza la URL de ejemplo:
TEAMS_WEBHOOK_URL = os.getenv(
    "TEAMS_WEBHOOK_URL",
    "https://prod-XX.westus.logic.azure.com:443/workflows/TU_WEBHOOK_AQUI"
)

# =============================================================================
# PALETA DE COLORES CON FONDOS REALMENTE DISTINTOS EN TEAMS
# =============================================================================
PALETA_COLORES = {
    "azul":      {"style": "accent",    "color_texto": "Accent",    "icono": "🔷", "hex": "0078D4"},
    "verde":     {"style": "good",      "color_texto": "Good",      "icono": "🟢", "hex": "107C41"},
    "amarillo":  {"style": "warning",   "color_texto": "Warning",   "icono": "🟡", "hex": "F7630C"},
    "rojo":      {"style": "attention", "color_texto": "Attention", "icono": "🔴", "hex": "E81123"},
    "turquesa":  {"style": "accent",    "color_texto": "Accent",    "icono": "🩵", "hex": "00B7C3"},
    "morado":    {"style": "accent",    "color_texto": "Accent",    "icono": "🟣", "hex": "8764B8"}
}

PALETA_COLORES["celeste"] = PALETA_COLORES["turquesa"]
PALETA_COLORES["gris"] = PALETA_COLORES["turquesa"]

LISTA_COLORES = ["azul", "verde", "amarillo", "rojo", "turquesa", "morado"]


def _obtener_config_color(color_solicitado: str, texto_para_hash: str = None) -> dict:
    """Retorna la configuración visual de la paleta."""
    if color_solicitado and color_solicitado.lower() in PALETA_COLORES:
        return PALETA_COLORES[color_solicitado.lower()]

    if texto_para_hash:
        indice = int(hashlib.md5(texto_para_hash.encode()).hexdigest(), 16) % len(LISTA_COLORES)
        return PALETA_COLORES[LISTA_COLORES[indice]]

    return PALETA_COLORES["azul"]


def _generar_url_avatar_teams(nombre: str, color_hex: str = "00B7C3") -> str:
    """Genera la URL para avatar circular estilo Teams."""
    nombre_limpio = urllib.parse.quote(str(nombre).strip())
    return f"https://ui-avatars.com/api/?name={nombre_limpio}&background={color_hex}&color=ffffff&rounded=true&bold=true&size=64"


def _crear_payload_adaptive_card(
    titulo: str,
    mensaje: str,
    detalle_error: str = None,
    nivel: str = "ERROR",
    proceso: str = "Proceso Automatizado",
    foto_usuario: str = None,
    color_proceso: str = None,
    color_usuario: str = None,
    solicitar_verificacion: bool = None,
    responsable_verificacion: str = None,
    datos_adicionales: dict = None
) -> dict:
    """Construye la Adaptive Card v1.4 para Teams."""
    nivel = nivel.upper()
    colores_icono_nivel = {
        "ERROR": ("🔴", "Attention"),
        "WARNING": ("⚠️", "Warning"),
        "SUCCESS": ("✅", "Good"),
        "INFO": ("ℹ️", "Accent")
    }
    icono_nivel, color_nivel = colores_icono_nivel.get(nivel, ("ℹ️", "Default"))

    # Texto enriquecido para vista previa de notificaciones emergentes
    texto_resumen = f"{icono_nivel} [{nivel}] {proceso}: {titulo}"

    # Activar verificación automáticamente SOLO para ERROR y WARNING
    if solicitar_verificacion is None:
        solicitar_verificacion = nivel in ("ERROR", "WARNING")

    # Inmutable: Se obtiene SIEMPRE de la sesión real del sistema operativo
    ejecutado_por = getpass.getuser()

    cfg_proceso = _obtener_config_color(color_proceso, texto_para_hash=proceso)
    cfg_usuario = _obtener_config_color(color_usuario, texto_para_hash=ejecutado_por)

    url_avatar_ejecutor = foto_usuario or _generar_url_avatar_teams(ejecutado_por, cfg_usuario["hex"])

    facts = [
        {"title": "Fecha y Hora:", "value": datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
        {"title": "Equipo / Host:", "value": socket.gethostname()},
        {"title": "Nivel de Estado:", "value": nivel}
    ]

    if datos_adicionales:
        for k, v in datos_adicionales.items():
            facts.append({"title": f"{k}:", "value": str(v)})

    body = [
        # ---------------------------------------------------------------------
        # BARRA 1: PROCESO
        # ---------------------------------------------------------------------
        {
            "type": "Container",
            "style": cfg_proceso["style"],
            "bleed": True,
            "items": [
                {
                    "type": "ColumnSet",
                    "columns": [
                        {
                            "type": "Column",
                            "width": "auto",
                            "verticalContentAlignment": "Center",
                            "items": [
                                {
                                    "type": "TextBlock",
                                    "text": f"{cfg_proceso['icono']} **PROCESO:**",
                                    "size": "Small",
                                    "color": cfg_proceso["color_texto"],
                                    "wrap": True
                                }
                            ]
                        },
                        {
                            "type": "Column",
                            "width": "stretch",
                            "verticalContentAlignment": "Center",
                            "items": [
                                {
                                    "type": "TextBlock",
                                    "text": f"**{proceso}**",
                                    "size": "Medium",
                                    "weight": "Bolder",
                                    "color": cfg_proceso["color_texto"],
                                    "wrap": True
                                }
                            ]
                        }
                    ]
                }
            ]
        },

        # ---------------------------------------------------------------------
        # BARRA 2: EJECUTADO POR
        # ---------------------------------------------------------------------
        {
            "type": "Container",
            "style": cfg_usuario["style"],
            "spacing": "None",
            "separator": True,
            "bleed": True,
            "items": [
                {
                    "type": "ColumnSet",
                    "columns": [
                        {
                            "type": "Column",
                            "width": "auto",
                            "verticalContentAlignment": "Center",
                            "items": [
                                {
                                    "type": "Image",
                                    "url": url_avatar_ejecutor,
                                    "style": "Person",
                                    "size": "Small",
                                    "width": "26px",
                                    "height": "26px"
                                }
                            ]
                        },
                        {
                            "type": "Column",
                            "width": "auto",
                            "verticalContentAlignment": "Center",
                            "items": [
                                {
                                    "type": "TextBlock",
                                    "text": "**EJECUTADO POR:**",
                                    "size": "Small",
                                    "color": cfg_usuario["color_texto"],
                                    "wrap": True
                                }
                            ]
                        },
                        {
                            "type": "Column",
                            "width": "stretch",
                            "verticalContentAlignment": "Center",
                            "items": [
                                {
                                    "type": "TextBlock",
                                    "text": f"**{ejecutado_por}**",
                                    "size": "Default",
                                    "weight": "Bolder",
                                    "color": cfg_usuario["color_texto"],
                                    "wrap": True
                                }
                            ]
                        }
                    ]
                }
            ]
        },

        # ---------------------------------------------------------------------
        # CUERPO DEL MENSAJE Y ESTADO
        # ---------------------------------------------------------------------
        {
            "type": "TextBlock",
            "size": "Large",
            "weight": "Bolder",
            "color": color_nivel,
            "text": f"{icono_nivel} [{nivel}] {titulo}",
            "wrap": True,
            "spacing": "Medium"
        },
        {
            "type": "TextBlock",
            "text": mensaje,
            "wrap": True,
            "spacing": "Small"
        },
        {
            "type": "FactSet",
            "facts": facts,
            "spacing": "Medium"
        }
    ]

    # Si hay un detalle de error técnico o traceback
    if detalle_error:
        error_str = str(detalle_error)
        if len(error_str) > 2500:
            error_str = error_str[:2500] + "\n... [Texto truncado por longitud]"

        body.append({
            "type": "TextBlock",
            "text": "Detalle técnico del error:",
            "weight": "Bolder",
            "spacing": "Medium"
        })
        body.append({
            "type": "Container",
            "style": "attention",
            "items": [
                {
                    "type": "TextBlock",
                    "text": f"```{error_str}```",
                    "wrap": True,
                    "fontType": "Monospace",
                    "size": "Small"
                }
            ]
        })

    # -------------------------------------------------------------------------
    # CINTILLO DE SEGUIMIENTO (SOLO PARA WARNING Y ERROR)
    # -------------------------------------------------------------------------
    if solicitar_verificacion:
        items_verificacion = []
        estilo_cintillo = "attention" if nivel == "ERROR" else "warning"

        if responsable_verificacion:
            url_avatar_resp = _generar_url_avatar_teams(
                responsable_verificacion,
                "E81123" if nivel == "ERROR" else "F7630C"
            )
            items_verificacion.append({
                "type": "ColumnSet",
                "columns": [
                    {
                        "type": "Column",
                        "width": "auto",
                        "verticalContentAlignment": "Center",
                        "items": [
                            {
                                "type": "Image",
                                "url": url_avatar_resp,
                                "style": "Person",
                                "size": "Small",
                                "width": "22px",
                                "height": "22px"
                            }
                        ]
                    },
                    {
                        "type": "Column",
                        "width": "stretch",
                        "verticalContentAlignment": "Center",
                        "items": [
                            {
                                "type": "TextBlock",
                                "text": f"👤 **Atención asignada a:** {responsable_verificacion}",
                                "weight": "Bolder",
                                "size": "Small",
                                "wrap": True
                            }
                        ]
                    }
                ]
            })

        texto_instruccion = (
            "👉 **Atención de Incidencia:** Reacciona con **👀** (Revisando) o **✅** (Resuelto) para registrar que estás atendiendo esta alerta."
            if nivel == "ERROR"
            else "👉 **✅** para confirmar que revisaste esta advertencia."
        )

        items_verificacion.append({
            "type": "TextBlock",
            "text": f"{texto_instruccion}\n*(-)*.",
            "size": "Small",
            "wrap": True,
            "spacing": "Small"
        })

        body.append({
            "type": "Container",
            "style": estilo_cintillo,
            "spacing": "Medium",
            "items": items_verificacion
        })

    # En Adaptive Cards, Microsoft Teams lee la propiedad 'fallbackText'
    # dentro de la tarjeta para la vista previa de la notificación emergente de Windows/móvil
    return {
        "type": "message",
        "summary": texto_resumen,
        "notificationText": texto_resumen,
        "notification": texto_resumen,
        "fallbackText": texto_resumen,
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "contentUrl": None,
                "content": {
                    "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                    "type": "AdaptiveCard",
                    "version": "1.4",
                    "fallbackText": texto_resumen,
                    "summary": texto_resumen,
                    "body": body
                }
            }
        ]
    }


def _crear_payload_message_card(
    titulo: str,
    mensaje: str,
    detalle_error: str = None,
    nivel: str = "ERROR",
    proceso: str = "Proceso Automatizado",
    color_proceso: str = None,
    color_usuario: str = None,
    datos_adicionales: dict = None,
    **kwargs
) -> dict:
    """Formato alternativo MessageCard clásico en caso de ser requerido por el webhook."""
    colores_hex = {
        "ERROR": "D9534F",
        "WARNING": "F0AD4E",
        "SUCCESS": "5CB85C",
        "INFO": "0275D8"
    }
    theme_color = colores_hex.get(nivel.upper(), "777777")
    ejecutado_por = getpass.getuser()

    cfg_proceso = _obtener_config_color(color_proceso, texto_para_hash=proceso)
    cfg_usuario = _obtener_config_color(color_usuario, texto_para_hash=ejecutado_por)

    facts = [
        {"name": f"{cfg_proceso['icono']} Proceso:", "value": proceso},
        {"name": f"{cfg_usuario['icono']} Ejecutado por:", "value": ejecutado_por},
        {"name": "Fecha y Hora:", "value": datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
        {"name": "Equipo:", "value": socket.gethostname()}
    ]

    if datos_adicionales:
        for k, v in datos_adicionales.items():
            facts.append({"name": f"{k}:", "value": str(v)})

    sections = [
        {
            "activityTitle": f"**{titulo}**",
            "activitySubtitle": f"Nivel: {nivel.upper()}",
            "text": mensaje,
            "facts": facts,
            "markdown": True
        }
    ]

    if detalle_error:
        error_str = str(detalle_error)
        if len(error_str) > 2500:
            error_str = error_str[:2500] + "\n... [Texto truncado]"
        sections.append({
            "title": "Detalle técnico:",
            "text": f"```\n{error_str}\n```",
            "markdown": True
        })

    return {
        "@type": "MessageCard",
        "@context": "http://schema.org/extensions",
        "themeColor": theme_color,
        "summary": f"[{nivel}] {proceso}: {titulo}",
        "sections": sections
    }


def enviar_alerta_teams(
    titulo: str,
    mensaje: str,
    detalle_error: str = None,
    nivel: str = "ERROR",
    proceso: str = "Proceso Automatizado",
    foto_usuario: str = None,
    color_proceso: str = None,
    color_usuario: str = None,
    solicitar_verificacion: bool = None,
    responsable_verificacion: str = None,
    datos_adicionales: dict = None,
    webhook_url: str = None,
    **kwargs
) -> bool:
    """Envía una alerta con formato profesional a Microsoft Teams."""
    url = webhook_url or TEAMS_WEBHOOK_URL

    if not url or "TU_WEBHOOK_AQUI" in url or "https://prod-XX" in url:
        print("\n[Teams] ⚠️ Advertencia: No has configurado la URL real del Webhook.")
        return False

    headers = {"Content-Type": "application/json"}

    payload_adaptive = _crear_payload_adaptive_card(
        titulo=titulo,
        mensaje=mensaje,
        detalle_error=detalle_error,
        nivel=nivel,
        proceso=proceso,
        foto_usuario=foto_usuario,
        color_proceso=color_proceso,
        color_usuario=color_usuario,
        solicitar_verificacion=solicitar_verificacion,
        responsable_verificacion=responsable_verificacion,
        datos_adicionales=datos_adicionales
    )

    try:
        response = requests.post(url, json=payload_adaptive, headers=headers, timeout=15)
        if response.status_code in (200, 202):
            print(f"[Teams] ✅ Alerta enviada con éxito ({nivel}): {titulo}")
            return True

        payload_legacy = _crear_payload_message_card(
            titulo=titulo,
            mensaje=mensaje,
            detalle_error=detalle_error,
            nivel=nivel,
            proceso=proceso,
            color_proceso=color_proceso,
            color_usuario=color_usuario,
            datos_adicionales=datos_adicionales
        )
        response_legacy = requests.post(url, json=payload_legacy, headers=headers, timeout=15)
        if response_legacy.status_code in (200, 202):
            print(f"[Teams] ✅ Alerta enviada con éxito (formato Legacy) ({nivel}): {titulo}")
            return True
        else:
            print(f"[Teams] ❌ Error de Teams ({response_legacy.status_code}): {response_legacy.text}")
            return False

    except Exception as ex:
        print(f"[Teams] ❌ Excepción al conectar con Teams: {ex}")
        return False


def notificar_error(titulo: str, mensaje: str, detalle_error: str = None, **kwargs) -> bool:
    """Atajo para enviar alertas de tipo ERROR."""
    return enviar_alerta_teams(titulo=titulo, mensaje=mensaje, detalle_error=detalle_error, nivel="ERROR", **kwargs)


def notificar_advertencia(titulo: str, mensaje: str, **kwargs) -> bool:
    """Atajo para enviar alertas de tipo WARNING."""
    return enviar_alerta_teams(titulo=titulo, mensaje=mensaje, nivel="WARNING", **kwargs)


def notificar_exito(titulo: str, mensaje: str, **kwargs) -> bool:
    """Atajo para enviar alertas de tipo SUCCESS."""
    return enviar_alerta_teams(titulo=titulo, mensaje=mensaje, nivel="SUCCESS", **kwargs)


def notificar_info(titulo: str, mensaje: str, **kwargs) -> bool:
    """Atajo para enviar alertas de tipo INFO."""
    return enviar_alerta_teams(titulo=titulo, mensaje=mensaje, nivel="INFO", **kwargs)


# =============================================================================
# PRUEBA DIRECTA DESDE TERMINAL
# =============================================================================
if __name__ == "__main__":
    print("=" * 70)
    print(" PRUEBA DE NOTIFICACIÓN A TEAMS CON RESUMEN PERSONALIZADO")
    print("=" * 70)

    exito = notificar_exito(
        titulo="Actualización Finalizada con Éxito",
        mensaje="Todos los dashboards están al día.",
        proceso="Power BI - Ventas Diarias",
        color_proceso="verde",
        color_usuario="azul"
    )

    warning = notificar_advertencia(
        titulo="Advertencia: Datos Incompletos",
        mensaje="Se detectaron registros faltantes en la carga.",
        proceso="Power BI - Ventas Diarias",
        color_proceso="amarillo",
        color_usuario="morado"
    )

    error = notificar_error(
        titulo="Error Crítico en la Actualización",
        mensaje="No se pudo completar la actualización de los dashboards.",
        detalle_error="Traceback (most recent call last): ...",
        proceso="Power BI - Ventas Diarias",
        color_proceso="rojo",
        color_usuario="rojo",
        solicitar_verificacion=True,
        responsable_verificacion="Ana López"
    )

    info = notificar_info(
        titulo="Información: Proceso en Curso",
        mensaje="La actualización de los dashboards ha comenzado.",
        proceso="Power BI - Ventas Diarias",
        color_proceso="turquesa",
        color_usuario="celeste"
    )

    print("\n" + "=" * 70)
    print(f"Resultado del envío: {'✅ Éxito - Revisa tu canal de Teams' if exito else '⚠️ Configura TEAMS_WEBHOOK_URL antes de probar'}")
    print("=" * 70)
