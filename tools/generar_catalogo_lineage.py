"""Genera ``data/catalogo/dispositivos_lineage.json`` a partir de la wiki de LineageOS.

Uso (desde la raíz del proyecto)::

	python tools/generar_catalogo_lineage.py --wiki <carpeta del clon de lineage_wiki>

Si no se indica ``--wiki``, se clona (superficialmente) en ``build/lineage_wiki``.
Solo se copian los campos que usa el planificador; el JSON resultante viaja
con el programa y se puede regenerar en cualquier momento. La aplicación,
además, puede descargar la ficha de un único teléfono desde GitHub.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

RAIZ = Path(__file__).resolve().parent.parent
DESTINO = RAIZ / "data" / "catalogo" / "dispositivos_lineage.json"
URL_WIKI = "https://github.com/LineageOS/lineage_wiki.git"

from app.catalogo.fichas import convertir_ficha as ficha  # noqa: E402


def generar(carpeta_wiki: Path) -> dict:
	"""Lee todas las fichas ``_data/devices/*.yml``."""
	dispositivos = {}
	for archivo in sorted((carpeta_wiki / "_data" / "devices").glob("*.yml")):
		try:
			datos = yaml.safe_load(archivo.read_text(encoding="utf-8")) or {}
		except yaml.YAMLError as error:
			print(f"Aviso: {archivo.name} no se pudo leer: {error}", file=sys.stderr)
			continue
		if not isinstance(datos, dict) or "codename" not in datos:
			continue
		clave = archivo.stem  # incluye variantes (A6020_variant1)
		dispositivos[clave] = ficha(datos)
	commit = ""
	try:
		commit = subprocess.run(["git", "-C", str(carpeta_wiki), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
	except (OSError, subprocess.CalledProcessError):
		pass
	return {
		"esquema": 1,
		"origen": "https://github.com/LineageOS/lineage_wiki",
		"commit": commit,
		"generado": datetime.now(UTC).strftime("%Y-%m-%d"),
		"nota": "Datos de la wiki oficial de LineageOS (licencia CC BY-SA 3.0). Las recetas se generan a partir de estos campos y quedan como «documentadas» hasta revisarlas.",
		"dispositivos": dispositivos,
	}


def main(argumentos: list[str] | None = None) -> int:
	analizador = argparse.ArgumentParser(description=__doc__)
	analizador.add_argument("--wiki", type=Path, help="Carpeta de un clon de lineage_wiki")
	opciones = analizador.parse_args(argumentos)
	carpeta = opciones.wiki
	if carpeta is None:
		carpeta = RAIZ / "build" / "lineage_wiki"
		if not carpeta.exists():
			subprocess.run(["git", "clone", "--depth", "1", URL_WIKI, str(carpeta)], check=True)
	catalogo = generar(carpeta)
	DESTINO.parent.mkdir(parents=True, exist_ok=True)
	DESTINO.write_text(json.dumps(catalogo, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8", newline="\n")
	print(f"{len(catalogo['dispositivos'])} dispositivos escritos en {DESTINO}")
	return 0


if __name__ == "__main__":
	sys.exit(main())
