"""Descarga, verificación e inspección de artefactos (ROM, recovery, GApps, herramientas).

- Descarga por HTTPS a ``.parcial`` reanudable y renombrado atómico (agente de red).
- Integridad: se compara con el hash PUBLICADO por la fuente (SHA-256, o SHA-1
  o MD5 si es lo único que publica, avisando de que son más débiles). Un hash
  calculado localmente solo es una huella: no certifica el origen.
- Inspección de ZIP de ROM: ``META-INF/com/android/metadata`` debe decir
  ``pre-device`` igual al teléfono. Un nombre de archivo correcto no basta.
- Extracción segura de una imagen dentro de un ZIP (OrangeFox, recovery de
  /e/OS): sin rutas absolutas ni «..», y con tamaño máximo.
"""

from __future__ import annotations

import builtins
import hashlib
import json
import logging
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from app.catalogo.modelos import Artefacto
from app.core import descargas, paths, red

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


TAMANO_MAXIMO_IMAGEN = 512 * 1024 * 1024
SUFIJO_VERIFICACION = ".verificado.json"


@dataclass
class Verificacion:
	"""Resultado de comprobar un archivo descargado."""

	correcto: bool
	algoritmo: str | None
	esperado: str | None
	calculado_sha256: str
	mensaje: str


def carpeta_de(codename: str) -> Path:
	carpeta = paths.ruta_descargas() / descargas.nombre_seguro(codename)
	carpeta.mkdir(parents=True, exist_ok=True)
	return carpeta


def ruta_local(codename: str, artefacto: Artefacto) -> Path:
	return carpeta_de(codename) / descargas.nombre_seguro(artefacto.nombre)


def huellas(ruta: Path, al_progresar: Callable[[int, int], None] | None = None) -> dict[str, str]:
	"""SHA-256, SHA-1 y MD5 en una sola lectura por bloques (sin cargar el ZIP en memoria)."""
	algoritmos = {"sha256": hashlib.sha256(), "sha1": hashlib.sha1(), "md5": hashlib.md5()}  # noqa: S324 - se comparan con lo publicado
	total = ruta.stat().st_size
	hecho = 0
	with open(ruta, "rb") as archivo:
		while bloque := archivo.read(4 * 1024 * 1024):
			for calculo in algoritmos.values():
				calculo.update(bloque)
			hecho += len(bloque)
			if al_progresar:
				al_progresar(hecho, total)
	return {nombre: calculo.hexdigest() for nombre, calculo in algoritmos.items()}


def _verificar_firma_grapheneos(ruta: Path, artefacto: Artefacto, al_progresar) -> Verificacion:
	"""Firma SSHSIG de GrapheneOS con la clave oficial incrustada (no la que venga con la descarga)."""
	from app.catalogo import firma_sshsig

	try:
		respuesta = red.sesion_de_hilo().get(artefacto.firma_url, timeout=30)
		respuesta.raise_for_status()
		huella_clave = firma_sshsig.verificar(ruta, respuesta.text, al_progresar=al_progresar)
		resultado = Verificacion(True, "sshsig", huella_clave, "", _("Firma oficial de GrapheneOS comprobada (clave {huella}).").format(huella=huella_clave))
	except firma_sshsig.FirmaInvalida as error:
		resultado = Verificacion(False, "sshsig", None, "", _("¡La firma de GrapheneOS NO es válida ({motivo})! No se usará.").format(motivo=error))
	except Exception as error:  # noqa: BLE001 - sin firma descargada no se da por bueno
		log.warning("No se pudo descargar o leer la firma %s", artefacto.firma_url, exc_info=True)
		resultado = Verificacion(False, "sshsig", None, "", _("No se pudo comprobar la firma de GrapheneOS: {e}").format(e=error))
	try:
		ruta.with_name(ruta.name + SUFIJO_VERIFICACION).write_text(
			json.dumps({"archivo": ruta.name, "origen": artefacto.origen, "url": red.redactar_url(artefacto.url), "algoritmo": "sshsig", "esperado": resultado.esperado, "correcto": resultado.correcto}, ensure_ascii=False, indent=1),
			encoding="utf-8",
		)
	except OSError:
		log.warning("No se pudo guardar la verificación de %s", ruta, exc_info=True)
	return resultado


def verificar(ruta: Path, artefacto: Artefacto, al_progresar: Callable[[int, int], None] | None = None) -> Verificacion:
	"""Compara el archivo con el hash publicado y guarda el resultado junto a él."""
	if not ruta.is_file():
		return Verificacion(False, None, None, "", _("El archivo no existe."))
	if artefacto.tamano and ruta.stat().st_size != artefacto.tamano:
		return Verificacion(False, None, None, "", _("El tamaño no coincide con el publicado ({esperado} bytes).").format(esperado=artefacto.tamano))
	if artefacto.firma_tipo == "sshsig-grapheneos" and artefacto.firma_url:
		return _verificar_firma_grapheneos(ruta, artefacto, al_progresar)
	calculadas = huellas(ruta, al_progresar)
	publicado = artefacto.hash_mas_fuerte
	if publicado is None:
		resultado = Verificacion(
			False,
			None,
			None,
			calculadas["sha256"],
			_("La fuente no publica ningún hash: solo se ha calculado la huella local {huella}. No se puede comprobar que el archivo sea el original.").format(huella=calculadas["sha256"]),
		)
	else:
		algoritmo, esperado = publicado
		correcto = calculadas[algoritmo] == esperado
		debil = _(" (suma débil: la fuente no publica SHA-256)") if algoritmo != "sha256" else ""
		mensaje = (
			_("Integridad comprobada con {algoritmo}{debil}.").format(algoritmo=algoritmo.upper(), debil=debil)
			if correcto
			else _("¡El archivo NO coincide con el {algoritmo} publicado! No se usará.").format(algoritmo=algoritmo.upper())
		)
		resultado = Verificacion(correcto, algoritmo, esperado, calculadas["sha256"], mensaje)
	try:
		ruta.with_name(ruta.name + SUFIJO_VERIFICACION).write_text(
			json.dumps(
				{"archivo": ruta.name, "origen": artefacto.origen, "url": red.redactar_url(artefacto.url), "algoritmo": resultado.algoritmo, "esperado": resultado.esperado, "sha256_local": calculadas["sha256"], "correcto": resultado.correcto},
				ensure_ascii=False,
				indent=1,
			),
			encoding="utf-8",
		)
	except OSError:
		log.warning("No se pudo guardar la verificación de %s", ruta, exc_info=True)
	return resultado


def verificacion_guardada(ruta: Path) -> dict | None:
	"""Lo que se comprobó la última vez (para no recalcular hashes de 1 GB a cada paso)."""
	try:
		return json.loads(ruta.with_name(ruta.name + SUFIJO_VERIFICACION).read_text(encoding="utf-8"))
	except (OSError, ValueError):
		return None


def descargar(
	artefacto: Artefacto,
	codename: str,
	al_progresar: Callable[[int, int | None], None] | None = None,
	cancelacion=None,
) -> Path:
	"""Descarga (o reanuda) y devuelve la ruta. La verificación se hace aparte con ``verificar``."""
	destino = ruta_local(codename, artefacto)
	sesion = None
	if artefacto.cabeceras:
		sesion = red.crear_sesion()
		sesion.headers.update(artefacto.cabeceras)
	if destino.is_file():
		guardada = verificacion_guardada(destino)
		if guardada and guardada.get("correcto"):
			return destino
	descargas.descargar(
		artefacto.url,
		destino,
		sha256=artefacto.sha256,
		al_progresar=al_progresar,
		cancelacion=cancelacion,
		sesion=sesion,
		sobrescribir=True,
	)
	return destino


# ── Inspección de ZIP ────────────────────────────────────────────────────────


def metadatos_ota(ruta_zip: Path) -> dict[str, str]:
	"""``META-INF/com/android/metadata`` como diccionario (vacío si no existe)."""
	try:
		with zipfile.ZipFile(ruta_zip) as archivo:
			try:
				texto = archivo.read("META-INF/com/android/metadata").decode("utf-8", errors="replace")
			except KeyError:
				return {}
	except (OSError, zipfile.BadZipFile):
		return {}
	datos = {}
	for linea in texto.splitlines():
		if "=" in linea:
			clave, _sep, valor = linea.partition("=")
			datos[clave.strip()] = valor.strip()
	return datos


def comprobar_rom(ruta_zip: Path, codename: str, alias: list[str] | None = None) -> tuple[bool | None, str]:
	"""¿El paquete es para este teléfono? ``None`` si el ZIP no lo declara."""
	if not zipfile.is_zipfile(ruta_zip):
		return False, _("El archivo no es un ZIP válido.")
	metadatos = metadatos_ota(ruta_zip)
	declarados = [d.strip().lower() for d in metadatos.get("pre-device", "").split(",") if d.strip()]
	if not declarados:
		return None, _("El paquete no declara para qué teléfono es (pre-device). Se confía en el catálogo.")
	validos = {codename.lower(), *(a.lower() for a in (alias or []))}
	if validos & set(declarados):
		tipo = metadatos.get("ota-type", "")
		return True, _("El paquete declara ser para {dispositivo}{tipo}.").format(dispositivo=", ".join(declarados), tipo=f" ({tipo})" if tipo else "")
	return False, _("¡El paquete es para {otros}, no para {codename}! No se instalará.").format(otros=", ".join(declarados), codename=codename)


def extraer_imagen(ruta_zip: Path, destino: Path, preferido: str | None = None) -> Path:
	"""Extrae la imagen ``.img`` de un ZIP con comprobaciones de seguridad."""
	with zipfile.ZipFile(ruta_zip) as archivo:
		candidatos = [i for i in archivo.infolist() if i.filename.lower().endswith(".img") and not i.is_dir()]
		if preferido:
			candidatos.sort(key=lambda i: 0 if preferido.lower() in i.filename.lower() else 1)
		if not candidatos:
			raise ValueError(_("El ZIP no contiene ninguna imagen .img."))
		elegido = candidatos[0]
		ruta = PurePosixPath(elegido.filename)
		if ruta.is_absolute() or ".." in ruta.parts:
			raise ValueError(_("El ZIP contiene una ruta peligrosa: {ruta}").format(ruta=elegido.filename))
		if elegido.file_size > TAMANO_MAXIMO_IMAGEN:
			raise ValueError(_("La imagen del ZIP es desproporcionadamente grande."))
		destino.parent.mkdir(parents=True, exist_ok=True)
		temporal = destino.with_name(destino.name + ".tmp")
		with archivo.open(elegido) as origen, open(temporal, "wb") as salida:
			while bloque := origen.read(1024 * 1024):
				salida.write(bloque)
		temporal.replace(destino)
		return destino
