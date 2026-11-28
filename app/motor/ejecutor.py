"""Ejecutor del plan: máquina de estados persistente, prudente y explicada.

Reglas (informe, secciones 15 y 16):

- Una sola operación que escribe a la vez por teléfono; se ejecuta en un hilo
  y la interfaz solo recibe avisos (``InterfazMotor``).
- Tras cada paso se guarda la sesión en ``data/sessions``. Al reanudar se
  inspecciona el teléfono antes de seguir.
- Nunca se repite automáticamente un desbloqueo, formato, escritura o
  instalación cuyo resultado sea desconocido: el plan se detiene y lo dice.
- «Detener después de esta operación» se atiende entre pasos; las esperas y
  lecturas se interrumpen al momento; una escritura en curso no se corta.
- Los pasos guiados muestran instrucciones y comprueban por USB que el
  teléfono llega al estado esperado; si no se puede comprobar, se pide a la
  persona que confirme y queda anotado como evidencia débil.
"""

from __future__ import annotations

import builtins
import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from app.catalogo.catalogo import PerfilDispositivo
from app.core import paths
from app.dispositivos.inventario import Coincidencia, Inventario, correlacionar
from app.dispositivos.modelos import Dispositivo, Modo
from app.motor.pasos import EstadoPaso, Paso, ResultadoPaso, Riesgo
from app.motor.planificador import Plan, Seleccion
from app.primer_arranque.configurar import ConfiguradorPrimerArranque
from app.recovery import lineage
from app.recovery.lineage import GuiaFisica
from app.recovery.twrp import AdaptadorTwrp
from app.transportes import fastboot as fb

log = logging.getLogger(__name__)


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


class InterfazMotor(Protocol):
	"""Lo que el motor necesita de la interfaz (o de una prueba)."""

	def anunciar(self, texto: str, importante: bool = False) -> None: ...
	def progreso(self, valor: int | None, texto: str) -> None: ...
	def paso_cambiado(self, indice: int, paso: Paso) -> None: ...
	def mostrar_guia(self, guia: GuiaFisica, puede_confirmar: bool) -> None: ...
	def ocultar_guia(self) -> None: ...
	def respuesta_guia(self) -> str | None: ...
	def preguntar(self, titulo: str, texto: str, opciones: list[str]) -> int: ...


class InterfazSilenciosa:
	"""Interfaz para pruebas: anota todo y responde lo programado."""

	def __init__(self, respuestas: list[str] | None = None, elecciones: list[int] | None = None) -> None:
		self.avisos: list[str] = []
		self.guias: list[GuiaFisica] = []
		self._respuestas = list(respuestas or [])
		self._elecciones = list(elecciones or [])
		self.guia_visible = False

	def anunciar(self, texto: str, importante: bool = False) -> None:
		self.avisos.append(texto)

	def progreso(self, valor: int | None, texto: str) -> None:
		pass

	def paso_cambiado(self, indice: int, paso: Paso) -> None:
		pass

	def mostrar_guia(self, guia: GuiaFisica, puede_confirmar: bool) -> None:
		self.guias.append(guia)
		self.guia_visible = True

	def ocultar_guia(self) -> None:
		self.guia_visible = False

	def respuesta_guia(self) -> str | None:
		return self._respuestas.pop(0) if self._respuestas and self.guia_visible else None

	def preguntar(self, titulo: str, texto: str, opciones: list[str]) -> int:
		return self._elecciones.pop(0) if self._elecciones else 0


@dataclass
class Sesion:
	"""Estado persistente de una instalación."""

	id: str
	huella: dict
	codename: str
	seleccion_resumen: list[str]
	pasos: list[Paso]
	indice: int = 0
	estado: str = "preparada"
	creada: float = field(default_factory=time.time)
	historial: list[str] = field(default_factory=list)
	ranura_inicial: str | None = None
	# Para reanudar desde la aplicación sin volver a empezar (y sin repetir el formateo).
	recursos: dict[str, str] = field(default_factory=dict)
	opciones: dict = field(default_factory=dict)

	@property
	def reanudable(self) -> bool:
		return self.estado in ("detenida", "fallida", "resultado_desconocido", "en_curso") and bool(self.recursos)

	def paso_pendiente(self) -> Paso | None:
		return self.pasos[self.indice] if 0 <= self.indice < len(self.pasos) else None

	@property
	def ruta(self) -> Path:
		return paths.ruta_sesiones() / f"{self.id}.json"

	def guardar(self) -> None:
		datos = {
			"id": self.id,
			"huella": self.huella,
			"codename": self.codename,
			"seleccion_resumen": self.seleccion_resumen,
			"pasos": [p.a_diccionario() for p in self.pasos],
			"indice": self.indice,
			"estado": self.estado,
			"creada": self.creada,
			"historial": self.historial[-500:],
			"ranura_inicial": self.ranura_inicial,
			"recursos": self.recursos,
			"opciones": self.opciones,
		}
		temporal = self.ruta.with_name(self.ruta.name + ".tmp")
		temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
		temporal.replace(self.ruta)

	@classmethod
	def cargar(cls, ruta: Path) -> Sesion:
		datos = json.loads(ruta.read_text(encoding="utf-8"))
		datos["pasos"] = [Paso.desde_diccionario(p) for p in datos.get("pasos", [])]
		return cls(**{k: v for k, v in datos.items() if k in cls.__dataclass_fields__})


def sesiones_guardadas() -> list[Sesion]:
	"""Sesiones anteriores, la más reciente primero."""
	resultado = []
	for ruta in sorted(paths.ruta_sesiones().glob("*.json"), key=lambda r: r.stat().st_mtime, reverse=True):
		try:
			resultado.append(Sesion.cargar(ruta))
		except (OSError, ValueError, TypeError):
			log.warning("Sesión ilegible: %s", ruta)
	return resultado


class SeleccionReanudada:
	"""Lo que el motor necesita de la selección original al reanudar una sesión guardada."""

	def __init__(self, opciones: dict) -> None:
		self.autorizar_pc = bool(opciones.get("autorizar_pc", True))
		self.configurar_accesibilidad = bool(opciones.get("configurar_accesibilidad", True))
		self.idioma = str(opciones.get("idioma", "es-ES"))
		self.paquete_accesible = bool(opciones.get("paquete_accesible", True))
		self.ruta = str(opciones.get("ruta", ""))


def preparar_reanudacion(sesion: Sesion, desconocido: str = "") -> tuple[Recursos, list[str]]:
	"""Deja la sesión lista para seguir desde su paso pendiente.

	- Los archivos tienen que seguir en su sitio y con su verificación correcta.
	- Un paso fallido se vuelve a intentar (los pasos comprueban el estado real
	  del teléfono antes de actuar).
	- Un paso con resultado DESCONOCIDO nunca se repite solo: ``desconocido``
	  dice qué ha decidido la persona: «hecho» (lo comprobó) o «repetir».

	Devuelve los recursos y la lista de problemas (vacía si se puede seguir).
	"""
	from app.catalogo.artefactos import verificacion_guardada

	problemas: list[str] = []
	rutas: dict[str, Path] = {}
	verificados: dict[str, bool] = {}
	for nombre, texto in sesion.recursos.items():
		ruta = Path(texto)
		if not ruta.is_file():
			problemas.append(_("Falta el archivo {n}: {r}").format(n=nombre, r=ruta.name))
			continue
		guardada = verificacion_guardada(ruta)
		# El paquete accesible lo genera la propia aplicación (no hay hash publicado).
		verificados[nombre] = nombre == "paquete_accesible" or bool(guardada and guardada.get("correcto"))
		if not verificados[nombre]:
			problemas.append(_("El archivo {n} no tiene su comprobación de integridad correcta.").format(n=ruta.name))
		rutas[nombre] = ruta
	paso = sesion.paso_pendiente()
	if paso is not None and not problemas:
		if paso.estado in (EstadoPaso.DESCONOCIDO, EstadoPaso.EN_CURSO) and not paso.riesgo.repetible:
			if desconocido == "hecho":
				paso.estado = EstadoPaso.HECHO
				paso.evidencia = _("Dado por hecho por usted al reanudar (lo comprobó en el teléfono).")
				sesion.indice += 1
			elif desconocido == "repetir":
				paso.estado = EstadoPaso.PENDIENTE
				paso.evidencia = ""
			else:
				problemas.append(_("El paso «{t}» quedó con resultado desconocido: decida si lo da por hecho o lo repite.").format(t=paso.titulo))
		elif paso.estado != EstadoPaso.HECHO:
			paso.estado = EstadoPaso.PENDIENTE
			paso.evidencia = ""
	if not problemas:
		sesion.historial.append(time.strftime("%H:%M:%S ") + _("Reanudada desde el paso {n}.").format(n=sesion.indice + 1))
	return Recursos(rutas, verificados), problemas


class Detenido(Exception):
	"""La persona pidió parar o canceló una guía."""


@dataclass
class Recursos:
	"""Archivos ya descargados y verificados que el plan va a usar."""

	rutas: dict[str, Path]
	verificados: dict[str, bool]


class Ejecutor:
	"""Ejecuta un plan sobre un teléfono concreto."""

	INTERVALO_SONDEO = 2.0

	def __init__(
		self,
		plan: Plan,
		perfil: PerfilDispositivo,
		dispositivo: Dispositivo,
		seleccion: Seleccion,
		recursos: Recursos,
		inventario: Inventario,
		adb,
		fastboot,
		interfaz: InterfazMotor,
		sesion: Sesion | None = None,
		reloj: Callable[[], float] = time.monotonic,
		dormir: Callable[[float], None] = time.sleep,
		samloader=None,
	) -> None:
		self.plan = plan
		self.samloader = samloader
		self.perfil = perfil
		self.dispositivo = dispositivo
		self.seleccion = seleccion
		self.recursos = recursos
		self.inventario = inventario
		self.adb = adb
		self.fastboot = fastboot
		self.ui = interfaz
		self.serial = dispositivo.serial
		self._reloj = reloj
		self._dormir = dormir
		self._parar_despues = threading.Event()
		self._cancelar_ya = threading.Event()
		self.cancelacion = _Cancelacion(self._cancelar_ya)
		self.sesion = sesion or Sesion(
			id=time.strftime("%Y%m%d-%H%M%S") + f"-{perfil.codename}",
			huella=dispositivo.huella_identidad(),
			codename=perfil.codename,
			seleccion_resumen=plan.resumen,
			pasos=plan.pasos,
			recursos={nombre: str(ruta) for nombre, ruta in recursos.rutas.items()},
			opciones={clave: getattr(seleccion, clave) for clave in ("autorizar_pc", "configurar_accesibilidad", "idioma", "paquete_accesible", "ruta") if hasattr(seleccion, clave)},
		)
		self.informe_accesibilidad = None

	# ── Control desde la interfaz ──────────────────────────────────────────

	def detener_despues_de_este_paso(self) -> None:
		self._parar_despues.set()
		self.ui.anunciar(_("Se detendrá en cuanto termine la operación actual."), importante=True)

	def cancelar_espera(self) -> None:
		"""Cancela esperas y lecturas al momento; nunca corta una escritura."""
		self._cancelar_ya.set()

	# ── Bucle principal ────────────────────────────────────────────────────

	def ejecutar(self) -> str:
		"""Ejecuta desde el paso pendiente. Devuelve el estado final de la sesión."""
		if not self.plan.ejecutable:
			self.sesion.estado = "bloqueada"
			self._anotar(_("El plan tiene bloqueos y no se puede ejecutar."))
			return self.sesion.estado
		self.sesion.estado = "en_curso"
		self.sesion.guardar()
		pasos = self.sesion.pasos
		while self.sesion.indice < len(pasos):
			paso = pasos[self.sesion.indice]
			if paso.estado in (EstadoPaso.HECHO, EstadoPaso.OMITIDO):
				self.sesion.indice += 1
				continue
			if paso.estado in (EstadoPaso.DESCONOCIDO, EstadoPaso.EN_CURSO) and not paso.riesgo.repetible:
				self.sesion.estado = "resultado_desconocido"
				self._anotar(_("El paso «{titulo}» quedó con resultado desconocido. No se repite automáticamente: revise el teléfono con el diagnóstico antes de decidir.").format(titulo=paso.titulo), importante=True)
				break
			if self._parar_despues.is_set():
				self.sesion.estado = "detenida"
				self._anotar(_("Instalación detenida a petición suya antes de «{titulo}». Puede reanudarla desde el menú Instalación.").format(titulo=paso.titulo), importante=True)
				break
			resultado = self._ejecutar_paso(paso)
			if resultado.estado in (EstadoPaso.HECHO, EstadoPaso.OMITIDO):
				self.sesion.indice += 1
				continue
			self.sesion.estado = "fallida" if resultado.estado == EstadoPaso.FALLIDO else "resultado_desconocido"
			if resultado.estado == EstadoPaso.FALLIDO and paso.riesgo.repetible:
				self.sesion.estado = "detenida"
			break
		else:
			self.sesion.estado = "completada"
		self.sesion.guardar()
		return self.sesion.estado

	def _ejecutar_paso(self, paso: Paso) -> ResultadoPaso:
		indice = self.sesion.indice
		total = len(self.sesion.pasos)
		paso.estado = EstadoPaso.EN_CURSO
		paso.inicio = time.time()
		self.sesion.guardar()
		self.ui.paso_cambiado(indice, paso)
		self.ui.anunciar(_("Paso {n} de {total}: {titulo}.").format(n=indice + 1, total=total, titulo=paso.titulo))
		manejador = getattr(self, f"_op_{paso.operacion}", None)
		self._cancelar_ya.clear()
		try:
			if manejador is None:
				resultado = ResultadoPaso.fallido(_("Operación desconocida: {op}").format(op=paso.operacion))
			else:
				resultado = manejador(paso)
		except Detenido as motivo:
			resultado = ResultadoPaso(EstadoPaso.FALLIDO if paso.riesgo.repetible else EstadoPaso.DESCONOCIDO, str(motivo) or _("Cancelado por usted."))
		except PermissionError as error:
			resultado = ResultadoPaso.fallido(str(error))
		except Exception as error:  # noqa: BLE001 - cualquier fallo de un paso queda explicado y registrado
			log.exception("Fallo no controlado en el paso %s", paso.id)
			estado = EstadoPaso.FALLIDO if paso.riesgo.repetible else EstadoPaso.DESCONOCIDO
			resultado = ResultadoPaso(estado, _("Error inesperado: {error}").format(error=error))
		finally:
			self.ui.ocultar_guia()
		paso.estado = resultado.estado
		paso.evidencia = resultado.evidencia
		paso.detalle = resultado.detalle
		paso.fin = time.time()
		self.sesion.guardar()
		self.ui.paso_cambiado(indice, paso)
		mensaje = {
			EstadoPaso.HECHO: _("Hecho: {titulo}. {evidencia}"),
			EstadoPaso.OMITIDO: _("Omitido: {titulo}. {evidencia}"),
			EstadoPaso.FALLIDO: _("Ha fallado: {titulo}. {evidencia}"),
			EstadoPaso.DESCONOCIDO: _("No se puede confirmar el resultado de {titulo}. {evidencia}"),
		}.get(resultado.estado, "{titulo}")
		self._anotar(mensaje.format(titulo=paso.titulo, evidencia=resultado.evidencia), importante=resultado.estado not in (EstadoPaso.HECHO, EstadoPaso.OMITIDO))
		return resultado

	def _anotar(self, texto: str, importante: bool = False) -> None:
		self.sesion.historial.append(time.strftime("%H:%M:%S ") + texto)
		self.ui.anunciar(texto, importante=importante)
		log.info("[sesión %s] %s", self.sesion.id, texto)

	# ── Utilidades de espera y seguimiento del teléfono ────────────────────

	def _comprobar_cancelacion(self) -> None:
		if self._cancelar_ya.is_set():
			raise Detenido(_("Cancelado por usted."))

	def _localizar(self, aceptar_probable: bool = True) -> Dispositivo | None:
		"""El teléfono de la sesión entre los conectados ahora (o ``None``)."""
		candidatos = self.inventario.enumerar(leer_detalles=False)
		resultado = correlacionar(self.sesion.huella, candidatos)
		if resultado.certeza == Coincidencia.MISMO:
			return resultado.dispositivo
		if resultado.certeza == Coincidencia.PROBABLE and aceptar_probable and resultado.dispositivo is not None:
			eleccion = self.ui.preguntar(
				_("Confirmar teléfono"),
				_("{motivo} ¿Es su teléfono el que aparece ahora con el serial {serial}?").format(motivo=resultado.motivo, serial=resultado.dispositivo.serial),
				[_("Sí, es el mismo"), _("No")],
			)
			if eleccion == 0:
				self.sesion.huella["serial"] = resultado.dispositivo.serial
				return resultado.dispositivo
		return None

	def esperar(
		self,
		condicion: Callable[[], bool],
		tiempo: float,
		guia: GuiaFisica | None = None,
		mostrar_guia_tras: float = 0.0,
		permitir_confirmar: bool = False,
	) -> str:
		"""Espera una condición observable. Devuelve ``detectado``, ``confirmado`` o ``agotado``.

		Con ``guia``, la muestra (al momento o pasados ``mostrar_guia_tras``
		segundos) y atiende sus botones: Repetir vuelve a anunciarla, Cancelar
		detiene el paso, «Ya lo he hecho» da un margen y, si la condición sigue
		sin cumplirse y ``permitir_confirmar`` es cierto, se acepta como
		confirmación de la persona (evidencia débil).
		"""
		inicio = self._reloj()
		visible = False
		confirmado_en = None
		while self._reloj() - inicio < tiempo:
			self._comprobar_cancelacion()
			if condicion():
				return "detectado"
			if guia is not None and not visible and self._reloj() - inicio >= mostrar_guia_tras:
				self.ui.mostrar_guia(guia, permitir_confirmar)
				self.ui.anunciar(guia.texto(), importante=True)
				visible = True
			if visible:
				respuesta = self.ui.respuesta_guia()
				if respuesta == "repetir":
					self.ui.anunciar(guia.texto(), importante=True)
				elif respuesta == "cancelar":
					raise Detenido(_("Cancelado por usted."))
				elif respuesta == "hecho":
					confirmado_en = self._reloj()
					self.ui.anunciar(_("Comprobando..."))
			if confirmado_en is not None and self._reloj() - confirmado_en > 20:
				if permitir_confirmar:
					return "confirmado"
				self.ui.anunciar(_("Todavía no se detecta el cambio en el teléfono. Siga esperando o repita las instrucciones."), importante=True)
				confirmado_en = None
			self._dormir(self.INTERVALO_SONDEO)
		return "agotado"

	def _en_modo(self, *modos: Modo) -> Callable[[], bool]:
		def condicion() -> bool:
			encontrado = self._localizar(aceptar_probable=True)
			if encontrado is not None and encontrado.modo in modos:
				self.serial = encontrado.serial
				return True
			return False

		return condicion

	def _recovery_con_shell(self) -> bool:
		encontrado = self._localizar()
		if encontrado is not None and encontrado.modo == Modo.RECOVERY:
			self.serial = encontrado.serial
			return self.adb.shell(self.serial, ["echo", "listo"], tiempo=15).salida.strip() == "listo"
		return False

	def _ruta(self, nombre: str) -> Path:
		ruta = self.recursos.rutas.get(nombre)
		if ruta is None or not Path(ruta).is_file():
			raise PermissionError(_("Falta el archivo «{nombre}» o no se ha verificado.").format(nombre=nombre))
		if not self.recursos.verificados.get(nombre, False):
			raise PermissionError(_("El archivo «{nombre}» no ha pasado la comprobación de integridad.").format(nombre=nombre))
		return Path(ruta)

	def _guia_perfil(self, nombre: str) -> GuiaFisica | None:
		datos = self.perfil.guia(nombre)
		if not datos:
			return None
		return GuiaFisica(
			titulo=datos.get("titulo", ""),
			pasos=list(datos.get("pasos", [])),
			comprobacion=_("La aplicación lo detectará por USB."),
			origen=datos.get("origen", ""),
			estado=datos.get("estado", "pendiente_validar"),
			si_falla=datos.get("si_falla", ""),
			accion=nombre,
		)

	def _guia_teclas(self, texto: str, destino: str, codigo: str = "") -> GuiaFisica:
		return GuiaFisica(
			titulo=_("Llevar el teléfono a {destino} con los botones").format(destino=destino),
			pasos=[
				_("Si el teléfono está encendido, mantenga pulsado el botón de encendido unos 15 segundos hasta que se apague (o vibre al reiniciarse) y suéltelo."),
				texto or _("Use la combinación de botones de su teléfono."),
				_("Cuando vibre, suelte los botones."),
			],
			comprobacion=_("La aplicación detectará el teléfono por USB en cuanto llegue."),
			origen=_("Ficha del dispositivo en la wiki de LineageOS"),
			estado="documentado",
			accion=f"teclas_{codigo}" if codigo else "teclas",
		)

	# ── Operaciones: comprobaciones ─────────────────────────────────────────

	def _op_comprobar_identidad(self, paso: Paso) -> ResultadoPaso:
		encontrado = self._localizar()
		if encontrado is None:
			return ResultadoPaso.fallido(_("No se encuentra el teléfono elegido. Conéctelo y vuelva a intentarlo."))
		detallados = [d for d in self.inventario.enumerar(leer_detalles=True) if d.serial == encontrado.serial]
		if detallados:
			encontrado = detallados[0]
		coincide, motivo = self.perfil.coincide_con(encontrado)
		if coincide is False:
			return ResultadoPaso.fallido(motivo)
		self.serial = encontrado.serial
		self.dispositivo = encontrado
		return ResultadoPaso.hecho(motivo + " " + _("Modo actual: {modo}.").format(modo=encontrado.modo.descripcion))

	def _op_comprobar_artefactos(self, paso: Paso) -> ResultadoPaso:
		faltan = [nombre for nombre, ruta in self.recursos.rutas.items() if not Path(ruta).is_file() or not self.recursos.verificados.get(nombre)]
		if faltan:
			return ResultadoPaso.fallido(_("Faltan archivos o no están verificados: {lista}").format(lista=", ".join(faltan)))
		return ResultadoPaso.hecho(_("{n} archivos presentes y verificados.").format(n=len(self.recursos.rutas)))

	def _op_comprobar_bateria(self, paso: Paso) -> ResultadoPaso:
		nivel = self.adb.bateria(self.serial).get("level")
		minimo = int(paso.parametros.get("minimo", 50))
		if not nivel or not str(nivel).isdigit():
			eleccion = self.ui.preguntar(_("Batería"), _("No se pudo leer la batería. ¿Tiene al menos un {n} por ciento de carga?").format(n=minimo), [_("Sí"), _("No, voy a cargarlo")])
			return ResultadoPaso.hecho(_("Batería confirmada por usted.")) if eleccion == 0 else ResultadoPaso.fallido(_("Cargue el teléfono y reanude la instalación."))
		if int(nivel) < minimo:
			return ResultadoPaso.fallido(_("La batería está al {nivel} %. Cárguela por encima del {minimo} % y reanude.").format(nivel=nivel, minimo=minimo))
		return ResultadoPaso.hecho(_("Batería al {nivel} %.").format(nivel=nivel))

	def _op_comprobar_firmware(self, paso: Paso) -> ResultadoPaso:
		propiedades = self.adb.propiedades(self.serial)
		version = propiedades.get("ro.build.version.release", "")
		pantalla = propiedades.get("ro.build.display.id", "")
		requerido = str(paso.parametros.get("requerido"))
		# Firmware del fabricante = no hay rastro de una ROM personalizada.
		personalizada = any(propiedades.get(c) for c in ("ro.lineage.version", "ro.modversion", "ro.crdroid.version", "ro.derp.version", "ro.eos.version", "ro.build.flavor.custom"))
		es_stock = not personalizada and bool(propiedades)
		if es_stock and version.split(".")[0] == requerido:
			return ResultadoPaso.hecho(_("Firmware del fabricante con Android {v} ({id}).").format(v=version, id=pantalla))
		texto = (self.perfil.revisado.get("firmware") or {}).get("aviso_si_desconocido") or _("No se puede confirmar el firmware.")
		eleccion = self.ui.preguntar(
			_("Firmware"),
			_("El teléfono tiene Android {v} ({id}). {texto} ¿Quiere continuar igualmente?").format(v=version or "?", id=pantalla or "?", texto=texto),
			[_("No, me detengo"), _("Sí, sé que el firmware es el correcto")],
		)
		if eleccion == 1:
			return ResultadoPaso.hecho(_("Firmware confirmado por usted (no se pudo comprobar)."))
		return ResultadoPaso.fallido(_("Detenido para revisar el firmware."))

	def _op_preparar_desbloqueo(self, paso: Paso) -> ResultadoPaso:
		def permitido() -> bool:
			return self.adb.shell(self.serial, ["getprop", "sys.oem_unlock_allowed"], tiempo=15).salida.strip() == "1"

		if permitido():
			return ResultadoPaso.hecho(_("El teléfono informa de que el desbloqueo OEM está permitido."))
		guia = GuiaFisica(
			titulo=_("Permitir el desbloqueo OEM"),
			pasos=[
				_("Con TalkBack, abra Ajustes, Información del teléfono, y toque siete veces Número de compilación para activar las opciones para desarrolladores."),
				_("Vuelva a Ajustes, Sistema, Opciones para desarrolladores."),
				_("Active «Desbloqueo OEM» y confirme. Puede pedirle el PIN."),
				_("Compruebe que «Depuración USB» sigue activada."),
			],
			comprobacion=_("La aplicación lo comprobará sola si el teléfono lo informa; si no, pulse «Ya lo he hecho»."),
			estado="documentado",
			accion="permitir_oem",
		)
		resultado = self.esperar(permitido, paso.tiempo * 4, guia=guia, permitir_confirmar=True)
		if resultado == "detectado":
			return ResultadoPaso.hecho(_("Desbloqueo OEM permitido (comprobado)."))
		if resultado == "confirmado":
			return ResultadoPaso.hecho(_("Desbloqueo OEM confirmado por usted; se comprobará al desbloquear."))
		return ResultadoPaso.fallido(_("No se confirmó el desbloqueo OEM."))

	# ── Operaciones: modos y bootloader ─────────────────────────────────────

	def _op_reiniciar_adb(self, paso: Paso) -> ResultadoPaso:
		resultado = self.adb.reiniciar(self.serial, paso.parametros.get("modo", "bootloader"))
		if not resultado.correcto:
			return ResultadoPaso.fallido(_("adb no pudo reiniciar el teléfono: {texto}").format(texto=resultado.texto[-200:]))
		return ResultadoPaso.hecho(_("Orden de reinicio enviada."))

	def _op_reiniciar_fastboot(self, paso: Paso) -> ResultadoPaso:
		resultado = self.fastboot.reiniciar(self.serial, paso.parametros.get("modo", "bootloader"))
		if not fb.resultado_ok(resultado) and not resultado.correcto:
			return ResultadoPaso.fallido(_("fastboot no pudo reiniciar: {motivo}").format(motivo=fb.motivo_fallo(resultado.texto) or resultado.texto[-200:]))
		return ResultadoPaso.hecho(_("Orden de reinicio enviada."))

	def _op_esperar_modo(self, paso: Paso) -> ResultadoPaso:
		modos = [Modo(m) for m in paso.parametros.get("modos", ["bootloader"])]
		nombre_modo = ", ".join(m.descripcion for m in modos)

		def condicion() -> bool:
			encontrado = self._localizar()
			if encontrado is None:
				return False
			self.serial = encontrado.serial
			if encontrado.modo in modos:
				return True
			if Modo.BOOTLOADER in modos and encontrado.modo == Modo.ANDROID:
				# Android autorizado: se le puede mandar al bootloader sin botones.
				self.adb.reiniciar(encontrado.serial, "bootloader")
			return False

		guia = self._guia_teclas(paso.parametros.get("guia_teclas", ""), nombre_modo, modos[0].value)
		resultado = self.esperar(condicion, paso.tiempo, guia=guia, mostrar_guia_tras=45)
		if resultado == "detectado":
			return ResultadoPaso.hecho(_("El teléfono está en: {modo}.").format(modo=nombre_modo))
		return ResultadoPaso.fallido(_("El teléfono no llegó a {modo} a tiempo.").format(modo=nombre_modo))

	def _op_leer_bootloader(self, paso: Paso) -> ResultadoPaso:
		variables = self.fastboot.variables(self.serial, ("product", "unlocked", "current-slot", "slot-count", "secure"))
		self.dispositivo.variables_fastboot.update(variables)
		ranura = (variables.get("current-slot") or "").lstrip("_") or None
		if self.sesion.ranura_inicial is None:
			self.sesion.ranura_inicial = ranura
		producto = variables.get("product")
		alias = [a.lower() for a in self.perfil.revisado.get("alias_codename", [])] + [p.lower() for p in self.perfil.revisado.get("nombres_plataforma_fastboot", [])] + [self.perfil.codename.lower()]
		if producto and producto.lower() not in alias:
			return ResultadoPaso.fallido(_("El bootloader dice que el producto es «{p}»: no coincide con {c}.").format(p=producto, c=self.perfil.codename))
		return ResultadoPaso.hecho(
			_("Producto {p}; desbloqueado: {u}; ranura activa: {r}.").format(p=producto or "?", u=variables.get("unlocked") or _("desconocido"), r=ranura or _("desconocida"))
		)

	def _op_desbloquear(self, paso: Paso) -> ResultadoPaso:
		actual = (self.fastboot.variable(self.serial, "unlocked") or "").lower()
		if actual == "yes":
			return ResultadoPaso.omitido(_("El bootloader ya está desbloqueado."))
		guia = self._guia_perfil(paso.parametros.get("guia", "")) or GuiaFisica(
			titulo=_("Confirmar el desbloqueo en el teléfono"),
			pasos=[_("El teléfono pregunta si quiere desbloquear el bootloader."), _("Use los botones de volumen para elegir la opción de desbloquear y el de encendido para confirmar.")],
			comprobacion=_("La aplicación detectará el reinicio."),
			estado="documentado",
			accion="desbloqueo_generico",
		)
		resultado = self.fastboot.desbloquear(self.serial, paso.parametros.get("orden", "oem unlock"))
		texto = resultado.texto
		if "FAILED" in texto:
			return ResultadoPaso.fallido(_("El bootloader rechazó el desbloqueo: {motivo}. ¿Está activado el desbloqueo OEM en Android?").format(motivo=fb.motivo_fallo(texto)))
		def fuera_de_fastboot() -> bool:
			encontrado = self._localizar(aceptar_probable=False)
			return encontrado is None or encontrado.modo not in (Modo.BOOTLOADER, Modo.FASTBOOTD)

		desaparecido = self.esperar(fuera_de_fastboot, 300, guia=guia)
		if desaparecido != "detectado":
			return ResultadoPaso.desconocido(_("El teléfono sigue en fastboot. Puede que no se confirmara en pantalla."))
		return ResultadoPaso.hecho(_("Orden aceptada y el teléfono se ha reiniciado; se comprobará el desbloqueo."))

	def _op_verificar_desbloqueo(self, paso: Paso) -> ResultadoPaso:
		valor = (self.fastboot.variable(self.serial, "unlocked") or "").lower()
		if valor == "yes":
			return ResultadoPaso.hecho(_("Bootloader desbloqueado (comprobado con fastboot)."))
		if valor == "no":
			return ResultadoPaso.fallido(_("El bootloader sigue bloqueado: quizá se eligió no desbloquear. Puede reanudar para intentarlo de nuevo."))
		return ResultadoPaso.desconocido(_("El bootloader no informa de su estado de desbloqueo."))

	def _op_flashear(self, paso: Paso) -> ResultadoPaso:
		particion = paso.parametros["particion"]
		imagen = self._ruta(paso.parametros["artefacto"])
		self.ui.progreso(None, _("Escribiendo {p}...").format(p=particion))
		resultado = self.fastboot.flashear(self.serial, particion, imagen)
		if fb.resultado_ok(resultado):
			return ResultadoPaso.hecho(_("{p} escrito: fastboot respondió OKAY.").format(p=particion), resultado.texto[-500:])
		if resultado.agotado or resultado.codigo is None:
			return ResultadoPaso.desconocido(_("La escritura de {p} no terminó con normalidad.").format(p=particion), resultado.texto[-500:])
		return ResultadoPaso.fallido(_("No se pudo escribir {p}: {motivo}").format(p=particion, motivo=fb.motivo_fallo(resultado.texto) or resultado.texto[-200:]), resultado.texto[-500:])

	def _op_borrar_super(self, paso: Paso) -> ResultadoPaso:
		imagen = self._ruta(paso.parametros["artefacto"])
		resultado = self.fastboot.borrar_super(self.serial, imagen)
		if fb.resultado_ok(resultado):
			return ResultadoPaso.hecho(_("Particiones dinámicas preparadas (fastboot respondió OKAY)."), resultado.texto[-500:])
		if resultado.agotado or resultado.codigo is None:
			return ResultadoPaso.desconocido(_("La preparación de las particiones dinámicas no terminó con normalidad."), resultado.texto[-500:])
		return ResultadoPaso.fallido(_("No se pudieron preparar las particiones dinámicas: {m}").format(m=fb.motivo_fallo(resultado.texto) or resultado.texto[-200:]))

	def _op_arrancar_temporal(self, paso: Paso) -> ResultadoPaso:
		imagen = self._ruta(paso.parametros["artefacto"])
		resultado = self.fastboot.arrancar(self.serial, imagen)
		if not fb.resultado_ok(resultado):
			return ResultadoPaso.fallido(_("El teléfono no aceptó el arranque temporal: {motivo}").format(motivo=fb.motivo_fallo(resultado.texto) or resultado.texto[-200:]))
		llegado = self.esperar(self._en_modo(Modo.RECOVERY), 180)
		if llegado != "detectado":
			return ResultadoPaso.fallido(_("La imagen se envió, pero el recovery no apareció por USB."))
		return ResultadoPaso.hecho(_("Recovery arrancado de forma temporal (no se ha escrito nada)."))

	def _op_entrar_recovery(self, paso: Paso) -> ResultadoPaso:
		def en_recovery() -> bool:
			encontrado = self._localizar()
			if encontrado is not None and encontrado.modo in (Modo.RECOVERY, Modo.SIDELOAD, Modo.ANDROID_SIN_AUTORIZAR) and encontrado.modo != Modo.BOOTLOADER:
				self.serial = encontrado.serial
				# «unauthorized» tras salir del bootloader recién escrito = Lineage Recovery sin ADB activado.
				return encontrado.modo != Modo.ANDROID_SIN_AUTORIZAR or self._salio_de_bootloader
			return False

		self._salio_de_bootloader = False
		if paso.parametros.get("probar_orden"):
			resultado = self.fastboot.reiniciar(self.serial, "recovery")
			if fb.resultado_ok(resultado) or resultado.correcto:
				self._salio_de_bootloader = True
				if self.esperar(en_recovery, 120) == "detectado":
					return ResultadoPaso.hecho(_("Recovery detectado tras «fastboot reboot recovery»."))
		self._salio_de_bootloader = True
		guia = self._guia_perfil("bootloader_a_recovery") or self._guia_teclas(paso.parametros.get("guia_teclas", ""), _("el recovery"), "recovery")
		llegado = self.esperar(en_recovery, paso.tiempo * 2, guia=guia)
		if llegado == "detectado":
			return ResultadoPaso.hecho(_("Recovery detectado por USB."))
		return ResultadoPaso.fallido(_("No se detectó el recovery."))

	# ── Operaciones: Samsung (modo Download y samloader-rs) ─────────────────

	def _sin_samloader(self) -> ResultadoPaso | None:
		if self.samloader is None:
			return ResultadoPaso.fallido(_("Falta samloader-rs en data/bin/samloader. Ejecute «entorno.bat preparar» o vuelva a instalar la aplicación."))
		return None

	def _op_samsung_esperar_descarga(self, paso: Paso) -> ResultadoPaso:
		if (falta := self._sin_samloader()) is not None:
			return falta
		guia = GuiaFisica(
			titulo=_("Llevar el Samsung al modo Download"),
			pasos=[
				_("Si el teléfono sigue encendido, apáguelo manteniendo pulsados Volumen abajo y encendido unos 10 segundos."),
				paso.parametros.get("guia_teclas") or _("Con el teléfono apagado, mantenga pulsados a la vez Volumen arriba y Volumen abajo y conecte el cable USB."),
				_("Aparece un aviso de Samsung: pulse una vez Volumen arriba para continuar (es la opción «Continue»)."),
				_("Si la aplicación no lo detecta, compruebe que tiene instalado el controlador USB de Samsung en Windows."),
			],
			comprobacion=_("La aplicación lo comprueba con «samloader detect» (solo lectura)."),
			origen=_("Guía oficial de LineageOS para Samsung (recovery_install_samloader_rs)"),
			estado="documentado",
			accion="teclas_download",
		)
		resultado = self.esperar(self.samloader.detectar, paso.tiempo, guia=guia, mostrar_guia_tras=30)
		if resultado == "detectado":
			return ResultadoPaso.hecho(_("Samsung detectado en modo Download (conexión USB «{b}»).").format(b=self.samloader.backend or "?"))
		return ResultadoPaso.fallido(_("samloader-rs no detecta el teléfono en modo Download. Compruebe el controlador USB de Samsung y el cable."))

	def _op_samsung_flashear_recovery(self, paso: Paso) -> ResultadoPaso:
		if (falta := self._sin_samloader()) is not None:
			return falta
		imagen = self._ruta(paso.parametros["artefacto"])
		particiones = list(paso.parametros.get("particiones") or ["RECOVERY"])
		if not self.samloader.detectar():
			return ResultadoPaso.fallido(_("El teléfono ya no está en modo Download; no se ha escrito nada."))
		resultado = self.samloader.flashear_recovery(particiones, imagen, al_linea=lambda _f, linea: self.ui.progreso(None, linea))
		if resultado.correcto:
			return ResultadoPaso.hecho(_("samloader-rs terminó sin errores. El teléfono seguirá mostrando «Downloading... Do not turn off target»: es normal."), resultado.texto[-500:])
		# Una escritura que falla a medias no se puede dar por no hecha.
		return ResultadoPaso.desconocido(_("samloader-rs devolvió un error al escribir el recovery: {t}").format(t=resultado.texto.strip()[-300:] or resultado.codigo), resultado.texto[-1000:])

	def _op_samsung_a_recovery(self, paso: Paso) -> ResultadoPaso:
		"""Reinicio forzado del modo Download directo al recovery, avisando del momento por voz.

		La guía oficial dice «suelte en cuanto la pantalla se apague»: aquí ese
		momento se detecta por USB (el teléfono deja de estar en modo Download)
		y la aplicación lo anuncia, así no hace falta ver la pantalla.
		"""
		if (falta := self._sin_samloader()) is not None:
			return falta
		combinacion = paso.parametros.get("guia_teclas") or _("Volumen arriba y encendido")
		guia = GuiaFisica(
			titulo=_("Forzar el reinicio y entrar en el recovery"),
			pasos=[
				_("Mantenga pulsados a la vez Volumen abajo y encendido, y no los suelte."),
				_("Pasados unos 8 segundos el teléfono se apaga y la aplicación dirá «¡Ahora!»."),
				_("En ese momento, sin soltar el botón de encendido, pase enseguida a la combinación del recovery: {c}").format(c=combinacion),
				_("Suelte cuando la aplicación diga que ha detectado el recovery. Si arranca el sistema de Samsung, repita desde el modo Download: el sistema puede volver a poner su recovery."),
			],
			comprobacion=_("La aplicación detecta por USB el apagado y después el recovery."),
			origen=_("Guía oficial de LineageOS para Samsung (recovery_install_samloader_rs)"),
			estado="documentado",
			accion="samsung_a_recovery",
		)

		def fuera_de_descarga() -> bool:
			return not self.samloader.detectar()

		if self.esperar(fuera_de_descarga, paso.tiempo, guia=guia) != "detectado":
			return ResultadoPaso.fallido(_("El teléfono sigue en modo Download."))
		self.ui.anunciar(_("¡Ahora! Sin soltar encendido, cambie a la combinación del recovery."), importante=True)

		def en_recovery() -> bool:
			encontrado = self._localizar()
			if encontrado is not None and encontrado.modo in (Modo.RECOVERY, Modo.SIDELOAD, Modo.ANDROID_SIN_AUTORIZAR):
				self.serial = encontrado.serial
				return True
			return False

		def en_android() -> bool:
			encontrado = self._localizar(aceptar_probable=False)
			return encontrado is not None and encontrado.modo == Modo.ANDROID

		inicio = self._reloj()
		while self._reloj() - inicio < paso.tiempo:
			self._comprobar_cancelacion()
			if en_recovery():
				return ResultadoPaso.hecho(_("Recovery detectado por USB."))
			if en_android():
				return ResultadoPaso.fallido(_("Ha arrancado el sistema de Samsung, que puede haber vuelto a poner su recovery. Vuelva al modo Download y reanude desde «Escribir Lineage Recovery»."))
			self._dormir(self.INTERVALO_SONDEO)
		return ResultadoPaso.fallido(_("No se detectó el recovery."))

	# ── Operaciones: Lineage Recovery ───────────────────────────────────────

	def _op_lineage_activar_adb(self, paso: Paso) -> ResultadoPaso:
		if self._recovery_con_shell():
			return ResultadoPaso.omitido(_("ADB ya está activo en el recovery."))
		resultado = self.esperar(self._recovery_con_shell, paso.tiempo, guia=lineage.guia_activar_adb(False))
		if resultado == "detectado":
			return ResultadoPaso.hecho(_("ADB activo en el recovery (comprobado con una orden)."))
		alternativa = self.esperar(self._recovery_con_shell, paso.tiempo, guia=lineage.guia_activar_adb(True))
		if alternativa == "detectado":
			return ResultadoPaso.hecho(_("ADB activo en el recovery (con la secuencia alternativa)."))
		return ResultadoPaso.fallido(_("No se pudo activar ADB en el recovery. Puede reanudar sin esta opción desde el asistente."))

	def _leer_registro_recovery(self) -> str:
		return self.adb.shell(self.serial, ["cat", "/tmp/recovery.log"], tiempo=30).salida

	def _op_lineage_formatear(self, paso: Paso) -> ResultadoPaso:
		con_shell = self._recovery_con_shell()
		antes = len(self._leer_registro_recovery()) if con_shell else 0

		def formateado() -> bool:
			if not con_shell:
				return False
			nuevo = self._leer_registro_recovery()[antes:]
			return lineage.formato_completado(nuevo) is not None

		resultado = self.esperar(formateado, paso.tiempo, guia=lineage.guia_formatear(), permitir_confirmar=not con_shell)
		if resultado == "detectado":
			nuevo = self._leer_registro_recovery()[antes:]
			if lineage.formato_completado(nuevo):
				return ResultadoPaso.hecho(_("Formato completado: el registro del recovery dice «Data wipe complete»."), nuevo[-500:])
			return ResultadoPaso.fallido(_("El registro del recovery dice que el formato falló."), nuevo[-500:])
		if resultado == "confirmado":
			return ResultadoPaso.hecho(_("Formato confirmado por usted (sin ADB no se puede leer el registro)."))
		return ResultadoPaso.desconocido(_("No se pudo confirmar que el formato terminara."))

	def _op_entrar_sideload(self, paso: Paso) -> ResultadoPaso:
		en_sideload = self._en_modo(Modo.SIDELOAD)
		if en_sideload():
			return ResultadoPaso.omitido(_("El recovery ya espera un paquete."))
		if paso.parametros.get("por_orden") and self._recovery_con_shell():
			self.adb.reiniciar(self.serial, "sideload")
			if self.esperar(en_sideload, 180) == "detectado":
				return ResultadoPaso.hecho(_("Modo sideload activado con una orden (sin botones)."))
		resultado = self.esperar(en_sideload, paso.tiempo, guia=lineage.guia_aplicar_desde_adb(), mostrar_guia_tras=10)
		if resultado == "detectado":
			return ResultadoPaso.hecho(_("El recovery espera el paquete (modo sideload detectado)."))
		return ResultadoPaso.fallido(_("El recovery no llegó al modo sideload."))

	def _op_sideload(self, paso: Paso) -> ResultadoPaso:
		nombre = paso.parametros["artefacto"]
		archivo = self._ruta(nombre)
		firma_esperada = bool(paso.parametros.get("firma_esperada", True))
		pregunta_ab = bool(paso.parametros.get("pregunta_ab"))
		mas_paquetes = bool(paso.parametros.get("mas_paquetes"))
		estado = {"porcentaje": None, "fin": False}
		ultimo_hito = [-10]

		def al_progreso(porcentaje: int | None, linea: str) -> None:
			if porcentaje is not None:
				estado["porcentaje"] = porcentaje
				self.ui.progreso(porcentaje, _("Transferido aproximadamente el {p} %").format(p=porcentaje))
				if porcentaje - ultimo_hito[0] >= 10:
					ultimo_hito[0] = porcentaje
					self.ui.anunciar(_("{p} por ciento.").format(p=porcentaje))

		hilo_resultado: dict = {}

		def enviar() -> None:
			hilo_resultado["r"] = self.adb.sideload(self.serial, archivo, al_progreso, tiempo=paso.tiempo)
			estado["fin"] = True

		hilo = threading.Thread(target=enviar, daemon=True, name="sideload")
		hilo.start()
		if not firma_esperada:
			self._dormir(5)
			if not estado["fin"]:
				self.ui.mostrar_guia(lineage.guia_responder_si(lineage.PREGUNTA_FIRMA), False)
				self.ui.anunciar(lineage.guia_responder_si(lineage.PREGUNTA_FIRMA).texto(), importante=True)
		guia_ab_mostrada = False
		inicio = self._reloj()
		while not estado["fin"] and self._reloj() - inicio < paso.tiempo + 60:
			if pregunta_ab and not guia_ab_mostrada and (estado["porcentaje"] or 0) >= 45:
				guia = lineage.guia_responder_si(lineage.PREGUNTA_REINICIO_AB) if mas_paquetes else lineage.guia_responder_no(lineage.PREGUNTA_REINICIO_AB)
				self.ui.mostrar_guia(guia, False)
				self.ui.anunciar(_("La transferencia ha terminado o está a punto. ") + guia.texto(), importante=True)
				guia_ab_mostrada = True
			if self.ui.respuesta_guia() == "repetir" and guia_ab_mostrada:
				self.ui.anunciar(guia.texto(), importante=True)
			self._dormir(1)
		hilo.join(timeout=5)
		resultado = hilo_resultado.get("r")
		self.ui.ocultar_guia()
		if resultado is None:
			return ResultadoPaso.desconocido(_("La transferencia no terminó a tiempo."))
		texto = resultado.texto
		if "Total xfer" in texto and resultado.correcto:
			evidencia = _("Transferencia completa (Total xfer). El recovery la ha procesado; la instalación se confirmará con el registro o en el primer arranque.")
			return ResultadoPaso.hecho(evidencia, texto[-400:])
		if "failed to read command" in texto and (pregunta_ab and mas_paquetes or (estado["porcentaje"] or 0) >= 45):
			return ResultadoPaso.hecho(_("Transferencia terminada y el recovery se ha reiniciado (es lo esperado tras responder Yes)."), texto[-400:])
		if "signature" in texto.lower() or "verification failed" in texto.lower():
			return ResultadoPaso.fallido(_("El recovery rechazó la firma del paquete."), texto[-400:])
		return ResultadoPaso.desconocido(_("Transferencia finalizada; resultado de instalación pendiente de confirmar."), texto[-400:])

	def _op_verificar_registro_recovery(self, paso: Paso) -> ResultadoPaso:
		if self.esperar(self._recovery_con_shell, 90) != "detectado":
			return ResultadoPaso.omitido(_("El recovery no permite leer su registro; se comprobará todo en el primer arranque."))
		registro = self._leer_registro_recovery()
		estado = lineage.estado_instalacion(registro)
		if estado == 0:
			return ResultadoPaso.hecho(_("El registro del recovery confirma la última instalación (estado 0, correcto)."), registro[-800:])
		if estado is None:
			return ResultadoPaso.omitido(_("El registro no contiene el estado de la instalación."))
		return ResultadoPaso.fallido(_("El registro del recovery dice que la instalación terminó con el estado {e} ({nombre}).").format(e=estado, nombre=lineage.ESTADOS_INSTALACION.get(estado, "?")), registro[-800:])

	def _op_reiniciar_sistema(self, paso: Paso) -> ResultadoPaso:
		encontrado = self._localizar()
		if encontrado is not None and encontrado.modo in (Modo.RECOVERY, Modo.SIDELOAD):
			resultado = self.adb.reiniciar(encontrado.serial, "sistema")
			if resultado.correcto:
				return ResultadoPaso.hecho(_("Orden de reinicio al sistema enviada."))
		guia = lineage.guia_reiniciar_sistema()

		def fuera_del_recovery() -> bool:
			actual = self._localizar(aceptar_probable=False)
			return actual is None or actual.modo not in (Modo.RECOVERY, Modo.SIDELOAD, Modo.ANDROID_SIN_AUTORIZAR) or actual.modo == Modo.ANDROID

		resultado = self.esperar(fuera_del_recovery, 300, guia=guia, mostrar_guia_tras=0, permitir_confirmar=True)
		if resultado in ("detectado", "confirmado"):
			return ResultadoPaso.hecho(_("El teléfono se está reiniciando."))
		return ResultadoPaso.fallido(_("El teléfono no se reinició."))

	# ── Operaciones: TWRP ───────────────────────────────────────────────────

	def _twrp(self) -> AdaptadorTwrp:
		return AdaptadorTwrp(self.adb, self.serial)

	def _op_twrp_sondear(self, paso: Paso) -> ResultadoPaso:
		inicio = self._reloj()
		ultimo = ""
		while self._reloj() - inicio < paso.tiempo:
			self._comprobar_cancelacion()
			listo, texto = self._twrp().escuchando()
			if listo:
				return ResultadoPaso.hecho(_("TWRP responde a órdenes ({v}).").format(v=texto))
			ultimo = texto
			self._dormir(5)
		return ResultadoPaso.fallido(ultimo or _("TWRP no responde."))

	def _op_twrp_formatear(self, paso: Paso) -> ResultadoPaso:
		resultado = self._twrp().ejecutar(["format", "data"], tiempo=paso.tiempo)
		if resultado.correcto is True:
			return ResultadoPaso.hecho(_("Formato hecho: {motivo}").format(motivo=resultado.motivo), resultado.registro_nuevo[-600:])
		if resultado.correcto is False:
			return ResultadoPaso.fallido(_("El formato falló: {motivo}").format(motivo=resultado.motivo), resultado.registro_nuevo[-600:])
		return ResultadoPaso.desconocido(resultado.motivo, resultado.registro_nuevo[-600:])

	# Órdenes pendientes de TWRP (OpenRecoveryScript). Si TWRP se cierra a medias
	# (le pasa a la 3.7.0 tras instalar Android 15, por un fallo de MTP), al volver
	# a arrancar ejecuta otra vez lo que quedó en la cola: un «sideload» antiguo se
	# queda esperando un paquete y bloquea cualquier reinicio pedido después.
	ORDEN_VACIAR_COLA_TWRP = "rm -f /tmp/openrecoveryscript /cache/recovery/openrecoveryscript"

	def _vaciar_cola_twrp(self) -> bool:
		"""Borra la cola de órdenes pendientes de TWRP (solo vive en la RAM del recovery)."""
		actual = self._localizar(aceptar_probable=False)
		if actual is None or actual.modo != Modo.RECOVERY:
			return False
		resultado = self.adb.shell_interno(self.serial, self.ORDEN_VACIAR_COLA_TWRP, tiempo=20)
		return resultado.correcto

	def _op_twrp_reiniciar(self, paso: Paso) -> ResultadoPaso:
		"""Reinicia desde TWRP y comprueba que el teléfono LLEGA al modo pedido.

		Casos reales (OnePlus 6, TWRP 3.7.0, 28-11-2026):

		- TWRP se reinició solo tras instalar y retomó la orden «sideload»
		  pendiente: en sideload no hay shell, pero minadbd acepta «adb reboot».
		- TWRP volvió a la pantalla de inicio con «sideload» y «reboot bootloader»
		  en su cola: el reinicio quedaba detrás del sideload y no ocurría nunca.

		Por eso: se vacía la cola, se reinicia por adb (no depende de la cola) y,
		si no llega, se prueba «twrp reboot» y después «reboot» del shell. Si el
		teléfono vuelve a sideload entre medias, se reinicia por adb en el acto.
		"""
		modo = paso.parametros.get("modo", "bootloader")
		destino = {"bootloader": (Modo.BOOTLOADER,), "recovery": (Modo.RECOVERY,), "sistema": (Modo.ANDROID, Modo.ANDROID_SIN_AUTORIZAR)}.get(modo, (Modo.BOOTLOADER,))
		en_sideload_reiniciado = [False]

		def llegado() -> bool:
			actual = self._localizar(aceptar_probable=True)
			if actual is None:
				return False
			self.serial = actual.serial
			if actual.modo == Modo.SIDELOAD and modo != "sideload" and not en_sideload_reiniciado[0]:
				# TWRP retomó un sideload pendiente: minadbd acepta el reinicio.
				en_sideload_reiniciado[0] = True
				self.adb.reiniciar(self.serial, modo)
				return False
			if modo == "sistema":
				# Android puede tardar en verse por adb: basta con haber salido de TWRP.
				return actual.modo not in (Modo.RECOVERY, Modo.SIDELOAD, Modo.BOOTLOADER, Modo.FASTBOOTD)
			return actual.modo in destino

		def con_adb() -> str:
			self.adb.reiniciar(self.serial, modo)
			return _("adb")

		def con_twrp() -> str:
			self._twrp().ejecutar(["reboot"] if modo == "sistema" else ["reboot", modo], tiempo=30)
			return _("TWRP")

		def con_shell() -> str:
			self.adb.shell_interno(self.serial, "reboot" if modo == "sistema" else f"reboot {modo}", tiempo=20)
			return _("la orden reboot del recovery")

		limite = 600 if modo == "sistema" else 120
		for intento, metodo in enumerate((con_adb, con_twrp, con_shell), start=1):
			en_sideload_reiniciado[0] = False
			actual = self._localizar()
			if actual is not None and actual.modo in destino and modo != "sistema":
				return ResultadoPaso.hecho(_("El teléfono ya estaba en el modo pedido."))
			if actual is not None and actual.modo == Modo.SIDELOAD:
				self.adb.reiniciar(self.serial, modo)
				via = _("adb (TWRP estaba en modo sideload)")
			else:
				vaciada = self._vaciar_cola_twrp()
				via = metodo()
				if vaciada:
					via = _("{via}, tras vaciar la cola de órdenes pendientes de TWRP").format(via=via)
			if self.esperar(llegado, limite) == "detectado" or (modo == "sistema" and self._localizar(aceptar_probable=False) is None):
				if intento == 1:
					return ResultadoPaso.hecho(_("Reiniciado por {via}; el teléfono ha llegado al modo pedido.").format(via=via))
				return ResultadoPaso.hecho(_("Reiniciado por {via} en el intento {n}.").format(via=via, n=intento))
			limite = 600 if modo == "sistema" else 90
		return ResultadoPaso.fallido(_("El teléfono no llegó al modo pedido tras reiniciar desde TWRP."))

	def _op_twrp_sideload(self, paso: Paso) -> ResultadoPaso:
		archivo = self._ruta(paso.parametros["artefacto"])
		twrp = self._twrp()
		posicion = twrp.tamano_registro()
		twrp.iniciar_sideload()
		if self.esperar(self._en_modo(Modo.SIDELOAD), 120) != "detectado":
			return ResultadoPaso.fallido(_("TWRP no pasó al modo sideload."))

		def al_progreso(porcentaje: int | None, linea: str) -> None:
			if porcentaje is not None:
				self.ui.progreso(porcentaje, _("Transferido aproximadamente el {p} %").format(p=porcentaje))

		resultado = self.adb.sideload(self.serial, archivo, al_progreso, tiempo=paso.tiempo)
		if self.esperar(self._en_modo(Modo.RECOVERY), 300) != "detectado":
			return ResultadoPaso.desconocido(_("Transferencia terminada, pero TWRP no volvió a responder."), resultado.texto[-400:])
		registro = AdaptadorTwrp(self.adb, self.serial).registro_desde(posicion)
		from app.recovery.twrp import juzgar, lineas_clave

		self._guardar_registro_recovery(paso, registro)
		# Si TWRP se cerró a medias, su cola conserva este «sideload» y lo repetiría.
		self._vaciar_cola_twrp()
		correcto, _codigo, motivo = juzgar(resultado.texto, registro)
		detalle = lineas_clave(registro)
		if correcto is True:
			return ResultadoPaso.hecho(_("Instalado: {motivo}").format(motivo=motivo), detalle)
		if correcto is False:
			return ResultadoPaso.fallido(_("La instalación falló: {motivo}").format(motivo=motivo), detalle)
		return ResultadoPaso.desconocido(_("Transferencia finalizada; resultado de instalación pendiente de confirmar."), detalle)

	def _guardar_registro_recovery(self, paso: Paso, registro: str) -> None:
		"""Guarda el registro completo del recovery de ese paso junto a la sesión (para diagnóstico)."""
		try:
			ruta = paths.ruta_sesiones() / f"{self.sesion.id}-{paso.id}-recovery.log"
			ruta.write_text(registro, encoding="utf-8")
		except OSError:
			log.warning("No se pudo guardar el registro del recovery del paso %s", paso.id, exc_info=True)

	def _op_verificar_cambio_ranura(self, paso: Paso) -> ResultadoPaso:
		ranura = (self.fastboot.variable(self.serial, "current-slot") or "").lstrip("_") or None
		inicial = self.sesion.ranura_inicial
		if ranura and inicial and ranura != inicial:
			return ResultadoPaso.hecho(_("La ranura activa ha pasado de {a} a {b}: la ROM se instaló.").format(a=inicial, b=ranura))
		if ranura and inicial:
			return ResultadoPaso.desconocido(_("La ranura activa sigue siendo {a}: la instalación no se puede confirmar.").format(a=ranura))
		return ResultadoPaso.desconocido(_("El bootloader no informa de la ranura activa."))

	# ── Operaciones: primer arranque ────────────────────────────────────────

	def _op_esperar_primer_arranque(self, paso: Paso) -> ResultadoPaso:
		sin_autorizar: list[float] = []

		def en_android() -> bool:
			encontrado = self._localizar(aceptar_probable=True)
			if encontrado is not None and encontrado.modo == Modo.ANDROID_SIN_AUTORIZAR and getattr(self.seleccion, "autorizar_pc", True):
				# El paquete autorizó la clave de la aplicación; si el teléfono no la acepta,
				# lo normal es que el servidor de adb lo arrancara otro programa sin ella.
				sin_autorizar.append(self._reloj())
				if len(sin_autorizar) > 1 and sin_autorizar[-1] - sin_autorizar[0] >= 30 and not getattr(self, "_servidor_reiniciado", False):
					self._servidor_reiniciado = True
					log.info("Teléfono sin autorizar en el primer arranque: se reinicia el servidor de adb con la clave de la aplicación.")
					self.adb.reiniciar_servidor()
				return False
			if encontrado is not None and encontrado.modo == Modo.ANDROID:
				self.serial = encontrado.serial
				return self.adb.shell(self.serial, ["getprop", "sys.boot_completed"], tiempo=15).salida.strip() == "1"
			return False

		self.ui.anunciar(_("Primer arranque en curso. Puede tardar hasta 15 minutos; la aplicación le avisará."), importante=True)
		resultado = self.esperar(en_android, paso.tiempo)
		if resultado == "detectado":
			return ResultadoPaso.hecho(_("Android ha arrancado y confía en este PC."))
		guia = self.guia_talkback()
		self.ui.mostrar_guia(guia, False)
		return ResultadoPaso.fallido(_("Android no respondió por USB a tiempo. Si el teléfono ha arrancado, active TalkBack con las teclas de volumen como se indica."))

	def _op_configurar_accesibilidad(self, paso: Paso) -> ResultadoPaso:
		configurador = ConfiguradorPrimerArranque(self.adb, self.serial, self.cancelacion)
		apks = [self._ruta(f"complemento:{i}") for i in paso.parametros.get("apks", [])]
		informe = configurador.configurar(paso.parametros.get("idioma", "es-ES"), apks=apks)
		self.informe_accesibilidad = informe
		self.ui.anunciar(informe.texto(), importante=True)
		if informe.talkback_activo:
			return ResultadoPaso.hecho(_("TalkBack activo y voz configurada."), informe.texto())
		return ResultadoPaso.hecho(_("Configuración aplicada con avisos."), informe.texto())

	def guia_talkback(self) -> GuiaFisica:
		return GuiaFisica(
			titulo=_("Activar TalkBack en el asistente de Android"),
			pasos=[
				_("Espere a que el teléfono termine de arrancar: vibrará y mostrará el asistente de bienvenida."),
				_("Mantenga pulsadas a la vez las dos teclas de volumen durante unos tres segundos."),
				_("La primera vez, Android lee un aviso. Suelte y vuelva a mantener las dos teclas de volumen otros tres segundos: TalkBack se activa y empieza a hablar."),
				_("Si no habla, compruebe que el volumen multimedia no está al mínimo."),
			],
			comprobacion=_("Este atajo funciona si la ROM o las GApps instaladas incluyen TalkBack (por ejemplo MindTheGapps)."),
			origen=_("Ayuda de accesibilidad de Google y código AOSP AccessibilityShortcutController"),
			estado="documentado",
			accion="talkback",
		)

	def _op_grapheneos_instalar(self, paso: Paso) -> ResultadoPaso:
		"""Ejecuta el ``script.txt`` del zip FIRMADO de GrapheneOS orden a orden.

		Antes de escribir nada se valida el script entero (lista blanca y producto).
		Un fallo antes de la primera escritura es «fallido»; después, «desconocido».
		"""
		from app.motor import grapheneos as gos

		zip_ruta = self._ruta(paso.parametros.get("artefacto", "rom"))
		carpeta = zip_ruta.with_name(zip_ruta.stem)
		self.ui.anunciar(_("Extrayendo la imagen de GrapheneOS (unos 2 GB; tarda unos minutos)..."))
		carpeta = gos.extraer(zip_ruta, carpeta, lambda h, t: self.ui.progreso(int(h * 100 / t), _("Extrayendo")))
		try:
			ordenes = gos.analizar((carpeta / "script.txt").read_text(encoding="utf-8"), self.perfil.codename, carpeta)
		except gos.ScriptNoAdmitido as error:
			return ResultadoPaso.fallido(_("El script de instalación no se puede usar: {e}. No se ha escrito nada.").format(e=error))
		escrito = False
		total = len(ordenes)
		for numero, orden in enumerate(ordenes, 1):
			if not escrito:
				self._comprobar_cancelacion()
			self.ui.progreso(int(numero * 100 / total), _("Orden {n} de {t}: {o}").format(n=numero, t=total, o=orden.texto))
			if orden.verbo == "check-var":
				nombre, esperado = orden.argumentos
				valor = (self.fastboot.variable(self.serial, nombre) or "").strip()
				if nombre == "current-slot":
					valor = valor.lstrip("_")
				if valor.lower() != esperado.lower():
					texto = _("El teléfono no cumple «{o}» (tiene «{v}»).").format(o=orden.texto, v=valor or "?")
					return ResultadoPaso.desconocido(texto) if escrito else ResultadoPaso.fallido(texto + " " + _("No se ha escrito nada."))
				continue
			if orden.verbo == "reboot-bootloader":
				self.fastboot.reiniciar(self.serial, "bootloader")
				self._dormir(5)
				if self.esperar(self._en_modo(Modo.BOOTLOADER), 180) != "detectado":
					return ResultadoPaso.desconocido(_("El teléfono no volvió al bootloader tras «{o}».").format(o=orden.texto))
				continue
			if orden.verbo == "maybe-cancel-snapshot-update":
				estado = (self.fastboot.variable(self.serial, "snapshot-update-status") or "").strip().lower()
				if estado and estado != "none":
					self.fastboot.orden_grapheneos(self.serial, ["snapshot-update", "cancel"], tiempo=120)
					escrito = True
				continue
			argumentos = orden.argumentos_fastboot(carpeta)
			resultado = self.fastboot.orden_grapheneos(self.serial, argumentos, tiempo=1200)
			if orden.escribe:
				escrito = True
			if not fb.resultado_ok(resultado):
				detalle = fb.motivo_fallo(resultado.texto) or resultado.texto[-300:]
				texto = _("Falló «{o}»: {d}").format(o=orden.texto, d=detalle)
				if not escrito:
					return ResultadoPaso.fallido(texto + " " + _("No se ha escrito nada."), resultado.texto[-800:])
				return ResultadoPaso.desconocido(texto, resultado.texto[-800:])
		return ResultadoPaso.hecho(_("GrapheneOS escrito: las {n} órdenes del script oficial respondieron OKAY.").format(n=total))

	def _op_bloquear(self, paso: Paso) -> ResultadoPaso:
		if (self.fastboot.variable(self.serial, "unlocked") or "").lower() == "no":
			return ResultadoPaso.omitido(_("El bootloader ya está bloqueado."))
		guia = GuiaFisica(
			titulo=_("Confirmar el bloqueo del bootloader en el teléfono"),
			pasos=[
				_("El teléfono pregunta si quiere bloquear el bootloader. La opción seleccionada es la de no bloquear."),
				_("Pulse Volumen abajo (o Volumen arriba) una vez para seleccionar la opción de bloquear."),
				_("Pulse una vez el botón de encendido para confirmar. El teléfono se borra otra vez y vuelve al bootloader."),
			],
			comprobacion=_("La aplicación comprobará por USB que el bootloader queda bloqueado."),
			origen=_("Guía de instalación de GrapheneOS (grapheneos.org/install/cli)"),
			estado="pendiente_validar",
			accion="bloqueo",
		)
		resultado = self.fastboot.bloquear(self.serial)
		if "FAILED" in resultado.texto:
			return ResultadoPaso.fallido(_("El bootloader rechazó el bloqueo: {m}").format(m=fb.motivo_fallo(resultado.texto)))

		def bloqueado() -> bool:
			actual = self._localizar(aceptar_probable=False)
			if actual is None or actual.modo != Modo.BOOTLOADER:
				return False
			return (self.fastboot.variable(actual.serial, "unlocked") or "").lower() == "no"

		if self.esperar(bloqueado, paso.tiempo, guia=guia) == "detectado":
			return ResultadoPaso.hecho(_("Bootloader bloqueado (comprobado con fastboot)."))
		return ResultadoPaso.desconocido(_("No se pudo comprobar que el bootloader quedara bloqueado."))

	def guia_talkback_grapheneos(self) -> GuiaFisica:
		return GuiaFisica(
			titulo=_("Primer arranque de GrapheneOS con TalkBack"),
			pasos=[
				_("El teléfono arranca GrapheneOS. Si se para en una pantalla del bootloader, pulse una vez el botón de encendido (opción Start)."),
				_("En el asistente de bienvenida, mantenga pulsadas a la vez las dos teclas de volumen unos tres segundos. La primera vez se lee un aviso: vuelva a mantenerlas otros tres segundos y TalkBack se activa."),
				_("La voz de GrapheneOS es solo en inglés de Estados Unidos: el asistente hablará en inglés. Deje el idioma en inglés durante el asistente."),
				_("Al terminar el asistente, active la depuración USB (Ajustes, Acerca del teléfono, tocar siete veces Número de compilación; después Sistema, Opciones para desarrolladores, Depuración USB) y conecte el teléfono."),
				_("Después, en esta aplicación, Herramientas, Gestor del teléfono, instale la voz española (eSpeak NG o RHVoice) y cambie el idioma."),
			],
			comprobacion=_("Pulse «Ya lo he hecho» cuando TalkBack esté hablando."),
			origen=_("grapheneos.org/usage#accessibility y foro oficial de GrapheneOS"),
			estado="documentado",
			accion="talkback",
		)

	def _op_guia_primer_arranque(self, paso: Paso) -> ResultadoPaso:
		guia = self.guia_talkback_grapheneos() if paso.parametros.get("variante") == "grapheneos" else self.guia_talkback()
		self.ui.mostrar_guia(guia, True)
		self.ui.anunciar(guia.texto(), importante=True)
		self.esperar(lambda: False, 1800, guia=guia, permitir_confirmar=True)
		return ResultadoPaso.hecho(_("Instrucciones del primer arranque dadas."))

	def _op_informe_final(self, paso: Paso) -> ResultadoPaso:
		ruta = paths.ruta_sesiones() / f"{self.sesion.id}-informe.txt"
		ruta.write_text(self.informe_texto(), encoding="utf-8")
		return ResultadoPaso.hecho(_("Informe guardado en {ruta}.").format(ruta=ruta.name))

	def informe_texto(self) -> str:
		lineas = [_("Informe de la instalación {id}").format(id=self.sesion.id), ""]
		lineas.extend(self.sesion.seleccion_resumen)
		lineas.append("")
		total = len(self.sesion.pasos)
		for indice, paso in enumerate(self.sesion.pasos, 1):
			lineas.append(_("Paso {n} de {t}: {titulo} — {estado}. {evidencia}").format(n=indice, t=total, titulo=paso.titulo, estado=paso.estado.descripcion, evidencia=paso.evidencia))
		if self.informe_accesibilidad is not None:
			lineas.extend(["", self.informe_accesibilidad.texto()])
		lineas.extend(["", _("Historial:")])
		lineas.extend(self.sesion.historial)
		return "\n".join(lineas)


class _Cancelacion:
	def __init__(self, evento: threading.Event) -> None:
		self._evento = evento

	@property
	def cancelado(self) -> bool:
		return self._evento.is_set()


__all__ = ["Ejecutor", "InterfazMotor", "InterfazSilenciosa", "Recursos", "Sesion", "sesiones_guardadas", "Detenido", "Riesgo"]
