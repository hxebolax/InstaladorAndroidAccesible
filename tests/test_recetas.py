"""Recetas: qué rutas de instalación tiene cada teléfono."""

from __future__ import annotations

import pytest

from app.catalogo import recetas


@pytest.mark.parametrize(("codename", "fabricante", "esperado"), [("berlin", "Motorola", False), ("sunstone", "Amazon", False), ("tulip", "ZTE", False), ("enchilada", "OnePlus", True), ("deb", "Google", True), ("cebu", "Lenovo", True), ("RMX1801", "Realme", True), ("z2_plus", "ZUK", True)])
def test_twrp_solo_del_mismo_fabricante(codename, fabricante, esperado):
	assert (recetas.twrp_de(codename, fabricante) is not None) is esperado


def test_pixel_9_tiene_grapheneos_y_lineageos():
	compatibilidad = recetas.compatibilidad("tokay")
	rutas = {r.id for r in compatibilidad.rutas}
	assert "grapheneos_fastboot" in rutas and "lineage_recovery" in rutas
	assert compatibilidad.mejor.id == "grapheneos_fastboot"
	assert compatibilidad.desbloqueo == "fastboot"


def test_oneplus_6_es_autonomo_con_twrp():
	compatibilidad = recetas.compatibilidad("enchilada")
	assert compatibilidad.mejor.id == "twrp_temporal" and compatibilidad.mejor.autonomia == "autonoma"


def test_todos_los_telefonos_tienen_una_respuesta():
	todos = recetas.todos()
	assert len(todos) > 600
	compatibles = [c for c in todos if c.compatible]
	assert len(compatibles) > 550
	assert all(c.motivo_no_compatible for c in todos if not c.compatible)


def test_perfiles_generados_para_todos_los_compatibles():
	from app.core import paths

	carpeta = paths.ruta_catalogo() / "perfiles" / "generados"
	generados = {p.stem for p in carpeta.glob("*.json")}
	compatibles = {c.codename for c in recetas.todos() if c.compatible}
	assert compatibles <= generados, sorted(compatibles - generados)[:10]


def test_perfil_generado_no_se_hace_pasar_por_revisado():
	from app.catalogo import catalogo

	pixel = catalogo.cargar_perfil("tokay")
	assert pixel.es_generado and not pixel.es_revisado
	assert {s["nombre"] for s in pixel.revisado["sistemas"]} == {"LineageOS", "GrapheneOS"}
	assert pixel.guia("desbloqueo_pixel") is not None
	assert pixel.tecla_bootloader.startswith("Con el teléfono apagado")
	oneplus = catalogo.cargar_perfil("enchilada")
	assert oneplus.es_revisado and not oneplus.es_generado


def test_traduccion_de_las_teclas():
	import importlib.util
	from pathlib import Path

	especificacion = importlib.util.spec_from_file_location("generar_perfiles", Path(__file__).parent.parent / "tools" / "generar_perfiles.py")
	modulo = importlib.util.module_from_spec(especificacion)
	especificacion.loader.exec_module(modulo)
	texto, completo = modulo.traducir_teclas('With the device powered off, hold <kbd>Volume Down</kbd> + <kbd>Power</kbd>. Keep holding both buttons until the word "FASTBOOT" appears on the screen, then release.')
	assert completo and texto.startswith("Con el teléfono apagado, mantenga pulsados a la vez Volumen abajo y encendido.") and "«FASTBOOT»" in texto
	texto, completo = modulo.traducir_teclas("Do a strange dance.")
	assert not completo and "en inglés" in texto


def test_modelos_con_variantes_en_la_wiki():
	"""alioth está en la wiki como alioth_variant1..3: antes no se encontraba."""
	from app.catalogo import catalogo

	perfil = catalogo.cargar_perfil("alioth")
	assert perfil is not None and "POCO F3" in perfil.nombre and "Mi 11X" in perfil.nombre
	assert recetas.compatibilidad("alioth").compatible
	oneplus = catalogo.cargar_perfil("guacamole")
	assert len(oneplus.ficha["variantes"]) == 2
	assert any("T-Mobile" in a for a in oneplus.revisado.get("avisos", []))
