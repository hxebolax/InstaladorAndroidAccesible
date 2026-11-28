"""GrapheneOS: firma SSHSIG, intérprete de script.txt e instalación completa en el simulador.

Los ``script.txt`` de tests/datos son los reales de tokay (Pixel 9) y frankel
(Pixel 10) de la versión 2026111800, descargados el 28-11-2026.
"""

from __future__ import annotations

import time
import zipfile
from pathlib import Path

import pytest

from app.catalogo import catalogo, firma_sshsig
from app.catalogo.modelos import Artefacto, Cualificacion, OpcionRom
from app.catalogo.proveedores import grapheneos as proveedor
from app.dispositivos.inventario import Inventario
from app.motor import grapheneos as gos
from app.motor.ejecutor import Ejecutor, Recursos
from app.motor.pasos import EstadoPaso
from app.motor.planificador import Seleccion, construir_plan
from app.motor.simulador import EstadoSimulado, InterfazSimulada, TelefonoSimulado
from app.transportes.fastboot import normalizar_desbloqueo

DATOS = Path(__file__).parent / "datos"


def test_script_real_de_tokay_y_frankel():
	for codename in ("tokay", "frankel"):
		ordenes = gos.analizar((DATOS / f"grapheneos_{codename}_script.txt").read_text(encoding="utf-8"), codename)
		verbos = [o.verbo for o in ordenes]
		assert verbos[0] == "check-var" and "check-requirements" in verbos
		assert sum(1 for o in ordenes if o.verbo == "flash" and o.argumentos[0] == "super") == 17
	frankel = gos.analizar((DATOS / "grapheneos_frankel_script.txt").read_text(encoding="utf-8"), "frankel")
	assert not any(o.verbo == "erase" and o.argumentos[0] == "fips" for o in frankel)


@pytest.mark.parametrize(
	"linea",
	["flash persist evil.img", "erase modemst1", "run-cmd oem unlock", "flash boot ../../x.img", "fastboot -w", "check-var product fajita"],
)
def test_script_rechaza_lo_que_no_esta_en_la_lista(linea):
	texto = (DATOS / "grapheneos_tokay_script.txt").read_text(encoding="utf-8") + linea + "\n"
	with pytest.raises(gos.ScriptNoAdmitido):
		gos.analizar(texto, "tokay")


def test_script_de_otro_telefono_se_rechaza():
	with pytest.raises(gos.ScriptNoAdmitido):
		gos.analizar((DATOS / "grapheneos_frankel_script.txt").read_text(encoding="utf-8"), "tokay")


def test_firma_sshsig_valida_y_manipulada(tmp_path):
	from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

	archivo = tmp_path / "x-install-1.zip"
	archivo.write_bytes(b"contenido de prueba" * 1000)
	clave = Ed25519PrivateKey.generate()
	firma, publica = firma_sshsig.firmar_para_pruebas(archivo, clave)
	assert firma_sshsig.verificar(archivo, firma, clave_b64=publica).startswith("SHA256:")
	archivo.write_bytes(b"otro contenido")
	with pytest.raises(firma_sshsig.FirmaInvalida):
		firma_sshsig.verificar(archivo, firma, clave_b64=publica)
	with pytest.raises(firma_sshsig.FirmaInvalida):
		firma_sshsig.verificar(archivo, firma)  # la clave oficial no es la de prueba


def test_huella_de_la_clave_oficial():
	assert firma_sshsig.huella(firma_sshsig.CLAVE_GRAPHENEOS) == "SHA256:AhgHif0mei+9aNyKLfMZBh2yptHdw/aN7Tlh/j2eFwM"


def test_canal_de_grapheneos():
	assert proveedor.analizar_canal("2026111800 1794968526 tokay stable\n", "tokay") == ("2026111800", "2026-11-18")
	with pytest.raises(Exception):
		proveedor.analizar_canal("2026111800 1794968526 frankel stable", "tokay")


@pytest.mark.parametrize(
	("orden", "esperado"),
	[
		("fastboot flashing unlock", ["flashing", "unlock"]),
		("oem unlock", ["oem", "unlock"]),
		("oem unlock 0xABC123", ["oem", "unlock", "0xABC123"]),
		("fastboot oem nubia_unlock NUBIA_NX669J", ["oem", "nubia_unlock", "NUBIA_NX669J"]),
		("fastboot flashing unlock; reboot", None),
		("fastboot oem setenv lock 0\nfastboot flashing unlock", None),
		("flashing unlock_critical", None),
	],
)
def test_ordenes_de_desbloqueo(orden, esperado):
	assert normalizar_desbloqueo(orden) == esperado


class RelojFalso:
	def __init__(self) -> None:
		self.ahora = 0.0

	def __call__(self) -> float:
		return self.ahora

	def dormir(self, segundos: float) -> None:
		self.ahora += segundos
		time.sleep(0.002)


def _zip_grapheneos(tmp_path: Path) -> Path:
	script = (DATOS / "grapheneos_tokay_script.txt").read_text(encoding="utf-8")
	ruta = tmp_path / "tokay-install-2026111800.zip"
	with zipfile.ZipFile(ruta, "w") as archivo:
		carpeta = "tokay-install-2026111800/"
		archivo.writestr(carpeta + "script.txt", script)
		archivo.writestr(carpeta + "android-info.txt", (DATOS / "grapheneos_tokay_android-info.txt").read_text(encoding="utf-8"))
		archivo.writestr(carpeta + "android-info.zip", b"PK")
		for imagen in sorted({o.argumentos[1] for o in gos.analizar(script, "tokay") if o.verbo == "flash"}):
			archivo.writestr(carpeta + imagen, b"img")
	return ruta


@pytest.mark.parametrize("rebloquear", [True, False])
def test_instalacion_completa_de_grapheneos_en_un_pixel_9(tmp_path, rebloquear):
	telefono = TelefonoSimulado(EstadoSimulado(codename="tokay", modelo="Pixel 9", sistema="Android de Google"))
	inventario = Inventario(telefono.adb, telefono.fastboot)
	dispositivo = inventario.enumerar()[0]
	perfil = catalogo.cargar_perfil("tokay")
	zip_ruta = _zip_grapheneos(tmp_path)
	rom = OpcionRom(
		id="grapheneos-tokay-2026111800", proyecto="GrapheneOS", codename="tokay", version="2026111800", android="?", fecha="2026-11-18",
		parche=None, canal="stable", artefactos=[Artefacto(zip_ruta.name, "https://releases.grapheneos.org/x", "rom", firma_url="https://x/s", firma_tipo="sshsig-grapheneos")],
		receta="grapheneos_fastboot", cualificacion=Cualificacion.DOCUMENTADA, incluye_lector=True,
	)
	seleccion = Seleccion(rom=rom, recovery=None, complementos=[], ruta="grapheneos_fastboot", paquete_accesible=False, rebloquear=rebloquear)
	plan = construir_plan(perfil, dispositivo, seleccion)
	assert plan.ejecutable, plan.bloqueos
	assert any("inglés" in a for a in plan.advertencias)
	reloj = RelojFalso()
	interfaz = InterfazSimulada(telefono)
	interfaz.base._respuestas = ["hecho"] * 5
	ejecutor = Ejecutor(plan, perfil, dispositivo, seleccion, Recursos({"rom": zip_ruta}, {"rom": True}), inventario, telefono.adb, telefono.fastboot, interfaz, reloj=reloj, dormir=reloj.dormir)
	estado = ejecutor.ejecutar()
	fallidos = [(p.titulo, p.estado, p.evidencia) for p in ejecutor.sesion.pasos if p.estado not in (EstadoPaso.HECHO, EstadoPaso.OMITIDO)]
	assert estado == "completada", fallidos
	assert telefono.estado.sistema == "GrapheneOS"
	assert telefono.estado.desbloqueado is (not rebloquear)
	ordenes = telefono.estado.ordenes_fastboot
	assert "erase avb_custom_key" in ordenes and "oem uart disable" in ordenes
	assert ordenes[-1].startswith("flash super")
	assert any(g.accion == "talkback" for g in interfaz.guias)
