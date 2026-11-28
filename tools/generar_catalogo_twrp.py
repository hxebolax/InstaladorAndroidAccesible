"""Genera ``data/catalogo/twrp_dispositivos.json`` con la lista oficial de TWRP.

Uso (desde la raíz del proyecto)::

	python tools/generar_catalogo_twrp.py --twrpme <carpeta del clon de twrpme>

Si no se indica ``--twrpme``, se clona (superficialmente) TeamWin/twrpme en
``build/twrpme``; si esa carpeta ya existe, se reutiliza tal cual.

La web oficial de TWRP (https://twrp.me) se construye con Jekyll a partir del
repositorio TeamWin/twrpme. Cada teléfono es un archivo
``_<oem>/<ficha>.markdown`` con una cabecera YAML (``layout: device``,
``codename``, ``oem``, ``downloadfolder``, ``supportstatus``, ``maintainer``...).
Las fichas de ``_oem/`` son las páginas índice de cada fabricante y se omiten.

Algunas fichas agrupan varios codenames en el mismo campo
(«cheeseburger/dumpling», «X00T, X00TD», «instantnoodle & instantnoodlep»);
se separan y cada codename recibe su propia entrada con los datos de la ficha.
Si un codename aparece en varias fichas (a veces de fabricantes distintos),
gana la que tenga ``supportstatus: Current`` (o la primera en orden
alfabético) y las demás se guardan completas en ``otras_fichas``; conviene
comprobar el campo ``oem`` antes de usar una entrada. Los codenames se
conservan tal como los escribe TeamWin (mayúsculas incluidas).

La página pública de cada ficha es ``https://twrp.me/<carpeta sin _>/<ficha>.html``
y las descargas están en ``https://dl.twrp.me/<downloadfolder>/``.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
DESTINO = RAIZ / "data" / "catalogo" / "twrp_dispositivos.json"
URL_TWRPME = "https://github.com/TeamWin/twrpme"

# Separadores de varios codenames en un mismo campo.
_SEPARADORES = re.compile(r"\s*(?:[,/&;|]|\s+(?:or|and|y)\s+)\s*|\s+")
_CABECERA = re.compile(r"\A﻿?---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.DOTALL)


def leer_cabecera(texto: str) -> dict:
	"""Devuelve el front-matter YAML de un archivo markdown de Jekyll.

	Si el YAML no es válido, se recurre a una lectura simple «clave: valor»
	línea a línea para no perder la ficha.
	"""
	coincidencia = _CABECERA.match(texto.replace("\r\n", "\n"))
	if not coincidencia:
		return {}
	bloque = coincidencia.group(1)
	try:
		datos = yaml.safe_load(bloque)
		if isinstance(datos, dict):
			return datos
	except yaml.YAMLError:
		pass
	datos = {}
	for linea in bloque.splitlines():
		if ":" in linea and not linea.startswith((" ", "\t", "#")):
			clave, valor = linea.split(":", 1)
			datos[clave.strip()] = valor.strip().strip("\"'")
	return datos


def separar_codenames(valor) -> list[str]:
	"""Separa un campo ``codename`` que puede contener varios nombres."""
	if valor is None:
		return []
	if isinstance(valor, list):
		piezas = [str(v) for v in valor]
	else:
		piezas = [str(valor)]
	resultado = []
	for pieza in piezas:
		for nombre in _SEPARADORES.split(pieza.strip()):
			nombre = nombre.strip().strip("\"'()")
			if nombre and nombre not in resultado:
				resultado.append(nombre)
	return resultado


def _texto(valor) -> str:
	"""Convierte un valor de YAML en texto limpio (o cadena vacía)."""
	if valor is None:
		return ""
	if isinstance(valor, list):
		return ", ".join(str(v).strip() for v in valor)
	return str(valor).strip()


def _commit(carpeta: Path) -> str:
	"""Devuelve el SHA del commit del clon, o cadena vacía si no es un clon git."""
	try:
		return subprocess.run(["git", "-C", str(carpeta), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
	except (OSError, subprocess.CalledProcessError):
		return ""


def generar(carpeta: Path) -> dict:
	"""Recorre ``_<oem>/*.markdown`` del clon de twrpme y construye el catálogo."""
	dispositivos: dict[str, dict] = {}
	fichas_leidas = 0
	for archivo in sorted(carpeta.glob("_*/*.markdown")):
		coleccion = archivo.parent.name
		if coleccion == "_oem":
			continue
		try:
			datos = leer_cabecera(archivo.read_text(encoding="utf-8", errors="replace"))
		except OSError as error:
			print(f"Aviso: {archivo} no se pudo leer: {error}", file=sys.stderr)
			continue
		if _texto(datos.get("layout")) != "device":
			continue
		codenames = separar_codenames(datos.get("codename"))
		if not codenames:
			print(f"Aviso: {coleccion}/{archivo.name} no tiene codename", file=sys.stderr)
			continue
		fichas_leidas += 1
		ruta = f"{coleccion}/{archivo.name}"
		entrada_base = {
			"oem": _texto(datos.get("oem")),
			"nombre": _texto(datos.get("title")),
			"downloadfolder": _texto(datos.get("downloadfolder")),
			"supportstatus": _texto(datos.get("supportstatus")),
			"maintainer": _texto(datos.get("maintainer")),
			"ficha": ruta,
			"pagina": f"https://twrp.me/{coleccion[1:]}/{archivo.stem}.html",
		}
		if len(codenames) > 1:
			entrada_base["codenames_ficha"] = codenames
		for codename in codenames:
			entrada = dict(entrada_base)
			previa = dispositivos.get(codename)
			if previa is None:
				dispositivos[codename] = entrada
				continue
			# Codename repetido en otra ficha (a veces de otro fabricante, p. ej.
			# «odin» es Sony Xperia ZL y Xiaomi Mi Mix 4): se queda como principal
			# la «Current» y la otra se guarda entera en «otras_fichas» para que
			# quien consulte pueda elegir por fabricante.
			if previa["supportstatus"].lower() != "current" and entrada["supportstatus"].lower() == "current":
				otras = previa.pop("otras_fichas", [])
				entrada["otras_fichas"] = otras + [previa]
				dispositivos[codename] = entrada
			else:
				previa.setdefault("otras_fichas", []).append(entrada)
	return {
		"esquema": 1,
		"origen": URL_TWRPME,
		"commit": _commit(carpeta),
		"generado": datetime.now().strftime("%Y-%m-%d"),
		"nota": f"Lista oficial de dispositivos de TWRP (twrp.me) leída de {fichas_leidas} fichas. Descargas en https://dl.twrp.me/<downloadfolder>/.",
		"dispositivos": dict(sorted(dispositivos.items(), key=lambda par: par[0].lower())),
	}


def main(argumentos: list[str] | None = None) -> int:
	analizador = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	analizador.add_argument("--twrpme", type=Path, help="Carpeta de un clon de TeamWin/twrpme")
	analizador.add_argument("--salida", type=Path, default=DESTINO, help="Archivo JSON de destino")
	opciones = analizador.parse_args(argumentos)
	carpeta = opciones.twrpme
	if carpeta is None:
		carpeta = RAIZ / "build" / "twrpme"
		if not carpeta.exists():
			carpeta.parent.mkdir(parents=True, exist_ok=True)
			subprocess.run(["git", "clone", "--depth", "1", URL_TWRPME, str(carpeta)], check=True)
	if not carpeta.is_dir():
		print(f"Error: no existe la carpeta {carpeta}", file=sys.stderr)
		return 2
	catalogo = generar(carpeta)
	opciones.salida.parent.mkdir(parents=True, exist_ok=True)
	opciones.salida.write_text(json.dumps(catalogo, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
	print(f"{len(catalogo['dispositivos'])} codenames escritos en {opciones.salida}")
	return 0


if __name__ == "__main__":
	sys.exit(main())
