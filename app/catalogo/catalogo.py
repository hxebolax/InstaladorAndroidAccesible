"""Catálogo de compatibilidad: perfiles de teléfono y consulta de ROMs, recoveries y complementos.

Capas (de menos a más fiable):

1. Ficha de la wiki de LineageOS (``data/catalogo/dispositivos_lineage.json``,
   o la ficha actualizada desde GitHub en ``data/cache/fichas``): permite
   generar una receta «documentada» para cientos de teléfonos.
2. Perfil revisado a mano (``data/catalogo/perfiles/<codename>.json``): añade
   modelos exactos, exclusiones, guías físicas y nivel de cualificación.

La identidad se comprueba siempre contra el teléfono real: el nombre de una
carpeta o de un archivo no es prueba de nada.
"""

from __future__ import annotations

import builtins
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.catalogo.modelos import Cualificacion, OpcionRecovery, OpcionRom, PaqueteComplemento
from app.catalogo.proveedores import complementos, recoveries, roms
from app.catalogo.proveedores.comun import ProveedorNoDisponible, ahora_iso, obtener_texto
from app.core import paths
from app.dispositivos.modelos import Dispositivo

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


URL_FICHA_WIKI = "https://raw.githubusercontent.com/LineageOS/lineage_wiki/main/_data/devices/{codename}.yml"

# Métodos de instalación de la wiki que esta aplicación sabe recorrer con
# fastboot estándar. El resto se muestra como «no compatible con esta
# aplicación» y se explica por qué.
METODOS_FASTBOOT = {
	"fastboot_nexus": _("desbloqueo con fastboot estándar"),
	"fastboot_generic": _("desbloqueo con fastboot estándar"),
	"fastboot_unlocked": _("el bootloader ya viene desbloqueado"),
	"fastboot_fairphone": _("desbloqueo con fastboot y código del fabricante"),
	"fastboot_oneplus_tmo": _("desbloqueo con token de T-Mobile"),
	"fastboot_motorola": _("desbloqueo con código que da la web de Motorola"),
	"fastboot_sony": _("desbloqueo con código que da la web de Sony"),
	"fastboot_nokia": _("desbloqueo con fastboot"),
	"fastboot_zenfone": _("desbloqueo con fastboot"),
	"fastboot_oplus": _("desbloqueo con fastboot"),
	"fastboot_realme": _("desbloqueo con la aplicación de desbloqueo de realme"),
	"fastboot_xiaomi": _("desbloqueo con la herramienta Mi Unlock de Xiaomi (fuera de esta aplicación)"),
	"fastboot_xiaomi_hyperos": _("desbloqueo con la herramienta Mi Unlock de Xiaomi (fuera de esta aplicación)"),
	"fastboot_lenovo": _("desbloqueo con código que da la web de Lenovo"),
	"fastboot_nubia": _("desbloqueo con fastboot"),
	"fastboot_lg": _("desbloqueo con fastboot"),
	"fastboot_htc": _("desbloqueo con la web de HTC"),
	"fastboot_huawei": _("desbloqueo con código de Huawei"),
	"fastboot_custom": _("procedimiento propio del fabricante"),
	"fastboot_oppo": _("desbloqueo con la aplicación de OPPO"),
}
# Métodos en los que el desbloqueo lo hace la persona fuera de la aplicación
# (o con un código): la aplicación sigue a partir de un bootloader desbloqueado.
DESBLOQUEO_EXTERNO = {
	"fastboot_xiaomi",
	"fastboot_xiaomi_hyperos",
	"fastboot_realme",
	"fastboot_realme_china",
	"fastboot_oppo",
	"fastboot_htc",
	"fastboot_huawei",
	"fastboot_oneplus_tmo",
	"fastboot_custom",
}
DESBLOQUEO_CON_CODIGO = {"fastboot_motorola", "fastboot_sony", "fastboot_lenovo", "fastboot_fairphone"}


@dataclass
class PerfilDispositivo:
	"""Lo que la aplicación sabe de un modelo de teléfono."""

	codename: str
	fabricante: str
	nombre: str
	ficha: dict[str, Any] = field(default_factory=dict)
	revisado: dict[str, Any] = field(default_factory=dict)

	@property
	def es_revisado(self) -> bool:
		"""Revisado a mano (los perfiles generados por tools/generar_perfiles.py no cuentan)."""
		return bool(self.revisado) and not self.revisado.get("generado")

	@property
	def es_generado(self) -> bool:
		return bool(self.revisado.get("generado"))

	@property
	def cualificacion(self) -> Cualificacion:
		if self.revisado.get("cualificacion"):
			return Cualificacion(self.revisado["cualificacion"])
		if self.metodo == "samloader_rs":
			return Cualificacion.DESCUBIERTA  # sin probar en ningún Samsung: se acepta expresamente
		return Cualificacion.DOCUMENTADA if self.metodo in METODOS_FASTBOOT else Cualificacion.DESCUBIERTA

	@property
	def nombre_completo(self) -> str:
		return self.revisado.get("nombre") or f"{self.fabricante} {self.nombre}".strip()

	@property
	def metodo(self) -> str:
		return str(self.ficha.get("install_method", ""))

	@property
	def es_ab(self) -> bool:
		if "ab" in self.revisado:
			return bool(self.revisado["ab"])
		return bool(self.ficha.get("is_ab_device"))

	@property
	def particion_recovery(self) -> str:
		return (self.revisado.get("recovery") or {}).get("particion") or str(self.ficha.get("recovery_partition_name") or "recovery")

	@property
	def particiones_previas(self) -> list[str]:
		revisadas = (self.revisado.get("recovery") or {}).get("previas")
		if revisadas is not None:
			return list(revisadas)
		previa = self.ficha.get("before_recovery_install")
		if isinstance(previa, dict) and previa.get("instructions") == "boot_stack":
			return list(previa.get("partitions") or [])
		return []

	@property
	def entrada_recovery(self) -> str:
		return (self.revisado.get("recovery") or {}).get("entrada") or str(self.ficha.get("recovery_reboot") or "teclas")

	@property
	def orden_desbloqueo(self) -> str:
		return (self.revisado.get("desbloqueo") or {}).get("orden") or str(self.ficha.get("custom_unlock_cmd") or "oem unlock")

	@property
	def firmware_android(self) -> str | None:
		revisado = (self.revisado.get("firmware") or {}).get("android_requerido")
		if revisado:
			return str(revisado)
		previo = self.ficha.get("before_install")
		if isinstance(previo, dict) and previo.get("instructions") == "needs_specific_android_fw":
			return str(previo.get("version")) if previo.get("version") else None
		return None

	@property
	def arquitectura(self) -> str:
		arquitectura = self.revisado.get("arquitectura") or self.ficha.get("architecture") or "arm64"
		if isinstance(arquitectura, dict):
			arquitectura = arquitectura.get("userspace") or arquitectura.get("cpu") or "arm64"
		return str(arquitectura)

	@property
	def tecla_bootloader(self) -> str:
		return (self.revisado.get("teclas_arranque") or {}).get("bootloader") or limpiar_html(str(self.ficha.get("download_boot") or ""))

	@property
	def tecla_recovery(self) -> str:
		return (self.revisado.get("teclas_arranque") or {}).get("recovery") or limpiar_html(str(self.ficha.get("recovery_boot") or ""))

	def guia(self, nombre: str) -> dict | None:
		return (self.revisado.get("guias") or {}).get(nombre)

	@property
	def bateria_minima(self) -> int:
		return int(self.revisado.get("bateria_minima", 50))

	@property
	def soportado(self) -> tuple[bool, str]:
		"""¿Puede esta aplicación recorrer la instalación? Con el motivo."""
		if self.ficha.get("has_no_usb"):
			return False, _("Este teléfono no tiene USB para datos.")
		if self.metodo == "samloader_rs":
			especial = self.ficha.get("before_recovery_install")
			if isinstance(especial, str) and especial != "samsung_exynos9xxx":
				return False, _("Este Samsung necesita pasos previos especiales (vbmeta y restablecimiento) que esta aplicación todavía no guía.")
			if self.particiones_previas:
				return False, _("Este Samsung necesita escribir otras particiones antes del recovery; esta aplicación todavía no lo hace.")
			return True, _("modo Download de Samsung con samloader-rs (experimental: sin probar todavía en un Samsung real)")
		if self.metodo not in METODOS_FASTBOOT:
			return False, _("Su método de instalación ({metodo}) no usa fastboot estándar; esta aplicación no lo automatiza.").format(metodo=self.metodo or _("desconocido"))
		if self.ficha.get("is_ab_rdap") or self.ficha.get("requires_fastbootd"):
			return True, _("Compatible, con pasos adicionales en fastbootd que la receta genérica todavía no automatiza.")
		return True, METODOS_FASTBOOT[self.metodo]

	def coincide_con(self, dispositivo: Dispositivo) -> tuple[bool | None, str]:
		"""¿Es este teléfono el del perfil? ``None`` si no se puede saber todavía."""
		codename = (dispositivo.codename or "").lower()
		modelo = (dispositivo.modelo or "").upper()
		excluidos = [c.lower() for c in self.revisado.get("excluir_codename", [])]
		if codename and codename in excluidos:
			return False, _("Es otro modelo ({codename}), excluido expresamente de este perfil.").format(codename=codename)
		if modelo and modelo in [m.upper() for m in self.revisado.get("excluir_modelos", [])]:
			return False, _("El número de modelo {modelo} está excluido de este perfil.").format(modelo=modelo)
		alias = {self.codename.lower(), *(a.lower() for a in self.revisado.get("alias_codename", []))}
		if not codename:
			return None, _("No se ha podido leer el nombre en clave del teléfono.")
		plataformas = [p.lower() for p in self.revisado.get("nombres_plataforma_fastboot", [])]
		if codename not in alias and codename not in plataformas:
			return False, _("El teléfono dice ser «{codename}», no «{esperado}».").format(codename=codename, esperado=self.codename)
		modelos = [m.upper() for m in self.revisado.get("modelos", [])] or [str(m).upper() for m in self.ficha.get("models", [])]
		if modelos and modelo and modelo not in modelos:
			return None, _("El modelo {modelo} no figura en la lista de modelos admitidos; compruébelo antes de seguir.").format(modelo=modelo)
		if codename in plataformas and codename not in alias:
			return None, _("En fastboot solo se ve la plataforma ({codename}); se confirmará al arrancar Android o el recovery.").format(codename=codename)
		return True, _("Coincide con {nombre}.").format(nombre=self.nombre_completo)


def limpiar_html(texto: str) -> str:
	"""Quita las etiquetas <kbd> de la wiki y traduce las teclas habituales."""
	import re

	texto = re.sub(r"</?kbd>", "", texto)
	reemplazos = {
		"With the device powered off, hold": _("Con el teléfono apagado, mantenga pulsados"),
		"Volume Up": _("Volumen arriba"),
		"Volume Down": _("Volumen abajo"),
		"Power": _("encendido"),
		"Home": _("Inicio"),
		" + ": _(" y "),
	}
	for original, traducido in reemplazos.items():
		texto = texto.replace(original, traducido)
	return texto.strip()


# ── Carga de perfiles ────────────────────────────────────────────────────────

_FICHAS: dict[str, dict] | None = None


def _fichas() -> dict[str, dict]:
	global _FICHAS
	if _FICHAS is None:
		ruta = paths.ruta_catalogo() / "dispositivos_lineage.json"
		try:
			_FICHAS = json.loads(ruta.read_text(encoding="utf-8")).get("dispositivos", {})
		except (OSError, ValueError):
			log.exception("No se pudo leer el catálogo de dispositivos %s", ruta)
			_FICHAS = {}
	return _FICHAS


def ficha_wiki(codename: str) -> dict | None:
	"""Ficha de la wiki: la actualizada desde GitHub si existe; si no, la incluida."""
	actualizada = paths.ruta_cache() / "fichas" / f"{codename}.json"
	if actualizada.is_file():
		try:
			return json.loads(actualizada.read_text(encoding="utf-8"))
		except (OSError, ValueError):
			log.warning("Ficha actualizada ilegible: %s", actualizada)
	return _fichas().get(codename) or _ficha_con_variantes(codename)


def _ficha_con_variantes(codename: str) -> dict | None:
	"""Fichas de la wiki con variantes (``alioth_variant1``, ``_variant2``...): una sola ficha.

	La base es la primera variante; se juntan los nombres y los números de
	modelo, y cada variante se guarda en ``variantes`` con su método de
	instalación, porque a veces difiere (p. ej. la versión T-Mobile de un
	OnePlus necesita un token de desbloqueo).
	"""
	variantes = sorted(
		(f for clave, f in _fichas().items() if f.get("codename") == codename and "_variant" in clave),
		key=lambda f: str(f.get("name", "")),
	)
	if not variantes:
		return None
	claves = sorted(k for k, f in _fichas().items() if f.get("codename") == codename and "_variant" in k)
	base = dict(_fichas()[claves[0]])
	nombres = []
	modelos = []
	for f in (_fichas()[k] for k in claves):
		if f.get("name") and f["name"] not in nombres:
			nombres.append(str(f["name"]))
		modelos.extend(m for m in (f.get("models") or []) if m not in modelos)
	base["name"] = " / ".join(nombres) or base.get("name", codename)
	if modelos:
		base["models"] = modelos
	base["variantes"] = [{"name": _fichas()[k].get("name"), "install_method": _fichas()[k].get("install_method"), "models": _fichas()[k].get("models") or []} for k in claves]
	return base


def perfil_revisado(codename: str) -> dict:
	ruta = paths.ruta_catalogo() / "perfiles" / f"{codename}.json"
	if not ruta.is_file():
		return {}
	try:
		return json.loads(ruta.read_text(encoding="utf-8"))
	except (OSError, ValueError):
		log.exception("Perfil revisado ilegible: %s", ruta)
		return {}


def perfil_generado(codename: str) -> dict:
	"""Perfil generado a partir de las fuentes oficiales (``perfiles/generados``)."""
	ruta = paths.ruta_catalogo() / "perfiles" / "generados" / f"{codename}.json"
	if not ruta.is_file():
		return {}
	try:
		datos = json.loads(ruta.read_text(encoding="utf-8"))
	except (OSError, ValueError):
		log.exception("Perfil generado ilegible: %s", ruta)
		return {}
	datos["generado"] = True  # nunca se hace pasar por revisado
	datos.pop("cualificacion", None)
	return datos


def cargar_perfil(codename: str) -> PerfilDispositivo | None:
	"""Perfil del modelo o ``None`` si no hay ninguna información.

	Prioridad: el perfil revisado a mano; si no hay, el generado; y siempre
	la ficha de la wiki debajo para lo que el perfil no diga.
	"""
	ficha = ficha_wiki(codename) or {}
	revisado = perfil_revisado(codename) or perfil_generado(codename)
	if not ficha and not revisado:
		# ¿Es un alias de otro perfil revisado (OnePlus6 → enchilada)?
		for archivo in (paths.ruta_catalogo() / "perfiles").glob("*.json"):
			datos = perfil_revisado(archivo.stem)
			if codename.lower() in [a.lower() for a in datos.get("alias_codename", [])]:
				return cargar_perfil(archivo.stem)
		return _perfil_solo_grapheneos(codename)
	return PerfilDispositivo(
		codename=codename,
		fabricante=str(revisado.get("fabricante") or ficha.get("vendor") or ""),
		nombre=str(revisado.get("nombre") or ficha.get("name") or codename),
		ficha=ficha,
		revisado=revisado,
	)


def _perfil_solo_grapheneos(codename: str) -> PerfilDispositivo | None:
	"""Pixel que GrapheneOS admite pero la wiki de LineageOS aún no (p. ej. un modelo recién salido)."""
	from app.catalogo import recetas

	ficha_gos = recetas.grapheneos_de(codename)
	if ficha_gos is None:
		return None
	nombre = str(ficha_gos.get("nombre") or codename).removeprefix("Google ").strip()
	ficha = {"codename": codename, "vendor": "Google", "name": nombre, "is_ab_device": True, "custom_unlock_cmd": "fastboot flashing unlock", "architecture": "arm64"}
	return PerfilDispositivo(codename=codename, fabricante="Google", nombre=nombre, ficha=ficha, revisado={})


def perfiles_disponibles() -> list[tuple[str, str]]:
	"""(codename, nombre) de todos los teléfonos conocidos, ordenados por nombre."""
	resultado = {}
	for clave, ficha in _fichas().items():
		codename = ficha.get("codename", clave)
		resultado[codename] = f"{ficha.get('vendor', '')} {ficha.get('name', '')}".strip()
	for archivo in (paths.ruta_catalogo() / "perfiles").glob("*.json"):
		datos = perfil_revisado(archivo.stem)
		resultado[archivo.stem] = datos.get("nombre", archivo.stem)
	return sorted(resultado.items(), key=lambda par: par[1].lower())


def actualizar_ficha(codename: str) -> dict:
	"""Descarga la ficha vigente de la wiki desde GitHub y la guarda en la caché."""
	import yaml

	texto = obtener_texto(URL_FICHA_WIKI.format(codename=codename), "Wiki de LineageOS")
	datos = yaml.safe_load(texto) or {}
	return guardar_ficha(codename, datos)


def guardar_ficha(codename: str, datos: dict) -> dict:
	"""Guarda una ficha ya leída (separado para poder probarlo sin red)."""
	from app.catalogo.fichas import convertir_ficha

	ficha = convertir_ficha(datos)
	destino = paths.ruta_cache() / "fichas"
	destino.mkdir(parents=True, exist_ok=True)
	(destino / f"{codename}.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=1), encoding="utf-8")
	global _FICHAS
	_FICHAS = None
	return ficha


# ── Consulta de opciones ─────────────────────────────────────────────────────


@dataclass
class ResultadoCatalogo:
	"""Todo lo que se encontró para un teléfono, con los proveedores que fallaron."""

	codename: str
	roms: list[OpcionRom] = field(default_factory=list)
	recoveries: list[OpcionRecovery] = field(default_factory=list)
	complementos: list[PaqueteComplemento] = field(default_factory=list)
	errores: list[str] = field(default_factory=list)
	consultado: str = ""

	def a_diccionario(self) -> dict:
		from dataclasses import asdict

		return {
			"codename": self.codename,
			"consultado": self.consultado,
			"errores": self.errores,
			"roms": [r.a_diccionario() for r in self.roms],
			"recoveries": [asdict(r) | {"cualificacion": r.cualificacion.value} for r in self.recoveries],
			"complementos": [asdict(c) for c in self.complementos],
		}


def roms_manuales(codename: str) -> list[OpcionRom]:
	ruta = paths.ruta_catalogo() / "roms_manuales.json"
	try:
		datos = json.loads(ruta.read_text(encoding="utf-8"))
	except (OSError, ValueError):
		return []
	return [OpcionRom.desde_diccionario(r) for r in datos.get("roms", []) if r.get("codename") == codename]


def consultar(codename: str, al_avanzar: Callable[[str], None] | None = None, perfil: PerfilDispositivo | None = None) -> ResultadoCatalogo:
	"""Consulta todos los proveedores para ``codename`` (en un hilo de fondo).

	Un proveedor que falla no impide los demás: queda anotado en ``errores``.
	"""
	resultado = ResultadoCatalogo(codename=codename, consultado=ahora_iso())
	perfil = perfil or cargar_perfil(codename)
	arquitectura = perfil.arquitectura if perfil else "arm64"

	def paso(nombre: str, funcion: Callable[[], Any]) -> Any:
		if al_avanzar:
			al_avanzar(_("Consultando {nombre}...").format(nombre=nombre))
		try:
			return funcion()
		except ProveedorNoDisponible as error:
			resultado.errores.append(error.mensaje_usuario)
		except Exception as error:  # noqa: BLE001 - un proveedor roto no tumba el catálogo
			log.exception("Fallo inesperado en el proveedor %s", nombre)
			resultado.errores.append(_("No se pudo comprobar {nombre}: {error}").format(nombre=nombre, error=error))
		return None

	for nombre, funcion in (
		("LineageOS", lambda: roms.lineageos(codename)),
		("LineageOS for microG", lambda: roms.lineage_microg(codename)),
		("/e/OS", lambda: roms.eos(codename)),
		("crDroid", lambda: roms.crdroid(codename)),
	):
		if nombre == "crDroid":
			from app.catalogo import recetas
			from app.catalogo.proveedores import grapheneos

			if recetas.grapheneos_de(codename):
				encontradas = paso("GrapheneOS", lambda: grapheneos.grapheneos(codename))
				if encontradas:
					resultado.roms.extend(encontradas)
		encontradas = paso(nombre, funcion)
		if encontradas:
			resultado.roms.extend(encontradas)
	resultado.roms.extend(roms_manuales(codename))
	if perfil and perfil.es_revisado:
		for rom in resultado.roms:
			if rom.receta in perfil.revisado.get("rutas_permitidas", []) and rom.cualificacion == Cualificacion.DOCUMENTADA and rom.proyecto.startswith("LineageOS"):
				rom.cualificacion = Cualificacion.REVISADA
			if perfil.firmware_android and rom.proyecto.startswith("LineageOS"):
				rom.firmware_requerido = _("Android {version} del fabricante").format(version=perfil.firmware_android)

	vistos = set()
	for rom in resultado.roms:
		recovery = recoveries.recovery_de_rom(rom, perfil.particion_recovery if perfil else "boot")
		if recovery and recovery.id not in vistos:
			vistos.add(recovery.id)
			resultado.recoveries.append(recovery)
	from app.catalogo import recetas

	ficha_twrp = recetas.twrp_de(codename, perfil.fabricante if perfil else "")
	carpeta_twrp = str((ficha_twrp or {}).get("downloadfolder") or codename)
	fuentes_recovery = [("TWRP", lambda: recoveries.twrp(codename, carpeta_twrp)), ("OrangeFox", lambda: recoveries.orangefox(codename))]
	if perfil and ficha_twrp is None and recetas.twrp_de(codename) is not None:
		# El nombre en clave existe en TWRP, pero es de otra marca: no se ofrece ese TWRP.
		fuentes_recovery = fuentes_recovery[1:]
	for nombre, funcion in fuentes_recovery:
		encontrados = paso(nombre, funcion)
		if encontrados:
			resultado.recoveries.extend(encontrados)

	versiones_android = sorted({r.android for r in resultado.roms if r.android and r.android != "?"})
	for android in versiones_android:
		mtg = paso(f"MindTheGapps {android}", lambda a=android: complementos.mindthegapps(a, "arm64" if "64" in arquitectura else "arm"))
		if mtg:
			resultado.complementos.append(mtg)
		nik = paso(f"NikGApps {android}", lambda a=android: complementos.nikgapps(a))
		if nik:
			resultado.complementos.extend(nik)
		lite = paso(f"LiteGApps {android}", lambda a=android: complementos.litegapps(a))
		if lite:
			resultado.complementos.extend(lite)
	for paquete in complementos.VOCES_FDROID:
		voz = paso("F-Droid", lambda p=paquete: complementos.voz_fdroid(p))
		if voz:
			resultado.complementos.append(voz)
	guardar_cache(resultado)
	return resultado


def ruta_cache_catalogo(codename: str) -> Path:
	return paths.ruta_cache() / f"catalogo_{codename}.json"


def guardar_cache(resultado: ResultadoCatalogo) -> None:
	try:
		ruta_cache_catalogo(resultado.codename).write_text(json.dumps(resultado.a_diccionario(), ensure_ascii=False, indent=1), encoding="utf-8")
	except OSError:
		log.exception("No se pudo guardar la caché del catálogo")


def cargar_cache(codename: str) -> ResultadoCatalogo | None:
	"""Última consulta guardada (con su fecha), para trabajar sin red."""
	from app.catalogo.modelos import Artefacto

	ruta = ruta_cache_catalogo(codename)
	if not ruta.is_file():
		return None
	try:
		datos = json.loads(ruta.read_text(encoding="utf-8"))
	except (OSError, ValueError):
		return None
	resultado = ResultadoCatalogo(codename=codename, consultado=datos.get("consultado", ""), errores=list(datos.get("errores", [])))
	resultado.roms = [OpcionRom.desde_diccionario(r) for r in datos.get("roms", [])]
	for r in datos.get("recoveries", []):
		r = dict(r)
		r["artefacto"] = Artefacto.desde_diccionario(r["artefacto"]) if r.get("artefacto") else None
		r["cualificacion"] = Cualificacion(r.get("cualificacion", "descubierta"))
		resultado.recoveries.append(OpcionRecovery(**r))
	for c in datos.get("complementos", []):
		c = dict(c)
		c["artefacto"] = Artefacto.desde_diccionario(c["artefacto"]) if c.get("artefacto") else None
		resultado.complementos.append(PaqueteComplemento(**c))
	return resultado
