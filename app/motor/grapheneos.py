"""Instalación de GrapheneOS: interpreta ``script.txt`` del zip FIRMADO con una lista blanca.

GrapheneOS publica dentro de cada ``<codename>-install-<versión>.zip`` un
``script.txt`` con la secuencia exacta de fastboot de ese modelo (cambia de un
Pixel a otro). Su instalador web oficial lo interpreta; esta aplicación
también, con estas garantías:

- Solo se lee DESPUÉS de verificar la firma SSHSIG del zip con la clave
  oficial incrustada (``firma_sshsig.CLAVE_GRAPHENEOS``).
- Cada línea se convierte en una operación tipada; un verbo, partición,
  variable o archivo fuera de la lista blanca detiene el plan ANTES de
  escribir nada.
- Los archivos tienen que existir en el zip y no pueden salir de su carpeta.

Equivalencias (instalador web y flash-all.sh de GrapheneOS, 28-11-2026):

- ``check-var X Y`` → ``getvar X`` debe valer Y.
- ``flash P F [other-slot]`` → ``flash [--slot=other] P F``.
- ``toggle-active-slot`` → ``--set-active=other``.
- ``reboot-bootloader`` → ``reboot-bootloader`` y esperar al bootloader.
- ``run-cmd set_active:a`` → ``--set-active=a``; ``run-cmd oem uart disable``.
- ``erase P`` → ``erase P``.
- ``check-requirements android-info.txt`` → ``--disable-super-optimization --skip-reboot update android-info.zip``.
- ``maybe-cancel-snapshot-update`` → si ``getvar snapshot-update-status`` existe y no es ``none``, ``snapshot-update cancel``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

PARTICIONES_FLASH = frozenset({"bootloader", "radio", "avb_custom_key", "boot", "init_boot", "dtbo", "vendor_kernel_boot", "pvmfw", "vendor_boot", "vbmeta", "vbmeta_system", "vbmeta_vendor", "super"})
PARTICIONES_ERASE = frozenset({"avb_custom_key", "fips", "dpm_a", "dpm_b", "userdata", "metadata"})
VARIABLES = frozenset({"product", "slot-count", "max-download-size", "current-slot"})
_ARCHIVO = re.compile(r"^[A-Za-z0-9._\-]+$")


class ScriptNoAdmitido(ValueError):
	"""Una línea de script.txt no está en la lista blanca."""


@dataclass(frozen=True)
class Orden:
	"""Una operación de la instalación de GrapheneOS."""

	verbo: str
	argumentos: tuple[str, ...]
	linea: int
	texto: str

	@property
	def escribe(self) -> bool:
		return self.verbo in ("flash", "erase", "toggle-active-slot", "set-active", "oem-uart-disable", "maybe-cancel-snapshot-update")

	def argumentos_fastboot(self, carpeta: Path) -> list[str] | None:
		"""Argumentos de fastboot (sin ``-s SERIAL``), o ``None`` si la orden no es directa."""
		if self.verbo == "flash":
			particion, archivo, otra = self.argumentos
			return ["flash", *(["--slot=other"] if otra else []), particion, str(carpeta / archivo)]
		if self.verbo == "erase":
			return ["erase", self.argumentos[0]]
		if self.verbo == "toggle-active-slot":
			return ["--set-active=other"]
		if self.verbo == "set-active":
			return [f"--set-active={self.argumentos[0]}"]
		if self.verbo == "oem-uart-disable":
			return ["oem", "uart", "disable"]
		if self.verbo == "check-requirements":
			return ["--disable-super-optimization", "--skip-reboot", "update", str(carpeta / "android-info.zip")]
		return None


def _archivo_seguro(nombre: str, carpeta: Path | None) -> str:
	if not _ARCHIVO.match(nombre) or PurePosixPath(nombre).name != nombre:
		raise ScriptNoAdmitido(f"nombre de archivo no permitido: {nombre}")
	if carpeta is not None and not (carpeta / nombre).is_file():
		raise ScriptNoAdmitido(f"el zip no contiene {nombre}")
	return nombre


def analizar(texto: str, codename: str, carpeta: Path | None = None) -> list[Orden]:
	"""Convierte ``script.txt`` en órdenes tipadas o lanza ``ScriptNoAdmitido``.

	Comprueba además que el script es para ``codename`` (``check-var product``).
	"""
	ordenes: list[Orden] = []
	producto_visto = False
	for numero, cruda in enumerate(texto.splitlines(), 1):
		linea = cruda.strip()
		if not linea or linea.startswith("#"):
			continue
		partes = linea.split()
		verbo, args = partes[0], partes[1:]
		if verbo == "check-var" and len(args) == 2 and args[0] in VARIABLES:
			if args[0] == "product":
				if args[1] != codename:
					raise ScriptNoAdmitido(f"el script es para {args[1]}, no para {codename}")
				producto_visto = True
			ordenes.append(Orden("check-var", tuple(args), numero, linea))
		elif verbo == "flash" and len(args) in (2, 3) and args[0] in PARTICIONES_FLASH and (len(args) == 2 or args[2] == "other-slot"):
			ordenes.append(Orden("flash", (args[0], _archivo_seguro(args[1], carpeta), "1" if len(args) == 3 else ""), numero, linea))
		elif verbo == "erase" and len(args) == 1 and args[0] in PARTICIONES_ERASE:
			ordenes.append(Orden("erase", tuple(args), numero, linea))
		elif verbo == "toggle-active-slot" and not args:
			ordenes.append(Orden("toggle-active-slot", (), numero, linea))
		elif verbo == "reboot-bootloader" and not args:
			ordenes.append(Orden("reboot-bootloader", (), numero, linea))
		elif verbo == "run-cmd" and args in (["set_active:a"], ["set_active:b"]):
			ordenes.append(Orden("set-active", (args[0].split(":")[1],), numero, linea))
		elif verbo == "run-cmd" and args == ["oem", "uart", "disable"]:
			ordenes.append(Orden("oem-uart-disable", (), numero, linea))
		elif verbo == "check-requirements" and args == ["android-info.txt"]:
			if carpeta is not None:
				_archivo_seguro("android-info.zip", carpeta)
			ordenes.append(Orden("check-requirements", tuple(args), numero, linea))
		elif verbo == "maybe-cancel-snapshot-update" and not args:
			ordenes.append(Orden("maybe-cancel-snapshot-update", (), numero, linea))
		else:
			raise ScriptNoAdmitido(f"línea {numero} no admitida: «{linea}»")
	if not producto_visto:
		raise ScriptNoAdmitido("el script no comprueba el producto: no se puede saber para qué teléfono es")
	if not any(o.verbo == "flash" and o.argumentos[0] == "super" for o in ordenes):
		raise ScriptNoAdmitido("el script no instala el sistema (super): formato desconocido")
	return ordenes


def extraer(zip_ruta: Path, destino: Path, al_progresar=None) -> Path:
	"""Extrae el zip de instalación en ``destino`` (sin rutas peligrosas). Devuelve la carpeta con script.txt."""
	import shutil
	import zipfile

	destino.mkdir(parents=True, exist_ok=True)
	with zipfile.ZipFile(zip_ruta) as archivo:
		miembros = [m for m in archivo.infolist() if not m.is_dir()]
		for indice, miembro in enumerate(miembros, 1):
			ruta = PurePosixPath(miembro.filename)
			if ruta.is_absolute() or ".." in ruta.parts:
				raise ScriptNoAdmitido(f"ruta peligrosa en el zip: {miembro.filename}")
			salida = destino.joinpath(*ruta.parts)
			salida.parent.mkdir(parents=True, exist_ok=True)
			if not (salida.is_file() and salida.stat().st_size == miembro.file_size):
				with archivo.open(miembro) as origen, open(salida, "wb") as escrito:
					shutil.copyfileobj(origen, escrito, 4 * 1024 * 1024)
			if al_progresar:
				al_progresar(indice, len(miembros))
	scripts = list(destino.rglob("script.txt"))
	if not scripts:
		raise ScriptNoAdmitido("el zip no contiene script.txt")
	return scripts[0].parent
