# 📦 Guía 01: Gestor de Descargas y Sincronización de Red (`gestor_descargas.py`)

Módulo reutilizable en Python para la transferencia, descarga y sincronización inteligente de archivos entre **rutas de red compartidas (UNC `\\servidor\...`)** y **almacenamiento local**.

---

## 🚀 Características Principales

- **Copia Atómica Segura (`.part`):** Descarga primero en un archivo temporal `.part`. Solo se renombra al archivo final cuando la copia y la verificación de tamaño concluyen con éxito, evitando archivos corruptos o truncados por caídas de red.
- **Detección de Archivos Bloqueados:** Verifica que el archivo en red no esté siendo escrito o bloqueado por otro proceso antes de intentar leerlo.
- **Ahorro Inteligente de Red (*Smart Skip*):** Si el archivo ya existe localmente con el mismo tamaño exacto en bytes, lo omite automáticamente (a menos que pases `sobrescribir=True`).
- **Validación de Integridad (`MD5` / `SHA256`):** Opción de verificar hash byte a byte entre origen y destino.
- **Preservación de Metadatos (`shutil.copystat`):** Mantiene las fechas originales de modificación del archivo origen (clave para que el Guardián de Insumo de `actualiza_powerbi.py` evalúe la frescura real).
- **Cero Dependencias Externas:** Funciona 100% con la biblioteca estándar de Python.

---

## 📥 Importación en tus Scripts

```python
from gestor_descargas import (
    descargar_archivo,
    descargar_archivos,
    descargar_carpeta,
    descargar_parecidos
)
```

---

## 💡 Casos de Uso con Ejemplos

### 1. Descargar un solo archivo específico

```python
from pathlib import Path
from gestor_descargas import descargar_archivo

resultado = descargar_archivo(
    origen=Path(r"\\servidor-archivos\Compartida\Insumos\insumo_diario.csv"),
    carpeta_destino=Path(r"C:\DataOps_PowerBI\Data"),
    nombre_archivo=None,   # Opcional: renombrar al guardar
    validar_hash=False,    # True para validar integridad MD5 al terminar
    sobrescribir=False,    # False omite si ya existe con igual tamaño
    verbose=True
)

if resultado["completado"] and resultado["valido"]:
    print(f"✅ Listo: {resultado['nombre']} ({resultado['estado']})")
else:
    print(f"❌ Error: {resultado['mensaje']}")
```

### 2. Descargar una lista explícita de archivos

```python
from gestor_descargas import descargar_archivos

archivos = [
    r"\\servidor-archivos\Compartida\catalogos\sucursales.xlsx",
    r"\\servidor-archivos\Compartida\reportes\cartera.csv",
    r"\\servidor-archivos\Compartida\metas\metas_mes.csv"
]

resumen = descargar_archivos(
    archivos=archivos,
    carpeta_destino=r"C:\DataOps_PowerBI\Data",
    sobrescribir=False
)

print(f"Descargados: {len(resumen['descargados'])} | Omitidos: {len(resumen['omitidos'])} | Errores: {len(resumen['errores'])}")
```

### 3. Sincronizar carpeta completa con filtros (o recursivo)

```python
from gestor_descargas import descargar_carpeta

resumen = descargar_carpeta(
    carpeta_origen=r"\\servidor-archivos\Compartida\Reportes_Semanales",
    carpeta_destino=r"C:\DataOps_PowerBI\Data\Semanales",
    patron="*.xlsx",
    extensiones=[".xlsx", ".csv"],
    recursivo=False,
    sobrescribir=False
)
```

### 4. Detección automática de parecidos a partir de un ejemplo

Reemplaza secuencias numéricas/fechas del nombre ejemplo por `*` (por ejemplo, `ventas20260115.csv` -> `ventas*.csv`) y descarga únicamente los archivos faltantes o modificados:

```python
from gestor_descargas import descargar_parecidos

resumen = descargar_parecidos(
    carpeta_origen=r"\\servidor-archivos\Compartida\Historicos",
    carpeta_destino=r"C:\DataOps_PowerBI\Data\Historicos",
    archivo_ejemplo="ventas20260115.csv"
)
```

---

## 📊 Estructura de Retornos

### Por archivo (`descargar_archivo`)

```python
{
    "nombre": "insumo_diario.csv",
    "origen": "\\\\servidor-archivos\\Compartida\\Insumos\\insumo_diario.csv",
    "destino": "C:\\DataOps_PowerBI\\Data\\insumo_diario.csv",
    "estado": "DESCARGADO",   # 'DESCARGADO', 'OMITIDO', 'BLOQUEADO', 'NO_ENCONTRADO', 'ERROR'
    "completado": True,
    "valido": True,
    "tamano_bytes": 1048576,
    "mensaje": "Descargado y validado con éxito."
}
```

### Por lote (`descargar_archivos`, `descargar_carpeta`, `descargar_parecidos`)

```python
{
    "exito": True,
    "total": 5,
    "descargados": ["a.csv"],
    "omitidos": ["b.csv"],
    "errores": [],
    "detalles": [...],
    "bytes_transferidos": 1048576
}
```

---

## 🖥️ Prueba Directa desde Consola

Edita las rutas de ejemplo en el bloque `if __name__ == "__main__":` de `gestor_descargas.py` y ejecuta:

```bash
python gestor_descargas.py
# O pasando un patrón/ejemplo como argumento:
python gestor_descargas.py reporte_diario_20260201.csv
```
