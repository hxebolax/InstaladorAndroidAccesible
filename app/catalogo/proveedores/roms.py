"""Proveedores de ROMs: LineageOS, LineageOS for microG, /e/OS y crDroid.

Cada función recibe el nombre en clave del teléfono y devuelve opciones con
sus artefactos y hashes. Los formatos se comprobaron el 28-11-2026 (ver
``adjuntos/investigacion_2026-11-28/01_descargas_oficiales.md`` en el
material de desarrollo y ``docs/desarrollo/proveedores.md``).
"""

from __future__ import annotations

import builtins
import logging
import re

from app.catalogo.modelos import Artefacto, Cualificacion, OpcionRom
from app.catalogo.proveedores.comun import (
	ProveedorNoDisponible,
	ahora_iso,
	fecha_desde_epoch,
	hash_valido,
	leer_suma,
	obtener_json,
	obtener_texto,
)

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


# Versión de LineageOS → versión de Android (wiki de LineageOS, página de GApps).
ANDROID_DE_LINEAGE = {"18.1": "11", "19.1": "12L", "20": "13", "21": "14", "22.1": "15", "22.2": "15", "23.0": "16", "23.1": "16", "23.2": "16", "24.0": "17"}


def android_de_lineage(version: str) -> str:
	"""«22.2» → «15»; si no se conoce, la propia versión (se avisa en la descripción)."""
	if version in ANDROID_DE_LINEAGE:
		return ANDROID_DE_LINEAGE[version]
	mayor = version.split(".")[0]
	return {"18": "11", "19": "12L", "20": "13", "21": "14", "22": "15", "23": "16", "24": "17"}.get(mayor, "?")


# ── LineageOS oficial ────────────────────────────────────────────────────────

URL_LINEAGE_BUILDS = "https://download.lineageos.org/api/v2/devices/{codename}/builds"
URL_LINEAGE_DISPOSITIVO = "https://download.lineageos.org/api/v2/devices/{codename}"
URL_LINEAGE_OEMS = "https://download.lineageos.org/api/v2/oems"

_TIPOS_LINEAGE = {
	"boot.img": "boot",
	"dtbo.img": "dtbo",
	"dtb.img": "dtb",
	"vbmeta.img": "vbmeta",
	"recovery.img": "recovery",
	"vendor_boot.img": "vendor_boot",
	"vendor_kernel_boot.img": "vendor_kernel_boot",
	"init_boot.img": "init_boot",
	"super_empty.img": "super_empty",
}


def lineageos(codename: str, maximo: int = 3) -> list[OpcionRom]:
	"""Builds oficiales de LineageOS con todos sus archivos (ZIP, boot, dtbo...)."""
	datos = obtener_json(URL_LINEAGE_BUILDS.format(codename=codename), "LineageOS")
	if not isinstance(datos, list):
		raise ProveedorNoDisponible("LineageOS", _("formato inesperado"))
	opciones = []
	consultado = ahora_iso()
	for build in datos[:maximo]:
		artefactos = []
		parche = None
		for archivo in build.get("files", []):
			nombre = str(archivo.get("filename", ""))
			if nombre.endswith(".zip"):
				tipo = "rom"
				parche = archivo.get("os_patch_level") or parche
			elif nombre in _TIPOS_LINEAGE:
				tipo = _TIPOS_LINEAGE[nombre]
			else:
				continue
			artefactos.append(
				Artefacto(
					nombre=nombre,
					url=str(archivo.get("url", "")),
					tipo=tipo,
					tamano=archivo.get("size"),
					sha256=hash_valido("sha256", archivo.get("sha256")),
					sha1=hash_valido("sha1", archivo.get("sha1")),
					origen="download.lineageos.org",
					fecha=build.get("date"),
				)
			)
		if not any(a.tipo == "rom" for a in artefactos):
			continue
		version = str(build.get("version", "?"))
		opciones.append(
			OpcionRom(
				id=f"lineageos-{codename}-{build.get('date')}",
				proyecto="LineageOS",
				codename=codename,
				version=version,
				android=android_de_lineage(version),
				fecha=build.get("date"),
				parche=parche,
				canal=str(build.get("type", "nightly")),
				artefactos=artefactos,
				receta="lineage_recovery",
				cualificacion=Cualificacion.DOCUMENTADA,
				recovery_propio="boot" if any(a.tipo == "boot" for a in artefactos) else ("recovery" if any(a.tipo == "recovery" for a in artefactos) else None),
				incluye_gapps=False,
				incluye_lector=False,
				notas=[_("ROM oficial de LineageOS. No incluye servicios de Google ni lector de pantalla: elija MindTheGapps para tener TalkBack y voz de Google.")],
				fuente=URL_LINEAGE_BUILDS.format(codename=codename),
				consultado=consultado,
			)
		)
	return opciones


def lineage_dispositivos() -> list[dict]:
	"""Lista oficial de fabricantes y modelos con builds de LineageOS."""
	datos = obtener_json(URL_LINEAGE_OEMS, "LineageOS")
	resultado = []
	for oem in datos if isinstance(datos, list) else []:
		for dispositivo in oem.get("devices", []):
			resultado.append({"oem": oem.get("name"), "codename": dispositivo.get("model"), "nombre": dispositivo.get("name")})
	return resultado


# ── LineageOS for microG ─────────────────────────────────────────────────────

URL_MICROG = "https://download.lineage.microg.org/{codename}/"
_PATRON_MICROG = re.compile(r"^lineage-(?P<version>[\d.]+)-(?P<fecha>\d{8})-microG-(?P<codename>[^-.]+)(?P<resto>-[a-z]+)?\.(?P<ext>zip|img)$")


def lineage_microg(codename: str, maximo: int = 2) -> list[OpcionRom]:
	"""Builds de LineageOS for microG (proyecto distinto con firma propia)."""
	base = URL_MICROG.format(codename=codename)
	listado = obtener_json(base, "LineageOS for microG")
	if not isinstance(listado, list):
		raise ProveedorNoDisponible("LineageOS for microG", _("formato inesperado"))
	nombres = {str(e.get("name")): e for e in listado if not e.get("is_dir")}
	builds: dict[tuple[str, str], list[str]] = {}
	for nombre in nombres:
		coincidencia = _PATRON_MICROG.match(nombre)
		if coincidencia and coincidencia.group("codename") == codename:
			builds.setdefault((coincidencia.group("fecha"), coincidencia.group("version")), []).append(nombre)
	opciones = []
	consultado = ahora_iso()
	for (fecha, version), archivos in sorted(builds.items(), reverse=True)[:maximo]:
		artefactos = []
		for nombre in archivos:
			resto = _PATRON_MICROG.match(nombre).group("resto") or ""
			tipo = {"": "rom", "-boot": "boot", "-dtbo": "dtbo", "-vbmeta": "vbmeta", "-recovery": "recovery"}.get(resto)
			if tipo is None:
				continue
			sha256 = None
			if f"{nombre}.sha256sum" in nombres:
				try:
					sha256 = leer_suma(obtener_texto(base + nombre + ".sha256sum", "LineageOS for microG"), nombre)
				except ProveedorNoDisponible:
					log.warning("No se pudo leer la suma de %s", nombre)
			artefactos.append(
				Artefacto(nombre=nombre, url=base + nombre, tipo=tipo, tamano=nombres[nombre].get("size"), sha256=sha256, origen="download.lineage.microg.org", fecha=f"{fecha[:4]}-{fecha[4:6]}-{fecha[6:]}")
			)
		if not any(a.tipo == "rom" for a in artefactos):
			continue
		opciones.append(
			OpcionRom(
				id=f"microg-{codename}-{fecha}",
				proyecto="LineageOS for microG",
				codename=codename,
				version=version,
				android=android_de_lineage(version),
				fecha=f"{fecha[:4]}-{fecha[4:6]}-{fecha[6:]}",
				parche=None,
				canal="nightly",
				artefactos=artefactos,
				receta="lineage_recovery",
				cualificacion=Cualificacion.DOCUMENTADA,
				recovery_propio="boot" if any(a.tipo == "boot" for a in artefactos) else None,
				incluye_gapps=False,
				incluye_lector=False,
				notas=[
					_("Proyecto separado de LineageOS oficial, con microG en lugar de los servicios de Google."),
					_("No incluye lector de pantalla: añada el complemento de TalkBack y la voz eSpeak NG. No mezcle con GApps."),
				],
				fuente=base,
				consultado=consultado,
			)
		)
	return opciones


# ── /e/OS ────────────────────────────────────────────────────────────────────

URL_EOS = "https://images.ecloud.global/api/v2/devices/{codename}/downloads?type={canal}"


def eos(codename: str, canal: str = "community", maximo: int = 2) -> list[OpcionRom]:
	"""Builds de /e/OS (receta propia; su recovery viene en un ZIP aparte)."""
	datos = obtener_json(URL_EOS.format(codename=codename, canal=canal), "/e/OS")
	builds = datos.get("builds", []) if isinstance(datos, dict) else []
	opciones = []
	consultado = ahora_iso()
	vistos: set[str] = set()
	for build in builds:
		android = str(build.get("android_version") or "?")
		if android in vistos:
			continue  # la más reciente de cada versión de Android
		vistos.add(android)
		artefactos = []
		for archivo in build.get("files", []):
			ftype = archivo.get("ftype")
			tipo = {"OTA": "rom", "recovery-IMG": "recovery_zip"}.get(ftype)
			if not tipo:
				continue
			artefactos.append(
				Artefacto(
					nombre=str(archivo.get("filename")),
					url=str(archivo.get("url")),
					tipo="recovery" if tipo == "recovery_zip" else tipo,
					tamano=archivo.get("size"),
					sha256=hash_valido("sha256", archivo.get("sha256")),
					origen="images.ecloud.global",
					fecha=build.get("date"),
					contenido_zip="recovery" if tipo == "recovery_zip" else None,
				)
			)
		if not any(a.tipo == "rom" for a in artefactos):
			continue
		opciones.append(
			OpcionRom(
				id=f"eos-{codename}-{build.get('display_version')}",
				proyecto="/e/OS",
				codename=codename,
				version=str(build.get("version")),
				android=android,
				fecha=build.get("date"),
				parche=build.get("os_patch_level"),
				canal=canal,
				artefactos=artefactos,
				receta="eos_recovery",
				cualificacion=Cualificacion.DOCUMENTADA,
				recovery_propio="recovery",
				incluye_gapps=False,
				incluye_lector=None,
				notas=[_("Sistema /e/OS con microG. Tiene su propia guía y su propio recovery: no se reutiliza la receta de LineageOS."), _("No vuelva a bloquear el bootloader con /e/OS en este modelo.")],
				fuente=URL_EOS.format(codename=codename, canal=canal),
				consultado=consultado,
			)
		)
		if len(opciones) >= maximo:
			break
	return opciones


# ── crDroid ──────────────────────────────────────────────────────────────────

URL_CRDROID = "https://raw.githubusercontent.com/crdroidandroid/android_vendor_crDroidOTA/{rama}/{codename}.json"
RAMAS_CRDROID = ("17.0", "16.0", "15.0", "14.0")


def crdroid(codename: str) -> list[OpcionRom]:
	"""Última build de crDroid de cada rama de Android publicada para el teléfono."""
	opciones = []
	consultado = ahora_iso()
	for rama in RAMAS_CRDROID:
		try:
			datos = obtener_json(URL_CRDROID.format(rama=rama, codename=codename), "crDroid")
		except ProveedorNoDisponible:
			continue  # la rama no tiene este teléfono (404)
		for build in (datos.get("response") or [])[:1]:
			artefactos = [
				Artefacto(
					nombre=str(build.get("filename")),
					url=str(build.get("download")),
					tipo="rom",
					tamano=build.get("size"),
					sha256=hash_valido("sha256", build.get("sha256")),
					md5=hash_valido("md5", build.get("md5")),
					origen="sourceforge.net (crDroid)",
					fecha=fecha_desde_epoch(build.get("timestamp")),
				)
			]
			arranque = build.get("bootloader") or build.get("recovery")
			if arranque:
				artefactos.append(Artefacto(nombre=f"{codename}-crdroid-boot.img", url=str(arranque), tipo="boot", origen="sourceforge.net (crDroid)"))
			opciones.append(
				OpcionRom(
					id=f"crdroid-{codename}-{build.get('version')}",
					proyecto="crDroid",
					codename=codename,
					version=str(build.get("version")),
					android=rama.split(".")[0],
					fecha=fecha_desde_epoch(build.get("timestamp")),
					parche=None,
					canal=str(build.get("buildtype", "")),
					artefactos=artefactos,
					receta="lineage_recovery",
					cualificacion=Cualificacion.DESCUBIERTA,
					recovery_propio="boot" if arranque else None,
					incluye_gapps=bool(build.get("gapps")) and "included" in str(build.get("gapps")).lower(),
					incluye_lector=None,
					firmware_requerido=None,
					notas=[
						_("ROM de la comunidad crDroid, basada en LineageOS. El boot.img no tiene hash publicado: solo se comprueba su huella local."),
						_("Mantenedor: {nombre}").format(nombre=build.get("maintainer", _("desconocido"))),
					],
					fuente=URL_CRDROID.format(rama=rama, codename=codename),
					consultado=consultado,
				)
			)
	if not opciones:
		raise ProveedorNoDisponible("crDroid", _("no hay builds publicadas para este teléfono"))
	return opciones
