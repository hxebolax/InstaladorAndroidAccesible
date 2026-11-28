"""Diálogos del teléfono: copias, reinicio de modo, herramientas, controlador USB y registro."""

from __future__ import annotations

import builtins
import logging
import os
import subprocess
from pathlib import Path

import wx

from app.core import paths
from app.dispositivos.modelos import Dispositivo, Modo
from app.services.controlador import Controlador
from app.ui.accesibilidad import voz
from app.ui.accesibilidad.casillas import CheckListBoxAccesible
from app.ui.accesibilidad.dialogos import crear_botonera, preparar_dialogo
from app.ui.dialogo_tarea import ejecutar_con_progreso
from app.ui.dialogo_texto import mostrar_error, mostrar_mensaje, mostrar_texto

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


def N_(texto: str) -> str:
	return texto


CARPETAS = [
	("DCIM", N_("Fotos y vídeos de la cámara (DCIM)")),
	("Pictures", N_("Imágenes y capturas (Pictures)")),
	("Documents", N_("Documentos (Documents)")),
	("Download", N_("Descargas (Download)")),
	("Music", N_("Música (Music)")),
	("Movies", N_("Vídeos (Movies)")),
	("Recordings", N_("Grabaciones de voz (Recordings)")),
	("Android/media/com.whatsapp/WhatsApp/Media", N_("Archivos de WhatsApp (fotos, audios, documentos)")),
]


class DialogoCopias(wx.Dialog):
	"""Copia carpetas del almacenamiento compartido al PC antes de borrar el teléfono."""

	def __init__(self, padre: wx.Window, controlador: Controlador, dispositivo: Dispositivo) -> None:
		super().__init__(padre, title=_("Copiar fotos y documentos al PC"))
		self.controlador = controlador
		self.dispositivo = dispositivo
		etiqueta_aviso = wx.StaticText(self, label=_("&Lea esto primero:"))
		aviso = wx.TextCtrl(
			self,
			style=wx.TE_MULTILINE | wx.TE_READONLY,
			size=self.FromDIP(wx.Size(520, 110)),
			value=_(
				"Esta copia trae al PC los archivos del almacenamiento del teléfono (fotos, documentos, descargas...). "
				"NO incluye los datos privados de las aplicaciones, los mensajes SMS, los chats de WhatsApp ni las cuentas: "
				"expórtelos antes desde cada aplicación o con su copia en la nube. Necesita Android en marcha y la depuración USB autorizada."
			),
			name=_("Aviso"),
		)
		etiqueta = wx.StaticText(self, label=_("Car&petas que copiar:"))
		self.carpetas = CheckListBoxAccesible(self, _("Carpetas que copiar"), [_(t) for _c, t in CARPETAS])
		for indice in range(len(CARPETAS)):
			self.carpetas.Check(indice, True)
		botones = crear_botonera(self, wx.OK | wx.CANCEL)
		self.FindWindow(wx.ID_OK).SetLabel(_("Copiar a&hora"))
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(etiqueta_aviso, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
		sizer.Add(aviso, 0, wx.EXPAND | wx.ALL, 8)
		sizer.Add(etiqueta, 0, wx.LEFT | wx.RIGHT, 8)
		sizer.Add(self.carpetas, 1, wx.EXPAND | wx.ALL, 8)
		sizer.Add(botones, 0, wx.EXPAND | wx.ALL, 8)
		self.SetSizerAndFit(sizer)
		preparar_dialogo(self, foco_inicial=self.carpetas)
		self.Bind(wx.EVT_BUTTON, self._al_copiar, id=wx.ID_OK)

	def _al_copiar(self, _evento) -> None:
		if self.dispositivo.modo != Modo.ANDROID:
			mostrar_mensaje(self, _("El teléfono tiene que estar en Android con la depuración USB autorizada."), self.GetTitle())
			return
		elegidas = [CARPETAS[i][0] for i in range(len(CARPETAS)) if self.carpetas.IsChecked(i)]

		def trabajo(avisar, _cancelacion):
			return self.controlador.copiar_almacenamiento(self.dispositivo, elegidas, lambda t: avisar(t, None))

		correcto, destino, _error = ejecutar_con_progreso(self, _("Copiando al PC"), trabajo)
		if correcto and destino:
			mostrar_mensaje(self, _("Copia guardada en:\n{ruta}\n\nCompruebe que puede abrir sus fotos y documentos antes de borrar el teléfono.").format(ruta=destino), self.GetTitle())
			self.EndModal(wx.ID_OK)


def reiniciar_telefono(padre: wx.Window, controlador: Controlador, dispositivo: Dispositivo) -> None:
	"""Reinicia el teléfono al modo elegido (no escribe nada)."""
	opciones = [(_("Android (sistema)"), "sistema"), (_("Bootloader (modo fastboot)"), "bootloader"), (_("Recovery"), "recovery")]
	if dispositivo.modo in (Modo.ANDROID, Modo.RECOVERY, Modo.SIDELOAD):
		opciones.append((_("Recovery en modo sideload"), "sideload"))
	with wx.SingleChoiceDialog(padre, _("¿En qué modo quiere reiniciar {n}?").format(n=dispositivo.nombre_visible), _("Reiniciar el teléfono"), [t for t, _m in opciones]) as dialogo:
		if dialogo.ShowModal() != wx.ID_OK:
			return
		modo = opciones[dialogo.GetSelection()][1]
	if dispositivo.modo in (Modo.BOOTLOADER, Modo.FASTBOOTD):
		if modo == "sideload":
			mostrar_mensaje(padre, _("Desde fastboot no se puede ir directamente a sideload."), _("Reiniciar"))
			return
		resultado = controlador.fastboot.reiniciar(dispositivo.serial, modo)
	elif dispositivo.modo in (Modo.ANDROID, Modo.RECOVERY, Modo.SIDELOAD):
		resultado = controlador.adb.reiniciar(dispositivo.serial, modo)
	else:
		mostrar_mensaje(padre, _("En el modo actual ({m}) no se puede reiniciar desde el PC. Use los botones del teléfono.").format(m=dispositivo.modo.descripcion), _("Reiniciar"))
		return
	if resultado.correcto:
		voz.hablar(_("Orden de reinicio enviada."))
	else:
		mostrar_error(padre, _("No se pudo reiniciar: {t}").format(t=resultado.texto[-300:]), _("Reiniciar"))


def actualizar_herramientas(padre: wx.Window, controlador: Controlador) -> None:
	"""Descarga o actualiza Platform-Tools con comprobación del SHA-1 oficial."""
	actual = controlador.herramientas.descripcion() if controlador.herramientas else _("ninguna")

	def trabajo(avisar, cancelacion):
		avisar(_("Herramientas actuales: {a}").format(a=actual), None)
		avisar(_("Consultando el repositorio oficial de Google..."), None)
		return controlador.actualizar_herramientas(lambda h, t: avisar(_("Descargando Platform-Tools"), int(h * 100 / t) if t else None), cancelacion)

	correcto, descripcion, _error = ejecutar_con_progreso(padre, _("Descargar o actualizar adb y fastboot"), trabajo)
	if correcto:
		mostrar_mensaje(padre, _("Listo: {d}").format(d=descripcion), _("Herramientas"))


def controlador_usb(padre: wx.Window, controlador: Controlador) -> None:
	"""Descarga el Google USB Driver y explica cuándo y cómo instalarlo (con permiso de administrador)."""
	from app.catalogo import artefactos
	from app.catalogo.proveedores import herramientas as proveedor

	explicacion = _(
		"Windows 10 y 11 suelen reconocer solos el teléfono en Android y en el recovery (ADB). En el modo fastboot "
		"algunos teléfonos necesitan un controlador. El diagnóstico (Ctrl+D) le dice si Windows ve el teléfono «sin "
		"controlador funcional».\n\nEl Google USB Driver es oficial de Google y está pensado para teléfonos Google; con "
		"otros fabricantes puede no servir. Primero pruebe otro cable y otro puerto USB, y Windows Update.\n\n"
		"¿Quiere descargar el Google USB Driver ahora? Después se le ofrecerá instalarlo, lo que pide permiso de administrador."
	)
	if wx.MessageBox(explicacion, _("Controlador USB de Google"), wx.YES_NO | wx.ICON_QUESTION, padre) != wx.YES:
		return

	def trabajo(avisar, cancelacion):
		paquete = proveedor.controlador_usb_google()
		ruta = artefactos.descargar(paquete.artefacto, "herramientas", lambda h, t: avisar(_("Descargando el controlador"), int(h * 100 / t) if t else None), cancelacion)
		verificacion = artefactos.verificar(ruta, paquete.artefacto)
		avisar(verificacion.mensaje, None)
		if not verificacion.correcto:
			raise ValueError(verificacion.mensaje)
		import zipfile

		destino = paths.ruta_herramientas() / "usb_driver"
		with zipfile.ZipFile(ruta) as archivo:
			for info in archivo.infolist():
				if ".." in Path(info.filename).parts or Path(info.filename).is_absolute():
					continue
				archivo.extract(info, paths.ruta_herramientas())
		inf = next(destino.rglob("android_winusb.inf"), None)
		if inf is None:
			raise ValueError(_("El paquete no contiene android_winusb.inf."))
		return inf

	correcto, inf, _error = ejecutar_con_progreso(padre, _("Controlador USB de Google"), trabajo)
	if not correcto or inf is None:
		return
	pregunta = _(
		"Controlador descargado y comprobado en:\n{ruta}\n\n¿Instalarlo ahora con PnPUtil? Windows le pedirá permiso de "
		"administrador (Control de cuentas de usuario): acéptelo usted si está de acuerdo."
	).format(ruta=inf)
	if wx.MessageBox(pregunta, _("Instalar el controlador"), wx.YES_NO | wx.ICON_QUESTION, padre) == wx.YES:
		pnputil = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "pnputil.exe"
		import ctypes

		resultado = ctypes.windll.shell32.ShellExecuteW(None, "runas", str(pnputil), f'/add-driver "{inf}" /install', None, 0)
		if resultado <= 32:
			mostrar_error(padre, _("No se pudo iniciar la instalación (código {c}). Puede instalarlo a mano: clic derecho en el archivo .inf y «Instalar».").format(c=resultado), _("Controlador"))
		else:
			mostrar_mensaje(padre, _("Instalación lanzada. Cuando termine, desconecte y vuelva a conectar el teléfono y pulse F5."), _("Controlador"))


def mostrar_registro(padre: wx.Window) -> None:
	"""Muestra el registro de la sesión actual (el archivo más reciente de data/logs)."""
	carpeta = paths.ruta_registros()
	archivos = sorted(carpeta.glob("*.log"), key=lambda r: r.stat().st_mtime, reverse=True)
	if not archivos:
		mostrar_mensaje(padre, _("Todavía no hay registros."), _("Registro"))
		return
	texto = archivos[0].read_text(encoding="utf-8", errors="replace")[-200_000:]
	mostrar_texto(padre, _("Registro: {n}").format(n=archivos[0].name), _("&Registro (lo más reciente al final):"), texto, copiable=True)


def abrir_en_explorador(ruta: Path) -> None:
	try:
		subprocess.Popen(["explorer.exe", "/select,", str(ruta)])  # noqa: S603,S607 - ruta propia de la aplicación
	except OSError:
		log.exception("No se pudo abrir el Explorador")
