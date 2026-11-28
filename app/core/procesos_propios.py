"""Cierre de las herramientas de ESTA instalación (adb, fastboot, samloader).

El servidor de adb sigue vivo cuando se cierra el programa que lo arrancó. En
una aplicación portable eso bloquea sus propios archivos: la actualización no
podía sustituir ``data/bin/platform-tools/adb.exe`` y volvía atrás («fallo
de copia»), y la carpeta tampoco se podía mover ni borrar.

Regla: al cerrar la aplicación (y antes de actualizarla) se detiene siempre
el servidor de adb con ``adb kill-server`` y, si después queda vivo algún
``adb.exe``, ``fastboot.exe`` o ``samloader.exe`` cuya ruta está dentro de las
carpetas de herramientas de esta instalación, se cierra a la fuerza. Los
procesos se eligen por su RUTA: nunca se toca el adb de Android Studio ni el
de otros programas.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import time
from pathlib import Path

log = logging.getLogger(__name__)

NOMBRES = ("adb.exe", "fastboot.exe", "samloader.exe")
_SIN_VENTANA = 0x08000000


def _powershell() -> Path:
	return Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"


def listar(carpetas: list[Path]) -> list[tuple[int, str]]:
	"""(pid, ruta) de las herramientas que se ejecutan desde ``carpetas``."""
	if os.name != "nt":
		return []
	orden = (
		"Get-CimInstance Win32_Process -Filter \"Name='adb.exe' OR Name='fastboot.exe' OR Name='samloader.exe'\" "
		"| Select-Object ProcessId, ExecutablePath | ConvertTo-Json -Compress"
	)
	try:
		resultado = subprocess.run(
			[str(_powershell()), "-NoProfile", "-NonInteractive", "-Command", orden],
			capture_output=True,
			text=True,
			encoding="utf-8",
			errors="replace",
			timeout=20,
			creationflags=_SIN_VENTANA,
			stdin=subprocess.DEVNULL,
		)
	except (OSError, subprocess.TimeoutExpired):
		log.warning("No se pudo listar los procesos de herramientas", exc_info=True)
		return []
	texto = resultado.stdout.strip()
	if not texto:
		return []
	try:
		datos = json.loads(texto)
	except ValueError:
		return []
	if isinstance(datos, dict):
		datos = [datos]
	raices = [str(Path(c).resolve()).lower().rstrip("\\") + "\\" for c in carpetas if c]
	propios = []
	for proceso in datos:
		ruta = str(proceso.get("ExecutablePath") or "")
		if ruta and any(ruta.lower().startswith(r) for r in raices):
			propios.append((int(proceso.get("ProcessId") or 0), ruta))
	return propios


def detener(carpetas: list[Path], ruta_adb: Path | None, entorno: dict[str, str] | None = None) -> int:
	"""Detiene el servidor de adb y las herramientas propias que sigan vivas. Devuelve cuántas quedaban."""
	propios = listar(carpetas)
	if not propios:
		return 0
	if ruta_adb and Path(ruta_adb).is_file() and any(Path(r).name.lower() == "adb.exe" for _p, r in propios):
		try:
			subprocess.run(
				[str(ruta_adb), "kill-server"],
				capture_output=True,
				timeout=10,
				env={**os.environ, **(entorno or {})},
				creationflags=_SIN_VENTANA,
				stdin=subprocess.DEVNULL,
			)
		except (OSError, subprocess.TimeoutExpired):
			log.warning("adb kill-server no respondió", exc_info=True)
		for _intento in range(10):
			if not listar(carpetas):
				log.info("Servidor de adb detenido al cerrar.")
				return len(propios)
			time.sleep(0.3)
	taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
	for pid, ruta in listar(carpetas):
		try:
			subprocess.run([str(taskkill), "/F", "/PID", str(pid)], capture_output=True, timeout=10, creationflags=_SIN_VENTANA, stdin=subprocess.DEVNULL)
			log.info("Herramienta propia cerrada a la fuerza: %s (PID %s)", Path(ruta).name, pid)
		except (OSError, subprocess.TimeoutExpired):
			log.warning("No se pudo cerrar %s (PID %s)", ruta, pid, exc_info=True)
	return len(propios)
