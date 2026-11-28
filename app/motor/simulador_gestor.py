"""Parte del adb simulado que usa el gestor del teléfono (apps y archivos).

Imita las salidas exactas de ``cmd package``, ``pm``, ``find -printf`` y
``stat -f`` de Android 15 para probar el gestor sin un teléfono real.
"""

from __future__ import annotations

import posixpath
from pathlib import Path

from app.transportes.proceso import ResultadoProceso


def _r(args, codigo=0, salida="", errores=""):
	return ResultadoProceso(list(args), codigo, salida=salida, errores=errores)


def apps_iniciales() -> dict[str, dict]:
	return {
		"com.android.settings": {"sistema": True, "ruta": "/system/priv-app/Settings/Settings.apk"},
		"com.android.systemui": {"sistema": True, "ruta": "/system_ext/priv-app/SystemUI/SystemUI.apk"},
		"org.lineageos.trebuchet": {"sistema": True, "ruta": "/system_ext/priv-app/Trebuchet/Trebuchet.apk"},
		"org.lineageos.jelly": {"sistema": True, "ruta": "/product/app/Jelly/Jelly.apk"},
		"org.lineageos.recorder": {"sistema": True, "ruta": "/product/app/Recorder/Recorder.apk"},
		"com.google.android.marvin.talkback": {"sistema": True, "ruta": "/product/app/talkback/talkback.apk"},
		"com.reecedunn.espeak": {"sistema": False, "ruta": "/data/app/~~AbC==/com.reecedunn.espeak-Xy==/base.apk", "instalador": "com.android.shell"},
		"org.fdroid.fdroid": {"sistema": False, "ruta": "/data/app/~~QwE=/org.fdroid.fdroid-1/base.apk", "instalador": "null"},
	}


def archivos_iniciales() -> dict[str, dict[str, tuple[str, int]]]:
	return {
		"/sdcard": {"DCIM": ("d", 4096), "Download": ("d", 4096), "Música con espacios": ("d", 4096), "nota.txt": ("-", 12)},
		"/sdcard/DCIM": {"foto 1.jpg": ("-", 2048000)},
		"/sdcard/Download": {},
		"/sdcard/Música con espacios": {"canción.mp3": ("-", 5000000)},
	}


class GestorAdbSimulado:
	"""Se mezcla con AdbSimulado; necesita ``self.e`` (EstadoSimulado)."""

	def _apps(self) -> dict[str, dict]:
		if not hasattr(self.e, "_apps"):
			self.e._apps = apps_iniciales()
		return self.e._apps

	def _archivos(self) -> dict[str, dict[str, tuple[str, int]]]:
		if not hasattr(self.e, "_archivos"):
			self.e._archivos = archivos_iniciales()
		return self.e._archivos

	@staticmethod
	def _carpeta(ruta: str) -> str:
		ruta = ruta.rstrip("/") or "/"
		return "/sdcard" if ruta in ("/storage/emulated/0", "/sdcard") else ruta

	def _lista_paquetes(self, args: list[str]) -> str:
		lineas = []
		for paquete, datos in self._apps().items():
			if datos.get("quitada") and "-u" not in args:
				continue
			if "-s" in args and not datos["sistema"]:
				continue
			if "-3" in args and datos["sistema"]:
				continue
			if "-d" in args and not datos.get("desactivada"):
				continue
			linea = "package:" + (datos["ruta"] + "=" if "-f" in args else "") + paquete
			if "--show-versioncode" in args:
				linea += " versionCode:" + str(datos.get("version", 100))
			if "-i" in args:
				linea += "  installer=" + datos.get("instalador", "null")
			if "-U" in args:
				linea += " uid:10" + str(abs(hash(paquete)) % 1000).zfill(3)
			lineas.append(linea)
		return "\n".join(lineas) + "\n"

	def shell_citado(self, serial: str, argumentos: list[str], tiempo: float = 0, **_opciones) -> ResultadoProceso:
		a = list(argumentos)
		apps = self._apps()
		paquete = a[-1] if a else ""
		if a[:2] == ["getprop", "ro.build.version.sdk"]:
			return _r(a, 0, "35\n")
		if a[:2] == ["getprop", "ro.product.cpu.abilist"]:
			return _r(a, 0, "arm64-v8a,armeabi-v7a,armeabi\n")
		if a[:2] == ["getprop", "persist.sys.locale"]:
			return _r(a, 0, "es-ES\n")
		if a[:2] == ["wm", "density"]:
			return _r(a, 0, "Physical density: 420\n")
		if a[:3] == ["settings", "get", "secure"]:
			return _r(a, 0, self.e.settings.get("secure/" + a[3], "null") + "\n")
		if a[:3] == ["cmd", "role", "get-role-holders"]:
			return _r(a, 0, "org.lineageos.trebuchet\n" if a[3].endswith("HOME") else "\n")
		if a[:4] == ["cmd", "package", "list", "packages"]:
			return _r(a, 0, self._lista_paquetes(a))
		if paquete not in apps and a[:1] in (["pm"], ["am"]) and a[:2] != ["pm", "path"]:
			return _r(a, 0, "", f"Failure [not installed for 0]")
		if a[:2] == ["pm", "uninstall"]:
			if "--user" in a and apps[paquete]["sistema"]:
				apps[paquete]["quitada"] = True
			else:
				del apps[paquete]
			return _r(a, 0, "Success\n")
		if a[:3] == ["cmd", "package", "install-existing"]:
			if paquete in apps:
				apps[paquete]["quitada"] = False
				return _r(a, 0, f"Package {paquete} installed for user: 0\n")
			return _r(a, 1, "", "Failure [not installed]")
		if a[:2] == ["pm", "disable-user"]:
			apps[paquete]["desactivada"] = True
			return _r(a, 0, f"Package {paquete} new state: disabled-user\n")
		if a[:2] == ["pm", "enable"]:
			apps[paquete]["desactivada"] = False
			return _r(a, 0, f"Package {paquete} new state: enabled\n")
		if a[:2] == ["pm", "clear"]:
			return _r(a, 0, "Success\n")
		if a[:2] == ["am", "force-stop"]:
			return _r(a, 0)
		if a[:2] == ["am", "start"]:
			return _r(a, 0, "Starting: Intent { cmp=" + a[-1] + " }\n")
		if a[:3] == ["cmd", "package", "resolve-activity"]:
			return _r(a, 0, f"{paquete}/.Principal\n") if paquete in apps else _r(a, 0, "No activity found\n")
		if a[:2] == ["pm", "path"]:
			return _r(a, 0, f"package:{apps[paquete]['ruta']}\n") if paquete in apps else _r(a, 1)
		if a[:1] == ["find"]:
			carpeta = self._carpeta(a[2])
			if carpeta not in self._archivos():
				return _r(a, 1, "", f"find: '{a[2]}': No such file or directory")
			registros = "".join(f"{tipo}rwxrwx---\t{tamano}\t1764320000.000000000\t\t{nombre}\0" for nombre, (tipo, tamano) in self._archivos()[carpeta].items())
			return _r(a, 0, registros)
		if a[:2] == ["mkdir", "-p"]:
			ruta = self._carpeta(a[-1])
			padre, nombre = posixpath.split(ruta)
			self._archivos().setdefault(self._carpeta(padre), {})[nombre] = ("d", 4096)
			self._archivos().setdefault(ruta, {})
			return _r(a, 0)
		if a[:1] == ["mv"]:
			origen, destino = self._carpeta(a[-2]), self._carpeta(a[-1])
			padre, nombre = posixpath.split(origen)
			datos = self._archivos()[self._carpeta(padre)].pop(nombre)
			self._archivos()[self._carpeta(posixpath.dirname(destino))][posixpath.basename(destino)] = datos
			if origen in self._archivos():
				self._archivos()[destino] = self._archivos().pop(origen)
			return _r(a, 0)
		if a[:2] == ["rm", "-r"]:
			for ruta in a[3:]:
				padre, nombre = posixpath.split(self._carpeta(ruta))
				self._archivos().get(self._carpeta(padre), {}).pop(nombre, None)
				self._archivos().pop(self._carpeta(ruta), None)
			return _r(a, 0)
		if a[:2] == ["stat", "-f"]:
			return _r(a, 0, "6000000 4096 28000000\n")
		return _r(a, 1, "", "/system/bin/sh: orden no simulada: " + " ".join(a))

	def subir(self, serial: str, origenes: list[Path], destino: str, tiempo: float = 0) -> ResultadoProceso:
		carpeta = self._carpeta(destino)
		for origen in origenes:
			self._archivos().setdefault(carpeta, {})[Path(origen).name] = ("-", Path(origen).stat().st_size if Path(origen).is_file() else 0)
		return _r(["push"], 0, "", f"{len(origenes)} file pushed, 0 skipped. 35.2 MB/s (1234 bytes in 0.003s)")

	def bajar(self, serial: str, origenes: list[str], destino: Path, tiempo: float = 0) -> ResultadoProceso:
		destino.mkdir(parents=True, exist_ok=True)
		for origen in origenes:
			(destino / posixpath.basename(origen)).write_bytes(b"simulado")
		return _r(["pull"], 0, "", f"{len(origenes)} file pulled, 0 skipped.")

	def instalar_varios(self, serial: str, apks: list[Path], opciones_extra=None, tiempo: float = 0) -> ResultadoProceso:
		nombre = Path(apks[0]).stem
		if "roto" in nombre:
			return _r(["install"], 1, "", "adb: failed to install x.apk: Failure [INSTALL_FAILED_INVALID_APK: corrupto]")
		self._apps()[f"com.ejemplo.{nombre.replace('-', '_').lower()}"] = {"sistema": False, "ruta": f"/data/app/{nombre}/base.apk", "instalador": "com.android.shell"}
		return _r(["install"], 0, "Performing Streamed Install\nSuccess\n")
