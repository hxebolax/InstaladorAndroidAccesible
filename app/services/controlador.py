"""Controlador de la aplicación: une herramientas, teléfono, catálogo y motor sin wx.

La interfaz llama a estos métodos SIEMPRE desde hilos de fondo (son lentos:
procesos, red, hashes de 1 GB). Nada aquí toca controles.
"""

from __future__ import annotations

import builtins
import logging
import platform
import re
from collections.abc import Callable
from pathlib import Path

from app.catalogo import artefactos, catalogo
from app.catalogo.catalogo import PerfilDispositivo, ResultadoCatalogo
from app.catalogo.modelos import Artefacto
from app.core import claves_adb, herramientas, paths
from app.core.config import Configuracion
from app.dispositivos import pnp
from app.dispositivos.inventario import Inventario
from app.dispositivos.modelos import Dispositivo, Modo
from app.motor.ejecutor import Ejecutor, InterfazMotor, Recursos
from app.motor.planificador import Plan, Seleccion, construir_plan
from app.primer_arranque import paquete
from app.transportes.adb import Adb
from app.transportes.fastboot import Fastboot
from app.transportes.proceso import Ejecutor as EjecutorProcesos

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


class ErrorAdb(Exception):
	"""adb no funciona; ``mensaje_usuario`` explica qué hacer."""

	@property
	def mensaje_usuario(self) -> str:
		return str(self)


def sanear(texto: str, seriales: list[str] | None = None) -> str:
	"""Quita datos personales de un informe compartible: seriales, rutas de usuario, IMEI."""
	resultado = texto
	for serial in seriales or []:
		if serial and len(serial) > 4:
			resultado = resultado.replace(serial, serial[:2] + "…" + serial[-2:])
	resultado = re.sub(r"(?i)C:\\Users\\[^\\\s]+", r"C:\\Users\\<usuario>", resultado)
	resultado = re.sub(r"\b\d{15}\b", "<número de 15 cifras>", resultado)
	return resultado


class Controlador:
	"""Estado y operaciones de alto nivel de la aplicación."""

	def __init__(self, configuracion: Configuracion) -> None:
		self.config = configuracion
		self.procesos = EjecutorProcesos(claves_adb.entorno_adb(self._puerto()))
		self.herramientas = herramientas.localizar()
		self.adb: Adb | None = None
		self.fastboot: Fastboot | None = None
		self.simulador = None
		self._servidor_reiniciado = False
		self._preparar_transportes()

	def _puerto(self) -> int | None:
		puerto = int(self.config.obtener("adb.puerto", 0) or 0)
		return puerto if 0 < puerto < 65536 else None

	def _preparar_transportes(self) -> None:
		if self.simulador is not None:
			self.adb = self.simulador.adb
			self.fastboot = self.simulador.fastboot
			return
		if self.herramientas is None:
			self.adb = self.fastboot = None
			return
		claves_adb.asegurar(self.procesos, self.herramientas.adb)
		self.procesos = EjecutorProcesos(claves_adb.entorno_adb(self._puerto()))
		self.adb = Adb(self.herramientas.adb, self.procesos)
		self.fastboot = Fastboot(self.herramientas.fastboot, self.procesos)

	# ── Modo simulación ─────────────────────────────────────────────────────

	@property
	def simulando(self) -> bool:
		return self.simulador is not None

	def activar_simulacion(self, activar: bool) -> None:
		"""Sustituye el teléfono real por uno simulado (o vuelve al real)."""
		if activar:
			from app.motor.simulador import TelefonoSimulado

			self.simulador = TelefonoSimulado(retardo=0.3)
		else:
			self.simulador = None
		self._preparar_transportes()

	# ── Herramientas ────────────────────────────────────────────────────────

	def herramientas_listas(self) -> bool:
		return self.simulando or self.herramientas is not None

	def actualizar_herramientas(self, al_progresar=None, cancelacion=None) -> str:
		nuevas = herramientas.descargar_y_instalar(None, al_progresar, cancelacion)
		if self.adb is not None and not self.simulando:
			self.adb.detener_servidor()
		self.herramientas = nuevas
		self._preparar_transportes()
		return nuevas.descripcion()

	def inventario(self) -> Inventario:
		return Inventario(self.adb, self.fastboot, None if self.simulando else self.procesos)

	def detectar(self) -> list[Dispositivo]:
		if not self.herramientas_listas():
			return []
		if not self.simulando:
			self._asegurar_servidor_adb()
		dispositivos = self.inventario().enumerar(leer_detalles=True)
		if not self.simulando and not self._servidor_reiniciado and any(d.modo == Modo.ANDROID_SIN_AUTORIZAR for d in dispositivos):
			# Un servidor arrancado por otro programa no ofrece la clave de la aplicación:
			# se reinicia una vez por sesión para que la ofrezca.
			self._servidor_reiniciado = True
			log.info("Hay un teléfono sin autorizar: se reinicia el servidor de adb con la clave de la aplicación.")
			self.adb.reiniciar_servidor()
			self._asegurar_servidor_adb()
			dispositivos = self.inventario().enumerar(leer_detalles=True)
		return dispositivos

	def _asegurar_servidor_adb(self) -> None:
		"""Arranca el servidor de adb y, si no puede, lo dice (antes fallaba en silencio).

		Justo después de arrancar, el primer «adb devices» puede recibir
		«connection reset»: se espera a que el servidor responda a «adb version».
		"""
		resultado = self.adb.iniciar_servidor()
		texto = resultado.texto
		if not resultado.correcto or "failed to start daemon" in texto or "cannot connect" in texto:
			log.error("El servidor de adb no arrancó (código %s): %s", resultado.codigo, texto[-500:])
			raise ErrorAdb(
				_("El servidor de adb no ha podido arrancar: {detalle}\n\nSi tiene abierto otro programa que use adb (Android Studio, otro instalador), ciérrelo y pulse F5.").format(
					detalle=texto.strip().splitlines()[-1] if texto.strip() else _("sin detalles")
				)
			)
		import time

		for _intento in range(10):
			if self.adb.version():
				prueba = self.procesos.ejecutar([str(self.adb.ruta), "devices"], tiempo=15)
				if prueba.correcto and "List of devices" in prueba.salida:
					return
			time.sleep(0.5)
		log.warning("El servidor de adb tarda en responder; se sigue igualmente.")

	# ── Diagnóstico de solo lectura ─────────────────────────────────────────

	def diagnostico(self, dispositivos: list[Dispositivo] | None = None) -> str:
		"""Informe de solo lectura: Windows, herramientas, USB, teléfonos y su compatibilidad."""
		lineas = [_("DIAGNÓSTICO (solo lectura: no se ha escrito nada en ningún teléfono)"), ""]
		lineas.append(_("Windows: {v} ({arq})").format(v=platform.platform(), arq=platform.machine()))
		if self.simulando:
			lineas.append(_("MODO SIMULACIÓN ACTIVO: los datos son de un teléfono simulado."))
		if self.herramientas:
			lineas.append(self.herramientas.descripcion())
			lineas.append(_("adb: {v}").format(v=self.adb.version() if self.adb else "?"))
			lineas.append(_("fastboot: {v}").format(v=self.fastboot.version() if self.fastboot else "?"))
		elif not self.simulando:
			lineas.append(_("No hay Platform-Tools: use Herramientas, Descargar o actualizar adb y fastboot."))
		lineas.append(_("Clave ADB propia de la aplicación: {v}").format(v=_("sí") if claves_adb.existe() else _("no")))
		if not self.simulando:
			lineas.extend(["", _("Interfaces USB de teléfonos vistas por Windows:")])
			interfaces = pnp.inventario(self.procesos)
			if interfaces:
				lineas.extend(f"- {i.descripcion()}" for i in interfaces)
			else:
				lineas.append(_("- Ninguna. Compruebe el cable (de datos, no solo de carga) y el puerto USB."))
		dispositivos = dispositivos if dispositivos is not None else self.detectar()
		lineas.extend(["", _("Teléfonos detectados: {n}").format(n=len(dispositivos))])
		for dispositivo in dispositivos:
			lineas.extend(["", self.describir(dispositivo)])
		return sanear("\n".join(lineas), [d.serial for d in dispositivos])

	def describir(self, dispositivo: Dispositivo) -> str:
		"""Ficha completa de un teléfono, con el veredicto de compatibilidad."""
		lineas = [dispositivo.nombre_visible, _("Serial: {s}").format(s=dispositivo.serial), _("Modo: {m}").format(m=dispositivo.modo.descripcion)]
		if dispositivo.transporte != "usb":
			lineas.append(_("Conexión: {t}. Solo se aceptan teléfonos conectados por cable USB para instalar.").format(t=dispositivo.transporte))
		if dispositivo.version_android:
			lineas.append(_("Android: {v}, parche {p}").format(v=dispositivo.version_android, p=dispositivo.propiedades.get("ro.build.version.security_patch", "?")))
		if dispositivo.propiedades.get("ro.build.display.id"):
			lineas.append(_("Compilación: {v}").format(v=dispositivo.propiedades["ro.build.display.id"]))
		if dispositivo.propiedades.get("gsm.version.baseband"):
			lineas.append(_("Banda base: {v}").format(v=dispositivo.propiedades["gsm.version.baseband"]))
		desbloqueado = {True: _("sí"), False: _("no"), None: _("desconocido")}[dispositivo.desbloqueado]
		lineas.append(_("Bootloader desbloqueado: {v}").format(v=desbloqueado))
		if dispositivo.ranura:
			lineas.append(_("Ranura activa: {v}").format(v=dispositivo.ranura))
		if dispositivo.bateria is not None:
			lineas.append(_("Batería: {v} %").format(v=dispositivo.bateria))
		if dispositivo.recovery:
			lineas.append(_("Recovery: {v}").format(v=dispositivo.recovery))
		lineas.extend(dispositivo.avisos)
		perfil = self.perfil_de(dispositivo)
		if perfil is None:
			lineas.append(_("Compatibilidad: no hay ningún perfil para este teléfono en el catálogo."))
		else:
			coincide, motivo = perfil.coincide_con(dispositivo)
			soportado, motivo_soporte = perfil.soportado
			lineas.append(_("Perfil: {nombre} ({estado}).").format(nombre=perfil.nombre_completo, estado=perfil.cualificacion.descripcion))
			lineas.append(_("Identidad: {m}").format(m=motivo))
			lineas.append(_("Instalación: {m}").format(m=motivo_soporte if soportado else _("no compatible: {m}").format(m=motivo_soporte)))
			if perfil.firmware_android:
				lineas.append(_("Requisito de firmware: Android {v} del fabricante.").format(v=perfil.firmware_android))
		return "\n".join(lineas)

	def perfil_de(self, dispositivo: Dispositivo) -> PerfilDispositivo | None:
		return catalogo.cargar_perfil(dispositivo.codename) if dispositivo.codename else None

	def compatibilidad_corta(self, dispositivo: Dispositivo) -> str:
		perfil = self.perfil_de(dispositivo)
		if perfil is None:
			return _("sin perfil") if dispositivo.codename else _("sin identificar")
		coincide, _motivo = perfil.coincide_con(dispositivo)
		soportado, _m = perfil.soportado
		if coincide is False:
			return _("no coincide")
		if not soportado:
			return _("no compatible")
		return _("revisado") if perfil.es_revisado else _("documentado")

	# ── Catálogo ────────────────────────────────────────────────────────────

	def consultar_catalogo(self, codename: str, al_avanzar: Callable[[str], None] | None = None) -> ResultadoCatalogo:
		return catalogo.consultar(codename, al_avanzar)

	# ── Preparación de una instalación ──────────────────────────────────────

	def plan(self, perfil: PerfilDispositivo, dispositivo: Dispositivo, seleccion: Seleccion) -> Plan:
		return construir_plan(perfil, dispositivo, seleccion)

	def preparar_recursos(
		self,
		perfil: PerfilDispositivo,
		seleccion: Seleccion,
		al_avanzar: Callable[[str, int | None], None],
		cancelacion=None,
	) -> Recursos:
		"""Descarga, verifica, extrae y genera todo lo que necesita el plan ANTES de borrar nada."""
		rutas: dict[str, Path] = {}
		verificados: dict[str, bool] = {}
		codename = perfil.codename
		pendientes: list[tuple[str, Artefacto]] = [("rom", seleccion.rom.artefacto("rom"))]
		for particion in perfil.particiones_previas:
			artefacto = seleccion.rom.artefacto(particion)
			if artefacto:
				pendientes.append((particion, artefacto))
		if perfil.ficha.get("is_ab_rdap") and seleccion.rom.artefacto("super_empty"):
			pendientes.append(("super_empty", seleccion.rom.artefacto("super_empty")))
		if seleccion.recovery is not None and seleccion.recovery.artefacto:
			pendientes.append(("recovery_elegido", seleccion.recovery.artefacto))
		for complemento in seleccion.complementos:
			if complemento.artefacto:
				pendientes.append((f"complemento:{complemento.id}", complemento.artefacto))
		for nombre, artefacto in pendientes:
			if artefacto is None:
				continue
			if self.simulando:
				ruta = artefactos.carpeta_de(codename) / f"simulado-{artefacto.nombre}"
				ruta.write_bytes(b"simulado")
				rutas[nombre], verificados[nombre] = ruta, True
				continue

			def progreso(hecho: int, total: int | None, n=artefacto.nombre) -> None:
				al_avanzar(_("Descargando {n}").format(n=n), int(hecho * 100 / total) if total else None)

			al_avanzar(_("Descargando {n}").format(n=artefacto.nombre), 0)
			ruta = artefactos.descargar(artefacto, codename, progreso, cancelacion)
			al_avanzar(_("Comprobando la integridad de {n}").format(n=artefacto.nombre), None)
			verificacion = artefactos.verificar(ruta, artefacto)
			al_avanzar(verificacion.mensaje, None)
			if artefacto.contenido_zip:
				imagen = ruta.with_suffix(".img") if ruta.suffix.lower() == ".zip" else ruta.with_name(ruta.name + ".img")
				ruta = artefactos.extraer_imagen(ruta, imagen, artefacto.contenido_zip)
				al_avanzar(_("Imagen extraída del ZIP: {n}").format(n=ruta.name), None)
			if nombre == "rom":
				valido, motivo = artefactos.comprobar_rom(ruta, codename, perfil.revisado.get("alias_codename", []))
				al_avanzar(motivo, None)
				if valido is False:
					raise PermissionError(motivo)
			rutas[nombre] = ruta
			# Sin hash publicado solo se acepta si la persona lo aceptó expresamente en el asistente.
			verificados[nombre] = verificacion.correcto or (verificacion.algoritmo is None and seleccion.aceptar_no_cualificado)
			if not verificados[nombre]:
				raise PermissionError(verificacion.mensaje)
		if seleccion.paquete_accesible:
			clave = claves_adb.clave_publica() if seleccion.autorizar_pc else None
			if seleccion.autorizar_pc and not clave:
				if self.simulando:
					clave = "QAAAAFAKEKEYFORSIMULATION=="
				else:
					raise PermissionError(_("No hay clave ADB propia para autorizar el PC. Compruebe las herramientas."))
			destino = artefactos.carpeta_de(codename) / "primer_arranque_accesible.zip"
			paquete.generar_zip(paquete.OpcionesPaquete(idioma=seleccion.idioma, autorizar_pc=seleccion.autorizar_pc, clave_publica=clave), destino)
			rutas["paquete_accesible"], verificados["paquete_accesible"] = destino, True
			al_avanzar(_("Paquete «Primer arranque accesible» generado."), None)
		return Recursos(rutas=rutas, verificados=verificados)

	def crear_ejecutor(self, plan: Plan, perfil: PerfilDispositivo, dispositivo: Dispositivo, seleccion: Seleccion, recursos: Recursos, interfaz: InterfazMotor) -> Ejecutor:
		return Ejecutor(plan, perfil, dispositivo, seleccion, recursos, self.inventario(), self.adb, self.fastboot, interfaz, samloader=self.samloader())

	def cerrar(self) -> None:
		"""Se llama SIEMPRE al cerrar la aplicación (también antes de actualizarla).

		Detiene el servidor de adb y cualquier adb, fastboot o samloader que se
		ejecute desde las carpetas de esta instalación (ver app/core/procesos_propios.py).
		"""
		if self.simulando:
			return
		from app.core import procesos_propios

		ruta_adb = self.herramientas.adb if self.herramientas is not None else None
		try:
			procesos_propios.detener([paths.ruta_binarios(), paths.ruta_herramientas()], ruta_adb, claves_adb.entorno_adb(self._puerto()))
		except Exception:  # noqa: BLE001 - cerrar nunca debe fallar por esto
			log.warning("No se pudieron cerrar las herramientas al salir", exc_info=True)

	def datos_desbloqueo(self, dispositivo: Dispositivo, avisar: Callable[[str, int | None], None]) -> str:
		"""``fastboot oem get_unlock_data`` unido en una línea, como lo pide la web de Motorola.

		Si el teléfono está en Android con la depuración autorizada, se reinicia
		antes al bootloader (solo un reinicio; no se escribe nada).
		"""
		import time as _time

		serial = dispositivo.serial
		if dispositivo.modo == Modo.ANDROID:
			avisar(_("Reiniciando el teléfono al modo fastboot..."), None)
			self.adb.reiniciar(serial, "bootloader")
			for _intento in range(60):
				if any(e.serial == serial for e in self.fastboot.dispositivos()):
					break
				_time.sleep(1)
		if not any(e.serial == serial for e in self.fastboot.dispositivos()):
			raise RuntimeError(_("El teléfono no está en modo fastboot. Apáguelo y enciéndalo con la combinación del bootloader, y vuelva a pulsar el botón."))
		avisar(_("Leyendo los datos de desbloqueo..."), None)
		texto = self.fastboot.informacion(serial, ("oem", "get_unlock_data"))
		lineas = [linea.strip() for linea in texto.splitlines() if linea.strip() and "OKAY" not in linea and "Finished" not in linea and "Unlock data" not in linea]
		return "".join(lineas)

	def samloader(self):
		"""samloader-rs (Samsung, modo Download) si está en data/bin/samloader; ``None`` si no."""
		if self.simulador is not None:
			return self.simulador.samloader
		from app.transportes import samloader

		ruta = samloader.localizar(paths.ruta_recursos() / "bin")
		return samloader.Samloader(ruta, self.procesos) if ruta else None

	# ── Copias de seguridad ─────────────────────────────────────────────────

	CARPETAS_COPIA = ("DCIM", "Pictures", "Documents", "Download", "Music", "Movies", "Recordings", "WhatsApp/Media")

	def copiar_almacenamiento(self, dispositivo: Dispositivo, carpetas: list[str], al_avanzar: Callable[[str], None]) -> Path:
		"""Copia carpetas del almacenamiento compartido al PC con ``adb pull``.

		No es una copia completa de Android: no incluye datos privados de las
		aplicaciones ni mensajes. Se dice siempre en la interfaz.
		"""
		import time as _time

		destino = paths.ruta_copias() / f"{dispositivo.codename or 'telefono'}-{_time.strftime('%Y%m%d-%H%M%S')}"
		destino.mkdir(parents=True, exist_ok=True)
		for carpeta in carpetas:
			al_avanzar(_("Copiando {c}...").format(c=carpeta))
			resultado = self.adb.recibir(dispositivo.serial, f"/sdcard/{carpeta}", destino)
			al_avanzar(_("{c}: {r}").format(c=carpeta, r=_("copiada") if resultado.correcto else _("no se pudo copiar (puede que no exista)")))
		return destino
