"""Ventana principal: teléfonos conectados, su ficha y todas las acciones.

Diseño para lector de pantalla:

- Lista de teléfonos (multicolumna, con lectura por columnas) con su etiqueta
  creada justo antes; foco inicial en ella.
- Ficha del teléfono en un campo de solo lectura (se puede releer y copiar).
- La detección automática cada pocos segundos NO mueve el foco ni cambia la
  selección: se conserva el teléfono elegido por su serial.
- Todo lo importante aparece también como texto (barra de estado y ficha)
  para braille; la voz solo anuncia cambios (teléfono conectado o
  desconectado, cambio de modo).
"""

from __future__ import annotations

import builtins
import logging
import os
import threading
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any

import wx

from app.core import paths
from app.core.config import Configuracion
from app.core.instancia_unica import ORDEN_ABRIR, ORDEN_MOSTRAR, InstanciaUnica, traer_al_frente
from app.core.version import NOMBRE_APLICACION, URL_DONACION
from app.dispositivos.modelos import Dispositivo
from app.services.controlador import Controlador
from app.ui.accesibilidad import voz
from app.ui.accesibilidad.ayuda import describir_control_enfocado
from app.ui.accesibilidad.lista import ListaAccesible
from app.ui.bandeja import IconoBandeja
from app.ui.dialogo_texto import copiar_al_portapapeles, mostrar_error, mostrar_mensaje, mostrar_texto

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


def N_(texto: str) -> str:
	"""Marca una cadena para traducirla después (al mostrarla, con _())."""
	return texto


INTERVALO_BUZON_MS = 500
TAMANO_MINIMO = (500, 400)

# (título, [(nombre, etiqueta, ayuda, tipo) | None]). ``nombre`` → ``_al_<nombre>``.
MENUS: list[tuple[str, list[tuple[str, str, str, int] | None]]] = [
	(
		N_("&Archivo"),
		[
			("exportar_diagnostico", N_("&Guardar el diagnóstico en un archivo..."), N_("Guarda un informe de solo lectura del PC y de los teléfonos, sin datos personales."), wx.ITEM_NORMAL),
			None,
			("carpeta_datos", N_("Abrir la carpeta de &datos"), N_("Abre en el Explorador la carpeta data de la aplicación."), wx.ITEM_NORMAL),
			("carpeta_descargas", N_("Abrir la carpeta de des&cargas"), N_("Abre la carpeta donde se guardan las ROMs y paquetes descargados."), wx.ITEM_NORMAL),
			("carpeta_copias", N_("Abrir la carpeta de c&opias de seguridad"), N_("Abre la carpeta con las copias sacadas del teléfono."), wx.ITEM_NORMAL),
			None,
			("salir", N_("&Salir"), N_("Cierra la aplicación."), wx.ITEM_NORMAL),
		],
	),
	(
		N_("&Teléfono"),
		[
			("detectar", N_("&Detectar teléfonos\tF5"), N_("Vuelve a buscar teléfonos conectados por USB."), wx.ITEM_NORMAL),
			("diagnostico", N_("Diagnós&tico completo...\tCtrl+D"), N_("Informe de solo lectura: Windows, controladores, herramientas y teléfonos."), wx.ITEM_NORMAL),
			("leer_ficha", N_("&Leer la ficha del teléfono\tCtrl+Shift+R"), N_("Lee en voz alta la ficha del teléfono seleccionado."), wx.ITEM_NORMAL),
			None,
			("copias", N_("&Copiar fotos y documentos al PC..."), N_("Copia carpetas del almacenamiento del teléfono al PC antes de borrar."), wx.ITEM_NORMAL),
			("reiniciar_telefono", N_("&Reiniciar el teléfono en otro modo..."), N_("Reinicia en Android, bootloader o recovery (solo lectura de datos)."), wx.ITEM_NORMAL),
		],
	),
	(
		N_("&Instalación"),
		[
			("asistente", N_("&Instalar una ROM (asistente)...\tCtrl+I"), N_("Asistente paso a paso: ROM, recovery, GApps, copias, plan y confirmación."), wx.ITEM_NORMAL),
			("reanudar", N_("&Reanudar o revisar una instalación..."), N_("Muestra las instalaciones guardadas y permite reanudar una detenida."), wx.ITEM_NORMAL),
			None,
			("panel_recovery", N_("Panel del r&ecovery...\tCtrl+E"), N_("Maneja el recovery desde el PC: formatear, instalar, reiniciar, leer el registro."), wx.ITEM_NORMAL),
			None,
			("simulacion", N_("&Modo simulación (sin teléfono real)"), N_("Sustituye el teléfono por uno simulado para aprender el recorrido sin riesgo."), wx.ITEM_CHECK),
		],
	),
	(
		N_("&Catálogo"),
		[
			("catalogo_telefono", N_("&ROMs, recoveries y GApps del teléfono seleccionado..."), N_("Consulta las fuentes oficiales para el teléfono seleccionado."), wx.ITEM_NORMAL),
			("explorar_catalogo", N_("&Explorar los teléfonos compatibles..."), N_("Busca cualquier modelo del catálogo y consulta sus ROMs."), wx.ITEM_NORMAL),
			("actualizar_ficha", N_("Actualizar la &ficha del teléfono desde la wiki de LineageOS"), N_("Descarga la ficha vigente del teléfono seleccionado."), wx.ITEM_NORMAL),
		],
	),
	(
		N_("&Herramientas"),
		[
			("gestor", N_("Gestor del &teléfono: aplicaciones y archivos...\tCtrl+G"), N_("Instala, desinstala, desactiva y restaura aplicaciones (también del sistema) y explora, sube y baja archivos del teléfono."), wx.ITEM_NORMAL),
			None,
			("herramientas", N_("&Descargar o actualizar adb y fastboot..."), N_("Descarga las Platform-Tools oficiales de Google y comprueba su suma."), wx.ITEM_NORMAL),
			("controlador_usb", N_("Controlador &USB de Google..."), N_("Descarga el controlador USB de Google y explica cuándo instalarlo."), wx.ITEM_NORMAL),
			None,
			("registro", N_("Ver el re&gistro de la aplicación\tCtrl+L"), N_("Muestra el registro de esta sesión."), wx.ITEM_NORMAL),
			("carpeta_registros", N_("Abrir la carpeta de &registros"), N_("Abre en el Explorador la carpeta de registros."), wx.ITEM_NORMAL),
			None,
			("opciones", N_("&Opciones...\tCtrl+,"), N_("Idioma, voz, detección automática y valores del asistente."), wx.ITEM_NORMAL),
		],
	),
	(
		N_("Ay&uda"),
		[
			("manual", N_("&Manual de usuario\tF1"), N_("Abre el manual completo."), wx.ITEM_NORMAL),
			("teclas", N_("&Lista de teclas\tCtrl+F1"), N_("Muestra todos los atajos de teclado."), wx.ITEM_NORMAL),
			("compatibles", N_("&Teléfonos compatibles"), N_("Lista de todos los modelos que la aplicación puede instalar, con sus sistemas y rutas."), wx.ITEM_NORMAL),
			("novedades", N_("&Novedades de la versión"), N_("Muestra los cambios de cada versión."), wx.ITEM_NORMAL),
			("ayuda_contextual", N_("Ayuda del control &enfocado\tCtrl+H"), N_("Explica para qué sirve el control que tiene el foco."), wx.ITEM_NORMAL),
			None,
			("actualizaciones", N_("&Buscar actualizaciones..."), N_("Comprueba si hay una versión nueva de la aplicación en GitHub."), wx.ITEM_NORMAL),
			None,
			("cafe", N_("&Invítame a un café si te gusta mi trabajo"), N_("Abre la página de donaciones de PayPal en el navegador."), wx.ITEM_NORMAL),
			("acerca_de", N_("&Acerca de {nombre}..."), N_("Autor, versión, licencia y datos técnicos."), wx.ITEM_NORMAL),
		],
	),
]

COLUMNAS = ((_("Teléfono"), 260), (_("Modo"), 220), (_("Serial"), 140), (_("Compatibilidad"), 130), (_("Batería"), 70))


class VentanaPrincipal(wx.Frame):
	"""Ventana principal de la aplicación."""

	def __init__(self, configuracion: Configuracion, instancia: InstanciaUnica | None = None, controlador: Controlador | None = None) -> None:
		super().__init__(None, title=NOMBRE_APLICACION)
		self._config = configuracion
		from app.ui.accesibilidad.composicion import PreferenciasLectura, establecer_preferencias_globales

		establecer_preferencias_globales(
			lambda: PreferenciasLectura(
				numero_fila=bool(self._config.obtener("accesibilidad.lista_numero_fila", True)),
				cabecera=bool(self._config.obtener("accesibilidad.lista_cabecera", True)),
				contenido=bool(self._config.obtener("accesibilidad.lista_contenido", True)),
			)
		)
		self._instancia = instancia
		self.controlador = controlador or Controlador(configuracion)
		self._bandeja: IconoBandeja | None = None
		self._saliendo = False
		self._forzar_salida = False
		self._detener = threading.Event()
		self._hilos: list[threading.Thread] = []
		self._rect_normal: wx.Rect | None = None
		self._detectando = False
		self._instalando = False
		self.dispositivos: list[Dispositivo] = []
		self.elementos_menu: dict[str, wx.MenuItem] = {}

		self._crear_menus()
		self._crear_contenido()
		self.CreateStatusBar()
		self.SetStatusText(_("Listo"))
		self._aplicar_icono()
		self._restaurar_geometria()

		self.Bind(wx.EVT_CLOSE, self._al_cerrar)
		self.Bind(wx.EVT_SIZE, self._al_cambiar_geometria)
		self.Bind(wx.EVT_MOVE, self._al_cambiar_geometria)

		self._temporizador_buzon = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, self._al_revisar_buzon, self._temporizador_buzon)
		if self._instancia is not None:
			self._temporizador_buzon.Start(INTERVALO_BUZON_MS)
		self._temporizador_deteccion = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, lambda _e: self._detectar(silencioso=True), self._temporizador_deteccion)
		self._programar_deteccion()

	# ── Construcción ─────────────────────────────────────────────────────────

	def _crear_menus(self) -> None:
		barra = wx.MenuBar()
		for titulo, elementos in MENUS:
			menu = wx.Menu()
			for elemento in elementos:
				if elemento is None:
					menu.AppendSeparator()
					continue
				nombre, etiqueta, ayuda, tipo = elemento
				item = menu.Append(wx.ID_ANY, _(etiqueta).format(nombre=NOMBRE_APLICACION), _(ayuda), tipo)
				self.Bind(wx.EVT_MENU, getattr(self, f"_al_{nombre}"), item)
				self.elementos_menu[nombre] = item
			barra.Append(menu, _(titulo))
		self.SetMenuBar(barra)

	def _crear_contenido(self) -> None:
		self.panel = wx.Panel(self)
		etiqueta = wx.StaticText(self.panel, label=_("Teléfonos co&nectados:"))
		self.lista = ListaAccesible(self.panel, _("Teléfonos conectados"), [(t, self.FromDIP(a)) for t, a in COLUMNAS])
		self.lista.SetHelpText(
			_("Lista de teléfonos detectados por USB. Flechas arriba y abajo para elegir; izquierda y derecha leen cada columna. Intro abre el asistente de instalación; F5 vuelve a buscar.")
		)
		self.lista.Bind(wx.EVT_LIST_ITEM_SELECTED, lambda _e: self._mostrar_ficha())
		self.lista.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda _e: self._al_asistente(None))
		self.lista.Bind(wx.EVT_CONTEXT_MENU, self._al_menu_contextual)

		etiqueta_ficha = wx.StaticText(self.panel, label=_("&Ficha del teléfono:"))
		self.ficha = wx.TextCtrl(self.panel, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2, name=_("Ficha del teléfono"))
		self.ficha.SetHelpText(_("Datos del teléfono seleccionado y si esta aplicación puede instalarle una ROM. Campo de solo lectura: léalo con las flechas."))

		self.boton_detectar = wx.Button(self.panel, label=_("&Detectar (F5)"))
		self.boton_asistente = wx.Button(self.panel, label=_("Instalar una &ROM..."))
		self.boton_recovery = wx.Button(self.panel, label=_("Panel del r&ecovery..."))
		self.boton_diagnostico = wx.Button(self.panel, label=_("Dia&gnóstico..."))
		for boton, ayuda, manejador in (
			(self.boton_detectar, _("Busca teléfonos conectados ahora mismo."), self._al_detectar),
			(self.boton_asistente, _("Abre el asistente que instala una ROM desde cero en el teléfono seleccionado."), self._al_asistente),
			(self.boton_recovery, _("Maneja el recovery del teléfono desde el PC."), self._al_panel_recovery),
			(self.boton_diagnostico, _("Informe completo de solo lectura."), self._al_diagnostico),
		):
			boton.SetHelpText(ayuda)
			boton.Bind(wx.EVT_BUTTON, manejador)

		botones = wx.BoxSizer(wx.HORIZONTAL)
		for boton in (self.boton_detectar, self.boton_asistente, self.boton_recovery, self.boton_diagnostico):
			botones.Add(boton, 0, wx.RIGHT, 6)
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(etiqueta, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
		sizer.Add(self.lista, 1, wx.EXPAND | wx.ALL, 8)
		sizer.Add(etiqueta_ficha, 0, wx.LEFT | wx.RIGHT, 8)
		sizer.Add(self.ficha, 1, wx.EXPAND | wx.ALL, 8)
		sizer.Add(botones, 0, wx.ALL, 8)
		self.panel.SetSizer(sizer)

	def _aplicar_icono(self) -> None:
		ruta = paths.ruta_iconos() / "app.ico"
		if ruta.is_file():
			icono = wx.Icon(str(ruta), wx.BITMAP_TYPE_ICO)
			if icono.IsOk():
				self.SetIcon(icono)

	def mostrar(self) -> None:
		self.Show()
		self.Raise()
		wx.CallAfter(self._enfocar_lista)
		wx.CallAfter(self._al_iniciar)

	def _al_iniciar(self) -> None:
		"""Primeras comprobaciones: herramientas, detección, novedades, actualizaciones."""
		if not self.controlador.herramientas_listas():
			eleccion = wx.MessageBox(
				_("No se encuentran adb y fastboot. ¿Quiere descargar ahora las Platform-Tools oficiales de Google (unos 8 MB)?"),
				NOMBRE_APLICACION,
				wx.YES_NO | wx.ICON_QUESTION,
				self,
			)
			if eleccion == wx.YES:
				self._al_herramientas(None)
		self._detectar(silencioso=False)
		if self._config.obtener("actualizaciones.comprobar_al_iniciar", True):
			from app.ui.actualizaciones import comprobar_en_segundo_plano

			comprobar_en_segundo_plano(self, silencioso=True)

	def _enfocar_lista(self) -> None:
		if not self:
			return
		self.lista.SetFocus()
		if self.lista.GetItemCount() and self.lista.GetFocusedItem() < 0:
			self.lista.Focus(0)
			self.lista.Select(0)

	# ── Detección ────────────────────────────────────────────────────────────

	def _programar_deteccion(self) -> None:
		intervalo = int(self._config.obtener("dispositivos.intervalo_deteccion", 5) or 0)
		self._temporizador_deteccion.Stop()
		if intervalo > 0:
			self._temporizador_deteccion.Start(max(2, intervalo) * 1000)

	def _detectar(self, silencioso: bool = False) -> None:
		if self._detectando or self._instalando or self._saliendo:
			return
		self._detectando = True
		if not silencioso:
			self.SetStatusText(_("Buscando teléfonos..."))

		def trabajo(_detener: threading.Event):
			dispositivos = self.controlador.detectar()
			return [(d, self.controlador.compatibilidad_corta(d)) for d in dispositivos]

		def al_terminar(resultado) -> None:
			self._detectando = False
			self._actualizar_lista(resultado, silencioso)

		def al_fallar() -> None:
			self._detectando = False

		self.ejecutar_en_segundo_plano(_("detectar teléfonos"), trabajo, al_terminar, al_fallar)

	def _actualizar_lista(self, resultado: list[tuple[Dispositivo, str]], silencioso: bool) -> None:
		if getattr(self, "_ultimo_error_deteccion", None):
			self._ultimo_error_deteccion = None
			voz.hablar(_("adb vuelve a funcionar."), interrumpir=False)
		anteriores = {d.serial: d.modo for d in self.dispositivos}
		elegido = self.dispositivo_elegido()
		serial_elegido = elegido.serial if elegido else None
		self.dispositivos = [d for d, _c in resultado]
		filas = []
		for dispositivo, compatibilidad in resultado:
			bateria = f"{dispositivo.bateria} %" if dispositivo.bateria is not None else "—"
			filas.append([dispositivo.nombre_visible, dispositivo.modo.descripcion, dispositivo.serial, compatibilidad, bateria])
		self.lista.reemplazar_filas(filas, conservar_foco=True)
		if serial_elegido:
			for indice, dispositivo in enumerate(self.dispositivos):
				if dispositivo.serial == serial_elegido and self.lista.GetFirstSelected() != indice:
					self.lista.Select(indice)
					self.lista.Focus(indice)
		elif self.dispositivos and self.lista.GetFirstSelected() < 0:
			self.lista.Select(0)
			self.lista.Focus(0)
		cambios = []
		actuales = {d.serial: d for d in self.dispositivos}
		for serial, dispositivo in actuales.items():
			if serial not in anteriores:
				cambios.append(_("Conectado: {n}, {m}.").format(n=dispositivo.nombre_visible, m=dispositivo.modo.descripcion))
			elif anteriores[serial] != dispositivo.modo:
				cambios.append(_("{n} ahora está en: {m}.").format(n=dispositivo.nombre_visible, m=dispositivo.modo.descripcion))
		for serial in anteriores:
			if serial not in actuales:
				cambios.append(_("Se ha desconectado un teléfono (serial {s}).").format(s=serial))
		resumen = _("Teléfonos detectados: {n}").format(n=len(self.dispositivos)) if self.dispositivos else _("No hay ningún teléfono detectado. Conéctelo por USB con un cable de datos.")
		if self.controlador.simulando:
			resumen += " " + _("(modo simulación)")
		self.SetStatusText(resumen)
		if cambios and (silencioso or anteriores):
			voz.hablar(" ".join(cambios), interrumpir=False)
		elif not silencioso:
			voz.hablar(resumen, interrumpir=False)
		self._mostrar_ficha()

	def dispositivo_elegido(self) -> Dispositivo | None:
		indice = self.lista.GetFirstSelected()
		if 0 <= indice < len(self.dispositivos):
			return self.dispositivos[indice]
		return None

	def _mostrar_ficha(self) -> None:
		dispositivo = self.dispositivo_elegido()
		if dispositivo is None:
			texto = _("No hay ningún teléfono seleccionado.") if not self.dispositivos else ""
			if self.ficha.GetValue() != texto:
				self.ficha.SetValue(texto)
			return

		def trabajo(_detener):
			return self.controlador.describir(dispositivo)

		def al_terminar(texto: str) -> None:
			if self.ficha.GetValue() != texto:
				posicion = self.ficha.GetInsertionPoint()
				self.ficha.SetValue(texto)
				self.ficha.SetInsertionPoint(min(posicion, len(texto)))

		self.ejecutar_en_segundo_plano(_("ficha"), trabajo, al_terminar)

	def _requiere_dispositivo(self) -> Dispositivo | None:
		dispositivo = self.dispositivo_elegido()
		if dispositivo is None:
			mostrar_mensaje(self, _("Primero conecte y seleccione un teléfono en la lista (F5 para buscar)."), NOMBRE_APLICACION)
		return dispositivo

	# ── Tareas en segundo plano ──────────────────────────────────────────────

	def ejecutar_en_segundo_plano(
		self,
		descripcion: str,
		trabajo: Callable[[threading.Event], Any],
		al_terminar: Callable[[Any], None],
		al_fallar: Callable[[], None] | None = None,
	) -> threading.Thread:
		"""Ejecuta ``trabajo`` en un hilo y entrega el resultado en el hilo principal."""

		def envoltorio() -> None:
			try:
				resultado = trabajo(self._detener)
			except Exception as error:  # noqa: BLE001 - se registra y se avisa en la interfaz
				log.exception("Falló la tarea «%s»", descripcion)
				wx.CallAfter(self._en_hilo_principal, self._avisar_fallo_tarea, descripcion, error, al_fallar)
				return
			wx.CallAfter(self._en_hilo_principal, al_terminar, resultado)

		self._hilos = [h for h in self._hilos if h.is_alive()]
		hilo = threading.Thread(target=envoltorio, name=f"tarea-{descripcion}", daemon=True)
		self._hilos.append(hilo)
		hilo.start()
		return hilo

	def _en_hilo_principal(self, funcion: Callable[..., None], *argumentos: Any) -> None:
		if self and not self._saliendo:
			funcion(*argumentos)

	def _avisar_fallo_tarea(self, descripcion: str, error: Exception, al_fallar: Callable[[], None] | None) -> None:
		if al_fallar:
			al_fallar()
		mensaje = getattr(error, "mensaje_usuario", None) or str(error)
		self.SetStatusText(_("Error en «{tarea}»: {m}").format(tarea=descripcion, m=mensaje))
		if descripcion == _("detectar teléfonos"):
			# Se dice una vez por cada error distinto (la detección se repite cada pocos segundos).
			if mensaje != getattr(self, "_ultimo_error_deteccion", None):
				self._ultimo_error_deteccion = mensaje
				self.ficha.SetValue(_("No se pueden detectar teléfonos:\n\n{m}").format(m=mensaje))
				voz.hablar(_("No se pueden detectar teléfonos. {m}").format(m=mensaje), interrumpir=False)
			return
		if descripcion != _("ficha"):
			mostrar_error(self, _("No se pudo completar «{tarea}»:\n\n{m}\n\nLos detalles están en el registro (Ctrl+L).").format(tarea=descripcion, m=mensaje), _("Error"))

	# ── Geometría y cierre ───────────────────────────────────────────────────

	def _restaurar_geometria(self) -> None:
		ancho = int(self._config.obtener("ventana.ancho", 900))
		alto = int(self._config.obtener("ventana.alto", 650))
		if ancho < TAMANO_MINIMO[0] or alto < TAMANO_MINIMO[1]:
			ancho, alto = 900, 650
		self.SetSize(wx.Size(ancho, alto))
		x = int(self._config.obtener("ventana.x", -1))
		y = int(self._config.obtener("ventana.y", -1))
		if x >= -50 and y >= -50 and wx.Display.GetFromPoint(wx.Point(x + 60, y + 15)) != wx.NOT_FOUND:
			self.SetPosition(wx.Point(x, y))
		else:
			self.Centre()
		if self._config.obtener("ventana.maximizada", False):
			self.Maximize(True)

	def _al_cambiar_geometria(self, evento: wx.Event) -> None:
		if self.IsShown() and not self.IsMaximized() and not self.IsIconized():
			self._rect_normal = self.GetRect()
		evento.Skip()

	def _guardar_geometria(self) -> None:
		rect = self._rect_normal or self.GetRect()
		for clave, valor in (("x", rect.x), ("y", rect.y), ("ancho", rect.width), ("alto", rect.height)):
			self._config.establecer(f"ventana.{clave}", valor)
		self._config.establecer("ventana.maximizada", bool(self.IsMaximized()))

	def _al_cerrar(self, evento: wx.CloseEvent) -> None:
		if self._instalando and evento.CanVeto():
			mostrar_mensaje(self, _("Hay una instalación en curso. Ciérrela desde su propia ventana: no se interrumpe una escritura en el teléfono."), NOMBRE_APLICACION)
			evento.Veto()
			return
		self._saliendo = True
		self._temporizador_buzon.Stop()
		self._temporizador_deteccion.Stop()
		self._detener.set()
		for hilo in self._hilos:
			hilo.join(timeout=2)
		self._guardar_geometria()
		self._config.guardar()
		if self._bandeja is not None:
			self._bandeja.quitar()
		# adb se cierra SIEMPRE con la aplicación: si no, bloquea sus propios
		# archivos y la actualización no puede sustituirlos.
		self.controlador.cerrar()
		log.info("Ventana principal cerrada.")
		self.Destroy()

	def salir(self) -> None:
		self._forzar_salida = True
		self.Close()

	def restaurar(self) -> None:
		if not self:
			return
		self.Show()
		if self.IsIconized():
			self.Iconize(False)
		self.Raise()
		if not traer_al_frente(self.GetHandle()):
			self.RequestUserAttention()

	def _al_revisar_buzon(self, _evento: wx.TimerEvent) -> None:
		try:
			for orden in self._instancia.recoger_ordenes() if self._instancia else []:
				if orden.orden in (ORDEN_MOSTRAR, ORDEN_ABRIR):
					self.restaurar()
		except Exception:  # noqa: BLE001 - el temporizador late toda la sesión; no debe romperla
			log.exception("Error al atender las órdenes de otra instancia")

	def abrir_archivos(self, rutas: list[Path]) -> None:
		"""Compatibilidad con ``main.py``: los argumentos se ignoran (no hay documentos)."""
		if rutas:
			log.info("Argumentos ignorados: %s", rutas)

	def _al_menu_contextual(self, evento: wx.ContextMenuEvent) -> None:
		menu = wx.Menu()
		for nombre, etiqueta in (
			("asistente", _("&Instalar una ROM...")),
			("panel_recovery", _("Panel del r&ecovery...")),
			("catalogo_telefono", _("&ROMs disponibles...")),
			("reiniciar_telefono", _("Rei&niciar en otro modo...")),
			("copiar_ficha", _("&Copiar la ficha")),
			("detectar", _("&Detectar otra vez")),
		):
			item = menu.Append(wx.ID_ANY, etiqueta)
			menu.Bind(wx.EVT_MENU, getattr(self, f"_al_{nombre}"), item)
		posicion = evento.GetPosition()
		if posicion == wx.DefaultPosition:
			enfocado = max(self.lista.GetFocusedItem(), 0)
			rect = self.lista.GetItemRect(enfocado) if self.lista.GetItemCount() else wx.Rect(0, 0, 0, 0)
			posicion = wx.Point(rect.x + 20, rect.y + rect.height)
		else:
			posicion = self.lista.ScreenToClient(posicion)
		try:
			self.lista.PopupMenu(menu, posicion)
		finally:
			menu.Destroy()

	# ── Manejadores: Archivo ─────────────────────────────────────────────────

	def _abrir_carpeta(self, carpeta: Path) -> None:
		if hasattr(os, "startfile"):
			try:
				os.startfile(carpeta)  # noqa: S606 - carpeta propia de la aplicación
			except OSError:
				log.exception("No se pudo abrir la carpeta %s", carpeta)

	def _al_carpeta_datos(self, _evento) -> None:
		self._abrir_carpeta(paths.ruta_datos())

	def _al_carpeta_descargas(self, _evento) -> None:
		self._abrir_carpeta(paths.ruta_descargas())

	def _al_carpeta_copias(self, _evento) -> None:
		self._abrir_carpeta(paths.ruta_copias())

	def _al_carpeta_registros(self, _evento) -> None:
		self._abrir_carpeta(paths.ruta_registros())

	def _al_salir(self, _evento) -> None:
		self.salir()

	def _al_exportar_diagnostico(self, _evento) -> None:
		self.SetStatusText(_("Preparando el diagnóstico..."))

		def al_terminar(texto: str) -> None:
			with wx.FileDialog(self, _("Guardar el diagnóstico"), defaultFile="diagnostico.txt", wildcard=_("Texto (*.txt)|*.txt"), style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dialogo:
				if dialogo.ShowModal() == wx.ID_OK:
					Path(dialogo.GetPath()).write_text(texto, encoding="utf-8")
					self.SetStatusText(_("Diagnóstico guardado."))
					voz.hablar(_("Diagnóstico guardado."))

		self.ejecutar_en_segundo_plano(_("diagnóstico"), lambda _d: self.controlador.diagnostico(), al_terminar)

	# ── Manejadores: Teléfono ────────────────────────────────────────────────

	def _al_detectar(self, _evento) -> None:
		self._detectar(silencioso=False)

	def _al_diagnostico(self, _evento) -> None:
		self.SetStatusText(_("Preparando el diagnóstico (solo lectura)..."))
		voz.hablar(_("Preparando el diagnóstico."))

		def al_terminar(texto: str) -> None:
			self.SetStatusText(_("Diagnóstico listo."))
			mostrar_texto(self, _("Diagnóstico"), _("&Informe (solo lectura, sin datos personales):"), texto, copiable=True)

		self.ejecutar_en_segundo_plano(_("diagnóstico"), lambda _d: self.controlador.diagnostico(), al_terminar)

	def _al_leer_ficha(self, _evento) -> None:
		voz.hablar(self.ficha.GetValue() or _("No hay ficha."), canal=voz.NAVEGACION)

	def _al_copiar_ficha(self, _evento) -> None:
		if copiar_al_portapapeles(self.ficha.GetValue()):
			voz.hablar(_("Ficha copiada al portapapeles."))

	def _al_copias(self, _evento) -> None:
		dispositivo = self._requiere_dispositivo()
		if dispositivo is None:
			return
		from app.ui.dialogos_telefono import DialogoCopias

		with DialogoCopias(self, self.controlador, dispositivo) as dialogo:
			dialogo.ShowModal()

	def _al_reiniciar_telefono(self, _evento) -> None:
		dispositivo = self._requiere_dispositivo()
		if dispositivo is None:
			return
		from app.ui.dialogos_telefono import reiniciar_telefono

		reiniciar_telefono(self, self.controlador, dispositivo)
		wx.CallLater(3000, self._detectar, False)

	# ── Manejadores: Instalación ─────────────────────────────────────────────

	def _al_asistente(self, _evento) -> None:
		dispositivo = self._requiere_dispositivo()
		if dispositivo is None:
			return
		from app.ui.asistente import abrir_asistente

		self._instalando = True
		try:
			abrir_asistente(self, self.controlador, dispositivo)
		finally:
			self._instalando = False
		self._detectar(silencioso=False)

	def _al_reanudar(self, _evento) -> None:
		from app.ui.dialogo_instalacion import mostrar_sesiones

		self._instalando = True
		try:
			mostrar_sesiones(self, self.controlador, self.dispositivos)
		finally:
			self._instalando = False

	def _al_panel_recovery(self, _evento) -> None:
		dispositivo = self._requiere_dispositivo()
		if dispositivo is None:
			return
		from app.ui.panel_recovery import PanelRecovery

		self._instalando = True
		try:
			with PanelRecovery(self, self.controlador, dispositivo) as dialogo:
				dialogo.ShowModal()
		finally:
			self._instalando = False
		self._detectar(silencioso=False)

	def _al_simulacion(self, evento: wx.CommandEvent) -> None:
		activar = evento.IsChecked()
		self.controlador.activar_simulacion(activar)
		mensaje = _("Modo simulación activado: el teléfono de la lista es simulado y nada se envía a un móvil real.") if activar else _("Modo simulación desactivado.")
		self.SetStatusText(mensaje)
		voz.hablar(mensaje)
		self.dispositivos = []
		self._detectar(silencioso=False)

	# ── Manejadores: Catálogo ────────────────────────────────────────────────

	def _al_catalogo_telefono(self, _evento) -> None:
		dispositivo = self._requiere_dispositivo()
		if dispositivo is None or not dispositivo.codename:
			if dispositivo is not None:
				mostrar_mensaje(self, _("No se ha podido leer el nombre en clave de este teléfono. Arranque Android con la depuración USB autorizada."), NOMBRE_APLICACION)
			return
		from app.ui.dialogos_catalogo import DialogoCatalogo

		with DialogoCatalogo(self, self.controlador, dispositivo.codename) as dialogo:
			dialogo.ShowModal()

	def _al_explorar_catalogo(self, _evento) -> None:
		from app.ui.dialogos_catalogo import DialogoExplorar

		with DialogoExplorar(self, self.controlador) as dialogo:
			dialogo.ShowModal()

	def _al_actualizar_ficha(self, _evento) -> None:
		dispositivo = self._requiere_dispositivo()
		if dispositivo is None or not dispositivo.codename:
			return
		from app.catalogo import catalogo

		def al_terminar(_ficha) -> None:
			mensaje = _("Ficha de {c} actualizada desde la wiki de LineageOS.").format(c=dispositivo.codename)
			self.SetStatusText(mensaje)
			voz.hablar(mensaje)
			self._mostrar_ficha()

		self.ejecutar_en_segundo_plano(_("actualizar la ficha"), lambda _d: catalogo.actualizar_ficha(dispositivo.codename), al_terminar)

	# ── Manejadores: Herramientas ────────────────────────────────────────────

	def _al_gestor(self, _evento) -> None:
		dispositivo = self._requiere_dispositivo()
		if dispositivo is None:
			return
		from app.ui.gestor_telefono import abrir_gestor

		abrir_gestor(self, self.controlador, dispositivo)

	def _al_herramientas(self, _evento) -> None:
		from app.ui.dialogos_telefono import actualizar_herramientas

		actualizar_herramientas(self, self.controlador)
		self._detectar(silencioso=False)

	def _al_controlador_usb(self, _evento) -> None:
		from app.ui.dialogos_telefono import controlador_usb

		controlador_usb(self, self.controlador)

	def _al_registro(self, _evento) -> None:
		from app.ui.dialogos_telefono import mostrar_registro

		mostrar_registro(self)

	def _al_opciones(self, _evento) -> None:
		from app.ui.dialogo_opciones import DialogoOpciones

		with DialogoOpciones(self, self._config) as dialogo:
			if dialogo.ShowModal() == wx.ID_OK:
				dialogo.aplicar()
				voz.configurar(activada=bool(self._config.obtener("voz.activada", True)))
				self._programar_deteccion()

	# ── Manejadores: Ayuda ───────────────────────────────────────────────────

	def _al_manual(self, _evento) -> None:
		from app.ui.visor_ayuda import abrir_manual

		abrir_manual(self)

	def _al_teclas(self, _evento) -> None:
		from app.ui.visor_ayuda import abrir_teclas

		abrir_teclas(self)

	def _al_compatibles(self, _evento) -> None:
		from app.ui.visor_ayuda import abrir_compatibles

		abrir_compatibles(self)

	def _al_novedades(self, _evento) -> None:
		from app.ui.visor_ayuda import abrir_novedades

		abrir_novedades(self)

	def _al_ayuda_contextual(self, _evento) -> None:
		describir_control_enfocado(self)

	def _al_actualizaciones(self, _evento) -> None:
		from app.ui.actualizaciones import comprobar_en_segundo_plano

		comprobar_en_segundo_plano(self, silencioso=False)

	def _al_cafe(self, _evento) -> None:
		"""Abre la página de donaciones de PayPal del autor en el navegador."""
		webbrowser.open(URL_DONACION)
		mensaje = _("Gracias. Se ha abierto la página de donaciones en el navegador.")
		self.SetStatusText(mensaje)
		voz.hablar(mensaje)

	def _al_acerca_de(self, _evento) -> None:
		from app.ui.acerca_de import mostrar_acerca_de

		mostrar_acerca_de(self)
