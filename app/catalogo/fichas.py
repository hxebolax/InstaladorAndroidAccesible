"""Conversión de una ficha YAML de la wiki de LineageOS a los campos que usa la aplicación.

La usan la herramienta ``tools/generar_catalogo_lineage.py`` y la actualización
de una ficha desde la aplicación: así ambas guardan exactamente lo mismo.
"""

from __future__ import annotations

CAMPOS = (
	"codename",
	"vendor",
	"vendor_short",
	"name",
	"models",
	"type",
	"architecture",
	"is_ab_device",
	"is_ab_rdap",
	"install_method",
	"recovery_partition_name",
	"recovery_boot",
	"download_boot",
	"recovery_reboot",
	"before_install",
	"before_recovery_install",
	"before_lineage_install",
	"custom_unlock_cmd",
	"no_oem_unlock_switch",
	"needs_fastboot_boot",
	"requires_fastbootd",
	"uses_twrp",
	"custom_recovery_link",
	"custom_recovery_codename",
	"has_no_usb",
	"current_branch",
	"versions",
	"maintainers",
	"firmware_update",
	"required_bootloader",
	"soc",
	"release",
	"quirks",
	"migrated_to",
)


def _normalizar(valor):
	"""YAML puede dar fechas o números: el JSON guarda texto o listas simples."""
	if isinstance(valor, dict):
		return {str(k): _normalizar(v) for k, v in valor.items()}
	if isinstance(valor, list):
		return [_normalizar(v) for v in valor]
	if isinstance(valor, (int, float, bool)) or valor is None:
		return valor
	return str(valor)


def convertir_ficha(datos: dict) -> dict:
	"""Campos útiles de una ficha de dispositivo."""
	resultado = {campo: _normalizar(datos[campo]) for campo in CAMPOS if campo in datos}
	if "current_branch" in resultado:
		resultado["current_branch"] = str(resultado["current_branch"])
	return resultado
