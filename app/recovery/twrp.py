"""Adaptador de TWRP (y OrangeFox) por ``adb shell twrp``.

Hechos comprobados en el código de TWRP android-12.1 (commit 5c3d206):

- ``twrp --help`` y ``--version`` responden en el cliente sin probar que el
  recovery esté escuchando: se sondea con una consulta real (``get``) y con
  tiempo máximo, porque el cliente puede esperar la FIFO para siempre.
- El cliente devuelve 0 aunque la operación falle, y ``wipe``/``format`` no
  guardan su resultado: el éxito se juzga con el registro nuevo
  (``/tmp/recovery.log`` desde la posición anterior) y con postcondiciones.
- Un TWRP parcheado por este proyecto (``twrp_accesible/``) escribe al final
  ``__TWRC__=<código>``: si aparece, se usa como resultado real.
"""

from __future__ import annotations

import builtins
import logging
import re
import time
from dataclasses import dataclass

from app.transportes.adb import Adb

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


REGISTRO = "/tmp/recovery.log"
_PATRON_CODIGO = re.compile(r"__TWRC__=(-?\d+)")
# Líneas de error de TWRP: «E:» al principio o mensajes de fallo conocidos.
_PATRON_ERROR = re.compile(r"^(E:|Error|Failed|Unable to|Updater process ended with ERROR|Invalid zip)", re.MULTILINE)
ORDENES_PERMITIDAS = {
	("get",),
	("format", "data"),
	("wipe", "data"),
	("wipe", "cache"),
	("wipe", "dalvik"),
	("sideload",),
	("reboot",),
	("reboot", "bootloader"),
	("reboot", "recovery"),
	("reboot", "poweroff"),
	("mount",),
	("unmount",),
	("install",),
	("listmounts",),
	("api",),
	("vibrate",),
	("wipe", "media"),
}


@dataclass
class ResultadoTwrp:
	"""Resultado de una orden de TWRP con su evidencia."""

	correcto: bool | None  # None = no se puede saber
	salida: str
	registro_nuevo: str
	codigo_real: int | None
	motivo: str


def orden_permitida(argumentos: list[str]) -> bool:
	"""Solo órdenes de la lista; ``get``, ``mount`` e ``install`` llevan un argumento."""
	for permitida in ORDENES_PERMITIDAS:
		if tuple(argumentos[: len(permitida)]) == permitida and len(argumentos) <= len(permitida) + 1:
			return True
	return False


# Líneas «E:» que TWRP escribe a menudo sin que falle nada (MTP, temas, montajes
# opcionales). Comprobado en un OnePlus 6 real con TWRP 3.7.0_11-0 el 28-11-2026.
_PATRON_ERROR_INOCUO = re.compile(r"^E:\s*\[MTP\]|^E:Unable to mount '/usbstorage'|^E:Unable to find partition for path '/usbstorage'", re.MULTILINE)
# Resultado de instalar un ZIP: lo que TWRP y update_engine escriben al terminar.
_EXITO_INSTALACION = re.compile(r"finished last action \w+ with code ErrorCode::kSuccess|^I:Install took \d+ second", re.MULTILINE)
_FALLO_INSTALACION = re.compile(
	r"Updater process ended with ERROR|Error installing zip file|Invalid zip file format|"
	r"finished last action \w+ with code ErrorCode::k(?!Success)\w+|Failed to install|^E:Zip signature verification failed",
	re.MULTILINE,
)


_LINEAS_CLAVE = re.compile(
	r"Installing zip file|Flashing A/B zip|finished last action|Install took|Updater process ended|Error installing|"
	r"Formatting|Done\.|TWRP crashed|Starting TWRP|Zip signature|Signature verification",
)


def lineas_clave(registro: str, maximo: int = 30) -> str:
	"""Las líneas del registro que explican una instalación o un formato (sin el ruido de MTP)."""
	lineas = [linea.strip() for linea in registro.splitlines() if _LINEAS_CLAVE.search(linea)]
	return "\n".join(lineas[-maximo:])


def juzgar_instalacion(salida: str, registro_nuevo: str) -> tuple[bool | None, str]:
	"""Resultado de instalar un ZIP (sideload o ``twrp install``) según el registro.

	Lo decisivo son las líneas finales de la instalación, no cualquier «E:»: en
	un OnePlus 6 real la ROM se instaló bien y, justo después, el servidor MTP
	de TWRP se cerró llenando el registro de «E:[MTP]».
	"""
	if _FALLO_INSTALACION.search(registro_nuevo) or _FALLO_INSTALACION.search(salida):
		linea = (_FALLO_INSTALACION.search(registro_nuevo) or _FALLO_INSTALACION.search(salida)).group(0)
		return False, _("TWRP informa de un fallo al instalar: «{linea}».").format(linea=linea)
	if _EXITO_INSTALACION.search(registro_nuevo):
		aviso = _(" (después TWRP se reinició solo, sin afectar a la instalación)") if "TWRP crashed" in registro_nuevo or registro_nuevo.count("Starting TWRP") else ""
		return True, _("TWRP confirma la instalación: terminó con éxito{aviso}.").format(aviso=aviso)
	return None, _("El registro de TWRP no confirma ni el éxito ni el fallo de la instalación.")


def juzgar(salida: str, registro_nuevo: str) -> tuple[bool | None, int | None, str]:
	"""Decide el resultado a partir de la salida y del registro nuevo."""
	codigo = None
	coincidencia = _PATRON_CODIGO.search(salida) or _PATRON_CODIGO.search(registro_nuevo)
	if coincidencia:
		codigo = int(coincidencia.group(1))
		return codigo == 0, codigo, _("Código real devuelto por TWRP: {codigo}").format(codigo=codigo)
	if "operation in progress" in salida:
		return False, None, _("TWRP estaba ocupado con otra operación.")
	if "Installing zip file" in registro_nuevo or "Install took" in registro_nuevo:
		correcto, motivo = juzgar_instalacion(salida, registro_nuevo)
		return correcto, None, motivo
	registro_limpio = _PATRON_ERROR_INOCUO.sub("", registro_nuevo)
	errores = _PATRON_ERROR.findall(registro_limpio) + _PATRON_ERROR.findall(salida)
	if errores:
		return False, None, _("El registro de TWRP contiene errores.")
	if not registro_nuevo.strip():
		return None, None, _("TWRP no escribió nada nuevo en su registro: no se puede confirmar el resultado.")
	return True, None, _("Registro sin errores (TWRP no devuelve un código fiable; se comprueba también el estado).")


class AdaptadorTwrp:
	"""Órdenes de TWRP para un teléfono fijado por su serial."""

	def __init__(self, adb: Adb, serial: str) -> None:
		self._adb = adb
		self.serial = serial

	def tamano_registro(self) -> int:
		"""Bytes actuales de ``/tmp/recovery.log`` (para leer solo lo nuevo)."""
		resultado = self._adb.shell(self.serial, ["wc", "-c", REGISTRO], tiempo=20)
		try:
			return int(resultado.salida.split()[0])
		except (IndexError, ValueError):
			return 0

	def registro_desde(self, posicion: int) -> str:
		"""Texto del registro desde ``posicion`` (``tail -c +N``)."""
		resultado = self._adb.shell(self.serial, ["tail", "-c", f"+{posicion + 1}", REGISTRO], tiempo=30)
		return resultado.salida

	def escuchando(self, tiempo: float = 15.0) -> tuple[bool, str]:
		"""Sondeo real del servicio de órdenes (no basta ``--version``)."""
		resultado = self._adb.shell(self.serial, ["twrp", "get", "tw_version"], tiempo=tiempo)
		if resultado.agotado:
			return False, _("TWRP no respondió a tiempo: su servicio de órdenes no está listo.")
		texto = resultado.texto.strip()
		if not texto or "not found" in texto.lower():
			return False, _("El recovery no tiene el cliente twrp.")
		return True, texto.splitlines()[-1]

	def obtener(self, variable: str) -> str | None:
		resultado = self._adb.shell(self.serial, ["twrp", "get", variable], tiempo=20)
		if not resultado.correcto:
			return None
		lineas = [linea for linea in resultado.salida.splitlines() if linea.strip()]
		return lineas[-1].split("=", 1)[-1].strip() if lineas else None

	def ejecutar(self, argumentos: list[str], tiempo: float = 600.0) -> ResultadoTwrp:
		"""Ejecuta una orden permitida y la juzga con el registro nuevo."""
		if not orden_permitida(argumentos):
			raise PermissionError(f"Orden de TWRP no permitida: {argumentos}")
		posicion = self.tamano_registro()
		resultado = self._adb.shell(self.serial, ["twrp", *argumentos], tiempo=tiempo)
		registro = self.registro_desde(posicion)
		if resultado.agotado:
			return ResultadoTwrp(None, resultado.texto, registro, None, _("La orden no terminó a tiempo: resultado desconocido."))
		correcto, codigo, motivo = juzgar(resultado.texto, registro)
		return ResultadoTwrp(correcto, resultado.texto, registro, codigo, motivo)

	def iniciar_sideload(self) -> None:
		"""Lanza ``twrp sideload`` SIN esperar: el coordinador espera el modo sideload.

		Esperar a que termine esta orden antes de enviar el paquete sería un
		bloqueo: la orden acaba precisamente cuando llega el paquete.
		"""
		import threading

		def lanzar() -> None:
			self._adb.shell(self.serial, ["twrp", "sideload"], tiempo=120)

		threading.Thread(target=lanzar, daemon=True, name="twrp-sideload").start()

	def descifrar(self, pin: str) -> ResultadoTwrp:
		"""``twrp decrypt <PIN>`` sin que el PIN llegue al registro.

		El analizador de TWRP corta por espacios: solo se admiten PIN o
		contraseñas sin espacios ni símbolos de shell.
		"""
		if not pin or not pin.isalnum():
			raise ValueError("El PIN solo puede tener letras y números (TWRP no admite espacios ni símbolos aquí).")
		posicion = self.tamano_registro()
		resultado = self._adb._ejecutar(["-s", self.serial, "shell", "twrp", "decrypt", pin], tiempo=120, ocultar=(pin,))
		registro = self.registro_desde(posicion).replace(pin, "<oculto>")
		correcto, codigo, motivo = juzgar(resultado.texto, registro)
		if "Failed to decrypt" in registro or "failed" in resultado.texto.lower():
			correcto = False
		descifrado = self.obtener("tw_is_decrypted")
		if descifrado == "1":
			correcto = True
		return ResultadoTwrp(correcto, resultado.texto, registro, codigo, motivo)

	def vibrar(self, patron: list[int]) -> None:
		"""Patrón de vibración (ms encendido, ms pausa...) por sysfs, como hace TWRP.

		Es una señal para la persona cuando el cable está desconectado o el PC
		no habla; no sustituye a los avisos del PC.
		"""
		for indice, duracion in enumerate(patron):
			if indice % 2 == 0:
				self._adb.shell_interno(
					self.serial,
					f"echo {int(duracion)} > /sys/class/leds/vibrator/duration && echo 1 > /sys/class/leds/vibrator/activate",
					tiempo=10,
				)
			time.sleep(duracion / 1000)
