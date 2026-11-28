"""Diálogo de tarea larga: progreso regulado, historial legible y Cancelar.

La tarea corre en un hilo; el diálogo solo recibe avisos por ``wx.CallAfter``.
El historial es un campo de solo lectura que se puede recorrer con las
flechas y leer en braille; la voz solo anuncia hitos (cada 10 %) y el final.
"""

from __future__ import annotations

import builtins
import logging
import threading
from collections.abc import Callable
from typing import Any

import wx

from app.ui.accesibilidad import voz
from app.ui.accesibilidad.dialogos import preparar_dialogo
from app.ui.accesibilidad.progreso import IndicadorProgreso

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


class Cancelacion:
	"""Token compatible con descargas (``cancelado``) y con ``threading.Event``."""

	def __init__(self) -> None:
		self._evento = threading.Event()

	@property
	def cancelado(self) -> bool:
		return self._evento.is_set()

	def is_set(self) -> bool:
		return self._evento.is_set()

	def cancelar(self) -> None:
		self._evento.set()


class DialogoTarea(wx.Dialog):
	"""Ejecuta ``trabajo(avisar, cancelacion)`` y muestra su avance."""

	def __init__(
		self,
		padre: wx.Window | None,
		titulo: str,
		trabajo: Callable[[Callable[[str, int | None], None], Cancelacion], Any],
		cerrar_al_terminar: bool = False,
		aviso_final: str = "",
		etiqueta_cierre: str = "",
	) -> None:
		"""Al terminar bien se anuncia ``aviso_final`` y el botón pasa a
		``etiqueta_cierre`` («Cerrar y continuar»), con el foco: cerrar ya no es
		cancelar. Con ``cerrar_al_terminar`` se cierra solo. Si hay un error o se
		cancela, se queda abierto con el historial y el botón dice «Cerrar»."""
		super().__init__(padre, title=titulo, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
		self._trabajo = trabajo
		self._cerrar_al_terminar = cerrar_al_terminar
		self._aviso_final = aviso_final or _("Terminado. Pulse «Cerrar y continuar» para seguir.")
		self._etiqueta_cierre = etiqueta_cierre or _("&Cerrar y continuar")
		self.cancelacion = Cancelacion()
		self.resultado: Any = None
		self.error: BaseException | None = None
		self._terminado = False
		self._ultimo_hito = -10

		self.progreso = IndicadorProgreso(self, _("Progreso"), anunciar=False)
		etiqueta = wx.StaticText(self, label=_("&Historial:"))
		self.historial = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, size=self.FromDIP(wx.Size(560, 260)), name=_("Historial"))
		# Id propio (no wx.ID_CANCEL): al terminar, este botón CONTINÚA, no cancela.
		self.boton = wx.Button(self, wx.ID_ANY, _("&Cancelar"))
		self.boton.Bind(wx.EVT_BUTTON, self._al_boton)
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(self.progreso, 0, wx.EXPAND | wx.ALL, 8)
		sizer.Add(etiqueta, 0, wx.LEFT | wx.RIGHT, 8)
		sizer.Add(self.historial, 1, wx.EXPAND | wx.ALL, 8)
		sizer.Add(self.boton, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
		self.SetSizerAndFit(sizer)
		preparar_dialogo(self, foco_inicial=self.historial)
		# Después de preparar_dialogo: este manejador se atiende antes que el suyo.
		self.Bind(wx.EVT_CHAR_HOOK, self._al_escape)
		self.Bind(wx.EVT_CLOSE, self._al_cerrar)
		wx.CallAfter(self._empezar)

	def _empezar(self) -> None:
		def envoltorio() -> None:
			try:
				resultado = self._trabajo(self._avisar, self.cancelacion)
			except BaseException as error:  # noqa: BLE001 - se muestra a la persona y se registra
				log.exception("La tarea «%s» falló", self.GetTitle())
				wx.CallAfter(self._terminar, None, error)
				return
			wx.CallAfter(self._terminar, resultado, None)

		threading.Thread(target=envoltorio, daemon=True, name=f"dialogo-{self.GetTitle()}").start()

	def _avisar(self, texto: str, porcentaje: int | None = None) -> None:
		wx.CallAfter(self._al_aviso, texto, porcentaje)

	def _al_aviso(self, texto: str, porcentaje: int | None) -> None:
		if not self:
			return
		if porcentaje is None:
			self.progreso.fase(texto, indeterminado=True)
			self.historial.AppendText(texto + "\n")
			voz.hablar(texto, interrumpir=False)
			self._ultimo_hito = -10
		else:
			self.progreso.porcentaje(porcentaje, texto)
			if porcentaje - self._ultimo_hito >= 10 or porcentaje == 100:
				self._ultimo_hito = porcentaje
				self.historial.AppendText(f"{texto}: {porcentaje} %\n")
				voz.hablar(_("{p} por ciento").format(p=porcentaje), interrumpir=False)

	def _terminar(self, resultado: Any, error: BaseException | None) -> None:
		if not self:
			return
		self._terminado = True
		self.resultado = resultado
		self.error = error
		if error is not None:
			mensaje = getattr(error, "mensaje_usuario", None) or str(error) or type(error).__name__
			texto = _("No se pudo completar: {m}").format(m=mensaje)
		elif self.cancelacion.cancelado:
			texto = _("Cancelado.")
		else:
			texto = self._aviso_final
		correcto = error is None and not self.cancelacion.cancelado
		self.progreso.terminar(texto)
		self.historial.AppendText(texto + "\n")
		voz.hablar(texto, interrumpir=True)
		self.boton.SetLabel(self._etiqueta_cierre if correcto else _("&Cerrar"))
		self.boton.SetDefault()
		self.boton.SetFocus()
		self.Layout()
		if error is None and not self.cancelacion.cancelado and self._cerrar_al_terminar:
			# Se cierra sola: el aviso hablado ya ha dicho qué viene después.
			wx.CallLater(1500, self._cerrar_si_sigue_abierto)

	def _cerrar_si_sigue_abierto(self) -> None:
		if self and self.IsModal():
			self.EndModal(wx.ID_OK)

	def _al_escape(self, evento: wx.KeyEvent) -> None:
		"""Escape hace lo mismo que el botón: cancelar mientras trabaja, cerrar al terminar."""
		if evento.GetKeyCode() == wx.WXK_ESCAPE and not evento.HasAnyModifiers():
			self._al_boton(None)
			return
		evento.Skip()

	def _al_boton(self, _evento) -> None:
		if self._terminado:
			self.EndModal(wx.ID_OK if self.error is None and not self.cancelacion.cancelado else wx.ID_CANCEL)
		else:
			self.cancelacion.cancelar()
			self.historial.AppendText(_("Cancelando...") + "\n")
			voz.hablar(_("Cancelando..."))

	def _al_cerrar(self, evento: wx.CloseEvent) -> None:
		if not self._terminado:
			self.cancelacion.cancelar()
			evento.Veto()
			return
		evento.Skip()


def ejecutar_con_progreso(
	padre: wx.Window | None,
	titulo: str,
	trabajo,
	cerrar_al_terminar: bool = False,
	aviso_final: str = "",
	etiqueta_cierre: str = "",
) -> tuple[bool, Any, BaseException | None]:
	"""Abre el diálogo de forma modal. Devuelve (correcto, resultado, error).

	Al terminar bien, anuncia ``aviso_final`` y el botón pasa a «Cerrar y
	continuar»; si falla o se cancela, el historial queda a la vista y el botón
	dice «Cerrar».
	"""
	with DialogoTarea(padre, titulo, trabajo, cerrar_al_terminar, aviso_final, etiqueta_cierre) as dialogo:
		dialogo.ShowModal()
		return dialogo.error is None and not dialogo.cancelacion.cancelado, dialogo.resultado, dialogo.error
