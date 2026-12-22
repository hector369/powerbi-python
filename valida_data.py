import atexit
import os
import sys
from pathlib import Path
import msal
import pandas as pd
import requests
from notificaciones_teams import notificar_error, notificar_exito, notificar_advertencia

# Asegurar compatibilidad de salida UTF-8 en consolas Windows (evitar errores de charmap)
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# =============================================================================
# 0. CONFIGURACIÓN DEL ARCHIVO INSUMO LOCAL PARA COMPARACIÓN
# =============================================================================
ARCHIVO_INSUMO = Path(os.getenv("PBI_ARCHIVO_INSUMO", r"C:\DataOps_PowerBI\Data\insumo_diario.csv"))
NOMBRE_TABLA_PBI = os.getenv("PBI_TABLA", "saldos_diarios")
# Cambiar a True (o definir env PBI_UNATTENDED=true) en servidor/Task Scheduler para no colgarse esperando navegador
MODO_DESATENDIDO = os.getenv("PBI_UNATTENDED", "false").lower() == "true"
COLUMNAS_REQUERIDAS = ["Cuenta", "Saldo_Total", "Saldo_Disponible", "Fecha_Proceso"]

# =============================================================================
# 1. AUTENTICACIÓN CON MSAL
# =============================================================================
# Client ID público oficial de la aplicación cliente de Microsoft Power BI
client_id = "ea0616ba-638b-4df5-95b9-636659ae5121"
authority = "https://login.microsoftonline.com/organizations"
scopes = ["https://analysis.windows.net/powerbi/api/.default"]
correo_usuario = os.getenv("PBI_CORREO_USUARIO", "tu.correo@tuempresa.com")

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

app = msal.PublicClientApplication(
    client_id, authority=authority, token_cache=cache
)

# Intentar obtener de forma silenciosa desde el token_cache.bin
cuentas = app.get_accounts(username=correo_usuario)
result = None
if cuentas:
    result = app.acquire_token_silent(scopes=scopes, account=cuentas[0])

# Si expiró o no existe, abrirá navegador brevemente (salvo en modo desatendido)
if not result:
    if MODO_DESATENDIDO:
        msg_exp = "Sesión MSAL expirada o inexistente en modo desatendido. Se requiere reautenticación manual."
        print(f"❌ {msg_exp}")
        notificar_error(
            titulo="Sesión MSAL Expirada en Power BI",
            mensaje=msg_exp,
            detalle_error="Ejecuta el script manualmente una vez para renovar token_cache.bin.",
            proceso="valida_data.py",
            datos_adicionales={"Usuario": correo_usuario}
        )
        sys.exit(1)
    print("Iniciando sesión interactiva...")
    result = app.acquire_token_interactive(scopes=scopes, prompt="select_account")

if "access_token" in result:
    token_acceso = result["access_token"]
    print("✅ ¡Token obtenido con éxito desde tu sesión activa!")
else:
    error_desc = result.get("error_description", "Error desconocido de autenticación")
    print(f"❌ Error de autenticación: {error_desc}")
    notificar_error(
        titulo="Fallo de Autenticación en Power BI",
        mensaje="No fue posible obtener el token de acceso para la cuenta.",
        detalle_error=error_desc,
        proceso="valida_data.py",
        datos_adicionales={"Usuario": correo_usuario}
    )
    sys.exit(1)


# =============================================================================
# 2. CONFIGURACIÓN DEL DATASET Y ENDPOINT executeQueries
# =============================================================================
# Si tu dataset está en "Mi área de trabajo" (My Workspace), deja workspace_id = None
# Si está en un Workspace grupal/compartido, pon el GUID del workspace
workspace_id = os.getenv("PBI_WORKSPACE_ID") or None
dataset_id = os.getenv("PBI_DATASET_ID", "TU_DATASET_ID_AQUI")

if workspace_id:
    url_api = f"https://api.powerbi.com/v1.0/myorg/groups/{workspace_id}/datasets/{dataset_id}/executeQueries"
else:
    url_api = f"https://api.powerbi.com/v1.0/myorg/datasets/{dataset_id}/executeQueries"

headers = {
    "Authorization": f"Bearer {token_acceso}",
    "Content-Type": "application/json",
}

# =============================================================================
# 3. DEFINICIÓN DE CONSULTAS DAX
# =============================================================================
# Se seleccionan únicamente las columnas necesarias para optimizar el payload
# y evitar el límite de 15 MB de la API REST de Power BI.
consultas = {
    "Tabla_Completa": f"""
        EVALUATE
        SELECTCOLUMNS(
            '{NOMBRE_TABLA_PBI}',
            "Cuenta", '{NOMBRE_TABLA_PBI}'[Cuenta],
            "Saldo_Total", '{NOMBRE_TABLA_PBI}'[Saldo_Total],
            "Saldo_Disponible", '{NOMBRE_TABLA_PBI}'[Saldo_Disponible],
            "Fecha_Proceso", '{NOMBRE_TABLA_PBI}'[Fecha_Proceso]
        )
    """
}

# =============================================================================
# 4. EJECUCIÓN DE CONSULTAS DAX Y CONVERSIÓN A PANDAS
# =============================================================================
dfs = {}

with requests.Session() as session:
    session.headers.update(headers)

    for nombre_query, dax_query in consultas.items():
        print(f"📥 Consultando: '{nombre_query}'...")
        cuerpo_dax = {"queries": [{"query": dax_query.strip()}]}

        try:
            response = session.post(url_api, json=cuerpo_dax, timeout=120)
        except Exception as ex:
            print(f"❌ Error de conexión en query '{nombre_query}': {ex}")
            continue

        if response.status_code != 200:
            print(f"❌ Error HTTP en query '{nombre_query}': {response.status_code} - {response.text}")
            continue

        json_data = response.json()
        resultados = json_data.get("results", [{}])[0]

        if "error" in resultados:
            print(f"⚠️ Error en DAX '{nombre_query}': {resultados['error']}")
            continue

        tablas = resultados.get("tables", [])
        if tablas and "rows" in tablas[0]:
            df = pd.DataFrame(tablas[0]["rows"])
            # Limpiar nombres de columnas ('Tabla[Columna]' o '[Valor]' -> 'Columna' o 'Valor')
            df.columns = [
                col.split("[")[-1].replace("]", "") if "[" in col else col
                for col in df.columns
            ]
            dfs[nombre_query] = df
            print(f"✅ '{nombre_query}': {len(df):,} fila(s) obtenida(s).")
        else:
            dfs[nombre_query] = pd.DataFrame()
            print(f"ℹ️ '{nombre_query}': Consulta ejecutada, sin filas devueltas.")


# =============================================================================
# 5. COMPARACIÓN: TABLA POWER BI VS ARCHIVO FUENTE LOCAL (DATA QUALITY)
# =============================================================================
print("\n" + "=" * 70)
print("🔍 INICIANDO COMPARACIÓN DE DATOS (POWER BI vs ARCHIVO LOCAL)")
print(f"📁 Insumo local: {ARCHIVO_INSUMO}")
print("=" * 70)

if "Tabla_Completa" not in dfs or dfs["Tabla_Completa"].empty:
    print("❌ No se pudo obtener la 'Tabla_Completa' desde Power BI para realizar la comparación.")
    notificar_error(
        titulo="Fallo al Obtener Tabla Completa de Power BI",
        mensaje="La consulta DAX de la tabla completa no devolvió registros o falló.",
        detalle_error="Revisa la consulta DAX 'Tabla_Completa', el nombre de la tabla o los permisos del dataset.",
        proceso="valida_data.py",
        datos_adicionales={"Dataset ID": dataset_id, "Tabla": NOMBRE_TABLA_PBI}
    )
    sys.exit(1)

if not ARCHIVO_INSUMO.exists():
    print(f"❌ El archivo local de insumo no existe: {ARCHIVO_INSUMO}")
    notificar_error(
        titulo="Archivo Insumo No Encontrado",
        mensaje="No se encontró el archivo fuente local para comparar con Power BI.",
        detalle_error=f"Ruta esperada: {ARCHIVO_INSUMO}",
        proceso="valida_data.py",
        datos_adicionales={"Archivo Insumo": str(ARCHIVO_INSUMO)}
    )
    sys.exit(1)


# Cargar archivo CSV local con fallback de encoding (UTF-8 -> cp1252)
def leer_csv_seguro(ruta: Path) -> pd.DataFrame:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return pd.read_csv(ruta, dtype=str, encoding=enc)
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("utf-8", b"", 0, 1, f"No se pudo decodificar {ruta} con encodings estándar")


print("⏳ Leyendo archivo CSV local...")
df_csv = leer_csv_seguro(ARCHIVO_INSUMO)
df_pbi = dfs["Tabla_Completa"].copy()

if len(df_pbi) >= 100_000:
    print("⚠️ ADVERTENCIA: Power BI devolvió >= 100,000 filas; executeQueries puede haber truncado el resultado.")

# 0. Validación de esquema (evitar falsos positivos si falta alguna columna)
faltantes_csv = [c for c in COLUMNAS_REQUERIDAS if c not in df_csv.columns]
faltantes_pbi = [c for c in COLUMNAS_REQUERIDAS if c not in df_pbi.columns]
if faltantes_csv or faltantes_pbi:
    detalle_esquema = f"CSV faltantes: {faltantes_csv} | Power BI faltantes: {faltantes_pbi}"
    print(f"❌ Error de esquema: {detalle_esquema}")
    notificar_error(
        titulo="Error de Esquema en Validación de Power BI",
        mensaje="Faltan columnas requeridas para ejecutar la comparación.",
        detalle_error=detalle_esquema,
        proceso="valida_data.py",
        datos_adicionales={"Tabla": NOMBRE_TABLA_PBI, "Archivo Insumo": ARCHIVO_INSUMO.name}
    )
    sys.exit(1)


# 1. Normalización de Cuenta para comparación robusta (evitar truncamiento de ceros iniciales, '.0' o 'nan')
def normalizar_cta(serie: pd.Series) -> pd.Series:
    limpia = serie.fillna("").astype(str).str.strip()
    limpia = limpia.str.replace(r"\.0$", "", regex=True)
    return limpia.where(limpia == "", limpia.str.zfill(12))


df_csv["Cuenta_norm"] = normalizar_cta(df_csv["Cuenta"])
df_pbi["Cuenta_norm"] = normalizar_cta(df_pbi["Cuenta"])

nulos_cta_csv = int((df_csv["Cuenta_norm"] == "").sum())
nulos_cta_pbi = int((df_pbi["Cuenta_norm"] == "").sum())

# 2. Validación de número de filas
total_filas_csv = len(df_csv)
total_filas_pbi = len(df_pbi)
filas_coinciden = (total_filas_csv == total_filas_pbi)

# 3. Validación de cuentas únicas con conjuntos matemáticos (excluyendo vacíos)
cuentas_csv = set(df_csv.loc[df_csv["Cuenta_norm"] != "", "Cuenta_norm"])
cuentas_pbi = set(df_pbi.loc[df_pbi["Cuenta_norm"] != "", "Cuenta_norm"])
cuentas_coinciden = (cuentas_csv == cuentas_pbi) and (nulos_cta_csv == nulos_cta_pbi)
cuentas_solo_csv = cuentas_csv - cuentas_pbi
cuentas_solo_pbi = cuentas_pbi - cuentas_csv


# 4. Validación de sumatorias clave (Saldo_Total y Saldo_Disponible) al centavo (< 0.01)
def limpiar_monto(serie: pd.Series) -> pd.Series:
    limpia = serie.astype(str).str.replace("$", "", regex=False).str.replace(",", "", regex=False).str.strip()
    return pd.to_numeric(limpia, errors="coerce").fillna(0.0)


def calcular_suma(df: pd.DataFrame, col_nombre: str) -> float:
    return float(limpiar_monto(df[col_nombre]).sum())


suma_saldo_total_csv = calcular_suma(df_csv, "Saldo_Total")
suma_saldo_total_pbi = calcular_suma(df_pbi, "Saldo_Total")
dif_saldo_total = abs(suma_saldo_total_csv - suma_saldo_total_pbi)
saldo_total_coincide = (dif_saldo_total < 0.01)

suma_disp_csv = calcular_suma(df_csv, "Saldo_Disponible")
suma_disp_pbi = calcular_suma(df_pbi, "Saldo_Disponible")
dif_disp = abs(suma_disp_csv - suma_disp_pbi)
disp_coincide = (dif_disp < 0.01)


# 5. Validación de Fechas máximas (evitar falso positivo cuando ambas son N/A)
def parsear_fechas_mixtas(serie: pd.Series) -> pd.Series:
    s = serie.astype(str).str.split("T").str[0].str.strip()
    # Priorizar formato ISO YYYY-MM-DD y luego DD/MM/YYYY
    parsed_iso = pd.to_datetime(s, format="%Y-%m-%d", errors="coerce")
    parsed_dmy = pd.to_datetime(s, format="%d/%m/%Y", errors="coerce")
    return parsed_iso.fillna(parsed_dmy)


fecha_max_csv = parsear_fechas_mixtas(df_csv["Fecha_Proceso"]).max()
fecha_max_pbi = parsear_fechas_mixtas(df_pbi["Fecha_Proceso"]).max()
str_fecha_max_csv = fecha_max_csv.strftime("%Y-%m-%d") if pd.notnull(fecha_max_csv) else "N/A"
str_fecha_max_pbi = fecha_max_pbi.strftime("%Y-%m-%d") if pd.notnull(fecha_max_pbi) else "N/A"
fechas_coinciden = (
    pd.notnull(fecha_max_csv)
    and pd.notnull(fecha_max_pbi)
    and (str_fecha_max_csv == str_fecha_max_pbi)
)

# Determinar si son iguales globalmente
son_iguales = (
    filas_coinciden and
    cuentas_coinciden and
    saldo_total_coincide and
    disp_coincide and
    fechas_coinciden
)

# Imprimir detalle en consola
print("\n📋 RESULTADOS DE LA COMPARACIÓN:")
print(f" - Filas: Local={total_filas_csv:,} | Power BI={total_filas_pbi:,} -> {'✅ Coinciden' if filas_coinciden else '❌ Diferencia'}")
print(f" - Cuentas únicas: Local={len(cuentas_csv):,} (nulos={nulos_cta_csv}) | Power BI={len(cuentas_pbi):,} (nulos={nulos_cta_pbi}) -> {'✅ Coinciden' if cuentas_coinciden else '❌ Diferencia'}")
print(f" - Suma Saldo_Total: Local=${suma_saldo_total_csv:,.2f} | PBI=${suma_saldo_total_pbi:,.2f} (Dif: ${dif_saldo_total:,.2f}) -> {'✅ Coinciden' if saldo_total_coincide else '❌ Diferencia'}")
if not saldo_total_coincide:
    m_csv = df_csv.assign(_m=limpiar_monto(df_csv["Saldo_Total"])).groupby("Cuenta_norm")["_m"].sum()
    m_pbi = df_pbi.assign(_m=limpiar_monto(df_pbi["Saldo_Total"])).groupby("Cuenta_norm")["_m"].sum()
    comp_m = pd.concat([m_csv.rename("Local"), m_pbi.rename("PBI")], axis=1).fillna(0.0)
    comp_m["Dif"] = comp_m["Local"] - comp_m["PBI"]
    difs_m = comp_m[comp_m["Dif"].abs() >= 0.01].head(3)
    print(f"   Muestra de cuentas con diferencia en Saldo_Total:\n{difs_m.to_string()}")
print(f" - Suma Saldo_Disponible: Local=${suma_disp_csv:,.2f} | PBI=${suma_disp_pbi:,.2f} (Dif: ${dif_disp:,.2f}) -> {'✅ Coinciden' if disp_coincide else '❌ Diferencia'}")
print(f" - Fecha Máxima (Fecha_Proceso): Local={str_fecha_max_csv} | Power BI={str_fecha_max_pbi} -> {'✅ Coinciden' if fechas_coinciden else '❌ Diferencia'}")

# =============================================================================
# 6. ENVÍO DE NOTIFICACIONES A TEAMS
# =============================================================================
if son_iguales:
    print("\n🎉 ¡TODO ESTÁ BIEN! Ambas tablas son exactamente iguales.")
    notificar_exito(
        titulo="Validación Exitosa: Datos Idénticos en Power BI ✅",
        mensaje="Se ha verificado la tabla del dataset en Power BI contra el archivo fuente local y los datos son 100% idénticos.",
        proceso="valida_data.py",
        datos_adicionales={
            "Tabla Validada": NOMBRE_TABLA_PBI,
            "Archivo Local": ARCHIVO_INSUMO.name,
            "Total Filas": f"{total_filas_pbi:,}",
            "Cuentas Únicas": f"{len(cuentas_pbi):,}",
            "Saldo Total": f"${suma_saldo_total_pbi:,.2f}",
            "Fecha Máxima": str_fecha_max_pbi,
            "Estado": "100% Coincidente"
        }
    )
else:
    print("\n⚠️ SE ENCONTRARON DIFERENCIAS entre el archivo local y Power BI.")
    discrepancias = []
    if not filas_coinciden:
        discrepancias.append(f"• Filas: Local tiene {total_filas_csv:,} filas vs Power BI con {total_filas_pbi:,} filas (Diferencia: {abs(total_filas_pbi - total_filas_csv):,}).")
    if not cuentas_coinciden:
        discrepancias.append(f"• Cuentas Únicas: Local={len(cuentas_csv):,} vs PBI={len(cuentas_pbi):,}.")
        if cuentas_solo_csv:
            discrepancias.append(f"  - Cuentas solo en Local ({len(cuentas_solo_csv)}): {list(cuentas_solo_csv)[:5]}")
        if cuentas_solo_pbi:
            discrepancias.append(f"  - Cuentas solo en Power BI ({len(cuentas_solo_pbi)}): {list(cuentas_solo_pbi)[:5]}")
    if not saldo_total_coincide:
        discrepancias.append(f"• Suma Saldo_Total: Local=${suma_saldo_total_csv:,.2f} vs PBI=${suma_saldo_total_pbi:,.2f} (Dif: ${dif_saldo_total:,.2f}).")
    if not disp_coincide:
        discrepancias.append(f"• Suma Saldo_Disponible: Local=${suma_disp_csv:,.2f} vs PBI=${suma_disp_pbi:,.2f} (Dif: ${dif_disp:,.2f}).")
    if not fechas_coinciden:
        discrepancias.append(f"• Fecha Máxima: Local={str_fecha_max_csv} vs PBI={str_fecha_max_pbi}.")

    detalle_str = "\n".join(discrepancias)

    notificar_advertencia(
        titulo="Diferencias Detectadas en Power BI ⚠️",
        mensaje="Se detectaron discrepancias entre el archivo insumo local y el dataset en Power BI Service.",
        detalle_error=detalle_str,
        proceso="valida_data.py",
        datos_adicionales={
            "Tabla Validada": NOMBRE_TABLA_PBI,
            "Archivo Insumo": ARCHIVO_INSUMO.name,
            "Filas Local": f"{total_filas_csv:,}",
            "Filas Power BI": f"{total_filas_pbi:,}",
            "Estado": "Discrepancias detectadas"
        }
    )

print("=" * 70)

if not son_iguales:
    sys.exit(1)
