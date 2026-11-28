"""Panel del recovery: manejar el recovery desde el PC, sin mirar la pantalla.

Las acciones disponibles dependen de lo que se detecta por USB:

- TWRP u OrangeFox con ADB: órdenes ``twrp`` reales (formatear, borrar,
  instalar por sideload, montar, descifrar, reiniciar, leer el registro,
  vibrar). El resultado se juzga con el registro nuevo, no con el código.
- Lineage Recovery con ADB activo: registro, sideload por orden y reinicios.
- Lineage Recovery sin ADB (unauthorized): guías habladas de cada menú.
- Modo sideload: enviar un ZIP y reiniciar.
- Bootloader: leer variables, arrancar un recovery temporal y reiniciar.

Cada acción que escribe o borra pide confirmación; las que borran, además,
escribir la palabra BORRAR.
"""

from __future__ import annotations

import builtins
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import wx

from app.dispositivos.modelos import Dispositivo, Modo
from app.recovery import lineage
from app.recovery.twrp import AdaptadorTwrp
from app.services.controlador import Controlador
from app.transportes import fastboot as fb
from app.ui.accesibilidad import voz
from app.ui.accesibilidad.dialogos import crear_botonera, preparar_dialogo
from app.ui.dialogo_tarea import ejecutar_con_progreso
from app.ui.dialogo_texto import mostrar_mensaje, mostrar_texto

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


@dataclass
class Accion:
	nombre: str
	descripcion: str
	riesgo: str  # lectura, escritura, borrado, guia
	funcion: Callable[[Callable[[str, int | None], None], object], str] | None = None
	guia: lineage.GuiaFisica | None = None


class PanelRecovery(wx.Dialog):
	"""Lista de acciones del recovery con su descripción y un botón Ejecutar."""

	def __init__(self, padre: wx.Window, controlador: Controlador, dispositivo: Dispositivo) -> None:
		super().__init__(padre, title=_("Panel del recovery"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
		self.controlador = controlador
		self.dispositivo = dispositivo
		self.acciones: list[Accion] = []
		self._archivo_pendiente: Path | None = None
		self._secreto_pendiente = ""
		etiqueta_estado = wx.StaticText(self, label=_("&Estado detectado:"))
		self.estado = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, size=self.FromDIP(wx.Size(-1, 90)), name=_("Estado detectado"))
		etiqueta = wx.StaticText(self, label=_("&Acciones disponibles:"))
		self.lista = wx.ListBox(self, name=_("Acciones disponibles"))
		etiqueta_descripcion = wx.StaticText(self, label=_("&Qué hace:"))
		self.descripcion = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, name=_("Qué hace"))
		self.ejecutar = wx.Button(self, label=_("E&jecutar la acción"))
		self.redetectar = wx.Button(self, label=_("&Volver a detectar"))
		botones = crear_botonera(self, wx.CLOSE)
		fila = wx.BoxSizer(wx.HORIZONTAL)
		fila.Add(self.ejecutar, 0, wx.RIGHT, 6)
		fila.Add(self.redetectar, 0)
		sizer = wx.BoxSizer(wx.VERTICAL)
		for control, proporcion in ((etiqueta_estado, 0), (self.estado, 0), (etiqueta, 0), (self.lista, 1), (etiqueta_descripcion, 0), (self.descripcion, 1), (fila, 0), (botones, 0)):
			sizer.Add(control, proporcion, wx.EXPAND | wx.ALL, 4)
		self.SetSizer(sizer)
		self.SetSize(self.FromDIP(wx.Size(760, 640)))
		self.lista.Bind(wx.EVT_LISTBOX, lambda _e: self._describir())
		self.lista.Bind(wx.EVT_LISTBOX_DCLICK, lambda _e: self._al_ejecutar())
		self.ejecutar.Bind(wx.EVT_BUTTON, lambda _e: self._al_ejecutar())
		self.redetectar.Bind(wx.EVT_BUTTON, lambda _e: self._detectar())
		self.Bind(wx.EVT_BUTTON, lambda _e: self.EndModal(wx.ID_CLOSE), id=wx.ID_CLOSE)
		preparar_dialogo(self, id_escape=wx.ID_CLOSE, foco_inicial=self.lista)
		wx.CallAfter(self._detectar)

	# ── Detección ───────────────────────────────────────────────────────────

	def _detectar(self) -> None:
		def trabajo(_avisar, _cancelacion):
			candidatos = self.controlador.detectar()
			for candidato in candidatos:
				if candidato.serial == self.dispositivo.serial:
					return candidato
			return candidatos[0] if len(candidatos) == 1 else None

		correcto, dispositivo, _error = ejecutar_con_progreso(self, _("Detectando el teléfono"), trabajo)
		if dispositivo is not None:
			self.dispositivo = dispositivo
		self._construir()

	def _construir(self) -> None:
		d = self.dispositivo
		adb = self.controlador.adb
		lineas = [d.nombre_visible, _("Modo: {m}").format(m=d.modo.descripcion)]
		acciones: list[Accion] = []
		twrp = AdaptadorTwrp(adb, d.serial)
		if d.modo == Modo.RECOVERY and d.recovery in ("twrp", "orangefox"):
			lineas.append(_("Recovery TWRP u OrangeFox con ADB: control completo por órdenes."))
			acciones += self._acciones_twrp(twrp)
		elif d.modo == Modo.RECOVERY:
			lineas.append(_("Recovery con ADB activo ({r}).").format(r=d.recovery or _("tipo desconocido")))
			acciones += self._acciones_lineage_con_adb()
		elif d.modo == Modo.SIDELOAD:
			lineas.append(_("El recovery espera un paquete (sideload)."))
			acciones += self._acciones_sideload()
		elif d.modo == Modo.ANDROID_SIN_AUTORIZAR:
			lineas.append(_("Se ve el teléfono sin autorización. Si está en Lineage Recovery, active ADB con la guía; si está en Android, acepte la depuración en el teléfono."))
			acciones += self._acciones_guiadas()
		elif d.modo in (Modo.BOOTLOADER, Modo.FASTBOOTD):
			lineas.append(_("Bootloader: se puede arrancar un recovery temporal o reiniciar."))
			acciones += self._acciones_bootloader()
		elif d.modo == Modo.ANDROID:
			lineas.append(_("El teléfono está en Android. Reinícielo en recovery para usar este panel."))
			acciones.append(Accion(_("Reiniciar en recovery"), _("Reinicia el teléfono en su recovery."), "lectura", lambda a, c: self._reiniciar_adb("recovery")))
			acciones.append(Accion(_("Reiniciar en el bootloader"), _("Reinicia el teléfono en modo fastboot."), "lectura", lambda a, c: self._reiniciar_adb("bootloader")))
		else:
			lineas.append(_("No hay transporte utilizable en este modo."))
		acciones += self._acciones_guiadas() if d.modo == Modo.RECOVERY and d.recovery not in ("twrp", "orangefox") else []
		self.acciones = acciones
		self.estado.SetValue("\n".join(lineas))
		self.lista.Set([a.nombre + ("" if a.riesgo in ("lectura", "guia") else _(" (escribe)") if a.riesgo == "escritura" else _(" (BORRA)")) for a in acciones])
		if acciones:
			self.lista.SetSelection(0)
			self._describir()
		voz.hablar(self.estado.GetValue().split("\n")[-1], interrumpir=False)

	def _describir(self) -> None:
		indice = self.lista.GetSelection()
		if 0 <= indice < len(self.acciones):
			accion = self.acciones[indice]
			texto = accion.descripcion
			if accion.guia is not None:
				texto += "\n\n" + accion.guia.texto()
			self.descripcion.SetValue(texto)

	# ── Catálogos de acciones ───────────────────────────────────────────────

	def _acciones_twrp(self, twrp: AdaptadorTwrp) -> list[Accion]:
		def leer(_a, _c) -> str:
			datos = [f"{v}: {twrp.obtener(v) or '?'}" for v in ("tw_version", "tw_is_encrypted", "tw_is_decrypted", "tw_active_slot")]
			montajes = self.controlador.adb.shell(self.dispositivo.serial, ["twrp", "listmounts"], tiempo=30).texto
			espacio = self.controlador.adb.shell(self.dispositivo.serial, ["df", "-h"], tiempo=30).texto
			return "\n".join(datos) + "\n\n" + montajes + "\n\n" + espacio

		def orden(*argumentos: str, tiempo: float = 900) -> Callable:
			def ejecutar(avisar, _c) -> str:
				avisar(_("Ejecutando twrp {o}...").format(o=" ".join(argumentos)), None)
				resultado = twrp.ejecutar(list(argumentos), tiempo=tiempo)
				estado = {True: _("correcto"), False: _("FALLIDO"), None: _("no se puede confirmar")}[resultado.correcto]
				return _("Resultado: {e}. {m}\n\nRegistro nuevo:\n{r}").format(e=estado, m=resultado.motivo, r=resultado.registro_nuevo[-3000:])

			return ejecutar

		return [
			Accion(_("Consultar el estado del recovery"), _("Versión de TWRP, cifrado, ranura activa, particiones montadas y espacio libre. Solo lectura."), "lectura", leer),
			Accion(_("Leer el registro del recovery"), _("Muestra /tmp/recovery.log. Solo lectura."), "lectura", lambda a, c: self.controlador.adb.shell(self.dispositivo.serial, ["cat", "/tmp/recovery.log"], tiempo=30).salida[-20000:]),
			Accion(_("Instalar un ZIP por sideload..."), _("Elige un ZIP del PC, pone TWRP en modo sideload y lo envía. Úselo solo con paquetes para este teléfono."), "escritura", self._sideload_twrp),
			Accion(_("Formatear datos (format data)"), _("Borra los datos y el almacenamiento interno y quita el cifrado anterior. Equivale a «Format Data» de la pantalla de TWRP."), "borrado", orden("format", "data")),
			Accion(_("Restablecimiento de fábrica (wipe data)"), _("Borra datos de aplicaciones y ajustes. Normalmente conserva el almacenamiento interno, pero depende del teléfono."), "borrado", orden("wipe", "data")),
			Accion(_("Borrar la caché Dalvik/ART"), _("Borra la caché de aplicaciones compiladas. No borra datos personales."), "escritura", orden("wipe", "dalvik")),
			Accion(_("Borrar la partición cache"), _("Solo si el teléfono tiene partición cache; en los A/B modernos no existe."), "escritura", orden("wipe", "cache")),
			Accion(_("Montar /data"), _("Monta la partición de datos (necesita estar descifrada)."), "lectura", orden("mount", "/data", tiempo=60)),
			Accion(_("Desmontar /data"), _("Desmonta la partición de datos."), "lectura", orden("unmount", "/data", tiempo=60)),
			Accion(_("Descifrar los datos con el PIN..."), _("Pide el PIN o la contraseña (sin espacios). No se guarda en ningún registro."), "lectura", self._descifrar),
			Accion(_("Vibración de prueba"), _("Hace vibrar el teléfono tres veces: sirve para saber que el PC lo controla."), "lectura", lambda a, c: (twrp.vibrar([300, 300, 300, 300, 300]), _("Vibración enviada."))[1]),
			Accion(_("Reiniciar al sistema"), _("Reinicia en Android."), "lectura", orden("reboot", tiempo=30)),
			Accion(_("Reiniciar al recovery"), _("Reinicia en el recovery instalado (no en el TWRP temporal)."), "lectura", orden("reboot", "recovery", tiempo=30)),
			Accion(_("Reiniciar al bootloader"), _("Reinicia en modo fastboot."), "lectura", orden("reboot", "bootloader", tiempo=30)),
			Accion(_("Apagar"), _("Apaga el teléfono."), "lectura", orden("reboot", "poweroff", tiempo=30)),
		]

	def _acciones_lineage_con_adb(self) -> list[Accion]:
		serial = self.dispositivo.serial
		adb = self.controlador.adb

		def registro(_a, _c) -> str:
			texto = adb.shell(serial, ["cat", "/tmp/recovery.log"], tiempo=30).salida
			estado = lineage.estado_instalacion(texto)
			resumen = _("Último estado de instalación: {e}").format(e=lineage.ESTADOS_INSTALACION.get(estado, _("ninguno"))) if estado is not None else _("No hay instalaciones en este registro.")
			return resumen + "\n\n" + texto[-20000:]

		return [
			Accion(_("Leer el registro del recovery"), _("Muestra /tmp/recovery.log y el estado de la última instalación."), "lectura", registro),
			Accion(_("Entrar en modo sideload (por orden)"), _("Reinicia el recovery directamente en «Apply from ADB», sin botones."), "lectura", lambda a, c: self._reiniciar_adb("sideload")),
			Accion(_("Reiniciar al sistema"), _("Reinicia en Android."), "lectura", lambda a, c: self._reiniciar_adb("sistema")),
			Accion(_("Reiniciar al bootloader"), _("Reinicia en modo fastboot."), "lectura", lambda a, c: self._reiniciar_adb("bootloader")),
			Accion(_("Reiniciar al recovery"), _("Reinicia el recovery (vuelve a pedir autorización ADB)."), "lectura", lambda a, c: self._reiniciar_adb("recovery")),
		]

	def _acciones_sideload(self) -> list[Accion]:
		return [
			Accion(_("Enviar un ZIP al recovery..."), _("Elige un ZIP del PC y lo envía. Si no es de la ROM, el recovery preguntará por la firma: elija Yes con Volumen abajo y Encendido."), "escritura", self._sideload_directo),
			Accion(_("Salir del sideload y reiniciar al sistema"), _("Reinicia en Android."), "lectura", lambda a, c: self._reiniciar_adb("sistema")),
			Accion(_("Salir del sideload y reiniciar al recovery"), _("Reinicia el recovery."), "lectura", lambda a, c: self._reiniciar_adb("recovery")),
			Accion(_("Salir del sideload y reiniciar al bootloader"), _("Reinicia en modo fastboot."), "lectura", lambda a, c: self._reiniciar_adb("bootloader")),
		]

	def _acciones_guiadas(self) -> list[Accion]:
		return [
			Accion(_("Guía: activar ADB en Lineage Recovery"), _("Instrucciones para activar ADB desde el menú Advanced."), "guia", guia=lineage.guia_activar_adb(False)),
			Accion(_("Guía: Apply from ADB"), _("Instrucciones para poner el recovery a esperar un paquete."), "guia", guia=lineage.guia_aplicar_desde_adb()),
			Accion(_("Guía: formatear datos"), _("Instrucciones para Factory reset, Format data. BORRA TODO."), "guia", guia=lineage.guia_formatear()),
			Accion(_("Guía: reiniciar al sistema"), _("Instrucciones para elegir Reboot system now."), "guia", guia=lineage.guia_reiniciar_sistema()),
		]

	def _acciones_bootloader(self) -> list[Accion]:
		serial = self.dispositivo.serial
		fastboot = self.controlador.fastboot

		def variables(_a, _c) -> str:
			datos = fastboot.variables(serial, ("product", "unlocked", "secure", "current-slot", "slot-count", "is-userspace", "version-bootloader", "version-baseband"))
			return "\n".join(f"{k}: {v if v is not None else _('no informa')}" for k, v in datos.items())

		def reiniciar(modo: str) -> Callable:
			def ejecutar(_a, _c) -> str:
				resultado = fastboot.reiniciar(serial, modo)
				return _("Orden enviada.") if fb.resultado_ok(resultado) or resultado.correcto else _("El bootloader no lo admite: {m}").format(m=fb.motivo_fallo(resultado.texto) or resultado.texto[-200:])

			return ejecutar

		return [
			Accion(_("Leer las variables del bootloader"), _("Producto, desbloqueo, ranura activa y versiones. Solo lectura."), "lectura", variables),
			Accion(_("Arrancar un recovery temporal..."), _("Elige una imagen (por ejemplo TWRP) y la arranca sin escribirla. Necesita el bootloader desbloqueado."), "escritura", self._arrancar_imagen),
			Accion(_("Reiniciar al sistema"), _("Reinicia en Android."), "lectura", reiniciar("sistema")),
			Accion(_("Reiniciar al recovery"), _("No todos los teléfonos lo admiten desde fastboot."), "lectura", reiniciar("recovery")),
			Accion(_("Reiniciar el bootloader"), _("Vuelve a cargar el bootloader."), "lectura", reiniciar("bootloader")),
		]

	# ── Acciones con archivos o datos ───────────────────────────────────────

	def _elegir_archivo(self, titulo: str, comodin: str) -> Path | None:
		resultado: list[Path | None] = [None]

		def elegir() -> None:
			with wx.FileDialog(self, titulo, wildcard=comodin, style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dialogo:
				if dialogo.ShowModal() == wx.ID_OK:
					resultado[0] = Path(dialogo.GetPath())

		elegir()
		return resultado[0]

	def _reiniciar_adb(self, modo: str) -> str:
		resultado = self.controlador.adb.reiniciar(self.dispositivo.serial, modo)
		return _("Orden enviada.") if resultado.correcto else _("No se pudo: {t}").format(t=resultado.texto[-200:])

	def _sideload_twrp(self, avisar, _c) -> str:
		archivo = self._archivo_pendiente
		twrp = AdaptadorTwrp(self.controlador.adb, self.dispositivo.serial)
		posicion = twrp.tamano_registro()
		twrp.iniciar_sideload()
		import time

		for _i in range(60):
			if self.controlador.adb.estado(self.dispositivo.serial) == "sideload":
				break
			time.sleep(2)
		else:
			return _("TWRP no pasó al modo sideload.")
		resultado = self.controlador.adb.sideload(self.dispositivo.serial, archivo, lambda p, l: avisar(_("Enviando"), p) if p is not None else None)
		for _i in range(90):
			if self.controlador.adb.estado(self.dispositivo.serial) == "recovery":
				break
			time.sleep(2)
		registro = twrp.registro_desde(posicion)
		from app.recovery.twrp import juzgar

		correcto, _codigo, motivo = juzgar(resultado.texto, registro)
		estado = {True: _("instalado"), False: _("FALLIDO"), None: _("no se puede confirmar")}[correcto]
		return _("Resultado: {e}. {m}\n\n{r}").format(e=estado, m=motivo, r=registro[-3000:])

	def _sideload_directo(self, avisar, _c) -> str:
		resultado = self.controlador.adb.sideload(self.dispositivo.serial, self._archivo_pendiente, lambda p, l: avisar(_("Enviando"), p) if p is not None else None)
		if "Total xfer" in resultado.texto:
			return _("Transferencia completa. El resultado de la instalación lo muestra el teléfono; si activa ADB en el recovery, puede leerlo en su registro.")
		return _("Transferencia terminada con avisos:\n{t}").format(t=resultado.texto[-1500:])

	def _arrancar_imagen(self, avisar, _c) -> str:
		resultado = self.controlador.fastboot.arrancar(self.dispositivo.serial, self._archivo_pendiente)
		return _("Imagen arrancada: espere a que aparezca el recovery y pulse «Volver a detectar».") if fb.resultado_ok(resultado) else _("No se pudo arrancar: {m}").format(m=fb.motivo_fallo(resultado.texto) or resultado.texto[-300:])

	def _descifrar(self, avisar, _c) -> str:
		twrp = AdaptadorTwrp(self.controlador.adb, self.dispositivo.serial)
		resultado = twrp.descifrar(self._secreto_pendiente)
		self._secreto_pendiente = ""
		return {True: _("Datos descifrados."), False: _("No se pudieron descifrar los datos."), None: _("No se puede confirmar el descifrado.")}[resultado.correcto]

	# ── Ejecución ───────────────────────────────────────────────────────────

	def _al_ejecutar(self) -> None:
		indice = self.lista.GetSelection()
		if not 0 <= indice < len(self.acciones):
			return
		accion = self.acciones[indice]
		if accion.guia is not None:
			voz.hablar(accion.guia.texto(), interrumpir=True)
			self.descripcion.SetFocus()
			return
		self._archivo_pendiente = None
		if accion.funcion in (self._sideload_twrp, self._sideload_directo):
			self._archivo_pendiente = self._elegir_archivo(_("Elegir el ZIP"), _("Paquetes ZIP (*.zip)|*.zip"))
			if self._archivo_pendiente is None:
				return
		if accion.funcion == self._arrancar_imagen:
			self._archivo_pendiente = self._elegir_archivo(_("Elegir la imagen"), _("Imágenes (*.img)|*.img"))
			if self._archivo_pendiente is None:
				return
		if accion.funcion == self._descifrar:
			with wx.PasswordEntryDialog(self, _("PIN o contraseña del teléfono (sin espacios):"), _("Descifrar")) as dialogo:
				if dialogo.ShowModal() != wx.ID_OK:
					return
				self._secreto_pendiente = dialogo.GetValue()
		if accion.riesgo == "escritura":
			if wx.MessageBox(_("Esta acción escribe en el teléfono:\n\n{d}\n\n¿Continuar?").format(d=accion.descripcion), accion.nombre, wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self) != wx.YES:
				return
		if accion.riesgo == "borrado":
			from app.ui.asistente import confirmacion_valida, palabra_confirmacion

			with wx.TextEntryDialog(
				self,
				_("{d}\n\nEsta acción BORRA datos y no se puede deshacer. Escriba {p} para confirmar:").format(d=accion.descripcion, p=palabra_confirmacion()),
				accion.nombre,
			) as dialogo:
				if dialogo.ShowModal() != wx.ID_OK or not confirmacion_valida(dialogo.GetValue()):
					voz.hablar(_("Cancelado: no se ha borrado nada."))
					return
		correcto, texto, error = ejecutar_con_progreso(self, accion.nombre, accion.funcion)
		if texto:
			mostrar_texto(self, accion.nombre, _("&Resultado:"), str(texto), copiable=True)
		elif error is not None:
			mostrar_mensaje(self, str(error), accion.nombre)
