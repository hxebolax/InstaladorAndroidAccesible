"""Gestor del teléfono: aplicaciones y archivos por ADB (Android arrancado y autorizado).

Todo lo que se hace aquí está comprobado en el código fuente de AOSP
(PackageManagerShellCommand, toybox, adb) por la investigación del
28-11-2026 (adjuntos/investigacion_2026-11-28). Puntos clave:

- ``adb shell`` no protege los argumentos: se usa ``Adb.shell_citado``, que
  cita cada uno con ``shlex.quote``.
- Lista de paquetes: ``cmd package list packages -f -U -i --show-versioncode
  --user 0``; la ruta del APK puede contener «=», así que se separa por el
  ÚLTIMO «=». El orden de salida es aleatorio: se ordena aquí.
- Quitar una app del sistema para el usuario 0 (``pm uninstall -k --user 0``)
  no borra el APK de /system: se deshace con ``cmd package install-existing``.
- Desactivar: ``pm disable-user --user 0``; activar: ``pm enable --user 0``.
- Borrar solo la caché (``pm clear --cache-only``) existe desde Android 13.
- Explorador: ``find -printf`` desde Android 11; antes, ``stat -c``.
- Nada de esto toca el bootloader ni las particiones.

Lista de protección: lo imprescindible para que el teléfono siga siendo
usable y accesible (lector de pantalla activo, voz, teclado, launcher,
ajustes, teléfono...) no se puede quitar ni desactivar desde aquí.
"""

from __future__ import annotations

import builtins
import json
import logging
import posixpath
import re
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


def N_(texto: str) -> str:
	return texto


# ── Aplicaciones ─────────────────────────────────────────────────────────────

PROTEGIDOS_FIJOS = frozenset(
	{
		"android",
		"com.android.systemui",
		"com.android.settings",
		"com.android.providers.settings",
		"com.android.shell",
		"com.android.phone",
		"com.android.server.telecom",
		"com.android.providers.telephony",
		"com.android.packageinstaller",
		"com.google.android.packageinstaller",
		"com.android.permissioncontroller",
		"com.google.android.permissioncontroller",
		"com.android.providers.media",
		"com.android.providers.media.module",
		"com.google.android.providers.media.module",
		"com.android.externalstorage",
		"com.android.documentsui",
		"com.google.android.documentsui",
		"com.android.providers.downloads",
		"com.android.keychain",
		"com.android.webview",
		"com.google.android.webview",
		"org.lineageos.trebuchet",
		"com.android.launcher3",
		"com.google.android.marvin.talkback",
		"com.android.talkback",
		"com.google.android.gsf",
		"com.google.android.gms",
		"com.android.vending",
		"org.lineageos.setupwizard",
		"com.android.provision",
		"com.android.bluetooth",
		"com.android.networkstack",
		"com.google.android.networkstack",
		"com.android.networkstack.tethering",
		"com.android.inputmethod.latin",
	}
)

# Códigos de ``Failure [...]`` de PackageManager (Android 15) y su explicación.
FALLOS_INSTALACION = {
	"INSTALL_FAILED_ALREADY_EXISTS": N_("ya está instalada"),
	"INSTALL_FAILED_INVALID_APK": N_("el APK está dañado o no es válido"),
	"INSTALL_FAILED_INSUFFICIENT_STORAGE": N_("no hay espacio suficiente en el teléfono"),
	"INSTALL_FAILED_UPDATE_INCOMPATIBLE": N_("la app instalada tiene otra firma: hay que desinstalarla antes (se pierden sus datos)"),
	"INSTALL_FAILED_VERSION_DOWNGRADE": N_("es una versión más antigua que la instalada"),
	"INSTALL_FAILED_OLDER_SDK": N_("necesita un Android más moderno que el del teléfono"),
	"INSTALL_FAILED_NO_MATCHING_ABIS": N_("no es para el procesador de este teléfono"),
	"INSTALL_FAILED_CPU_ABI_INCOMPATIBLE": N_("no es para el procesador de este teléfono"),
	"INSTALL_FAILED_MISSING_SPLIT": N_("faltan partes del APK dividido"),
	"INSTALL_FAILED_MISSING_SHARED_LIBRARY": N_("falta una biblioteca compartida que la app necesita"),
	"INSTALL_FAILED_DUPLICATE_PERMISSION": N_("otra app ya define el mismo permiso"),
	"INSTALL_FAILED_CONFLICTING_PROVIDER": N_("otra app usa el mismo proveedor de contenido"),
	"INSTALL_FAILED_TEST_ONLY": N_("es una app de pruebas"),
	"INSTALL_FAILED_USER_RESTRICTED": N_("el teléfono bloquea la instalación por USB (en Xiaomi, active «Instalar vía USB» en Opciones para desarrolladores)"),
	"INSTALL_FAILED_ABORTED": N_("se canceló en el teléfono"),
	"INSTALL_FAILED_VERIFICATION_FAILURE": N_("Play Protect la ha rechazado"),
	"INSTALL_FAILED_DEPRECATED_SDK_VERSION": N_("la app es demasiado antigua para este Android"),
	"INSTALL_PARSE_FAILED_NO_CERTIFICATES": N_("el APK no está firmado"),
	"INSTALL_PARSE_FAILED_RESOURCES_ARSC_COMPRESSED": N_("el APK está mal empaquetado"),
}

_PATRON_FALLO = re.compile(r"Failure \[([A-Z_]+)(?::\s*([^\]]*))?\]")


@dataclass
class Aplicacion:
	"""Un paquete instalado (o quitado para el usuario 0)."""

	paquete: str
	ruta_apk: str = ""
	version: str = ""
	instalador: str = ""
	uid: str = ""
	sistema: bool = False
	desactivada: bool = False
	quitada: bool = False
	protegida: bool = False

	@property
	def tipo(self) -> str:
		return _("Sistema") if self.sistema else _("Usuario")

	@property
	def estado(self) -> str:
		if self.quitada:
			return _("Quitada (se puede restaurar)")
		if self.desactivada:
			return _("Desactivada")
		return _("Activa")

	def descripcion(self) -> str:
		lineas = [
			_("Paquete: {p}").format(p=self.paquete),
			_("Tipo: {t}").format(t=self.tipo),
			_("Estado: {e}").format(e=self.estado),
			_("Versión (código): {v}").format(v=self.version or "?"),
			_("Instalada por: {i}").format(i=self.instalador if self.instalador not in ("", "null") else _("desconocido o de fábrica")),
			_("APK: {r}").format(r=self.ruta_apk or "?"),
		]
		if self.protegida:
			lineas.append(_("PROTEGIDA: es necesaria para que el teléfono funcione o siga siendo accesible; no se puede quitar ni desactivar desde aquí."))
		return "\n".join(lineas)


def analizar_paquetes(texto: str) -> list[Aplicacion]:
	"""Líneas ``package:<ruta>=<paquete> versionCode:N  installer=X uid:N``."""
	resultado: list[Aplicacion] = []
	for linea in texto.splitlines():
		linea = linea.strip()
		if not linea.startswith("package:"):
			continue
		cuerpo = linea[len("package:") :]
		partes = cuerpo.split()
		if not partes:
			continue
		primero = partes[0]
		ruta, separador, paquete = primero.rpartition("=")
		if not separador:
			ruta, paquete = "", primero
		app = Aplicacion(paquete=paquete, ruta_apk=ruta)
		for parte in partes[1:]:
			if parte.startswith("versionCode:"):
				app.version = parte.split(":", 1)[1]
			elif parte.startswith("installer="):
				app.instalador = parte.split("=", 1)[1]
			elif parte.startswith("uid:"):
				app.uid = parte.split(":", 1)[1]
		resultado.append(app)
	return resultado


def nombres(texto: str) -> set[str]:
	"""Solo los nombres de paquete de una salida de ``list packages``."""
	return {a.paquete for a in analizar_paquetes(texto)}


def explicar_fallo(texto: str) -> str:
	"""«Failure [INSTALL_FAILED_X: ...]» → explicación en el idioma de la interfaz."""
	coincidencia = _PATRON_FALLO.search(texto)
	if not coincidencia:
		ultima = next((l for l in reversed(texto.strip().splitlines()) if l.strip()), "")
		return ultima or _("error desconocido")
	codigo = coincidencia.group(1)
	explicacion = FALLOS_INSTALACION.get(codigo)
	return f"{_(explicacion)} ({codigo})" if explicacion else codigo


# ── Paquetes de instalación (.apk, .apks, .xapk, .apkm) ─────────────────────


@dataclass
class PaqueteInstalable:
	"""Lo que hay que mandar a ``adb install`` / ``install-multiple``."""

	apks: list[Path]
	obb: list[tuple[Path, str]] = field(default_factory=list)  # (archivo local, ruta en el teléfono)
	nombre: str = ""
	carpeta_temporal: Path | None = None


def _extraer_seguro(zipf: zipfile.ZipFile, miembro: zipfile.ZipInfo, destino: Path) -> Path:
	ruta = PurePosixPath(miembro.filename)
	if ruta.is_absolute() or ".." in ruta.parts:
		raise ValueError(_("El paquete contiene una ruta peligrosa: {r}").format(r=miembro.filename))
	salida = destino / Path(*ruta.parts)
	salida.parent.mkdir(parents=True, exist_ok=True)
	with zipf.open(miembro) as origen, open(salida, "wb") as archivo:
		while bloque := origen.read(1024 * 1024):
			archivo.write(bloque)
	return salida


def _elegir_splits(nombres_apk: list[str], abis: list[str], idioma: str, densidad: int) -> list[str]:
	"""De un bundle, la base y los splits que corresponden a este teléfono."""
	elegidos: list[str] = []
	abis_norm = [a.replace("-", "_") for a in abis]
	densidades = {"ldpi": 120, "mdpi": 160, "tvdpi": 213, "hdpi": 240, "xhdpi": 320, "xxhdpi": 480, "xxxhdpi": 640}
	candidatas_densidad = []
	for nombre in nombres_apk:
		base = PurePosixPath(nombre).name.lower()
		sin_ext = base.removesuffix(".apk")
		etiqueta = sin_ext.split("config.", 1)[1] if "config." in sin_ext else (sin_ext.split("-", 1)[1] if "-" in sin_ext and sin_ext.startswith("base-") else "")
		if not etiqueta or sin_ext in ("base", "base-master"):
			elegidos.append(nombre)
		elif etiqueta in abis_norm or etiqueta.replace("_", "-") in abis:
			elegidos.append(nombre)
		elif etiqueta in densidades:
			candidatas_densidad.append((abs(densidades[etiqueta] - densidad), nombre))
		elif len(etiqueta) == 2 and etiqueta == idioma[:2].lower():
			elegidos.append(nombre)
		elif etiqueta not in densidades and len(etiqueta) != 2 and not any(etiqueta.startswith(x) for x in ("arm", "x86", "mips")):
			elegidos.append(nombre)  # splits de función (no de configuración): se instalan todos
	if candidatas_densidad:
		elegidos.append(min(candidatas_densidad)[1])
	return elegidos


def preparar_paquete(archivo: Path, abis: list[str], idioma: str = "es", densidad: int = 420) -> PaqueteInstalable:
	"""Convierte .apk/.apks/.xapk/.apkm en la lista de APK a instalar."""
	extension = archivo.suffix.lower()
	if extension == ".apk":
		return PaqueteInstalable([archivo], nombre=archivo.name)
	if extension not in (".apks", ".xapk", ".apkm", ".zip"):
		raise ValueError(_("Formato no admitido: {e}. Use .apk, .apks, .xapk o .apkm.").format(e=extension))
	temporal = Path(tempfile.mkdtemp(prefix="iaa_apk_"))
	with zipfile.ZipFile(archivo) as zipf:
		miembros = {m.filename: m for m in zipf.infolist() if not m.is_dir()}
		apks = [n for n in miembros if n.lower().endswith(".apk")]
		obb: list[tuple[Path, str]] = []
		paquete = ""
		if "manifest.json" in miembros:  # XAPK de APKPure
			try:
				manifiesto = json.loads(zipf.read("manifest.json").decode("utf-8"))
			except ValueError:
				manifiesto = {}
			paquete = str(manifiesto.get("package_name", ""))
			listados = [s.get("file") for s in manifiesto.get("split_apks", []) if s.get("file") in miembros]
			if listados:
				apks = listados
			for expansion in manifiesto.get("expansions", []):
				origen = expansion.get("file")
				destino = str(expansion.get("install_path", ""))
				if origen in miembros and destino.startswith("Android/obb/") and ".." not in destino:
					obb.append((_extraer_seguro(zipf, miembros[origen], temporal), "/sdcard/" + destino))
		if any(n.startswith("splits/") for n in apks) or any(n.startswith("standalones/") for n in apks):  # bundletool
			apks = [n for n in apks if n.startswith("splits/")] or [n for n in apks if n.startswith("standalones/")][:1]
		if "universal.apk" in apks:
			apks = ["universal.apk"]
		elegidos = _elegir_splits(apks, abis, idioma, densidad) if len(apks) > 1 else apks
		if not elegidos:
			raise ValueError(_("El paquete no contiene ningún APK."))
		rutas = [_extraer_seguro(zipf, miembros[n], temporal) for n in elegidos]
	return PaqueteInstalable(rutas, obb, paquete or archivo.stem, temporal)


# ── Archivos ─────────────────────────────────────────────────────────────────


@dataclass
class Entrada:
	"""Un archivo o carpeta del teléfono."""

	nombre: str
	tipo: str  # carpeta, archivo, enlace, otro
	tamano: int = 0
	fecha: float = 0.0
	destino: str = ""

	@property
	def es_carpeta(self) -> bool:
		return self.tipo == "carpeta"

	@property
	def tipo_visible(self) -> str:
		return {"carpeta": _("Carpeta"), "archivo": _("Archivo"), "enlace": _("Enlace"), "otro": _("Otro")}.get(self.tipo, self.tipo)


def analizar_find(texto: str) -> list[Entrada]:
	"""Salida de ``find -printf '%M\\t%s\\t%T@\\t%l\\t%f\\0'`` (Android 11 o posterior)."""
	resultado = []
	for registro in texto.split("\0"):
		registro = registro.lstrip("\n")
		if not registro:
			continue
		partes = registro.split("\t", 4)
		if len(partes) != 5:
			continue
		modo, tamano, fecha, destino, nombre = partes
		tipo = {"d": "carpeta", "-": "archivo", "l": "enlace"}.get(modo[:1], "otro")
		try:
			resultado.append(Entrada(nombre, tipo, int(tamano), float(fecha), destino))
		except ValueError:
			continue
	return ordenar(resultado)


def analizar_stat(texto: str) -> list[Entrada]:
	"""Salida de ``stat -c '%F|%s|%Y|%n'`` (respaldo para Android 10 o anterior)."""
	resultado = []
	tipos = {"directory": "carpeta", "regular file": "archivo", "regular empty file": "archivo", "symbolic link": "enlace"}
	for linea in texto.splitlines():
		partes = linea.split("|", 3)
		if len(partes) != 4:
			continue
		tipo, tamano, fecha, ruta = partes
		nombre = posixpath.basename(ruta.rstrip("/"))
		if nombre in (".", "..", "*", ".*"):
			continue
		try:
			resultado.append(Entrada(nombre, tipos.get(tipo, "otro"), int(tamano), float(fecha)))
		except ValueError:
			continue
	return ordenar(resultado)


def ordenar(entradas: list[Entrada]) -> list[Entrada]:
	"""Carpetas primero y después por nombre, sin distinguir mayúsculas."""
	return sorted(entradas, key=lambda e: (not (e.es_carpeta or (e.tipo == "enlace" and not e.nombre.count("."))), e.nombre.lower()))


def tamano_legible(bytes_: int) -> str:
	valor = float(bytes_)
	for unidad in ("bytes", "KB", "MB", "GB"):
		if valor < 1024 or unidad == "GB":
			return f"{valor:.0f} {unidad}" if unidad == "bytes" else f"{valor:.1f} {unidad}".replace(".", ",")
		valor /= 1024
	return str(bytes_)


def unir(carpeta: str, nombre: str) -> str:
	if "/" in nombre or nombre in ("", ".", ".."):
		raise ValueError(_("Nombre no válido: {n}").format(n=nombre))
	return posixpath.join(carpeta, nombre)


# ── Gestor ───────────────────────────────────────────────────────────────────


class ErrorGestor(Exception):
	"""Error con mensaje para la persona usuaria."""


class GestorTelefono:
	"""Operaciones sobre un teléfono con Android y depuración autorizada."""

	def __init__(self, adb, serial: str) -> None:
		self.adb = adb
		self.serial = serial
		self._sdk: int | None = None

	def _shell(self, *argumentos: str, tiempo: float = 60.0):
		return self.adb.shell_citado(self.serial, list(argumentos), tiempo=tiempo)

	@property
	def sdk(self) -> int:
		if self._sdk is None:
			valor = self._shell("getprop", "ro.build.version.sdk").salida.strip()
			self._sdk = int(valor) if valor.isdigit() else 0
		return self._sdk

	# Aplicaciones

	def protegidos(self) -> set[str]:
		"""Lista fija + lector, voz, teclado y roles activos en ESTE teléfono (solo lectura)."""
		protegidos = set(PROTEGIDOS_FIJOS)
		for clave in ("enabled_accessibility_services", "tts_default_synth", "default_input_method"):
			valor = self._shell("settings", "get", "secure", clave).salida.strip()
			for parte in re.split(r"[:]", valor):
				paquete = parte.split("/", 1)[0].strip()
				if paquete and paquete != "null":
					protegidos.add(paquete)
		for rol in ("android.app.role.HOME", "android.app.role.DIALER", "android.app.role.SMS"):
			for linea in self._shell("cmd", "role", "get-role-holders", rol).salida.split(";"):
				if linea.strip():
					protegidos.add(linea.strip())
		return protegidos

	def listar_apps(self) -> list[Aplicacion]:
		base = ["cmd", "package", "list", "packages", "-f", "-U", "-i", "--show-versioncode", "--user", "0"]
		todas = analizar_paquetes(self._shell(*base, tiempo=120).salida)
		sistema = nombres(self._shell("cmd", "package", "list", "packages", "-s", "--user", "0").salida)
		desactivadas = nombres(self._shell("cmd", "package", "list", "packages", "-d", "--user", "0").salida)
		con_quitadas = analizar_paquetes(self._shell("cmd", "package", "list", "packages", "-u", "-f", "-s", "--user", "0").salida)
		instaladas = {a.paquete for a in todas}
		protegidos = self.protegidos()
		for app in con_quitadas:
			if app.paquete not in instaladas:
				app.quitada = True
				todas.append(app)
		for app in todas:
			app.sistema = app.sistema or app.paquete in sistema or app.quitada
			app.desactivada = app.paquete in desactivadas
			app.protegida = app.paquete in protegidos
		return sorted(todas, key=lambda a: a.paquete.lower())

	def _comprobar_no_protegida(self, app: Aplicacion) -> None:
		if app.protegida:
			raise ErrorGestor(_("{p} está protegida: el teléfono dejaría de funcionar bien o de ser accesible sin ella.").format(p=app.paquete))

	def _resultado(self, resultado, exito: str, correcto: str) -> str:
		texto = resultado.texto.strip()
		if correcto in texto and "Failure" not in texto and "Exception" not in texto:
			return exito
		raise ErrorGestor(explicar_fallo(texto) if texto else _("el teléfono no respondió"))

	def desinstalar(self, app: Aplicacion) -> str:
		"""App del usuario: se desinstala. App del sistema: se quita para el usuario 0 (se puede restaurar)."""
		self._comprobar_no_protegida(app)
		if app.sistema:
			resultado = self._shell("pm", "uninstall", "-k", "--user", "0", app.paquete)
			return self._resultado(resultado, _("Quitada para su usuario: el APK sigue en el sistema y se puede restaurar."), "Success")
		resultado = self._shell("pm", "uninstall", app.paquete)
		return self._resultado(resultado, _("Desinstalada."), "Success")

	def restaurar(self, app: Aplicacion) -> str:
		resultado = self._shell("cmd", "package", "install-existing", "--user", "0", app.paquete)
		return self._resultado(resultado, _("Restaurada."), "installed for user")

	def desactivar(self, app: Aplicacion) -> str:
		self._comprobar_no_protegida(app)
		resultado = self._shell("pm", "disable-user", "--user", "0", app.paquete)
		return self._resultado(resultado, _("Desactivada."), "disabled-user")

	def activar(self, app: Aplicacion) -> str:
		resultado = self._shell("pm", "enable", "--user", "0", app.paquete)
		return self._resultado(resultado, _("Activada."), "enabled")

	def forzar_detencion(self, app: Aplicacion) -> str:
		resultado = self._shell("am", "force-stop", "--user", "0", app.paquete)
		if resultado.correcto:
			return _("Detenida.")
		raise ErrorGestor(resultado.texto.strip() or _("no se pudo detener"))

	def borrar_datos(self, app: Aplicacion) -> str:
		self._comprobar_no_protegida(app)
		return self._resultado(self._shell("pm", "clear", "--user", "0", app.paquete), _("Datos borrados."), "Success")

	def borrar_cache(self, app: Aplicacion) -> str:
		if self.sdk and self.sdk < 33:
			raise ErrorGestor(_("Borrar solo la caché necesita Android 13 o posterior."))
		return self._resultado(self._shell("pm", "clear", "--cache-only", "--user", "0", app.paquete), _("Caché borrada."), "Success")

	def abrir(self, app: Aplicacion) -> str:
		resultado = self._shell("cmd", "package", "resolve-activity", "--components", "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER", app.paquete)
		componente = next((l.strip() for l in resultado.salida.splitlines() if "/" in l and " " not in l.strip()), "")
		if not componente:
			raise ErrorGestor(_("Esta app no tiene pantalla de inicio que abrir."))
		self._shell("am", "start", "-n", componente)
		return _("Abierta en el teléfono.")

	def extraer_apk(self, app: Aplicacion, carpeta: Path) -> list[Path]:
		rutas = [l.split(":", 1)[1].strip() for l in self._shell("pm", "path", "--user", "0", app.paquete).salida.splitlines() if l.startswith("package:")]
		if not rutas:
			raise ErrorGestor(_("No se encontró el APK de {p}.").format(p=app.paquete))
		destino = carpeta / app.paquete
		destino.mkdir(parents=True, exist_ok=True)
		resultado = self.adb.bajar(self.serial, rutas, destino)
		if not resultado.correcto:
			raise ErrorGestor(resultado.texto.strip()[-300:])
		return sorted(destino.glob("*.apk"))

	def abis(self) -> list[str]:
		return [a for a in self._shell("getprop", "ro.product.cpu.abilist").salida.strip().split(",") if a]

	def instalar(self, archivo: Path, al_avanzar=None) -> str:
		idioma = self._shell("getprop", "persist.sys.locale").salida.strip() or "es"
		densidad_texto = self._shell("wm", "density").salida
		coincidencia = re.findall(r"(\d+)", densidad_texto)
		densidad = int(coincidencia[-1]) if coincidencia else 420
		paquete = preparar_paquete(archivo, self.abis(), idioma, densidad)
		if al_avanzar:
			al_avanzar(_("Instalando {n} ({k} APK)...").format(n=paquete.nombre, k=len(paquete.apks)))
		resultado = self.adb.instalar_varios(self.serial, paquete.apks)
		texto = resultado.texto
		if "Success" not in texto or "Failure" in texto:
			raise ErrorGestor(explicar_fallo(texto))
		for local, remoto in paquete.obb:
			self._shell("mkdir", "-p", posixpath.dirname(remoto))
			self.adb.subir(self.serial, [local], remoto)
		return _("{n} instalada.").format(n=paquete.nombre)

	# Archivos

	def listar(self, carpeta: str) -> list[Entrada]:
		carpeta = carpeta.rstrip("/") + "/" if carpeta != "/" else "/"
		if self.sdk >= 30 or self.sdk == 0:
			resultado = self._shell("find", "-H", carpeta, "-mindepth", "1", "-maxdepth", "1", "-printf", "%M\\t%s\\t%T@\\t%l\\t%f\\0", tiempo=60)
			if resultado.correcto or resultado.salida:
				return analizar_find(resultado.salida)
		resultado = self._shell("find", "-H", carpeta, "-mindepth", "1", "-maxdepth", "1", "-exec", "stat", "-c", "%F|%s|%Y|%n", "{}", "+", tiempo=60)
		if not resultado.correcto and not resultado.salida:
			raise ErrorGestor(resultado.texto.strip() or _("No se puede abrir la carpeta."))
		return analizar_stat(resultado.salida)

	def crear_carpeta(self, carpeta: str, nombre: str) -> str:
		ruta = unir(carpeta, nombre)
		resultado = self._shell("mkdir", "-p", "--", ruta)
		if not resultado.correcto:
			raise ErrorGestor(resultado.texto.strip() or _("No se pudo crear la carpeta."))
		return ruta

	def renombrar(self, carpeta: str, actual: str, nuevo: str) -> None:
		resultado = self._shell("mv", "--", unir(carpeta, actual), unir(carpeta, nuevo))
		if not resultado.correcto:
			raise ErrorGestor(resultado.texto.strip() or _("No se pudo renombrar."))

	def borrar(self, carpeta: str, nombres_: list[str]) -> None:
		rutas = [unir(carpeta, n) for n in nombres_]
		if any(r.rstrip("/") in ("", "/sdcard", "/storage/emulated/0", "/storage", "/system", "/data") for r in rutas):
			raise ErrorGestor(_("Esa carpeta no se puede borrar desde aquí."))
		resultado = self._shell("rm", "-r", "--", *rutas, tiempo=300)
		if not resultado.correcto:
			raise ErrorGestor(resultado.texto.strip() or _("No se pudo borrar."))

	def subir(self, locales: list[Path], carpeta: str) -> str:
		resultado = self.adb.subir(self.serial, locales, carpeta.rstrip("/") + "/")
		if not resultado.correcto:
			raise ErrorGestor(resultado.texto.strip()[-300:] or _("No se pudo copiar al teléfono."))
		return resultado.texto.strip().splitlines()[-1] if resultado.texto.strip() else _("Copiado.")

	def bajar(self, carpeta: str, nombres_: list[str], destino: Path) -> str:
		destino.mkdir(parents=True, exist_ok=True)
		resultado = self.adb.bajar(self.serial, [unir(carpeta, n) for n in nombres_], destino)
		if not resultado.correcto:
			raise ErrorGestor(resultado.texto.strip()[-300:] or _("No se pudo copiar al PC."))
		return resultado.texto.strip().splitlines()[-1] if resultado.texto.strip() else _("Copiado.")

	def espacio(self, carpeta: str = "/sdcard") -> tuple[int, int]:
		"""(libre, total) en bytes."""
		resultado = self._shell("stat", "-f", "-c", "%a %S %b", carpeta)
		partes = resultado.salida.split()
		if len(partes) == 3 and all(p.isdigit() for p in partes):
			libres, bloque, total = (int(p) for p in partes)
			return libres * bloque, total * bloque
		raise ErrorGestor(_("No se pudo leer el espacio libre."))
