"""Utilidades comunes de los proveedores del catálogo.

Un proveedor consulta METADATOS (JSON, XML, listados) y devuelve opciones con
sus artefactos y hashes publicados. Nunca convierte texto descargado en
órdenes: las recetas son código revisado de ``app/motor``.

Si una web no responde, el proveedor lanza ``ProveedorNoDisponible`` y la
interfaz dice «no se pudo comprobar», nunca «no hay actualizaciones».
"""

from __future__ import annotations

import builtins
import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

from app.core import red

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


class ProveedorNoDisponible(Exception):
	"""El proveedor no respondió o respondió algo inesperado."""

	def __init__(self, proveedor: str, motivo: str) -> None:
		super().__init__(f"{proveedor}: {motivo}")
		self.proveedor = proveedor
		self.motivo = motivo

	@property
	def mensaje_usuario(self) -> str:
		return _("No se pudo comprobar {proveedor}: {motivo}").format(proveedor=self.proveedor, motivo=self.motivo)


TIEMPO_CONSULTA = 30.0
_PATRON_HEX = {"sha256": re.compile(r"^[0-9a-f]{64}$"), "sha1": re.compile(r"^[0-9a-f]{40}$"), "md5": re.compile(r"^[0-9a-f]{32}$")}


def ahora_iso() -> str:
	"""Fecha y hora de la consulta en UTC (se guarda con cada resultado)."""
	return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def hash_valido(algoritmo: str, valor: str | None) -> str | None:
	"""Devuelve el hash en minúsculas si tiene el formato correcto; si no, ``None``."""
	if not valor:
		return None
	valor = valor.strip().lower()
	if valor.startswith(f"{algoritmo}:"):
		valor = valor.split(":", 1)[1]
	return valor if _PATRON_HEX[algoritmo].match(valor) else None


def leer_suma(texto: str, nombre: str | None = None) -> str | None:
	"""Primer hash de un archivo ``.sha256sum`` (``<hex>  <nombre>``).

	Si se da ``nombre`` y la línea trae otro nombre, se devuelve igualmente el
	hash, pero la discrepancia queda en el registro (caso DerpFest).
	"""
	for linea in texto.splitlines():
		partes = linea.strip().split()
		if not partes:
			continue
		candidato = partes[0].lower().lstrip("\\")
		if len(candidato) in (32, 40, 64) and all(c in "0123456789abcdef" for c in candidato):
			if nombre and len(partes) > 1 and partes[-1].lstrip("*") != nombre:
				log.warning("La suma publicada nombra «%s» y no «%s».", partes[-1], nombre)
			return candidato
	return None


def obtener(url: str, proveedor: str, *, cabeceras: dict[str, str] | None = None, rango: str | None = None):
	"""GET con tiempo máximo y errores convertidos en ``ProveedorNoDisponible``."""
	sesion = red.sesion_de_hilo()
	encabezados = dict(cabeceras or {})
	if rango:
		encabezados["Range"] = rango
	try:
		respuesta = sesion.get(url, headers=encabezados, timeout=TIEMPO_CONSULTA, allow_redirects=True)
	except Exception as error:  # noqa: BLE001 - cualquier fallo de red se explica igual
		clasificado = red.clasificar_error(error)
		raise ProveedorNoDisponible(proveedor, clasificado.mensaje) from error
	if respuesta.status_code >= 400:
		raise ProveedorNoDisponible(proveedor, _("el servidor respondió con el código {codigo}").format(codigo=respuesta.status_code))
	return respuesta


def obtener_json(url: str, proveedor: str, **opciones) -> Any:
	"""GET que devuelve JSON o lanza ``ProveedorNoDisponible``."""
	cabeceras = {"Accept": "application/json", **opciones.pop("cabeceras", {})}
	respuesta = obtener(url, proveedor, cabeceras=cabeceras, **opciones)
	try:
		return respuesta.json()
	except (ValueError, json.JSONDecodeError) as error:
		raise ProveedorNoDisponible(proveedor, _("la respuesta no es JSON válido")) from error


def obtener_texto(url: str, proveedor: str, **opciones) -> str:
	"""GET que devuelve texto."""
	return obtener(url, proveedor, **opciones).text


def fecha_desde_epoch(valor: Any) -> str | None:
	"""``1795569483`` → ``2026-11-25``."""
	try:
		return datetime.fromtimestamp(float(valor), UTC).strftime("%Y-%m-%d")
	except (TypeError, ValueError, OSError):
		return None
