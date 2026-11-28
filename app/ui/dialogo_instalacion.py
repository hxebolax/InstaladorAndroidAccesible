"""Ventana de instalación: ejecuta el plan y habla con la persona.

Implementa ``InterfazMotor`` de forma segura entre hilos: el motor corre en
un hilo propio y todo lo que toca controles pasa por ``wx.CallAfter``. Las
preguntas bloquean SOLO el hilo del motor (con un ``threading.Event``),
nunca el de la interfaz.

Teclas:

- Ctrl+R: repetir las instrucciones actuales.
- Alt+Y: «Ya lo he hecho» (cuando la guía lo permite).
- Escape: no cierra durante la instalación (pregunta antes).
"""

from __future__ import annotations

import builtins
import logging
import queue
import threading

import wx

from app.catalogo.catalogo import PerfilDispositivo
from app.dispositivos.modelos import Dispositivo
from app.motor.ejecutor import Ejecutor, Recursos, Sesion, sesiones_guardadas
from app.motor.pasos import Paso
from app.motor.planificador import Plan, Seleccion
from app.recovery.lineage import GuiaFisica
from app.services.controlador import Controlador
from app.ui.accesibilidad import voz
from app.ui.accesibilidad.dialogos import elegir_opcion, preparar_dialogo
from app.ui.accesibilidad.lista import ListaAccesible
from app.ui.accesibilidad.progreso import IndicadorProgreso
from app.ui.dialogo_texto import mostrar_mensaje, mostrar_texto

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


class DialogoInstalacion(wx.Dialog):
	"""Progreso, pasos, instrucciones físicas e historial de una instalación."""

	def __init__(
		self,
		padre: wx.Window,
		controlador: Controlador,
		plan: Plan,
		perfil: PerfilDispositivo,
		dispositivo: Dispositivo,
		seleccion: Seleccion,
		recursos: Recursos,
		sesion: Sesion | None = None,
	) -> None:
		super().__init__(padre, title=_("Instalación en curso"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.MAXIMIZE_BOX)
		self.controlador = controlador
		self._respuestas: queue.Queue[str] = queue.Queue()
		self._guia: GuiaFisica | None = None
		self._en_curso = False
		self._ultimo_porcentaje = -10
		self.ejecutor: Ejecutor = controlador.crear_ejecutor(plan, perfil, dispositivo, seleccion, recursos, self)
		if sesion is not None:
			self.ejecutor.sesion = sesion

		self.estado = IndicadorProgreso(self, _("Progreso del paso"), anunciar=False)
		etiqueta_guia = wx.StaticText(self, label=_("&Instrucciones para usted:"))
		self.guia = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, size=self.FromDIP(wx.Size(-1, 160)), name=_("Instrucciones para usted"))
		self.guia.SetHelpText(_("Aquí aparece lo que tiene que hacer con los botones del teléfono. Ctrl+R lo repite en voz alta."))
		self.hecho = wx.Button(self, label=_("&Ya lo he hecho"))
		self.repetir = wx.Button(self, label=_("&Repetir instrucciones (Ctrl+R)"))
		self.cancelar_guia = wx.Button(self, label=_("Ca&ncelar esta espera"))
		etiqueta_pasos = wx.StaticText(self, label=_("&Pasos del plan:"))
		self.pasos = ListaAccesible(self, _("Pasos del plan"), [(_("N.º"), self.FromDIP(45)), (_("Paso"), self.FromDIP(330)), (_("Estado"), self.FromDIP(150)), (_("Evidencia"), self.FromDIP(420))])
		etiqueta_historial = wx.StaticText(self, label=_("&Historial:"))
		self.historial = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, name=_("Historial"))
		self.detener = wx.Button(self, label=_("&Detener después de este paso"))
		self.informe = wx.Button(self, label=_("Ver el in&forme"))
		self.cerrar = wx.Button(self, wx.ID_CLOSE, _("&Cerrar"))

		botones_guia = wx.BoxSizer(wx.HORIZONTAL)
		for boton in (self.hecho, self.repetir, self.cancelar_guia):
			botones_guia.Add(boton, 0, wx.RIGHT, 6)
		botones = wx.BoxSizer(wx.HORIZONTAL)
		for boton in (self.detener, self.informe, self.cerrar):
			botones.Add(boton, 0, wx.RIGHT, 6)
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(self.estado, 0, wx.EXPAND | wx.ALL, 6)
		sizer.Add(etiqueta_guia, 0, wx.LEFT | wx.RIGHT, 6)
		sizer.Add(self.guia, 0, wx.EXPAND | wx.ALL, 6)
		sizer.Add(botones_guia, 0, wx.ALL, 6)
		sizer.Add(etiqueta_pasos, 0, wx.LEFT | wx.RIGHT, 6)
		sizer.Add(self.pasos, 1, wx.EXPAND | wx.ALL, 6)
		sizer.Add(etiqueta_historial, 0, wx.LEFT | wx.RIGHT, 6)
		sizer.Add(self.historial, 1, wx.EXPAND | wx.ALL, 6)
		sizer.Add(botones, 0, wx.ALL, 6)
		self.SetSizer(sizer)
		self.SetSize(self.FromDIP(wx.Size(980, 760)))
		preparar_dialogo(self, id_escape=wx.ID_CLOSE, foco_inicial=self.guia)

		self.hecho.Bind(wx.EVT_BUTTON, lambda _e: self._responder("hecho"))
		self.repetir.Bind(wx.EVT_BUTTON, lambda _e: self._repetir())
		self.cancelar_guia.Bind(wx.EVT_BUTTON, lambda _e: self._responder("cancelar"))
		self.detener.Bind(wx.EVT_BUTTON, lambda _e: self.ejecutor.detener_despues_de_este_paso())
		self.informe.Bind(wx.EVT_BUTTON, lambda _e: mostrar_texto(self, _("Informe"), _("&Informe de la instalación:"), self.ejecutor.informe_texto(), copiable=True))
		self.cerrar.Bind(wx.EVT_BUTTON, self._al_cerrar_boton)
		self.Bind(wx.EVT_CLOSE, self._al_cerrar)
		aceleradores = wx.AcceleratorTable([(wx.ACCEL_CTRL, ord("R"), self.repetir.GetId())])
		self.SetAcceleratorTable(aceleradores)
		self._ocultar_guia_ui()
		self._rellenar_pasos()
		wx.CallAfter(self._empezar)

	# ── Arranque y fin ──────────────────────────────────────────────────────

	def _empezar(self) -> None:
		self._en_curso = True
		self.cerrar.Enable(False)
		voz.hablar(_("Empieza la instalación. Siga las instrucciones; la aplicación le avisará en cada paso."))

		def trabajo() -> None:
			try:
				estado = self.ejecutor.ejecutar()
			except Exception:  # noqa: BLE001 - el motor ya registra; aquí solo se evita perder la ventana
				log.exception("El motor terminó con un error no controlado")
				estado = "fallida"
			wx.CallAfter(self._terminar, estado)

		threading.Thread(target=trabajo, daemon=True, name="motor-instalacion").start()

	def _terminar(self, estado: str) -> None:
		if not self:
			return
		self._en_curso = False
		self.cerrar.Enable(True)
		self.detener.Enable(False)
		textos = {
			"completada": _("Instalación completada. Revise el informe final."),
			"detenida": _("Instalación detenida. Puede reanudarla desde el menú Instalación, Reanudar."),
			"fallida": _("La instalación se ha detenido por un fallo. Lea el historial y el informe."),
			"resultado_desconocido": _("La instalación se ha detenido porque no se pudo confirmar un resultado. No se repite nada automáticamente: use el diagnóstico antes de decidir."),
			"bloqueada": _("El plan tenía bloqueos y no se ha ejecutado nada."),
		}
		texto = textos.get(estado, estado)
		self.estado.terminar(texto)
		self._agregar_historial(texto)
		voz.hablar(texto)
		if estado == "completada" and self.ejecutor.seleccion.autorizar_pc:
			pregunta = _("¿Quiere desactivar ahora la depuración USB del teléfono? Es más seguro; podrá volver a activarla en las opciones para desarrolladores.")
			if wx.MessageBox(pregunta, _("Depuración USB"), wx.YES_NO | wx.ICON_QUESTION, self) == wx.YES:
				from app.primer_arranque.configurar import ConfiguradorPrimerArranque

				ConfiguradorPrimerArranque(self.controlador.adb, self.ejecutor.serial).desactivar_depuracion()
				voz.hablar(_("Depuración USB desactivada."))
		self.cerrar.SetFocus()

	def _al_cerrar_boton(self, _evento) -> None:
		self.Close()

	def _al_cerrar(self, evento: wx.CloseEvent) -> None:
		if self._en_curso:
			mostrar_mensaje(
				self,
				_("La instalación sigue en curso. Use «Detener después de este paso»: no se puede cortar una escritura en el teléfono."),
				self.GetTitle(),
			)
			if evento.CanVeto():
				evento.Veto()
			return
		if self.IsModal():
			self.EndModal(wx.ID_CLOSE)
		else:
			self.Destroy()

	# ── InterfazMotor (llamado desde el hilo del motor) ─────────────────────

	def anunciar(self, texto: str, importante: bool = False) -> None:
		wx.CallAfter(self._al_anunciar, texto, importante)

	def progreso(self, valor: int | None, texto: str) -> None:
		wx.CallAfter(self._al_progreso, valor, texto)

	def paso_cambiado(self, indice: int, paso: Paso) -> None:
		wx.CallAfter(self._al_paso, indice, paso)

	def mostrar_guia(self, guia: GuiaFisica, puede_confirmar: bool) -> None:
		self._guia = guia
		while not self._respuestas.empty():
			self._respuestas.get_nowait()
		wx.CallAfter(self._mostrar_guia_ui, guia, puede_confirmar)

	def ocultar_guia(self) -> None:
		self._guia = None
		wx.CallAfter(self._ocultar_guia_ui)

	def respuesta_guia(self) -> str | None:
		try:
			return self._respuestas.get_nowait()
		except queue.Empty:
			return None

	def preguntar(self, titulo: str, texto: str, opciones: list[str]) -> int:
		listo = threading.Event()
		resultado = [0]

		def en_interfaz() -> None:
			try:
				with wx.SingleChoiceDialog(self, texto, titulo, opciones) as dialogo:
					resultado[0] = dialogo.GetSelection() if dialogo.ShowModal() == wx.ID_OK else len(opciones) - 1
			finally:
				listo.set()

		wx.CallAfter(en_interfaz)
		listo.wait()
		return resultado[0]

	# ── Interfaz (hilo principal) ───────────────────────────────────────────

	def _agregar_historial(self, texto: str) -> None:
		self.historial.AppendText(texto + "\n")

	def _al_anunciar(self, texto: str, importante: bool) -> None:
		if not self:
			return
		self._agregar_historial(texto)
		voz.hablar(texto, interrumpir=importante)
		if importante:
			self.estado.fase(texto.split("\n", 1)[0])

	def _al_progreso(self, valor: int | None, texto: str) -> None:
		if not self:
			return
		if valor is None:
			self.estado.fase(texto, indeterminado=True)
		else:
			self.estado.porcentaje(valor, texto)

	def _rellenar_pasos(self) -> None:
		filas = []
		pasos = self.ejecutor.sesion.pasos
		for indice, paso in enumerate(pasos, 1):
			filas.append([str(indice), paso.titulo, paso.estado.descripcion, paso.evidencia])
		self.pasos.reemplazar_filas(filas)

	def _al_paso(self, indice: int, paso: Paso) -> None:
		if not self:
			return
		self.pasos.actualizar_fila(indice, [str(indice + 1), paso.titulo, paso.estado.descripcion, paso.evidencia])
		self.SetTitle(_("Instalación — paso {n} de {t}: {titulo}").format(n=indice + 1, t=len(self.ejecutor.sesion.pasos), titulo=paso.titulo))

	def _mostrar_guia_ui(self, guia: GuiaFisica, puede_confirmar: bool) -> None:
		if not self:
			return
		self.guia.SetValue(guia.texto())
		self.hecho.Enable(True)
		self.hecho.Show(True)
		self.repetir.Enable(True)
		self.cancelar_guia.Enable(True)
		self.guia.SetFocus()
		self.guia.SetInsertionPoint(0)
		self.RequestUserAttention()
		self.Layout()

	def _ocultar_guia_ui(self) -> None:
		if not self:
			return
		self.guia.SetValue(_("Ahora no tiene que hacer nada en el teléfono. La aplicación trabaja y le avisará."))
		self.hecho.Enable(False)
		self.repetir.Enable(self._guia is not None)
		self.cancelar_guia.Enable(False)

	def _responder(self, respuesta: str) -> None:
		self._respuestas.put(respuesta)
		if respuesta == "hecho":
			voz.hablar(_("Comprobando en el teléfono..."))

	def _repetir(self) -> None:
		if self._guia is not None:
			self._respuestas.put("repetir")
			voz.hablar(self._guia.texto(), interrumpir=True)
		else:
			voz.hablar(self.guia.GetValue(), interrumpir=True)


def reanudar_sesion(padre: wx.Window, controlador: Controlador, sesion: Sesion) -> None:
	"""Sigue una instalación guardada desde su paso pendiente, con los mismos archivos."""
	from app.catalogo import catalogo
	from app.dispositivos.inventario import Coincidencia, correlacionar
	from app.motor.ejecutor import SeleccionReanudada, preparar_reanudacion

	decision = ""
	paso = sesion.paso_pendiente()
	if paso is not None and paso.estado.value in ("desconocido", "en_curso") and not paso.riesgo.repetible:
		eleccion = elegir_opcion(
			padre,
			_(
				"El paso «{t}» escribe en el teléfono y su resultado quedó desconocido. No se repite solo. "
				"Si ha comprobado que se hizo bien, puede darlo por hecho; si no, repetirlo."
			).format(t=paso.titulo),
			_("Resultado desconocido"),
			[_("&Darlo por hecho"), _("&Repetirlo")],
		)
		if eleccion is None:
			return
		decision = "hecho" if eleccion == 0 else "repetir"
	recursos, problemas = preparar_reanudacion(sesion, decision)
	if problemas:
		mostrar_mensaje(
			padre,
			_("No se puede reanudar: {p}\n\nVuelva a abrir el asistente: descargará lo que falte.").format(p=" ".join(problemas)),
			_("Reanudar"),
		)
		return
	perfil = catalogo.cargar_perfil(sesion.codename)
	resultado = correlacionar(sesion.huella, controlador.detectar())
	if perfil is None or resultado.dispositivo is None or resultado.certeza == Coincidencia.DISTINTO:
		mostrar_mensaje(padre, _("Conecte el mismo teléfono de esta instalación y vuelva a intentarlo."), _("Reanudar"))
		return
	plan = Plan(pasos=sesion.pasos, resumen=sesion.seleccion_resumen, advertencias=[], bloqueos=[], borra_datos=True, nivel=_("reanudado"))
	sesion.guardar()
	with DialogoInstalacion(padre, controlador, plan, perfil, resultado.dispositivo, SeleccionReanudada(sesion.opciones), recursos, sesion=sesion) as dialogo:
		dialogo.ShowModal()


def mostrar_sesiones(padre: wx.Window, controlador: Controlador, dispositivos: list[Dispositivo]) -> None:
	"""Lista las instalaciones guardadas y muestra su informe."""
	sesiones = sesiones_guardadas()
	if not sesiones:
		mostrar_mensaje(padre, _("No hay instalaciones guardadas."), _("Instalaciones"))
		return
	opciones = [_("{id}: {estado}, paso {n} de {t}").format(id=s.id, estado=s.estado, n=s.indice + 1, t=len(s.pasos)) for s in sesiones]
	with wx.SingleChoiceDialog(padre, _("Instalaciones guardadas (la más reciente primero):"), _("Instalaciones"), opciones) as dialogo:
		if dialogo.ShowModal() != wx.ID_OK:
			return
		sesion = sesiones[dialogo.GetSelection()]
	lineas = [_("Instalación {id}").format(id=sesion.id), _("Estado: {e}").format(e=sesion.estado), ""]
	lineas.extend(sesion.seleccion_resumen)
	lineas.append("")
	for indice, paso in enumerate(sesion.pasos, 1):
		lineas.append(_("Paso {n}: {titulo} — {estado}. {evidencia}").format(n=indice, titulo=paso.titulo, estado=paso.estado.descripcion, evidencia=paso.evidencia))
	lineas.extend(["", _("Historial:")])
	lineas.extend(sesion.historial)
	if sesion.reanudable:
		paso = sesion.paso_pendiente()
		titulo_paso = paso.titulo if paso else ""
		eleccion = elegir_opcion(
			padre,
			_("La instalación {id} se quedó en el paso {n}, «{t}». ¿Qué quiere hacer?").format(id=sesion.id, n=sesion.indice + 1, t=titulo_paso),
			_("Instalación guardada"),
			[_("&Reanudar desde ese paso"), _("&Ver el informe")],
		)
		if eleccion == 0:
			reanudar_sesion(padre, controlador, sesion)
			return
		if eleccion is None:
			return
	if sesion.estado in ("detenida", "fallida", "resultado_desconocido"):
		lineas.extend(
			[
				"",
				_(
					"Para reanudar, vuelva a abrir el asistente con el mismo teléfono: la aplicación descargará solo lo que falte, "
					"volverá a identificar el teléfono y empezará desde su estado actual. Los pasos de escritura con resultado "
					"desconocido no se repiten automáticamente."
				),
			]
		)
	mostrar_texto(padre, _("Instalación guardada"), _("&Detalle:"), "\n".join(lineas), copiable=True)
