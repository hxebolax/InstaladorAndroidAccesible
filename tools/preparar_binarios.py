"""Prepara ``data/bin`` antes de compilar: descarga Platform-Tools oficiales de Google.

Uso::

	python tools/preparar_binarios.py

- Consulta el repositorio oficial de Google (repository2-3.xml), descarga
  ``platform-tools_rXX-win.zip`` por HTTPS, comprueba el SHA-1 publicado y lo
  extrae en ``data/bin/platform-tools`` con un ``origen.json``.
- No se guardan binarios en Git (están en ``.gitignore``): cualquiera que
  clone el proyecto los obtiene con esta orden, que ``entorno.bat compilar``
  ejecuta sola.
- También descarga samloader-rs (Samsung, modo Download) en
  ``data/bin/samloader`` y comprueba su SHA-256 fijado en el código.
- Las Platform-Tools se distribuyen bajo los términos de Google («Android
  Software Development Kit License»); consúltelos antes de redistribuir la
  compilación.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))


def _samloader(destino: Path) -> None:
	from app.core import descargas
	from app.transportes import samloader

	if samloader.localizar(destino) and "--forzar" not in sys.argv:
		print(f"Ya existe samloader en {destino / 'samloader'}.")
		return
	ruta = samloader.instalar(destino, lambda url, archivo: descargas.descargar(url, archivo, sobrescribir=True))
	print(f"Listo: samloader-rs {samloader.VERSION} en {ruta} (SHA-256 comprobado).")


def main() -> int:
	# Las descargas temporales no deben ir a la data del desarrollador.
	os.environ.setdefault("APP_DATA_DIR", str(Path(tempfile.gettempdir()) / "iaa_preparar_binarios"))
	from app.core import herramientas, paths
	from app.core.version import APP_VERSION, NOMBRE_APLICACION
	from app.core import red

	red.configurar(red.ConfiguracionRed(nombre_app=NOMBRE_APLICACION.replace(" ", ""), version_app=APP_VERSION))
	destino = paths.ruta_recursos() / "bin"
	actual = destino / "platform-tools"
	_samloader(destino)
	if herramientas.completa(actual) and "--forzar" not in sys.argv:
		print(f"Ya existen Platform-Tools en {actual}. Use --forzar para descargarlas de nuevo.")
		return 0

	def progreso(hecho: int, total: int | None) -> None:
		if total:
			print(f"\rDescargando Platform-Tools: {hecho * 100 // total} %", end="", flush=True)

	instaladas = herramientas.descargar_y_instalar(destino, progreso)
	print()
	print(f"Listo: {instaladas.descripcion()}")
	return 0


if __name__ == "__main__":
	sys.exit(main())
