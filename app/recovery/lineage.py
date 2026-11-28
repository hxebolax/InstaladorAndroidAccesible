"""Lineage Recovery (y recoveries derivados del de AOSP): menús, teclas y registro.

Menús derivados del código fuente de LineageOS/android_bootable_recovery,
rama lineage-22.2 (``recovery_ui/device.cpp``, ``screen_ui.cpp``,
``install/install.cpp``), consultado el 28-11-2026:

- Menú principal: Reboot system now, Apply update, Factory reset, Advanced.
- Apply update: Apply from ADB, volúmenes montables.
- Factory reset: Format data/factory reset (y Format cache si hay caché).
- Advanced: (Enter fastboot), Reboot to bootloader, Reboot to recovery,
  Mount/unmount system, View recovery logs, Enable ADB, Power off.
- Cada menú empieza en la primera opción; Volumen abajo baja, Volumen
  arriba sube, Encendido elige. Al terminar una acción (formatear,
  instalar), el recovery vuelve a mostrar el menú principal desde su
  primera opción (``PromptAndWait`` vuelve a llamar a ``ShowMenu`` con la
  selección 0).
- Confirmación de formato: Cancel (por defecto) y Format data.
- Preguntas sí/no: No (por defecto) y Yes.

Las secuencias de teclas se DEDUCEN de ese código: hasta probarlas en un
teléfono concreto, la guía lo dice y la aplicación comprueba el resultado
por USB siempre que puede.
"""

from __future__ import annotations

import builtins
import re
from dataclasses import dataclass, field


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


@dataclass
class GuiaFisica:
	"""Instrucciones para la persona, paso a paso, con su origen y estado."""

	titulo: str
	pasos: list[str]
	comprobacion: str
	origen: str = ""
	estado: str = "pendiente_validar"
	si_falla: str = ""
	teclas: list[str] = field(default_factory=list)
	# Código de la acción que la persona hace (lo usa el simulador y el registro).
	accion: str = ""

	def texto(self) -> str:
		lineas = [self.titulo, ""]
		lineas.extend(f"{numero}. {paso}" for numero, paso in enumerate(self.pasos, 1))
		lineas.extend(["", self.comprobacion])
		if self.si_falla:
			lineas.extend(["", _("Si algo sale mal: {texto}").format(texto=self.si_falla)])
		if self.estado == "pendiente_validar":
			lineas.extend(["", _("Nota: esta secuencia se ha deducido del código fuente del recovery y todavía no se ha comprobado en su teléfono.")])
		return "\n".join(lineas)


ORIGEN_LINEAGE = _("Código fuente de Lineage Recovery 22.2 (recovery_ui/device.cpp)")


def _pulsar(tecla: str, veces: int) -> str:
	if veces == 1:
		return _("Pulse {tecla} una vez.").format(tecla=tecla)
	return _("Pulse {tecla} {veces} veces, despacio, esperando medio segundo entre pulsación y pulsación.").format(tecla=tecla, veces=veces)


VOL_ABAJO = _("Volumen abajo")
VOL_ARRIBA = _("Volumen arriba")
ENCENDIDO = _("el botón de encendido")


def guia_activar_adb(con_enter_fastboot: bool = False) -> GuiaFisica:
	"""Advanced → Enable ADB, desde el menú principal recién mostrado."""
	bajadas = 5 if con_enter_fastboot else 4
	return GuiaFisica(
		titulo=_("Activar ADB dentro de Lineage Recovery"),
		pasos=[
			_("Está en el menú principal del recovery. La primera opción, Reboot system now, está seleccionada."),
			_pulsar(VOL_ABAJO, 3) + " " + _("Ahora está seleccionada la opción Advanced."),
			_("Pulse {tecla} una vez para entrar en Advanced.").format(tecla=ENCENDIDO),
			_pulsar(VOL_ABAJO, bajadas) + " " + _("Ahora está seleccionada la opción Enable ADB."),
			_("Pulse {tecla} una vez para activarlo.").format(tecla=ENCENDIDO),
		],
		comprobacion=_("La aplicación lo comprobará sola: en cuanto el PC pueda dar órdenes al recovery, se lo dirá."),
		origen=ORIGEN_LINEAGE,
		si_falla=_("Si en un minuto no se detecta, puede que haya entrado en otra opción. Pulse Volumen arriba hasta llegar arriba del todo y Encendido para volver; la aplicación le ofrecerá repetir la guía."),
		teclas=["abajo"] * 3 + ["encendido"] + ["abajo"] * bajadas + ["encendido"],
		accion="activar_adb",
	)


def guia_formatear() -> GuiaFisica:
	"""Factory reset → Format data/factory reset → Format data."""
	return GuiaFisica(
		titulo=_("Formatear los datos (borra todo el teléfono)"),
		pasos=[
			_("Está en el menú principal del recovery, con la primera opción seleccionada."),
			_pulsar(VOL_ABAJO, 2) + " " + _("Ahora está seleccionada la opción Factory reset."),
			_("Pulse {tecla} una vez para entrar.").format(tecla=ENCENDIDO),
			_("Ahora está seleccionada la primera opción, Format data/factory reset. Pulse {tecla} una vez.").format(tecla=ENCENDIDO),
			_("Aparece una confirmación con la opción Cancel seleccionada. {pulsar} Ahora está seleccionada Format data.").format(pulsar=_pulsar(VOL_ABAJO, 1)),
			_("Pulse {tecla} una vez para confirmar el formato. Tarda unos segundos y después el recovery vuelve a su menú principal.").format(tecla=ENCENDIDO),
		],
		comprobacion=_("Si activó ADB en el recovery, la aplicación leerá el registro del recovery para comprobar que el formato terminó bien. Si no, tendrá que confirmarlo usted."),
		origen=ORIGEN_LINEAGE,
		teclas=["abajo", "abajo", "encendido", "encendido", "abajo", "encendido"],
		accion="formatear",
	)


def guia_aplicar_desde_adb() -> GuiaFisica:
	"""Apply update → Apply from ADB."""
	return GuiaFisica(
		titulo=_("Poner el recovery a esperar un paquete desde el PC (Apply from ADB)"),
		pasos=[
			_("Está en el menú principal del recovery, con la primera opción seleccionada."),
			_pulsar(VOL_ABAJO, 1) + " " + _("Ahora está seleccionada la opción Apply update."),
			_("Pulse {tecla} una vez para entrar.").format(tecla=ENCENDIDO),
			_("Ahora está seleccionada la primera opción, Apply from ADB. Pulse {tecla} una vez.").format(tecla=ENCENDIDO),
		],
		comprobacion=_("La aplicación lo detecta sola por USB: el teléfono pasa al modo sideload."),
		origen=ORIGEN_LINEAGE,
		teclas=["abajo", "encendido", "encendido"],
		accion="aplicar_adb",
	)


def guia_responder_si(pregunta: str) -> GuiaFisica:
	"""Preguntas sí/no del recovery: «No» está seleccionado; se elige «Yes»."""
	return GuiaFisica(
		titulo=_("Responder «Yes» en el teléfono"),
		pasos=[
			_("El teléfono muestra ahora esta pregunta: {pregunta}").format(pregunta=pregunta),
			_("La respuesta seleccionada es No. {pulsar} Ahora está seleccionada Yes.").format(pulsar=_pulsar(VOL_ABAJO, 1)),
			_("Pulse {tecla} una vez para confirmar.").format(tecla=ENCENDIDO),
		],
		comprobacion=_("La aplicación sigue con la instalación en cuanto el teléfono responde."),
		origen=_("Código fuente de Lineage Recovery 22.2 (install/install.cpp)"),
		teclas=["abajo", "encendido"],
		accion="responder_si",
	)


def guia_responder_no(pregunta: str) -> GuiaFisica:
	return GuiaFisica(
		titulo=_("Responder «No» en el teléfono"),
		pasos=[
			_("El teléfono muestra ahora esta pregunta: {pregunta}").format(pregunta=pregunta),
			_("La respuesta seleccionada ya es No. Pulse {tecla} una vez.").format(tecla=ENCENDIDO),
		],
		comprobacion=_("La aplicación sigue en cuanto termina la transferencia."),
		origen=_("Código fuente de Lineage Recovery 22.2 (install/install.cpp)"),
		teclas=["encendido"],
		accion="responder_no",
	)


def guia_reiniciar_sistema() -> GuiaFisica:
	return GuiaFisica(
		titulo=_("Arrancar Android por primera vez"),
		pasos=[
			_("Está en el menú principal del recovery. La primera opción, Reboot system now, ya está seleccionada."),
			_("Pulse {tecla} una vez.").format(tecla=ENCENDIDO),
		],
		comprobacion=_("El primer arranque puede tardar hasta 15 minutos. La aplicación le avisará cuando Android responda."),
		origen=ORIGEN_LINEAGE,
		teclas=["encendido"],
		accion="reiniciar_sistema",
	)


PREGUNTA_REINICIO_AB = "To install additional packages, you need to reboot recovery first. Do you want to reboot to recovery now?"
PREGUNTA_FIRMA = "Signature verification failed. Install anyway?"

# ── Registro del recovery ────────────────────────────────────────────────────

_PATRON_ESTADO = re.compile(r"Install (?:from ADB complete \(status: (\d+)\)|completed with status (\d+))")
ESTADOS_INSTALACION = {0: "SUCCESS", 1: "ERROR", 2: "CORRUPT", 3: "NONE", 4: "SKIPPED", 5: "RETRY", 6: "KEY_INTERRUPTED", 7: "REBOOT"}


def estado_instalacion(registro: str) -> int | None:
	"""Último estado de instalación que figura en ``/tmp/recovery.log``."""
	estados = [int(a or b) for a, b in _PATRON_ESTADO.findall(registro)]
	return estados[-1] if estados else None


def formato_completado(registro: str) -> bool | None:
	"""``True`` si el registro dice que terminó el borrado de datos; ``False`` si falló."""
	if "Data wipe complete" in registro:
		return True
	if "Data wipe failed" in registro:
		return False
	return None
