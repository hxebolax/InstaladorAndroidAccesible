"""Actualización de la aplicación desde las publicaciones de GitHub.

Usa el actualizador firmado (manifiesto ``version.json`` con firma Ed25519,
ZIP con SHA-256, sustitución que conserva ``data`` y vuelta atrás si la
versión nueva no arranca). Aquí solo se conecta con la ventana principal.
"""

from __future__ import annotations

import logging
import threading

import wx

from app.core.version import APP_VERSION
from app.services import actualizador
from app.ui import dialogo_actualizacion
from app.ui.accesibilidad import voz

log = logging.getLogger(__name__)

_en_curso = threading.Lock()


def configuracion() -> actualizador.Configuracion:
	return actualizador.configuracion_por_defecto(APP_VERSION)


def comprobar_en_segundo_plano(ventana: wx.Window, silencioso: bool) -> None:
	"""Manual (``silencioso=False``): informa siempre. Al arrancar: solo si hay novedad."""
	config = configuracion()
	if not silencioso:
		dialogo_actualizacion.comprobar_manualmente(ventana, config, anunciar=voz.hablar)
		return
	if not _en_curso.acquire(blocking=False):
		return

	def trabajo() -> None:
		try:
			info = actualizador.comprobar(config, respetar_omitida=True)
		except Exception:  # noqa: BLE001 - al arrancar, un fallo de red no molesta a nadie
			log.info("No se pudo comprobar si hay actualizaciones al arrancar.", exc_info=True)
			info = None
		finally:
			_en_curso.release()
		if info is not None:
			wx.CallAfter(dialogo_actualizacion.mostrar_dialogo, ventana, config, info, voz.hablar)

	threading.Thread(target=trabajo, daemon=True, name="actualizaciones-arranque").start()


def al_arrancar(ventana: wx.Window) -> None:
	"""Confirma el arranque tras una actualización (marcador de salud)."""
	try:
		dialogo_actualizacion.al_arrancar(ventana, configuracion(), anunciar=voz.hablar)
	except Exception:  # noqa: BLE001
		log.exception("No se pudo confirmar el arranque tras actualizar")
