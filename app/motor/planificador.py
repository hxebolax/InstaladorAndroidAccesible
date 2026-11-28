"""Planificador: convierte la elección de la persona en un plan de pasos tipados.

Familias de receta:

- ``lineage_recovery``: la ruta oficial de LineageOS (y derivadas: microG,
  crDroid, DerpFest). Recovery de la ROM escrito en ``boot`` (o en
  ``recovery``), menús por botones guiados y comprobados por USB.
- ``twrp_temporal``: TWRP arrancado con ``fastboot boot`` (no se escribe) y
  manejado por órdenes ADB: formato, sideload y reinicios sin tocar la
  pantalla. Máxima autonomía; compatibilidad con la ROM por cualificar.
- ``eos_recovery``: como la oficial, con el recovery de /e/OS.

El planificador NO ejecuta nada. Si falta algo crítico, el plan sale con
``bloqueos`` y el ejecutor se niega a empezar.
"""

from __future__ import annotations

import builtins
from dataclasses import dataclass, field

from app.catalogo.catalogo import DESBLOQUEO_CON_CODIGO, DESBLOQUEO_EXTERNO, PerfilDispositivo
from app.catalogo.modelos import Cualificacion, OpcionRecovery, OpcionRom, PaqueteComplemento
from app.dispositivos.modelos import Dispositivo, Modo
from app.motor.pasos import Autonomia, Paso, Riesgo
from app.transportes.samloader import particiones_recovery as samloader_particiones


def _(texto: str) -> str:
	traducir = getattr(builtins, "_", None)
	return traducir(texto) if callable(traducir) else texto


@dataclass
class Seleccion:
	"""Lo que la persona eligió en el asistente."""

	rom: OpcionRom
	recovery: OpcionRecovery | None
	complementos: list[PaqueteComplemento] = field(default_factory=list)
	ruta: str = "lineage_recovery"
	paquete_accesible: bool = True
	idioma: str = "es-ES"
	autorizar_pc: bool = True
	activar_adb_recovery: bool = True
	configurar_accesibilidad: bool = True
	codigo_desbloqueo: str | None = None
	aceptar_no_cualificado: bool = False
	# GrapheneOS: volver a bloquear el bootloader al terminar (recomendado por GrapheneOS).
	rebloquear: bool = True


@dataclass
class Plan:
	"""Plan listo para revisar y confirmar."""

	pasos: list[Paso]
	resumen: list[str]
	advertencias: list[str]
	bloqueos: list[str]
	borra_datos: bool
	nivel: str  # «autónomo», «guiado» o «parcialmente asistido»

	@property
	def ejecutable(self) -> bool:
		return not self.bloqueos

	def texto(self) -> str:
		lineas = [_("Resumen del plan:")]
		lineas.extend(f"- {r}" for r in self.resumen)
		if self.bloqueos:
			lineas.append(_("No se puede ejecutar todavía:"))
			lineas.extend(f"- {b}" for b in self.bloqueos)
		if self.advertencias:
			lineas.append(_("Advertencias:"))
			lineas.extend(f"- {a}" for a in self.advertencias)
		lineas.append(_("Pasos:"))
		total = len(self.pasos)
		lineas.extend(p.descripcion_completa(i, total) for i, p in enumerate(self.pasos, 1))
		return "\n".join(lineas)


class _Constructor:
	def __init__(self) -> None:
		self.pasos: list[Paso] = []

	def agregar(self, operacion: str, titulo: str, explicacion: str, riesgo: Riesgo = Riesgo.LECTURA, autonomia: Autonomia = Autonomia.A, tiempo: float = 300.0, **parametros) -> None:
		self.pasos.append(
			Paso(id=f"{len(self.pasos) + 1:02d}-{operacion}", operacion=operacion, titulo=titulo, explicacion=explicacion, riesgo=riesgo, autonomia=autonomia, parametros=parametros, tiempo=tiempo)
		)


def construir_plan(perfil: PerfilDispositivo, dispositivo: Dispositivo, seleccion: Seleccion) -> Plan:
	"""Plan completo desde el estado actual del teléfono."""
	c = _Constructor()
	resumen: list[str] = []
	advertencias: list[str] = []
	bloqueos: list[str] = []
	rom = seleccion.rom
	ruta = seleccion.ruta

	# ── Comprobaciones de coherencia ────────────────────────────────────────
	soportado, motivo = perfil.soportado
	if not soportado:
		bloqueos.append(motivo)
	coincide, motivo = perfil.coincide_con(dispositivo)
	if coincide is False:
		bloqueos.append(motivo)
	elif coincide is None:
		advertencias.append(motivo)
	if rom.codename != perfil.codename:
		bloqueos.append(_("La ROM elegida es para {otro}, no para {codename}.").format(otro=rom.codename, codename=perfil.codename))
	es_grapheneos = ruta == "grapheneos_fastboot"
	if es_grapheneos != (rom.receta == "grapheneos_fastboot"):
		bloqueos.append(_("GrapheneOS solo se instala por su propia ruta, y su ruta solo sirve para GrapheneOS."))
	if seleccion.recovery is None and not es_grapheneos:
		bloqueos.append(_("Falta elegir el recovery."))
	elif seleccion.recovery is not None and seleccion.recovery.codename != perfil.codename:
		bloqueos.append(_("El recovery elegido es para {otro}.").format(otro=seleccion.recovery.codename))
	recovery = seleccion.recovery
	if ruta == "twrp_temporal" and (recovery is None or recovery.tipo not in ("twrp", "orangefox")):
		bloqueos.append(_("La ruta automatizada necesita TWRP u OrangeFox como recovery."))
	if ruta in ("lineage_recovery", "eos_recovery") and recovery is not None and recovery.tipo in ("twrp", "orangefox"):
		bloqueos.append(_("La ruta oficial usa el recovery de la propia ROM, no TWRP."))
	rutas_permitidas = perfil.revisado.get("rutas_permitidas")
	if rutas_permitidas and ruta not in rutas_permitidas:
		bloqueos.append(_("La ruta {ruta} no está revisada para este teléfono.").format(ruta=ruta))
	if not rom.artefacto("rom"):
		bloqueos.append(_("La ROM no tiene paquete de instalación."))
	if recovery is not None and recovery.artefacto is None:
		bloqueos.append(_("El recovery no tiene imagen descargable."))
	familias = {c_.familia for c_ in seleccion.complementos}
	if "microg" in familias and familias & {"mindthegapps", "nikgapps", "litegapps"}:
		bloqueos.append(_("No se pueden mezclar microG y GApps."))
	if rom.incluye_gapps and familias & {"mindthegapps", "nikgapps", "litegapps"}:
		bloqueos.append(_("Esta ROM ya incluye servicios de Google: no añada otro paquete de GApps."))
	for complemento in seleccion.complementos:
		if complemento.tipo_instalacion == "sideload" and complemento.android not in (rom.android, rom.android.split(".")[0]):
			bloqueos.append(_("{nombre} es para Android {a}, y la ROM es Android {b}.").format(nombre=complemento.nombre, a=complemento.android, b=rom.android))
	nivel_minimo = min(rom.cualificacion.nivel, recovery.cualificacion.nivel if recovery else rom.cualificacion.nivel, perfil.cualificacion.nivel)
	if nivel_minimo < Cualificacion.DOCUMENTADA.nivel and not seleccion.aceptar_no_cualificado:
		bloqueos.append(_("La ROM o el recovery solo están «descubiertos» (sin guía oficial revisada). Para instalarlos tiene que aceptar expresamente ese riesgo en el asistente."))
	elif nivel_minimo < Cualificacion.PROBADA_HARDWARE.nivel:
		advertencias.append(_("Esta combinación no se ha probado todavía en un teléfono real con esta aplicación. La aplicación comprobará cada paso y se detendrá ante cualquier duda."))
	for artefacto in rom.artefactos + ([recovery.artefacto] if recovery is not None and recovery.artefacto else []):
		if not artefacto.tiene_hash_publicado:
			advertencias.append(_("{nombre} no tiene hash publicado por su fuente: solo se comprobará su huella local.").format(nombre=artefacto.nombre))
	lector = rom.incluye_lector is True or any(c_.incluye_lector for c_ in seleccion.complementos)
	voz = any(c_.incluye_voz for c_ in seleccion.complementos)
	if not lector:
		advertencias.append(_("Ningún paquete elegido incluye un lector de pantalla: el primer arranque NO será accesible. Elija MindTheGapps o el complemento GoogleTalkback."))
	if es_grapheneos:
		advertencias.append(_("GrapheneOS habla solo en inglés de Estados Unidos en el asistente. La voz española se instala después, con la depuración USB activada, desde el Gestor del teléfono."))
	elif not voz and rom.incluye_gapps is False:
		advertencias.append(_("Ningún paquete elegido incluye una voz. Añada eSpeak NG o Google TTS."))
	if perfil.firmware_android and not es_grapheneos:
		advertencias.append(_("Requisito de firmware: {texto}").format(texto=(perfil.revisado.get("firmware") or {}).get("descripcion") or _("Android {v} del fabricante.").format(v=perfil.firmware_android)))

	# ── Pasos comunes ───────────────────────────────────────────────────────
	c.agregar("comprobar_identidad", _("Comprobar el teléfono"), _("Vuelve a leer la identidad del teléfono y la compara con el perfil."))
	c.agregar("comprobar_artefactos", _("Comprobar los archivos"), _("Comprueba que todos los archivos descargados siguen íntegros."), tiempo=1800)
	en_android = dispositivo.modo in (Modo.ANDROID, Modo.ANDROID_SIN_AUTORIZAR)
	desbloqueado = dispositivo.desbloqueado
	# Samsung no tiene fastboot: el recovery se escribe en modo Download con samloader-rs.
	es_samsung = perfil.metodo == "samloader_rs"
	if es_samsung:
		if ruta != "lineage_recovery":
			bloqueos.append(_("En los Samsung solo se admite la ruta oficial con Lineage Recovery (modo Download y samloader-rs)."))
		advertencias.append(
			_("Samsung: la ruta con samloader-rs sigue la guía oficial de LineageOS, pero NO se ha probado todavía con ningún Samsung real. Necesita el controlador USB de Samsung instalado en Windows.")
		)
	if en_android:
		c.agregar("comprobar_bateria", _("Comprobar la batería"), _("La batería debe tener al menos el {n} %.").format(n=perfil.bateria_minima), minimo=perfil.bateria_minima)
		# GrapheneOS escribe su propio firmware (bootloader y radio) desde el zip firmado.
		if perfil.firmware_android and not es_grapheneos:
			c.agregar("comprobar_firmware", _("Comprobar el firmware"), _("Comprueba la versión de Android del fabricante."), requerido=perfil.firmware_android)
		if desbloqueado is not True and not (es_samsung and perfil.ficha.get("no_oem_unlock_switch")):
			c.agregar(
				"preparar_desbloqueo",
				_("Permitir el desbloqueo en Android"),
				_("Activa en Ajustes, Opciones para desarrolladores, «Desbloqueo OEM». La aplicación lo comprueba por USB si el teléfono lo informa."),
				autonomia=Autonomia.B,
			)
		if es_samsung:
			c.agregar("reiniciar_adb", _("Reiniciar al modo Download"), _("Reinicia el Samsung en modo Download con «adb reboot download», sin botones."), riesgo=Riesgo.REINICIO, modo="download")
		else:
			c.agregar("reiniciar_adb", _("Reiniciar al bootloader"), _("Reinicia el teléfono en modo fastboot."), riesgo=Riesgo.REINICIO, modo="bootloader")
	if es_samsung:
		particiones = samloader_particiones(perfil.particion_recovery, perfil.es_ab)
		c.agregar("samsung_esperar_descarga", _("Esperar el modo Download"), _("Espera a que samloader-rs detecte el teléfono en modo Download."), riesgo=Riesgo.REINICIO, tiempo=300, guia_teclas=perfil.tecla_bootloader)
		c.agregar(
			"samsung_flashear_recovery",
			_("Escribir Lineage Recovery"),
			_("Escribe el recovery con «samloader flash --partition {p} --no-reboot». El teléfono seguirá diciendo «Downloading... Do not turn off target»: es normal.").format(p=" ".join(particiones)),
			riesgo=Riesgo.ESCRITURA,
			particiones=particiones,
			artefacto="recovery_elegido",
		)
		c.agregar(
			"samsung_a_recovery",
			_("Entrar en el recovery"),
			_("Le guía para forzar el reinicio y entrar directamente en el recovery; la aplicación le avisa por voz del momento exacto de cambiar de botón."),
			riesgo=Riesgo.REINICIO,
			autonomia=Autonomia.B,
			guia_teclas=perfil.tecla_recovery,
			tiempo=300,
		)
		if perfil.particiones_previas:
			bloqueos.append(_("Este Samsung necesita escribir otras particiones antes del recovery; esta aplicación todavía no lo hace."))
		especial = perfil.ficha.get("before_recovery_install")
		if isinstance(especial, str) and especial != "samsung_exynos9xxx":
			bloqueos.append(_("Este Samsung necesita pasos previos especiales (vbmeta y restablecimiento de fábrica) que esta aplicación todavía no guía."))
		elif especial == "samsung_exynos9xxx" and desbloqueado is not True:
			advertencias.append(
				_("Antes de empezar, el bootloader debe estar desbloqueado desde el modo Download («Device unlock mode») y el desbloqueo OEM activado de nuevo tras el asistente de Samsung. Si no lo ha hecho, el recovery no se escribirá.")
			)
	else:
		c.agregar("esperar_modo", _("Esperar el modo fastboot"), _("Espera a que el teléfono aparezca en fastboot."), riesgo=Riesgo.REINICIO, modos=["bootloader"], tiempo=180, guia_teclas=perfil.tecla_bootloader)
		c.agregar("leer_bootloader", _("Leer el estado del bootloader"), _("Lee si está desbloqueado, la ranura activa y el producto."))

	if desbloqueado is not True and not es_samsung:
		if perfil.metodo in DESBLOQUEO_EXTERNO:
			bloqueos.append(_("El bootloader de este teléfono se desbloquea con una herramienta del fabricante fuera de esta aplicación. Desbloquéelo primero y vuelva a empezar."))
		else:
			orden = perfil.orden_desbloqueo
			if perfil.metodo in DESBLOQUEO_CON_CODIGO:
				if not seleccion.codigo_desbloqueo:
					bloqueos.append(_("Este fabricante exige un código de desbloqueo. Escríbalo en el asistente."))
				base = [x for x in orden.split() if x.lower() not in ("fastboot", "fastboot.exe")]
				orden = f"{base[0] if base else 'oem'} unlock {seleccion.codigo_desbloqueo or ''}".strip()
			from app.transportes.fastboot import normalizar_desbloqueo

			if normalizar_desbloqueo(orden) is None:
				bloqueos.append(_("La orden de desbloqueo de este teléfono («{o}») no está admitida por esta aplicación; desbloquéelo antes a mano.").format(o=orden))
			nombre_guia = (perfil.revisado.get("desbloqueo") or {}).get("guia") or "desbloqueo_oneplus"
			guia_desbloqueo = nombre_guia if perfil.guia(nombre_guia) else "desbloqueo_generico"
			c.agregar(
				"desbloquear",
				_("Desbloquear el bootloader (BORRA TODO)"),
				_("Envía la orden de desbloqueo y le guía para confirmarla con los botones. El teléfono se borra por completo."),
				riesgo=Riesgo.BORRADO,
				autonomia=Autonomia.B,
				orden=orden,
				guia=guia_desbloqueo,
				tiempo=900,
			)
			c.agregar("esperar_modo", _("Volver al modo fastboot"), _("Tras el desbloqueo el teléfono se reinicia. Si arranca Android, la aplicación le dirá cómo volver al modo fastboot con los botones."), riesgo=Riesgo.REINICIO, modos=["bootloader"], tiempo=1200, guia_teclas=perfil.tecla_bootloader)
			c.agregar("verificar_desbloqueo", _("Comprobar el desbloqueo"), _("Comprueba que el bootloader quedó desbloqueado."))

	# ── Ruta oficial (recovery de la ROM) ──────────────────────────────────
	paquetes_sideload = [c_ for c_ in seleccion.complementos if c_.tipo_instalacion == "sideload" and c_.artefacto]
	hay_paquete_propio = seleccion.paquete_accesible
	extras = len(paquetes_sideload) + (1 if hay_paquete_propio else 0)
	if ruta in ("lineage_recovery", "eos_recovery"):
		# En Samsung el recovery ya se escribió en modo Download; desde aquí la ruta es la misma.
		if not es_samsung:
			from app.transportes.fastboot import PARTICIONES_PERMITIDAS

			previa = perfil.ficha.get("before_recovery_install") if isinstance(perfil.ficha.get("before_recovery_install"), dict) else {}
			en_fastbootd = bool(perfil.ficha.get("requires_fastbootd") or previa.get("reboot_fastbootd"))
			if perfil.ficha.get("is_ab_rdap"):
				if rom.artefacto("super_empty") is None:
					bloqueos.append(_("Este teléfono usa particiones dinámicas reajustadas y la ROM no publica super_empty.img."))
				else:
					c.agregar("borrar_super", _("Preparar las particiones dinámicas"), _("Ejecuta «fastboot wipe-super» con super_empty.img de la misma build, como indica la guía oficial."), riesgo=Riesgo.BORRADO, artefacto="super_empty")
			previas = [p for p in perfil.particiones_previas]
			for particion in previas:
				if particion not in PARTICIONES_PERMITIDAS:
					bloqueos.append(_("La receta oficial escribe la partición {particion}, que esta aplicación no toca por seguridad.").format(particion=particion))
				elif rom.artefacto(particion) is None:
					bloqueos.append(_("La receta necesita {particion}.img y la ROM no lo publica.").format(particion=particion))
			if previas and en_fastbootd:
				c.agregar("reiniciar_fastboot", _("Entrar en fastbootd"), _("Reinicia en fastbootd, donde la guía oficial escribe estas particiones."), riesgo=Riesgo.REINICIO, modo="fastbootd")
				c.agregar("esperar_modo", _("Esperar fastbootd"), _("Espera a que el teléfono aparezca en fastbootd."), riesgo=Riesgo.REINICIO, modos=["fastbootd"], tiempo=180, guia_teclas=perfil.tecla_bootloader)
			for particion in previas:
				if particion in PARTICIONES_PERMITIDAS and rom.artefacto(particion) is not None:
					c.agregar("flashear", _("Escribir {particion}").format(particion=particion), _("Escribe {particion}.img de la misma build de la ROM.").format(particion=particion), riesgo=Riesgo.ESCRITURA, particion=particion, artefacto=particion)
			if previas:
				c.agregar("reiniciar_fastboot", _("Reiniciar el bootloader"), _("Reinicia el bootloader para seguir."), riesgo=Riesgo.REINICIO, modo="bootloader")
				c.agregar("esperar_modo", _("Esperar el modo fastboot"), _("Espera a que vuelva el bootloader."), riesgo=Riesgo.REINICIO, modos=["bootloader"], tiempo=180, guia_teclas=perfil.tecla_bootloader)
			particion = perfil.particion_recovery
			if particion not in PARTICIONES_PERMITIDAS:
				bloqueos.append(_("El recovery de este teléfono va en la partición {particion}, que esta aplicación no escribe.").format(particion=particion))
			if perfil.ficha.get("needs_fastboot_boot"):
				c.agregar("arrancar_temporal", _("Arrancar el recovery"), _("Arranca el recovery de forma temporal."), riesgo=Riesgo.REINICIO, artefacto="recovery_elegido")
			else:
				c.agregar("flashear", _("Escribir el recovery en {particion}").format(particion=particion), _("Escribe el recovery de la ROM en la partición {particion}.").format(particion=particion), riesgo=Riesgo.ESCRITURA, particion=particion, artefacto="recovery_elegido")
				if perfil.entrada_recovery == "fastboot_boot":
					c.agregar("arrancar_temporal", _("Arrancar el recovery"), _("La guía oficial arranca el recovery con «fastboot boot» después de escribirlo."), riesgo=Riesgo.REINICIO, artefacto="recovery_elegido")
				else:
					c.agregar(
						"entrar_recovery",
						_("Entrar en el recovery"),
						_("Intenta entrar por orden de fastboot y, si el teléfono no lo admite, le guía por el menú del bootloader."),
						riesgo=Riesgo.REINICIO,
						autonomia=Autonomia.B,
						metodo=perfil.entrada_recovery,
						# Se prueba siempre la orden: si el bootloader no la admite, responde FAILED sin cambiar nada.
						probar_orden=bool((perfil.revisado.get("recovery") or {}).get("probar_fastboot_reboot_recovery", True)),
						guia_teclas=perfil.tecla_recovery,
						tiempo=300,
					)
		if seleccion.activar_adb_recovery:
			c.agregar("lineage_activar_adb", _("Activar ADB en el recovery"), _("Le guía para activar ADB en el recovery; así la aplicación puede comprobar el formato y entrar sola en modo sideload."), autonomia=Autonomia.B, tiempo=300)
		c.agregar(
			"lineage_formatear",
			_("Formatear datos (BORRA TODO)"),
			_("Le guía por el menú Factory reset, Format data. Borra el almacenamiento interno y el cifrado anterior."),
			riesgo=Riesgo.BORRADO,
			autonomia=Autonomia.B if seleccion.activar_adb_recovery else Autonomia.C,
			tiempo=600,
		)
		c.agregar(
			"entrar_sideload",
			_("Preparar la instalación por cable"),
			_("Pone el recovery a esperar el paquete (Apply from ADB): solo con una orden si ADB está activo, o guiándole por el menú."),
			riesgo=Riesgo.REINICIO,
			autonomia=Autonomia.A if seleccion.activar_adb_recovery else Autonomia.B,
			por_orden=seleccion.activar_adb_recovery,
			tiempo=300,
		)
		c.agregar(
			"sideload",
			_("Instalar {rom}").format(rom=rom.nombre_visible),
			_("Envía la ROM al recovery. El porcentaje puede quedarse en torno al 47 %: es normal."),
			riesgo=Riesgo.ESCRITURA,
			artefacto="rom",
			firma_esperada=True,
			pregunta_ab=perfil.es_ab,
			mas_paquetes=extras > 0,
			tiempo=3600,
		)
		for indice, complemento in enumerate(paquetes_sideload):
			c.agregar("entrar_sideload", _("Preparar la instalación de {nombre}").format(nombre=complemento.nombre), _("Le guía para elegir otra vez Apply update, Apply from ADB."), riesgo=Riesgo.REINICIO, autonomia=Autonomia.B, por_orden=False, tiempo=600)
			c.agregar(
				"sideload",
				_("Instalar {nombre} {variante}").format(nombre=complemento.nombre, variante=complemento.variante),
				_("Envía el paquete. El recovery avisará de que la firma no es la de la ROM: la aplicación le guía para aceptarlo."),
				riesgo=Riesgo.ESCRITURA,
				artefacto=f"complemento:{complemento.id}",
				firma_esperada=False,
				pregunta_ab=False,
				mas_paquetes=indice < len(paquetes_sideload) - 1 or hay_paquete_propio,
				tiempo=1800,
			)
		if hay_paquete_propio:
			c.agregar("entrar_sideload", _("Preparar la instalación del paquete de accesibilidad"), _("Le guía para elegir otra vez Apply update, Apply from ADB."), riesgo=Riesgo.REINICIO, autonomia=Autonomia.B, por_orden=False, tiempo=600)
			c.agregar(
				"sideload",
				_("Instalar el paquete «Primer arranque accesible»"),
				_("Idioma {idioma} por defecto{adb}.").format(idioma=seleccion.idioma, adb=_(" y depuración USB autorizada solo para este PC") if seleccion.autorizar_pc else ""),
				riesgo=Riesgo.ESCRITURA,
				artefacto="paquete_accesible",
				firma_esperada=False,
				pregunta_ab=False,
				mas_paquetes=False,
				tiempo=600,
			)
			c.agregar("verificar_registro_recovery", _("Comprobar la instalación en el registro"), _("Si el recovery ya confía en este PC, lee su registro para confirmar que cada paquete se instaló bien."))
		c.agregar("reiniciar_sistema", _("Arrancar Android"), _("Reinicia al sistema con una orden si es posible, o le guía para elegir Reboot system now."), riesgo=Riesgo.REINICIO, autonomia=Autonomia.B)

	# ── Ruta automatizada (TWRP temporal) ──────────────────────────────────
	elif ruta == "twrp_temporal":
		c.agregar("arrancar_temporal", _("Arrancar TWRP"), _("Arranca TWRP desde el PC sin escribirlo en el teléfono."), riesgo=Riesgo.REINICIO, artefacto="recovery_elegido")
		c.agregar("twrp_sondear", _("Comprobar TWRP"), _("Comprueba que TWRP responde a órdenes ADB."), tiempo=180)
		c.agregar("twrp_formatear", _("Formatear datos (BORRA TODO)"), _("Ejecuta «twrp format data» y comprueba el registro."), riesgo=Riesgo.BORRADO, tiempo=900)
		c.agregar("twrp_reiniciar", _("Volver al bootloader"), _("Reinicia al bootloader para arrancar TWRP limpio."), riesgo=Riesgo.REINICIO, modo="bootloader")
		c.agregar("esperar_modo", _("Esperar el modo fastboot"), _("Espera al bootloader."), riesgo=Riesgo.REINICIO, modos=["bootloader"], tiempo=180, guia_teclas=perfil.tecla_bootloader)
		c.agregar("leer_bootloader", _("Anotar la ranura activa"), _("Guarda la ranura activa para comprobar después que la ROM se instaló en la otra."))
		c.agregar("arrancar_temporal", _("Arrancar TWRP otra vez"), _("Arranca TWRP de nuevo."), riesgo=Riesgo.REINICIO, artefacto="recovery_elegido")
		c.agregar("twrp_sondear", _("Comprobar TWRP"), _("Comprueba que TWRP responde."), tiempo=180)
		c.agregar("twrp_sideload", _("Instalar {rom}").format(rom=rom.nombre_visible), _("Pone TWRP en modo sideload y envía la ROM."), riesgo=Riesgo.ESCRITURA, artefacto="rom", tiempo=3600)
		if extras:
			c.agregar("twrp_reiniciar", _("Volver al bootloader"), _("Reinicia al bootloader; la ranura activa debe haber cambiado."), riesgo=Riesgo.REINICIO, modo="bootloader")
			c.agregar("esperar_modo", _("Esperar el modo fastboot"), _("Espera al bootloader."), riesgo=Riesgo.REINICIO, modos=["bootloader"], tiempo=180, guia_teclas=perfil.tecla_bootloader)
			c.agregar("verificar_cambio_ranura", _("Comprobar la ranura nueva"), _("Comprueba que la ROM quedó en la otra ranura (prueba de que se instaló)."))
			c.agregar("arrancar_temporal", _("Arrancar TWRP en la ranura nueva"), _("Arranca TWRP para instalar los complementos en el sistema nuevo."), riesgo=Riesgo.REINICIO, artefacto="recovery_elegido")
			c.agregar("twrp_sondear", _("Comprobar TWRP"), _("Comprueba que TWRP responde."), tiempo=180)
			for complemento in paquetes_sideload:
				c.agregar("twrp_sideload", _("Instalar {nombre} {variante}").format(nombre=complemento.nombre, variante=complemento.variante), _("Envía el paquete por sideload."), riesgo=Riesgo.ESCRITURA, artefacto=f"complemento:{complemento.id}", tiempo=1800)
			if hay_paquete_propio:
				c.agregar("twrp_sideload", _("Instalar el paquete «Primer arranque accesible»"), _("Idioma {idioma} por defecto.").format(idioma=seleccion.idioma), riesgo=Riesgo.ESCRITURA, artefacto="paquete_accesible", tiempo=600)
		c.agregar("twrp_reiniciar", _("Arrancar Android"), _("Reinicia al sistema."), riesgo=Riesgo.REINICIO, modo="sistema")
		advertencias.append(_("Ruta automatizada con TWRP: casi sin botones, pero la imagen de TWRP de este teléfono es de 2022 y su compatibilidad con ROMs de Android 15 o posterior no está garantizada. Si algo no se puede comprobar, la aplicación se detiene."))
	elif es_grapheneos:
		c.agregar(
			"grapheneos_instalar",
			_("Instalar GrapheneOS (BORRA TODO)"),
			_("Sigue la secuencia oficial del zip firmado de GrapheneOS para este modelo: firmware, clave de arranque verificado y sistema, todo por fastboot."),
			riesgo=Riesgo.BORRADO,
			artefacto="rom",
			tiempo=3600,
		)
		if seleccion.rebloquear:
			c.agregar(
				"bloquear",
				_("Volver a bloquear el bootloader"),
				_("Envía «fastboot flashing lock» y le guía para confirmarlo con los botones. Protege el teléfono con el arranque verificado de GrapheneOS."),
				riesgo=Riesgo.BORRADO,
				autonomia=Autonomia.B,
				tiempo=600,
			)
		c.agregar("reiniciar_fastboot", _("Arrancar GrapheneOS"), _("Reinicia el teléfono para el primer arranque."), riesgo=Riesgo.REINICIO, modo="sistema")
	else:
		bloqueos.append(_("Ruta de instalación desconocida: {ruta}").format(ruta=ruta))

	# ── Primer arranque ─────────────────────────────────────────────────────
	apks = [c_ for c_ in seleccion.complementos if c_.tipo_instalacion == "apk" and c_.artefacto]
	if es_grapheneos:
		c.agregar("guia_primer_arranque", _("Activar TalkBack en el asistente"), _("Le explica cómo activar TalkBack con las dos teclas de volumen y cómo poner después la voz en español."), autonomia=Autonomia.B, variante="grapheneos")
	elif seleccion.configurar_accesibilidad and seleccion.paquete_accesible and seleccion.autorizar_pc:
		c.agregar("esperar_primer_arranque", _("Esperar el primer arranque"), _("Espera a que Android termine de arrancar (hasta 20 minutos)."), tiempo=1500)
		c.agregar("configurar_accesibilidad", _("Activar TalkBack y la voz"), _("Activa TalkBack, elige la voz en {idioma} e instala las voces elegidas.").format(idioma=seleccion.idioma), riesgo=Riesgo.ESCRITURA, apks=[a.id for a in apks], idioma=seleccion.idioma)
	else:
		c.agregar("guia_primer_arranque", _("Activar TalkBack en el asistente"), _("Le explica cómo activar TalkBack con las dos teclas de volumen durante el asistente."), autonomia=Autonomia.B)
		if apks:
			advertencias.append(_("Las voces en APK solo se pueden instalar automáticamente si el teléfono confía en este PC tras el primer arranque."))
	c.agregar("informe_final", _("Informe final"), _("Resume todo lo hecho y guarda el informe de la sesión."))

	# ── Resumen ─────────────────────────────────────────────────────────────
	resumen.append(_("Teléfono: {nombre} ({serial}).").format(nombre=perfil.nombre_completo, serial=dispositivo.serial))
	resumen.append(_("ROM: {rom}, del {fecha}.").format(rom=rom.nombre_visible, fecha=rom.fecha or _("fecha desconocida")))
	if recovery is not None:
		resumen.append(_("Recovery: {nombre} {version}.").format(nombre=recovery.nombre, version=recovery.version))
	resumen.append(
		_("Ruta: {ruta}.").format(
			ruta={
				"lineage_recovery": _("oficial, con el recovery de la ROM"),
				"eos_recovery": _("oficial de /e/OS"),
				"twrp_temporal": _("automatizada con TWRP temporal"),
				"grapheneos_fastboot": _("GrapheneOS por fastboot, sin recovery"),
			}.get(ruta, ruta)
		)
	)
	if seleccion.complementos:
		resumen.append(_("Complementos: {lista}.").format(lista=", ".join(f"{c_.nombre} {c_.variante}" for c_ in seleccion.complementos)))
	if seleccion.paquete_accesible:
		resumen.append(_("Paquete de primer arranque accesible: idioma {idioma}{adb}.").format(idioma=seleccion.idioma, adb=_(", depuración autorizada para este PC") if seleccion.autorizar_pc else ""))
	resumen.append(_("Se BORRARÁN todos los datos del teléfono: aplicaciones, fotos, mensajes y cuentas."))
	botones = sum(1 for p in c.pasos if p.autonomia == Autonomia.B)
	sin_evidencia = [p for p in c.pasos if p.autonomia == Autonomia.C]
	if sin_evidencia:
		nivel = _("parcialmente asistido")
		advertencias.append(_("Hay {n} pasos cuyo resultado no se puede comprobar por USB: se marcan como confirmados por usted.").format(n=len(sin_evidencia)))
	elif botones:
		nivel = _("guiado")
	else:
		nivel = _("autónomo")
	resumen.append(_("Pasos totales: {total}; con botones del teléfono: {botones}.").format(total=len(c.pasos), botones=botones))
	return Plan(pasos=c.pasos, resumen=resumen, advertencias=advertencias, bloqueos=bloqueos, borra_datos=True, nivel=nivel)
