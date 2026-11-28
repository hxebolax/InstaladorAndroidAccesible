"""Proveedores de recoveries: Lineage Recovery (de la build), TWRP y OrangeFox."""

from __future__ import annotations

import builtins
import logging
import re

from app.catalogo.modelos import Artefacto, Cualificacion, OpcionRecovery, OpcionRom
from app.catalogo.proveedores.comun import ProveedorNoDisponible, hash_valido, leer_suma, obtener_json, obtener_texto

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


def recovery_de_rom(rom: OpcionRom, particion: str = "boot") -> OpcionRecovery | None:
	"""El recovery que publica la propia ROM (Lineage Recovery en boot.img, el de /e/OS...)."""
	# La partición del recovery manda (boot, recovery, vendor_boot o init_boot): en
	# los Pixel 6 y posteriores el recovery de LineageOS va en vendor_boot.img.
	artefacto = rom.artefacto(particion) or (rom.artefacto(rom.recovery_propio) if rom.recovery_propio else None)
	if artefacto is None:
		return None
	es_lineage = rom.proyecto.startswith("LineageOS")
	return OpcionRecovery(
		id=f"recovery-{rom.id}",
		tipo="lineage" if es_lineage or rom.proyecto == "crDroid" else "propio_rom",
		nombre=_("Recovery de {proyecto}").format(proyecto=rom.proyecto) if not es_lineage else "Lineage Recovery",
		version=f"{rom.version} ({rom.fecha})",
		codename=rom.codename,
		artefacto=artefacto,
		metodo="flashear_boot" if particion == "boot" else "flashear_recovery",
		automatizable=False,
		cualificacion=rom.cualificacion,
		notas=[
			_("Es el recovery que recomienda la guía oficial de la ROM: coincide con su cifrado y sus particiones."),
			_("Se maneja con los botones del teléfono. La aplicación le dice qué pulsar en cada momento y comprueba por USB que el teléfono llega al estado esperado."),
		],
		fuente=rom.fuente,
	)


# ── TWRP ─────────────────────────────────────────────────────────────────────

URL_TWRP = "https://dl.twrp.me/{codename}/"
_PATRON_TWRP = re.compile(r'href="/(?P<codename>[^/"]+)/(?P<nombre>twrp-(?P<version>[\d.]+(?:_\d+)?-\d+)-[^"]+\.img)\.html"')
_PATRON_FILA = re.compile(r"<em>\s*([\d-]+ [\d:]+ [A-Z]{3})\s*</em>")
HUELLA_GPG_TWRP = "95707D42307C9D41D09BF7091D8597D7891A43DF"


def twrp(codename: str, carpeta: str | None = None) -> list[OpcionRecovery]:
	"""Imágenes oficiales de TWRP; la más reciente primero, con su SHA-256 publicado.

	``carpeta`` es la ``downloadfolder`` de la ficha de TWRP, que no siempre
	coincide con el nombre en clave (sunstone se publica en «moonstone»).
	"""
	carpeta = carpeta or codename
	base = URL_TWRP.format(codename=carpeta)
	html = obtener_texto(base, "TWRP")
	vistos: list[tuple[str, str]] = []
	for coincidencia in _PATRON_TWRP.finditer(html):
		if coincidencia.group("codename") == carpeta and coincidencia.group("nombre") not in [v[0] for v in vistos]:
			vistos.append((coincidencia.group("nombre"), coincidencia.group("version")))
	if not vistos:
		raise ProveedorNoDisponible("TWRP", _("no hay imágenes oficiales para este teléfono"))
	fechas = _PATRON_FILA.findall(html)
	opciones = []
	for indice, (nombre, version) in enumerate(vistos[:2]):
		sha256 = None
		try:
			sha256 = leer_suma(obtener_texto(base + nombre + ".sha256", "TWRP"), nombre)
		except ProveedorNoDisponible:
			log.warning("Sin suma publicada para %s", nombre)
		artefacto = Artefacto(
			nombre=nombre,
			url=base + nombre,
			tipo="recovery",
			sha256=sha256,
			origen="dl.twrp.me",
			fecha=fechas[indice][:10] if indice < len(fechas) else None,
			cabeceras={"Referer": base + nombre + ".html"},
		)
		opciones.append(
			OpcionRecovery(
				id=f"twrp-{codename}-{version}",
				tipo="twrp",
				nombre="TWRP",
				version=version,
				codename=codename,
				artefacto=artefacto,
				metodo="arranque_temporal",
				automatizable=True,
				cualificacion=Cualificacion.DOCUMENTADA,
				notas=[
					_("Se arranca de forma temporal (fastboot boot): no se escribe en el teléfono."),
					_("Permite formatear, instalar por sideload y reiniciar con órdenes ADB, sin tocar la pantalla."),
					_("Imagen de {fecha}: su compatibilidad con ROMs de Android 15 o posterior no está garantizada; la aplicación comprueba cada resultado.").format(
						fecha=artefacto.fecha or _("fecha desconocida")
					),
					_("Firma OpenPGP de TeamWin, huella {huella}.").format(huella=HUELLA_GPG_TWRP),
				],
				fuente=base,
			)
		)
	return opciones


# ── OrangeFox ────────────────────────────────────────────────────────────────

URL_ORANGEFOX_DISPOSITIVO = "https://api.orangefox.download/v3/devices/?codename={codename}"
URL_ORANGEFOX_VERSIONES = "https://api.orangefox.download/v3/releases/?codename={codename}"


def orangefox(codename: str) -> list[OpcionRecovery]:
	"""Versiones de OrangeFox (solo MD5 publicado; se marca si el soporte está abandonado)."""
	dispositivo = obtener_json(URL_ORANGEFOX_DISPOSITIVO.format(codename=codename), "OrangeFox")
	datos = (dispositivo or {}).get("data") or []
	if not datos:
		raise ProveedorNoDisponible("OrangeFox", _("este teléfono no está en OrangeFox"))
	soportado = bool(datos[0].get("supported"))
	versiones = obtener_json(URL_ORANGEFOX_VERSIONES.format(codename=codename), "OrangeFox")
	opciones = []
	for version in ((versiones or {}).get("data") or [])[:2]:
		identificador = version.get("_id")
		artefacto = Artefacto(
			nombre=str(version.get("filename")),
			url=f"https://dl.orangefox.download/{identificador}",
			tipo="recovery",
			tamano=version.get("size"),
			md5=hash_valido("md5", version.get("md5")),
			origen="orangefox.download",
			contenido_zip="recovery.img",
		)
		opciones.append(
			OpcionRecovery(
				id=f"orangefox-{codename}-{version.get('version')}",
				tipo="orangefox",
				nombre="OrangeFox",
				version=f"{version.get('version')} ({version.get('type')})",
				codename=codename,
				artefacto=artefacto,
				metodo="arranque_temporal",
				automatizable=True,
				cualificacion=Cualificacion.DESCUBIERTA,
				notas=[
					_("Derivado de TWRP: admite las mismas órdenes ADB."),
					_("Soporte oficial vigente: {valor}").format(valor=_("sí") if soportado else _("no, abandonado")),
					_("Solo publica MD5: la integridad se comprueba con una suma débil."),
				],
				fuente=URL_ORANGEFOX_VERSIONES.format(codename=codename),
			)
		)
	return opciones
