"""Control de ``fastboot.exe``: variables, flasheo, arranque temporal y desbloqueo.

fastboot escribe la información normal en stderr (``OKAY``, ``Finished``,
las variables): se analizan los dos flujos y el código de salida. Una
variable no admitida («FAILED (remote: 'GetVar Variable Not found')») no
equivale a ``no``: queda como desconocida.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.transportes.proceso import Ejecutor, ResultadoProceso

log = logging.getLogger(__name__)

# Particiones que la aplicación puede llegar a escribir. Cualquier otra se
# rechaza aunque la pida un perfil: persist, modemst, EFS y demás datos únicos
# del teléfono no se tocan nunca desde aquí.
PARTICIONES_PERMITIDAS = frozenset(
	{
		"boot",
		"recovery",
		"dtbo",
		"vbmeta",
		"vbmeta_system",
		"vendor_boot",
		"vendor_kernel_boot",
		"init_boot",
		"dtb",
	}
)
# Órdenes de solo lectura del fabricante que se pueden enviar (datos de desbloqueo).
ORDENES_INFO = (("oem", "get_unlock_data"), ("oem", "device-info"), ("flashing", "get_unlock_ability"))

_PATRON_VARIABLE = re.compile(r"^(?:\(bootloader\)\s*)?([A-Za-z0-9_\-:.]+):\s*(.*)$")
_PATRON_FALLO = re.compile(r"FAILED\s*\((.*)\)", re.IGNORECASE)


@dataclass
class EntradaFastboot:
	"""Una línea de ``fastboot devices -l``."""

	serial: str
	estado: str
	puerto: str = ""


def analizar_dispositivos(texto: str) -> list[EntradaFastboot]:
	"""``SERIAL<tab>fastboot [usb:...]``. También acepta el estado ``unauthorized``."""
	entradas: list[EntradaFastboot] = []
	for linea in texto.splitlines():
		partes = linea.split()
		if len(partes) >= 2 and partes[1] in ("fastboot", "fastbootd", "unauthorized", "recovery"):
			puerto = next((p.partition(":")[2] for p in partes[2:] if p.startswith("usb:")), "")
			entradas.append(EntradaFastboot(partes[0], partes[1], puerto))
	return entradas


def analizar_variables(texto: str) -> dict[str, str]:
	"""Interpreta ``getvar`` (una variable o ``all``).

	Formatos vistos: ``product: enchilada`` y ``(bootloader) unlocked:yes``.
	Se ignoran ``OKAY``, ``Finished. Total time`` y las líneas de fallo.
	"""
	variables: dict[str, str] = {}
	for linea in texto.splitlines():
		linea = linea.strip()
		if not linea or linea.startswith(("Finished", "OKAY", "FAILED", "<", "fastboot:", "getvar:")) or "FAILED" in linea:
			# «getvar:X FAILED (...)»: variable no admitida = desconocida, nunca un valor.
			continue
		coincidencia = _PATRON_VARIABLE.match(linea)
		if coincidencia:
			clave, valor = coincidencia.group(1), coincidencia.group(2).strip()
			if clave.lower() in ("total time", "finished"):
				continue
			variables[clave] = valor
	return variables


# Órdenes de desbloqueo que usan las fichas de la wiki de LineageOS (28-11-2026).
# El último elemento puede ser un código del fabricante (Motorola, Sony, Nubia).
_DESBLOQUEOS = {
	("oem", "unlock"): True,
	("flashing", "unlock"): False,
	("oem", "unlock-go"): False,
	("oem", "nubia_unlock"): True,
	("oem", "yandex_unlock"): False,
}
_CODIGO = re.compile(r"^[A-Za-z0-9_]{1,64}$")


def normalizar_desbloqueo(orden: str) -> list[str] | None:
	"""``"fastboot flashing unlock"`` → ``["flashing", "unlock"]``; ``None`` si no se admite.

	Las fichas de la wiki escriben la orden con el prefijo «fastboot»; las de
	varias líneas (``setenv ...``) no se admiten.
	"""
	if not orden or "\n" in orden.strip():
		return None
	partes = orden.split()
	if partes and partes[0].lower() in ("fastboot", "fastboot.exe"):
		partes = partes[1:]
	clave = tuple(partes[:2])
	if clave not in _DESBLOQUEOS:
		return None
	resto = partes[2:]
	if not resto:
		return partes
	if _DESBLOQUEOS[clave] and len(resto) == 1 and _CODIGO.match(resto[0]):
		return partes
	return None


def motivo_fallo(texto: str) -> str:
	"""Texto del ``FAILED (...)`` o cadena vacía."""
	coincidencia = _PATRON_FALLO.search(texto)
	return coincidencia.group(1).strip() if coincidencia else ""


def resultado_ok(resultado: ResultadoProceso) -> bool:
	"""Éxito solo con código 0, ``OKAY`` o ``Finished`` y sin ``FAILED``."""
	texto = resultado.texto
	return resultado.correcto and "FAILED" not in texto and ("OKAY" in texto or "Finished" in texto)


class Fastboot:
	"""Cliente de ``fastboot.exe``."""

	def __init__(self, ruta_fastboot: Path, ejecutor: Ejecutor) -> None:
		self.ruta = Path(ruta_fastboot)
		self._ejecutor = ejecutor

	def _ejecutar(self, argumentos: list[str], **opciones) -> ResultadoProceso:
		return self._ejecutor.ejecutar([str(self.ruta), *argumentos], **opciones)

	def version(self) -> str:
		"""Primera línea de ``fastboot --version``."""
		resultado = self._ejecutar(["--version"], tiempo=20)
		texto = resultado.salida or resultado.errores
		return texto.splitlines()[0] if texto else ""

	def dispositivos(self) -> list[EntradaFastboot]:
		"""Teléfonos en bootloader o fastbootd."""
		resultado = self._ejecutar(["devices", "-l"], tiempo=20)
		return analizar_dispositivos(resultado.texto)

	def variable(self, serial: str, nombre: str) -> str | None:
		"""Valor de una variable, o ``None`` si el bootloader no la admite."""
		resultado = self._ejecutar(["-s", serial, "getvar", nombre], tiempo=20)
		valor = analizar_variables(resultado.texto).get(nombre)
		return valor if valor not in (None, "") else None

	def variables(self, serial: str, nombres: tuple[str, ...]) -> dict[str, str | None]:
		"""Varias variables de lectura, una a una (``getvar all`` no está en todos)."""
		return {nombre: self.variable(serial, nombre) for nombre in nombres}

	def flashear(
		self,
		serial: str,
		particion: str,
		imagen: Path,
		al_linea: Callable[[str, str], None] | None = None,
	) -> ResultadoProceso:
		"""Escribe una imagen en una partición de la lista permitida."""
		if particion not in PARTICIONES_PERMITIDAS:
			raise PermissionError(f"La partición «{particion}» no se puede escribir desde esta aplicación.")
		return self._ejecutar(["-s", serial, "flash", particion, str(imagen)], tiempo=600, al_linea=al_linea)

	def arrancar(self, serial: str, imagen: Path) -> ResultadoProceso:
		"""Arranque temporal de una imagen (no escribe nada)."""
		return self._ejecutar(["-s", serial, "boot", str(imagen)], tiempo=300)

	def reiniciar(self, serial: str, modo: str = "sistema") -> ResultadoProceso:
		"""``reboot``, ``reboot bootloader``, ``reboot recovery`` o ``reboot fastboot``."""
		destinos = {"sistema": [], "bootloader": ["bootloader"], "recovery": ["recovery"], "fastbootd": ["fastboot"]}
		if modo not in destinos:
			raise ValueError(f"Modo de reinicio desconocido: {modo}")
		return self._ejecutar(["-s", serial, "reboot", *destinos[modo]], tiempo=60)

	def desbloquear(self, serial: str, orden: str = "oem unlock") -> ResultadoProceso:
		"""Pide el desbloqueo con la orden exacta del perfil (BORRA el teléfono).

		Solo se admiten las dos órdenes estándar o una con código de
		desbloqueo del fabricante; nunca se prueba una tras otra.
		"""
		partes = normalizar_desbloqueo(orden)
		if partes is None:
			raise PermissionError(f"Orden de desbloqueo no admitida: {orden}")
		return self._ejecutar(["-s", serial, *partes], tiempo=120)

	def informacion(self, serial: str, orden: tuple[str, str]) -> str:
		"""Orden de solo lectura del fabricante (p. ej. Motorola ``oem get_unlock_data``).

		Devuelve el texto de las líneas ``(bootloader) ...`` unidas, que es lo que
		piden las webs de desbloqueo de los fabricantes.
		"""
		if tuple(orden) not in ORDENES_INFO:
			raise PermissionError(f"Orden de información no admitida: {orden}")
		resultado = self._ejecutar(["-s", serial, *orden], tiempo=60)
		lineas = [linea.split("(bootloader)", 1)[1].strip() for linea in resultado.texto.splitlines() if "(bootloader)" in linea]
		return "\n".join(lineas) if lineas else resultado.texto.strip()

	# Primeros argumentos que puede producir el intérprete de GrapheneOS (app/motor/grapheneos.py).
	_INICIOS_GRAPHENEOS = ("flash", "erase", "--set-active=other", "--set-active=a", "--set-active=b", "oem", "--disable-super-optimization", "snapshot-update", "reboot-bootloader")

	def orden_grapheneos(self, serial: str, argumentos: list[str], tiempo: float = 900.0, al_linea: Callable[[str, str], None] | None = None) -> ResultadoProceso:
		"""Orden ya validada por el intérprete de ``script.txt`` de GrapheneOS (zip firmado)."""
		if not argumentos or argumentos[0] not in self._INICIOS_GRAPHENEOS:
			raise PermissionError(f"Orden de GrapheneOS no admitida: {argumentos}")
		if argumentos[0] == "oem" and argumentos != ["oem", "uart", "disable"]:
			raise PermissionError(f"Orden oem no admitida: {argumentos}")
		if argumentos[0] == "snapshot-update" and argumentos != ["snapshot-update", "cancel"]:
			raise PermissionError(f"Orden snapshot-update no admitida: {argumentos}")
		return self._ejecutar(["-s", serial, *argumentos], tiempo=tiempo, al_linea=al_linea)

	def bloquear(self, serial: str) -> ResultadoProceso:
		"""``fastboot flashing lock`` (BORRA los datos; se confirma con los botones)."""
		return self._ejecutar(["-s", serial, "flashing", "lock"], tiempo=120)

	def borrar_super(self, serial: str, imagen: Path) -> ResultadoProceso:
		"""``fastboot wipe-super super_empty.img`` (solo cuando la receta oficial lo pide)."""
		return self._ejecutar(["-s", serial, "wipe-super", str(imagen)], tiempo=300)

	def activar_ranura(self, serial: str, ranura: str) -> ResultadoProceso:
		"""``set_active a|b``; solo si una receta lo pide expresamente."""
		if ranura not in ("a", "b"):
			raise ValueError("La ranura debe ser «a» o «b».")
		return self._ejecutar(["-s", serial, "set_active", ranura], tiempo=60)
