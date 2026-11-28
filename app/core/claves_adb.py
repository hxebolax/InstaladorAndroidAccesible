"""Clave ADB propia de la aplicación, guardada en ``data/adb``.

En Windows, adb ignora ``HOME`` y ``ANDROID_USER_HOME`` y usa siempre
``%USERPROFILE%\\.android\\adbkey``. Para que la autorización del teléfono
viaje con la aplicación portable se genera una clave propia con
``adb keygen`` y se entrega al servidor de adb con ``ADB_VENDOR_KEYS``.

La clave PÚBLICA se usa en el paquete «Primer arranque accesible» para que
el teléfono recién instalado confíe en ESTE PC. La privada no sale nunca de
``data/adb`` (ni a registros, ni a la compilación, ni a GitHub).
"""

from __future__ import annotations

import logging
from pathlib import Path

from app.core import paths

log = logging.getLogger(__name__)

NOMBRE_CLAVE = "adbkey"


def ruta_clave_privada() -> Path:
	return paths.ruta_adb_usuario() / NOMBRE_CLAVE


def ruta_clave_publica() -> Path:
	return paths.ruta_adb_usuario() / f"{NOMBRE_CLAVE}.pub"


def existe() -> bool:
	return ruta_clave_privada().is_file() and ruta_clave_publica().is_file()


def asegurar(ejecutor, ruta_adb: Path) -> bool:
	"""Genera la clave si falta (``adb keygen``). Devuelve ``True`` si existe al final."""
	if existe():
		return True
	resultado = ejecutor.ejecutar([str(ruta_adb), "keygen", str(ruta_clave_privada())], tiempo=60)
	if not existe():
		log.error("adb keygen no generó la clave (código %s).", resultado.codigo)
		return False
	log.info("Clave ADB propia generada en data/adb.")
	return True


def clave_publica() -> str | None:
	"""Contenido de ``adbkey.pub`` (una línea), o ``None``."""
	try:
		return ruta_clave_publica().read_text(encoding="utf-8", errors="replace").strip() or None
	except OSError:
		return None


def entorno_adb(puerto: int | None = None) -> dict[str, str]:
	"""Variables de entorno para todas las llamadas a adb.

	``ADB_VENDOR_KEYS`` hace que el servidor ofrezca también nuestra clave;
	``ANDROID_ADB_LOG_PATH`` deja su registro en ``data/logs/adb.log``.

	OJO: ``ANDROID_ADB_LOG_PATH`` es la ruta de un ARCHIVO. Si apunta a una
	carpeta, el servidor de adb no arranca («cannot open ...: Permission
	denied») y no se ve ningún teléfono.
	"""
	entorno = {"ANDROID_ADB_LOG_PATH": str(paths.ruta_registros() / "adb.log")}
	if ruta_clave_privada().is_file():
		entorno["ADB_VENDOR_KEYS"] = str(ruta_clave_privada())
	if puerto:
		entorno["ANDROID_ADB_SERVER_PORT"] = str(puerto)
	return entorno
