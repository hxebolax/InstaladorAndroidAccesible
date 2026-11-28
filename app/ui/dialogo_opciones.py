"""Opciones de la aplicación: idioma, voz, lectura de las listas, detección, adb y actualizaciones.

Patrón accesible: etiqueta creada justo antes de cada campo, casillas que se
nombran solas, Aceptar (Intro) y Cancelar (Escape) en español, ayuda Ctrl+H
en cada control y foco inicial en el primero.
"""

from __future__ import annotations

import builtins

import wx

from app.core import i18n
from app.core.config import Configuracion
from app.ui.accesibilidad.dialogos import crear_botonera, preparar_dialogo


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


def N_(texto: str) -> str:
	return texto


CASILLAS = [
	("general.anunciar_arranque", N_("Anunciar el arranque por &voz"), N_("Dice el nombre de la aplicación al abrirla.")),
	("voz.activada", N_("Avisos &hablados de cada paso"), N_("Además del lector de pantalla y la barra de estado, la aplicación anuncia los hitos de cada operación.")),
	("voz.porcentajes", N_("Anunciar los porcen&tajes cada 10 %"), N_("Durante descargas e instalaciones.")),
	("actualizaciones.comprobar_al_iniciar", N_("Buscar act&ualizaciones de la aplicación al iniciar"), N_("Consulta las publicaciones de GitHub al abrir la aplicación.")),
	("instalacion.activar_adb_recovery", N_("Proponer activar ADB en el &recovery en el asistente"), N_("Valor inicial de esa casilla en el asistente.")),
	("instalacion.paquete_accesible", N_("Proponer el paquete «Primer arranque accesi&ble»"), N_("Valor inicial de esa casilla en el asistente.")),
]
# Lectura de las listas al moverse por sus columnas (como Preferencias, Accesibilidad de SocialRSS).
CASILLAS_LISTAS = [
	("accesibilidad.lista_numero_fila", N_("Decir el número de &fila («Fila 1»)"), N_("Al moverse por las columnas, empieza diciendo en qué fila está.")),
	("accesibilidad.lista_cabecera", N_("Decir el nombre de la colu&mna («Modelo», «Estado»...)"), N_("Al moverse por las columnas, dice el nombre de la columna antes de su contenido.")),
	("accesibilidad.lista_contenido", N_("Decir el conte&nido de la celda"), N_("Al moverse por las columnas, dice lo que pone en la celda.")),
]


class DialogoOpciones(wx.Dialog):
	"""Preferencias generales."""

	def __init__(self, padre: wx.Window | None, configuracion: Configuracion) -> None:
		super().__init__(padre, title=_("Opciones"))
		self._config = configuracion
		self.casillas: dict[str, wx.CheckBox] = {}
		principal = wx.BoxSizer(wx.VERTICAL)

		etiqueta_idioma = wx.StaticText(self, label=_("&Idioma de la aplicación (se aplica al reiniciar):"))
		self._idiomas = ["", *i18n.idiomas_disponibles()]
		nombres = [_("Automático (el de Windows)")] + [i18n.nombre_idioma(c) for c in self._idiomas[1:]]
		self.idioma = wx.Choice(self, choices=nombres, name=_("Idioma de la aplicación"))
		actual = configuracion.obtener("idioma.interfaz", "")
		self.idioma.SetSelection(self._idiomas.index(actual) if actual in self._idiomas else 0)
		self.idioma.SetHelpText(_("El español es el idioma principal; el inglés viene incluido. Se aplica al volver a abrir la aplicación."))
		principal.Add(etiqueta_idioma, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
		principal.Add(self.idioma, 0, wx.EXPAND | wx.ALL, 8)

		for clave, etiqueta, ayuda in CASILLAS:
			casilla = wx.CheckBox(self, label=_(etiqueta))
			casilla.SetValue(bool(configuracion.obtener(clave, True)))
			casilla.SetHelpText(_(ayuda))
			self.casillas[clave] = casilla
			principal.Add(casilla, 0, wx.ALL, 6)

		caja = wx.StaticBoxSizer(wx.VERTICAL, self, _("Lectura de las listas"))
		explicacion = wx.StaticText(
			caja.GetStaticBox(),
			label=_("Al moverse por las columnas de las listas (flechas izquierda y derecha, o Control más un número), elija qué se dice de cada celda:"),
		)
		explicacion.Wrap(self.FromDIP(460))
		caja.Add(explicacion, 0, wx.ALL, 6)
		for clave, etiqueta, ayuda in CASILLAS_LISTAS:
			casilla = wx.CheckBox(caja.GetStaticBox(), label=_(etiqueta))
			casilla.SetValue(bool(configuracion.obtener(clave, True)))
			casilla.SetHelpText(_(ayuda))
			self.casillas[clave] = casilla
			caja.Add(casilla, 0, wx.ALL, 6)
		nota = wx.StaticText(caja.GetStaticBox(), label=_("Si desactiva las tres, se dirá igualmente el contenido de la celda."))
		caja.Add(nota, 0, wx.ALL, 6)
		principal.Add(caja, 0, wx.EXPAND | wx.ALL, 8)

		etiqueta_intervalo = wx.StaticText(self, label=_("Buscar teléfonos cada estos &segundos (0 = solo con F5):"))
		self.intervalo = wx.SpinCtrl(self, min=0, max=600, initial=int(configuracion.obtener("dispositivos.intervalo_deteccion", 5)), name=_("Segundos entre búsquedas"))
		principal.Add(etiqueta_intervalo, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
		principal.Add(self.intervalo, 0, wx.ALL, 8)

		etiqueta_puerto = wx.StaticText(self, label=_("&Puerto del servidor de adb (0 = el estándar, 5037):"))
		self.puerto = wx.SpinCtrl(self, min=0, max=65535, initial=int(configuracion.obtener("adb.puerto", 0)), name=_("Puerto del servidor de adb"))
		self.puerto.SetHelpText(_("Cámbielo solo si otro programa usa su propio adb y se pelean por el teléfono. Se aplica al reiniciar."))
		principal.Add(etiqueta_puerto, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
		principal.Add(self.puerto, 0, wx.ALL, 8)

		principal.Add(crear_botonera(self, wx.OK | wx.CANCEL), 0, wx.EXPAND | wx.ALL, 8)
		self.SetSizerAndFit(principal)
		self.CentreOnParent()
		preparar_dialogo(self, foco_inicial=self.idioma)

	def aplicar(self) -> None:
		self._config.establecer("idioma.interfaz", self._idiomas[max(0, self.idioma.GetSelection())])
		for clave, casilla in self.casillas.items():
			self._config.establecer(clave, casilla.GetValue())
		self._config.establecer("dispositivos.intervalo_deteccion", self.intervalo.GetValue())
		self._config.establecer("adb.puerto", self.puerto.GetValue())
		self._config.guardar()
