"""Control de ``samloader.exe`` (samloader-rs) para el modo Download de Samsung.

La wiki de LineageOS usa samloader-rs (Apache-2.0, derivado de Heimdall,
MIT) en vez de Odin para escribir el recovery de los Samsung:

	samloader flash --partition RECOVERY recovery.img --no-reboot

(``--partition RECOVERY_A ... --partition RECOVERY_B ...`` en los A/B).

Estado de la verificación (28-11-2026):

- La orden y sus opciones salen de la plantilla oficial de la wiki
  (``recovery_install_samloader_rs.md``) y de la ayuda del propio programa.
- El README no documenta el controlador USB de Windows: el modo por defecto
  (``nusb``) necesita WinUSB y ``vcom`` el controlador de Samsung. La
  aplicación prueba los dos con ``detect`` (solo lectura) y usa el que responda.
- NO se ha probado con un Samsung real: la receta queda como «descubierta» y
  exige aceptar ese riesgo expresamente.

Solo se escribe la partición del recovery; cualquier otra se rechaza.
"""

from __future__ import annotations

import hashlib
import json
import logging
import zipfile
from collections.abc import Callable
from pathlib import Path

from app.transportes.proceso import Ejecutor, ResultadoProceso

log = logging.getLogger(__name__)

VERSION = "2.2.0"
URL_WINDOWS = f"https://github.com/topjohnwu/samloader-rs/releases/download/{VERSION}/samloader-v{VERSION}-windows-x86_64.zip"
SHA256_WINDOWS = "0132de1b79e208138f980c467f9a7eaa2ffcb72aae14afc3ed13799803c9b9ed"
# Particiones que la aplicación puede escribir en un Samsung (mayúsculas, como en el PIT).
PARTICIONES_PERMITIDAS = frozenset({"RECOVERY", "RECOVERY_A", "RECOVERY_B"})
BACKENDS = ("nusb", "vcom")
# VID:PID del modo Download de Samsung (Odin/Loke) en Windows.
VID_PID_DESCARGA = "04E8:685D"


class Samloader:
	"""Cliente de ``samloader.exe``."""

	def __init__(self, ruta: Path, ejecutor: Ejecutor) -> None:
		self.ruta = Path(ruta)
		self._ejecutor = ejecutor
		self.backend: str | None = None

	def _ejecutar(self, argumentos: list[str], backend: str | None = None, **opciones) -> ResultadoProceso:
		base = [str(self.ruta)]
		if backend or self.backend:
			base += ["--usb-backend", backend or self.backend]
		return self._ejecutor.ejecutar([*base, *argumentos], **opciones)

	def version(self) -> str:
		resultado = self._ejecutar(["--version"], tiempo=20)
		return (resultado.salida or resultado.errores).strip().splitlines()[0] if resultado.texto.strip() else ""

	def detectar(self) -> bool:
		"""¿Hay un Samsung en modo Download? Prueba los dos modos USB y recuerda el que funciona."""
		for backend in ([self.backend] if self.backend else list(BACKENDS)):
			resultado = self._ejecutar(["detect"], backend=backend, tiempo=20)
			if resultado.correcto and "not" not in resultado.texto.lower() and "error" not in resultado.texto.lower():
				self.backend = backend
				return True
		return False

	def flashear_recovery(self, particiones: list[str], imagen: Path, al_linea: Callable[[str, str], None] | None = None) -> ResultadoProceso:
		"""Escribe el recovery sin reiniciar (``--no-reboot``), como dice la wiki."""
		argumentos = ["flash"]
		for particion in particiones:
			if particion not in PARTICIONES_PERMITIDAS:
				raise PermissionError(f"La partición «{particion}» no se puede escribir en un Samsung desde esta aplicación.")
			argumentos += ["--partition", particion, str(imagen)]
		argumentos.append("--no-reboot")
		return self._ejecutar(argumentos, tiempo=600, al_linea=al_linea)


def particiones_recovery(nombre: str, es_ab: bool) -> list[str]:
	"""``recovery`` → ``["RECOVERY"]`` o ``["RECOVERY_A", "RECOVERY_B"]``."""
	base = nombre.upper()
	return [f"{base}_A", f"{base}_B"] if es_ab else [base]


def localizar(carpeta_bin: Path) -> Path | None:
	ruta = carpeta_bin / "samloader" / "samloader.exe"
	return ruta if ruta.is_file() else None


def instalar(carpeta_bin: Path, descargar: Callable[[str, Path], None]) -> Path:
	"""Descarga el zip oficial, comprueba su SHA-256 fijado y extrae ``samloader.exe``."""
	destino = carpeta_bin / "samloader"
	destino.mkdir(parents=True, exist_ok=True)
	archivo_zip = destino / f"samloader-v{VERSION}-windows-x86_64.zip"
	descargar(URL_WINDOWS, archivo_zip)
	calculado = hashlib.sha256(archivo_zip.read_bytes()).hexdigest()
	if calculado != SHA256_WINDOWS:
		archivo_zip.unlink(missing_ok=True)
		raise ValueError(f"samloader: el SHA-256 no coincide ({calculado}).")
	with zipfile.ZipFile(archivo_zip) as zipf:
		candidatos = [i for i in zipf.infolist() if Path(i.filename).name.lower() == "samloader.exe" and ".." not in i.filename]
		if not candidatos:
			raise ValueError("samloader: el zip no contiene samloader.exe")
		(destino / "samloader.exe").write_bytes(zipf.read(candidatos[0]))
		for licencia in (i for i in zipf.infolist() if "license" in Path(i.filename).name.lower() and ".." not in i.filename):
			(destino / Path(licencia.filename).name).write_bytes(zipf.read(licencia))
	archivo_zip.unlink()
	(destino / "origen.json").write_text(
		json.dumps({"programa": "samloader-rs", "version": VERSION, "url": URL_WINDOWS, "sha256_zip": SHA256_WINDOWS, "licencia": "Apache-2.0 (y MIT por Heimdall)"}, indent=1),
		encoding="utf-8",
	)
	return destino / "samloader.exe"
