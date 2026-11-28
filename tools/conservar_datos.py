"""Conserva los datos personales de la versión compilada entre compilaciones.

Uso::

	python tools/conservar_datos.py apartar   (antes de limpiar build/)
	python tools/conservar_datos.py devolver  (después de empaquetar)

Quien prueba la versión compilada genera en ``build/<app>/data`` cosas que no
se pueden perder: la clave ADB propia (la que el teléfono tiene autorizada),
la configuración, las sesiones de instalación, los registros y las
descargas. Antes, ``setup_cx.py`` borraba ``build/<app>`` entero y con él
todo eso.

``apartar`` MUEVE (no copia ni borra) esas carpetas a ``conservado_de_build/``
en la raíz del proyecto (fuera de ``build/``, que ``entorno.bat limpiar`` borra,
y fuera de Git). Si ya había algo apartado de una compilación que falló, no
se sobrescribe: se completa. ``devolver`` las vuelve a poner en su sitio
cuando ya se ha comprobado y empaquetado la versión, porque el ZIP nunca
debe llevar datos personales.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
NOMBRE_APP = "InstaladorAndroidAccesible"
DATA_COMPILADA = RAIZ / "build" / NOMBRE_APP / "data"
CONSERVADO = RAIZ / "conservado_de_build"
PERSONALES = ("adb", "config", "sessions", "logs", "backups", "downloads", "cache", "db")


def _fusionar(origen: Path, destino: Path) -> None:
	"""Mueve ``origen`` a ``destino``; si ``destino`` existe, mueve solo lo que falte."""
	if not destino.exists():
		destino.parent.mkdir(parents=True, exist_ok=True)
		shutil.move(str(origen), str(destino))
		return
	for hijo in origen.iterdir():
		_fusionar(hijo, destino / hijo.name)
	if origen.is_dir() and not any(origen.iterdir()):
		origen.rmdir()


def apartar() -> int:
	movidas = []
	for nombre in PERSONALES:
		carpeta = DATA_COMPILADA / nombre
		if carpeta.is_dir() and any(carpeta.iterdir()):
			_fusionar(carpeta, CONSERVADO / nombre)
			movidas.append(nombre)
	if movidas:
		print(f"Datos personales de la versión compilada apartados en {CONSERVADO}: {', '.join(movidas)}")
	return 0


def devolver() -> int:
	if not CONSERVADO.is_dir():
		return 0
	if not DATA_COMPILADA.is_dir():
		print(f"No existe {DATA_COMPILADA}: los datos siguen en {CONSERVADO}.")
		return 1
	devueltas = []
	for carpeta in sorted(CONSERVADO.iterdir()):
		destino = DATA_COMPILADA / carpeta.name
		if destino.exists():
			# Lo que creó la comprobación de arranque se aparta con otro nombre: nunca se borra nada.
			aparte = destino.with_name(destino.name + ".nueva")
			if aparte.exists():
				_fusionar(destino, aparte)
			else:
				destino.rename(aparte)
		shutil.move(str(carpeta), str(destino))
		devueltas.append(carpeta.name)
	if not any(CONSERVADO.iterdir()):
		CONSERVADO.rmdir()
	print(f"Datos personales devueltos a {DATA_COMPILADA}: {', '.join(devueltas)}")
	return 0


if __name__ == "__main__":
	orden = sys.argv[1] if len(sys.argv) > 1 else ""
	if orden == "apartar":
		sys.exit(apartar())
	if orden == "devolver":
		sys.exit(devolver())
	print(__doc__)
	sys.exit(2)
