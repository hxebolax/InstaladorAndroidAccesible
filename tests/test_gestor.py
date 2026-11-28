"""Gestor del teléfono: analizadores (formatos de AOSP) y operaciones con el simulador."""

from __future__ import annotations

import json
import zipfile

import pytest

from app.motor.simulador import EstadoSimulado, TelefonoSimulado
from app.services import gestor as g


def test_lista_de_paquetes_con_igual_en_la_ruta():
	texto = (
		"package:/data/app/~~AbC==/com.x-Yz==/base.apk=com.x versionCode:42  installer=com.android.vending uid:10123\n"
		"package:/system/app/Foo/Foo.apk=com.foo versionCode:1  installer=null uid:10050\n"
		"basura\n"
	)
	apps = g.analizar_paquetes(texto)
	assert [(a.paquete, a.ruta_apk, a.version, a.instalador, a.uid) for a in apps] == [
		("com.x", "/data/app/~~AbC==/com.x-Yz==/base.apk", "42", "com.android.vending", "10123"),
		("com.foo", "/system/app/Foo/Foo.apk", "1", "null", "10050"),
	]
	assert g.nombres("package:com.a\npackage:com.b\n") == {"com.a", "com.b"}


def test_explicar_fallos_de_instalacion():
	assert "firma" in g.explicar_fallo("adb: failed to install x.apk: Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: Package com.x signatures do not match]")
	assert g.explicar_fallo("Failure [INSTALL_FAILED_RARO]") == "INSTALL_FAILED_RARO"


def test_find_printf_y_stat():
	texto = "drwxrwx---\t4096\t1764320000.123\t\tDCIM\0-rw-rw----\t12\t1764320000.5\t\tnota con espacios.txt\0lrwxrwxrwx\t21\t1.0\t/storage/self/primary\tsdcard\0"
	entradas = g.analizar_find(texto)
	assert [(e.nombre, e.tipo) for e in entradas] == [("DCIM", "carpeta"), ("sdcard", "enlace"), ("nota con espacios.txt", "archivo")]
	assert entradas[1].destino == "/storage/self/primary"
	stat = "directory|4096|1764320000|/sdcard/DCIM\nregular file|12|1764320000|/sdcard/a b.txt\nregular empty file|0|1|/sdcard/vacío\n"
	assert [(e.nombre, e.tipo, e.tamano) for e in g.analizar_stat(stat)] == [("DCIM", "carpeta", 4096), ("a b.txt", "archivo", 12), ("vacío", "archivo", 0)]


def test_nombres_peligrosos_se_rechazan():
	for nombre in ("../x", "a/b", "", ".."):
		with pytest.raises(ValueError):
			g.unir("/sdcard", nombre)


def test_shell_citado_protege_comillas_y_espacios():
	from app.transportes.adb import Adb

	class Falso:
		def ejecutar(self, argumentos, **_):
			self.argumentos = argumentos
			from app.transportes.proceso import ResultadoProceso

			return ResultadoProceso(argumentos, 0)

	falso = Falso()
	Adb("adb.exe", falso).shell_citado("S", ["rm", "-r", "--", "/sdcard/it's; rm -rf /"])
	assert falso.argumentos[-1] == "rm -r -- '/sdcard/it'\"'\"'s; rm -rf /'"
	with pytest.raises(ValueError):
		Adb("adb.exe", falso).shell_citado("S", ["ls", "a\nreboot"])


@pytest.fixture
def gestor():
	telefono = TelefonoSimulado(EstadoSimulado(modo="android", sistema="LineageOS"))
	telefono.estado.settings["secure/enabled_accessibility_services"] = "com.google.android.marvin.talkback/com.google.android.marvin.talkback.TalkBackService"
	telefono.estado.settings["secure/tts_default_synth"] = "com.reecedunn.espeak"
	return g.GestorTelefono(telefono.adb, telefono.estado.serial)


def test_apps_protegidas_quitar_y_restaurar(gestor):
	apps = {a.paquete: a for a in gestor.listar_apps()}
	assert apps["com.reecedunn.espeak"].protegida, "la voz activa no se puede quitar"
	assert apps["com.google.android.marvin.talkback"].protegida
	assert apps["org.lineageos.trebuchet"].protegida, "el launcher activo (rol HOME)"
	with pytest.raises(g.ErrorGestor):
		gestor.desinstalar(apps["com.google.android.marvin.talkback"])
	jelly = apps["org.lineageos.jelly"]
	assert jelly.sistema and not jelly.protegida
	assert "restaurar" in gestor.desinstalar(jelly)
	quitada = {a.paquete: a for a in gestor.listar_apps()}["org.lineageos.jelly"]
	assert quitada.quitada
	gestor.restaurar(quitada)
	assert not {a.paquete: a for a in gestor.listar_apps()}["org.lineageos.jelly"].quitada


def test_desactivar_activar_y_desinstalar_app_del_usuario(gestor):
	apps = {a.paquete: a for a in gestor.listar_apps()}
	fdroid = apps["org.fdroid.fdroid"]
	gestor.desactivar(fdroid)
	assert {a.paquete: a for a in gestor.listar_apps()}["org.fdroid.fdroid"].desactivada
	gestor.activar(fdroid)
	assert gestor.abrir(fdroid)
	assert gestor.desinstalar(fdroid) == "Desinstalada."
	assert "org.fdroid.fdroid" not in {a.paquete for a in gestor.listar_apps()}


def test_instalar_apk_xapk_y_fallo(gestor, tmp_path):
	apk = tmp_path / "Lector.apk"
	apk.write_bytes(b"PK")
	assert "instalada" in gestor.instalar(apk)
	xapk = tmp_path / "juego.xapk"
	with zipfile.ZipFile(xapk, "w") as z:
		z.writestr("manifest.json", json.dumps({"package_name": "com.juego", "split_apks": [{"file": "com.juego.apk", "id": "base"}, {"file": "config.arm64_v8a.apk", "id": "config.arm64_v8a"}, {"file": "config.x86.apk", "id": "config.x86"}], "expansions": [{"file": "Android/obb/com.juego/main.1.com.juego.obb", "install_path": "Android/obb/com.juego/main.1.com.juego.obb"}]}))
		for nombre in ("com.juego.apk", "config.arm64_v8a.apk", "config.x86.apk", "Android/obb/com.juego/main.1.com.juego.obb"):
			z.writestr(nombre, b"x")
	paquete = g.preparar_paquete(xapk, ["arm64-v8a", "armeabi-v7a"])
	assert sorted(p.name for p in paquete.apks) == ["com.juego.apk", "config.arm64_v8a.apk"]
	assert paquete.obb[0][1] == "/sdcard/Android/obb/com.juego/main.1.com.juego.obb"
	roto = tmp_path / "roto.apk"
	roto.write_bytes(b"PK")
	with pytest.raises(g.ErrorGestor, match="dañado"):
		gestor.instalar(roto)


def test_zip_con_ruta_peligrosa_se_rechaza(tmp_path):
	malo = tmp_path / "malo.apks"
	with zipfile.ZipFile(malo, "w") as z:
		z.writestr("../../fuera.apk", b"x")
		z.writestr("base.apk", b"x")
	with pytest.raises(ValueError):
		g.preparar_paquete(malo, ["arm64-v8a"])


def test_explorador_de_archivos(gestor, tmp_path):
	raiz = gestor.listar("/sdcard")
	assert [e.nombre for e in raiz][:3] == ["DCIM", "Download", "Música con espacios"]
	gestor.crear_carpeta("/sdcard", "Nueva carpeta")
	gestor.renombrar("/sdcard", "Nueva carpeta", "Libros")
	assert "Libros" in [e.nombre for e in gestor.listar("/sdcard")]
	local = tmp_path / "libro.epub"
	local.write_bytes(b"epub")
	gestor.subir([local], "/sdcard/Libros")
	assert [e.nombre for e in gestor.listar("/sdcard/Libros")] == ["libro.epub"]
	gestor.bajar("/sdcard/Música con espacios", ["canción.mp3"], tmp_path / "pc")
	assert (tmp_path / "pc" / "canción.mp3").is_file()
	gestor.borrar("/sdcard", ["Libros"])
	assert "Libros" not in [e.nombre for e in gestor.listar("/sdcard")]
	with pytest.raises(g.ErrorGestor):
		gestor.borrar("/", ["sdcard"])
	libre, total = gestor.espacio()
	assert 0 < libre < total
