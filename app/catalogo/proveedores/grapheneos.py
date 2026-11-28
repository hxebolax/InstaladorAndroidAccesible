"""Proveedor de GrapheneOS: versión vigente del canal estable e imagen firmada.

Formatos comprobados el 28-11-2026:

- ``https://releases.grapheneos.org/<codename>-stable`` → una línea:
  ``<versión> <marca de tiempo> <codename> <canal>``.
- Imagen: ``<codename>-install-<versión>.zip`` y su firma ``.zip.sig``
  (SSHSIG Ed25519, espacio de nombres «factory images»).
"""

from __future__ import annotations

import builtins

from app.catalogo.modelos import Artefacto, Cualificacion, OpcionRom
from app.catalogo.proveedores.comun import ProveedorNoDisponible, ahora_iso, fecha_desde_epoch, obtener_texto

BASE = "https://releases.grapheneos.org/"


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


def analizar_canal(texto: str, codename: str) -> tuple[str, str | None]:
	"""(versión, fecha) de la línea del canal, comprobando que es de ese teléfono."""
	partes = texto.split()
	if len(partes) < 3 or not partes[0].isdigit() or partes[2] != codename:
		raise ProveedorNoDisponible("GrapheneOS", _("respuesta del canal inesperada"))
	return partes[0], fecha_desde_epoch(partes[1])


def grapheneos(codename: str, canal: str = "stable") -> list[OpcionRom]:
	"""La versión vigente de GrapheneOS para el Pixel ``codename``."""
	from app.catalogo import recetas

	ficha = recetas.grapheneos_de(codename)
	if ficha is None:
		raise ProveedorNoDisponible("GrapheneOS", _("este teléfono no está en la lista de GrapheneOS"))
	version, fecha = analizar_canal(obtener_texto(f"{BASE}{codename}-{canal}", "GrapheneOS"), codename)
	nombre = f"{codename}-install-{version}.zip"
	tamano = None
	try:
		from app.core import red

		cabecera = red.sesion_de_hilo().head(BASE + nombre, timeout=30, allow_redirects=True)
		if cabecera.ok and cabecera.headers.get("Content-Length", "").isdigit():
			tamano = int(cabecera.headers["Content-Length"])
	except Exception:  # noqa: BLE001 - el tamaño es informativo; la firma es lo que cuenta
		tamano = None
	artefacto = Artefacto(
		nombre=nombre,
		url=BASE + nombre,
		tipo="rom",
		tamano=tamano,
		origen="releases.grapheneos.org",
		fecha=fecha,
		firma_url=BASE + nombre + ".sig",
		firma_tipo="sshsig-grapheneos",
	)
	notas = [
		_("Sistema centrado en la privacidad y la seguridad, sin servicios de Google (se pueden añadir después en un entorno aislado desde su tienda)."),
		_("Se instala por completo desde el PC con fastboot; no usa recovery. La imagen se comprueba con la firma oficial de GrapheneOS."),
		_("Incluye TalkBack y el atajo de las teclas de volumen en el asistente, pero su voz es solo en inglés de Estados Unidos: el asistente hablará en inglés."),
		_("Para tener voz en español, al terminar el asistente active la depuración USB y use Herramientas, Gestor del teléfono, para instalar eSpeak NG o RHVoice."),
		_("Se recomienda volver a bloquear el bootloader al terminar (otra confirmación con los botones)."),
	]
	notas.extend(_(a) for a in ficha.get("avisos", []))
	return [
		OpcionRom(
			id=f"grapheneos-{codename}-{version}",
			proyecto="GrapheneOS",
			codename=codename,
			version=version,
			android="?",  # GrapheneOS no publica la versión de Android en sus metadatos
			fecha=fecha,
			parche=None,
			canal=canal,
			artefactos=[artefacto],
			receta="grapheneos_fastboot",
			cualificacion=Cualificacion.DOCUMENTADA,
			recovery_propio=None,
			incluye_gapps=False,
			incluye_lector=True,
			notas=notas,
			fuente=f"{BASE}{codename}-{canal}",
			consultado=ahora_iso(),
		)
	]
