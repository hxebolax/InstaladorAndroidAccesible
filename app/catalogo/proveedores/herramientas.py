"""Platform-Tools (adb y fastboot) y Google USB Driver desde el repositorio oficial de Google.

El repositorio XML de Google publica la versión, el tamaño, la URL y el SHA-1
de cada paquete. Se descarga por HTTPS de dl.google.com y se comprueba ese
SHA-1; además se guarda el SHA-256 local como huella de la copia congelada.
"""

from __future__ import annotations

import builtins
import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from app.catalogo.modelos import Artefacto
from app.catalogo.proveedores.comun import ProveedorNoDisponible, hash_valido, obtener_texto

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


URL_REPOSITORIO = "https://dl.google.com/android/repository/repository2-3.xml"
URL_COMPLEMENTOS = "https://dl.google.com/android/repository/addon2-1.xml"
BASE_DESCARGA = "https://dl.google.com/android/repository/"


@dataclass
class PaqueteSdk:
	"""Un paquete del repositorio de Google."""

	ruta: str
	version: str
	artefacto: Artefacto


def _sin_espacio(etiqueta: str) -> str:
	return etiqueta.rsplit("}", 1)[-1]


def analizar_repositorio(xml: str, ruta_paquete: str, sistema: str = "windows") -> PaqueteSdk:
	"""Busca ``remotePackage[@path=ruta_paquete]`` y su archivo para ``sistema``."""
	try:
		raiz = ET.fromstring(xml)
	except ET.ParseError as error:
		raise ProveedorNoDisponible("Google", _("el repositorio no es XML válido")) from error
	for paquete in raiz.iter():
		if _sin_espacio(paquete.tag) != "remotePackage" or paquete.get("path") != ruta_paquete:
			continue
		revision = next((h for h in paquete if _sin_espacio(h.tag) == "revision"), None)
		partes = []
		if revision is not None:
			for nombre in ("major", "minor", "micro"):
				nodo = next((h for h in revision if _sin_espacio(h.tag) == nombre), None)
				if nodo is not None and nodo.text:
					partes.append(nodo.text.strip())
		version = ".".join(partes) or "?"
		for archivo in paquete.iter():
			if _sin_espacio(archivo.tag) != "archive":
				continue
			host = next((h.text for h in archivo.iter() if _sin_espacio(h.tag) == "host-os"), None)
			if host and host != sistema:
				continue
			completo = next((h for h in archivo.iter() if _sin_espacio(h.tag) == "complete"), None)
			if completo is None:
				continue
			datos = {_sin_espacio(h.tag): h for h in completo}
			url = (datos["url"].text or "").strip()
			return PaqueteSdk(
				ruta=ruta_paquete,
				version=version,
				artefacto=Artefacto(
					nombre=url.rsplit("/", 1)[-1],
					url=url if url.startswith("https://") else BASE_DESCARGA + url,
					tipo="herramienta",
					tamano=int(datos["size"].text) if "size" in datos else None,
					sha1=hash_valido("sha1", datos["checksum"].text if "checksum" in datos else None),
					origen="dl.google.com",
				),
			)
	raise ProveedorNoDisponible("Google", _("el repositorio no tiene el paquete {ruta}").format(ruta=ruta_paquete))


def platform_tools() -> PaqueteSdk:
	"""Versión vigente de Platform-Tools para Windows."""
	return analizar_repositorio(obtener_texto(URL_REPOSITORIO, "Google Platform-Tools"), "platform-tools")


def controlador_usb_google() -> PaqueteSdk:
	"""Google USB Driver (pensado para dispositivos Google; no es universal)."""
	return analizar_repositorio(obtener_texto(URL_COMPLEMENTOS, "Google USB Driver"), "extras;google;usb_driver")
