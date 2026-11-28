"""Asistente de instalación: de la elección de la ROM a la confirmación del plan.

Páginas: teléfono → ROM → ruta y recovery → paquetes (GApps, voces) →
primer arranque accesible → copias → plan y confirmación. Con GrapheneOS
(todo por fastboot, sin recovery ni complementos) esas tres páginas se
saltan y aparece una propia con la opción de volver a bloquear. Al terminar se
descargan y verifican TODOS los archivos (antes de borrar nada) y se abre la
ventana de instalación.

Cada página tiene un título que se anuncia al llegar, el foco en su primer
control útil y una descripción completa de la opción enfocada.
"""

from __future__ import annotations

import builtins
import logging

import wx

from app.catalogo.catalogo import PerfilDispositivo, ResultadoCatalogo
from app.catalogo.modelos import Cualificacion, OpcionRecovery, OpcionRom, PaqueteComplemento
from app.dispositivos.modelos import Dispositivo
from app.motor.planificador import Plan, Seleccion
from app.services.controlador import Controlador
from app.ui.accesibilidad import voz
from app.ui.accesibilidad.casillas import CheckListBoxAccesible
from app.ui.accesibilidad.dialogos import preparar_dialogo
from app.ui.dialogo_tarea import ejecutar_con_progreso
from app.ui.dialogo_texto import mostrar_error, mostrar_mensaje
from app.ui.dialogos_catalogo import COLUMNAS_RECOVERY, COLUMNAS_ROM, PanelOpciones, consultar_con_progreso, filas_recoveries, filas_roms

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


def N_(texto: str) -> str:
	return texto


IDIOMAS_TELEFONO = [
	("es-ES", N_("Español (España)")),
	("es-US", N_("Español (Latinoamérica)")),
	("ca-ES", N_("Catalán")),
	("gl-ES", N_("Gallego")),
	("eu-ES", N_("Euskera")),
	("en-US", N_("Inglés (Estados Unidos)")),
	("en-GB", N_("Inglés (Reino Unido)")),
	("pt-PT", N_("Portugués (Portugal)")),
	("pt-BR", N_("Portugués (Brasil)")),
	("fr-FR", N_("Francés")),
	("it-IT", N_("Italiano")),
	("de-DE", N_("Alemán")),
]
PALABRA_CONFIRMACION = "BORRAR"


def palabra_confirmacion() -> str:
	"""La palabra que hay que escribir para confirmar el borrado, en el idioma de la interfaz."""
	return _("BORRAR")


def confirmacion_valida(texto: str) -> bool:
	"""Acepta la palabra traducida y, siempre, la española."""
	return texto.strip() in (palabra_confirmacion(), PALABRA_CONFIRMACION)


class Pagina(wx.Panel):
	titulo = ""

	def __init__(self, asistente: Asistente) -> None:
		super().__init__(asistente.libro)
		self.asistente = asistente

	def aplica(self) -> bool:
		"""¿Se muestra con la ROM elegida? (GrapheneOS salta las de recovery y paquetes)."""
		return True

	def al_mostrar(self) -> None:
		"""Se llama al llegar a la página."""

	def puede_seguir(self) -> tuple[bool, str]:
		return True, ""

	def foco(self) -> wx.Window | None:
		return None


class PaginaTelefono(Pagina):
	titulo = _("Su teléfono")

	def __init__(self, asistente: Asistente) -> None:
		super().__init__(asistente)
		etiqueta = wx.StaticText(self, label=_("&Teléfono y compatibilidad:"))
		self.texto = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, name=_("Teléfono y compatibilidad"))
		self.etiqueta_codigo = wx.StaticText(self, label=_("Código de desbloqueo del &fabricante (solo si su marca lo exige):"))
		self.codigo = wx.TextCtrl(self, name=_("Código de desbloqueo"))
		self.codigo.SetHelpText(_("Motorola, Sony, Lenovo o Fairphone dan un código en su web para desbloquear. Los demás teléfonos no lo necesitan: déjelo vacío."))
		self.leer_datos = wx.Button(self, label=_("Leer los datos para la &web del fabricante (Motorola)"))
		self.leer_datos.SetHelpText(_("Con el teléfono en modo fastboot, lee «fastboot oem get_unlock_data» (solo lectura) y copia el texto, ya unido en una línea, al portapapeles para pegarlo en la web de desbloqueo de Motorola."))
		self.leer_datos.Bind(wx.EVT_BUTTON, self._al_leer_datos)
		self.etiqueta_datos = wx.StaticText(self, label=_("Datos de desbloqueo (copiados al portapapeles):"))
		self.datos = wx.TextCtrl(self, style=wx.TE_READONLY, name=_("Datos de desbloqueo"))
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(etiqueta, 0, wx.ALL, 4)
		sizer.Add(self.texto, 1, wx.EXPAND | wx.ALL, 4)
		sizer.Add(self.etiqueta_codigo, 0, wx.ALL, 4)
		sizer.Add(self.codigo, 0, wx.EXPAND | wx.ALL, 4)
		sizer.Add(self.leer_datos, 0, wx.ALL, 4)
		sizer.Add(self.etiqueta_datos, 0, wx.ALL, 4)
		sizer.Add(self.datos, 0, wx.EXPAND | wx.ALL, 4)
		self.SetSizer(sizer)

	def _al_leer_datos(self, _evento) -> None:
		controlador = self.asistente.controlador
		dispositivo = self.asistente.dispositivo

		def trabajo(avisar, cancelacion):
			return controlador.datos_desbloqueo(dispositivo, avisar)

		correcto, datos, error = ejecutar_con_progreso(self, _("Datos de desbloqueo"), trabajo, cerrar_al_terminar=True)
		if not correcto or not datos:
			mostrar_error(self, str(error or _("El teléfono no devolvió datos de desbloqueo.")), _("Datos de desbloqueo"))
			return
		self.datos.SetValue(datos)
		self.etiqueta_datos.Show()
		self.datos.Show()
		self.Layout()
		if wx.TheClipboard.Open():
			wx.TheClipboard.SetData(wx.TextDataObject(datos))
			wx.TheClipboard.Close()
		voz.hablar(_("Datos de desbloqueo copiados al portapapeles. Péguelos en la web de Motorola y escriba aquí el código que le envíen."))
		self.datos.SetFocus()

	def al_mostrar(self) -> None:
		self.texto.SetValue(self.asistente.controlador.describir(self.asistente.dispositivo))
		from app.catalogo.catalogo import DESBLOQUEO_CON_CODIGO

		necesita = self.asistente.perfil is not None and self.asistente.perfil.metodo in DESBLOQUEO_CON_CODIGO
		self.etiqueta_codigo.Show(necesita)
		self.codigo.Show(necesita)
		self.leer_datos.Show(self.asistente.perfil is not None and self.asistente.perfil.metodo == "fastboot_motorola")
		self.etiqueta_datos.Show(bool(self.datos.GetValue()))
		self.datos.Show(bool(self.datos.GetValue()))
		self.Layout()

	def puede_seguir(self) -> tuple[bool, str]:
		perfil = self.asistente.perfil
		if perfil is None:
			return False, _("No hay ningún perfil para este teléfono: no se puede instalar. Si el teléfono está en fastboot o sin autorizar, arránquelo en Android con la depuración USB autorizada para identificarlo.")
		coincide, motivo = perfil.coincide_con(self.asistente.dispositivo)
		if coincide is False:
			return False, motivo
		soportado, motivo = perfil.soportado
		if not soportado:
			return False, motivo
		if self.asistente.dispositivo.transporte != "usb":
			return False, _("Solo se instala con el teléfono conectado por cable USB.")
		return True, ""

	def foco(self) -> wx.Window:
		return self.texto


class PaginaRom(Pagina):
	titulo = _("Elegir la ROM")

	def __init__(self, asistente: Asistente) -> None:
		super().__init__(asistente)
		self.contenedor = wx.BoxSizer(wx.VERTICAL)
		self.panel: PanelOpciones | None = None
		self.boton = wx.Button(self, label=_("&Volver a consultar las fuentes"))
		self.boton.Bind(wx.EVT_BUTTON, lambda _e: self._consultar(forzar=True))
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(self.contenedor, 1, wx.EXPAND)
		sizer.Add(self.boton, 0, wx.ALL, 4)
		self.SetSizer(sizer)

	def _consultar(self, forzar: bool = False) -> None:
		if self.asistente.resultado is None or forzar:
			self.asistente.resultado = consultar_con_progreso(self.asistente, self.asistente.controlador, self.asistente.perfil.codename) or ResultadoCatalogo(self.asistente.perfil.codename)
		self._rellenar()

	def _rellenar(self) -> None:
		if self.panel is not None:
			self.contenedor.Clear(True)
		filas, descripciones = filas_roms(self.asistente.resultado)
		self.panel = PanelOpciones(self, _("&ROMs disponibles para este teléfono:"), COLUMNAS_ROM, filas, descripciones)
		self.contenedor.Add(self.panel, 1, wx.EXPAND)
		self.Layout()

	def al_mostrar(self) -> None:
		if self.panel is None:
			self._consultar()

	def elegida(self) -> OpcionRom | None:
		indice = self.panel.elegido() if self.panel else -1
		roms = self.asistente.resultado.roms if self.asistente.resultado else []
		return roms[indice] if 0 <= indice < len(roms) else None

	def puede_seguir(self) -> tuple[bool, str]:
		rom = self.elegida()
		if rom is None:
			return False, _("Elija una ROM de la lista.")
		a = self.asistente
		a.rom = rom
		if rom.receta == "grapheneos_fastboot":
			a.ruta, a.recovery, a.complementos = "grapheneos_fastboot", None, []
			a.paquete_accesible = a.autorizar_pc = a.configurar_accesibilidad = a.activar_adb_recovery = False
		elif a.ruta == "grapheneos_fastboot":
			a.ruta = "lineage_recovery"
			a.paquete_accesible = a.autorizar_pc = a.configurar_accesibilidad = a.activar_adb_recovery = True
		return True, ""

	def foco(self) -> wx.Window | None:
		return self.panel.lista if self.panel else self.boton


class PaginaRecovery(Pagina):
	titulo = _("Ruta de instalación y recovery")

	RUTAS = [
		("lineage_recovery", N_("Oficia&l: con el recovery de la propia ROM (recomendada). Unas 25 pulsaciones de botón, todas guiadas por voz y comprobadas por USB.")),
		("twrp_temporal", N_("A&utomatizada: con TWRP arrancado desde el PC. Casi sin botones, pero su compatibilidad con ROMs modernas no está garantizada.")),
	]

	def __init__(self, asistente: Asistente) -> None:
		super().__init__(asistente)
		self.ruta = wx.RadioBox(self, label=_("&Ruta de instalación"), choices=[_(t) for _r, t in self.RUTAS], majorDimension=1, style=wx.RA_SPECIFY_COLS)
		self.ruta.Bind(wx.EVT_RADIOBOX, lambda _e: self._rellenar())
		self.contenedor = wx.BoxSizer(wx.VERTICAL)
		self.panel: PanelOpciones | None = None
		self._visibles: list[OpcionRecovery] = []
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(self.ruta, 0, wx.EXPAND | wx.ALL, 4)
		sizer.Add(self.contenedor, 1, wx.EXPAND)
		self.SetSizer(sizer)

	def ruta_elegida(self) -> str:
		ruta = self.RUTAS[self.ruta.GetSelection()][0]
		rom = self.asistente.rom
		if ruta == "lineage_recovery" and rom is not None and rom.receta == "eos_recovery":
			return "eos_recovery"
		return ruta

	def aplica(self) -> bool:
		return not self.asistente.es_grapheneos

	def al_mostrar(self) -> None:
		preferida = self.asistente.controlador.config.obtener("instalacion.ruta_preferida", "lineage_recovery")
		permitidas = self.asistente.perfil.revisado.get("rutas_permitidas") or ["lineage_recovery", "twrp_temporal", "eos_recovery"]
		hay_twrp = any(r.tipo in ("twrp", "orangefox") for r in self.asistente.resultado.recoveries)
		for indice, (ruta, _t) in enumerate(self.RUTAS):
			activa = ruta in permitidas or (ruta == "lineage_recovery" and "eos_recovery" in permitidas)
			if ruta == "twrp_temporal" and not hay_twrp:
				activa = False  # no hay TWRP ni OrangeFox oficial para este modelo
			self.ruta.EnableItem(indice, activa)
		if self.panel is None:
			self.ruta.SetSelection(1 if preferida == "twrp_temporal" and hay_twrp else 0)
		elif not self.ruta.IsItemEnabled(self.ruta.GetSelection()):
			self.ruta.SetSelection(0)
		self._rellenar()

	def _rellenar(self) -> None:
		if self.panel is not None:
			self.contenedor.Clear(True)
		resultado = self.asistente.resultado
		rom = self.asistente.rom
		ruta = self.ruta_elegida()
		if ruta in ("lineage_recovery", "eos_recovery"):
			self._visibles = [r for r in resultado.recoveries if r.id == f"recovery-{rom.id}"]
		else:
			self._visibles = [r for r in resultado.recoveries if r.tipo in ("twrp", "orangefox")]
		filas, descripciones = filas_recoveries(ResultadoCatalogo(resultado.codename, recoveries=self._visibles))
		self.panel = PanelOpciones(self, _("Rec&overy:"), COLUMNAS_RECOVERY, filas, descripciones)
		self.contenedor.Add(self.panel, 1, wx.EXPAND)
		self.Layout()

	def puede_seguir(self) -> tuple[bool, str]:
		indice = self.panel.elegido() if self.panel else -1
		if not 0 <= indice < len(self._visibles):
			if self.ruta_elegida() != "twrp_temporal" and not self._visibles:
				return False, _("Esta ROM no publica su recovery. Elija la ruta automatizada con TWRP o otra ROM.")
			return False, _("Elija un recovery de la lista.")
		self.asistente.recovery = self._visibles[indice]
		self.asistente.ruta = self.ruta_elegida()
		return True, ""

	def foco(self) -> wx.Window:
		return self.ruta


class PaginaComplementos(Pagina):
	titulo = _("Servicios de Google, lector de pantalla y voces")

	def __init__(self, asistente: Asistente) -> None:
		super().__init__(asistente)
		explicacion = wx.StaticText(self, label=_("Marque con la barra espaciadora los paquetes que quiere instalar. Para que el primer arranque hable, hace falta un lector (TalkBack) y una voz."))
		etiqueta = wx.StaticText(self, label=_("&Paquetes compatibles con la ROM elegida:"))
		self.lista = CheckListBoxAccesible(self, _("Paquetes compatibles con la ROM elegida"))
		etiqueta_descripcion = wx.StaticText(self, label=_("&Qué contiene el paquete:"))
		self.descripcion = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, name=_("Qué contiene el paquete"))
		etiqueta_aviso = wx.StaticText(self, label=_("&Lector y voz con lo marcado:"))
		self.aviso = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_NO_VSCROLL, size=self.FromDIP(wx.Size(-1, 50)), name=_("Lector y voz con lo marcado"))
		self._visibles: list[PaqueteComplemento] = []
		self.lista.Bind(wx.EVT_LISTBOX, self._al_mover)
		self.lista.Bind(wx.EVT_CHECKLISTBOX, lambda _e: self._comprobar())
		sizer = wx.BoxSizer(wx.VERTICAL)
		for control, proporcion in ((explicacion, 0), (etiqueta, 0), (self.lista, 1), (etiqueta_descripcion, 0), (self.descripcion, 1), (etiqueta_aviso, 0), (self.aviso, 0)):
			sizer.Add(control, proporcion, wx.EXPAND | wx.ALL, 4)
		self.SetSizer(sizer)
		explicacion.Wrap(self.FromDIP(700))

	def al_mostrar(self) -> None:
		rom = self.asistente.rom
		mayor = rom.android.split(".")[0]
		todos = self.asistente.resultado.complementos
		self._visibles = [c for c in todos if c.tipo_instalacion == "apk" or c.android.split(".")[0] == mayor]
		if rom.incluye_gapps:
			# La ROM ya trae GApps: se ocultan los paquetes completos y se dejan los complementos sueltos.
			self._visibles = [c for c in self._visibles if c.familia not in ("mindthegapps", "nikgapps", "litegapps") or (c.artefacto is not None and c.artefacto.tipo == "addon")]
		self.lista.Set([f"{c.nombre} {c.variante}" + (_(" (recomendado)") if c.recomendado else "") for c in self._visibles])
		es_microg = "microG" in rom.proyecto or rom.proyecto == "/e/OS"
		for indice, complemento in enumerate(self._visibles):
			marcar = False
			if complemento.familia == "mindthegapps" and not rom.incluye_gapps and not es_microg:
				marcar = True
			if es_microg and complemento.familia == "nikgapps" and complemento.incluye_lector:
				marcar = True
			if complemento.id == "fdroid-com.reecedunn.espeak":
				marcar = True
			self.lista.Check(indice, marcar)
		if self._visibles:
			self.lista.SetSelection(0)
			self.descripcion.SetValue(self._visibles[0].descripcion())
		else:
			self.descripcion.SetValue(_("No se han encontrado paquetes para Android {a}.").format(a=rom.android))
		self._comprobar()

	def _al_mover(self, _evento) -> None:
		indice = self.lista.GetSelection()
		if 0 <= indice < len(self._visibles):
			self.descripcion.SetValue(self._visibles[indice].descripcion())

	def elegidos(self) -> list[PaqueteComplemento]:
		return [c for i, c in enumerate(self._visibles) if self.lista.IsChecked(i)]

	def _comprobar(self) -> None:
		elegidos = self.elegidos()
		rom = self.asistente.rom
		lector = rom.incluye_lector is True or any(c.incluye_lector for c in elegidos)
		voz_ok = any(c.incluye_voz for c in elegidos)
		gapps = [c for c in elegidos if c.familia in ("mindthegapps", "litegapps") or (c.familia == "nikgapps" and c.artefacto and c.artefacto.tipo == "gapps")]
		mensajes = []
		mensajes.append(_("Lector de pantalla: {v}.").format(v=_("sí") if lector else _("NO, el primer arranque no hablará")))
		mensajes.append(_("Voz: {v}.").format(v=_("sí") if voz_ok else _("no")))
		if len(gapps) > 1:
			mensajes.append(_("Ha marcado más de un paquete de GApps: elija solo uno."))
		self.aviso.SetValue(" ".join(mensajes))

	def puede_seguir(self) -> tuple[bool, str]:
		elegidos = self.elegidos()
		gapps = [c for c in elegidos if c.familia in ("mindthegapps", "litegapps") or (c.familia == "nikgapps" and c.artefacto and c.artefacto.tipo == "gapps")]
		if len(gapps) > 1:
			return False, _("Ha marcado más de un paquete de GApps: elija solo uno.")
		self.asistente.complementos = elegidos
		return True, ""

	def aplica(self) -> bool:
		return not self.asistente.es_grapheneos

	def foco(self) -> wx.Window:
		return self.lista


class PaginaPrimerArranque(Pagina):
	titulo = _("Primer arranque accesible")

	def __init__(self, asistente: Asistente) -> None:
		super().__init__(asistente)
		config = asistente.controlador.config
		self.paquete = wx.CheckBox(self, label=_("Instalar el paquete «&Primer arranque accesible» generado por esta aplicación"))
		self.paquete.SetValue(bool(config.obtener("instalacion.paquete_accesible", True)))
		self.paquete.SetHelpText(_("Pone el idioma elegido como idioma del teléfono desde el primer arranque y, si lo marca abajo, autoriza la depuración USB solo para este PC."))
		etiqueta_idioma = wx.StaticText(self, label=_("&Idioma del teléfono:"))
		self.idioma = wx.Choice(self, choices=[_(n) for _c, n in IDIOMAS_TELEFONO], name=_("Idioma del teléfono"))
		configurado = config.obtener("idioma.telefono", "es-ES")
		self.idioma.SetSelection(next((i for i, (c, _n) in enumerate(IDIOMAS_TELEFONO) if c == configurado), 0))
		self.autorizar = wx.CheckBox(self, label=_("Autori&zar la depuración USB solo para este PC en el primer arranque"))
		self.autorizar.SetValue(bool(config.obtener("instalacion.autorizar_pc", True)))
		self.autorizar.SetHelpText(
			_("Permite que la aplicación active TalkBack y la voz en cuanto arranque Android, sin tocar la pantalla. Solo este PC queda autorizado; al terminar se le ofrece desactivar la depuración.")
		)
		self.configurar = wx.CheckBox(self, label=_("Activar &TalkBack y la voz automáticamente al arrancar"))
		self.configurar.SetValue(True)
		self.adb_recovery = wx.CheckBox(self, label=_("Activar ADB dentro del &recovery para comprobar el formato y entrar sola en modo sideload (ruta oficial)"))
		self.adb_recovery.SetValue(bool(config.obtener("instalacion.activar_adb_recovery", True)))
		self.adb_recovery.SetHelpText(_("Son nueve pulsaciones guiadas al principio que permiten a la aplicación comprobar que el formato terminó bien y ahorrarle pulsaciones después."))
		sizer = wx.BoxSizer(wx.VERTICAL)
		for control in (self.paquete, etiqueta_idioma, self.idioma, self.autorizar, self.configurar, self.adb_recovery):
			sizer.Add(control, 0, wx.EXPAND | wx.ALL, 4)
		self.SetSizer(sizer)
		self.paquete.Bind(wx.EVT_CHECKBOX, lambda _e: self._actualizar())

	def _actualizar(self) -> None:
		activo = self.paquete.GetValue()
		self.autorizar.Enable(activo)
		self.configurar.Enable(activo and self.autorizar.GetValue())

	def aplica(self) -> bool:
		return not self.asistente.es_grapheneos

	def al_mostrar(self) -> None:
		self.adb_recovery.Enable(self.asistente.ruta != "twrp_temporal")
		self._actualizar()

	def puede_seguir(self) -> tuple[bool, str]:
		a = self.asistente
		a.paquete_accesible = self.paquete.GetValue()
		a.idioma = IDIOMAS_TELEFONO[max(0, self.idioma.GetSelection())][0]
		a.autorizar_pc = a.paquete_accesible and self.autorizar.GetValue()
		a.configurar_accesibilidad = a.autorizar_pc and self.configurar.GetValue()
		a.activar_adb_recovery = self.adb_recovery.GetValue() and a.ruta != "twrp_temporal"
		return True, ""

	def foco(self) -> wx.Window:
		return self.paquete


class PaginaGrapheneos(Pagina):
	titulo = _("Instalación de GrapheneOS")

	def __init__(self, asistente: Asistente) -> None:
		super().__init__(asistente)
		etiqueta = wx.StaticText(self, label=_("&Explicación:"))
		self.texto = wx.TextCtrl(
			self,
			style=wx.TE_MULTILINE | wx.TE_READONLY,
			value=_(
				"GrapheneOS se instala entero desde el PC con fastboot, siguiendo la secuencia del zip oficial firmado para este modelo. "
				"No usa recovery ni paquetes de Google, y su firma se comprueba con la clave oficial antes de tocar el teléfono.\n\n"
				"Lo que tendrá que hacer con los botones:\n"
				"- Si el bootloader está bloqueado: confirmar el desbloqueo (borra todo).\n"
				"- Si marca la casilla de abajo: confirmar el nuevo bloqueo al final (la aplicación le guía por voz).\n\n"
				"Accesibilidad: GrapheneOS trae TalkBack. En su asistente se activa manteniendo pulsadas las dos teclas de volumen unos segundos, "
				"pero la voz es solo en inglés. Para tener voz en español, al terminar active la depuración USB y use Herramientas, Gestor del teléfono, "
				"para instalar eSpeak NG o RHVoice."
			),
			name=_("Explicación"),
		)
		self.rebloquear = wx.CheckBox(self, label=_("Volver a &bloquear el bootloader al terminar (recomendado por GrapheneOS)"))
		self.rebloquear.SetValue(bool(asistente.controlador.config.obtener("instalacion.rebloquear_grapheneos", True)))
		self.rebloquear.SetHelpText(
			_("Con el bootloader bloqueado, el arranque verificado protege el sistema. Bloquear vuelve a borrar los datos, pero como el teléfono está recién instalado no se pierde nada.")
		)
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(etiqueta, 0, wx.ALL, 4)
		sizer.Add(self.texto, 1, wx.EXPAND | wx.ALL, 4)
		sizer.Add(self.rebloquear, 0, wx.ALL, 4)
		self.SetSizer(sizer)

	def aplica(self) -> bool:
		return self.asistente.es_grapheneos

	def puede_seguir(self) -> tuple[bool, str]:
		self.asistente.rebloquear = self.rebloquear.GetValue()
		return True, ""

	def foco(self) -> wx.Window:
		return self.texto


class PaginaCopias(Pagina):
	titulo = _("Copias de seguridad")

	def __init__(self, asistente: Asistente) -> None:
		super().__init__(asistente)
		etiqueta = wx.StaticText(self, label=_("&Lea esto antes de borrar:"))
		texto = wx.TextCtrl(
			self,
			style=wx.TE_MULTILINE | wx.TE_READONLY,
			value=_(
				"La instalación BORRA TODO el teléfono: aplicaciones, fotos, mensajes, cuentas y ajustes.\n\n"
				"Antes de seguir:\n"
				"- Copie al PC sus fotos y documentos (botón de abajo).\n"
				"- Exporte desde cada aplicación lo que no se guarda en archivos: chats de WhatsApp, autenticadores de dos pasos, contactos y SMS.\n"
				"- Quite las cuentas de Google del teléfono para evitar la protección de restablecimiento (FRP).\n"
				"- Asegúrese de conocer las contraseñas de sus cuentas: las necesitará en el asistente de Android."
			),
			name=_("Antes de borrar"),
		)
		self.boton = wx.Button(self, label=_("Copiar &fotos y documentos al PC..."))
		self.boton.Bind(wx.EVT_BUTTON, self._al_copiar)
		self.confirmado = wx.CheckBox(self, label=_("&He guardado todo lo que necesito, o acepto perder todos los datos del teléfono"))
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(etiqueta, 0, wx.ALL, 4)
		sizer.Add(texto, 1, wx.EXPAND | wx.ALL, 4)
		sizer.Add(self.boton, 0, wx.ALL, 4)
		sizer.Add(self.confirmado, 0, wx.ALL, 4)
		self.SetSizer(sizer)
		self._texto = texto

	def _al_copiar(self, _evento) -> None:
		from app.ui.dialogos_telefono import DialogoCopias

		with DialogoCopias(self, self.asistente.controlador, self.asistente.dispositivo) as dialogo:
			dialogo.ShowModal()

	def puede_seguir(self) -> tuple[bool, str]:
		if not self.confirmado.GetValue():
			return False, _("Marque la casilla de confirmación de las copias para continuar.")
		return True, ""

	def foco(self) -> wx.Window:
		return self._texto


class PaginaPlan(Pagina):
	titulo = _("Plan y confirmación")

	def __init__(self, asistente: Asistente) -> None:
		super().__init__(asistente)
		etiqueta = wx.StaticText(self, label=_("&Plan completo (léalo entero antes de confirmar):"))
		self.texto = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, name=_("Plan completo"))
		self.no_cualificado = wx.CheckBox(self, label=_("Acepto instalar opciones sin guía oficial revisada o sin hash publicado, bajo mi &responsabilidad"))
		self.no_cualificado.Bind(wx.EVT_CHECKBOX, lambda _e: self.al_mostrar())
		self.etiqueta_confirmacion = wx.StaticText(self, label=_("Para confirmar, escriba la palabra {p} en &mayúsculas:").format(p=palabra_confirmacion()))
		self.confirmacion = wx.TextCtrl(self, name=_("Confirmación"))
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(etiqueta, 0, wx.ALL, 4)
		sizer.Add(self.texto, 1, wx.EXPAND | wx.ALL, 4)
		sizer.Add(self.no_cualificado, 0, wx.ALL, 4)
		sizer.Add(self.etiqueta_confirmacion, 0, wx.ALL, 4)
		sizer.Add(self.confirmacion, 0, wx.EXPAND | wx.ALL, 4)
		self.SetSizer(sizer)
		self.plan: Plan | None = None

	def al_mostrar(self) -> None:
		self.asistente.aceptar_no_cualificado = self.no_cualificado.GetValue()
		seleccion = self.asistente.seleccion()
		self.plan = self.asistente.controlador.plan(self.asistente.perfil, self.asistente.dispositivo, seleccion)
		cabecera = _("Nivel de autonomía: {n}.").format(n=self.plan.nivel)
		self.texto.SetValue(cabecera + "\n\n" + self.plan.texto())
		niveles = [seleccion.rom.cualificacion] + ([seleccion.recovery.cualificacion] if seleccion.recovery is not None else [])
		necesita = any(n.nivel < Cualificacion.DOCUMENTADA.nivel for n in niveles) or any(
			not (a.tiene_hash_publicado or a.firma_tipo) for a in seleccion.rom.artefactos
		)
		self.no_cualificado.Show(necesita or self.no_cualificado.GetValue())
		self.Layout()

	def puede_seguir(self) -> tuple[bool, str]:
		if self.plan is None or not self.plan.ejecutable:
			return False, _("El plan tiene bloqueos: léalos al principio del plan y vuelva atrás para cambiar la elección.")
		if not confirmacion_valida(self.confirmacion.GetValue()):
			return False, _("Escriba {p} en el campo de confirmación.").format(p=palabra_confirmacion())
		return True, ""

	def foco(self) -> wx.Window:
		return self.texto


class Asistente(wx.Dialog):
	"""Diálogo con páginas y botones Anterior, Siguiente y Cancelar."""

	def __init__(self, padre: wx.Window, controlador: Controlador, dispositivo: Dispositivo) -> None:
		super().__init__(padre, title=_("Asistente de instalación"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
		self.controlador = controlador
		self.dispositivo = dispositivo
		self.perfil: PerfilDispositivo | None = controlador.perfil_de(dispositivo)
		self.resultado: ResultadoCatalogo | None = None
		self.rom: OpcionRom | None = None
		self.recovery: OpcionRecovery | None = None
		self.ruta = "lineage_recovery"
		self.complementos: list[PaqueteComplemento] = []
		self.paquete_accesible = True
		self.idioma = "es-ES"
		self.autorizar_pc = True
		self.configurar_accesibilidad = True
		self.activar_adb_recovery = True
		self.aceptar_no_cualificado = False
		self.rebloquear = True

		self.libro = wx.Simplebook(self)
		self.paginas: list[Pagina] = [
			PaginaTelefono(self),
			PaginaRom(self),
			PaginaRecovery(self),
			PaginaComplementos(self),
			PaginaPrimerArranque(self),
			PaginaGrapheneos(self),
			PaginaCopias(self),
			PaginaPlan(self),
		]
		for pagina in self.paginas:
			self.libro.AddPage(pagina, pagina.titulo)
		etiqueta_pagina = wx.StaticText(self, label=_("Pá&gina actual:"))
		self.titulo_pagina = wx.TextCtrl(self, style=wx.TE_READONLY | wx.BORDER_NONE, name=_("Página actual"))
		self.anterior = wx.Button(self, label=_("< &Anterior"))
		self.siguiente = wx.Button(self, label=_("&Siguiente >"))
		cancelar = wx.Button(self, wx.ID_CANCEL, _("&Cancelar"))
		self.anterior.Bind(wx.EVT_BUTTON, lambda _e: self._ir(self._vecina(self.libro.GetSelection(), -1)))
		self.siguiente.Bind(wx.EVT_BUTTON, self._al_siguiente)
		botones = wx.BoxSizer(wx.HORIZONTAL)
		botones.Add(self.anterior, 0, wx.RIGHT, 6)
		botones.Add(self.siguiente, 0, wx.RIGHT, 6)
		botones.Add(cancelar, 0)
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(etiqueta_pagina, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
		sizer.Add(self.titulo_pagina, 0, wx.EXPAND | wx.ALL, 8)
		sizer.Add(self.libro, 1, wx.EXPAND | wx.ALL, 8)
		sizer.Add(botones, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
		self.SetSizer(sizer)
		self.SetSize(self.FromDIP(wx.Size(860, 680)))
		preparar_dialogo(self)
		wx.CallAfter(self._ir, 0)

	@property
	def es_grapheneos(self) -> bool:
		return self.rom is not None and self.rom.receta == "grapheneos_fastboot"

	def _vecina(self, indice: int, sentido: int) -> int:
		"""Siguiente (o anterior) página que aplica a la ROM elegida; -1 si no hay."""
		indice += sentido
		while 0 <= indice < len(self.paginas) and not self.paginas[indice].aplica():
			indice += sentido
		return indice if 0 <= indice < len(self.paginas) else -1

	def _ir(self, indice: int) -> None:
		if not 0 <= indice < len(self.paginas):
			return
		self.libro.SetSelection(indice)
		pagina = self.paginas[indice]
		try:
			pagina.al_mostrar()
		except Exception as error:  # noqa: BLE001 - una consulta fallida no debe cerrar el asistente
			log.exception("Error al preparar la página %s", pagina.titulo)
			mostrar_error(self, str(error), pagina.titulo)
		visibles = [p for p in self.paginas if p.aplica()]
		numero = visibles.index(pagina) + 1 if pagina in visibles else indice + 1
		texto = _("Paso {n} de {t}: {titulo}").format(n=numero, t=len(visibles), titulo=pagina.titulo)
		self.titulo_pagina.SetValue(texto)
		self.SetTitle(_("Asistente de instalación — {t}").format(t=texto))
		self.anterior.Enable(indice > 0)
		self.siguiente.SetLabel(_("&Descargar, comprobar e instalar") if indice == len(self.paginas) - 1 else _("&Siguiente >"))
		voz.hablar(texto)
		foco = pagina.foco()
		if foco:
			foco.SetFocus()

	def _al_siguiente(self, _evento) -> None:
		indice = self.libro.GetSelection()
		pagina = self.paginas[indice]
		correcto, motivo = pagina.puede_seguir()
		if not correcto:
			mostrar_mensaje(self, motivo, pagina.titulo)
			return
		if indice < len(self.paginas) - 1:
			self._ir(self._vecina(indice, 1))
		else:
			self.EndModal(wx.ID_OK)

	def seleccion(self) -> Seleccion:
		return Seleccion(
			rom=self.rom,
			recovery=self.recovery,
			complementos=self.complementos,
			ruta=self.ruta,
			paquete_accesible=self.paquete_accesible,
			idioma=self.idioma,
			autorizar_pc=self.autorizar_pc,
			activar_adb_recovery=self.activar_adb_recovery,
			configurar_accesibilidad=self.configurar_accesibilidad,
			codigo_desbloqueo=self.paginas[0].codigo.GetValue().strip() or None,
			aceptar_no_cualificado=self.aceptar_no_cualificado,
			rebloquear=self.rebloquear,
		)


def abrir_asistente(padre: wx.Window, controlador: Controlador, dispositivo: Dispositivo) -> None:
	"""Asistente → descarga y verificación → ventana de instalación."""
	with Asistente(padre, controlador, dispositivo) as asistente:
		if asistente.ShowModal() != wx.ID_OK:
			return
		perfil = asistente.perfil
		seleccion = asistente.seleccion()
		plan = asistente.paginas[-1].plan
	controlador.config.establecer("idioma.telefono", seleccion.idioma)
	if seleccion.ruta == "grapheneos_fastboot":
		controlador.config.establecer("instalacion.rebloquear_grapheneos", seleccion.rebloquear)
	else:
		controlador.config.establecer("instalacion.ruta_preferida", seleccion.ruta if seleccion.ruta != "eos_recovery" else "lineage_recovery")

	def preparar(avisar, cancelacion):
		avisar(_("Se descarga y comprueba TODO antes de tocar el teléfono."), None)
		return controlador.preparar_recursos(perfil, seleccion, avisar, cancelacion)

	correcto, recursos, error = ejecutar_con_progreso(
		padre,
		_("Preparando los archivos"),
		preparar,
		aviso_final=_("Todo descargado y comprobado. Pulse «Cerrar y continuar con la instalación» para empezar los pasos en el teléfono."),
		etiqueta_cierre=_("&Cerrar y continuar con la instalación"),
	)
	if not correcto or recursos is None:
		if error is not None:
			mostrar_error(padre, _("No se puede instalar: {m}\n\nNo se ha tocado el teléfono.").format(m=getattr(error, "mensaje_usuario", None) or error), _("Preparación"))
		return
	from app.ui.dialogo_instalacion import DialogoInstalacion

	with DialogoInstalacion(padre, controlador, plan, perfil, dispositivo, seleccion, recursos) as dialogo:
		dialogo.ShowModal()
