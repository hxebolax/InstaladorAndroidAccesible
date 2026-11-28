"""Localización, descarga y actualización de Platform-Tools (adb y fastboot).

Orden de búsqueda:

1. ``data/tools/platform-tools`` — descargadas o actualizadas desde la
   aplicación (la copia más reciente).
2. ``data/bin/platform-tools`` — las que acompañan a la compilación (las
   prepara ``tools/preparar_binarios.py`` al compilar).

Nunca se usa un adb del ``PATH``: podría ser otra versión u otro programa.
La copia en uso queda «congelada» durante una instalación: la actualización
solo se ofrece cuando no hay ninguna en curso.
"""

from __future__ import annotations

import builtins
import json
import logging
import shutil
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from app.core import paths

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


ARCHIVO_VERSION = "origen.json"
NECESARIOS = ("adb.exe", "fastboot.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll")


@dataclass
class Herramientas:
	"""Rutas de adb y fastboot y su procedencia."""

	carpeta: Path
	adb: Path
	fastboot: Path
	version: str
	origen: str

	def descripcion(self) -> str:
		return _("Platform-Tools {version} ({origen}) en {carpeta}").format(version=self.version, origen=self.origen, carpeta=self.carpeta)


def candidatas() -> list[Path]:
	return [paths.ruta_herramientas() / "platform-tools", paths.ruta_binarios() / "platform-tools"]


def _leer_version(carpeta: Path) -> dict:
	try:
		return json.loads((carpeta / ARCHIVO_VERSION).read_text(encoding="utf-8"))
	except (OSError, ValueError):
		propiedades = carpeta / "source.properties"
		if propiedades.is_file():
			for linea in propiedades.read_text(encoding="utf-8", errors="replace").splitlines():
				if linea.startswith("Pkg.Revision="):
					return {"version": linea.split("=", 1)[1].strip(), "origen": "source.properties"}
	return {}


def completa(carpeta: Path) -> bool:
	return all((carpeta / nombre).is_file() for nombre in NECESARIOS)


def localizar() -> Herramientas | None:
	"""Platform-Tools disponibles (o ``None``)."""
	for carpeta in candidatas():
		if completa(carpeta):
			datos = _leer_version(carpeta)
			origen = _("descargadas por la aplicación") if carpeta.parent == paths.ruta_herramientas() else _("incluidas con el programa")
			return Herramientas(carpeta, carpeta / "adb.exe", carpeta / "fastboot.exe", str(datos.get("version", "?")), origen)
	return None


def instalar_zip(ruta_zip: Path, destino_padre: Path, version: str, sha1: str | None, url: str) -> Path:
	"""Extrae ``platform-tools/`` del ZIP de Google en ``destino_padre`` de forma segura.

	Se extrae a una carpeta temporal y se sustituye la anterior al final:
	nunca queda una copia a medias.
	"""
	destino_padre.mkdir(parents=True, exist_ok=True)
	temporal = destino_padre / "platform-tools.nuevo"
	if temporal.exists():
		shutil.rmtree(temporal)
	with zipfile.ZipFile(ruta_zip) as archivo:
		for info in archivo.infolist():
			ruta = PurePosixPath(info.filename)
			if ruta.is_absolute() or ".." in ruta.parts or not ruta.parts or ruta.parts[0] != "platform-tools":
				continue
			relativa = Path(*ruta.parts[1:]) if len(ruta.parts) > 1 else None
			if relativa is None:
				continue
			salida = temporal / relativa
			if info.is_dir():
				salida.mkdir(parents=True, exist_ok=True)
				continue
			salida.parent.mkdir(parents=True, exist_ok=True)
			with archivo.open(info) as origen, open(salida, "wb") as escrito:
				shutil.copyfileobj(origen, escrito)
	if not completa(temporal):
		shutil.rmtree(temporal, ignore_errors=True)
		raise ValueError(_("El ZIP de Platform-Tools no contiene adb.exe, fastboot.exe y sus DLL."))
	(temporal / ARCHIVO_VERSION).write_text(json.dumps({"version": version, "sha1_publicado": sha1, "url": url}, indent=1), encoding="utf-8")
	final = destino_padre / "platform-tools"
	if final.exists():
		anterior = destino_padre / "platform-tools.anterior"
		if anterior.exists():
			shutil.rmtree(anterior, ignore_errors=True)
		final.rename(anterior)
		shutil.rmtree(anterior, ignore_errors=True)
	temporal.rename(final)
	return final


def descargar_y_instalar(destino_padre: Path | None = None, al_progresar: Callable[[int, int | None], None] | None = None, cancelacion=None) -> Herramientas:
	"""Descarga la versión vigente de Google, comprueba su SHA-1 publicado e instala."""
	from app.catalogo import artefactos
	from app.catalogo.proveedores import herramientas as proveedor

	paquete = proveedor.platform_tools()
	carpeta = artefactos.carpeta_de("herramientas")
	ruta = artefactos.descargar(paquete.artefacto, "herramientas", al_progresar, cancelacion)
	verificacion = artefactos.verificar(ruta, paquete.artefacto)
	if not verificacion.correcto:
		raise ValueError(verificacion.mensaje)
	log.info("Platform-Tools %s descargadas y verificadas (%s) en %s", paquete.version, verificacion.mensaje, carpeta)
	instalar_zip(ruta, destino_padre or paths.ruta_herramientas(), paquete.version, paquete.artefacto.sha1, paquete.artefacto.url)
	herramientas = localizar()
	if herramientas is None:
		raise ValueError(_("No se encuentran las herramientas tras instalarlas."))
	return herramientas
