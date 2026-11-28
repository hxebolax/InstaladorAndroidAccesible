"""Inventario de dispositivos USB de Windows (solo lectura, sin privilegios).

Sirve para explicar «Windows ve el teléfono pero no tiene controlador» en vez
de un engañoso «no hay teléfono». Se consulta con ``Get-PnpDevice`` en un
PowerShell oculto; la orden es fija (no lleva datos de perfiles ni de
Internet).
"""

from __future__ import annotations

import builtins
import json
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path

from app.transportes.proceso import Ejecutor

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


# Fabricantes USB habituales en teléfonos Android (VID en hexadecimal).
FABRICANTES_USB = {
	"18D1": "Google (ADB y fastboot genéricos)",
	"2A70": "OnePlus",
	"05C6": "Qualcomm",
	"04E8": "Samsung",
	"2717": "Xiaomi",
	"22B8": "Motorola",
	"0FCE": "Sony",
	"12D1": "Huawei",
	"1004": "LG",
	"0BB4": "HTC",
	"17EF": "Lenovo",
	"0B05": "Asus",
	"19D2": "ZTE",
	"22D9": "OPPO / realme",
	"2D95": "vivo",
	"2A45": "Meizu",
	"1EBF": "Fairphone",
	"2B0E": "Nothing",
	"0E8D": "MediaTek",
	"1949": "Amazon",
	"2970": "Wileyfox",
	"2916": "Yota",
	"0489": "Foxconn / Nokia",
	"2E04": "HMD / Nokia",
}

# VID:PID con significado conocido.
INTERFACES_CONOCIDAS = {
	"18D1:D00D": _("fastboot (bootloader)"),
	"18D1:4EE0": _("fastboot"),
	"18D1:4EE7": _("ADB"),
	"18D1:D001": _("ADB en recovery o sideload"),
	"05C6:9008": _("Qualcomm EDL 9008 (descarga de emergencia)"),
	"05C6:900E": _("Qualcomm diagnóstico (volcado de fallo)"),
}

_PATRON_VID_PID = re.compile(r"VID_([0-9A-F]{4})&PID_([0-9A-F]{4})", re.IGNORECASE)

ORDEN_POWERSHELL = (
	"$ErrorActionPreference='SilentlyContinue';"
	"Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'USB\\VID_*' } | "
	"Select-Object InstanceId,FriendlyName,Class,Status,Problem,Service | ConvertTo-Json -Compress"
)


@dataclass
class DispositivoPnp:
	"""Una interfaz USB vista por Windows."""

	instancia: str
	nombre: str
	clase: str
	estado: str
	problema: str
	servicio: str
	vid: str
	pid: str

	@property
	def vid_pid(self) -> str:
		return f"{self.vid}:{self.pid}"

	@property
	def fabricante(self) -> str:
		return FABRICANTES_USB.get(self.vid, "")

	@property
	def interfaz(self) -> str:
		return INTERFACES_CONOCIDAS.get(self.vid_pid, "")

	@property
	def sin_controlador(self) -> bool:
		"""Estado de error o problema 28 (controlador no instalado)."""
		return self.estado.upper() in ("ERROR", "UNKNOWN") or self.problema in ("28", "CM_PROB_FAILED_INSTALL")

	@property
	def es_edl(self) -> bool:
		return self.vid_pid == "05C6:9008"

	@property
	def es_descarga_samsung(self) -> bool:
		"""Modo Download (Odin) de Samsung: 04E8:685D."""
		return self.vid_pid == "04E8:685D"

	def descripcion(self) -> str:
		"""Frase para el diagnóstico."""
		partes = [self.nombre or _("Dispositivo sin nombre"), f"VID:PID {self.vid_pid}"]
		if self.fabricante:
			partes.append(self.fabricante)
		if self.interfaz:
			partes.append(self.interfaz)
		if self.sin_controlador:
			partes.append(_("SIN CONTROLADOR FUNCIONAL"))
		return ", ".join(partes)


def ruta_powershell() -> Path:
	"""PowerShell del sistema por ruta absoluta (nunca el del PATH)."""
	raiz = Path(os.environ.get("SystemRoot", r"C:\Windows"))
	return raiz / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"


def analizar_json(texto: str) -> list[DispositivoPnp]:
	"""Convierte la salida JSON de ``Get-PnpDevice`` en objetos (uno o lista)."""
	texto = texto.strip()
	if not texto:
		return []
	try:
		datos = json.loads(texto)
	except json.JSONDecodeError:
		log.warning("La salida de Get-PnpDevice no es JSON válido.")
		return []
	if isinstance(datos, dict):
		datos = [datos]
	resultado = []
	for entrada in datos:
		if not isinstance(entrada, dict):
			continue
		instancia = str(entrada.get("InstanceId") or "")
		coincidencia = _PATRON_VID_PID.search(instancia)
		if not coincidencia:
			continue
		resultado.append(
			DispositivoPnp(
				instancia=instancia,
				nombre=str(entrada.get("FriendlyName") or ""),
				clase=str(entrada.get("Class") or ""),
				estado=str(entrada.get("Status") or ""),
				problema=str(entrada.get("Problem") or ""),
				servicio=str(entrada.get("Service") or ""),
				vid=coincidencia.group(1).upper(),
				pid=coincidencia.group(2).upper(),
			)
		)
	return resultado


# Clases de Windows que nunca son la interfaz de un teléfono, aunque el
# fabricante también haga móviles (Asus: luces y teclados; Samsung: discos).
CLASES_AJENAS = {
	"HIDCLASS",
	"KEYBOARD",
	"MOUSE",
	"SCSIADAPTER",
	"DISKDRIVE",
	"MEDIA",
	"BLUETOOTH",
	"NET",
	"IMAGE",
	"CAMERA",
	"BIOMETRIC",
	"MONITOR",
	"PRINTER",
	"PORTS",
	"USBDEVICE",
}
# VID que solo usan teléfonos o sus modos de arranque.
VID_SOLO_TELEFONO = {"18D1", "2A70", "05C6", "2717", "22D9", "2D95", "1EBF", "2B0E"}


def es_de_telefono(dispositivo: DispositivoPnp) -> bool:
	"""Interfaces de teléfonos: se descartan periféricos de fabricantes que también hacen móviles."""
	if dispositivo.vid not in FABRICANTES_USB:
		return False
	if dispositivo.clase.upper() in CLASES_AJENAS:
		return False
	if dispositivo.sin_controlador or dispositivo.interfaz:
		return True
	clase = dispositivo.clase.upper()
	if clase in ("ANDROIDUSBDEVICECLASS", "WPD", "ADB", "MODEM"):
		return True
	# Dispositivo compuesto genérico: solo si el fabricante es exclusivo de teléfonos.
	return dispositivo.vid in VID_SOLO_TELEFONO


def inventario(ejecutor: Ejecutor) -> list[DispositivoPnp]:
	"""Interfaces USB de teléfonos presentes ahora mismo."""
	ruta = ruta_powershell()
	if not ruta.is_file():
		log.warning("No se encuentra PowerShell en %s; se omite el inventario de Windows.", ruta)
		return []
	resultado = ejecutor.ejecutar(
		[str(ruta), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ORDEN_POWERSHELL], tiempo=60
	)
	if not resultado.correcto:
		log.warning("Get-PnpDevice no respondió bien (código %s).", resultado.codigo)
	return [d for d in analizar_json(resultado.salida) if es_de_telefono(d)]
