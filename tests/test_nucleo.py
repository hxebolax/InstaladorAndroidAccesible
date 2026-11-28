"""Pruebas de las piezas sin interfaz: análisis de salidas, paquetes, catálogo y verificación.

Las salidas de adb, fastboot y de los proveedores reproducen los formatos
reales documentados en la investigación (28-11-2026); ninguna prueba usa red
ni un teléfono.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import zipfile
from pathlib import Path

import pytest

from app.catalogo import artefactos, catalogo
from app.catalogo.modelos import Artefacto
from app.catalogo.proveedores import comun, herramientas as prov_herramientas, roms
from app.dispositivos import pnp
from app.dispositivos.inventario import Coincidencia, comparar, correlacionar
from app.dispositivos.modelos import Dispositivo, Modo
from app.primer_arranque import paquete
from app.recovery import lineage, twrp
from app.transportes import adb, fastboot
from app.transportes.proceso import Ejecutor, _partir_lineas

# ── adb ──────────────────────────────────────────────────────────────────────


SALIDA_ADB = """List of devices attached
a1b2c3d4               device usb:1-4 product:OnePlus6 model:ONEPLUS_A6003 device:OnePlus6 transport_id:3
e5f6                   unauthorized usb:1-5 transport_id:4
192.168.1.20:5555      device product:x model:Y device:z transport_id:5
emulator-5554          offline transport_id:6
(no serial number)     recovery usb:1-6 transport_id:7

"""


def test_adb_devices_estados_y_atributos():
	entradas = adb.analizar_dispositivos(SALIDA_ADB)
	assert [e.estado for e in entradas] == ["device", "unauthorized", "device", "offline", "recovery"]
	assert entradas[0].atributos["model"] == "ONEPLUS_A6003"
	assert entradas[0].es_usb and not entradas[0].es_red
	assert entradas[2].es_red and entradas[3].es_red
	assert entradas[4].serial == "(sin-serie)"


def test_getprop_y_bateria():
	propiedades = adb.analizar_getprop("[ro.product.device]: [OnePlus6]\n[ro.build.version.release]: [11]\nbasura\n")
	assert propiedades == {"ro.product.device": "OnePlus6", "ro.build.version.release": "11"}
	assert adb.analizar_bateria("Current Battery Service state:\n  level: 76\n  AC powered: false\n")["level"] == "76"


def test_porcentaje_sideload_y_lineas_con_retorno_de_carro():
	assert adb.porcentaje_sideload("serving: 'rom.zip'  (~47%)    ") == 47
	assert adb.porcentaje_sideload("Total xfer: 1.00x") is None
	lineas, resto = _partir_lineas("serving: 'a'  (~1%)\rserving: 'a'  (~2%)\rmedia")
	assert lineas == ["serving: 'a'  (~1%)", "serving: 'a'  (~2%)"] and resto == "media"


@pytest.mark.parametrize("valor", ["a; rm -rf /", "$(id)", "a b", "`x`", "a|b"])
def test_shell_remoto_rechaza_inyecciones(valor):
	with pytest.raises(ValueError):
		adb.citar_remoto(valor)


def test_ejecutor_exige_ruta_absoluta():
	with pytest.raises(ValueError):
		Ejecutor().ejecutar(["adb.exe", "devices"])


def test_ejecutor_oculta_secretos(tmp_path):
	import sys

	resultado = Ejecutor().ejecutar([sys.executable, "-c", "import sys; print(sys.argv[1])", "1234"], tiempo=30, ocultar=("1234",))
	assert "1234" not in resultado.salida and "1234" not in " ".join(resultado.argumentos)


# ── fastboot ─────────────────────────────────────────────────────────────────


def test_fastboot_dispositivos_y_variables():
	assert fastboot.analizar_dispositivos("a1b2c3d4\t fastboot\n")[0].serial == "a1b2c3d4"
	assert fastboot.analizar_dispositivos("a1b2c3d4               fastboot usb:1-4\n")[0].puerto == "1-4"
	variables = fastboot.analizar_variables("unlocked: no\nFinished. Total time: 0.001s\n(bootloader) current-slot:a\n")
	assert variables == {"unlocked": "no", "current-slot": "a"}
	assert fastboot.analizar_variables("getvar:is-userspace FAILED (remote: 'GetVar Variable Not found')\nFinished. Total time: 0.002s") == {}


def test_fastboot_resultado_y_particiones_prohibidas(tmp_path):
	from app.transportes.proceso import ResultadoProceso

	assert fastboot.resultado_ok(ResultadoProceso([], 0, errores="Writing 'boot_a' OKAY [  0.4s]\nFinished. Total time: 2s"))
	assert not fastboot.resultado_ok(ResultadoProceso([], 0, errores="FAILED (remote: 'Flashing is not allowed in Lock State')"))
	assert fastboot.motivo_fallo("FAILED (remote: 'unknown command')") == "remote: 'unknown command'"
	cliente = fastboot.Fastboot(tmp_path / "fastboot.exe", Ejecutor())
	for particion in ("persist", "modemst1", "userdata", "system"):
		with pytest.raises(PermissionError):
			cliente.flashear("x", particion, tmp_path / "a.img")
	with pytest.raises(PermissionError):
		cliente.desbloquear("x", "oem unlock; rm")


# ── Windows ──────────────────────────────────────────────────────────────────


def test_pnp_json_un_objeto_o_lista():
	uno = json.dumps({"InstanceId": "USB\\VID_05C6&PID_9008\\5&1", "FriendlyName": "QUSB_BULK", "Status": "Error", "Problem": 28, "Class": None})
	dispositivos = pnp.analizar_json(uno)
	assert dispositivos[0].es_edl and dispositivos[0].sin_controlador
	varios = json.dumps([{"InstanceId": "USB\\VID_046D&PID_C52B\\x"}, {"InstanceId": "USB\\VID_18D1&PID_D00D\\y", "Status": "OK"}])
	telefonos = [d for d in pnp.analizar_json(varios) if pnp.es_de_telefono(d)]
	assert [d.vid_pid for d in telefonos] == ["18D1:D00D"]
	assert "fastboot" in telefonos[0].descripcion()


# ── Identidad y correlación ─────────────────────────────────────────────────


def _dispositivo(**datos) -> Dispositivo:
	propiedades = datos.pop("propiedades", {})
	return Dispositivo(serial=datos.pop("serial", "S1"), modo=datos.pop("modo", Modo.ANDROID), propiedades=propiedades, **datos)


def test_perfil_enchilada_excluye_el_6t():
	perfil = catalogo.cargar_perfil("enchilada")
	assert perfil is not None and perfil.es_revisado
	assert perfil.particion_recovery == "boot" and perfil.particiones_previas == ["dtbo"]
	bueno = _dispositivo(propiedades={"ro.product.device": "OnePlus6", "ro.product.model": "ONEPLUS A6003"})
	malo = _dispositivo(propiedades={"ro.product.device": "fajita", "ro.product.model": "ONEPLUS A6013"})
	assert perfil.coincide_con(bueno)[0] is True
	assert perfil.coincide_con(malo)[0] is False
	desconocido = _dispositivo(modo=Modo.BOOTLOADER)
	assert perfil.coincide_con(desconocido)[0] is None


def test_alias_lleva_al_perfil_revisado():
	assert catalogo.cargar_perfil("OnePlus6").codename == "enchilada"


def test_catalogo_generico_de_otros_telefonos():
	perfil = catalogo.cargar_perfil("sunfish")  # Pixel 4a: fastboot estándar
	assert perfil is not None and not perfil.es_revisado
	assert perfil.soportado[0]
	assert len(catalogo.perfiles_disponibles()) > 500


def test_correlacion_por_serial_y_por_puerto():
	huella = {"codename": "enchilada", "serial": "S1", "serialno": None, "puerto_usb": "1-4"}
	mismo = _dispositivo(serial="S1", propiedades={"ro.product.device": "enchilada"})
	otro_puerto = _dispositivo(serial="S9", puerto_usb="1-4", modo=Modo.BOOTLOADER)
	red = _dispositivo(serial="S1", transporte="red")
	assert comparar(huella, mismo) == Coincidencia.MISMO
	assert comparar(huella, otro_puerto) == Coincidencia.PROBABLE
	assert comparar(huella, red) == Coincidencia.DISTINTO
	assert correlacionar(huella, [mismo, otro_puerto]).dispositivo is mismo
	assert correlacionar(huella, [mismo, _dispositivo(serial="S1")]).dispositivo is None


def test_estado_de_desbloqueo_desconocido_no_es_falso():
	assert _dispositivo().desbloqueado is None
	assert _dispositivo(propiedades={"ro.boot.verifiedbootstate": "orange"}).desbloqueado is True
	assert _dispositivo(modo=Modo.BOOTLOADER, variables_fastboot={"unlocked": "no"}).desbloqueado is False


# ── Paquete «Primer arranque accesible» ─────────────────────────────────────


def test_paquete_accesible_zip_y_script(tmp_path):
	clave = "QAAAAKzM0bGpyR4s+abc/def=" + " usuario raro@PC con espacios"
	ruta = paquete.generar_zip(paquete.OpcionesPaquete("es-ES", True, clave), tmp_path / "p.zip")
	with zipfile.ZipFile(ruta) as archivo:
		script = archivo.read("META-INF/com/google/android/update-binary").decode()
		assert "META-INF/com/google/android/updater-script" in archivo.namelist()
	assert "\r" not in script
	assert 'IDIOMA="es-ES"' in script and 'ADB="1"' in script
	assert "usuario raro" not in script and "QAAAAKzM0bGpyR4s+abc/def= instalador-accesible@pc" in script
	assert "ro.adb.secure" not in script


@pytest.mark.parametrize("idioma", ["es-ES; reboot", "$(x)", "español"])
def test_paquete_rechaza_idiomas_peligrosos(idioma):
	with pytest.raises(ValueError):
		paquete.generar_script(paquete.OpcionesPaquete(idioma, False))


def test_paquete_sin_autorizar_no_lleva_clave():
	script = paquete.generar_script(paquete.OpcionesPaquete("en-US", False, "QAAA="))
	assert 'ADB="0"' in script and 'CLAVE=""' in script


# ── Recoveries ───────────────────────────────────────────────────────────────


def test_registro_lineage():
	assert lineage.estado_instalacion("x\nInstall from ADB complete (status: 0)\n") == 0
	assert lineage.estado_instalacion("Install completed with status 2.\nInstall from ADB complete (status: 1)") == 1
	assert lineage.estado_instalacion("nada") is None
	assert lineage.formato_completado("Formatting /data...\nData wipe complete.") is True
	assert lineage.formato_completado("Data wipe failed.") is False


def test_guias_lineage_tienen_teclas_y_accion():
	for guia in (lineage.guia_activar_adb(), lineage.guia_formatear(), lineage.guia_aplicar_desde_adb(), lineage.guia_responder_si("?")):
		assert guia.teclas and guia.accion and guia.pasos
		assert "código fuente" in guia.texto()


def test_twrp_juzga_por_registro_y_codigo_real():
	assert twrp.juzgar("", "") == (None, None, twrp.juzgar("", "")[2])
	assert twrp.juzgar("", "Formatting Data...\nDone.")[0] is True
	assert twrp.juzgar("", "E:Unable to format /data")[0] is False
	assert twrp.juzgar("Failed, operation in progress", "x")[0] is False
	assert twrp.juzgar("listo\n__TWRC__=0", "E:ruido")[:2] == (True, 0)
	assert twrp.juzgar("__TWRC__=3", "")[:2] == (False, 3)


def test_twrp_solo_ordenes_permitidas():
	assert twrp.orden_permitida(["format", "data"])
	assert twrp.orden_permitida(["get", "tw_version"])
	assert not twrp.orden_permitida(["cmd", "rm -rf /"])
	assert not twrp.orden_permitida(["wipe", "system"])
	assert not twrp.orden_permitida(["runscript", "/tmp/x"])


# ── Artefactos ───────────────────────────────────────────────────────────────


def test_verificacion_con_hash_publicado(tmp_path):
	archivo = tmp_path / "rom.zip"
	archivo.write_bytes(b"contenido")
	sha = hashlib.sha256(b"contenido").hexdigest()
	assert artefactos.verificar(archivo, Artefacto("rom.zip", "https://x", "rom", sha256=sha)).correcto
	malo = artefactos.verificar(archivo, Artefacto("rom.zip", "https://x", "rom", sha256="0" * 64))
	assert not malo.correcto and "NO coincide" in malo.mensaje
	sin = artefactos.verificar(archivo, Artefacto("rom.zip", "https://x", "rom"))
	assert not sin.correcto and sin.algoritmo is None
	sha1 = hashlib.sha1(b"contenido").hexdigest()  # noqa: S324
	debil = artefactos.verificar(archivo, Artefacto("pt.zip", "https://x", "herramienta", sha1=sha1))
	assert debil.correcto and "débil" in debil.mensaje


def test_comprobar_rom_por_pre_device(tmp_path):
	def zip_con(metadatos: str):
		ruta = tmp_path / f"{abs(hash(metadatos))}.zip"
		with zipfile.ZipFile(ruta, "w") as archivo:
			archivo.writestr("META-INF/com/android/metadata", metadatos)
		return ruta

	assert artefactos.comprobar_rom(zip_con("ota-type=AB\npre-device=enchilada\n"), "enchilada")[0] is True
	assert artefactos.comprobar_rom(zip_con("pre-device=fajita\n"), "enchilada")[0] is False
	assert artefactos.comprobar_rom(zip_con("post-build=x\n"), "enchilada")[0] is None


def test_extraccion_segura_de_imagen(tmp_path):
	ruta = tmp_path / "of.zip"
	with zipfile.ZipFile(ruta, "w") as archivo:
		archivo.writestr("recovery.img", b"IMG")
	assert artefactos.extraer_imagen(ruta, tmp_path / "salida.img").read_bytes() == b"IMG"
	peligroso = tmp_path / "malo.zip"
	with zipfile.ZipFile(peligroso, "w") as archivo:
		archivo.writestr("../../fuera.img", b"x")
	with pytest.raises(ValueError):
		artefactos.extraer_imagen(peligroso, tmp_path / "otra.img")


# ── Proveedores con respuestas reales guardadas ──────────────────────────────


def test_suma_sha256sum_y_hash_valido():
	assert comun.leer_suma("6d9cdc17f5d5f9076aa6b7ad130e1d5a9fee0f61f9a2074a2095ae2b8a865bed  lineage-boot.img\n") == "6d9cdc17f5d5f9076aa6b7ad130e1d5a9fee0f61f9a2074a2095ae2b8a865bed"
	assert comun.hash_valido("sha256", "sha256:" + "A" * 64) == "a" * 64
	assert comun.hash_valido("sha256", "corto") is None


def test_proveedor_lineageos_con_respuesta_guardada(monkeypatch):
	respuesta = [
		{
			"date": "2026-11-25",
			"datetime": 1795569483,
			"type": "nightly",
			"version": "22.2",
			"files": [
				{"filename": "lineage-22.2-20261125-nightly-enchilada-signed.zip", "os_patch_level": "2026-11-01", "sha256": "cee370ff99f86f5d244f29143cc3acc172bb5840910c32668d798941493b1335", "size": 1074780980, "url": "https://mirrorbits.lineageos.org/full/enchilada/20261125/lineage.zip"},
				{"filename": "boot.img", "sha256": "177b9956fb02628ab5cf672193bb44fd4fe75105f32452f11f1e0a8346912cb8", "size": 67108864, "url": "https://mirrorbits.lineageos.org/full/enchilada/20261125/boot.img"},
				{"filename": "dtbo.img", "sha256": "fc85dd232485cfafcdbbb7e1817ed41dbf5f1b0c8779bf9b4550ce82791204e1", "size": 8388608, "url": "https://x/dtbo.img"},
				{"filename": "build-manifest.xml", "sha256": "0" * 64, "url": "https://x/m.xml"},
			],
		}
	]
	monkeypatch.setattr(roms, "obtener_json", lambda url, proveedor, **k: respuesta)
	opcion = roms.lineageos("enchilada")[0]
	assert opcion.android == "15" and opcion.parche == "2026-11-01"
	assert {a.tipo for a in opcion.artefactos} == {"rom", "boot", "dtbo"}
	assert opcion.recovery_propio == "boot"
	assert "LineageOS 22.2 (Android 15)" in opcion.descripcion()


def test_repositorio_platform_tools():
	xml = """<?xml version="1.0"?><sdk:sdk-repository xmlns:sdk="http://schemas.android.com/sdk/android/repo/repository2/03" xmlns:common="http://schemas.android.com/repository/android/common/02">
	<remotePackage path="platform-tools"><revision><major>37</major><minor>0</minor><micro>3</micro></revision><archives>
	<archive><complete><size>1</size><checksum type="sha1">0000000000000000000000000000000000000000</checksum><url>platform-tools_r37.0.3-darwin.zip</url></complete><host-os>macosx</host-os></archive>
	<archive><complete><size>8188601</size><checksum type="sha1">7fea85bc18d0480bc81d3603952d666f49496e5a</checksum><url>platform-tools_r37.0.3-win.zip</url></complete><host-os>windows</host-os></archive>
	</archives></remotePackage></sdk:sdk-repository>"""
	paquete_sdk = prov_herramientas.analizar_repositorio(xml, "platform-tools")
	assert paquete_sdk.version == "37.0.3"
	assert paquete_sdk.artefacto.url == "https://dl.google.com/android/repository/platform-tools_r37.0.3-win.zip"
	assert paquete_sdk.artefacto.sha1 == "7fea85bc18d0480bc81d3603952d666f49496e5a"


def test_roms_manuales_derpfest_no_cualificada():
	derp = catalogo.roms_manuales("enchilada")
	assert derp and derp[0].android == "17"
	assert derp[0].cualificacion.value == "descubierta"
	assert any("discrepancia" in n.lower() or "sin el segmento" in n for n in derp[0].notas)


def test_entorno_adb_registro_es_un_archivo():
	"""ANDROID_ADB_LOG_PATH apuntando a una carpeta impide arrancar el servidor de adb."""
	from app.core import claves_adb, paths

	ruta = claves_adb.entorno_adb()["ANDROID_ADB_LOG_PATH"]
	assert ruta.endswith("adb.log")
	assert not __import__("pathlib").Path(ruta).is_dir()
	assert __import__("pathlib").Path(ruta).parent == paths.ruta_registros()


def test_servidor_adb_que_no_arranca_se_explica(monkeypatch, tmp_path):
	from app.core.config import Configuracion
	from app.services import controlador as modulo
	from app.transportes.proceso import ResultadoProceso

	control = modulo.Controlador(Configuracion(tmp_path / "c.json"))
	if control.adb is None:
		pytest.skip("Sin Platform-Tools en data/bin")
	monkeypatch.setattr(
		control.adb,
		"iniciar_servidor",
		lambda: ResultadoProceso([], 1, errores="cannot open X: Permission denied\n* failed to start daemon\nerror: cannot connect to daemon"),
	)
	with pytest.raises(modulo.ErrorAdb) as error:
		control.detectar()
	assert "cannot connect to daemon" in error.value.mensaje_usuario


def test_pnp_descarta_perifericos_de_fabricantes_de_moviles():
	"""Caso real del equipo de desarrollo: luces Asus y disco Samsung no son teléfonos."""
	salida = json.dumps(
		[
			{"InstanceId": r"USB\VID_0B05&PID_19AF&MI_02\6&DE2EAF5&0&0002", "FriendlyName": "Dispositivo de entrada USB", "Class": "HIDClass", "Status": "OK"},
			{"InstanceId": r"USB\VID_0B05&PID_19AF&MI_00\6&DE2EAF5&0&0000", "FriendlyName": "AURA LED Controller", "Class": "USBDevice", "Status": "OK"},
			{"InstanceId": r"USB\VID_0B05&PID_19AF\9876543210", "FriendlyName": "Dispositivo compuesto USB", "Class": "USB", "Status": "OK"},
			{"InstanceId": r"USB\VID_04E8&PID_61FD\MSFT30S7", "FriendlyName": "Almacenamiento UAS", "Class": "SCSIAdapter", "Status": "OK"},
			{"InstanceId": r"USB\VID_18D1&PID_4EE7\0A1B2C3D", "FriendlyName": "Android Composite ADB Interface", "Class": "AndroidUsbDeviceClass", "Status": "OK"},
		]
	)
	telefonos = [d for d in pnp.analizar_json(salida) if pnp.es_de_telefono(d)]
	assert [d.vid_pid for d in telefonos] == ["18D1:4EE7"]


def test_twrp_instalacion_correcta_aunque_mtp_se_cierre():
	"""Caso real (OnePlus 6, TWRP 3.7.0_11-0, LineageOS 22.2): la ROM se instaló bien y luego MTP se cerró."""
	from pathlib import Path

	registro = (Path(__file__).parent / "datos" / "twrp_rom_ok_y_cierre_mtp.log").read_text(encoding="utf-8", errors="replace")
	correcto, codigo, motivo = twrp.juzgar("", registro)
	assert correcto is True and codigo is None
	assert "con éxito" in motivo
	assert "ErrorCode::kSuccess" in twrp.lineas_clave(registro)


def test_twrp_instalacion_fallida_y_desconocida():
	assert twrp.juzgar("", "Installing zip file '/sideload/package.zip'\nUpdater process ended with ERROR: 1\nE:[MTP] x")[0] is False
	assert twrp.juzgar("", "Installing zip file 'x'\nfinished last action DownloadAction with code ErrorCode::kDownloadTransferError")[0] is False
	assert twrp.juzgar("", "Installing zip file 'x'\nE:[MTP] request read returned -1")[0] is None
	assert twrp.juzgar("", "E:[MTP] Failed to start usb driver!\nFormatting Data...\nDone.")[0] is True


@pytest.mark.skipif(sys.platform != "win32", reason="Procesos de Windows")
def test_al_cerrar_se_detienen_solo_las_herramientas_propias(tmp_path):
	"""adb tiene que cerrarse SIEMPRE con la aplicación (bloqueaba la actualización)."""
	import subprocess
	import time as _time

	from app.core import procesos_propios

	ping = (Path(os.environ["SystemRoot"]) / "System32" / "PING.EXE").read_bytes()
	propia = tmp_path / "Mi app" / "data" / "bin" / "platform-tools" / "adb.exe"
	ajena = tmp_path / "Android Studio" / "platform-tools" / "adb.exe"
	for ruta in (propia, ajena):
		ruta.parent.mkdir(parents=True, exist_ok=True)
		ruta.write_bytes(ping)
	procesos = [subprocess.Popen([str(r), "-n", "120", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000) for r in (propia, ajena)]
	try:
		_time.sleep(1)
		assert [r for _p, r in procesos_propios.listar([propia.parent.parent])] == [str(propia)]
		assert procesos_propios.detener([propia.parent.parent], propia) == 1
		procesos[0].wait(timeout=15)
		assert procesos[1].poll() is None, "el adb de otro programa no se toca"
	finally:
		for proceso in procesos:
			if proceso.poll() is None:
				proceso.kill()
