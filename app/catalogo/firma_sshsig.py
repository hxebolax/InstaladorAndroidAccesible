"""Verificación de firmas SSHSIG (``ssh-keygen -Y sign``) con Ed25519, sin OpenSSH.

GrapheneOS firma sus imágenes de instalación así. Equivale a::

	ssh-keygen -Y verify -f allowed_signers -I contact@grapheneos.org -n "factory images" -s X.zip.sig < X.zip

Formato del blob (dentro del ASCII armor «BEGIN SSH SIGNATURE»)::

	"SSHSIG" | uint32 versión=1 | string clave | string namespace | string reservado
	| string hash_alg | string firma

Datos firmados: ``"SSHSIG" + string(namespace) + string(reservado) +
string(hash_alg) + string(H(mensaje))``. Comprobado con el zip real de tokay
(2 152 437 576 bytes) el 28-11-2026.
"""

from __future__ import annotations

import base64
import hashlib
import struct
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

# Clave publicada por GrapheneOS (https://releases.grapheneos.org/allowed_signers y
# grapheneos.org/install/cli). Incrustada: no se descarga junto con la imagen.
CLAVE_GRAPHENEOS = "AAAAC3NzaC1lZDI1NTE5AAAAIIUg/m5CoP83b0rfSCzYSVA4cw4ir49io5GPoxbgxdJE"
NAMESPACE_GRAPHENEOS = "factory images"


class FirmaInvalida(ValueError):
	"""La firma no es válida, no es de la clave esperada o está mal formada."""


@dataclass
class FirmaSsh:
	version: int
	clave: bytes  # blob de la clave pública (string("ssh-ed25519") + string(32 bytes))
	namespace: str
	reservado: bytes
	hash_alg: str
	firma: bytes  # 64 bytes Ed25519


def _leer_cadena(datos: bytes, posicion: int) -> tuple[bytes, int]:
	if posicion + 4 > len(datos):
		raise FirmaInvalida("firma truncada")
	(longitud,) = struct.unpack(">I", datos[posicion : posicion + 4])
	fin = posicion + 4 + longitud
	if fin > len(datos):
		raise FirmaInvalida("firma truncada")
	return datos[posicion + 4 : fin], fin


def _cadena(valor: bytes) -> bytes:
	return struct.pack(">I", len(valor)) + valor


def analizar(texto: str) -> FirmaSsh:
	"""Interpreta el archivo ``.sig`` (ASCII armor)."""
	lineas = [linea.strip() for linea in texto.strip().splitlines() if linea.strip() and not linea.startswith("-----")]
	try:
		blob = base64.b64decode("".join(lineas), validate=True)
	except (ValueError, base64.binascii.Error) as error:
		raise FirmaInvalida("la firma no es base64 válido") from error
	if blob[:6] != b"SSHSIG":
		raise FirmaInvalida("no es una firma SSHSIG")
	(version,) = struct.unpack(">I", blob[6:10])
	posicion = 10
	clave, posicion = _leer_cadena(blob, posicion)
	namespace, posicion = _leer_cadena(blob, posicion)
	reservado, posicion = _leer_cadena(blob, posicion)
	hash_alg, posicion = _leer_cadena(blob, posicion)
	firma_blob, posicion = _leer_cadena(blob, posicion)
	tipo, resto = _leer_cadena(firma_blob, 0)
	firma, _fin = _leer_cadena(firma_blob, resto)
	if tipo != b"ssh-ed25519" or len(firma) != 64:
		raise FirmaInvalida("solo se admiten firmas Ed25519")
	return FirmaSsh(version, clave, namespace.decode("utf-8", "replace"), reservado, hash_alg.decode("ascii", "replace"), firma)


def huella(clave_b64: str) -> str:
	"""Huella ``SHA256:...`` como la muestra ssh-keygen."""
	return "SHA256:" + base64.b64encode(hashlib.sha256(base64.b64decode(clave_b64)).digest()).decode().rstrip("=")


def verificar(
	archivo: Path,
	texto_firma: str,
	clave_b64: str = CLAVE_GRAPHENEOS,
	namespace: str = NAMESPACE_GRAPHENEOS,
	al_progresar: Callable[[int, int], None] | None = None,
) -> str:
	"""Verifica ``archivo`` con su firma. Devuelve la huella de la clave o lanza ``FirmaInvalida``."""
	from cryptography.exceptions import InvalidSignature
	from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

	firma = analizar(texto_firma)
	clave_esperada = base64.b64decode(clave_b64)
	if firma.version != 1:
		raise FirmaInvalida(f"versión de firma no admitida: {firma.version}")
	if firma.clave != clave_esperada:
		raise FirmaInvalida("la firma es de otra clave, no de la oficial")
	if firma.namespace != namespace:
		raise FirmaInvalida(f"espacio de nombres inesperado: {firma.namespace}")
	if firma.hash_alg not in ("sha512", "sha256"):
		raise FirmaInvalida(f"algoritmo de hash no admitido: {firma.hash_alg}")
	resumen = hashlib.new(firma.hash_alg)
	total = archivo.stat().st_size
	hecho = 0
	with open(archivo, "rb") as entrada:
		while bloque := entrada.read(4 * 1024 * 1024):
			resumen.update(bloque)
			hecho += len(bloque)
			if al_progresar:
				al_progresar(hecho, total)
	datos = b"SSHSIG" + _cadena(namespace.encode()) + _cadena(firma.reservado) + _cadena(firma.hash_alg.encode()) + _cadena(resumen.digest())
	tipo, resto = _leer_cadena(firma.clave, 0)
	clave_cruda, _fin = _leer_cadena(firma.clave, resto)
	if tipo != b"ssh-ed25519":
		raise FirmaInvalida("la clave no es Ed25519")
	try:
		Ed25519PublicKey.from_public_bytes(clave_cruda).verify(firma.firma, datos)
	except InvalidSignature as error:
		raise FirmaInvalida("la firma NO corresponde a este archivo") from error
	return huella(clave_b64)


def firmar_para_pruebas(archivo: Path, clave_privada, namespace: str = NAMESPACE_GRAPHENEOS) -> tuple[str, str]:
	"""Genera una firma SSHSIG (solo para pruebas automáticas, con una clave de prueba)."""
	from cryptography.hazmat.primitives import serialization

	publica = clave_privada.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
	clave_blob = _cadena(b"ssh-ed25519") + _cadena(publica)
	resumen = hashlib.sha512(archivo.read_bytes()).digest()
	datos = b"SSHSIG" + _cadena(namespace.encode()) + _cadena(b"") + _cadena(b"sha512") + _cadena(resumen)
	firma = clave_privada.sign(datos)
	blob = b"SSHSIG" + struct.pack(">I", 1) + _cadena(clave_blob) + _cadena(namespace.encode()) + _cadena(b"") + _cadena(b"sha512") + _cadena(_cadena(b"ssh-ed25519") + _cadena(firma))
	codificado = base64.b64encode(blob).decode()
	cuerpo = "\n".join(codificado[i : i + 70] for i in range(0, len(codificado), 70))
	return f"-----BEGIN SSH SIGNATURE-----\n{cuerpo}\n-----END SSH SIGNATURE-----\n", base64.b64encode(clave_blob).decode()
