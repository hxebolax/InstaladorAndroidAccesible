"""Samsung: modo Download con samloader-rs (simulado; sin probar en un Samsung real)."""

from __future__ import annotations

import time

import pytest

from app.catalogo import catalogo
from app.catalogo.modelos import Artefacto, Cualificacion, OpcionRecovery, OpcionRom
from app.dispositivos.inventario import Inventario
from app.motor.ejecutor import Ejecutor, Recursos
from app.motor.pasos import EstadoPaso
from app.motor.planificador import Seleccion, construir_plan
from app.motor.simulador import EstadoSimulado, InterfazSimulada, TelefonoSimulado
from app.transportes import samloader
from app.transportes.proceso import ResultadoProceso


class RelojFalso:
	def __init__(self) -> None:
		self.ahora = 0.0

	def __call__(self) -> float:
		return self.ahora

	def dormir(self, segundos: float) -> None:
		self.ahora += segundos
		time.sleep(0.001)


def _preparar(tmp_path, aceptar=True, codename="gta4xlswifi", modelo="SM-P620"):
	telefono = TelefonoSimulado(EstadoSimulado(codename=codename, modelo=modelo, sistema="One UI 6", ab=False))
	inventario = Inventario(telefono.adb, telefono.fastboot)
	dispositivo = inventario.enumerar()[0]
	perfil = catalogo.cargar_perfil(codename)
	rom = OpcionRom(
		id=f"lineageos-{codename}-x", proyecto="LineageOS", codename=codename, version="23.2", android="16", fecha="2026-11-20", parche="2026-11-01", canal="nightly",
		artefactos=[Artefacto("lineage-23.2-gta4xlswifi.zip", "https://x.invalid/l.zip", "rom", sha256="0" * 64), Artefacto("recovery.img", "https://x.invalid/r.img", "recovery", sha256="1" * 64)],
		receta="lineage_recovery", cualificacion=Cualificacion.DOCUMENTADA, recovery_propio="recovery",
	)
	recovery = OpcionRecovery(f"recovery-{rom.id}", "lineage", "Lineage Recovery", "23.2", codename, rom.artefacto("recovery"), "flashear_recovery", False, Cualificacion.DOCUMENTADA)
	seleccion = Seleccion(rom=rom, recovery=recovery, complementos=[], ruta="lineage_recovery", paquete_accesible=False, aceptar_no_cualificado=aceptar)
	plan = construir_plan(perfil, dispositivo, seleccion)
	rutas = {}
	for nombre, archivo in (("rom", "lineage-23.2-gta4xlswifi.zip"), ("recovery_elegido", "recovery.img")):
		(tmp_path / archivo).write_bytes(b"x")
		rutas[nombre] = tmp_path / archivo
	reloj = RelojFalso()
	interfaz = InterfazSimulada(telefono)
	ejecutor = Ejecutor(plan, perfil, dispositivo, seleccion, Recursos(rutas, dict.fromkeys(rutas, True)), inventario, telefono.adb, telefono.fastboot, interfaz, reloj=reloj, dormir=reloj.dormir, samloader=telefono.samloader)
	return telefono, plan, ejecutor, interfaz


def test_samsung_exige_aceptar_que_no_esta_probado(tmp_path):
	_t, plan, _e, _i = _preparar(tmp_path, aceptar=False)
	assert not plan.ejecutable
	assert any("descubiert" in b for b in plan.bloqueos)


def test_instalacion_completa_en_un_samsung_simulado(tmp_path):
	telefono, plan, ejecutor, interfaz = _preparar(tmp_path)
	assert plan.ejecutable, plan.bloqueos
	operaciones = [p.operacion for p in plan.pasos]
	assert "desbloquear" not in operaciones and "esperar_modo" not in operaciones[:6]
	assert operaciones.index("samsung_flashear_recovery") < operaciones.index("samsung_a_recovery") < operaciones.index("lineage_formatear")
	assert any("NO se ha probado" in a for a in plan.advertencias)
	# Sin el paquete accesible, Android sin autorizar no se distingue del recovery: la persona confirma el reinicio.
	respondidas = set()

	def responder():
		guia = interfaz.guias[-1] if interfaz.guias else None
		if guia is not None and guia.accion == "reiniciar_sistema" and id(guia) not in respondidas:
			respondidas.add(id(guia))
			return "hecho"  # un solo clic en «Ya lo he hecho»
		return None

	interfaz.base.respuesta_guia = responder
	estado = ejecutor.ejecutar()
	fallidos = [(p.titulo, p.estado, p.evidencia) for p in ejecutor.sesion.pasos if p.estado not in (EstadoPaso.HECHO, EstadoPaso.OMITIDO)]
	assert estado == "completada", fallidos
	assert telefono.samloader.ordenes == [["flash", "--partition", "RECOVERY", "recovery.img", "--no-reboot"]]
	assert "rom" in telefono.estado.instalados
	assert any("¡Ahora!" in a for a in interfaz.base.avisos)


def test_samsung_con_pasos_especiales_no_es_compatible():
	for codename in ("a52q",):
		soportado, motivo = catalogo.cargar_perfil(codename).soportado
		assert not soportado and "vbmeta" in motivo


def test_samloader_solo_escribe_el_recovery(tmp_path):
	class EjecutorFalso:
		def __init__(self):
			self.ordenes = []

		def ejecutar(self, argumentos, **_):
			self.ordenes.append(argumentos)
			return ResultadoProceso(argumentos, 0, salida="ok")

	falso = EjecutorFalso()
	cliente = samloader.Samloader(tmp_path / "samloader.exe", falso)
	cliente.flashear_recovery(samloader.particiones_recovery("recovery", True), tmp_path / "recovery.img")
	assert falso.ordenes[-1][1:] == ["flash", "--partition", "RECOVERY_A", str(tmp_path / "recovery.img"), "--partition", "RECOVERY_B", str(tmp_path / "recovery.img"), "--no-reboot"]
	for prohibida in ("BOOT", "EFS", "VBMETA", "PARAM"):
		with pytest.raises(PermissionError):
			cliente.flashear_recovery([prohibida], tmp_path / "x.img")


def test_datos_de_desbloqueo_de_motorola_en_una_linea(tmp_path):
	from app.core.config import Configuracion
	from app.services.controlador import Controlador

	control = Controlador(Configuracion(tmp_path / "config.json"))
	control.activar_simulacion(True)
	control.simulador.estado.modo = "bootloader"
	dispositivo = control.detectar()[0]
	datos = control.datos_desbloqueo(dispositivo, lambda *_a: None)
	assert datos and "\n" not in datos and "(bootloader)" not in datos
