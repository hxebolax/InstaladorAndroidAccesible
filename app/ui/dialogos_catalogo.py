"""Catálogo: opciones disponibles para un teléfono y explorador de modelos compatibles."""

from __future__ import annotations

import builtins

import wx

from app.catalogo import catalogo
from app.catalogo.catalogo import ResultadoCatalogo
from app.services.controlador import Controlador
from app.ui.accesibilidad.dialogos import crear_botonera, preparar_dialogo
from app.ui.accesibilidad.lista import ListaAccesible
from app.ui.dialogo_tarea import ejecutar_con_progreso


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


def consultar_con_progreso(padre: wx.Window, controlador: Controlador, codename: str) -> ResultadoCatalogo | None:
	"""Consulta los proveedores en un hilo con su diálogo de progreso."""

	def trabajo(avisar, _cancelacion):
		resultado = controlador.consultar_catalogo(codename, lambda texto: avisar(texto, None))
		avisar(_("Encontradas {r} ROMs, {c} recoveries y {p} paquetes.").format(r=len(resultado.roms), c=len(resultado.recoveries), p=len(resultado.complementos)), None)
		for error in resultado.errores:
			avisar(error, None)
		return resultado

	correcto, resultado, _error = ejecutar_con_progreso(padre, _("Consultando las fuentes oficiales"), trabajo)
	if resultado is None:
		resultado = catalogo.cargar_cache(codename)
	return resultado


class PanelOpciones(wx.Panel):
	"""Lista multicolumna + descripción completa de la opción enfocada."""

	def __init__(self, padre: wx.Window, etiqueta: str, columnas, filas: list[list[str]], descripciones: list[str]) -> None:
		super().__init__(padre)
		self._descripciones = descripciones
		texto = wx.StaticText(self, label=etiqueta)
		self.lista = ListaAccesible(self, etiqueta.replace("&", "").rstrip(":"), [(c, self.FromDIP(a)) for c, a in columnas])
		self.lista.reemplazar_filas(filas)
		etiqueta_descripcion = wx.StaticText(self, label=_("Descri&pción:"))
		self.descripcion = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, name=_("Descripción"))
		self.descripcion.SetHelpText(_("Todo lo que se sabe de la opción seleccionada: contenido, archivos, hashes, estado y fuente."))
		self.lista.Bind(wx.EVT_LIST_ITEM_SELECTED, self._al_seleccionar)
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(texto, 0, wx.ALL, 4)
		sizer.Add(self.lista, 1, wx.EXPAND | wx.ALL, 4)
		sizer.Add(etiqueta_descripcion, 0, wx.ALL, 4)
		sizer.Add(self.descripcion, 1, wx.EXPAND | wx.ALL, 4)
		self.SetSizer(sizer)
		if filas:
			self.lista.Select(0)
			self.lista.Focus(0)
			self.descripcion.SetValue(descripciones[0])

	def _al_seleccionar(self, evento: wx.ListEvent) -> None:
		indice = evento.GetIndex()
		if 0 <= indice < len(self._descripciones):
			self.descripcion.SetValue(self._descripciones[indice])

	def elegido(self) -> int:
		return self.lista.GetFirstSelected()


def filas_roms(resultado: ResultadoCatalogo):
	return (
		[[r.proyecto, r.version, r.android, r.fecha or "?", r.cualificacion.value] for r in resultado.roms],
		[r.descripcion() for r in resultado.roms],
	)


def filas_recoveries(resultado: ResultadoCatalogo):
	return (
		[[r.nombre, r.version, _("órdenes ADB") if r.automatizable else _("botones guiados"), r.cualificacion.value] for r in resultado.recoveries],
		[r.descripcion() for r in resultado.recoveries],
	)


def filas_complementos(complementos):
	return (
		[[c.nombre, c.variante, c.android, _("sí") if c.incluye_lector else _("no"), _("sí") if c.incluye_voz else _("no")] for c in complementos],
		[c.descripcion() for c in complementos],
	)


COLUMNAS_ROM = ((_("Proyecto"), 170), (_("Versión"), 140), (_("Android"), 70), (_("Fecha"), 100), (_("Estado"), 130))
COLUMNAS_RECOVERY = ((_("Recovery"), 170), (_("Versión"), 170), (_("Control"), 140), (_("Estado"), 130))
COLUMNAS_COMPLEMENTO = ((_("Paquete"), 170), (_("Variante"), 160), (_("Android"), 70), (_("Lector"), 70), (_("Voz"), 60))


class DialogoCatalogo(wx.Dialog):
	"""Pestañas con las ROMs, recoveries y complementos encontrados para un teléfono."""

	def __init__(self, padre: wx.Window, controlador: Controlador, codename: str, resultado: ResultadoCatalogo | None = None) -> None:
		super().__init__(padre, title=_("Catálogo para {c}").format(c=codename), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
		resultado = resultado or consultar_con_progreso(padre, controlador, codename) or ResultadoCatalogo(codename)
		self.resultado = resultado
		etiqueta_cabecera = wx.StaticText(self, label=_("Es&tado de la consulta:"))
		cabecera = wx.TextCtrl(
			self,
			style=wx.TE_READONLY,
			value=_("Consultado: {fecha}. Proveedores que no respondieron: {n}.").format(fecha=resultado.consultado or "?", n=len(resultado.errores)),
			name=_("Estado de la consulta"),
		)
		libro = wx.Notebook(self)
		filas, descripciones = filas_roms(resultado)
		libro.AddPage(PanelOpciones(libro, _("&ROMs:"), COLUMNAS_ROM, filas, descripciones), _("ROMs"))
		filas, descripciones = filas_recoveries(resultado)
		libro.AddPage(PanelOpciones(libro, _("Re&coveries:"), COLUMNAS_RECOVERY, filas, descripciones), _("Recoveries"))
		filas, descripciones = filas_complementos(resultado.complementos)
		libro.AddPage(PanelOpciones(libro, _("Pa&quetes (GApps y voces):"), COLUMNAS_COMPLEMENTO, filas, descripciones), _("GApps y voces"))
		if resultado.errores:
			panel = wx.Panel(libro)
			etiqueta = wx.StaticText(panel, label=_("&Fuentes que no se pudieron comprobar:"))
			texto = wx.TextCtrl(panel, style=wx.TE_MULTILINE | wx.TE_READONLY, value="\n".join(resultado.errores), name=_("Fuentes no comprobadas"))
			sizer = wx.BoxSizer(wx.VERTICAL)
			sizer.Add(etiqueta, 0, wx.ALL, 4)
			sizer.Add(texto, 1, wx.EXPAND | wx.ALL, 4)
			panel.SetSizer(sizer)
			libro.AddPage(panel, _("Avisos"))
		botones = crear_botonera(self, wx.CLOSE)
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(etiqueta_cabecera, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
		sizer.Add(cabecera, 0, wx.EXPAND | wx.ALL, 8)
		sizer.Add(libro, 1, wx.EXPAND | wx.ALL, 8)
		sizer.Add(botones, 0, wx.EXPAND | wx.ALL, 8)
		self.SetSizer(sizer)
		self.SetSize(self.FromDIP(wx.Size(820, 620)))
		preparar_dialogo(self, id_escape=wx.ID_CLOSE, foco_inicial=libro.GetPage(0).lista)
		self.Bind(wx.EVT_BUTTON, lambda _e: self.EndModal(wx.ID_CLOSE), id=wx.ID_CLOSE)


class DialogoExplorar(wx.Dialog):
	"""Busca cualquier teléfono del catálogo y consulta sus opciones."""

	def __init__(self, padre: wx.Window, controlador: Controlador) -> None:
		super().__init__(padre, title=_("Teléfonos compatibles"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
		self.controlador = controlador
		from app.catalogo import recetas

		# Se calcula una vez: más de 700 teléfonos con sus rutas y su autonomía.
		self._compatibles = {c.codename: c for c in recetas.todos()}
		self._todos = [(c.codename, c.nombre) for c in self._compatibles.values()]
		self._visibles = list(self._todos)
		etiqueta = wx.StaticText(self, label=_("&Buscar (marca, modelo o nombre en clave):"))
		self.buscar = wx.TextCtrl(self, name=_("Buscar"))
		etiqueta_lista = wx.StaticText(self, label=_("&Teléfonos:"))
		self.lista = ListaAccesible(self, _("Teléfonos"), [(_("Teléfono"), self.FromDIP(300)), (_("Nombre en clave"), self.FromDIP(160)), (_("Instalación"), self.FromDIP(420))], virtual=True)
		etiqueta_ficha = wx.StaticText(self, label=_("&Ficha:"))
		self.ficha = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, name=_("Ficha"))
		self.boton = wx.Button(self, label=_("&Consultar ROMs de este teléfono..."))
		botones = crear_botonera(self, wx.CLOSE)
		sizer = wx.BoxSizer(wx.VERTICAL)
		for control, proporcion in ((etiqueta, 0), (self.buscar, 0), (etiqueta_lista, 0), (self.lista, 1), (etiqueta_ficha, 0), (self.ficha, 1), (self.boton, 0), (botones, 0)):
			sizer.Add(control, proporcion, wx.EXPAND | wx.ALL, 4)
		self.SetSizer(sizer)
		self.SetSize(self.FromDIP(wx.Size(780, 640)))
		self._rellenar()
		self.buscar.Bind(wx.EVT_TEXT, lambda _e: self._rellenar())
		self.lista.Bind(wx.EVT_LIST_ITEM_SELECTED, lambda _e: self._mostrar_ficha())
		self.lista.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda _e: self._consultar())
		self.boton.Bind(wx.EVT_BUTTON, lambda _e: self._consultar())
		self.Bind(wx.EVT_BUTTON, lambda _e: self.EndModal(wx.ID_CLOSE), id=wx.ID_CLOSE)
		preparar_dialogo(self, id_escape=wx.ID_CLOSE, foco_inicial=self.buscar)

	def _rellenar(self) -> None:
		filtro = self.buscar.GetValue().strip().lower()
		self._visibles = [(c, n) for c, n in self._todos if not filtro or filtro in c.lower() or filtro in n.lower()]
		filas = []
		for codename, nombre in self._visibles:
			filas.append([nombre, codename, self._compatibles[codename].resumen()])
		self.lista.reemplazar_filas(filas, conservar_foco=False)

	def _elegido(self) -> str | None:
		indice = self.lista.GetFirstSelected()
		return self._visibles[indice][0] if 0 <= indice < len(self._visibles) else None

	def _mostrar_ficha(self) -> None:
		codename = self._elegido()
		perfil = catalogo.cargar_perfil(codename) if codename else None
		compatibilidad = self._compatibles.get(codename) if codename else None
		if perfil is None:
			self.ficha.SetValue(compatibilidad.texto() if compatibilidad else "")
			return
		soportado, motivo = perfil.soportado
		lineas = [compatibilidad.texto(), "",
			perfil.nombre_completo,
			_("Nombre en clave: {c}").format(c=perfil.codename),
			_("Estado del perfil: {e}").format(e=perfil.cualificacion.descripcion),
			_("Método de instalación: {m}").format(m=perfil.metodo or "?"),
			_("Compatible con esta aplicación: {v}. {m}").format(v=_("sí") if soportado else _("no"), m=motivo),
			_("A/B: {v}").format(v=_("sí") if perfil.es_ab else _("no")),
			_("Partición del recovery: {p}").format(p=perfil.particion_recovery),
			_("Particiones previas: {p}").format(p=", ".join(perfil.particiones_previas) or _("ninguna")),
			_("Bootloader: {t}").format(t=perfil.tecla_bootloader or "?"),
			_("Recovery: {t}").format(t=perfil.tecla_recovery or "?"),
			_("Rama de LineageOS: {r}").format(r=perfil.ficha.get("current_branch", "?")),
		]
		if perfil.firmware_android:
			lineas.append(_("Firmware requerido: Android {v} del fabricante").format(v=perfil.firmware_android))
		modelos = perfil.revisado.get("modelos") or perfil.ficha.get("models") or []
		if modelos:
			lineas.append(_("Modelos: {m}").format(m=", ".join(map(str, modelos))))
		self.ficha.SetValue("\n".join(lineas))

	def _consultar(self) -> None:
		codename = self._elegido()
		if codename:
			with DialogoCatalogo(self, self.controlador, codename) as dialogo:
				dialogo.ShowModal()
