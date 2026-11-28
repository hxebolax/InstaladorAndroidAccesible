"""Gestor del teléfono: aplicaciones y archivos, accesible con lector de pantalla.

Dos pestañas (Control+Tabulador para cambiar):

- Aplicaciones: filtro, búsqueda, lista (paquete, tipo, estado, versión),
  detalles y acciones. Supr desinstala o quita; F5 actualiza.
- Archivos: explorador del almacenamiento compartido. Intro abre una
  carpeta, Retroceso sube, F2 cambia el nombre, Supr borra y F5 actualiza.

Todo se ejecuta en segundo plano con una ventana de progreso; lo que borra
algo pide confirmación con «No» como botón predeterminado.
"""

from __future__ import annotations

import builtins
import logging
import posixpath
import time
from pathlib import Path

import wx

from app.core import paths
from app.dispositivos.modelos import Dispositivo, Modo
from app.services import gestor as g
from app.ui.accesibilidad import voz
from app.ui.accesibilidad.dialogos import confirmar, pedir_texto, preparar_dialogo
from app.ui.accesibilidad.lista import ListaAccesible
from app.ui.dialogo_tarea import ejecutar_con_progreso
from app.ui.dialogo_texto import mostrar_error, mostrar_mensaje

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


def N_(texto: str) -> str:
	return texto


FILTROS = [
	("todas", N_("Todas")),
	("usuario", N_("Instaladas por usted")),
	("sistema", N_("Del sistema")),
	("desactivadas", N_("Desactivadas")),
	("quitadas", N_("Quitadas (se pueden restaurar)")),
]
CARPETA_INICIAL = "/sdcard"


def _tarea(padre: wx.Window, titulo: str, funcion, cerrar: bool = True):
	"""Ejecuta ``funcion(avisar)`` en segundo plano; devuelve su resultado o ``None`` si falló (ya avisado)."""
	correcto, resultado, error = ejecutar_con_progreso(padre, titulo, lambda avisar, _c: funcion(avisar), cerrar_al_terminar=cerrar)
	if not correcto:
		if error is not None:
			mostrar_error(padre, str(error), titulo)
		return None
	return resultado


def menu_contextual(ventana: wx.Window, acciones) -> None:
	"""Menú con todas las acciones de la pestaña (tecla Aplicaciones o Mayúsculas+F10)."""
	menu = wx.Menu()
	for etiqueta, manejador, ayuda in acciones:
		elemento = menu.Append(wx.ID_ANY, etiqueta, ayuda)
		ventana.Bind(wx.EVT_MENU, manejador, elemento)
	ventana.PopupMenu(menu)
	menu.Destroy()


class PaginaApps(wx.Panel):
	"""Pestaña de aplicaciones."""

	def __init__(self, padre: wx.Window, gestor: g.GestorTelefono) -> None:
		super().__init__(padre)
		self.gestor = gestor
		self.apps: list[g.Aplicacion] = []
		self.visibles: list[g.Aplicacion] = []
		etiqueta_filtro = wx.StaticText(self, label=_("&Mostrar:"))
		self.filtro = wx.Choice(self, choices=[_(t) for _c, t in FILTROS], name=_("Mostrar"))
		self.filtro.SetSelection(0)
		etiqueta_buscar = wx.StaticText(self, label=_("&Buscar:"))
		self.buscar = wx.TextCtrl(self, name=_("Buscar"))
		self.buscar.SetHelpText(_("Escriba parte del nombre del paquete para filtrar la lista."))
		etiqueta_lista = wx.StaticText(self, label=_("&Aplicaciones:"))
		self.lista = ListaAccesible(self, _("Aplicaciones"), [(_("Paquete"), 320), (_("Tipo"), 90), (_("Estado"), 170), (_("Versión"), 90)])
		etiqueta_detalles = wx.StaticText(self, label=_("&Detalles:"))
		self.detalles = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, name=_("Detalles"), size=self.FromDIP(wx.Size(-1, 110)))
		acciones = [
			(_("&Instalar desde el PC..."), self._al_instalar, _("Instala un .apk, .apks, .xapk o .apkm del PC. Los paquetes divididos se instalan con las partes de este teléfono.")),
			(_("D&esinstalar o quitar... (Supr)"), self._al_desinstalar, _("Una app suya se desinstala. Una del sistema se quita solo para su usuario y se puede restaurar.")),
			(_("Desac&tivar o activar"), self._al_desactivar, _("Desactiva la app sin borrarla, o la vuelve a activar.")),
			(_("&Restaurar"), self._al_restaurar, _("Vuelve a poner una app del sistema que se quitó.")),
			(_("&Forzar detención"), self._al_detener, _("Cierra la app por completo.")),
			(_("Borrar dat&os..."), self._al_borrar_datos, _("Borra todos los datos de la app, como recién instalada.")),
			(_("Borrar la cac&hé"), self._al_borrar_cache, _("Borra solo los archivos temporales (Android 13 o posterior).")),
			(_("E&xtraer el APK al PC..."), self._al_extraer, _("Copia al PC el APK de la app (y sus partes, si está dividida).")),
			(_("Abrir la a&pp en el teléfono"), self._al_abrir, _("Abre la app en el teléfono.")),
			(_("Act&ualizar (F5)"), lambda _e: self.cargar(), _("Vuelve a leer la lista de aplicaciones.")),
		]
		self.acciones = acciones
		botones = wx.WrapSizer(wx.HORIZONTAL)
		for etiqueta, manejador, ayuda in acciones:
			boton = wx.Button(self, label=etiqueta)
			boton.SetHelpText(ayuda)
			boton.Bind(wx.EVT_BUTTON, manejador)
			botones.Add(boton, 0, wx.ALL, 3)
		self.lista.Bind(wx.EVT_CONTEXT_MENU, lambda _e: menu_contextual(self, self.acciones))
		fila = wx.BoxSizer(wx.HORIZONTAL)
		for control in (etiqueta_filtro, self.filtro, etiqueta_buscar):
			fila.Add(control, 0, wx.ALIGN_CENTER_VERTICAL | wx.ALL, 4)
		fila.Add(self.buscar, 1, wx.EXPAND | wx.ALL, 4)
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(fila, 0, wx.EXPAND)
		sizer.Add(etiqueta_lista, 0, wx.ALL, 4)
		sizer.Add(self.lista, 1, wx.EXPAND | wx.ALL, 4)
		sizer.Add(etiqueta_detalles, 0, wx.ALL, 4)
		sizer.Add(self.detalles, 0, wx.EXPAND | wx.ALL, 4)
		sizer.Add(botones, 0, wx.EXPAND)
		self.SetSizer(sizer)
		self.filtro.Bind(wx.EVT_CHOICE, lambda _e: self.rellenar())
		self.buscar.Bind(wx.EVT_TEXT, lambda _e: self.rellenar())
		self.lista.Bind(wx.EVT_LIST_ITEM_FOCUSED, lambda _e: self._mostrar_detalles())
		self.lista.Bind(wx.EVT_KEY_DOWN, self._al_tecla)

	def _al_tecla(self, evento: wx.KeyEvent) -> None:
		if evento.GetKeyCode() == wx.WXK_DELETE:
			self._al_desinstalar(None)
		elif evento.GetKeyCode() == wx.WXK_F5:
			self.cargar()
		else:
			evento.Skip()

	def cargar(self) -> None:
		apps = _tarea(self, _("Leyendo las aplicaciones"), lambda avisar: self.gestor.listar_apps())
		if apps is not None:
			self.apps = apps
			self.rellenar()
			voz.hablar(_("{n} aplicaciones.").format(n=len(self.visibles)))

	def rellenar(self) -> None:
		filtro = FILTROS[max(0, self.filtro.GetSelection())][0]
		texto = self.buscar.GetValue().strip().lower()
		condiciones = {
			"todas": lambda a: not a.quitada,
			"usuario": lambda a: not a.sistema,
			"sistema": lambda a: a.sistema and not a.quitada,
			"desactivadas": lambda a: a.desactivada,
			"quitadas": lambda a: a.quitada,
		}
		self.visibles = [a for a in self.apps if condiciones[filtro](a) and texto in a.paquete.lower()]
		self.lista.reemplazar_filas([[a.paquete, a.tipo, a.estado + (_(", protegida") if a.protegida else ""), a.version] for a in self.visibles])
		self._mostrar_detalles()

	def actual(self) -> g.Aplicacion | None:
		fila = self.lista.fila_actual()
		return self.visibles[fila] if 0 <= fila < len(self.visibles) else None

	def _mostrar_detalles(self) -> None:
		app = self.actual()
		self.detalles.SetValue(app.descripcion() if app else "")

	def _requiere(self) -> g.Aplicacion | None:
		app = self.actual()
		if app is None:
			mostrar_mensaje(self, _("Elija primero una aplicación de la lista."), _("Aplicaciones"))
		return app

	def _hacer(self, titulo: str, funcion, recargar: bool = True) -> None:
		resultado = _tarea(self, titulo, funcion)
		if resultado is not None:
			voz.hablar(str(resultado))
			if recargar:
				fila = self.lista.fila_actual()
				self.cargar()
				if 0 <= fila < self.lista.numero_filas():
					self.lista.enfocar_fila(fila, anunciar=False)
		self.lista.SetFocus()

	def _al_instalar(self, _evento) -> None:
		with wx.FileDialog(self, _("Elija las aplicaciones a instalar"), wildcard=_("Aplicaciones Android (*.apk;*.apks;*.xapk;*.apkm)|*.apk;*.apks;*.xapk;*.apkm"), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE) as dialogo:
			if dialogo.ShowModal() != wx.ID_OK:
				return
			archivos = [Path(p) for p in dialogo.GetPaths()]

		def instalar(avisar):
			informes = []
			for archivo in archivos:
				try:
					informes.append(self.gestor.instalar(archivo, lambda t: avisar(t, None)))
				except (g.ErrorGestor, ValueError, OSError) as error:
					informes.append(_("{a}: no se pudo instalar: {e}").format(a=archivo.name, e=error))
				avisar(informes[-1], None)
			return " ".join(informes)

		self._hacer(_("Instalando aplicaciones"), instalar)

	def _al_desinstalar(self, _evento) -> None:
		app = self._requiere()
		if app is None:
			return
		if app.protegida:
			mostrar_mensaje(self, _("{p} está protegida: el teléfono dejaría de funcionar bien o de ser accesible sin ella.").format(p=app.paquete), _("Aplicación protegida"))
			return
		if app.sistema:
			pregunta = _("¿Quitar {p} para su usuario? Es una app del sistema: el APK sigue en el teléfono y podrá restaurarla con el botón Restaurar.").format(p=app.paquete)
		else:
			pregunta = _("¿Desinstalar {p}? Se borran también sus datos.").format(p=app.paquete)
		if confirmar(self, pregunta, _("Desinstalar"), peligroso=True) == wx.ID_YES:
			self._hacer(_("Desinstalando"), lambda _a: self.gestor.desinstalar(app))

	def _al_desactivar(self, _evento) -> None:
		app = self._requiere()
		if app is None:
			return
		if app.desactivada:
			self._hacer(_("Activando"), lambda _a: self.gestor.activar(app))
		elif app.protegida:
			mostrar_mensaje(self, _("{p} está protegida y no se puede desactivar.").format(p=app.paquete), _("Aplicación protegida"))
		elif confirmar(self, _("¿Desactivar {p}? No se borra; podrá activarla de nuevo.").format(p=app.paquete), _("Desactivar"), peligroso=True) == wx.ID_YES:
			self._hacer(_("Desactivando"), lambda _a: self.gestor.desactivar(app))

	def _al_restaurar(self, _evento) -> None:
		app = self._requiere()
		if app is not None:
			self._hacer(_("Restaurando"), lambda _a: self.gestor.restaurar(app))

	def _al_detener(self, _evento) -> None:
		app = self._requiere()
		if app is not None:
			self._hacer(_("Deteniendo"), lambda _a: self.gestor.forzar_detencion(app), recargar=False)

	def _al_borrar_datos(self, _evento) -> None:
		app = self._requiere()
		if app is not None and confirmar(self, _("¿Borrar TODOS los datos de {p}? No se puede deshacer.").format(p=app.paquete), _("Borrar datos"), peligroso=True) == wx.ID_YES:
			self._hacer(_("Borrando datos"), lambda _a: self.gestor.borrar_datos(app), recargar=False)

	def _al_borrar_cache(self, _evento) -> None:
		app = self._requiere()
		if app is not None:
			self._hacer(_("Borrando la caché"), lambda _a: self.gestor.borrar_cache(app), recargar=False)

	def _al_extraer(self, _evento) -> None:
		app = self._requiere()
		if app is None:
			return
		with wx.DirDialog(self, _("Carpeta del PC donde guardar el APK"), defaultPath=str(paths.ruta_copias())) as dialogo:
			if dialogo.ShowModal() != wx.ID_OK:
				return
			carpeta = Path(dialogo.GetPath())
		resultado = _tarea(self, _("Extrayendo el APK"), lambda _a: self.gestor.extraer_apk(app, carpeta))
		if resultado is not None:
			mostrar_mensaje(self, _("Guardado en {c}: {n} archivo(s).").format(c=carpeta / app.paquete, n=len(resultado)), _("Extraer el APK"))

	def _al_abrir(self, _evento) -> None:
		app = self._requiere()
		if app is not None:
			self._hacer(_("Abriendo"), lambda _a: self.gestor.abrir(app), recargar=False)


class PaginaArchivos(wx.Panel):
	"""Pestaña del explorador de archivos."""

	def __init__(self, padre: wx.Window, gestor: g.GestorTelefono) -> None:
		super().__init__(padre)
		self.gestor = gestor
		self.carpeta = CARPETA_INICIAL
		self.entradas: list[g.Entrada] = []
		etiqueta_ruta = wx.StaticText(self, label=_("Carpeta actua&l:"))
		self.ruta = wx.TextCtrl(self, style=wx.TE_READONLY, name=_("Carpeta actual"))
		etiqueta_lista = wx.StaticText(self, label=_("Archi&vos de la carpeta:"))
		self.lista = ListaAccesible(self, _("Archivos de la carpeta"), [(_("Nombre"), 320), (_("Tipo"), 90), (_("Tamaño"), 100), (_("Fecha"), 150)])
		self.lista.SetHelpText(
			_("Intro abre la carpeta; Retroceso sube a la carpeta superior; F2 cambia el nombre; Supr borra; F5 actualiza. La tecla Aplicaciones (o Mayúsculas+F10) abre el menú con todas las acciones.")
		)
		principales = [
			(_("&Subir archivos del PC..."), self._al_subir, _("Copia archivos del PC a esta carpeta del teléfono.")),
			(_("&Guardar en el PC..."), self._al_bajar, _("Copia el archivo o la carpeta elegida al PC.")),
			(_("&Nueva carpeta..."), self._al_nueva, _("Crea una carpeta aquí.")),
		]
		self.acciones = [
			# Las teclas van entre paréntesis: tras un tabulador, wx intentaría registrarlas como atajos.
			(_("&Abrir (Intro)"), lambda _e: self.abrir_actual(), ""),
			(_("&Carpeta superior (Retroceso)"), lambda _e: self.subir_nivel(), ""),
			*principales,
			(_("Subir una carpe&ta del PC..."), self._al_subir_carpeta, ""),
			(_("Cambiar el no&mbre... (F2)"), self._al_renombrar, ""),
			(_("&Borrar... (Supr)"), self._al_borrar, ""),
			(_("&Espacio libre"), self._al_espacio, ""),
			(_("Act&ualizar (F5)"), lambda _e: self.cargar(self.carpeta), ""),
		]
		self.lista.Bind(wx.EVT_CONTEXT_MENU, lambda _e: menu_contextual(self, self.acciones))
		botones = wx.WrapSizer(wx.HORIZONTAL)
		for etiqueta, manejador, ayuda in principales:
			boton = wx.Button(self, label=etiqueta)
			boton.SetHelpText(ayuda)
			boton.Bind(wx.EVT_BUTTON, manejador)
			botones.Add(boton, 0, wx.ALL, 3)
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(etiqueta_ruta, 0, wx.ALL, 4)
		sizer.Add(self.ruta, 0, wx.EXPAND | wx.ALL, 4)
		sizer.Add(etiqueta_lista, 0, wx.ALL, 4)
		sizer.Add(self.lista, 1, wx.EXPAND | wx.ALL, 4)
		sizer.Add(botones, 0, wx.EXPAND)
		self.SetSizer(sizer)
		self.lista.Bind(wx.EVT_KEY_DOWN, self._al_tecla)
		self.lista.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda _e: self.abrir_actual())

	def _al_tecla(self, evento: wx.KeyEvent) -> None:
		tecla = evento.GetKeyCode()
		if tecla == wx.WXK_BACK:
			self.subir_nivel()
		elif tecla == wx.WXK_DELETE:
			self._al_borrar(None)
		elif tecla == wx.WXK_F2:
			self._al_renombrar(None)
		elif tecla == wx.WXK_F5:
			self.cargar(self.carpeta)
		else:
			evento.Skip()

	def cargar(self, carpeta: str, anunciar: bool = True) -> None:
		entradas = _tarea(self, _("Leyendo la carpeta"), lambda _a: self.gestor.listar(carpeta))
		if entradas is None:
			return
		self.carpeta = carpeta
		self.entradas = entradas
		try:
			libre, total = self.gestor.espacio(carpeta if carpeta.startswith(("/sdcard", "/storage")) else "/sdcard")
			self.ruta.SetValue(_("{c} (libres {l} de {t})").format(c=carpeta, l=g.tamano_legible(libre), t=g.tamano_legible(total)))
		except g.ErrorGestor:
			self.ruta.SetValue(carpeta)
		filas = []
		for e in entradas:
			fecha = time.strftime("%d-%m-%Y %H:%M", time.localtime(e.fecha)) if e.fecha else ""
			filas.append([e.nombre, e.tipo_visible, "" if e.es_carpeta else g.tamano_legible(e.tamano), fecha])
		self.lista.reemplazar_filas(filas, conservar_foco=False)
		if anunciar:
			voz.hablar(_("{c}: {n} elementos.").format(c=posixpath.basename(carpeta) or carpeta, n=len(entradas)))
		if entradas:
			self.lista.enfocar_fila(0, anunciar=False)
		self.lista.SetFocus()

	def actual(self) -> g.Entrada | None:
		fila = self.lista.fila_actual()
		return self.entradas[fila] if 0 <= fila < len(self.entradas) else None

	def abrir_actual(self) -> None:
		entrada = self.actual()
		if entrada is not None and (entrada.es_carpeta or entrada.tipo == "enlace"):
			self.cargar(g.unir(self.carpeta, entrada.nombre))

	def subir_nivel(self) -> None:
		if self.carpeta in ("/", ""):
			return
		self.cargar(posixpath.dirname(self.carpeta.rstrip("/")) or "/")

	def _al_subir(self, _evento) -> None:
		with wx.FileDialog(self, _("Archivos del PC que quiere copiar al teléfono"), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE) as dialogo:
			if dialogo.ShowModal() != wx.ID_OK:
				return
			archivos = [Path(p) for p in dialogo.GetPaths()]
		self._copiar_al_telefono(archivos)

	def _al_subir_carpeta(self, _evento) -> None:
		with wx.DirDialog(self, _("Carpeta del PC que quiere copiar al teléfono")) as dialogo:
			if dialogo.ShowModal() != wx.ID_OK:
				return
			self._copiar_al_telefono([Path(dialogo.GetPath())])

	def _copiar_al_telefono(self, origenes: list[Path]) -> None:
		resultado = _tarea(self, _("Copiando al teléfono"), lambda _a: self.gestor.subir(origenes, self.carpeta))
		if resultado is not None:
			voz.hablar(_("Copiado al teléfono."))
			self.cargar(self.carpeta, anunciar=False)

	def _al_bajar(self, _evento) -> None:
		entrada = self.actual()
		if entrada is None:
			mostrar_mensaje(self, _("Elija primero un archivo o carpeta."), _("Archivos"))
			return
		with wx.DirDialog(self, _("Carpeta del PC donde guardar «{n}»").format(n=entrada.nombre), defaultPath=str(paths.ruta_copias())) as dialogo:
			if dialogo.ShowModal() != wx.ID_OK:
				return
			destino = Path(dialogo.GetPath())
		resultado = _tarea(self, _("Copiando al PC"), lambda _a: self.gestor.bajar(self.carpeta, [entrada.nombre], destino))
		if resultado is not None:
			mostrar_mensaje(self, _("«{n}» guardado en {d}.").format(n=entrada.nombre, d=destino), _("Guardar en el PC"))

	def _al_nueva(self, _evento) -> None:
		nombre = pedir_texto(self, _("&Nombre de la carpeta nueva:"), _("Nueva carpeta"))
		if nombre and nombre.strip():
			if _tarea(self, _("Creando la carpeta"), lambda _a: self.gestor.crear_carpeta(self.carpeta, nombre.strip())) is not None:
				self.cargar(self.carpeta, anunciar=False)

	def _al_renombrar(self, _evento) -> None:
		entrada = self.actual()
		if entrada is None:
			return
		nuevo = pedir_texto(self, _("&Nombre nuevo:"), _("Renombrar"), entrada.nombre)
		if nuevo and nuevo.strip() and nuevo.strip() != entrada.nombre:
			if _tarea(self, _("Renombrando"), lambda _a: self.gestor.renombrar(self.carpeta, entrada.nombre, nuevo.strip())) is not None:
				self.cargar(self.carpeta, anunciar=False)

	def _al_borrar(self, _evento) -> None:
		entrada = self.actual()
		if entrada is None:
			return
		pregunta = (
			_("¿Borrar la carpeta «{n}» con TODO su contenido? No se puede deshacer.") if entrada.es_carpeta else _("¿Borrar el archivo «{n}»? No se puede deshacer.")
		).format(n=entrada.nombre)
		if confirmar(self, pregunta, _("Borrar"), peligroso=True) == wx.ID_YES:
			if _tarea(self, _("Borrando"), lambda _a: self.gestor.borrar(self.carpeta, [entrada.nombre])) is not None:
				voz.hablar(_("Borrado."))
				self.cargar(self.carpeta, anunciar=False)

	def _al_espacio(self, _evento) -> None:
		resultado = _tarea(self, _("Espacio libre"), lambda _a: self.gestor.espacio())
		if resultado is not None:
			libre, total = resultado
			mostrar_mensaje(self, _("Libres {l} de {t}.").format(l=g.tamano_legible(libre), t=g.tamano_legible(total)), _("Espacio libre"))


class DialogoGestor(wx.Dialog):
	"""Ventana del gestor del teléfono."""

	def __init__(self, padre: wx.Window, controlador, dispositivo: Dispositivo) -> None:
		super().__init__(padre, title=_("Gestor del teléfono — {t}").format(t=dispositivo.modelo or dispositivo.serial), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
		self.gestor = g.GestorTelefono(controlador.adb, dispositivo.serial)
		self.libro = wx.Notebook(self, name=_("Secciones del gestor"))
		self.apps = PaginaApps(self.libro, self.gestor)
		self.archivos = PaginaArchivos(self.libro, self.gestor)
		self.libro.AddPage(self.apps, _("Aplicaciones"))
		self.libro.AddPage(self.archivos, _("Archivos"))
		cerrar = wx.Button(self, wx.ID_CANCEL, _("&Cerrar"))
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(self.libro, 1, wx.EXPAND | wx.ALL, 6)
		sizer.Add(cerrar, 0, wx.ALIGN_RIGHT | wx.ALL, 6)
		self.SetSizer(sizer)
		self.SetSize(self.FromDIP(wx.Size(900, 700)))
		self._cargadas = {0: False, 1: False}
		self.libro.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, self._al_cambiar_pagina)
		preparar_dialogo(self, foco_inicial=self.apps.lista)
		wx.CallAfter(self._cargar_pagina, 0)

	def _al_cambiar_pagina(self, evento: wx.BookCtrlEvent) -> None:
		evento.Skip()
		wx.CallAfter(self._cargar_pagina, self.libro.GetSelection())

	def _cargar_pagina(self, indice: int) -> None:
		if self._cargadas.get(indice):
			return
		self._cargadas[indice] = True
		if indice == 0:
			self.apps.cargar()
			self.apps.lista.SetFocus()
		else:
			self.archivos.cargar(CARPETA_INICIAL)


def abrir_gestor(padre: wx.Window, controlador, dispositivo: Dispositivo | None) -> None:
	"""Abre el gestor si el teléfono está en Android con la depuración autorizada."""
	if dispositivo is None:
		return
	if dispositivo.modo != Modo.ANDROID:
		mostrar_mensaje(
			padre,
			_("El gestor necesita el teléfono encendido en Android con la depuración USB autorizada para este PC. Ahora está en: {m}.").format(m=dispositivo.modo.descripcion),
			_("Gestor del teléfono"),
		)
		return
	with DialogoGestor(padre, controlador, dispositivo) as dialogo:
		dialogo.ShowModal()
