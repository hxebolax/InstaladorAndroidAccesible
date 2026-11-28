"""Ejecutor de procesos externos (adb.exe, fastboot.exe) seguro y no bloqueante.

Decisiones (y por qué):

- Siempre lista de argumentos y ``shell=False``: nada que venga de un perfil o
  de Internet pasa por ``cmd.exe`` ni por PowerShell.
- Ruta ABSOLUTA al ejecutable validado: no se busca en el ``PATH`` para no
  usar por error otro adb instalado en el sistema.
- Consola oculta en Windows (``CREATE_NO_WINDOW``): una ventana negra que
  aparece y desaparece roba el foco del lector de pantalla.
- stdout y stderr se drenan en hilos a la vez: fastboot escribe información
  normal en stderr y, si no se lee, el proceso se bloquea al llenar la tubería.
- Las líneas se cortan también en ``\\r``: el progreso de ``adb sideload``
  reescribe la misma línea con retornos de carro.
- Decodificación tolerante (UTF-8 con sustitución): una salida extraña nunca
  hace fallar al instalador.
- Tiempo máximo y cancelación: un proceso bloqueado se detiene y el resultado
  se marca como agotado; quien llama decide si eso es «desconocido».
"""

from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

CREAR_SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class ResultadoProceso:
	"""Lo que devolvió un proceso externo."""

	argumentos: list[str]
	codigo: int | None
	salida: str = ""
	errores: str = ""
	duracion: float = 0.0
	agotado: bool = False
	cancelado: bool = False
	lineas: list[str] = field(default_factory=list)

	@property
	def correcto(self) -> bool:
		"""``True`` si terminó solo, a tiempo y con código 0."""
		return self.codigo == 0 and not self.agotado and not self.cancelado

	@property
	def texto(self) -> str:
		"""Salida y errores juntos (fastboot informa por stderr)."""
		return "\n".join(t for t in (self.salida, self.errores) if t)


class Cancelacion:
	"""Interfaz mínima de cancelación: cualquier objeto con ``cancelado``."""

	cancelado: bool = False


def _partir_lineas(bufer: str) -> tuple[list[str], str]:
	"""Separa las líneas completas (por ``\\n`` o ``\\r``) y devuelve el resto."""
	lineas: list[str] = []
	actual = []
	for caracter in bufer:
		if caracter in "\r\n":
			if actual:
				lineas.append("".join(actual))
				actual = []
		else:
			actual.append(caracter)
	return lineas, "".join(actual)


class Ejecutor:
	"""Lanza procesos externos con entorno controlado.

	:param entorno_extra: variables añadidas al entorno (por ejemplo,
	    ``ANDROID_USER_HOME`` para que las claves de ADB vivan en ``data``).
	"""

	def __init__(self, entorno_extra: dict[str, str] | None = None) -> None:
		self._entorno_extra = dict(entorno_extra or {})

	def entorno(self) -> dict[str, str]:
		"""Entorno con las variables propias de la aplicación."""
		entorno = dict(os.environ)
		entorno.update(self._entorno_extra)
		return entorno

	def ejecutar(
		self,
		argumentos: Sequence[str | os.PathLike],
		*,
		tiempo: float | None = 60.0,
		al_linea: Callable[[str, str], None] | None = None,
		cancelacion: object | None = None,
		carpeta: Path | None = None,
		ocultar: tuple[str, ...] = (),
	) -> ResultadoProceso:
		"""Ejecuta y espera. Nunca lanza por un fallo del proceso: lo devuelve.

		:param tiempo: segundos máximos (``None`` = sin límite; solo para
		    operaciones con su propio control, como un sideload).
		:param al_linea: se llama desde un hilo con ``(flujo, linea)`` por cada
		    línea, con ``flujo`` igual a ``"salida"`` o ``"errores"``.
		:param cancelacion: objeto con atributo ``cancelado``; se consulta cada
		    décima de segundo.
		:param ocultar: textos (PIN, contraseñas) que nunca deben aparecer en
		    el registro ni en el resultado guardado.
		"""
		args = [str(a) for a in argumentos]
		ejecutable = Path(args[0])
		if not ejecutable.is_absolute():
			raise ValueError(f"El ejecutable debe tener ruta absoluta: {args[0]}")
		inicio = time.monotonic()
		def tapar(texto: str) -> str:
			for secreto in ocultar:
				if secreto:
					texto = texto.replace(secreto, "<oculto>")
			return texto

		log.debug("Ejecutando: %s", tapar(" ".join(args)))
		try:
			proceso = subprocess.Popen(
				args,
				stdin=subprocess.DEVNULL,
				stdout=subprocess.PIPE,
				stderr=subprocess.PIPE,
				shell=False,
				cwd=str(carpeta) if carpeta else None,
				env=self.entorno(),
				creationflags=CREAR_SIN_VENTANA,
			)
		except OSError as error:
			log.error("No se pudo lanzar %s: %s", args[0], error)
			return ResultadoProceso(args, None, errores=str(error), duracion=0.0)

		textos: dict[str, list[str]] = {"salida": [], "errores": []}
		lineas: list[str] = []
		candado = threading.Lock()

		def drenar(flujo, nombre: str) -> None:
			resto = ""
			while True:
				trozo = flujo.read1(4096) if hasattr(flujo, "read1") else flujo.read(4096)
				if not trozo:
					break
				texto = trozo.decode("utf-8", errors="replace")
				with candado:
					textos[nombre].append(texto)
				completas, resto = _partir_lineas(resto + texto)
				for linea in completas:
					with candado:
						lineas.append(linea)
					if al_linea is not None:
						try:
							al_linea(nombre, linea)
						except Exception:  # noqa: BLE001 - un oyente roto no debe parar el proceso
							log.exception("Fallo en el oyente de líneas del proceso")
			if resto:
				with candado:
					lineas.append(resto)
				if al_linea is not None:
					try:
						al_linea(nombre, resto)
					except Exception:  # noqa: BLE001
						log.exception("Fallo en el oyente de líneas del proceso")

		hilos = [
			threading.Thread(target=drenar, args=(proceso.stdout, "salida"), daemon=True, name="proceso-salida"),
			threading.Thread(target=drenar, args=(proceso.stderr, "errores"), daemon=True, name="proceso-errores"),
		]
		for hilo in hilos:
			hilo.start()

		agotado = cancelado = False
		while proceso.poll() is None:
			if tiempo is not None and time.monotonic() - inicio > tiempo:
				agotado = True
				break
			if cancelacion is not None and getattr(cancelacion, "cancelado", False):
				cancelado = True
				break
			time.sleep(0.1)
		if agotado or cancelado:
			log.warning("Se detiene %s (%s).", ejecutable.name, "tiempo agotado" if agotado else "cancelado")
			proceso.kill()
		try:
			proceso.wait(timeout=10)
		except subprocess.TimeoutExpired:
			log.error("El proceso %s no terminó tras matarlo.", ejecutable.name)
		for hilo in hilos:
			hilo.join(timeout=5)
		resultado = ResultadoProceso(
			[tapar(a) for a in args],
			proceso.returncode,
			salida=tapar("".join(textos["salida"]).strip()),
			errores=tapar("".join(textos["errores"]).strip()),
			duracion=time.monotonic() - inicio,
			agotado=agotado,
			cancelado=cancelado,
			lineas=[tapar(linea) for linea in lineas],
		)
		log.debug("Terminó %s con código %s en %.1f s.", ejecutable.name, resultado.codigo, resultado.duracion)
		return resultado
