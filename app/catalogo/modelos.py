"""Modelos del catálogo: artefactos, ROMs, recoveries y paquetes de complementos.

Estados de cualificación (del informe): descubierto → documentado →
descargado → integridad comprobada → probado en hardware → cualificado para
autonomía. Un paquete puede ser oficial y no estar cualificado por esta
aplicación; la interfaz lo dice siempre.
"""

from __future__ import annotations

import builtins
from dataclasses import asdict, dataclass, field
from enum import Enum


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


class Cualificacion(str, Enum):
	"""Hasta dónde se ha comprobado una opción."""

	DESCUBIERTA = "descubierta"
	DOCUMENTADA = "documentada"
	REVISADA = "revisada"
	PROBADA_HARDWARE = "probada_hardware"
	CUALIFICADA = "cualificada"

	@property
	def descripcion(self) -> str:
		return {
			Cualificacion.DESCUBIERTA: _("Descubierta: encontrada en un proveedor, sin revisar"),
			Cualificacion.DOCUMENTADA: _("Documentada: hay una guía oficial, la receta se genera automáticamente"),
			Cualificacion.REVISADA: _("Revisada: receta escrita y revisada a mano a partir de la guía oficial, sin probar en este teléfono"),
			Cualificacion.PROBADA_HARDWARE: _("Probada en hardware real con estas imágenes"),
			Cualificacion.CUALIFICADA: _("Cualificada para instalación autónoma, incluido el primer arranque accesible"),
		}[self]

	@property
	def nivel(self) -> int:
		return list(Cualificacion).index(self)


@dataclass
class Artefacto:
	"""Un archivo descargable con su procedencia e integridad esperada."""

	nombre: str
	url: str
	tipo: str  # rom, boot, dtbo, vbmeta, recovery, gapps, addon, herramienta, apk
	tamano: int | None = None
	sha256: str | None = None
	sha1: str | None = None
	md5: str | None = None
	origen: str = ""
	fecha: str | None = None
	cabeceras: dict[str, str] = field(default_factory=dict)
	contenido_zip: str | None = None  # imagen dentro de un ZIP (OrangeFox, recovery de /e/OS)
	firma_url: str | None = None  # firma separada (GrapheneOS: .zip.sig en formato SSHSIG)
	firma_tipo: str | None = None  # «sshsig-grapheneos»

	@property
	def tiene_hash_publicado(self) -> bool:
		return bool(self.sha256 or self.sha1 or self.md5 or self.firma_tipo)

	@property
	def hash_mas_fuerte(self) -> tuple[str, str] | None:
		"""(algoritmo, valor) del mejor hash publicado."""
		for algoritmo in ("sha256", "sha1", "md5"):
			valor = getattr(self, algoritmo)
			if valor:
				return algoritmo, valor.lower()
		return None

	def a_diccionario(self) -> dict:
		return asdict(self)

	@classmethod
	def desde_diccionario(cls, datos: dict) -> Artefacto:
		campos = {k: v for k, v in datos.items() if k in cls.__dataclass_fields__}
		return cls(**campos)


@dataclass
class OpcionRom:
	"""Una ROM instalable (o mostrable) para un teléfono concreto."""

	id: str
	proyecto: str
	codename: str
	version: str
	android: str
	fecha: str | None
	parche: str | None
	canal: str
	artefactos: list[Artefacto]
	receta: str  # familia de receta: lineage_recovery, twrp_temporal, eos_recovery...
	cualificacion: Cualificacion = Cualificacion.DESCUBIERTA
	recovery_propio: str | None = None  # tipo de artefacto con el recovery de la ROM
	incluye_gapps: bool = False
	incluye_lector: bool | None = None  # ¿trae TalkBack u otro lector? None = no se sabe
	firmware_requerido: str | None = None
	notas: list[str] = field(default_factory=list)
	incidencias: list[str] = field(default_factory=list)
	fuente: str = ""
	consultado: str | None = None

	def artefacto(self, tipo: str) -> Artefacto | None:
		return next((a for a in self.artefactos if a.tipo == tipo), None)

	@property
	def nombre_visible(self) -> str:
		return f"{self.proyecto} {self.version} (Android {self.android})"

	def descripcion(self) -> str:
		"""Texto completo para el lector de pantalla."""
		lineas = [
			self.nombre_visible,
			_("Canal: {canal}").format(canal=self.canal),
			_("Fecha de compilación: {fecha}").format(fecha=self.fecha or _("desconocida")),
			_("Parche de seguridad de Android: {parche}").format(parche=self.parche or _("desconocido")),
			_("Estado en esta aplicación: {estado}").format(estado=self.cualificacion.descripcion),
		]
		if self.firmware_requerido:
			lineas.append(_("Firmware del fabricante requerido: {fw}").format(fw=self.firmware_requerido))
		if self.incluye_gapps:
			lineas.append(_("Ya incluye los servicios de Google: no instale otro paquete de GApps."))
		if self.incluye_lector is True:
			lineas.append(_("Incluye lector de pantalla."))
		elif self.incluye_lector is False:
			lineas.append(_("No incluye lector de pantalla: necesitará un paquete que lo aporte para el primer arranque."))
		for artefacto in self.artefactos:
			hash_ = artefacto.hash_mas_fuerte
			huella = f"{hash_[0].upper()} {hash_[1]}" if hash_ else _("sin hash publicado")
			tamano = f"{artefacto.tamano / 1048576:.1f} MB" if artefacto.tamano else _("tamaño desconocido")
			lineas.append(_("Archivo {nombre}: {tamano}, {huella}").format(nombre=artefacto.nombre, tamano=tamano, huella=huella))
		lineas.extend(self.notas)
		if self.incidencias:
			lineas.append(_("Problemas conocidos:"))
			lineas.extend(f"- {i}" for i in self.incidencias)
		lineas.append(_("Fuente: {fuente}").format(fuente=self.fuente))
		if self.consultado:
			lineas.append(_("Consultado: {fecha}").format(fecha=self.consultado))
		return "\n".join(lineas)

	def a_diccionario(self) -> dict:
		datos = asdict(self)
		datos["cualificacion"] = self.cualificacion.value
		return datos

	@classmethod
	def desde_diccionario(cls, datos: dict) -> OpcionRom:
		datos = dict(datos)
		datos["artefactos"] = [Artefacto.desde_diccionario(a) for a in datos.get("artefactos", [])]
		datos["cualificacion"] = Cualificacion(datos.get("cualificacion", "descubierta"))
		campos = {k: v for k, v in datos.items() if k in cls.__dataclass_fields__}
		return cls(**campos)


@dataclass
class OpcionRecovery:
	"""Un recovery utilizable para instalar."""

	id: str
	tipo: str  # lineage, twrp, orangefox, propio_rom
	nombre: str
	version: str
	codename: str
	artefacto: Artefacto | None
	metodo: str  # flashear_boot, arranque_temporal, flashear_recovery
	automatizable: bool
	cualificacion: Cualificacion = Cualificacion.DESCUBIERTA
	notas: list[str] = field(default_factory=list)
	fuente: str = ""

	def descripcion(self) -> str:
		lineas = [
			f"{self.nombre} {self.version}",
			_("Método: {metodo}").format(
				metodo={
					"flashear_boot": _("se escribe en la partición boot (la propia ROM lo reemplaza después)"),
					"flashear_recovery": _("se escribe en la partición recovery"),
					"arranque_temporal": _("arranque temporal con fastboot boot: no se escribe nada en el teléfono"),
				}.get(self.metodo, self.metodo)
			),
			_("Control desde el PC: {control}").format(
				control=_("completo por órdenes ADB (sin tocar la pantalla)") if self.automatizable else _("menú por botones físicos, guiado por voz desde el PC")
			),
			_("Estado en esta aplicación: {estado}").format(estado=self.cualificacion.descripcion),
		]
		lineas.extend(self.notas)
		if self.fuente:
			lineas.append(_("Fuente: {fuente}").format(fuente=self.fuente))
		return "\n".join(lineas)


@dataclass
class PaqueteComplemento:
	"""Un paquete GApps, microG, voz o accesibilidad."""

	id: str
	familia: str  # mindthegapps, nikgapps, litegapps, accesibilidad, microg
	nombre: str
	variante: str
	android: str
	arquitectura: str
	artefacto: Artefacto | None
	contenido: list[str] = field(default_factory=list)
	incluye_lector: bool | None = None
	incluye_voz: bool | None = None
	recomendado: bool = False
	notas: list[str] = field(default_factory=list)
	fuente: str = ""
	tipo_instalacion: str = "sideload"  # sideload (ZIP de recovery) o apk (adb install tras arrancar)

	def descripcion(self) -> str:
		lineas = [f"{self.nombre} {self.variante} (Android {self.android}, {self.arquitectura})"]
		if self.recomendado:
			lineas.append(_("Recomendado para este teléfono."))
		lineas.append(
			_("Lector de pantalla incluido: {valor}").format(
				valor={True: _("sí (TalkBack)"), False: _("no"), None: _("no comprobado")}[self.incluye_lector]
			)
		)
		lineas.append(
			_("Voz incluida: {valor}").format(
				valor={True: _("sí"), False: _("no"), None: _("no comprobado")}[self.incluye_voz]
			)
		)
		if self.contenido:
			lineas.append(_("Contiene:"))
			lineas.extend(f"- {c}" for c in self.contenido)
		lineas.extend(self.notas)
		if self.artefacto:
			hash_ = self.artefacto.hash_mas_fuerte
			lineas.append(
				_("Archivo: {nombre}, {huella}").format(
					nombre=self.artefacto.nombre,
					huella=f"{hash_[0].upper()} {hash_[1]}" if hash_ else _("sin hash publicado"),
				)
			)
		if self.fuente:
			lineas.append(_("Fuente: {fuente}").format(fuente=self.fuente))
		return "\n".join(lineas)
