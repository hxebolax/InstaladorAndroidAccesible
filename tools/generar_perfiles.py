"""Genera un perfil por cada teléfono que la aplicación puede instalar.

Uso (desde la raíz del proyecto)::

	python tools/generar_perfiles.py

Escribe ``data/catalogo/perfiles/generados/<codename>.json`` combinando las
tres fuentes que viajan con el programa:

- ``dispositivos_lineage.json`` (wiki oficial de LineageOS, CC BY-SA 3.0),
- ``twrp_dispositivos.json`` (TeamWin/twrpme),
- ``grapheneos_dispositivos.json`` (lista oficial de GrapheneOS).

Cada perfil trae todos los sistemas que admite el modelo (LineageOS y/o
GrapheneOS), las rutas posibles con su autonomía, el desbloqueo, las teclas
de arranque en español, las particiones, el firmware necesario y los avisos.

Un perfil generado NUNCA se hace pasar por revisado: lleva
``"generado": true`` y la aplicación lo sigue tratando como «documentado».
Los perfiles escritos y revisados a mano (``data/catalogo/perfiles/*.json``)
tienen prioridad y no se tocan.

Los textos de las teclas se traducen de la wiki con plantillas; una frase sin
plantilla se deja en inglés y se marca, para no inventar instrucciones.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.catalogo import recetas  # noqa: E402
from app.catalogo.catalogo import DESBLOQUEO_CON_CODIGO, DESBLOQUEO_EXTERNO, _fichas, ficha_wiki, limpiar_html  # noqa: E402

CARPETA = RAIZ / "data" / "catalogo" / "perfiles" / "generados"
URL_FICHA = "https://github.com/LineageOS/lineage_wiki/blob/{commit}/_data/devices/{codename}.yml"
URL_GRAPHENEOS = "https://grapheneos.org/faq#supported-devices"

# ── Traducción de los textos de teclas de la wiki ────────────────────────────

TECLAS = {
	"power": "encendido",
	"volume down": "Volumen abajo",
	"voldume down": "Volumen abajo",
	"volume up": "Volumen arriba",
	"home": "Inicio",
	"bixby": "Bixby",
	"side button": "botón lateral",
	"bottom button": "botón inferior",
	"reset button": "botón de reinicio",
	"pairing button": "botón de emparejamiento",
	"a button": "botón A",
	"b button": "botón B",
	"y button": "botón Y",
}


def _tecla(nombre: str) -> str:
	return TECLAS.get(nombre.strip().lower(), nombre.strip())


def _lista_teclas(texto: str) -> str:
	"""«<kbd>Volume Down</kbd> + <kbd>Power</kbd>» → «Volumen abajo y encendido»."""
	teclas = [_tecla(t) for t in re.findall(r"<kbd>([^<]+)</kbd>", texto)]
	if not teclas:
		return ""
	return teclas[0] if len(teclas) == 1 else ", ".join(teclas[:-1]) + " y " + teclas[-1]


K = r"((?:<kbd>[^<]+</kbd>\s*(?:\+|and)?\s*)+)"
PLANTILLAS: list[tuple[str, str]] = [
	(rf"^With the device powered off, hold {K}\.?$", "Con el teléfono apagado, mantenga pulsados a la vez {0}."),
	(rf"^With the device powered off and the USB cable unplugged, hold {K}\.?$", "Con el teléfono apagado y el cable USB desconectado, mantenga pulsados a la vez {0}."),
	(rf"^With the device powered off and plugged into USB port, hold {K}\.?$", "Con el teléfono apagado y conectado por USB, mantenga pulsados a la vez {0}."),
	(rf"^With USB plugged in, hold {K}\.?$", "Con el cable USB conectado, mantenga pulsados a la vez {0}."),
	(rf"^With the device powered off, hold {K} then connect USB cable to PC\.?$", "Con el teléfono apagado, mantenga pulsados {0} y conecte el cable USB al PC."),
	(rf"^With the device powered off, hold {K} and connect the USB cable\.?$", "Con el teléfono apagado, mantenga pulsado {0} y conecte el cable USB."),
	(rf"^With the device powered off, hold {K}, then (?:connect|insert) a USB cable\.?$", "Con el teléfono apagado, mantenga pulsado {0} y conecte el cable USB."),
	(rf"^With the device powered off, hold {K} while the device is connected to a PC via USB cable\.?$", "Con el teléfono apagado y conectado al PC por USB, mantenga pulsados a la vez {0}."),
	(rf"^Reboot and immediately hold {K} while the device is connected to a PC via USB cable\.?$", "Con el teléfono conectado al PC por USB, reinícielo y mantenga pulsados enseguida {0}."),
	(rf"^With the device powered off, hold {K} while booting\.?$", "Con el teléfono apagado, mantenga pulsado {0} mientras arranca."),
	(rf"^With the device powered off, hold {K} for 4 seconds\.?$", "Con el teléfono apagado, mantenga pulsado {0} durante 4 segundos."),
	(r'^Keep holding both buttons until the (?:word|words|text) "([^"]+)" appears? on the screen, then release\.?$', "Siga pulsando los dos botones hasta que aparezca en pantalla «{0}» (el teléfono suele vibrar antes); después suéltelos."),
	(r'^Keep holding both buttons until the "([^"]+)" logo appears on the screen, then release\.?$', "Siga pulsando los dos botones hasta que aparezca el logotipo «{0}»; después suéltelos."),
	(r"^Keep holding both buttons until the device vibrates, then release\.?$", "Siga pulsando los dos botones hasta que el teléfono vibre; después suéltelos."),
	(r"^The notification light should turn blue\.?$", "La luz de notificaciones debería ponerse azul."),
	(r"^The screen should show a blue star\.?$", "La pantalla debería mostrar una estrella azul."),
	(r"^Then use the menu to select \*Recovery Mode\*\.?$", "Después, en el menú, elija «Recovery Mode» (la aplicación prueba antes a entrar sola por USB)."),
	(r'^then select "Recovery mode" using Volume keys\.?$', "después elija «Recovery mode» con las teclas de volumen y confirme con encendido."),
	(r"^When the blue text appears, release the buttons\.?$", "Cuando aparezca el texto azul, suelte los botones."),
	(r"^When the screen lights up, release the buttons\.?$", "Cuando se encienda la pantalla, suelte los botones."),
	(r"^Release when boot logo appears\.?$", "Suéltelos cuando aparezca el logotipo de arranque."),
	(r"^When the boot menu text appears, release the buttons and choose (fastboot|recovery)\.?$", "Cuando aparezca el menú de arranque, suelte los botones y elija «{0}»."),
	(rf"^When the device vibrates, release {K}, wait a second, then release {K}\.?$", "Cuando el teléfono vibre, suelte {0}, espere un segundo y suelte {1}."),
	(rf"^Let go of {K} immediately when the phone vibrates, but keep holding the two other keys\.?$", "En cuanto el teléfono vibre, suelte {0} pero siga pulsando las otras dos teclas."),
	(rf"^With the device powered off, hold {K} until the bootloader appears, then release the buttons\.?$", "Con el teléfono apagado, mantenga pulsados a la vez {0} hasta que aparezca el bootloader; después suéltelos."),
	(rf'^Use the volume buttons to scroll to "([^"]+)" and press {K} to select\.?$', "Con las teclas de volumen vaya hasta «{0}» y pulse {1} para elegirlo."),
	(rf"^On the next screen use {K} to scroll(?: to recovery)? and then press {K} to select\.?$", "En la pantalla siguiente use {0} para moverse hasta recovery y pulse {1} para elegirlo."),
	(rf"^With the device powered off, hold {K} until the LG logo appears, then release {K} for a second and hold it again until the recovery comes up\.?$", "Con el teléfono apagado, mantenga pulsados a la vez {0} hasta que aparezca el logotipo de LG; entonces suelte {1} un segundo y vuelva a pulsarlo hasta que salga el recovery."),
	(rf'^On the next screen \(fastboot mode\) use {K} to scroll to "([^"]+)" and then press {K} to select\.?$', "En la pantalla siguiente (modo fastboot) use {0} para ir hasta «{1}» y pulse {2} para elegirlo."),
	(r"^Use volume rockers to navigate and power button to choose between the modes\.?$", "Muévase entre los modos con las teclas de volumen y elija con el botón de encendido."),
	(r'^Keep holding both buttons until the (?:word|words|text) "([^"]+)" appears? on the screen\.?$', "Siga pulsando los dos botones hasta que aparezca en pantalla «{0}»."),
	(r"^On the next screen (?:select|choose) Recovery Mode\.?$", "En la pantalla siguiente elija «Recovery Mode»."),
	(rf'^Now with the volume rocker select "([^"]+)", then press {K}\.?$', "Con las teclas de volumen elija «{0}» y pulse {1}."),
	(rf"^Press {K} to select\.?$", "Pulse {0} para elegirlo."),
	(r"^Then select recovery from bootloader using the hardware keys\.?$", "Después elija recovery en el menú del bootloader con las teclas del teléfono."),
	(rf'^Keep holding both buttons until the "([^"]+)" logo appears on the screen, then release {K} but keep holding {K}\.?$', "Siga pulsando los dos botones hasta que aparezca el logotipo «{0}»; entonces suelte {1} pero siga pulsando {2}."),
	(r'^Keep holding buttons until the "([^"]+)" logo appears, then release all buttons\.?$', "Siga pulsando los botones hasta que aparezca el logotipo «{0}»; después suéltelos todos."),
	(r"^Run `adb reboot recovery`\.?$", "Con el teléfono en Android, la aplicación lo reinicia al recovery por USB (adb reboot recovery)."),
	(rf"^With the device powered off, hold {K} until the screen flashes twice, then release both\.?$", "Con el teléfono apagado, mantenga pulsados a la vez {0} hasta que la pantalla parpadee dos veces; después suéltelos."),
]


def _frases(texto: str) -> list[str]:
	texto = re.sub(r"<br\s*/?>", " ", texto)
	texto = re.sub(r"(?<=[.!?])\s+(?=[A-Z])", "\n", texto.strip())
	partes: list[str] = []
	for frase in texto.split("\n"):
		# «hold X + Y, then select "Recovery mode"...» se parte en dos.
		trozos = re.split(r",\s*(?=then select)", frase)
		partes.extend(t.strip() for t in trozos if t.strip())
	return partes


def traducir_teclas(texto: str) -> tuple[str, bool]:
	"""(texto en español, completo). Lo que no tiene plantilla queda en inglés, entre comillas."""
	if not texto:
		return "", True
	resultado: list[str] = []
	completo = True
	for frase in _frases(texto):
		for patron, plantilla in PLANTILLAS:
			coincidencia = re.match(patron, frase, flags=re.IGNORECASE)
			if coincidencia:
				grupos = [_lista_teclas(g) if "<kbd>" in g else g for g in coincidencia.groups()]
				resultado.append(plantilla.format(*grupos))
				break
		else:
			completo = False
			resultado.append(f"(Texto original de la wiki, en inglés: «{limpiar_html(frase)}»)")
	return " ".join(resultado), completo


# ── Construcción del perfil ──────────────────────────────────────────────────


def _desbloqueo(ficha: dict, compatibilidad) -> dict:
	metodo = str(ficha.get("install_method", ""))
	orden = str(ficha.get("custom_unlock_cmd") or "oem unlock").strip()
	datos: dict = {
		"orden": orden.removeprefix("fastboot ").strip(),
		"tipo": compatibilidad.desbloqueo,
		"explicacion": compatibilidad.explicacion_desbloqueo,
		"requiere_ajuste_oem": not ficha.get("no_oem_unlock_switch", False),
		"borra_datos": True,
	}
	vendor = str(ficha.get("vendor", "")).lower()
	if vendor == "google":
		datos["guia"] = "desbloqueo_pixel"
	if metodo in DESBLOQUEO_CON_CODIGO:
		notas = {
			"fastboot_motorola": "Motorola: la aplicación lee los datos de desbloqueo (fastboot oem get_unlock_data); péguelos en la web de Motorola, que le enviará el código por correo, y escríbalo en la primera página del asistente.",
			"fastboot_sony": "Sony: pida el código en la web de desbloqueo de Sony con el IMEI del teléfono; la aplicación lo envía como «oem unlock 0xCÓDIGO».",
			"fastboot_lenovo": "Lenovo: pida el archivo o código de desbloqueo en la web de Lenovo.",
			"fastboot_fairphone": "Fairphone: pida el código de desbloqueo en la web de Fairphone.",
		}
		datos["nota"] = notas.get(metodo, "")
	elif metodo in DESBLOQUEO_EXTERNO:
		datos["nota"] = "Desbloquee el bootloader antes con la herramienta oficial del fabricante; la aplicación sigue desde un bootloader desbloqueado."
	return datos


def _guias(ficha: dict) -> dict:
	guias: dict = {}
	if str(ficha.get("vendor", "")).lower() == "google":
		guias["desbloqueo_pixel"] = {
			"titulo": "Confirmar el desbloqueo del bootloader en el Pixel",
			"estado": "pendiente_validar",
			"origen": "Pantalla de desbloqueo de los Pixel (documentación de Google y de GrapheneOS): dos opciones; al empezar está elegida la de no desbloquear. No confirmado en cada modelo.",
			"pasos": [
				"El teléfono muestra ahora un aviso de desbloqueo con dos opciones: no desbloquear (elegida al principio) y desbloquear.",
				"Pulse una vez Volumen abajo para pasar a «Unlock the bootloader» (desbloquear).",
				"Pulse una vez el botón de encendido para confirmar. El teléfono se borra y vuelve al modo fastboot.",
				"Si se equivoca y confirma no desbloquear, no pasa nada: la aplicación lo detectará y podrá repetirlo.",
			],
			"si_falla": "Si en un minuto no cambia nada, pulse Volumen arriba una vez y después encendido.",
		}
	return guias


def _sistemas(ficha: dict | None, compatibilidad, gos: dict | None) -> list[dict]:
	sistemas: list[dict] = []
	rutas_lineage = [r for r in compatibilidad.rutas if r.sistema == "LineageOS"]
	if ficha and rutas_lineage:
		sistemas.append(
			{
				"nombre": "LineageOS",
				"version_actual": str(ficha.get("current_branch", "")),
				"versiones": [str(v) for v in ficha.get("versions", [])],
				"rutas": [r.id for r in rutas_lineage],
				"mejor_ruta": min(rutas_lineage, key=lambda r: (r.autonomia != "autonoma", r.pulsaciones)).id,
				"autonomia": "autonoma" if any(r.autonomia == "autonoma" for r in rutas_lineage) else "guiada",
				"fuente": "https://download.lineageos.org/devices/" + ficha.get("codename", ""),
			}
		)
	if gos and any(r.sistema == "GrapheneOS" for r in compatibilidad.rutas):
		sistemas.append(
			{
				"nombre": "GrapheneOS",
				"soporte": gos.get("soporte", "completo"),
				"rutas": ["grapheneos_fastboot"],
				"mejor_ruta": "grapheneos_fastboot",
				"autonomia": "autonoma",
				"avisos": list(gos.get("avisos", [])),
				"fuente": URL_GRAPHENEOS,
			}
		)
	return sistemas


def perfil_de(codename: str, ficha: dict | None, commit: str, hoy: str) -> dict | None:
	compatibilidad = recetas.compatibilidad(codename)
	if not compatibilidad.compatible:
		return None
	gos = recetas.grapheneos_de(codename)
	ficha = ficha or {}
	fabricante = str(ficha.get("vendor") or "Google")
	twrp = recetas.twrp_de(codename, fabricante)
	bootloader, completo_b = traducir_teclas(str(ficha.get("download_boot") or ""))
	recovery, completo_r = traducir_teclas(str(ficha.get("recovery_boot") or ""))
	fuentes = []
	if ficha:
		fuentes.append(URL_FICHA.format(commit=commit, codename=codename))
	if twrp:
		fuentes.append(twrp.get("pagina", ""))
	if gos:
		fuentes.append(URL_GRAPHENEOS)
	perfil: dict = {
		"esquema": 1,
		"generado": True,
		"codename": codename,
		"fabricante": fabricante,
		"nombre": compatibilidad.nombre,
		# Solo su propio nombre en clave: los grupos de TWRP (sunstone/moonstone) son teléfonos distintos para LineageOS.
		"alias_codename": [codename],
		"modelos": [str(m) for m in ficha.get("models", [])] if isinstance(ficha.get("models"), list) else [],
		"tipo": ficha.get("type", "phone"),
		"soc": ficha.get("soc", ""),
		"lanzamiento": str(ficha.get("release", "")),
		"arquitectura": recetas_arquitectura(ficha),
		"ab": bool(ficha.get("is_ab_device", bool(gos))),
		"revision": {
			"fuente": fuentes[0] if fuentes else "",
			"fuentes_adicionales": fuentes[1:],
			"fecha": hoy,
			"nota": "Perfil generado automáticamente con tools/generar_perfiles.py a partir de las fuentes oficiales. No se ha revisado a mano ni probado en este modelo: la aplicación lo trata como «documentado».",
		},
		"sistemas": _sistemas(ficha, compatibilidad, gos),
		"rutas_permitidas": [r.id for r in compatibilidad.rutas] + (["eos_recovery"] if any(r.id == "lineage_recovery" for r in compatibilidad.rutas) else []),
		"resumen": compatibilidad.resumen(),
		"desbloqueo": _desbloqueo(ficha, compatibilidad) if ficha else {"orden": "flashing unlock", "tipo": "fastboot", "explicacion": compatibilidad.explicacion_desbloqueo, "requiere_ajuste_oem": True, "borra_datos": True, "guia": "desbloqueo_pixel"},
		"teclas_arranque": {"bootloader": bootloader, "recovery": recovery, "traduccion_completa": completo_b and completo_r},
		"recovery": {
			"particion": str(ficha.get("recovery_partition_name") or "recovery"),
			"previas": _previas(ficha),
			"entrada": str(ficha.get("recovery_reboot") or "teclas"),
		},
		"guias": _guias(ficha or {"vendor": "Google"}),
		"avisos": [a for r in compatibilidad.rutas for a in r.avisos],
	}
	variantes = ficha.get("variantes") or []
	if variantes:
		perfil["variantes"] = variantes
		distintas = [v for v in variantes if v.get("install_method") != ficha.get("install_method")]
		for v in distintas:
			perfil["avisos"].append(
				f"La variante «{v.get('name')}» ({', '.join(v.get('models') or []) or 'sin número de modelo'}) se desbloquea de otra forma ({v.get('install_method')}): compruebe su variante antes de empezar."
			)
	previo = ficha.get("before_install")
	if isinstance(previo, dict) and previo.get("instructions") == "needs_specific_android_fw" and previo.get("version"):
		version = str(previo["version"])
		perfil["firmware"] = {
			"android_requerido": version,
			"incluido_en_rom": bool(previo.get("ships_fw")),
			"descripcion": f"LineageOS para este teléfono necesita el firmware del fabricante de Android {version} instalado antes (no se aplica a GrapheneOS, que trae el suyo).",
			"aviso_si_desconocido": f"No se puede confirmar el firmware. Si el teléfono tiene el sistema original del fabricante con Android {version}, es el correcto.",
		}
	if twrp:
		perfil["twrp"] = {k: twrp.get(k) for k in ("nombre", "oem", "downloadfolder", "supportstatus", "maintainer", "pagina") if twrp.get(k)}
	if ficha.get("is_ab_rdap"):
		perfil["particiones_dinamicas"] = True
	if not perfil["guias"]:
		del perfil["guias"]
	return perfil


def _previas(ficha: dict) -> list[str]:
	previa = ficha.get("before_recovery_install")
	if isinstance(previa, dict) and previa.get("instructions") == "boot_stack":
		return list(previa.get("partitions") or [])
	return []


def recetas_arquitectura(ficha: dict) -> str:
	arquitectura = ficha.get("architecture") or "arm64"
	if isinstance(arquitectura, dict):
		arquitectura = arquitectura.get("userspace") or arquitectura.get("cpu") or "arm64"
	return str(arquitectura)


RUTAS_ES = {"twrp_temporal": "TWRP (autónoma)", "lineage_recovery": "Lineage Recovery (guiada)", "grapheneos_fastboot": "fastboot (autónoma)"}
RUTAS_EN = {"twrp_temporal": "TWRP (autonomous)", "lineage_recovery": "Lineage Recovery (guided)", "grapheneos_fastboot": "fastboot (autonomous)"}
DESBLOQUEO_ES = {"fastboot": "orden de fastboot", "codigo": "código del fabricante", "externo": "herramienta del fabricante, antes", "ninguno": "ya desbloqueado", "samsung": "solo «Desbloqueo OEM»"}
DESBLOQUEO_EN = {"fastboot": "fastboot command", "codigo": "manufacturer code", "externo": "manufacturer tool, beforehand", "ninguno": "already unlocked", "samsung": "only \u201cOEM unlocking\u201d"}


def escribir_listas(perfiles: list[dict], hoy: str) -> None:
	"""``data/docs/compatibles.md`` y ``data/docs/en/compatibles.md``, por fabricante."""
	textos = {
		"es": (
			"# Teléfonos compatibles",
			f"Lista generada el {hoy} a partir de la wiki de LineageOS, la lista oficial de TWRP y la de GrapheneOS. "
			"«Autónoma» significa que, tras confirmar el desbloqueo con los botones, todo lo hace el PC; «guiada», que hay pulsaciones de botón en el recovery, explicadas por voz y comprobadas por USB. "
			"Solo el OnePlus 6 se ha probado en un teléfono real; el resto de perfiles se han generado a partir de las fuentes oficiales. Los Samsung son experimentales: no se han probado en ninguno.",
			"| Modelo | Nombre en clave | Sistemas | Rutas | Desbloqueo |",
			RUTAS_ES,
			DESBLOQUEO_ES,
			"Total: {n} modelos.",
		),
		"en": (
			"# Compatible phones",
			f"List generated on {hoy} from the LineageOS wiki, the official TWRP list and the GrapheneOS list. "
			"\u201cAutonomous\u201d means that, after confirming the unlock with the buttons, the PC does everything; \u201cguided\u201d means there are button presses in the recovery, explained by voice and checked over USB. "
			"Only the OnePlus 6 has been tested on a real phone; the other profiles were generated from the official sources. Samsung phones are experimental: none has been tested.",
			"| Model | Codename | Systems | Routes | Unlock |",
			RUTAS_EN,
			DESBLOQUEO_EN,
			"Total: {n} models.",
		),
	}
	for idioma, (titulo, intro, cabecera, rutas, desbloqueos, total) in textos.items():
		lineas = [titulo, "", intro, ""]
		fabricante_actual = None
		for perfil in perfiles:
			if perfil["fabricante"] != fabricante_actual:
				fabricante_actual = perfil["fabricante"]
				lineas += ["", f"## {fabricante_actual}", "", cabecera, "|---|---|---|---|---|"]
			sistemas = ", ".join(s["nombre"] for s in perfil["sistemas"])
			lista_rutas = ", ".join(rutas.get(r, r) for r in perfil["rutas_permitidas"] if r != "eos_recovery")
			desbloqueo = desbloqueos.get(perfil["desbloqueo"].get("tipo", ""), perfil["desbloqueo"].get("tipo", ""))
			lineas.append(f"| {perfil['nombre']} | {perfil['codename']} | {sistemas} | {lista_rutas} | {desbloqueo} |")
		lineas += ["", total.format(n=len(perfiles)), ""]
		destino = RAIZ / "data" / "docs" / ("compatibles.md" if idioma == "es" else "en/compatibles.md")
		destino.write_text("\n".join(lineas), encoding="utf-8")


MARCA_INICIO = "<!-- estadisticas:inicio (las escribe tools/generar_perfiles.py; no editar a mano) -->"
MARCA_FIN = "<!-- estadisticas:fin -->"
TIPOS_ES = {
	"phone": "teléfonos",
	"phone (slider)": "teléfonos con teclado deslizante",
	"foldable": "teléfonos plegables",
	"tablet": "tabletas",
	"set top box": "reproductores para el televisor",
	"tv": "televisores",
	"handheld game console": "consolas portátiles",
}


def _fila(etiqueta: str, n: int, total: int) -> str:
	return f"| {etiqueta} | {n} | {round(100 * n / total) if total else 0} % |"


def estadisticas_markdown(perfiles: list[dict], hoy: str) -> str:
	"""Sección de estadísticas del README (en español) a partir de los perfiles generados."""
	from collections import Counter

	total = len(perfiles)
	nombres = [{s["nombre"] for s in p["sistemas"]} for p in perfiles]
	con_lineage = sum("LineageOS" in n for n in nombres)
	con_graphene = sum("GrapheneOS" in n for n in nombres)
	con_los_dos = sum(len(n) == 2 for n in nombres)
	rutas = Counter(r for p in perfiles for r in set(p["rutas_permitidas"]) if r != "eos_recovery")
	samsung = sum(p["fabricante"].lower() == "samsung" for p in perfiles)
	mejores = Counter()
	for p in perfiles:
		ids = set(p["rutas_permitidas"])
		if "grapheneos_fastboot" in ids or "twrp_temporal" in ids:
			mejores["autonoma"] += 1
		else:
			mejores["guiada"] += 1
	desbloqueo = Counter(p["desbloqueo"].get("tipo", "") for p in perfiles)
	tipos = Counter(p.get("tipo", "phone") for p in perfiles)
	fabricantes = Counter(p["fabricante"] for p in perfiles)
	no_compatibles = Counter()
	todos = recetas.todos()
	for c in todos:
		if not c.compatible:
			motivo = c.motivo_no_compatible
			if "samloader" in motivo or "vbmeta" in motivo or ("Samsung" in motivo and "previos" in motivo):
				motivo = "Samsung con pasos previos especiales (vbmeta y restablecimiento)"
			elif "no usa fastboot estándar" in motivo:
				motivo = "método de instalación sin fastboot estándar (" + motivo.split("(", 1)[1].split(")", 1)[0] + ")"
			elif "wiki de LineageOS ni en la lista de GrapheneOS" in motivo:
				motivo = "sin ficha de instalación oficial"
			no_compatibles[motivo] += 1
	lineas = [
		MARCA_INICIO,
		"",
		f"### Estadísticas de compatibilidad ({hoy})",
		"",
		f"**{total} modelos compatibles**, de {len(todos)} que conocen las fuentes oficiales. Cada uno tiene su propio perfil en `data/catalogo/perfiles/generados/`.",
		"",
		"**Por sistema:**",
		"",
		"| Sistema | Modelos | Del total |",
		"|---|---|---|",
		_fila("LineageOS", con_lineage, total),
		_fila("GrapheneOS", con_graphene, total),
		_fila("Los dos (LineageOS y GrapheneOS)", con_los_dos, total),
		"",
		"**Por ruta de instalación** (un modelo puede tener varias):",
		"",
		"| Ruta | Modelos | Del total |",
		"|---|---|---|",
		_fila("TWRP arrancado desde el PC: autónoma", rutas["twrp_temporal"], total),
		_fila("Lineage Recovery: guiada por voz", rutas["lineage_recovery"], total),
		_fila("GrapheneOS por fastboot: autónoma", rutas["grapheneos_fastboot"], total),
		_fila("Lineage Recovery escrito en modo Download de Samsung (experimental)", samsung, total),
		"",
		"**Por autonomía de la mejor ruta:**",
		"",
		"| Autonomía | Modelos | Del total |",
		"|---|---|---|",
		_fila("Autónoma: tras confirmar el desbloqueo, todo lo hace el PC", mejores["autonoma"], total),
		_fila("Guiada: pulsaciones en el recovery, explicadas por voz", mejores["guiada"], total),
		"",
		"**Por desbloqueo del bootloader:**",
		"",
		"| Desbloqueo | Modelos | Del total |",
		"|---|---|---|",
	]
	for clave, n in desbloqueo.most_common():
		lineas.append(_fila(DESBLOQUEO_ES.get(clave, clave).replace("«", "").replace("»", ""), n, total))
	lineas += ["", "**Por tipo de aparato:**", "", "| Tipo | Modelos | Del total |", "|---|---|---|"]
	for clave, n in tipos.most_common():
		lineas.append(_fila(TIPOS_ES.get(str(clave).lower(), str(clave)), n, total))
	lineas += ["", f"**Por fabricante** ({len(fabricantes)} marcas):", "", "| Fabricante | Modelos | Del total |", "|---|---|---|"]
	for nombre, n in sorted(fabricantes.items(), key=lambda par: (-par[1], par[0].lower())):
		lineas.append(_fila(nombre, n, total))
	lineas += ["", f"**No compatibles todavía** ({sum(no_compatibles.values())} modelos):", "", "| Motivo | Modelos |", "|---|---|"]
	for motivo, n in no_compatibles.most_common():
		lineas.append(f"| {motivo} | {n} |")
	lineas += [
		"",
		"Probado en un teléfono real: solo el OnePlus 6 (ruta TWRP, 28-11-2026). Los demás perfiles se generan de las fuentes oficiales y la aplicación comprueba cada paso. La lista completa, modelo por modelo, está en [data/docs/compatibles.md](data/docs/compatibles.md).",
		"",
		MARCA_FIN,
	]
	return "\n".join(lineas)


def escribir_estadisticas(perfiles: list[dict], hoy: str) -> None:
	"""Sustituye en README.md lo que hay entre las dos marcas (o lo añade tras «Teléfonos compatibles»)."""
	readme = RAIZ / "README.md"
	texto = readme.read_text(encoding="utf-8")
	seccion = estadisticas_markdown(perfiles, hoy)
	if MARCA_INICIO in texto and MARCA_FIN in texto:
		antes = texto.split(MARCA_INICIO, 1)[0]
		despues = texto.split(MARCA_FIN, 1)[1]
		texto = antes + seccion + despues
	else:
		ancla = "### Lo que hay que saber antes"
		texto = texto.replace(ancla, seccion + "\n\n" + ancla, 1)
	readme.write_text(texto, encoding="utf-8")


def main() -> int:
	parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
	parser.add_argument("--destino", type=Path, default=CARPETA)
	argumentos = parser.parse_args()
	datos_wiki = json.loads((RAIZ / "data" / "catalogo" / "dispositivos_lineage.json").read_text(encoding="utf-8"))
	commit = datos_wiki.get("commit", "master")
	fichas = {cod: ficha_wiki(cod) for cod in {f.get("codename", c) for c, f in _fichas().items()}}
	gos = json.loads((RAIZ / "data" / "catalogo" / "grapheneos_dispositivos.json").read_text(encoding="utf-8")).get("dispositivos", {})
	revisados = {p.stem for p in (RAIZ / "data" / "catalogo" / "perfiles").glob("*.json")}
	hoy = date.today().isoformat()
	argumentos.destino.mkdir(parents=True, exist_ok=True)
	for viejo in argumentos.destino.glob("*.json"):
		viejo.unlink()
	escritos, sin_traducir, sistemas = 0, 0, {"LineageOS": 0, "GrapheneOS": 0, "ambos": 0}
	for codename in sorted(set(fichas) | set(gos), key=str.lower):
		perfil = perfil_de(codename, fichas.get(codename), commit, hoy)
		if perfil is None:
			continue
		if codename in revisados:
			perfil["revision"]["nota"] += " Hay un perfil revisado a mano para este modelo, que tiene prioridad."
		(argumentos.destino / f"{codename}.json").write_text(json.dumps(perfil, ensure_ascii=False, indent="\t") + "\n", encoding="utf-8")
		escritos += 1
		sin_traducir += not perfil["teclas_arranque"]["traduccion_completa"]
		nombres = {s["nombre"] for s in perfil["sistemas"]}
		if len(nombres) == 2:
			sistemas["ambos"] += 1
		for nombre in nombres:
			sistemas[nombre] += 1
	indice = sorted(
		(json.loads(p.read_text(encoding="utf-8")) for p in argumentos.destino.glob("*.json")),
		key=lambda p: (p["fabricante"].lower(), p["nombre"].lower()),
	)
	(argumentos.destino.parent / "indice_generados.json").write_text(
		json.dumps(
			{
				"esquema": 1,
				"generado": hoy,
				"nota": "Índice de los perfiles generados (tools/generar_perfiles.py).",
				"dispositivos": [{"codename": p["codename"], "fabricante": p["fabricante"], "nombre": p["nombre"], "sistemas": [s["nombre"] for s in p["sistemas"]], "resumen": p["resumen"]} for p in indice],
			},
			ensure_ascii=False,
			indent="\t",
		)
		+ "\n",
		encoding="utf-8",
	)
	escribir_listas(indice, hoy)
	escribir_estadisticas(indice, hoy)
	print(f"{escritos} perfiles; LineageOS {sistemas['LineageOS']}, GrapheneOS {sistemas['GrapheneOS']}, con los dos {sistemas['ambos']}; teclas con alguna frase sin traducir: {sin_traducir}")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
