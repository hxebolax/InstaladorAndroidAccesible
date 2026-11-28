"""Configuración accesible del primer arranque por ADB.

Funciona si el teléfono confía en este PC (paquete «Primer arranque
accesible» o autorización manual). Cada ajuste se comprueba después de
escribirlo: si no se puede comprobar, se dice.

Componentes confirmados (manifiesto de TalkBack y superposición de
MindTheGapps): ``com.google.android.marvin.talkback/com.google.android.marvin.talkback.TalkBackService``.
"""

from __future__ import annotations

import builtins
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from app.transportes.adb import Adb

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


TALKBACK_PAQUETE = "com.google.android.marvin.talkback"
TALKBACK_SERVICIO = "com.google.android.marvin.talkback/com.google.android.marvin.talkback.TalkBackService"
VOCES = {
	"com.google.android.tts": "Google TTS",
	"com.reecedunn.espeak": "eSpeak NG",
	"com.github.olga_yakovleva.rhvoice.android": "RHVoice",
}


@dataclass
class InformeAccesibilidad:
	"""Lo que se comprobó y se cambió en el primer arranque."""

	arrancado: bool = False
	idioma: str | None = None
	talkback_instalado: bool | None = None
	talkback_activo: bool | None = None
	voz: str | None = None
	acciones: list[str] = field(default_factory=list)
	avisos: list[str] = field(default_factory=list)

	def texto(self) -> str:
		def valor(dato) -> str:
			return {True: _("sí"), False: _("no"), None: _("no comprobado")}.get(dato, str(dato))

		lineas = [
			_("Android ha terminado de arrancar: {v}").format(v=valor(self.arrancado)),
			_("Idioma del sistema: {v}").format(v=self.idioma or _("no comprobado")),
			_("TalkBack instalado: {v}").format(v=valor(self.talkback_instalado)),
			_("TalkBack activado: {v}").format(v=valor(self.talkback_activo)),
			_("Motor de voz: {v}").format(v=self.voz or _("no comprobado")),
		]
		if self.acciones:
			lineas.append(_("Cambios hechos:"))
			lineas.extend(f"- {a}" for a in self.acciones)
		if self.avisos:
			lineas.append(_("Avisos:"))
			lineas.extend(f"- {a}" for a in self.avisos)
		return "\n".join(lineas)


class ConfiguradorPrimerArranque:
	"""Ajustes de accesibilidad por ADB con el teléfono ya en Android."""

	def __init__(self, adb: Adb, serial: str, cancelacion=None) -> None:
		self._adb = adb
		self.serial = serial
		self._cancelacion = cancelacion

	def _cancelado(self) -> bool:
		return bool(self._cancelacion is not None and getattr(self._cancelacion, "cancelado", False))

	def _shell(self, *argumentos: str, tiempo: float = 30.0) -> str:
		resultado = self._adb.shell(self.serial, list(argumentos), tiempo=tiempo)
		return resultado.salida.strip() if resultado.correcto else ""

	def esperar_arranque(self, tiempo_maximo: float = 1200.0, al_esperar: Callable[[float], None] | None = None) -> bool:
		"""Espera ``sys.boot_completed=1``. El primer arranque puede tardar 15 minutos."""
		inicio = time.monotonic()
		while time.monotonic() - inicio < tiempo_maximo and not self._cancelado():
			if self._adb.estado(self.serial) == "device" and self._shell("getprop", "sys.boot_completed") == "1":
				return True
			if al_esperar:
				al_esperar(time.monotonic() - inicio)
			time.sleep(5)
		return False

	def paquete_instalado(self, paquete: str) -> bool:
		return f"package:{paquete}" in self._shell("pm", "list", "packages", paquete).splitlines()

	def instalar_apk(self, apk: Path) -> bool:
		resultado = self._adb.instalar_apk(self.serial, apk)
		return resultado.correcto and "Success" in resultado.texto

	def configurar(self, idioma: str = "es-ES", voz_preferida: str | None = None, apks: list[Path] | None = None) -> InformeAccesibilidad:
		"""Comprueba y activa TalkBack, la voz y el idioma. No toca cuentas ni el asistente."""
		informe = InformeAccesibilidad(arrancado=True)
		for apk in apks or []:
			if self.instalar_apk(apk):
				informe.acciones.append(_("Instalada la aplicación {nombre}").format(nombre=apk.name))
			else:
				informe.avisos.append(_("No se pudo instalar {nombre}").format(nombre=apk.name))

		informe.idioma = self._shell("getprop", "persist.sys.locale") or self._shell("getprop", "ro.product.locale") or None
		if idioma and informe.idioma and informe.idioma.lower() != idioma.lower():
			# Respaldo sin root: el ajuste persistente de idiomas del sistema. Se aplica al reiniciar.
			self._shell("settings", "put", "system", "system_locales", idioma)
			informe.avisos.append(
				_("El idioma del sistema es {actual}. Se ha guardado {idioma} como idioma preferido; si no cambia tras reiniciar, cámbielo en Ajustes, Sistema, Idiomas.").format(
					actual=informe.idioma, idioma=idioma
				)
			)

		informe.talkback_instalado = self.paquete_instalado(TALKBACK_PAQUETE)
		if informe.talkback_instalado:
			actuales = self._shell("settings", "get", "secure", "enabled_accessibility_services")
			servicios = [s for s in actuales.split(":") if s and s != "null"]
			if TALKBACK_SERVICIO not in servicios:
				# Se conservan los servicios que ya hubiera activos.
				servicios.append(TALKBACK_SERVICIO)
				self._shell("settings", "put", "secure", "enabled_accessibility_services", ":".join(servicios))
				informe.acciones.append(_("TalkBack activado"))
			self._shell("settings", "put", "secure", "accessibility_enabled", "1")
			self._shell("settings", "put", "secure", "accessibility_shortcut_target_service", TALKBACK_SERVICIO)
			self._shell("settings", "put", "secure", "accessibility_shortcut_dialog_shown", "1")
			informe.talkback_activo = TALKBACK_SERVICIO in self._shell("settings", "get", "secure", "enabled_accessibility_services")
			if not informe.talkback_activo:
				informe.avisos.append(_("No se pudo comprobar que TalkBack quedara activo. Mantenga pulsadas las dos teclas de volumen tres segundos para activarlo."))
		else:
			informe.avisos.append(_("TalkBack no está instalado. Instale un paquete que lo incluya (MindTheGapps o el complemento GoogleTalkback)."))

		motores = [p for p in ([voz_preferida] if voz_preferida else []) + list(VOCES) if p and self.paquete_instalado(p)]
		if motores:
			motor = motores[0]
			self._shell("settings", "put", "secure", "tts_default_synth", motor)
			if idioma:
				self._shell("settings", "put", "secure", "tts_default_locale", f"{motor}:{idioma}")
			informe.voz = VOCES.get(motor, motor)
			informe.acciones.append(_("Voz predeterminada: {voz}").format(voz=informe.voz))
		else:
			informe.avisos.append(_("No hay ningún motor de voz instalado."))
		return informe

	def desactivar_depuracion(self) -> bool:
		"""Desactiva la depuración USB (se recomienda al terminar)."""
		self._shell("settings", "put", "global", "adb_enabled", "0")
		return True
