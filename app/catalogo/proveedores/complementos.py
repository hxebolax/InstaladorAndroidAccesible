"""Proveedores de complementos: GApps (MindTheGapps, NikGApps, LiteGApps) y voces (F-Droid).

El contenido de cada paquete se describe con lo comprobado en sus
manifiestos (MindTheGapps: directorio del ZIP; NikGApps: su índice JSON).
"""

from __future__ import annotations

import builtins
import logging

from app.catalogo.modelos import Artefacto, PaqueteComplemento
from app.catalogo.proveedores.comun import ProveedorNoDisponible, hash_valido, obtener_json

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


def N_(texto: str) -> str:
	return texto


# Versión de Android → versión de MindTheGapps.
VERSIONES_MTG = {"14": "14.0.0", "15": "15.0.0", "16": "16.0.0", "17": "17.0.0"}
URL_MTG = "https://api.github.com/repos/MindTheGapps/{version}-{arquitectura}/releases/latest"

CONTENIDO_MTG = [
	N_("Servicios de Google Play (GmsCore) y Google Services Framework"),
	N_("Google Play Store"),
	N_("Asistente de configuración de Google (SetupWizard) y restauración de copias"),
	N_("TalkBack (Android Accessibility Suite): lector de pantalla"),
	N_("Servicios de voz de Google (Google TTS): síntesis de voz, también en español"),
	N_("Atajo de accesibilidad preparado: mantener las dos teclas de volumen activa TalkBack en el asistente"),
	N_("Búsqueda de Google y Asistente"),
	N_("Sincronización de contactos y calendario, Exchange, Bienestar digital, Android Auto (mínimo)"),
	N_("No incluye Gboard (el teclado de Google)"),
]


def mindthegapps(android: str, arquitectura: str = "arm64") -> PaqueteComplemento:
	"""Última publicación de MindTheGapps para esa versión de Android."""
	version = VERSIONES_MTG.get(android.split(".")[0])
	if not version:
		raise ProveedorNoDisponible("MindTheGapps", _("no hay paquete para Android {android}").format(android=android))
	datos = obtener_json(URL_MTG.format(version=version, arquitectura=arquitectura), "MindTheGapps", cabeceras={"Accept": "application/vnd.github+json"})
	zip_ = next((a for a in datos.get("assets", []) if str(a.get("name", "")).endswith(".zip")), None)
	if zip_ is None:
		raise ProveedorNoDisponible("MindTheGapps", _("la publicación no trae el ZIP"))
	artefacto = Artefacto(
		nombre=str(zip_.get("name")),
		url=str(zip_.get("browser_download_url")),
		tipo="gapps",
		tamano=zip_.get("size"),
		sha256=hash_valido("sha256", zip_.get("digest")),
		origen="github.com/MindTheGapps",
		fecha=str(datos.get("published_at", ""))[:10] or None,
	)
	return PaqueteComplemento(
		id=f"mtg-{version}-{arquitectura}",
		familia="mindthegapps",
		nombre="MindTheGapps",
		variante=str(datos.get("tag_name", version)),
		android=android,
		arquitectura=arquitectura,
		artefacto=artefacto,
		contenido=[_(c) for c in CONTENIDO_MTG],
		incluye_lector=True,
		incluye_voz=True,
		recomendado=True,
		notas=[_("Es el paquete que recomienda LineageOS. Se instala antes del primer arranque; el recovery avisará de que la firma no es la de LineageOS (es lo esperado).")],
		fuente=URL_MTG.format(version=version, arquitectura=arquitectura),
	)


# ── NikGApps ─────────────────────────────────────────────────────────────────

URL_NIK_REF = "https://api.github.com/repos/nikgapps/nikgapps-packages/git/ref/heads/main"
URL_NIK_BASE = "https://raw.githubusercontent.com/nikgapps/nikgapps-packages/{sha}/"

CONTENIDO_NIK = {
	"core": [N_("Servicios de Google Play, Google Services Framework y Play Store"), N_("Sincronización de contactos y calendario")],
	"basic": [N_("Todo lo de core"), N_("Servicios del operador, Bienestar digital, Reloj, Contactos, Teléfono y Mensajes de Google")],
	"omni": [N_("Todo lo de basic"), N_("Gboard, Drive, Calculadora, Calendario, Keep, Maps, Fotos"), N_("Asistente de configuración de Google y restauración de copias")],
	"stock": [N_("Todo lo de omni"), N_("Archivos, Grabadora, Gemini, Sonidos, Google TTS (voz), Markup, Play Juegos")],
	"full": [N_("Todo lo de stock"), N_("Android Auto, Gmail, Chrome, WebView de Google, Feedback")],
	"go": [N_("Servicios mínimos y aplicaciones Go, para teléfonos con poca memoria")],
}


def nikgapps(android: str, arquitectura: str = "arm64-v8a") -> list[PaqueteComplemento]:
	"""Variantes y complementos de NikGApps desde su índice JSON (con SHA-256)."""
	referencia = obtener_json(URL_NIK_REF, "NikGApps", cabeceras={"Accept": "application/vnd.github+json"})
	sha = (referencia.get("object") or {}).get("sha")
	if not sha:
		raise ProveedorNoDisponible("NikGApps", _("no se pudo leer el índice"))
	base = URL_NIK_BASE.format(sha=sha)
	indice = obtener_json(base + "releases/index.json", "NikGApps")
	mayor = android.split(".")[0]
	ultima = (((indice.get("latest") or {}).get(mayor) or {}).get("stable") or {}).get(arquitectura)
	publicacion = next((r for r in indice.get("releases", []) if r.get("id") == ultima), None)
	if not publicacion or not publicacion.get("manifest"):
		raise ProveedorNoDisponible("NikGApps", _("no hay paquetes verificables para Android {android}").format(android=android))
	manifiesto = obtener_json(base + publicacion["manifest"], "NikGApps")
	archivos = ((manifiesto.get("sourceforge") or {}).get("files")) or []
	paquetes = []
	for archivo in archivos:
		nombre = str(archivo.get("fileName", ""))
		tipo = archivo.get("kind")
		if tipo not in ("preset", "addon") or "-arm64-" not in nombre and tipo == "preset":
			continue
		artefacto = Artefacto(
			nombre=nombre,
			url=str(archivo.get("downloadUrl")),
			tipo="gapps" if tipo == "preset" else "addon",
			tamano=archivo.get("size"),
			sha256=hash_valido("sha256", archivo.get("sha256")),
			origen="sourceforge.net (NikGApps)",
			fecha=str(publicacion.get("createdAt", ""))[:10] or None,
		)
		if tipo == "preset":
			variante = nombre.split("-")[1] if nombre.count("-") > 2 else nombre
			contenido = [_(c) for c in CONTENIDO_NIK.get(variante, [])]
			paquetes.append(
				PaqueteComplemento(
					id=f"nik-{mayor}-{variante}",
					familia="nikgapps",
					nombre="NikGApps",
					variante=variante,
					android=mayor,
					arquitectura="arm64",
					artefacto=artefacto,
					contenido=contenido,
					incluye_lector=False,
					incluye_voz=variante in ("stock", "full"),
					notas=[_("No incluye TalkBack: añada también el complemento GoogleTalkback de NikGApps.")],
					fuente=base + publicacion["manifest"],
				)
			)
		else:
			nombre_addon = nombre.replace("NikGapps-Addon-", "").rsplit("-", 2)[0]
			if not any(clave in nombre_addon for clave in ("Talkback", "TTS")):
				continue  # solo se ofrecen los complementos de accesibilidad
			es_lector = "Talkback" in nombre_addon
			paquetes.append(
				PaqueteComplemento(
					id=f"nik-{mayor}-addon-{nombre_addon}",
					familia="nikgapps",
					nombre="NikGApps complemento",
					variante=nombre_addon,
					android=mayor,
					arquitectura="arm64",
					artefacto=artefacto,
					contenido=[_("TalkBack (Android Accessibility Suite)") if es_lector else _("Servicios de voz de Google (Google TTS)")],
					incluye_lector=es_lector,
					incluye_voz=not es_lector,
					notas=[_("Complemento suelto: sirve también sin GApps completas (por ejemplo, con LineageOS para microG).")],
					fuente=base + publicacion["manifest"],
				)
			)
	return paquetes


# ── LiteGApps ────────────────────────────────────────────────────────────────

URL_LITE = "https://api.github.com/repos/litegapps/litegapps/releases/latest"


def litegapps(android: str) -> list[PaqueteComplemento]:
	"""LiteGApps (variante Lite) desde sus publicaciones de GitHub."""
	datos = obtener_json(URL_LITE, "LiteGApps", cabeceras={"Accept": "application/vnd.github+json"})
	paquetes = []
	mayor = android.split(".")[0]
	for activo in datos.get("assets", []):
		nombre = str(activo.get("name", ""))
		if nombre.endswith(".zip") and "arm64" in nombre and f"-{mayor}.0-" in nombre:
			paquetes.append(
				PaqueteComplemento(
					id=f"lite-{mayor}",
					familia="litegapps",
					nombre="LiteGApps",
					variante="Lite",
					android=mayor,
					arquitectura="arm64",
					artefacto=Artefacto(
						nombre=nombre,
						url=str(activo.get("browser_download_url")),
						tipo="gapps",
						tamano=activo.get("size"),
						sha256=hash_valido("sha256", activo.get("digest")),
						origen="github.com/litegapps",
					),
					contenido=[_("Servicios de Google Play y Play Store en versión reducida")],
					incluye_lector=None,
					incluye_voz=None,
					notas=[_("No se ha comprobado que incluya TalkBack ni voz: no se recomienda para el primer arranque accesible.")],
					fuente=URL_LITE,
				)
			)
	return paquetes


# ── Voces libres (F-Droid) ───────────────────────────────────────────────────

URL_FDROID_PAQUETE = "https://f-droid.org/api/v1/packages/{paquete}"
URL_FDROID_APK = "https://f-droid.org/repo/{paquete}_{codigo}.apk"
VOCES_FDROID = {
	"com.reecedunn.espeak": (N_("eSpeak NG"), N_("Voz sintética libre y sin conexión, con español. Suena robótica pero no necesita Internet ni cuenta.")),
	"com.github.olga_yakovleva.rhvoice.android": (N_("RHVoice"), N_("Voz libre más natural; la voz española (Mateo, latinoamericana) puede necesitar descargarse desde la propia aplicación.")),
}

# Hashes comprobados el 28-11-2026 en el índice oficial de F-Droid (index-v2.json).
HASHES_FDROID_CONOCIDOS = {
	("com.reecedunn.espeak", 22): "0a7822fec54d7f7ae759ffedc9afeaa77f809587b171fb2101998787821ec790",
	("com.github.olga_yakovleva.rhvoice.android", 118050): "1525dec5a14e3bb229b2eafdc0afff6963da9240905ea4c09cd6602c44e5cf39",
}


def voz_fdroid(paquete: str) -> PaqueteComplemento:
	"""APK de una voz libre de F-Droid. El hash se toma del índice firmado de F-Droid."""
	nombre, descripcion = VOCES_FDROID[paquete]
	datos = obtener_json(URL_FDROID_PAQUETE.format(paquete=paquete), "F-Droid")
	codigo = int(datos.get("suggestedVersionCode") or 0)
	sha256 = HASHES_FDROID_CONOCIDOS.get((paquete, codigo))
	return PaqueteComplemento(
		id=f"fdroid-{paquete}",
		familia="voz",
		nombre=_(nombre),
		variante=str(codigo),
		android="5+",
		arquitectura="todas",
		artefacto=Artefacto(nombre=f"{paquete}_{codigo}.apk", url=URL_FDROID_APK.format(paquete=paquete, codigo=codigo), tipo="apk", sha256=sha256, origen="f-droid.org"),
		contenido=[_(descripcion)],
		incluye_lector=False,
		incluye_voz=True,
		notas=[] if sha256 else [_("Versión nueva en F-Droid: su hash se comprobará contra el índice de F-Droid antes de instalarla.")],
		fuente=URL_FDROID_PAQUETE.format(paquete=paquete),
		tipo_instalacion="apk",
	)
