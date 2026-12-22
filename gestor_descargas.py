"""
=============================================================================
MÓDULO REUTILIZABLE: GESTOR DE DESCARGAS Y COPIAS DE RED / LOCALES
=============================================================================
Diseñado para ser incrustado/importado en cualquier script de Python.
Permite manejar transferencias seguras, atómicas e inteligentes de:
  1. Un solo archivo específico.
  2. Una lista de múltiples archivos.
  3. Archivos coincidentes por patrón dinámico (ej. 'saldos2026*.sas7bdat').
  4. Carpetas completas (planas o recursivas con filtros de extensión).

Características de seguridad y eficiencia:
  - Transferencia atómica con archivos temporales (.part).
  - Detección de archivos en uso o bloqueados en la red.
  - Omitido automático si el archivo ya existe y tiene el mismo tamaño.
  - Verificación de integridad por tamaño y opcionalmente por hash (MD5/SHA256).
  - Preservación de atributos y fechas originales de modificación (copystat).
  - Retorno estructurado con detalles de éxito, omitidos y errores.

EJEMPLO DE USO RÁPIDO:
----------------------
    from gestor_descargas import (
        descargar_archivo,
        descargar_archivos,
        descargar_carpeta,
        descargar_parecidos
    )

    # 1. Un solo archivo
    resultado = descargar_archivo(
        origen=r"\\\\servidor\\red\\reporte.xlsx",
        carpeta_destino=r"C:\\MisProyectos\\Data"
    )

    # 2. Varios archivos
    resultado = descargar_archivos(
        archivos=[r"\\\\servidor\\red\\archivo1.csv", r"\\\\servidor\\red\\archivo2.csv"],
        carpeta_destino=r"C:\\MisProyectos\\Data"
    )

    # 3. Carpeta completa o por extensión
    resultado = descargar_carpeta(
        carpeta_origen=r"\\\\servidor\\red\\Reportes",
        carpeta_destino=r"C:\\MisProyectos\\Data\\Reportes",
        patron="*.sas7bdat"
    )

    # 4. Archivos parecidos a partir de un ejemplo
    resultado = descargar_parecidos(
        carpeta_origen=r"\\\\servidor\\red\\00_Datos_Base",
        carpeta_destino=r"C:\\MisProyectos\\Data",
        archivo_ejemplo="saldos20260915.sas7bdat"
    )
=============================================================================
"""

import os
import re
import sys
import shutil
import hashlib
from pathlib import Path
from typing import Optional, Dict, List, Union, Any, Sequence


# =============================================================================
# CLASE PRINCIPAL
# =============================================================================

class GestorDescargas:
    """
    Controlador de descargas y transferencias seguras entre rutas de red UNC y locales.
    """

    def __init__(
        self,
        buffer_size: int = 1024 * 1024,
        verbose: bool = True
    ):
        """
        :param buffer_size: Tamaño de búfer en bytes para la copia (1 MB por defecto).
        :param verbose: Si es True, imprime progreso y estado en consola.
        """
        self.buffer_size = buffer_size
        self.verbose = verbose

    def _log(self, mensaje: str, end: str = "\n", flush: bool = False):
        if self.verbose:
            print(mensaje, end=end, flush=flush)

    @staticmethod
    def calcular_hash(filepath: Union[str, Path], algoritmo: str = "md5") -> str:
        """
        Calcula el hash de un archivo para validar integridad byte a byte.
        :param filepath: Ruta del archivo.
        :param algoritmo: 'md5' o 'sha256'.
        """
        path = Path(filepath)
        hasher = hashlib.md5() if algoritmo.lower() == "md5" else hashlib.sha256()
        with open(path, "rb") as f:
            while chunk := f.read(1024 * 64):
                hasher.update(chunk)
        return hasher.hexdigest()

    @staticmethod
    def archivo_disponible(filepath: Union[str, Path]) -> bool:
        """
        Verifica si el archivo está accesible y no se encuentra bloqueado
        o siendo modificado por otro proceso / usuario en la red.
        """
        try:
            with open(Path(filepath), "rb") as f:
                f.read(1024)
            return True
        except (IOError, PermissionError, OSError):
            return False

    @staticmethod
    def deducir_patron_de_ejemplo(nombre_ejemplo: str) -> str:
        """
        A partir de un nombre de archivo (ej. 'saldos20260915.sas7bdat'),
        reemplaza números o fechas por '*' para detectar todos los parecidos:
        'saldos*.sas7bdat'.
        """
        nombre_limpio = Path(nombre_ejemplo).name
        if "*" in nombre_limpio or "?" in nombre_limpio:
            return nombre_limpio

        sufijo = Path(nombre_limpio).suffix
        nombre_base = Path(nombre_limpio).stem

        # Reemplazar secuencias de 4 o más dígitos (típico de fechas YYYYMMDD o YYYY)
        patron_base = re.sub(r"\d{4,}", "*", nombre_base)

        # Si no había 4 dígitos juntos, reemplazar cualquier grupo de dígitos
        if "*" not in patron_base:
            patron_base = re.sub(r"\d+", "*", nombre_base)

        # Si aún no tiene comodín, buscar archivos que comiencen igual
        if "*" not in patron_base:
            patron_base = f"{nombre_base}*"

        # Compactar múltiples asteriscos
        patron_base = re.sub(r"\*+", "*", patron_base)

        return f"{patron_base}{sufijo}"

    def descargar_archivo(
        self,
        origen: Union[str, Path],
        carpeta_destino: Union[str, Path],
        nombre_archivo: Optional[str] = None,
        validar_hash: bool = False,
        algoritmo_hash: str = "md5",
        sobrescribir: bool = False
    ) -> Dict[str, Any]:
        """
        Descarga o copia un único archivo hacia la carpeta de destino de forma atómica y segura.

        :param origen: Ruta completa del archivo de origen (ej. UNC en red o local).
        :param carpeta_destino: Directorio local donde se guardará el archivo.
        :param nombre_archivo: (Opcional) Nombre que tendrá el archivo guardado.
        :param validar_hash: Valida el hash MD5/SHA256 entre origen y destino al terminar.
        :param algoritmo_hash: 'md5' o 'sha256'.
        :param sobrescribir: Si es False y el archivo ya existe con igual tamaño, se omite.
        :return: Diccionario con el resultado de la operación.
        """
        ruta_origen = Path(origen)
        carpeta_dest = Path(carpeta_destino)

        nombre_final = nombre_archivo or ruta_origen.name
        archivo_final = carpeta_dest / nombre_final
        archivo_temp = carpeta_dest / f"{nombre_final}.part"

        resultado = {
            "nombre": nombre_final,
            "origen": str(ruta_origen),
            "destino": str(archivo_final),
            "estado": "PENDIENTE",
            "completado": False,
            "valido": False,
            "tamano_bytes": 0,
            "mensaje": ""
        }

        # 1. Asegurar carpeta destino
        try:
            carpeta_dest.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            resultado["estado"] = "ERROR"
            resultado["mensaje"] = f"No se pudo crear la carpeta destino: {e}"
            self._log(f"  [ERROR] {resultado['mensaje']}")
            return resultado

        # 2. Comprobar existencia en origen
        try:
            if not ruta_origen.exists():
                resultado["estado"] = "NO_ENCONTRADO"
                resultado["mensaje"] = "El archivo origen no existe en la ruta indicada."
                self._log(f"  [NO ENCONTRADO] {nombre_final}: {resultado['mensaje']}")
                return resultado
        except Exception as e:
            resultado["estado"] = "ERROR_ACCESO"
            resultado["mensaje"] = f"Error al acceder a la ruta de red: {e}"
            self._log(f"  [ERROR ACCESO] {nombre_final}: {resultado['mensaje']}")
            return resultado

        # 3. Comprobar si está bloqueado o en uso
        if not self.archivo_disponible(ruta_origen):
            resultado["estado"] = "BLOQUEADO"
            resultado["mensaje"] = "El archivo se encuentra bloqueado o en uso por otro proceso."
            self._log(f"  [BLOQUEADO] {nombre_final}: {resultado['mensaje']}")
            return resultado

        try:
            tamano_origen = ruta_origen.stat().st_size
            resultado["tamano_bytes"] = tamano_origen
        except Exception as e:
            resultado["estado"] = "ERROR"
            resultado["mensaje"] = f"No se pudo obtener el tamaño del archivo: {e}"
            self._log(f"  [ERROR] {resultado['mensaje']}")
            return resultado

        # 4. Omitir si ya existe y tiene el mismo tamaño
        if not sobrescribir and archivo_final.exists():
            try:
                if archivo_final.stat().st_size == tamano_origen:
                    resultado["estado"] = "OMITIDO"
                    resultado["completado"] = True
                    resultado["valido"] = True
                    resultado["mensaje"] = "Ya existe localmente con el mismo tamaño (al día)."
                    self._log(f"  [OMITIDO] {nombre_final} ({tamano_origen:,} bytes) ya está al día.")
                    return resultado
            except OSError:
                pass

        self._log(f"  [+] Descargando: {nombre_final} ({tamano_origen:,} bytes)")

        # 5. Transferencia por bloques a archivo temporal .part
        try:
            bytes_copiados = 0
            with open(ruta_origen, "rb") as f_in, open(archivo_temp, "wb") as f_out:
                while True:
                    bloque = f_in.read(self.buffer_size)
                    if not bloque:
                        break
                    f_out.write(bloque)
                    bytes_copiados += len(bloque)

                    if tamano_origen > 0 and self.verbose:
                        pct = (bytes_copiados / tamano_origen) * 100
                        self._log(
                            f"\r      Progreso: {pct:.1f}% ({bytes_copiados:,} / {tamano_origen:,} bytes)",
                            end="",
                            flush=True
                        )

            if self.verbose:
                self._log("")  # Salto de línea al terminar el progreso

            resultado["completado"] = True

            # 6. Validación de tamaño transferido
            tamano_descargado = archivo_temp.stat().st_size
            if tamano_descargado != tamano_origen:
                if archivo_temp.exists():
                    archivo_temp.unlink()
                resultado["estado"] = "ERROR_TAMANO"
                resultado["mensaje"] = f"Tamaño no coincide: Origen={tamano_origen}, Temporal={tamano_descargado}"
                self._log(f"      [FALLO] {resultado['mensaje']}")
                return resultado

            # 7. Validación de Hash (opcional)
            if validar_hash:
                self._log(f"      Validando integridad ({algoritmo_hash.upper()})...", end="", flush=True)
                hash_orig = self.calcular_hash(ruta_origen, algoritmo_hash)
                hash_dest = self.calcular_hash(archivo_temp, algoritmo_hash)
                if hash_orig != hash_dest:
                    if archivo_temp.exists():
                        archivo_temp.unlink()
                    resultado["estado"] = "ERROR_HASH"
                    resultado["mensaje"] = "Hashes no coinciden (posible corrupción en la red)."
                    self._log(f"\r      [FALLO] {resultado['mensaje']}")
                    return resultado
                self._log(f"\r      Integridad {algoritmo_hash.upper()} verificada con éxito.")

            # 8. Reemplazo seguro y preservación de fechas originales
            if archivo_final.exists():
                archivo_final.unlink()
            archivo_temp.rename(archivo_final)
            shutil.copystat(ruta_origen, archivo_final)

            resultado["estado"] = "DESCARGADO"
            resultado["valido"] = True
            resultado["mensaje"] = "Descargado y validado con éxito."
            self._log(f"      [OK] Guardado en: {archivo_final.name}")

        except Exception as e:
            if archivo_temp.exists():
                try:
                    archivo_temp.unlink()
                except Exception:
                    pass
            resultado["estado"] = "ERROR"
            resultado["mensaje"] = f"Excepción durante la copia: {str(e)}"
            self._log(f"\n      [ERROR] {resultado['mensaje']}")

        return resultado

    def descargar_archivos(
        self,
        archivos: Sequence[Union[str, Path]],
        carpeta_destino: Union[str, Path],
        validar_hash: bool = False,
        algoritmo_hash: str = "md5",
        sobrescribir: bool = False
    ) -> Dict[str, Any]:
        """
        Descarga una lista de archivos específicos hacia una carpeta destino.

        :param archivos: Lista de rutas de origen (ej. [Path('//servidor/a.csv'), 'c:/b.csv']).
        :param carpeta_destino: Directorio donde se almacenarán.
        :return: Resumen con estado global, descargados, omitidos y errores.
        """
        resumen = {
            "exito": True,
            "total": len(archivos),
            "descargados": [],
            "omitidos": [],
            "errores": [],
            "detalles": [],
            "bytes_transferidos": 0
        }

        self._log("\n" + "=" * 70)
        self._log(f"DESCARGA DE ARCHIVOS ({len(archivos)} objetivo/s)")
        self._log(f"DESTINO: {carpeta_destino}")
        self._log("=" * 70)

        for item in archivos:
            res = self.descargar_archivo(
                origen=item,
                carpeta_destino=carpeta_destino,
                validar_hash=validar_hash,
                algoritmo_hash=algoritmo_hash,
                sobrescribir=sobrescribir
            )
            resumen["detalles"].append(res)

            if res["estado"] == "DESCARGADO":
                resumen["descargados"].append(res["nombre"])
                resumen["bytes_transferidos"] += res["tamano_bytes"]
            elif res["estado"] == "OMITIDO":
                resumen["omitidos"].append(res["nombre"])
            else:
                resumen["errores"].append(res)
                resumen["exito"] = False

        self._log("-" * 70)
        self._log(
            f"RESUMEN: {len(resumen['descargados'])} descargados, "
            f"{len(resumen['omitidos'])} omitidos (al día), "
            f"{len(resumen['errores'])} errores."
        )
        self._log("-" * 70)
        return resumen

    def descargar_carpeta(
        self,
        carpeta_origen: Union[str, Path],
        carpeta_destino: Union[str, Path],
        patron: str = "*",
        extensiones: Optional[Sequence[str]] = None,
        recursivo: bool = False,
        validar_hash: bool = False,
        algoritmo_hash: str = "md5",
        sobrescribir: bool = False
    ) -> Dict[str, Any]:
        """
        Sincroniza/descarga todos los archivos de una carpeta de red hacia local.

        :param carpeta_origen: Directorio en la red o local origen.
        :param carpeta_destino: Directorio local destino.
        :param patron: Filtro de archivo glob (ej. '*.sas7bdat', 'corte_*.csv').
        :param extensiones: Lista opcional de extensiones permitidas (ej. ['.csv', '.xlsx']).
        :param recursivo: Si es True, explora subcarpetas y mantiene la estructura.
        :return: Resumen estructurado del lote.
        """
        ruta_origen = Path(carpeta_origen)
        carpeta_dest = Path(carpeta_destino)

        resumen = {
            "exito": True,
            "total": 0,
            "descargados": [],
            "omitidos": [],
            "errores": [],
            "detalles": [],
            "bytes_transferidos": 0
        }

        self._log("\n" + "=" * 70)
        self._log("SINCRONIZACIÓN DE CARPETA")
        self._log(f"ORIGEN:  {ruta_origen}")
        self._log(f"DESTINO: {carpeta_dest}")
        self._log(f"PATRÓN:  {patron} | Recursivo: {recursivo}")
        self._log("=" * 70)

        if not ruta_origen.exists() or not ruta_origen.is_dir():
            msg = f"No se pudo acceder al directorio origen: {ruta_origen}"
            self._log(f"[ERROR] {msg}")
            resumen["exito"] = False
            resumen["errores"].append({"mensaje": msg})
            return resumen

        # Búsqueda de archivos
        metodo_busqueda = ruta_origen.rglob if recursivo else ruta_origen.glob
        candidatos = [
            f for f in metodo_busqueda(patron)
            if f.is_file() and not f.name.startswith("~$") and f.suffix.lower() not in [".tmp", ".part"]
        ]

        if extensiones:
            exts_set = {ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in extensiones}
            candidatos = [f for f in candidatos if f.suffix.lower() in exts_set]

        resumen["total"] = len(candidatos)

        if not candidatos:
            self._log("  [AVISO] No se encontraron archivos que coincidan con los criterios.")
            return resumen

        self._log(f"  Archivos encontrados en origen: {len(candidatos)}")

        for archivo in sorted(candidatos, key=lambda x: str(x)):
            # Si es recursivo, determinar la subcarpeta relativa correspondiente
            if recursivo:
                rel_path = archivo.relative_to(ruta_origen).parent
                destino_archivo = carpeta_dest / rel_path
            else:
                destino_archivo = carpeta_dest

            res = self.descargar_archivo(
                origen=archivo,
                carpeta_destino=destino_archivo,
                validar_hash=validar_hash,
                algoritmo_hash=algoritmo_hash,
                sobrescribir=sobrescribir
            )
            resumen["detalles"].append(res)

            if res["estado"] == "DESCARGADO":
                resumen["descargados"].append(res["nombre"])
                resumen["bytes_transferidos"] += res["tamano_bytes"]
            elif res["estado"] == "OMITIDO":
                resumen["omitidos"].append(res["nombre"])
            else:
                resumen["errores"].append(res)
                resumen["exito"] = False

        self._log("-" * 70)
        self._log(
            f"RESUMEN CARPETA: {len(resumen['descargados'])} descargados, "
            f"{len(resumen['omitidos'])} omitidos, "
            f"{len(resumen['errores'])} errores."
        )
        self._log("-" * 70)
        return resumen

    def descargar_parecidos(
        self,
        carpeta_origen: Union[str, Path],
        carpeta_destino: Union[str, Path],
        archivo_ejemplo: str,
        validar_hash: bool = False,
        algoritmo_hash: str = "md5",
        sobrescribir: bool = False
    ) -> Dict[str, Any]:
        """
        Deduce el patrón a partir del archivo de ejemplo (ej. 'saldos2026.sas7bdat' -> 'saldos*.sas7bdat')
        y descarga únicamente los archivos nuevos o que falten localmente.

        :param carpeta_origen: Ruta origen en la red.
        :param carpeta_destino: Carpeta local de destino.
        :param archivo_ejemplo: Nombre o ruta de ejemplo.
        :return: Resumen estructurado del lote.
        """
        patron = self.deducir_patron_de_ejemplo(archivo_ejemplo)
        self._log(f"[PATRÓN DEDUCIDO]: De '{archivo_ejemplo}' -> '{patron}'")

        return self.descargar_carpeta(
            carpeta_origen=carpeta_origen,
            carpeta_destino=carpeta_destino,
            patron=patron,
            recursivo=False,
            validar_hash=validar_hash,
            algoritmo_hash=algoritmo_hash,
            sobrescribir=sobrescribir
        )


# =============================================================================
# FUNCIONES EXPORTABLES DIRECTAS (API RÁPIDA)
# =============================================================================

def descargar_archivo(
    origen: Union[str, Path],
    carpeta_destino: Union[str, Path],
    nombre_archivo: Optional[str] = None,
    validar_hash: bool = False,
    algoritmo_hash: str = "md5",
    sobrescribir: bool = False,
    verbose: bool = True
) -> Dict[str, Any]:
    """
    Descarga un único archivo.
    Función atajo de fácil importación para cualquier script.
    """
    gestor = GestorDescargas(verbose=verbose)
    return gestor.descargar_archivo(
        origen=origen,
        carpeta_destino=carpeta_destino,
        nombre_archivo=nombre_archivo,
        validar_hash=validar_hash,
        algoritmo_hash=algoritmo_hash,
        sobrescribir=sobrescribir
    )


def descargar_archivos(
    archivos: Sequence[Union[str, Path]],
    carpeta_destino: Union[str, Path],
    validar_hash: bool = False,
    algoritmo_hash: str = "md5",
    sobrescribir: bool = False,
    verbose: bool = True
) -> Dict[str, Any]:
    """
    Descarga una lista de archivos específicos.
    """
    gestor = GestorDescargas(verbose=verbose)
    return gestor.descargar_archivos(
        archivos=archivos,
        carpeta_destino=carpeta_destino,
        validar_hash=validar_hash,
        algoritmo_hash=algoritmo_hash,
        sobrescribir=sobrescribir
    )


def descargar_carpeta(
    carpeta_origen: Union[str, Path],
    carpeta_destino: Union[str, Path],
    patron: str = "*",
    extensiones: Optional[Sequence[str]] = None,
    recursivo: bool = False,
    validar_hash: bool = False,
    algoritmo_hash: str = "md5",
    sobrescribir: bool = False,
    verbose: bool = True
) -> Dict[str, Any]:
    """
    Descarga o sincroniza todos los archivos de una carpeta (con filtros y opción recursiva).
    """
    gestor = GestorDescargas(verbose=verbose)
    return gestor.descargar_carpeta(
        carpeta_origen=carpeta_origen,
        carpeta_destino=carpeta_destino,
        patron=patron,
        extensiones=extensiones,
        recursivo=recursivo,
        validar_hash=validar_hash,
        algoritmo_hash=algoritmo_hash,
        sobrescribir=sobrescribir
    )


def descargar_parecidos(
    carpeta_origen: Union[str, Path],
    carpeta_destino: Union[str, Path],
    archivo_ejemplo: str,
    validar_hash: bool = False,
    algoritmo_hash: str = "md5",
    sobrescribir: bool = False,
    verbose: bool = True
) -> Dict[str, Any]:
    """
    Detecta automáticamente el patrón a partir del archivo de ejemplo y descarga los faltantes.
    """
    gestor = GestorDescargas(verbose=verbose)
    return gestor.descargar_parecidos(
        carpeta_origen=carpeta_origen,
        carpeta_destino=carpeta_destino,
        archivo_ejemplo=archivo_ejemplo,
        validar_hash=validar_hash,
        algoritmo_hash=algoritmo_hash,
        sobrescribir=sobrescribir
    )


# =============================================================================
# PRUEBA DIRECTA Y DEMOSTRACIÓN DESDE TERMINAL
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print(" DEMOSTRACIÓN DEL MÓDULO gestor_descargas.py")
    print("=" * 70)

    # Rutas genéricas de ejemplo (reemplazar por las de tu organización)
    ORIGEN_DEFECTO = Path(r"\\servidor-archivos\Compartida\Insumos")
    DESTINO_DEFECTO = Path(r"C:\DataOps_PowerBI\Data")
    EJEMPLO_DEFECTO = "reporte_diario_20260115.csv"

    print("\nModo de ejecución directa:")
    print(f"1. Origen Red:    {ORIGEN_DEFECTO}")
    print(f"2. Destino Local: {DESTINO_DEFECTO}")
    print(f"3. Archivo Base:  {EJEMPLO_DEFECTO}")

    # Si se pasa un argumento por línea de comandos, se toma como archivo de ejemplo
    ejemplo = sys.argv[1].strip() if len(sys.argv) > 1 else EJEMPLO_DEFECTO

    print(f"\nIniciando descarga inteligente con patrón derivado de: '{ejemplo}'...")
    res = descargar_parecidos(
        carpeta_origen=ORIGEN_DEFECTO,
        carpeta_destino=DESTINO_DEFECTO,
        archivo_ejemplo=ejemplo,
        validar_hash=False
    )

    print("\nResultado obtenido:")
    print(f"  - Éxito general: {'✅ SÍ' if res['exito'] else '❌ HUBO ERRORES'}")
    print(f"  - Nuevos descargados: {len(res['descargados'])}")
    print(f"  - Omitidos al día:    {len(res['omitidos'])}")
    print(f"  - Errores:            {len(res['errores'])}")
    print("=" * 70)
