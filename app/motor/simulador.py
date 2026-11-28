"""Teléfono simulado: recorre la instalación completa sin tocar ningún móvil.

Imita las respuestas de adb, fastboot, Lineage Recovery y TWRP con los
formatos reales documentados (``OKAY``, ``Total xfer``, ``failed to read
command``, ``/tmp/recovery.log``...). Sirve para:

- las pruebas automáticas (ninguna prueba normal invoca un adb real);
- el «Modo simulación» de la aplicación, para aprender el recorrido y sus
  avisos de voz antes de hacerlo con el teléfono de verdad.

Las acciones de la persona (pulsar botones) se simulan con ``accion_persona``
según el código ``accion`` de cada guía física.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from app.motor.simulador_gestor import GestorAdbSimulado
from app.transportes.adb import EntradaAdb
from app.transportes.fastboot import EntradaFastboot
from app.transportes.proceso import ResultadoProceso


@dataclass
class EstadoSimulado:
	"""Estado interno del teléfono simulado."""

	modo: str = "android"  # android, bootloader, recovery, sideload, apagado
	serial: str = "SIMULADO0001"
	codename: str = "enchilada"
	modelo: str = "ONEPLUS A6003"
	desbloqueado: bool = False
	oem_permitido: bool = False
	ranura: str = "a"
	recovery: str = "stock"  # stock, lineage, twrp
	recovery_temporal: str | None = None
	adb_recovery: bool = False
	autorizado: bool = True
	registro: list[str] = field(default_factory=list)
	instalados: list[str] = field(default_factory=list)
	pendiente_ab: bool = False
	esperando_firma: bool = False
	datos_borrados: bool = False
	sistema: str = "OxygenOS 11"
	propiedades_extra: dict[str, str] = field(default_factory=dict)
	settings: dict[str, str] = field(default_factory=dict)
	paquetes: set[str] = field(default_factory=set)
	fallar_sideload: bool = False
	bateria: int = 80
	clave_en_recovery: bool = False
	max_descarga: str = "0xf900000"
	ordenes_fastboot: list[str] = field(default_factory=list)
	servidor_sin_clave: bool = False
	ab: bool = True  # el recovery pregunta por la ranura tras instalar la ROM
	# Cola de TWRP con un «sideload» viejo tras un cierre a medias (caso real 28-11-2026):
	# mientras exista, ningún reinicio pedido en recovery llega a hacerse.
	cola_twrp_atascada: bool = False  # servidor de adb arrancado por otro programa


def _r(args: list[str], codigo: int = 0, salida: str = "", errores: str = "") -> ResultadoProceso:
	return ResultadoProceso(list(args), codigo, salida=salida, errores=errores)


class TelefonoSimulado:
	"""Un teléfono con su estado; ``adb`` y ``fastboot`` lo manejan."""

	def __init__(self, estado: EstadoSimulado | None = None, retardo: float = 0.0) -> None:
		self.estado = estado or EstadoSimulado()
		self.retardo = retardo
		self._candado = threading.RLock()
		self.adb = AdbSimulado(self)
		self.fastboot = FastbootSimulado(self)
		self.samloader = SamloaderSimulado(self)

	def _esperar(self) -> None:
		if self.retardo:
			time.sleep(self.retardo)

	def reiniciar_a(self, modo: str) -> None:
		with self._candado:
			e = self.estado
			e.recovery_temporal = None if modo != "recovery_temporal" else e.recovery_temporal
			e.adb_recovery = False
			e.clave_en_recovery = False
			e.esperando_firma = False
			if modo == "recovery":
				e.modo = "recovery"
				e.registro = ["Starting recovery"]
			elif modo == "sistema":
				e.modo = "android"
				if e.sistema == "GrapheneOS":
					e.autorizado = False  # GrapheneOS no lleva la clave del PC
				elif e.recovery == "lineage" or e.instalados:
					e.sistema = "LineageOS"
					e.autorizado = "accesible" in e.instalados
			else:
				e.modo = modo

	def accion_persona(self, accion: str) -> None:
		"""Lo que haría la persona con los botones al seguir una guía."""
		with self._candado:
			e = self.estado
			if accion == "bloqueo" and e.modo == "bootloader_confirmar_bloqueo":
				e.desbloqueado = False
				e.datos_borrados = True
				e.modo = "bootloader"
			elif accion.startswith("desbloqueo") and e.modo == "bootloader_confirmar":
				e.desbloqueado = True
				e.datos_borrados = True
				e.modo = "android"
				e.autorizado = False
			elif accion == "teclas_download":
				e.modo = "download"
			elif accion == "samsung_a_recovery" and e.modo == "download":
				self.reiniciar_a("recovery")
			elif accion == "permitir_oem":
				e.oem_permitido = True
			elif accion.startswith("teclas_bootloader"):
				e.modo = "bootloader"
			elif accion in ("teclas_recovery", "bootloader_a_recovery") and e.modo == "bootloader":
				self.reiniciar_a("recovery")
			elif accion == "activar_adb" and e.modo == "recovery":
				e.adb_recovery = True
			elif accion == "formatear" and e.modo == "recovery":
				e.datos_borrados = True
				e.registro.append("Formatting /data...")
				e.registro.append("Data wipe complete.")
			elif accion == "aplicar_adb" and e.modo == "recovery":
				e.modo = "sideload"
			elif accion == "responder_si":
				if e.esperando_firma:
					e.esperando_firma = False
				elif e.pendiente_ab:
					e.pendiente_ab = False
					self.reiniciar_a("recovery")
			elif accion == "responder_no" and e.pendiente_ab:
				e.pendiente_ab = False
				e.modo = "recovery"
			elif accion == "reiniciar_sistema" and e.modo == "recovery":
				self.reiniciar_a("sistema")


class AdbSimulado(GestorAdbSimulado):
	"""Misma interfaz que ``app.transportes.adb.Adb``."""

	ruta = Path("C:/simulado/adb.exe")

	def __init__(self, telefono: TelefonoSimulado) -> None:
		self.t = telefono

	@property
	def e(self) -> EstadoSimulado:
		return self.t.estado

	def version(self) -> str:
		return "Android Debug Bridge version 1.0.41 (simulado)"

	def iniciar_servidor(self):
		return _r(["start-server"])

	def detener_servidor(self):
		return _r(["kill-server"])

	def reiniciar_servidor(self):
		self.e.servidor_sin_clave = False
		return _r(["start-server"])

	def dispositivos(self) -> list[EntradaAdb]:
		e = self.e
		if e.modo == "android":
			estado = "device" if e.autorizado and not e.servidor_sin_clave else "unauthorized"
		elif e.modo == "recovery":
			autorizado = e.adb_recovery or e.recovery_temporal == "twrp" or e.clave_en_recovery
			estado = "recovery" if autorizado else "unauthorized"
		elif e.modo == "sideload":
			estado = "sideload"
		else:
			return []
		atributos = {"usb": "1-1", "transport_id": "1"}
		if estado != "unauthorized":
			atributos.update({"product": e.codename, "model": e.modelo.replace(" ", "_"), "device": e.codename})
		return [EntradaAdb(e.serial, estado, atributos)]

	def estado(self, serial: str) -> str:
		entradas = [d for d in self.dispositivos() if d.serial == serial and d.estado != "unauthorized"]
		return entradas[0].estado if entradas else "desconocido"

	def propiedades(self, serial: str) -> dict[str, str]:
		e = self.e
		if self.estado(serial) not in ("device", "recovery"):
			return {}
		propiedades = {
			"ro.product.manufacturer": "OnePlus",
			"ro.product.model": e.modelo,
			"ro.product.device": e.codename,
			"ro.product.vendor.device": e.codename,
			"ro.build.version.release": "11" if e.sistema.startswith("Oxygen") else "15",
			"ro.build.display.id": "ONEPLUS A6003_22_211025" if e.sistema.startswith("Oxygen") else "lineage_enchilada-userdebug",
			"ro.oxygen.version": "11.1.2.2" if e.sistema.startswith("Oxygen") else "",
			"ro.boot.slot_suffix": f"_{e.ranura}",
			"ro.boot.flash.locked": "0" if e.desbloqueado else "1",
			"ro.boot.verifiedbootstate": "orange" if e.desbloqueado else "green",
			"ro.serialno": e.serial,
			"ro.product.locale": "es-ES" if "accesible" in e.instalados else "en-US",
		}
		if e.modo == "recovery" and (e.recovery_temporal == "twrp"):
			propiedades["ro.twrp.version"] = "3.7.0_11-0"
		elif e.modo == "recovery" and e.recovery == "lineage":
			propiedades["ro.lineage.version"] = "22.2"
		propiedades.update(e.propiedades_extra)
		return propiedades

	def shell(self, serial: str, argumentos: list[str], tiempo: float = 60.0, **opciones) -> ResultadoProceso:
		e = self.e
		args = ["shell", *argumentos]
		if self.estado(serial) not in ("device", "recovery"):
			return _r(args, 1, errores="error: device unauthorized.")
		orden = argumentos
		if orden[:2] == ["echo", "listo"]:
			return _r(args, 0, "listo")
		if orden == ["getprop", "sys.boot_completed"]:
			return _r(args, 0, "1" if e.modo == "android" else "")
		if orden == ["getprop", "sys.oem_unlock_allowed"]:
			return _r(args, 0, "1" if e.oem_permitido else "0")
		if orden[:1] == ["getprop"] and len(orden) == 2:
			return _r(args, 0, self.propiedades(serial).get(orden[1], ""))
		if orden == ["dumpsys", "battery"]:
			return _r(args, 0, f"Current Battery Service state:\n  level: {e.bateria}\n")
		if orden == ["cat", "/tmp/recovery.log"]:
			return _r(args, 0, "\n".join(e.registro))
		if orden[:2] == ["wc", "-c"]:
			return _r(args, 0, f"{len(chr(10).join(e.registro))} /tmp/recovery.log")
		if orden[:2] == ["tail", "-c"]:
			inicio = int(orden[2].lstrip("+")) - 1
			return _r(args, 0, "\n".join(e.registro)[inicio:])
		if orden[:1] == ["twrp"] and e.recovery_temporal == "twrp":
			return self._twrp(orden[1:], args)
		if orden[:3] == ["pm", "list", "packages"]:
			paquete = orden[3] if len(orden) > 3 else ""
			return _r(args, 0, "\n".join(f"package:{p}" for p in sorted(e.paquetes) if paquete in p))
		if orden[:2] == ["settings", "put"]:
			e.settings[f"{orden[2]}/{orden[3]}"] = orden[4]
			return _r(args, 0)
		if orden[:2] == ["settings", "get"]:
			return _r(args, 0, e.settings.get(f"{orden[2]}/{orden[3]}", "null"))
		return _r(args, 0)

	def _twrp(self, orden: list[str], args: list[str]) -> ResultadoProceso:
		e = self.e
		if orden == ["get", "tw_version"]:
			return _r(args, 0, "3.7.0_11-0")
		if orden == ["format", "data"]:
			e.datos_borrados = True
			e.registro.extend(["Formatting Data using mke2fs...", "Done."])
			return _r(args, 0, "Formatting Data...")
		if orden == ["sideload"]:
			e.modo = "sideload"
			return _r(args, 0, "Starting ADB sideload feature...")
		if orden[:1] == ["reboot"]:
			if e.cola_twrp_atascada:
				return _r(args, 0)  # se pone en cola detrás del sideload viejo: no pasa nada
			destino = orden[1] if len(orden) > 1 else "sistema"
			self.t.reiniciar_a({"bootloader": "bootloader", "recovery": "recovery", "sistema": "sistema"}.get(destino, destino))
			return _r(args, 0)
		return _r(args, 0)

	def shell_interno(self, serial: str, orden: str, tiempo: float = 60.0) -> ResultadoProceso:
		e = self.e
		if "rm -f /tmp/openrecoveryscript" in orden and e.modo == "recovery":
			e.cola_twrp_atascada = False
		elif orden.startswith("reboot") and e.modo == "recovery" and not e.cola_twrp_atascada:
			partes = orden.split()
			self.t.reiniciar_a(partes[1] if len(partes) > 1 else "sistema")
		return _r(["shell", orden], 0)

	def bateria(self, serial: str) -> dict[str, str]:
		return {"level": str(self.e.bateria)} if self.estado(serial) == "device" else {}

	def reiniciar(self, serial: str, modo: str = "sistema") -> ResultadoProceso:
		e = self.e
		if self.estado(serial) == "desconocido":
			return _r(["reboot", modo], 1, errores="error: device unauthorized.")
		if e.cola_twrp_atascada and e.modo == "recovery":
			return _r(["reboot", modo], 0)  # TWRP se reinicia a sí mismo y vuelve a su pantalla
		if modo == "sideload":
			self.t.reiniciar_a("recovery")
			e.modo = "sideload"
		elif modo == "sistema":
			self.t.reiniciar_a("sistema")
			if "rom" in e.instalados:
				e.paquetes |= {"com.reecedunn.espeak"} if "espeak" in e.instalados else set()
		else:
			self.t.reiniciar_a(modo)
		return _r(["reboot", modo], 0)

	def sideload(self, serial: str, archivo: Path, al_progreso=None, cancelacion=None, tiempo=None) -> ResultadoProceso:
		e = self.e
		args = ["sideload", str(archivo)]
		if e.modo != "sideload":
			return _r(args, 1, errores="adb: sideload connection failed: no devices/emulators found")
		nombre = Path(archivo).name.lower()
		es_rom = "lineage" in nombre or "rom" in nombre or "derp" in nombre or "crdroid" in nombre or nombre.startswith("e-")
		for porcentaje in (5, 15, 25, 35, 47):
			if al_progreso:
				al_progreso(porcentaje, f"serving: '{nombre}'  (~{porcentaje}%)")
			self.t._esperar()
		if e.fallar_sideload:
			e.registro.append("Install from ADB complete (status: 1)")
			e.modo = "recovery"
			return _r(args, 0, "Total xfer: 1.00x")
		if not es_rom and e.recovery_temporal != "twrp":
			e.esperando_firma = True
			inicio = time.monotonic()
			while e.esperando_firma and time.monotonic() - inicio < 30:
				time.sleep(0.05)
		etiqueta = "rom" if es_rom else ("accesible" if "accesible" in nombre else ("gapps" if "gapps" in nombre.lower() else nombre))
		e.instalados.append(etiqueta)
		if etiqueta == "accesible":
			e.clave_en_recovery = True
		if etiqueta == "gapps":
			e.paquetes |= {"com.google.android.marvin.talkback", "com.google.android.tts"}
		if "espeak" in nombre:
			e.paquetes.add("com.reecedunn.espeak")
		e.registro.append(f"Install from ADB complete (status: 0)  [{nombre}]")
		if es_rom:
			e.recovery = "lineage"
			e.ranura = "b" if e.ranura == "a" else "a"
			if e.recovery_temporal != "twrp" and e.ab:
				e.pendiente_ab = True
				inicio = time.monotonic()
				while e.pendiente_ab and time.monotonic() - inicio < 30:
					time.sleep(0.05)
				if e.modo == "recovery" and not e.registro[-1].startswith("Install"):
					return _r(args, 1, errores="adb: failed to read command: No error")
		if e.recovery_temporal == "twrp":
			e.modo = "recovery"
		elif e.modo == "sideload":
			e.modo = "recovery"
		return _r(args, 0, "Total xfer: 1.00x")

	def enviar(self, serial, origen, destino, tiempo=0):
		return _r(["push"], 0)

	def recibir(self, serial, origen, destino, tiempo=0):
		return _r(["pull"], 0)

	def instalar_apk(self, serial: str, apk: Path, tiempo: float = 0) -> ResultadoProceso:
		if "espeak" in Path(apk).name:
			self.e.paquetes.add("com.reecedunn.espeak")
		return _r(["install", str(apk)], 0, "Performing Streamed Install\nSuccess")


class FastbootSimulado:
	"""Misma interfaz que ``app.transportes.fastboot.Fastboot``."""

	ruta = Path("C:/simulado/fastboot.exe")

	def __init__(self, telefono: TelefonoSimulado) -> None:
		self.t = telefono

	@property
	def e(self) -> EstadoSimulado:
		return self.t.estado

	def version(self) -> str:
		return "fastboot version 37.0.3 (simulado)"

	def dispositivos(self) -> list[EntradaFastboot]:
		if self.e.modo in ("bootloader", "bootloader_confirmar", "bootloader_confirmar_bloqueo"):
			return [EntradaFastboot(self.e.serial, "fastboot", "1-1")]
		return []

	def variable(self, serial: str, nombre: str) -> str | None:
		return self.variables(serial, (nombre,)).get(nombre)

	def variables(self, serial: str, nombres) -> dict[str, str | None]:
		e = self.e
		datos = {
			"product": e.codename,
			"serialno": e.serial,
			"unlocked": "yes" if e.desbloqueado else "no",
			"current-slot": e.ranura,
			"slot-count": "2",
			"secure": "yes",
			"is-userspace": None,
			"max-download-size": e.max_descarga,
			"snapshot-update-status": "none",
		}
		return {n: datos.get(n) for n in nombres}

	def flashear(self, serial: str, particion: str, imagen: Path, al_linea=None) -> ResultadoProceso:
		args = ["flash", particion, str(imagen)]
		if not self.e.desbloqueado:
			return _r(args, 1, errores=f"Sending '{particion}_{self.e.ranura}'\nFAILED (remote: 'Flashing is not allowed in Lock State')\nfastboot: error: Command failed")
		if particion == "boot":
			self.e.recovery = "lineage"
		return _r(args, 0, errores=f"Sending '{particion}_{self.e.ranura}' (65536 KB)  OKAY [  1.512s]\nWriting '{particion}_{self.e.ranura}'  OKAY [  0.410s]\nFinished. Total time: 2.101s")

	def arrancar(self, serial: str, imagen: Path) -> ResultadoProceso:
		if not self.e.desbloqueado:
			return _r(["boot"], 1, errores="FAILED (remote: 'unlock device to use this command')")
		self.e.modo = "recovery"
		self.e.recovery_temporal = "twrp" if "twrp" in Path(imagen).name.lower() else "lineage"
		self.e.registro = ["TWRP started"]
		return _r(["boot"], 0, errores="Sending 'boot.img' (65536 KB) OKAY [ 1.5s]\nBooting OKAY [ 0.1s]\nFinished. Total time: 1.7s")

	def reiniciar(self, serial: str, modo: str = "sistema") -> ResultadoProceso:
		if modo == "recovery":
			# El ABL del OnePlus 6 no confirma admitirlo: el simulador lo rechaza para ensayar la guía.
			return _r(["reboot", "recovery"], 1, errores="FAILED (remote: 'unknown command')\nfastboot: error: Command failed")
		self.t.reiniciar_a("sistema" if modo == "sistema" else modo)
		return _r(["reboot", modo], 0, errores="Rebooting OKAY\nFinished. Total time: 0.050s")

	def desbloquear(self, serial: str, orden: str = "oem unlock") -> ResultadoProceso:
		self.e.modo = "bootloader_confirmar"
		return _r(["oem", "unlock"], 0, errores="OKAY [  0.035s]\nFinished. Total time: 0.035s")

	def activar_ranura(self, serial: str, ranura: str) -> ResultadoProceso:
		self.e.ranura = ranura
		return _r(["set_active", ranura], 0, errores="OKAY")

	def orden_grapheneos(self, serial: str, argumentos: list[str], tiempo: float = 0, al_linea=None) -> ResultadoProceso:
		e = self.e
		if not e.desbloqueado and argumentos[0] in ("flash", "erase"):
			return _r(argumentos, 1, errores="FAILED (remote: 'Flashing is not allowed in Lock State')")
		if argumentos[0].startswith("--set-active="):
			destino = argumentos[0].split("=", 1)[1]
			e.ranura = ("b" if e.ranura == "a" else "a") if destino == "other" else destino
		if argumentos[:2] == ["erase", "userdata"]:
			e.datos_borrados = True
		if argumentos[0] == "flash" and "super" in argumentos:
			e.sistema = "GrapheneOS"
			e.instalados.append(Path(argumentos[-1]).name)
		e.ordenes_fastboot.append(" ".join(a if not a.startswith(("C:", "/")) and "\\" not in a else Path(a).name for a in argumentos))
		return _r(argumentos, 0, errores="OKAY [  0.100s]\nFinished. Total time: 0.100s")

	def bloquear(self, serial: str) -> ResultadoProceso:
		self.e.modo = "bootloader_confirmar_bloqueo"
		return _r(["flashing", "lock"], 0, errores="OKAY [  0.035s]\nFinished. Total time: 0.035s")

	def informacion(self, serial: str, orden) -> str:
		return "0A40040192024205#4C4D3556313230\n30373731363031303332323239#BD00"

	def borrar_super(self, serial: str, imagen) -> ResultadoProceso:
		return _r(["wipe-super"], 0, errores="OKAY\nFinished. Total time: 1s")


class InterfazSimulada:
	"""Interfaz de pruebas que «pulsa los botones» del teléfono simulado al ver cada guía."""

	def __init__(self, telefono: TelefonoSimulado, base=None) -> None:
		from app.motor.ejecutor import InterfazSilenciosa

		self.telefono = telefono
		self.base = base or InterfazSilenciosa()
		self.guias = []

	def anunciar(self, texto: str, importante: bool = False) -> None:
		self.base.anunciar(texto, importante)

	def progreso(self, valor, texto) -> None:
		self.base.progreso(valor, texto)

	def paso_cambiado(self, indice, paso) -> None:
		self.base.paso_cambiado(indice, paso)

	def mostrar_guia(self, guia, puede_confirmar: bool) -> None:
		self.guias.append(guia)
		self.base.mostrar_guia(guia, puede_confirmar)
		threading.Timer(0.05, self.telefono.accion_persona, args=(guia.accion,)).start()

	def ocultar_guia(self) -> None:
		self.base.ocultar_guia()

	def respuesta_guia(self):
		return self.base.respuesta_guia()

	def preguntar(self, titulo, texto, opciones):
		return self.base.preguntar(titulo, texto, opciones)


class SamloaderSimulado:
	"""samloader-rs simulado: modo Download de Samsung."""

	def __init__(self, telefono: TelefonoSimulado) -> None:
		self.t = telefono
		self.backend = "nusb"
		self.ordenes: list[list[str]] = []

	@property
	def e(self) -> EstadoSimulado:
		return self.t.estado

	def detectar(self) -> bool:
		return self.e.modo == "download"

	def flashear_recovery(self, particiones: list[str], imagen: Path, al_linea=None) -> ResultadoProceso:
		from app.transportes.samloader import PARTICIONES_PERMITIDAS

		if any(p not in PARTICIONES_PERMITIDAS for p in particiones):
			raise PermissionError(particiones)
		args = ["flash", *[x for p in particiones for x in ("--partition", p, Path(imagen).name)], "--no-reboot"]
		self.ordenes.append(args)
		if self.e.modo != "download":
			return _r(args, 1, errores="Error: no download mode device found")
		self.e.recovery = "lineage"
		return _r(args, 0, salida="Uploading RECOVERY 100%")
