"""Compilación con cx_Freeze: ``python setup_cx.py build`` (``--debug`` = con consola).

Genera ``build/InstaladorAndroidAccesible`` con:

- El ejecutable sin consola (``base="gui"``).
- Los runtimes de Visual C++ (``include_msvcr``), para que arranque en un
  Windows recién instalado sin el redistribuible.
- Una carpeta ``data`` LIMPIA por lista blanca: solo lo que hace falta para
  arrancar. Nunca configuración, registros ni nada generado al probar.
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

from cx_Freeze import Executable, setup

RAIZ = Path(__file__).resolve().parent

# ── CONFIGURACIÓN DEL PROYECTO ───────────────────────────────────────────────

NOMBRE_APP = "InstaladorAndroidAccesible"
EJECUTABLE = "InstaladorAndroidAccesible.exe"
DESCRIPCION = "Instalador de ROMs Android accesible con lector de pantalla"
ICONO = RAIZ / "data" / "icons" / "app.ico"

# Subcarpetas de data/ que SÍ se distribuyen (lista blanca).
DATA_DISTRIBUIBLE = ["bin", "sounds", "locales", "docs", "icons", "plugins", "catalogo"]
# Subcarpetas que JAMÁS pueden distribuirse: si alguien las añade arriba, se para.
DATA_PROHIBIDO = {"config", "logs", "db", "cache", "temp", "sessions", "backups", "downloads", "adb", "tools"}
# Archivos que nunca se copian aunque estén en una carpeta distribuible.
PATRONES_EXCLUIDOS = ("__pycache__", "*.pyc", "*.log", "*.tmp", "*.bak", "*.db", "*.key", ".gitkeep", "desktop.ini", "Thumbs.db")

PAQUETES = ["wx", "app", "requests", "certifi", "urllib3", "idna", "charset_normalizer", "yaml", "cryptography"]
PAQUETES_OPCIONALES = ["accessible_output2"]
EXCLUDES = ["tkinter", "unittest", "pydoc_data", "pip", "pytest", "_pytest", "ruff", "cx_Freeze"]

# ─────────────────────────────────────────────────────────────────────────────

DESTINO = RAIZ / "build" / NOMBRE_APP


def corregir_python3t() -> None:
	"""Pone en la compilación el ``python3t.dll`` correcto (Python 3.15, ABI estable «abi3t»).

	Las extensiones abi3t (por ejemplo, la parte en Rust de cryptography) se
	enlazan con ``python3t.dll``. En un Python normal (con GIL), el bueno es
	``<python>/abi3t-compat/python3t.dll``, que redirige a ``python315.dll``.
	cx_Freeze copia el de la raíz, que redirige a ``python315t.dll`` (el
	intérprete free-threaded, que no se incluye): la extensión no cargaba y
	la versión compilada no podía verificar las firmas de las actualizaciones.
	"""
	import sysconfig

	if sysconfig.get_config_var("Py_GIL_DISABLED"):
		return  # en un Python free-threaded el de la raíz es el correcto
	compat = Path(sys.base_prefix) / "abi3t-compat" / "python3t.dll"
	destino = DESTINO / "python3t.dll"
	if compat.is_file() and destino.is_file():
		shutil.copy2(compat, destino)
		print(f"python3t.dll sustituido por el adaptador abi3t-compat ({compat}).")
	elif destino.is_file():
		print(f"AVISO: no se encontró {compat}; las extensiones abi3t pueden no cargar.")


def leer_version() -> str:
	"""Lee APP_VERSION con una expresión regular: importar la app arrastraría wx."""
	texto = (RAIZ / "app" / "core" / "version.py").read_text(encoding="utf-8")
	coincidencia = re.search(r"APP_VERSION\s*=\s*[\"']([^\"']+)[\"']", texto)
	return coincidencia.group(1) if coincidencia else "0.0.0"


def _excluido(ruta: Path) -> bool:
	return any(Path(parte).match(patron) for parte in ruta.parts for patron in PATRONES_EXCLUIDOS)


def archivos_de_data() -> list[tuple[str, str]]:
	"""Lista ``include_files`` de data/ archivo a archivo, filtrando lo excluido."""
	prohibidas = DATA_PROHIBIDO.intersection(DATA_DISTRIBUIBLE)
	if prohibidas:
		raise SystemExit("ERROR: DATA_DISTRIBUIBLE incluye carpetas personales: " + ", ".join(sorted(prohibidas)))
	resultado = []
	for nombre in DATA_DISTRIBUIBLE:
		carpeta = RAIZ / "data" / nombre
		for archivo in sorted(carpeta.rglob("*")) if carpeta.is_dir() else []:
			relativo = archivo.relative_to(RAIZ)
			if archivo.is_file() and not _excluido(relativo):
				resultado.append((str(archivo), relativo.as_posix()))
	return resultado


def _disponible(modulo: str) -> bool:
	import importlib.util

	return importlib.util.find_spec(modulo) is not None


if __name__ == "__main__":
	MODO_DEBUG = "--debug" in sys.argv
	if MODO_DEBUG:
		sys.argv.remove("--debug")
	if any(orden.startswith("build") for orden in sys.argv[1:]) and not (RAIZ / "data" / "bin" / "platform-tools" / "adb.exe").is_file():
		raise SystemExit("ERROR: faltan las Platform-Tools en data/bin. Ejecute antes: python tools/preparar_binarios.py")
	if any(orden.startswith("build") for orden in sys.argv[1:]) and DESTINO.exists():
		# Si se probó la copia compilada, su data/ tiene la clave ADB que el teléfono
		# autorizó, la configuración, las sesiones y las descargas: se APARTAN antes
		# de limpiar (tools/conservar_datos.py) y entorno.bat las devuelve al final.
		sys.path.insert(0, str(RAIZ / "tools"))
		import conservar_datos

		conservar_datos.apartar()
		print(f"Limpiando la compilación anterior: {DESTINO}")
		try:
			shutil.rmtree(DESTINO)
		except OSError as error:
			raise SystemExit(
				f"ERROR: no se pudo limpiar {DESTINO} ({error}). Cierre la versión compilada y el servidor de adb "
				f"(adb kill-server) y vuelva a compilar. Los datos personales están a salvo en {conservar_datos.CONSERVADO}."
			) from error

	resultado_setup = setup(
		name=NOMBRE_APP,
		version=leer_version(),
		description=DESCRIPCION,
		options={
			"build_exe": {
				"build_exe": str(DESTINO),
				"packages": PAQUETES + [p for p in PAQUETES_OPCIONALES if _disponible(p)],
				"excludes": EXCLUDES,
				"include_files": archivos_de_data(),
				"include_msvcr": True,
				# Trazas con rutas relativas, sin las carpetas del equipo donde se compiló.
				"replace_paths": [("*", "")],
				# optimize=2 quita las docstrings y rompe bibliotecas que las leen.
				"optimize": 1,
			}
		},
		executables=[
			Executable(
				script=str(RAIZ / "main.py"),
				base=None if MODO_DEBUG else "gui",
				target_name=EJECUTABLE,
				icon=str(ICONO) if ICONO.is_file() else None,
			)
		],
	)

	if any(orden.startswith("build") for orden in sys.argv[1:]):
		corregir_python3t()
