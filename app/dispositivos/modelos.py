"""Modelo de un teléfono detectado y de su identidad.

«Desconocido» es un valor de primera clase: una propiedad que no se pudo
leer NO es «falso» ni «compatible». Las funciones que deciden algo con estos
datos deben tratar ``None`` como «no se sabe».
"""

from __future__ import annotations

import builtins
from dataclasses import asdict, dataclass, field
from enum import Enum


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


class Modo(str, Enum):
	"""Modo en el que está el teléfono, deducido de varias evidencias."""

	ANDROID = "android"
	ANDROID_SIN_AUTORIZAR = "android_sin_autorizar"
	RECOVERY = "recovery"
	SIDELOAD = "sideload"
	BOOTLOADER = "bootloader"
	FASTBOOTD = "fastbootd"
	RESCATE = "rescate"
	SIN_CONEXION = "sin_conexion"
	EDL = "edl"
	DESCARGA_SAMSUNG = "descarga_samsung"
	SIN_CONTROLADOR = "sin_controlador"
	DESCONOCIDO = "desconocido"

	@property
	def descripcion(self) -> str:
		"""Texto para la persona usuaria."""
		return {
			Modo.ANDROID: _("Android en marcha, depuración autorizada"),
			Modo.ANDROID_SIN_AUTORIZAR: _("Android en marcha, falta autorizar la depuración USB en el teléfono"),
			Modo.RECOVERY: _("Modo recovery"),
			Modo.SIDELOAD: _("Recovery esperando un paquete (sideload)"),
			Modo.BOOTLOADER: _("Bootloader (modo fastboot)"),
			Modo.FASTBOOTD: _("Fastbootd (fastboot en espacio de usuario)"),
			Modo.RESCATE: _("Modo de rescate"),
			Modo.SIN_CONEXION: _("Conectado pero sin respuesta (offline)"),
			Modo.EDL: _("Modo de descarga de emergencia de Qualcomm (EDL 9008)"),
			Modo.DESCARGA_SAMSUNG: _("Modo Download de Samsung"),
			Modo.SIN_CONTROLADOR: _("Windows ve el teléfono pero no tiene un controlador funcional"),
			Modo.DESCONOCIDO: _("Modo desconocido"),
		}[self]


# Propiedades que se leen en Android o en recovery (solo lectura).
PROPIEDADES_IDENTIDAD = (
	"ro.product.manufacturer",
	"ro.product.brand",
	"ro.product.model",
	"ro.product.name",
	"ro.product.device",
	"ro.product.vendor.device",
	"ro.product.system.device",
	"ro.build.product",
	"ro.boot.hardware",
	"ro.build.fingerprint",
	"ro.build.version.release",
	"ro.build.version.sdk",
	"ro.build.version.security_patch",
	"ro.build.display.id",
	"ro.lineage.version",
	"ro.modversion",
	"gsm.version.baseband",
	"ro.boot.slot_suffix",
	"ro.boot.flash.locked",
	"ro.boot.verifiedbootstate",
	"ro.product.cpu.abi",
	"ro.serialno",
	"ro.twrp.version",
	"ro.orangefox.version",
	"ro.bootloader",
	"ro.product.locale",
	"persist.sys.locale",
)

# Variables de fastboot de solo lectura.
VARIABLES_FASTBOOT = (
	"product",
	"serialno",
	"unlocked",
	"secure",
	"current-slot",
	"slot-count",
	"is-userspace",
	"max-download-size",
	"version-bootloader",
	"version-baseband",
)


@dataclass
class Dispositivo:
	"""Un teléfono tal como lo ve la aplicación en un momento dado."""

	serial: str
	modo: Modo
	transporte: str = "usb"
	puerto_usb: str = ""
	propiedades: dict[str, str] = field(default_factory=dict)
	variables_fastboot: dict[str, str | None] = field(default_factory=dict)
	bateria: int | None = None
	recovery: str | None = None
	identificadores_hardware: list[str] = field(default_factory=list)
	avisos: list[str] = field(default_factory=list)

	# ── Identidad ──────────────────────────────────────────────────────────

	@property
	def codename(self) -> str | None:
		"""Nombre en clave (``enchilada``), de la fuente más fiable disponible."""
		for clave in ("ro.product.vendor.device", "ro.product.device", "ro.build.product", "ro.product.system.device"):
			valor = self.propiedades.get(clave, "").strip()
			if valor:
				return valor
		producto = (self.variables_fastboot.get("product") or "").strip()
		return producto or None

	@property
	def fabricante(self) -> str | None:
		"""Fabricante (``OnePlus``) o ``None``."""
		return self.propiedades.get("ro.product.manufacturer") or self.propiedades.get("ro.product.brand") or None

	@property
	def modelo(self) -> str | None:
		"""Número de modelo (``ONEPLUS A6003``) o ``None``."""
		return self.propiedades.get("ro.product.model") or None

	@property
	def version_android(self) -> str | None:
		"""Versión de Android instalada o ``None``."""
		return self.propiedades.get("ro.build.version.release") or None

	@property
	def ranura(self) -> str | None:
		"""Ranura activa (``a``/``b``) o ``None`` si no es A/B o no se sabe."""
		sufijo = self.propiedades.get("ro.boot.slot_suffix", "").lstrip("_")
		if sufijo:
			return sufijo
		return (self.variables_fastboot.get("current-slot") or None) if self.variables_fastboot else None

	@property
	def desbloqueado(self) -> bool | None:
		"""``True``/``False`` si se sabe con certeza; ``None`` si no."""
		valor = (self.variables_fastboot.get("unlocked") or "").lower()
		if valor in ("yes", "true", "1"):
			return True
		if valor in ("no", "false", "0"):
			return False
		bloqueado = self.propiedades.get("ro.boot.flash.locked")
		if bloqueado == "0":
			return True
		if bloqueado == "1":
			return False
		estado = self.propiedades.get("ro.boot.verifiedbootstate")
		if estado == "orange":
			return True
		if estado in ("green", "yellow"):
			return False
		return None

	@property
	def nombre_visible(self) -> str:
		"""Texto corto para listas: «OnePlus ONEPLUS A6003 (enchilada)»."""
		partes = [p for p in (self.fabricante, self.modelo) if p]
		texto = " ".join(partes) if partes else _("Teléfono sin identificar")
		if self.codename:
			texto += f" ({self.codename})"
		return texto

	def huella_identidad(self) -> dict[str, str | None]:
		"""Lo que debe coincidir tras un reinicio para aceptar que es el mismo teléfono."""
		return {
			"codename": self.codename,
			"serial": self.serial,
			"serialno": self.propiedades.get("ro.serialno") or self.variables_fastboot.get("serialno"),
			"puerto_usb": self.puerto_usb or None,
		}

	def a_diccionario(self) -> dict:
		"""Para guardar en la sesión."""
		datos = asdict(self)
		datos["modo"] = self.modo.value
		return datos
