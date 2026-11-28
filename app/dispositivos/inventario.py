"""Inventario unificado: adb + fastboot + Windows, y correlación tras reinicios.

Reglas (del informe de investigación):

- El modo se deduce de varias evidencias; ``device`` en adb no significa
  «Android terminado de arrancar».
- Los transportes de red y los emuladores se muestran, pero nunca se aceptan
  para flashear.
- Tras cada reinicio se vuelve a enumerar y se exige una coincidencia
  inequívoca con el teléfono elegido. Ante dos candidatos, se pregunta.
"""

from __future__ import annotations

import builtins
import logging
from dataclasses import dataclass
from enum import Enum

from app.dispositivos import pnp
from app.dispositivos.modelos import PROPIEDADES_IDENTIDAD, VARIABLES_FASTBOOT, Dispositivo, Modo
from app.transportes.adb import Adb
from app.transportes.fastboot import Fastboot

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


_MODOS_ADB = {
	"device": Modo.ANDROID,
	"unauthorized": Modo.ANDROID_SIN_AUTORIZAR,
	"authorizing": Modo.ANDROID_SIN_AUTORIZAR,
	"recovery": Modo.RECOVERY,
	"sideload": Modo.SIDELOAD,
	"rescue": Modo.RESCATE,
	"offline": Modo.SIN_CONEXION,
	"bootloader": Modo.BOOTLOADER,
}


def tipo_recovery(propiedades: dict[str, str]) -> str | None:
	"""Identifica el recovery por sus propiedades (o ``None`` si no se sabe)."""
	if propiedades.get("ro.orangefox.version"):
		return "orangefox"
	if propiedades.get("ro.twrp.version"):
		return "twrp"
	if propiedades.get("ro.lineage.version") or propiedades.get("ro.lineage.build.version"):
		return "lineage"
	if propiedades:
		return "otro"
	return None


class Inventario:
	"""Enumera teléfonos y lee su identidad sin escribir nada en ellos."""

	def __init__(self, adb: Adb | None, fastboot: Fastboot | None, ejecutor_pnp=None) -> None:
		self._adb = adb
		self._fastboot = fastboot
		self._ejecutor_pnp = ejecutor_pnp

	def enumerar(self, leer_detalles: bool = True) -> list[Dispositivo]:
		"""Todos los teléfonos visibles ahora mismo."""
		encontrados: list[Dispositivo] = []
		if self._adb is not None:
			for entrada in self._adb.dispositivos():
				modo = _MODOS_ADB.get(entrada.estado, Modo.DESCONOCIDO)
				dispositivo = Dispositivo(
					serial=entrada.serial,
					modo=modo,
					transporte="red" if entrada.es_red else "usb",
					puerto_usb=entrada.atributos.get("usb", ""),
				)
				if entrada.atributos.get("device") and not dispositivo.propiedades:
					dispositivo.propiedades["ro.product.device"] = entrada.atributos["device"]
				if entrada.atributos.get("model"):
					dispositivo.propiedades.setdefault("ro.product.model", entrada.atributos["model"].replace("_", " "))
				if leer_detalles:
					self._leer_detalles_adb(dispositivo)
				encontrados.append(dispositivo)
		if self._fastboot is not None:
			for entrada in self._fastboot.dispositivos():
				dispositivo = Dispositivo(serial=entrada.serial, modo=Modo.BOOTLOADER, puerto_usb=entrada.puerto)
				if leer_detalles:
					dispositivo.variables_fastboot = self._fastboot.variables(entrada.serial, VARIABLES_FASTBOOT)
					if (dispositivo.variables_fastboot.get("is-userspace") or "").lower() == "yes":
						dispositivo.modo = Modo.FASTBOOTD
				encontrados.append(dispositivo)
		if self._ejecutor_pnp is not None and not any(d.transporte == "usb" for d in encontrados):
			encontrados.extend(self._desde_windows())
		return encontrados

	def _leer_detalles_adb(self, dispositivo: Dispositivo) -> None:
		"""Propiedades y batería cuando hay shell (Android o recovery con adb)."""
		if dispositivo.modo not in (Modo.ANDROID, Modo.RECOVERY):
			return
		todas = self._adb.propiedades(dispositivo.serial)
		if todas:
			dispositivo.propiedades.update({k: v for k, v in todas.items() if k in PROPIEDADES_IDENTIDAD})
		if dispositivo.modo == Modo.RECOVERY:
			dispositivo.recovery = tipo_recovery(todas)
		if dispositivo.modo == Modo.ANDROID:
			nivel = self._adb.bateria(dispositivo.serial).get("level")
			if nivel and nivel.isdigit():
				dispositivo.bateria = int(nivel)

	def _desde_windows(self) -> list[Dispositivo]:
		"""Teléfonos que Windows ve pero adb y fastboot no (controlador, EDL)."""
		resultado = []
		for interfaz in pnp.inventario(self._ejecutor_pnp):
			if interfaz.es_edl:
				modo = Modo.EDL
			elif interfaz.es_descarga_samsung:
				modo = Modo.DESCARGA_SAMSUNG
			elif interfaz.sin_controlador:
				modo = Modo.SIN_CONTROLADOR
			else:
				continue
			dispositivo = Dispositivo(serial=interfaz.instancia.rsplit("\\", 1)[-1], modo=modo, transporte="windows")
			dispositivo.identificadores_hardware.append(interfaz.vid_pid)
			dispositivo.avisos.append(interfaz.descripcion())
			resultado.append(dispositivo)
		return resultado


class Coincidencia(str, Enum):
	"""Resultado de comparar el teléfono elegido con uno recién enumerado."""

	MISMO = "mismo"
	PROBABLE = "probable"
	DISTINTO = "distinto"


@dataclass
class ResultadoCorrelacion:
	"""Candidato elegido tras un reinicio, o motivo para preguntar."""

	dispositivo: Dispositivo | None
	certeza: Coincidencia
	motivo: str


def comparar(huella: dict[str, str | None], candidato: Dispositivo) -> Coincidencia:
	"""Compara la huella guardada con un dispositivo.

	- Código de producto distinto (cuando ambos se conocen) → distinto.
	- Mismo serial (adb o fastboot o ``ro.serialno``) → mismo.
	- Solo coincide el puerto USB → probable (hay que confirmarlo).
	"""
	if candidato.transporte != "usb":
		return Coincidencia.DISTINTO
	codename = candidato.codename
	if huella.get("codename") and codename and huella["codename"].lower() != codename.lower():
		# fastboot a veces da el nombre de plataforma (p. ej. sdm845): no basta para descartar.
		if candidato.modo not in (Modo.BOOTLOADER, Modo.FASTBOOTD):
			return Coincidencia.DISTINTO
	seriales = {s for s in (huella.get("serial"), huella.get("serialno")) if s}
	propios = {s for s in (candidato.serial, candidato.propiedades.get("ro.serialno"), candidato.variables_fastboot.get("serialno")) if s}
	if seriales & propios:
		return Coincidencia.MISMO
	if huella.get("puerto_usb") and huella.get("puerto_usb") == candidato.puerto_usb:
		return Coincidencia.PROBABLE
	return Coincidencia.DISTINTO


def correlacionar(huella: dict[str, str | None], candidatos: list[Dispositivo]) -> ResultadoCorrelacion:
	"""Elige el teléfono que corresponde a ``huella`` entre los enumerados."""
	mismos = [c for c in candidatos if comparar(huella, c) == Coincidencia.MISMO]
	if len(mismos) == 1:
		return ResultadoCorrelacion(mismos[0], Coincidencia.MISMO, _("Identificado por su número de serie."))
	if len(mismos) > 1:
		return ResultadoCorrelacion(None, Coincidencia.DISTINTO, _("Hay varios teléfonos con el mismo número de serie."))
	probables = [c for c in candidatos if comparar(huella, c) == Coincidencia.PROBABLE]
	if len(probables) == 1:
		return ResultadoCorrelacion(
			probables[0],
			Coincidencia.PROBABLE,
			_("El número de serie ha cambiado pero está en el mismo puerto USB. Hay que confirmarlo."),
		)
	if not candidatos:
		return ResultadoCorrelacion(None, Coincidencia.DISTINTO, _("No se ve ningún teléfono."))
	return ResultadoCorrelacion(None, Coincidencia.DISTINTO, _("Ninguno de los teléfonos conectados coincide con el elegido."))
