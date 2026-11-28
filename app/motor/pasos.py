"""Pasos tipados de un plan de instalación.

Cada paso es una OPERACIÓN conocida por el ejecutor (nunca texto libre que se
ejecute), con su riesgo, su nivel de autonomía y su comprobación posterior.

Niveles de autonomía (informe, sección 11):

- A: automático, con precondiciones y resultado observables por USB.
- B: la persona actúa con los botones siguiendo instrucciones habladas; la
  aplicación comprueba después el estado por USB.
- C: sin vía no visual validada o sin evidencia del resultado. Un plan con
  pasos C se etiqueta como «parcialmente asistido».
"""

from __future__ import annotations

import builtins
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


class Autonomia(str, Enum):
	A = "A"
	B = "B"
	C = "C"

	@property
	def descripcion(self) -> str:
		return {
			Autonomia.A: _("automático"),
			Autonomia.B: _("con botones del teléfono, guiado y comprobado por USB"),
			Autonomia.C: _("sin comprobación posible: depende de su confirmación"),
		}[self]


class Riesgo(str, Enum):
	LECTURA = "lectura"
	REINICIO = "reinicio"
	ESCRITURA = "escritura"
	BORRADO = "borrado"

	@property
	def descripcion(self) -> str:
		return {
			Riesgo.LECTURA: _("solo lectura"),
			Riesgo.REINICIO: _("cambia el modo del teléfono"),
			Riesgo.ESCRITURA: _("escribe en el teléfono"),
			Riesgo.BORRADO: _("BORRA datos del teléfono"),
		}[self]

	@property
	def repetible(self) -> bool:
		"""Solo las lecturas y los reinicios se repiten automáticamente."""
		return self in (Riesgo.LECTURA, Riesgo.REINICIO)


class EstadoPaso(str, Enum):
	PENDIENTE = "pendiente"
	EN_CURSO = "en_curso"
	ESPERANDO_PERSONA = "esperando_persona"
	HECHO = "hecho"
	OMITIDO = "omitido"
	FALLIDO = "fallido"
	DESCONOCIDO = "desconocido"

	@property
	def descripcion(self) -> str:
		return {
			EstadoPaso.PENDIENTE: _("pendiente"),
			EstadoPaso.EN_CURSO: _("en curso"),
			EstadoPaso.ESPERANDO_PERSONA: _("esperando a la persona"),
			EstadoPaso.HECHO: _("hecho"),
			EstadoPaso.OMITIDO: _("omitido"),
			EstadoPaso.FALLIDO: _("fallido"),
			EstadoPaso.DESCONOCIDO: _("resultado desconocido"),
		}[self]


@dataclass
class Paso:
	"""Una operación del plan."""

	id: str
	operacion: str
	titulo: str
	explicacion: str
	riesgo: Riesgo = Riesgo.LECTURA
	autonomia: Autonomia = Autonomia.A
	parametros: dict[str, Any] = field(default_factory=dict)
	tiempo: float = 300.0
	estado: EstadoPaso = EstadoPaso.PENDIENTE
	evidencia: str = ""
	detalle: str = ""
	inicio: float | None = None
	fin: float | None = None

	def descripcion_completa(self, numero: int, total: int) -> str:
		"""Texto del paso para la lista del plan y el lector de pantalla."""
		return _("Paso {n} de {total}: {titulo}. {explicacion} Riesgo: {riesgo}. Modo: {autonomia}.").format(
			n=numero,
			total=total,
			titulo=self.titulo,
			explicacion=self.explicacion,
			riesgo=self.riesgo.descripcion,
			autonomia=self.autonomia.descripcion,
		)

	def a_diccionario(self) -> dict:
		datos = asdict(self)
		datos["riesgo"] = self.riesgo.value
		datos["autonomia"] = self.autonomia.value
		datos["estado"] = self.estado.value
		return datos

	@classmethod
	def desde_diccionario(cls, datos: dict) -> Paso:
		datos = dict(datos)
		datos["riesgo"] = Riesgo(datos.get("riesgo", "lectura"))
		datos["autonomia"] = Autonomia(datos.get("autonomia", "A"))
		datos["estado"] = EstadoPaso(datos.get("estado", "pendiente"))
		return cls(**{k: v for k, v in datos.items() if k in cls.__dataclass_fields__})


@dataclass
class ResultadoPaso:
	"""Lo que devuelve un manejador de operación."""

	estado: EstadoPaso
	evidencia: str = ""
	detalle: str = ""

	@classmethod
	def hecho(cls, evidencia: str, detalle: str = "") -> ResultadoPaso:
		return cls(EstadoPaso.HECHO, evidencia, detalle)

	@classmethod
	def omitido(cls, motivo: str) -> ResultadoPaso:
		return cls(EstadoPaso.OMITIDO, motivo)

	@classmethod
	def fallido(cls, motivo: str, detalle: str = "") -> ResultadoPaso:
		return cls(EstadoPaso.FALLIDO, motivo, detalle)

	@classmethod
	def desconocido(cls, motivo: str, detalle: str = "") -> ResultadoPaso:
		return cls(EstadoPaso.DESCONOCIDO, motivo, detalle)
