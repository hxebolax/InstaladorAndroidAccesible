"""Instalación completa contra el teléfono simulado (sin ningún móvil real).

Cubre la ruta oficial con Lineage Recovery (botones guiados), la ruta
automatizada con TWRP temporal, el bloqueo por modelo equivocado y la parada
ante un resultado desconocido.
"""

from __future__ import annotations

import time

import pytest

from app.catalogo import catalogo
from app.catalogo.modelos import Artefacto, Cualificacion, OpcionRecovery, OpcionRom, PaqueteComplemento
from app.dispositivos.inventario import Inventario
from app.motor.ejecutor import Ejecutor, Recursos
from app.motor.pasos import EstadoPaso
from app.motor.planificador import Seleccion, construir_plan
from app.motor.simulador import EstadoSimulado, InterfazSimulada, TelefonoSimulado


class RelojFalso:
	"""Reloj que avanza al «dormir»: las esperas de minutos duran milisegundos."""

	def __init__(self) -> None:
		self.ahora = 0.0

	def __call__(self) -> float:
		return self.ahora

	def dormir(self, segundos: float) -> None:
		self.ahora += segundos
		time.sleep(0.002)


def _rom(tmp_path) -> OpcionRom:
	return OpcionRom(
		id="lineageos-enchilada-prueba",
		proyecto="LineageOS",
		codename="enchilada",
		version="22.2",
		android="15",
		fecha="2026-11-25",
		parche="2026-11-01",
		canal="nightly",
		artefactos=[
			Artefacto("lineage-22.2-20261125-nightly-enchilada-signed.zip", "https://x.invalid/rom.zip", "rom", sha256="0" * 64),
			Artefacto("boot.img", "https://x.invalid/boot.img", "boot", sha256="1" * 64),
			Artefacto("dtbo.img", "https://x.invalid/dtbo.img", "dtbo", sha256="2" * 64),
		],
		receta="lineage_recovery",
		cualificacion=Cualificacion.REVISADA,
		recovery_propio="boot",
	)


def _gapps() -> PaqueteComplemento:
	return PaqueteComplemento(
		id="mtg-15", familia="mindthegapps", nombre="MindTheGapps", variante="15", android="15", arquitectura="arm64",
		artefacto=Artefacto("MindTheGapps-15.0.0-arm64.zip", "https://x.invalid/g.zip", "gapps", sha256="3" * 64),
		incluye_lector=True, incluye_voz=True,
	)


def _preparar(tmp_path, ruta: str, estado: EstadoSimulado | None = None, complementos=None, paquete_accesible=True):
	telefono = TelefonoSimulado(estado)
	inventario = Inventario(telefono.adb, telefono.fastboot)
	dispositivo = next(d for d in inventario.enumerar())
	perfil = catalogo.cargar_perfil("enchilada")
	rom = _rom(tmp_path)
	if ruta == "twrp_temporal":
		recovery = OpcionRecovery("twrp-x", "twrp", "TWRP", "3.7.0_11-0", "enchilada", Artefacto("twrp-3.7.0_11-0-enchilada.img", "https://x.invalid/t.img", "recovery", sha256="4" * 64), "arranque_temporal", True, Cualificacion.DOCUMENTADA)
	else:
		recovery = OpcionRecovery("rec", "lineage", "Lineage Recovery", "22.2", "enchilada", rom.artefacto("boot"), "flashear_boot", False, Cualificacion.REVISADA)
	complementos = [_gapps()] if complementos is None else complementos
	seleccion = Seleccion(rom=rom, recovery=recovery, complementos=complementos, ruta=ruta, paquete_accesible=paquete_accesible)
	plan = construir_plan(perfil, dispositivo, seleccion)
	rutas = {}
	for nombre, archivo in [("rom", "lineage-rom.zip"), ("dtbo", "dtbo.img"), ("recovery_elegido", recovery.artefacto.nombre), ("paquete_accesible", "primer_arranque_accesible.zip")] + [
		(f"complemento:{c.id}", c.artefacto.nombre) for c in complementos
	]:
		ruta_archivo = tmp_path / archivo
		ruta_archivo.write_bytes(b"x")
		rutas[nombre] = ruta_archivo
	recursos = Recursos(rutas=rutas, verificados=dict.fromkeys(rutas, True))
	reloj = RelojFalso()
	interfaz = InterfazSimulada(telefono)
	ejecutor = Ejecutor(plan, perfil, dispositivo, seleccion, recursos, inventario, telefono.adb, telefono.fastboot, interfaz, reloj=reloj, dormir=reloj.dormir)
	return telefono, plan, ejecutor, interfaz


def test_ruta_oficial_completa_desde_android_bloqueado(tmp_path):
	telefono, plan, ejecutor, interfaz = _preparar(tmp_path, "lineage_recovery")
	assert plan.ejecutable, plan.bloqueos
	estado = ejecutor.ejecutar()
	pasos = {p.titulo: p for p in ejecutor.sesion.pasos}
	fallidos = [(p.titulo, p.estado, p.evidencia) for p in ejecutor.sesion.pasos if p.estado not in (EstadoPaso.HECHO, EstadoPaso.OMITIDO)]
	assert estado == "completada", fallidos
	assert telefono.estado.desbloqueado
	assert telefono.estado.datos_borrados
	assert telefono.estado.instalados == ["rom", "gapps", "accesible"]
	assert telefono.estado.settings["secure/enabled_accessibility_services"].endswith("TalkBackService")
	assert ejecutor.informe_accesibilidad.talkback_activo
	assert any("Data wipe complete" in p.evidencia for p in pasos.values())
	assert ejecutor.sesion.ruta.is_file()


def test_ruta_twrp_temporal_casi_sin_botones(tmp_path):
	estado = EstadoSimulado(desbloqueado=True, modo="bootloader", autorizado=False)
	telefono, plan, ejecutor, interfaz = _preparar(tmp_path, "twrp_temporal", estado)
	assert plan.ejecutable, plan.bloqueos
	resultado = ejecutor.ejecutar()
	fallidos = [(p.titulo, p.estado, p.evidencia) for p in ejecutor.sesion.pasos if p.estado not in (EstadoPaso.HECHO, EstadoPaso.OMITIDO)]
	assert resultado == "completada", fallidos
	assert telefono.estado.instalados[0] == "rom"
	assert any("ranura" in p.evidencia.lower() for p in ejecutor.sesion.pasos)
	# Ninguna guía de botones en toda la ruta TWRP.
	assert [g.accion for g in interfaz.guias] == []


def test_servidor_adb_de_otro_programa_se_reinicia_en_el_primer_arranque(tmp_path):
	"""Caso real del 28-11-2026: el servidor de adb no ofrecía la clave de la aplicación."""
	estado = EstadoSimulado(desbloqueado=True, modo="bootloader", autorizado=False, servidor_sin_clave=True)
	telefono, plan, ejecutor, _interfaz = _preparar(tmp_path, "twrp_temporal", estado)
	resultado = ejecutor.ejecutar()
	fallidos = [(p.titulo, p.estado, p.evidencia) for p in ejecutor.sesion.pasos if p.estado not in (EstadoPaso.HECHO, EstadoPaso.OMITIDO)]
	assert resultado == "completada", fallidos
	assert telefono.estado.servidor_sin_clave is False
	assert ejecutor.informe_accesibilidad.talkback_activo


def test_modelo_equivocado_bloquea_el_plan(tmp_path):
	estado = EstadoSimulado(codename="fajita", modelo="ONEPLUS A6013")
	_telefono, plan, ejecutor, _interfaz = _preparar(tmp_path, "lineage_recovery", estado)
	assert not plan.ejecutable
	assert any("fajita" in b or "A6013" in b for b in plan.bloqueos)
	assert ejecutor.ejecutar() == "bloqueada"


def test_sin_lector_avisa(tmp_path):
	_telefono, plan, _ejecutor, _interfaz = _preparar(tmp_path, "lineage_recovery", complementos=[])
	assert any("lector de pantalla" in a for a in plan.advertencias)


def test_resultado_desconocido_no_se_repite(tmp_path):
	telefono, plan, ejecutor, _interfaz = _preparar(tmp_path, "lineage_recovery")
	indice = next(i for i, p in enumerate(plan.pasos) if p.operacion == "sideload")
	for paso in plan.pasos[:indice]:
		paso.estado = EstadoPaso.HECHO
	plan.pasos[indice].estado = EstadoPaso.DESCONOCIDO
	ejecutor.sesion.indice = indice
	assert ejecutor.ejecutar() == "resultado_desconocido"
	assert telefono.estado.instalados == []


def test_mezclar_microg_y_gapps_bloquea(tmp_path):
	microg = PaqueteComplemento(id="mg", familia="microg", nombre="microG", variante="x", android="15", arquitectura="arm64", artefacto=Artefacto("m.zip", "https://x.invalid/m.zip", "addon", sha256="5" * 64))
	_t, plan, _e, _i = _preparar(tmp_path, "lineage_recovery", complementos=[_gapps(), microg])
	assert any("microG" in b for b in plan.bloqueos)


@pytest.mark.parametrize("ruta", ["lineage_recovery", "twrp_temporal"])
def test_plan_describe_cada_paso(tmp_path, ruta):
	_t, plan, _e, _i = _preparar(tmp_path, ruta)
	texto = plan.texto()
	assert "BORRA" in texto
	assert all(p.titulo and p.explicacion for p in plan.pasos)


def test_twrp_en_sideload_tras_un_cierre_reinicia_por_adb(tmp_path):
	"""Caso real: TWRP se reinició y retomó «sideload»; «twrp reboot» no sirve sin shell."""
	estado = EstadoSimulado(desbloqueado=True, modo="sideload", recovery_temporal="twrp", autorizado=False)
	telefono, plan, ejecutor, _interfaz = _preparar(tmp_path, "twrp_temporal", estado)
	paso = next(p for p in plan.pasos if p.operacion == "twrp_reiniciar" and p.parametros.get("modo") == "bootloader")
	resultado = ejecutor._op_twrp_reiniciar(paso)
	assert resultado.estado == EstadoPaso.HECHO, resultado.evidencia
	assert telefono.estado.modo == "bootloader"
	assert "sideload" in resultado.evidencia


def test_twrp_reiniciar_no_da_por_hecho_si_no_llega(tmp_path, monkeypatch):
	estado = EstadoSimulado(desbloqueado=True, modo="recovery", recovery_temporal="twrp")
	telefono, plan, ejecutor, _interfaz = _preparar(tmp_path, "twrp_temporal", estado)
	# El teléfono no hace caso a ninguna orden de reinicio.
	monkeypatch.setattr(telefono, "reiniciar_a", lambda modo: None)
	paso = next(p for p in plan.pasos if p.operacion == "twrp_reiniciar" and p.parametros.get("modo") == "bootloader")
	assert ejecutor._op_twrp_reiniciar(paso).estado == EstadoPaso.FALLIDO


def test_twrp_con_la_cola_atascada_se_vacia_y_reinicia(tmp_path):
	"""Caso real del 28-11-2026: tras un cierre de TWRP, su cola tenía «sideload» y
	«reboot bootloader»; el reinicio no llegaba nunca. Hay que vaciar la cola."""
	estado = EstadoSimulado(desbloqueado=True, modo="recovery", recovery_temporal="twrp", cola_twrp_atascada=True)
	telefono, plan, ejecutor, _interfaz = _preparar(tmp_path, "twrp_temporal", estado)
	paso = next(p for p in plan.pasos if p.operacion == "twrp_reiniciar" and p.parametros.get("modo") == "bootloader")
	resultado = ejecutor._op_twrp_reiniciar(paso)
	assert resultado.estado == EstadoPaso.HECHO, resultado.evidencia
	assert telefono.estado.modo == "bootloader"
	assert "cola" in resultado.evidencia


def test_tras_instalar_con_twrp_se_vacia_su_cola(tmp_path):
	estado = EstadoSimulado(desbloqueado=True, modo="bootloader", autorizado=False)
	telefono, plan, ejecutor, _interfaz = _preparar(tmp_path, "twrp_temporal", estado)
	ordenes = []
	original = telefono.adb.shell_interno
	telefono.adb.shell_interno = lambda serial, orden, tiempo=60: (ordenes.append(orden), original(serial, orden, tiempo))[1]
	assert ejecutor.ejecutar() == "completada"
	assert any("openrecoveryscript" in o for o in ordenes)


def test_reanudar_una_instalacion_guardada_sin_volver_a_formatear(tmp_path, monkeypatch):
	"""Lo que pasó el 28-11-2026: fallo tras instalar la ROM; hay que seguir desde ahí."""
	from app.motor.ejecutor import SeleccionReanudada, Sesion, preparar_reanudacion

	estado = EstadoSimulado(desbloqueado=True, modo="bootloader", autorizado=False)
	telefono, plan, ejecutor, interfaz = _preparar(tmp_path, "twrp_temporal", estado)
	for nombre, ruta in ejecutor.recursos.rutas.items():
		ruta.with_name(ruta.name + ".verificado.json").write_text('{"correcto": true}', encoding="utf-8")
	# Tras instalar la ROM, TWRP se queda con la cola atascada y no se deja reiniciar ni con adb.
	original = ejecutor._vaciar_cola_twrp
	monkeypatch.setattr(ejecutor, "_vaciar_cola_twrp", lambda: False)
	original_sideload = ejecutor._op_twrp_sideload

	def sideload_y_atasco(paso):
		resultado = original_sideload(paso)
		if paso.parametros.get("artefacto") == "rom":
			telefono.estado.cola_twrp_atascada = True
		return resultado

	monkeypatch.setattr(ejecutor, "_op_twrp_sideload", sideload_y_atasco)
	assert ejecutor.ejecutar() in ("fallida", "detenida")
	guardada = Sesion.cargar(ejecutor.sesion.ruta)
	assert guardada.reanudable and guardada.paso_pendiente().operacion == "twrp_reiniciar"
	assert guardada.opciones.get("ruta") == "twrp_temporal" and "rom" in guardada.recursos
	formateos = sum(1 for p in guardada.pasos if p.operacion == "twrp_formatear" and p.estado == EstadoPaso.HECHO)
	# Se reanuda con el motor corregido (vacía la cola).
	recursos, problemas = preparar_reanudacion(guardada)
	assert not problemas, problemas
	from app.dispositivos.inventario import Inventario
	from app.motor.ejecutor import Ejecutor

	segundo = Ejecutor(plan, ejecutor.perfil, ejecutor.dispositivo, SeleccionReanudada(guardada.opciones), recursos, Inventario(telefono.adb, telefono.fastboot), telefono.adb, telefono.fastboot, interfaz, sesion=guardada, reloj=ejecutor._reloj, dormir=ejecutor._dormir)
	assert segundo.ejecutar() == "completada", [(p.titulo, p.estado, p.evidencia) for p in guardada.pasos if p.estado != EstadoPaso.HECHO]
	assert sum(1 for p in guardada.pasos if p.operacion == "twrp_formatear" and p.estado == EstadoPaso.HECHO) == formateos == 1
	assert telefono.estado.instalados.count("rom") == 1, "la ROM no se vuelve a instalar"


def test_reanudar_no_repite_solo_un_paso_desconocido(tmp_path):
	from app.motor.ejecutor import Sesion, preparar_reanudacion
	from app.motor.pasos import EstadoPaso as E

	_telefono, plan, ejecutor, _interfaz = _preparar(tmp_path, "twrp_temporal", EstadoSimulado(desbloqueado=True, modo="bootloader"))
	sesion = ejecutor.sesion
	for nombre, ruta in ejecutor.recursos.rutas.items():
		ruta.with_name(ruta.name + ".verificado.json").write_text('{"correcto": true}', encoding="utf-8")
	escritura = next(i for i, p in enumerate(sesion.pasos) if p.operacion == "twrp_sideload")
	sesion.indice = escritura
	sesion.pasos[escritura].estado = E.DESCONOCIDO
	sesion.estado = "resultado_desconocido"
	sesion.guardar()
	_recursos, problemas = preparar_reanudacion(Sesion.cargar(sesion.ruta))
	assert problemas and "desconocido" in problemas[0]
	cargada = Sesion.cargar(sesion.ruta)
	_recursos, problemas = preparar_reanudacion(cargada, "hecho")
	assert not problemas and cargada.indice == escritura + 1
