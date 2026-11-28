"""Rutas de la aplicación (modo portable): TODO vive en ``data``.

La carpeta ``data`` está junto al programa:

- Desde el código: junto a ``main.py`` (la raíz del proyecto).
- Compilada con cx_Freeze: junto al ``.exe`` (``Path(sys.executable).parent``).

Nunca se escribe en %APPDATA%, %LOCALAPPDATA%, %TEMP% ni en el registro de
Windows: así la aplicación va en un pendrive, se desinstala borrando su
carpeta y la copia de seguridad es copiar una carpeta.

La variable de entorno ``APP_DATA_DIR`` redirige ``data`` a otra carpeta. La
usan las pruebas para no tocar nunca la configuración real del desarrollador.

Este módulo solo usa la biblioteca estándar: lo importa ``main.py`` antes que
nada (incluso antes que wx) para poder registrar un fallo de arranque.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# ¿Se ejecuta la versión compilada con cx_Freeze?
CONGELADA: bool = bool(getattr(sys, "frozen", False))

# Variable de entorno que redirige la carpeta data (pruebas, perfiles aparte).
VARIABLE_DATA = "APP_DATA_DIR"


def ruta_base() -> Path:
	"""Carpeta raíz del programa.

	Compilada: la carpeta del ejecutable. Desde código: la que contiene
	``main.py``, dos niveles por encima de este archivo (``<raíz>/app/core``).
	No se usa ``os.getcwd()``: un acceso directo o el Explorador pueden
	arrancar el programa con otra carpeta de trabajo.
	"""
	if CONGELADA:
		return Path(sys.executable).resolve().parent
	return Path(__file__).resolve().parent.parent.parent


def ruta_datos() -> Path:
	"""Devuelve (y crea si falta) la carpeta ``data``."""
	redireccion = os.environ.get(VARIABLE_DATA, "").strip()
	ruta = Path(redireccion).expanduser().resolve() if redireccion else ruta_base() / "data"
	ruta.mkdir(parents=True, exist_ok=True)
	return ruta


def subcarpeta(nombre: str) -> Path:
	"""Devuelve (y crea si falta) una subcarpeta de ``data``.

	Las carpetas se crean justo antes de usarse para no llenar ``data`` de
	carpetas vacías que luego alguien podría distribuir por error.
	"""
	ruta = ruta_datos() / nombre
	ruta.mkdir(parents=True, exist_ok=True)
	return ruta


# ── Generadas al usar la aplicación (NUNCA se distribuyen) ───────────────────


def ruta_configuracion() -> Path:
	"""Carpeta de configuración (``config.json``)."""
	return subcarpeta("config")


def ruta_registros() -> Path:
	"""Carpeta de registros (logs)."""
	return subcarpeta("logs")


def ruta_temporales() -> Path:
	"""Temporales de la aplicación (por ejemplo, el buzón de la instancia única)."""
	return subcarpeta("temp")


def ruta_descargas() -> Path:
	"""ROMs, recoveries, GApps y herramientas descargadas y verificadas."""
	return subcarpeta("downloads")


def ruta_cache() -> Path:
	"""Respuestas de los proveedores del catálogo (con su fecha de consulta)."""
	return subcarpeta("cache")


def ruta_sesiones() -> Path:
	"""Estado persistente de cada instalación (para reanudar sin repetir escrituras)."""
	return subcarpeta("sessions")


def ruta_copias() -> Path:
	"""Copias de seguridad sacadas del teléfono antes de borrar."""
	return subcarpeta("backups")


def ruta_adb_usuario() -> Path:
	"""Carpeta de claves de ADB de ESTA aplicación (``ANDROID_USER_HOME``).

	Así la clave con la que el teléfono autoriza al PC vive en ``data`` y no en
	el perfil de Windows. Nunca se distribuye ni se registra su contenido.
	"""
	return subcarpeta("adb")


def ruta_herramientas() -> Path:
	"""Platform-Tools descargadas por la aplicación (``data/tools``).

	No se distribuyen con el programa: se descargan del canal oficial de Google
	y se verifican con la suma publicada en su repositorio.
	"""
	return subcarpeta("tools")


# ── Recursos que viajan con la distribución ──────────────────────────────────
#
# Se leen SIEMPRE de la carpeta ``data`` junto al programa, aunque
# ``APP_DATA_DIR`` redirija los datos generados (pruebas, perfiles aparte): el
# catálogo revisado, el manual o los iconos son parte del programa.


def ruta_recursos() -> Path:
	"""Carpeta ``data`` del programa (recursos distribuidos, nunca redirigida)."""
	return ruta_base() / "data"


def recurso(nombre: str) -> Path:
	"""Subcarpeta de recursos distribuidos (no se crea: si falta, es un error de instalación)."""
	return ruta_recursos() / nombre


def ruta_documentacion() -> Path:
	"""Manual de usuario, lista de teclas y novedades."""
	return recurso("docs")


def ruta_iconos() -> Path:
	"""Iconos de la aplicación (``app.ico``)."""
	return recurso("icons")


def ruta_sonidos() -> Path:
	"""Sonidos de la interfaz."""
	return recurso("sounds")


def ruta_binarios() -> Path:
	"""Binarios auxiliares que viajan con el programa (``data/bin``)."""
	return recurso("bin")


def ruta_catalogo() -> Path:
	"""Catálogo revisado que viaja con el programa: perfiles, recetas, GApps."""
	return recurso("catalogo")


def ruta_traducciones() -> Path:
	"""Catálogos gettext: ``data/locales/<idioma>/LC_MESSAGES``."""
	return recurso("locales")
