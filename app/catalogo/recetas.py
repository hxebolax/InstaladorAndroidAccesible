"""Rutas de instalación disponibles para cada teléfono y su nivel de autonomía.

Combina tres fuentes que viajan con el programa:

- ``dispositivos_lineage.json``: fichas de la wiki de LineageOS.
- ``twrp_dispositivos.json``: teléfonos con TWRP oficial (TeamWin/twrpme).
- ``grapheneos_dispositivos.json``: Pixel con GrapheneOS.

La autonomía se calcula con honestidad:

- El desbloqueo del bootloader SIEMPRE exige confirmar con los botones del
  teléfono (lo impone el propio bootloader, ninguna aplicación puede saltarlo).
- «Autónoma»: después del desbloqueo, todo lo hace el PC (TWRP por órdenes,
  GrapheneOS por fastboot).
- «Guiada»: hay pulsaciones de botones en el recovery, cada una explicada por
  voz y comprobada por USB.
- Algunos fabricantes exigen un código o su propia herramienta para desbloquear.
"""

from __future__ import annotations

import builtins
import json
import logging
from dataclasses import dataclass, field

from app.catalogo.catalogo import DESBLOQUEO_CON_CODIGO, DESBLOQUEO_EXTERNO, METODOS_FASTBOOT, PerfilDispositivo, cargar_perfil
from app.core import paths

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


@dataclass
class RutaPosible:
	"""Una forma de instalar en un teléfono concreto."""

	id: str  # lineage_recovery, twrp_temporal, grapheneos_fastboot
	sistema: str  # LineageOS, GrapheneOS
	autonomia: str  # autonoma, guiada
	pulsaciones: int  # pulsaciones de botón aproximadas además del desbloqueo
	descripcion: str
	avisos: list[str] = field(default_factory=list)


@dataclass
class Compatibilidad:
	"""Lo que se puede hacer con un teléfono."""

	codename: str
	nombre: str
	rutas: list[RutaPosible]
	desbloqueo: str  # fastboot, codigo, externo, ninguno
	explicacion_desbloqueo: str
	motivo_no_compatible: str = ""

	@property
	def compatible(self) -> bool:
		return bool(self.rutas)

	@property
	def mejor(self) -> RutaPosible | None:
		orden = {"autonoma": 0, "guiada": 1}
		return min(self.rutas, key=lambda r: (orden.get(r.autonomia, 9), r.pulsaciones)) if self.rutas else None

	def resumen(self) -> str:
		if not self.rutas:
			return _("No compatible: {motivo}").format(motivo=self.motivo_no_compatible)
		mejor = self.mejor
		texto = {
			"autonoma": _("Autónoma: solo hay que confirmar el desbloqueo con los botones"),
			"guiada": _("Guiada: unas {n} pulsaciones de botón explicadas por voz").format(n=mejor.pulsaciones),
		}[mejor.autonomia]
		if self.desbloqueo == "codigo":
			texto += _("; el fabricante exige un código de desbloqueo")
		elif self.desbloqueo == "externo":
			texto += _("; el desbloqueo se hace antes con la herramienta del fabricante")
		return texto

	def texto(self) -> str:
		lineas = [self.nombre, _("Nombre en clave: {c}").format(c=self.codename), _("Desbloqueo: {d}").format(d=self.explicacion_desbloqueo)]
		if not self.rutas:
			lineas.append(_("No compatible con esta aplicación: {m}").format(m=self.motivo_no_compatible))
		for ruta in self.rutas:
			lineas.append(_("- {sistema}, ruta {id}: {desc}").format(sistema=ruta.sistema, id=ruta.id, desc=ruta.descripcion))
			lineas.extend(f"  {aviso}" for aviso in ruta.avisos)
		return "\n".join(lineas)


_CACHE: dict[str, dict] = {}


def _datos(nombre: str) -> dict:
	if nombre not in _CACHE:
		ruta = paths.ruta_catalogo() / nombre
		try:
			_CACHE[nombre] = json.loads(ruta.read_text(encoding="utf-8")).get("dispositivos", {})
		except (OSError, ValueError):
			log.info("No hay %s en el catálogo.", nombre)
			_CACHE[nombre] = {}
	return _CACHE[nombre]


# Fabricantes que la wiki de LineageOS y TWRP escriben distinto pero son el mismo grupo.
_GRUPOS_FABRICANTE = ({"lenovo", "motorola", "zuk"}, {"realme", "oppo", "oneplus"}, {"xiaomi", "redmi", "poco"}, {"huawei", "honor"})


def _mismo_fabricante(wiki: str, ficha_twrp: dict) -> bool:
	"""¿La ficha de TWRP es del mismo fabricante que el teléfono?

	Hay nombres en clave repetidos entre marcas (berlin, otter, sunstone,
	tulip): sin esta comprobación se ofrecería el TWRP de otro teléfono.
	Los Nexus figuran en la wiki como Google y en TWRP con su fabricante real.
	"""
	a = wiki.strip().lower()
	b = str(ficha_twrp.get("oem", "")).strip().lower()
	if not a or not b or a == b or a in b.replace("/", " ").split():
		return True
	if a == "google" and "nexus" in str(ficha_twrp.get("nombre", "")).lower():
		return True
	return any(a in grupo and b in grupo for grupo in _GRUPOS_FABRICANTE)


def twrp_de(codename: str, fabricante: str = "") -> dict | None:
	"""Ficha de TWRP oficial del teléfono (o ``None``), solo si coincide el fabricante."""
	ficha = _datos("twrp_dispositivos.json").get(codename)
	if ficha is not None and fabricante and not _mismo_fabricante(fabricante, ficha):
		otra = next((o for o in ficha.get("otras_fichas", []) if _mismo_fabricante(fabricante, o)), None)
		if otra is None:
			log.info("TWRP de %s es de %s, no de %s: no se ofrece.", codename, ficha.get("oem"), fabricante)
		return otra
	return ficha


def grapheneos_de(codename: str) -> dict | None:
	"""Ficha de GrapheneOS del teléfono (o ``None``)."""
	return _datos("grapheneos_dispositivos.json").get(codename)


def _desbloqueo(perfil: PerfilDispositivo | None, metodo: str) -> tuple[str, str]:
	if metodo == "samloader_rs":
		if perfil is not None and perfil.ficha.get("before_recovery_install") == "samsung_exynos9xxx":
			return "externo", _("activar «Desbloqueo OEM» y desbloquear antes desde el modo Download («Device unlock mode»), siguiendo el asistente de Samsung con su lector de pantalla")
		return "samsung", _("solo hay que activar «Desbloqueo OEM» en Opciones para desarrolladores (Samsung no tiene orden de desbloqueo)")
	if metodo in DESBLOQUEO_CON_CODIGO:
		return "codigo", _("con el código que da la web del fabricante; la aplicación lee los datos que hay que pegar en esa web")
	if metodo in DESBLOQUEO_EXTERNO:
		return "externo", _("con la herramienta del fabricante, antes de usar esta aplicación")
	if metodo == "fastboot_unlocked":
		return "ninguno", _("el bootloader viene desbloqueado")
	orden = (perfil.orden_desbloqueo if perfil else "flashing unlock").removeprefix("fastboot ").strip()
	return "fastboot", _("«fastboot {orden}» y confirmarlo con los botones del teléfono").format(orden=orden)


def compatibilidad(codename: str) -> Compatibilidad:
	"""Rutas posibles para un teléfono, de la más autónoma a la más guiada."""
	perfil = cargar_perfil(codename)
	grapheneos = grapheneos_de(codename)
	twrp = twrp_de(codename, perfil.fabricante if perfil else "")
	nombre = perfil.nombre_completo if perfil else (grapheneos or {}).get("nombre", codename)
	rutas: list[RutaPosible] = []
	metodo = perfil.metodo if perfil else ("fastboot_nexus" if grapheneos else "")
	tipo_desbloqueo, explicacion = _desbloqueo(perfil, metodo)
	motivo = ""
	if grapheneos and grapheneos.get("soporte", "completo") != "fin":
		rutas.append(
			RutaPosible(
				"grapheneos_fastboot",
				"GrapheneOS",
				"autonoma",
				0,
				_("todo por fastboot desde el PC con la imagen firmada de GrapheneOS; sin recovery."),
				[_(a) for a in grapheneos.get("avisos", [])],
			)
		)
	if perfil is not None:
		soportado, motivo = perfil.soportado
		if soportado and perfil.ficha and perfil.metodo == "samloader_rs":
			rutas.append(
				RutaPosible(
					"lineage_recovery",
					"LineageOS",
					"guiada",
					30,
					_("ruta oficial para Samsung: «adb reboot download», Lineage Recovery escrito con samloader-rs y después el menú del recovery guiado por voz."),
					[
						_("EXPERIMENTAL: no se ha probado todavía con ningún Samsung real; hay que aceptarlo expresamente en el asistente."),
						_("Necesita el controlador USB de Samsung en Windows."),
						_("Tras escribir el recovery hay que forzar el reinicio con los botones; la aplicación avisa por voz del momento exacto."),
					],
				)
			)
		elif soportado and perfil.ficha:
			if twrp and str(twrp.get("supportstatus", "")).lower() != "unsupported":
				rutas.append(
					RutaPosible(
						"twrp_temporal",
						"LineageOS",
						"autonoma",
						0,
						_("TWRP oficial arrancado desde el PC: formato, instalación y reinicios por órdenes."),
						[_("La imagen de TWRP puede ser antigua: su compatibilidad con la versión actual de LineageOS no está garantizada; la aplicación juzga cada paso por el registro de TWRP.")],
					)
				)
			pulsaciones = 30 if perfil.es_ab else 26
			avisos = []
			if perfil.entrada_recovery == "fastboot_menu":
				avisos.append(_("Si el bootloader no acepta «fastboot reboot recovery», se entra al recovery con el menú del bootloader (unas 3 pulsaciones)."))
			rutas.append(
				RutaPosible(
					"lineage_recovery",
					"LineageOS",
					"guiada",
					pulsaciones,
					_("ruta oficial con el recovery de LineageOS; las pulsaciones del menú se explican por voz y se comprueban por USB."),
					avisos,
				)
			)
	elif not grapheneos:
		motivo = _("no está en la wiki de LineageOS ni en la lista de GrapheneOS")
	if perfil is not None and metodo and metodo not in METODOS_FASTBOOT and metodo != "samloader_rs" and not grapheneos:
		motivo = motivo or _("su método de instalación ({m}) no usa fastboot estándar").format(m=metodo)
	return Compatibilidad(codename, nombre, rutas, tipo_desbloqueo, explicacion, motivo)


def todos() -> list[Compatibilidad]:
	"""Compatibilidad de todos los teléfonos conocidos, ordenados por nombre."""
	from app.catalogo.catalogo import perfiles_disponibles

	codenames = {c for c, _n in perfiles_disponibles()} | set(_datos("grapheneos_dispositivos.json"))
	resultado = [compatibilidad(c) for c in codenames]
	return sorted(resultado, key=lambda c: c.nombre.lower())
