# 🔍 Guía 03: Consultas DAX en la Nube y Auditoría Data Quality (`valida_data.py`)

Un refresco con estado `Completed` en Power BI Service **solo garantiza que no hubo error técnico de ejecución**, no que los datos estén completos o cuadren financieramente.

`valida_data.py` trata tu dataset publicado en la nube como una **base analítica consultable por REST API** mediante el endpoint oficial **`executeQueries`**, descarga los resultados en un `pandas.DataFrame` y los audita contra el CSV fuente local.

---

## ⚙️ Cómo Adaptarlo a tu Propio Dataset

Edita la sección de configuración y la consulta DAX en `valida_data.py` para que coincidan con las columnas reales de tu modelo:

```python
ARCHIVO_INSUMO = Path(os.getenv("PBI_ARCHIVO_INSUMO", r"C:\DataOps_PowerBI\Data\insumo_diario.csv"))
NOMBRE_TABLA_PBI = os.getenv("PBI_TABLA", "saldos_diarios")
COLUMNAS_REQUERIDAS = ["Cuenta", "Saldo_Total", "Saldo_Disponible", "Fecha_Proceso"]
```

Y ajusta la consulta DAX en el diccionario `consultas`:

```python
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
```

### Limpieza automática de encabezados de Power BI

La API `executeQueries` devuelve cada clave JSON con formato `Tabla[Columna]` o `[Columna]`. El script normaliza los nombres en una línea:

```python
df.columns = [
    col.split("[")[-1].replace("]", "") if "[" in col else col
    for col in df.columns
]
```

---

## ⚠️ Límites Importantes de la API `executeQueries`

1. **Límite de 15 MB por respuesta JSON:** Power BI Service rechaza consultas cuya respuesta supere ~15 MB (`DaxByteCountNotSupported`).
   - **Solución:** Nunca hagas `EVALUATE 'MiTablaGigante'`. Usa `SELECTCOLUMNS` pidiendo **únicamente las columnas clave a auditar**, o bien agrega los datos del lado del servidor con `SUMMARIZECOLUMNS`.
2. **Límite de 100,000 filas por tabla devuelta:** Si `len(df_pbi) >= 100_000`, Power BI puede truncar el resultado. El script imprime una advertencia automática en consola si alcanza ese umbral; para tablas de mayor volumen, realiza la conciliación agregando por sucursal, fecha o categoría en DAX con `SUMMARIZECOLUMNS`.

---

## 🛡️ Las Pruebas de Fuego de Calidad de Datos

Antes de certificar el modelo, `valida_data.py` ejecuta estas validaciones en orden:

1. **Lectura tolerante de CSV y Validación de Esquema:**
   - Prueba automáticamente los encodings `utf-8-sig`, `utf-8`, `cp1252` y `latin-1`.
   - Verifica que todas las columnas de `COLUMNAS_REQUERIDAS` existan tanto en el CSV local como en la respuesta de Power BI.
2. **Normalización de Llaves Primarias (`zfill`):**
   - Limpia nulos, espacios y sufijos `.0` generados por inferencia numérica, y rellena con ceros a la izquierda (`zfill(12)`) para evitar falsos positivos entre `"123"` y `"000000000123"`.
3. **Volumen de Filas Exacto:**
   - Compara `len(df_csv) == len(df_pbi)`.
4. **Integridad con Álgebra de Conjuntos (`set()`):**
   - Compara `set(cuentas_csv) == set(cuentas_pbi)` y el conteo de vacíos.
   - Si falta un solo registro, calcula `cuentas_csv - cuentas_pbi` y `cuentas_pbi - cuentas_csv` para listar los IDs exactos huérfanos.
5. **Conciliación Financiera al Centavo (`< 0.01`):**
   - Elimina signos `$` y comas `,`, convierte a numérico y compara las sumatorias totales de `Saldo_Total` y `Saldo_Disponible` exigiendo una diferencia absoluta menor a `$0.01` (tolera ruido de coma flotante sin perdonar diferencias reales).
   - Si hay discrepancia en `Saldo_Total`, muestra en consola una tabla con las primeras cuentas con diferencia (`Local`, `PBI`, `Dif`).
6. **Fecha Máxima (`parsear_fechas_mixtas`):**
   - Soporta formatos mixtos (`YYYY-MM-DD`, timestamps ISO con `T`, y `DD/MM/YYYY`) y exige que ambas fechas máximas sean válidas (no nulas) para evitar falsos positivos `"N/A" == "N/A"`.

---

## 📢 Resultados y Códigos de Salida

- **Si todas las pruebas pasan (`son_iguales == True`):**
  - Envía una **Adaptive Card verde (`SUCCESS`)** a Teams con el total de filas, cuentas únicas, saldo conciliado y fecha máxima.
  - Termina con código `0`.
- **Si alguna prueba falla:**
  - Envía una **Adaptive Card ámbar (`WARNING`)** detallando exactamente qué métrica falló y qué cuentas presentan diferencia.
  - Termina con código `1` (`sys.exit(1)`) para que el orquestador o Task Scheduler registre el incidente.
