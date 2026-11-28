"""Control de ``adb.exe``: dispositivos, propiedades, reinicios, sideload y archivos.

Todas las órdenes llevan ``-s SERIAL``: con dos teléfonos conectados nunca se
actúa sobre el que no se eligió (el antiguo OpenAndroidInstaller usaba ``-d``).

El análisis de la salida es puro (funciones ``analizar_*``) para poder
probarlo con salidas reales guardadas, sin teléfono.
"""

from __future__ import annotations

import logging
import re
import shlex
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from app.transportes.proceso import Ejecutor, ResultadoProceso

log = logging.getLogger(__name__)

# Estados que puede mostrar «adb devices». «device» significa que el transporte
# está disponible, NO que Android haya terminado de arrancar.
ESTADOS_ADB = (
	"device",
	"recovery",
	"sideload",
	"rescue",
	"unauthorized",
	"offline",
	"bootloader",
	"host",
	"authorizing",
	"connecting",
	"detached",
	"no permissions",
	"unknown",
)

# Modos a los que sabe reiniciar adb.
REINICIOS_ADB = {
	"sistema": [],
	"recovery": ["recovery"],
	"bootloader": ["bootloader"],
	"fastbootd": ["fastboot"],
	"sideload": ["sideload"],
	"sideload_auto": ["sideload-auto-reboot"],
	"download": ["download"],  # modo Download de Samsung
}

_PATRON_PROGRESO = re.compile(r"\(~?\s*(\d{1,3})%\)")
_PATRON_SEGURO_REMOTO = re.compile(r"^[A-Za-z0-9_@%+=:,./\-]+$")
# Órdenes internas completas (escritas en el código, nunca de un perfil): se
# admite además espacio, redirección y encadenado simple.
_PATRON_ORDEN_INTERNA = re.compile(r"^[A-Za-z0-9_@%+=:,./\- >&|;]+$")


@dataclass
class EntradaAdb:
	"""Una línea de ``adb devices -l``."""

	serial: str
	estado: str
	atributos: dict[str, str] = field(default_factory=dict)

	@property
	def es_usb(self) -> bool:
		"""Solo los transportes USB se aceptan para flashear."""
		return "usb" in self.atributos

	@property
	def es_red(self) -> bool:
		"""``ip:puerto`` o emuladores: nunca se flashean."""
		return ":" in self.serial or self.serial.startswith("emulator-")


def analizar_dispositivos(texto: str) -> list[EntradaAdb]:
	"""Interpreta ``adb devices -l``.

	Formato: ``SERIAL<espacios>ESTADO clave:valor clave:valor``. El estado
	«no permissions» lleva espacios y texto entre paréntesis.
	"""
	entradas: list[EntradaAdb] = []
	for linea in texto.splitlines():
		linea = linea.strip()
		if not linea or linea.startswith("List of devices") or linea.startswith("*"):
			continue
		if linea.startswith("(no serial number)"):
			# Sin número de serie no se puede fijar el teléfono: se muestra, pero no se usa.
			linea = "(sin-serie)" + linea[len("(no serial number)") :]
		partes = linea.split()
		if len(partes) < 2:
			continue
		serial = partes[0]
		resto = partes[1:]
		if resto[:2] == ["no", "permissions"]:
			estado = "no permissions"
			resto = [p for p in resto[2:] if ":" in p and not p.startswith("(")]
		else:
			estado = resto[0]
			resto = resto[1:]
		atributos: dict[str, str] = {}
		for parte in resto:
			if ":" in parte:
				clave, _sep, valor = parte.partition(":")
				atributos[clave] = valor
		entradas.append(EntradaAdb(serial, estado if estado in ESTADOS_ADB else "unknown", atributos))
	return entradas


def analizar_getprop(texto: str) -> dict[str, str]:
	"""Interpreta ``adb shell getprop`` completo: ``[clave]: [valor]``."""
	propiedades: dict[str, str] = {}
	for linea in texto.splitlines():
		coincidencia = re.match(r"^\[([^\]]+)\]:\s*\[(.*)\]\s*$", linea.strip())
		if coincidencia:
			propiedades[coincidencia.group(1)] = coincidencia.group(2)
	return propiedades


def analizar_bateria(texto: str) -> dict[str, str]:
	"""Interpreta ``dumpsys battery`` (``clave: valor`` sangrado)."""
	datos: dict[str, str] = {}
	for linea in texto.splitlines():
		if ":" in linea:
			clave, _sep, valor = linea.strip().partition(":")
			datos[clave.strip()] = valor.strip()
	return datos


def porcentaje_sideload(linea: str) -> int | None:
	"""Extrae el porcentaje de ``serving: 'rom.zip'  (~47%)``."""
	coincidencia = _PATRON_PROGRESO.search(linea)
	if coincidencia:
		valor = int(coincidencia.group(1))
		return valor if 0 <= valor <= 100 else None
	return None


def citar_remoto(argumento: str) -> str:
	"""Prepara un argumento para el shell REMOTO del teléfono.

	``adb shell`` une los argumentos y los pasa a ``sh`` en el teléfono: aunque
	en el PC no haya shell, allí sí. Solo se admiten caracteres seguros; lo
	demás se rechaza en vez de intentar escaparlo.
	"""
	if not _PATRON_SEGURO_REMOTO.match(argumento):
		raise ValueError(f"Argumento no permitido para el shell del teléfono: {argumento!r}")
	return shlex.quote(argumento)


class Adb:
	"""Cliente de ``adb.exe`` para un ejecutable concreto."""

	def __init__(self, ruta_adb: Path, ejecutor: Ejecutor) -> None:
		self.ruta = Path(ruta_adb)
		self._ejecutor = ejecutor

	def _ejecutar(self, argumentos: list[str], **opciones) -> ResultadoProceso:
		return self._ejecutor.ejecutar([str(self.ruta), *argumentos], **opciones)

	# ── Servidor y versión ──────────────────────────────────────────────────

	def version(self) -> str:
		"""Primera línea de ``adb version`` o cadena vacía."""
		resultado = self._ejecutar(["version"], tiempo=20)
		return resultado.salida.splitlines()[0] if resultado.salida else ""

	def iniciar_servidor(self) -> ResultadoProceso:
		"""Arranca el servidor local de adb (única «escritura», en el PC)."""
		return self._ejecutar(["start-server"], tiempo=30)

	def detener_servidor(self) -> ResultadoProceso:
		"""Detiene el servidor de adb de ESTE ejecutable."""
		return self._ejecutar(["kill-server"], tiempo=15)

	def reiniciar_servidor(self) -> ResultadoProceso:
		"""Para y vuelve a arrancar el servidor para que ofrezca la clave de la aplicación.

		Si el servidor lo arrancó otro programa (Android Studio, otra consola),
		no conoce ``ADB_VENDOR_KEYS`` y el teléfono ve una clave distinta de la
		que autorizó el paquete «Primer arranque accesible»: sale «unauthorized».
		"""
		self.detener_servidor()
		return self.iniciar_servidor()

	# ── Lectura ─────────────────────────────────────────────────────────────

	def dispositivos(self) -> list[EntradaAdb]:
		"""Dispositivos visibles por adb."""
		resultado = self._ejecutar(["devices", "-l"], tiempo=30)
		return analizar_dispositivos(resultado.salida)

	def estado(self, serial: str) -> str:
		"""``adb get-state`` (``device``, ``recovery``, ``sideload``...) o ``desconocido``."""
		resultado = self._ejecutar(["-s", serial, "get-state"], tiempo=15)
		estado = resultado.salida.strip()
		return estado if resultado.correcto and estado else "desconocido"

	def propiedades(self, serial: str) -> dict[str, str]:
		"""Todas las propiedades del sistema; vacío si no hay shell."""
		resultado = self._ejecutar(["-s", serial, "shell", "getprop"], tiempo=30)
		return analizar_getprop(resultado.salida) if resultado.correcto else {}

	def shell(self, serial: str, argumentos: list[str], tiempo: float = 60.0, **opciones) -> ResultadoProceso:
		"""Orden en el shell del teléfono con argumentos verificados uno a uno."""
		citados = [citar_remoto(a) for a in argumentos]
		return self._ejecutar(["-s", serial, "shell", *citados], tiempo=tiempo, **opciones)

	def shell_citado(self, serial: str, argumentos: list[str], tiempo: float = 60.0, **opciones) -> ResultadoProceso:
		"""Orden con argumentos ARBITRARIOS (nombres de archivo, paquetes) citados con ``shlex.quote``.

		``adb shell`` no protege los argumentos (código de adb: «We don't escape
		here, just like ssh(1)»): se construye UNA cadena con cada argumento
		entre comillas simples, que mksh/toybox interpretan literalmente. Los
		saltos de línea y el carácter nulo se rechazan siempre.
		"""
		for argumento in argumentos:
			if any(c in argumento for c in "\0\n\r"):
				raise ValueError(f"Argumento con saltos de línea o nulos: {argumento!r}")
		orden = " ".join(shlex.quote(a) for a in argumentos)
		return self._ejecutar(["-s", serial, "shell", orden], tiempo=tiempo, **opciones)

	def subir(self, serial: str, origenes: list[Path], destino: str, tiempo: float = 3600.0) -> ResultadoProceso:
		"""``adb push`` de archivos o carpetas del PC (la ruta remota va por el protocolo sync, sin shell)."""
		if any(c in destino for c in "\0\n\r"):
			raise ValueError("Ruta remota no válida")
		return self._ejecutar(["-s", serial, "push", *[str(o) for o in origenes], destino], tiempo=tiempo)

	def bajar(self, serial: str, origenes: list[str], destino: Path, tiempo: float = 3600.0) -> ResultadoProceso:
		"""``adb pull -a`` (conserva la fecha) de archivos o carpetas del teléfono."""
		if any(c in o for o in origenes for c in "\0\n\r"):
			raise ValueError("Ruta remota no válida")
		return self._ejecutar(["-s", serial, "pull", "-a", *origenes, str(destino)], tiempo=tiempo)

	def instalar_varios(self, serial: str, apks: list[Path], opciones_extra: list[str] | None = None, tiempo: float = 900.0) -> ResultadoProceso:
		"""``adb install`` o ``install-multiple`` sin instalación incremental (más fiable)."""
		orden = "install" if len(apks) == 1 else "install-multiple"
		return self._ejecutar(["-s", serial, orden, "-r", "--no-incremental", *(opciones_extra or []), *[str(a) for a in apks]], tiempo=tiempo)

	def shell_interno(self, serial: str, orden: str, tiempo: float = 60.0) -> ResultadoProceso:
		"""Orden de shell escrita en el propio código (vibración, comprobaciones).

		NUNCA debe recibir texto de un perfil, de Internet ni de la persona.
		"""
		if not _PATRON_ORDEN_INTERNA.match(orden):
			raise ValueError(f"Orden interna con caracteres no permitidos: {orden!r}")
		return self._ejecutar(["-s", serial, "shell", orden], tiempo=tiempo)

	def bateria(self, serial: str) -> dict[str, str]:
		"""Datos de ``dumpsys battery`` (nivel, carga...)."""
		resultado = self.shell(serial, ["dumpsys", "battery"], tiempo=20)
		return analizar_bateria(resultado.salida) if resultado.correcto else {}

	# ── Cambios de modo ─────────────────────────────────────────────────────

	def reiniciar(self, serial: str, modo: str = "sistema") -> ResultadoProceso:
		"""Reinicia al modo pedido (``sistema``, ``recovery``, ``bootloader``, ``sideload``...)."""
		if modo not in REINICIOS_ADB:
			raise ValueError(f"Modo de reinicio desconocido: {modo}")
		return self._ejecutar(["-s", serial, "reboot", *REINICIOS_ADB[modo]], tiempo=30)

	# ── Transferencias ──────────────────────────────────────────────────────

	def sideload(
		self,
		serial: str,
		archivo: Path,
		al_progreso: Callable[[int | None, str], None] | None = None,
		cancelacion: object | None = None,
		tiempo: float | None = 3600.0,
	) -> ResultadoProceso:
		"""Envía un paquete al recovery en modo sideload.

		El porcentaje puede quedarse en torno al 47 % y aun así terminar bien
		(lo documenta la wiki de LineageOS): el resultado lo juzga el
		adaptador de recovery, no este método.
		"""

		def al_linea(_flujo: str, linea: str) -> None:
			if al_progreso is not None:
				al_progreso(porcentaje_sideload(linea), linea)

		return self._ejecutar(
			["-s", serial, "sideload", str(archivo)], tiempo=tiempo, al_linea=al_linea, cancelacion=cancelacion
		)

	def enviar(self, serial: str, origen: Path, destino: str, tiempo: float = 1800.0) -> ResultadoProceso:
		"""``adb push`` de un archivo del PC al teléfono."""
		citar_remoto(destino)
		return self._ejecutar(["-s", serial, "push", str(origen), destino], tiempo=tiempo)

	def recibir(self, serial: str, origen: str, destino: Path, tiempo: float = 1800.0) -> ResultadoProceso:
		"""``adb pull`` de un archivo o carpeta del teléfono al PC."""
		citar_remoto(origen)
		return self._ejecutar(["-s", serial, "pull", origen, str(destino)], tiempo=tiempo)

	def instalar_apk(self, serial: str, apk: Path, tiempo: float = 600.0) -> ResultadoProceso:
		"""``adb install -r`` (Android ya arrancado y depuración autorizada)."""
		return self._ejecutar(["-s", serial, "install", "-r", str(apk)], tiempo=tiempo)
