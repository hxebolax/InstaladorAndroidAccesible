"""Coherencia del proyecto: versión única, data limpia, rutas portables y .bat correcto."""

from __future__ import annotations

import ast
import re

from app.core import paths
from app.core.version import APP_VERSION, ID_APLICACION

from .conftest import RAIZ


def _constantes_de(archivo):
	arbol = ast.parse(archivo.read_text(encoding="utf-8"))
	valores = {}
	for nodo in arbol.body:
		if isinstance(nodo, ast.Assign) and len(nodo.targets) == 1 and isinstance(nodo.targets[0], ast.Name):
			try:
				valores[nodo.targets[0].id] = ast.literal_eval(nodo.value)
			except ValueError:
				continue
	return valores


def test_version_unica():
	texto = (RAIZ / "pyproject.toml").read_text(encoding="utf-8")
	coincidencia = re.search(r'^version\s*=\s*"([^"]+)"', texto, re.MULTILINE)
	assert coincidencia and coincidencia.group(1) == APP_VERSION


def test_setup_cx_coherente_y_limpio():
	setup = RAIZ / "setup_cx.py"
	constantes = _constantes_de(setup)
	assert constantes["NOMBRE_APP"] == ID_APLICACION
	assert constantes["EJECUTABLE"] == f"{ID_APLICACION}.exe"
	assert not set(constantes["DATA_DISTRIBUIBLE"]) & constantes["DATA_PROHIBIDO"]
	assert '"include_msvcr": True' in setup.read_text(encoding="utf-8")


def test_data_personal_no_se_distribuye_ni_se_sube_a_git():
	"""Las carpetas generadas al usar la aplicación nunca viajan: ni en la compilación ni en Git."""
	constantes = _constantes_de(RAIZ / "setup_cx.py")
	distribuible = set(constantes["DATA_DISTRIBUIBLE"])
	prohibido = set(constantes["DATA_PROHIBIDO"])
	assert not distribuible & prohibido
	ignorado = (RAIZ / ".gitignore").read_text(encoding="utf-8")
	for carpeta in prohibido:
		assert f"data/{carpeta}/" in ignorado, f"Falta data/{carpeta}/ en .gitignore"
	assert "adjuntos/" in ignorado
	assert "data/bin/platform-tools/" in ignorado


def test_rutas_portables(datos_temporales):
	assert paths.ruta_base() == RAIZ
	assert paths.ruta_datos() == datos_temporales
	assert paths.ruta_registros() == datos_temporales / "logs"


def test_bat_crlf_sin_bom():
	datos = (RAIZ / "entorno.bat").read_bytes()
	assert not datos.startswith(b"\xef\xbb\xbf")
	assert b"\n" not in datos.replace(b"\r\n", b"")
	assert f'set "NOMBRE_APP={ID_APLICACION}"'.encode() in datos
