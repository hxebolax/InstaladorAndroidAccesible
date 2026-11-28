"""Construcción de las ventanas y diálogos con el teléfono simulado (sin mostrarlos).

Comprueba que cada pantalla se crea sin errores, que sus controles tienen
nombre accesible o etiqueta previa y que el recorrido del asistente funciona
con un catálogo de prueba (sin red).
"""

from __future__ import annotations

import pytest

wx = pytest.importorskip("wx")

from app.catalogo.catalogo import ResultadoCatalogo  # noqa: E402
from app.catalogo.modelos import Artefacto, Cualificacion, OpcionRecovery, OpcionRom, PaqueteComplemento  # noqa: E402
from app.core.config import Configuracion  # noqa: E402
from app.services.controlador import Controlador  # noqa: E402


@pytest.fixture
def controlador(app_wx, tmp_path):
	control = Controlador(Configuracion(tmp_path / "config.json"))
	control.activar_simulacion(True)
	control.simulador.retardo = 0
	return control


def _resultado() -> ResultadoCatalogo:
	rom = OpcionRom(
		id="lineageos-enchilada-x",
		proyecto="LineageOS",
		codename="enchilada",
		version="22.2",
		android="15",
		fecha="2026-11-25",
		parche="2026-11-01",
		canal="nightly",
		artefactos=[
			Artefacto("lineage.zip", "https://x.invalid/l.zip", "rom", sha256="0" * 64),
			Artefacto("boot.img", "https://x.invalid/b.img", "boot", sha256="1" * 64),
			Artefacto("dtbo.img", "https://x.invalid/d.img", "dtbo", sha256="2" * 64),
		],
		receta="lineage_recovery",
		cualificacion=Cualificacion.REVISADA,
		recovery_propio="boot",
	)
	recovery = OpcionRecovery(f"recovery-{rom.id}", "lineage", "Lineage Recovery", "22.2", "enchilada", rom.artefacto("boot"), "flashear_boot", False, Cualificacion.REVISADA)
	twrp = OpcionRecovery("twrp-enchilada", "twrp", "TWRP", "3.7.0_11-0", "enchilada", Artefacto("twrp.img", "https://x.invalid/t.img", "recovery", sha256="3" * 64), "arranque_temporal", True, Cualificacion.DOCUMENTADA)
	gapps = PaqueteComplemento("mtg-15", "mindthegapps", "MindTheGapps", "15", "15", "arm64", Artefacto("mtg.zip", "https://x.invalid/m.zip", "gapps", sha256="4" * 64), incluye_lector=True, incluye_voz=True, recomendado=True)
	espeak = PaqueteComplemento("fdroid-com.reecedunn.espeak", "voz", "eSpeak NG", "22", "5+", "todas", Artefacto("e.apk", "https://x.invalid/e.apk", "apk", sha256="5" * 64), incluye_voz=True, tipo_instalacion="apk")
	return ResultadoCatalogo("enchilada", roms=[rom], recoveries=[recovery, twrp], complementos=[gapps, espeak], consultado="2026-11-28")


def test_ventana_principal_detecta_el_simulado(controlador, tmp_path):
	from app.ui.ventana_principal import VentanaPrincipal

	ventana = VentanaPrincipal(controlador.config, None, controlador)
	try:
		ventana._temporizador_deteccion.Stop()
		resultado = [(d, controlador.compatibilidad_corta(d)) for d in controlador.detectar()]
		ventana._actualizar_lista(resultado, silencioso=False)
		assert ventana.lista.GetItemCount() == 1
		assert "enchilada" in ventana.lista.GetItemText(0, 0)
		assert controlador.compatibilidad_corta(resultado[0][0]) == "revisado"
		assert "OnePlus 6" in controlador.describir(resultado[0][0])
		menus = [ventana.GetMenuBar().GetMenuLabelText(i) for i in range(ventana.GetMenuBar().GetMenuCount())]
		assert menus[-1] == "Ayuda"
		etiquetas = [i.GetItemLabelText() for i in ventana.GetMenuBar().GetMenu(len(menus) - 1).GetMenuItems()]
		cafe = next(i for i, e in enumerate(etiquetas) if "café" in e)
		acerca = next(i for i, e in enumerate(etiquetas) if e.startswith("Acerca de"))
		assert cafe == acerca - 1, "«Invítame a un café» debe ir justo encima de «Acerca de»"
	finally:
		ventana._saliendo = True
		ventana.Destroy()


def test_asistente_recorre_todas_las_paginas(controlador, monkeypatch):
	from app.ui import asistente as modulo

	monkeypatch.setattr(modulo, "consultar_con_progreso", lambda *a, **k: _resultado())
	dispositivo = controlador.detectar()[0]
	dialogo = modulo.Asistente(None, controlador, dispositivo)
	try:
		for indice in range(len(dialogo.paginas)):
			dialogo._ir(indice)
			pagina = dialogo.paginas[indice]
			if isinstance(pagina, modulo.PaginaCopias):
				pagina.confirmado.SetValue(True)
			if isinstance(pagina, modulo.PaginaPlan):
				pagina.confirmacion.SetValue("BORRAR")
			correcto, motivo = pagina.puede_seguir()
			assert correcto, f"{pagina.titulo}: {motivo}"
		plan = dialogo.paginas[-1].plan
		assert plan.ejecutable, plan.bloqueos
		seleccion = dialogo.seleccion()
		assert [c.id for c in seleccion.complementos] == ["mtg-15", "fdroid-com.reecedunn.espeak"]
		assert seleccion.idioma == "es-ES"
	finally:
		dialogo.Destroy()


def test_asistente_con_grapheneos_salta_recovery_y_paquetes(controlador, monkeypatch):
	from app.ui import asistente as modulo

	estado = controlador.simulador.estado
	estado.codename, estado.modelo, estado.sistema = "tokay", "Pixel 9", "Android de Google"
	rom = OpcionRom(
		id="grapheneos-tokay-2026111800", proyecto="GrapheneOS", codename="tokay", version="2026111800", android="?", fecha="2026-11-18", parche=None, canal="stable",
		artefactos=[Artefacto("tokay-install-2026111800.zip", "https://releases.grapheneos.org/x", "rom", firma_url="https://releases.grapheneos.org/x.sig", firma_tipo="sshsig-grapheneos")],
		receta="grapheneos_fastboot", cualificacion=Cualificacion.DOCUMENTADA, incluye_lector=True,
	)
	monkeypatch.setattr(modulo, "consultar_con_progreso", lambda *a, **k: ResultadoCatalogo("tokay", roms=[rom]))
	dialogo = modulo.Asistente(None, controlador, controlador.detectar()[0])
	try:
		assert dialogo.perfil.codename == "tokay"
		recorrido = []
		indice = 0
		while indice != -1:
			dialogo._ir(indice)
			pagina = dialogo.paginas[indice]
			recorrido.append(type(pagina).__name__)
			if isinstance(pagina, modulo.PaginaCopias):
				pagina.confirmado.SetValue(True)
			if isinstance(pagina, modulo.PaginaGrapheneos):
				pagina.rebloquear.SetValue(False)
			if isinstance(pagina, modulo.PaginaPlan):
				pagina.confirmacion.SetValue("BORRAR")
			correcto, motivo = pagina.puede_seguir()
			assert correcto, f"{pagina.titulo}: {motivo}"
			indice = dialogo._vecina(indice, 1)
		assert recorrido == ["PaginaTelefono", "PaginaRom", "PaginaGrapheneos", "PaginaCopias", "PaginaPlan"]
		assert "Paso 5 de 5" in dialogo.titulo_pagina.GetValue()
		assert dialogo._vecina(dialogo.paginas.index(dialogo.paginas[-1]), -1) == len(dialogo.paginas) - 2
		seleccion = dialogo.seleccion()
		assert seleccion.ruta == "grapheneos_fastboot" and seleccion.recovery is None and seleccion.rebloquear is False
		assert not seleccion.paquete_accesible and seleccion.complementos == []
		plan = dialogo.paginas[-1].plan
		assert plan.ejecutable, plan.bloqueos
		assert not any(p.operacion == "bloquear" for p in plan.pasos)
	finally:
		dialogo.Destroy()


def test_asistente_sin_twrp_desactiva_la_ruta_automatizada(controlador, monkeypatch):
	from app.ui import asistente as modulo

	resultado = _resultado()
	resultado.recoveries = [r for r in resultado.recoveries if r.tipo != "twrp"]
	monkeypatch.setattr(modulo, "consultar_con_progreso", lambda *a, **k: resultado)
	dialogo = modulo.Asistente(None, controlador, controlador.detectar()[0])
	try:
		dialogo._ir(1)
		dialogo.paginas[1].puede_seguir()
		dialogo._ir(2)
		assert not dialogo.paginas[2].ruta.IsItemEnabled(1)
		assert dialogo.paginas[2].ruta.GetSelection() == 0
	finally:
		dialogo.Destroy()


def test_preparar_recursos_y_dialogo_de_instalacion(controlador, monkeypatch):
	from app.ui import asistente as modulo
	from app.ui.dialogo_instalacion import DialogoInstalacion

	monkeypatch.setattr(modulo, "consultar_con_progreso", lambda *a, **k: _resultado())
	dispositivo = controlador.detectar()[0]
	asistente = modulo.Asistente(None, controlador, dispositivo)
	asistente._ir(1)
	asistente.paginas[1].puede_seguir()
	asistente._ir(2)
	asistente.paginas[2].puede_seguir()
	asistente._ir(3)
	asistente.paginas[3].puede_seguir()
	asistente._ir(4)
	asistente.paginas[4].puede_seguir()
	seleccion = asistente.seleccion()
	perfil = asistente.perfil
	plan = controlador.plan(perfil, dispositivo, seleccion)
	asistente.Destroy()
	avisos = []
	recursos = controlador.preparar_recursos(perfil, seleccion, lambda t, p: avisos.append(t))
	assert "paquete_accesible" in recursos.rutas and all(recursos.verificados.values())
	monkeypatch.setattr(DialogoInstalacion, "_empezar", lambda self: None)
	dialogo = DialogoInstalacion(None, controlador, plan, perfil, dispositivo, seleccion, recursos)
	try:
		assert dialogo.pasos.GetItemCount() == len(plan.pasos)
		dialogo._mostrar_guia_ui(dialogo.ejecutor.guia_talkback(), True)
		assert "TalkBack" in dialogo.guia.GetValue()
		dialogo._responder("hecho")
		assert dialogo.respuesta_guia() == "hecho"
	finally:
		dialogo.Destroy()


@pytest.mark.parametrize("modo", ["recovery_twrp", "recovery_lineage", "sideload", "bootloader", "android"])
def test_panel_recovery_ofrece_acciones(controlador, modo):
	from app.ui.panel_recovery import PanelRecovery

	estado = controlador.simulador.estado
	estado.desbloqueado = True
	if modo == "recovery_twrp":
		estado.modo, estado.recovery_temporal = "recovery", "twrp"
	elif modo == "recovery_lineage":
		estado.modo, estado.recovery, estado.adb_recovery = "recovery", "lineage", True
	elif modo == "sideload":
		estado.modo = "sideload"
	elif modo == "bootloader":
		estado.modo = "bootloader"
	dispositivo = controlador.detectar()[0]
	panel = PanelRecovery.__new__(PanelRecovery)
	wx.Dialog.__init__(panel, None)
	try:
		PanelRecovery.__init__  # noqa: B018 - se construye a mano para no abrir diálogos modales
		panel.controlador, panel.dispositivo, panel.acciones = controlador, dispositivo, []
		panel.estado = wx.TextCtrl(panel, style=wx.TE_MULTILINE)
		panel.lista = wx.ListBox(panel)
		panel.descripcion = wx.TextCtrl(panel, style=wx.TE_MULTILINE)
		panel._construir()
		assert panel.acciones, modo
		if modo == "recovery_twrp":
			nombres = [a.nombre for a in panel.acciones]
			assert any("Formatear" in n for n in nombres)
			resultado = next(a for a in panel.acciones if a.nombre.startswith("Formatear")).funcion(lambda t, p: None, None)
			assert "correcto" in resultado
	finally:
		panel.Destroy()


def test_dialogos_menores_se_construyen(controlador):
	from app.ui.dialogo_opciones import DialogoOpciones
	from app.ui.dialogos_catalogo import DialogoCatalogo, DialogoExplorar
	from app.ui.dialogos_telefono import DialogoCopias

	dispositivo = controlador.detectar()[0]
	for dialogo in (
		DialogoOpciones(None, controlador.config),
		DialogoCatalogo(None, controlador, "enchilada", _resultado()),
		DialogoExplorar(None, controlador),
		DialogoCopias(None, controlador, dispositivo),
	):
		try:
			assert dialogo.GetTitle()
		finally:
			dialogo.Destroy()


def test_acerca_de_lleva_autor_y_licencia():
	from app.ui.acerca_de import texto_acerca_de

	texto = texto_acerca_de()
	assert "Héctor J. Benítez Corredera" in texto
	assert "GPL" in texto


@pytest.mark.parametrize("idioma", ["es", "en"])
def test_teclado_sin_colisiones(controlador, monkeypatch, idioma):
	"""Letras de acceso y atajos únicos en la ventana principal y en cada página del asistente."""
	from app.core import i18n
	from app.ui import asistente as modulo
	from app.ui.accesibilidad.revision_teclado import informe, revisar_teclado
	from app.ui.ventana_principal import VentanaPrincipal

	if idioma == "en":
		monkeypatch.setenv("APP_DATA_DIR", str(controlador.config.ruta.parent.parent / "data_en"))
		monkeypatch.setattr(i18n, "carpeta_locales", lambda: __import__("app.core.paths", fromlist=["x"]).ruta_recursos() / "locales")
	i18n.inicializar(idioma)
	try:
		ventana = VentanaPrincipal(controlador.config, None, controlador)
		ventana._temporizador_deteccion.Stop()
		# Ctrl+H es precisamente la ayuda contextual: el revisor solo lo reconoce por su texto en español.
		problemas = [p for p in revisar_teclado(ventana) if not p.aviso and not (p.codigo == "atajo-reservado" and "Ctrl+H" in p.mensaje)]
		ventana._saliendo = True
		ventana.Destroy()
		assert not problemas, informe(problemas)
		monkeypatch.setattr(modulo, "consultar_con_progreso", lambda *a, **k: _resultado())
		dialogo = modulo.Asistente(None, controlador, controlador.detectar()[0])
		try:
			for indice in range(len(dialogo.paginas)):
				dialogo._ir(indice)
				dialogo.paginas[indice].puede_seguir()
			problemas = [p for p in revisar_teclado(dialogo) if not p.aviso]
			assert not problemas, informe(problemas)
			if idioma == "en":
				assert dialogo.siguiente.GetLabel() in ("&Download, check and install", "&Next >") or "&" in dialogo.siguiente.GetLabel()
				assert dialogo.anterior.GetLabel() != "< &Anterior"
		finally:
			dialogo.Destroy()
	finally:
		i18n.inicializar("es")


@pytest.mark.parametrize("idioma", ["es", "en"])
def test_teclado_de_los_dialogos(controlador, monkeypatch, idioma):
	from app.core import i18n, paths
	from app.ui.accesibilidad.revision_teclado import informe, revisar_teclado
	from app.ui.dialogo_instalacion import DialogoInstalacion
	from app.ui.dialogo_opciones import DialogoOpciones
	from app.ui.dialogos_catalogo import DialogoCatalogo, DialogoExplorar
	from app.ui.dialogos_telefono import DialogoCopias
	from app.motor.planificador import Seleccion
	from app.motor.ejecutor import Recursos

	monkeypatch.setattr(i18n, "carpeta_locales", lambda: paths.ruta_recursos() / "locales")
	i18n.inicializar(idioma)
	try:
		dispositivo = controlador.detectar()[0]
		resultado = _resultado()
		perfil = controlador.perfil_de(dispositivo)
		seleccion = Seleccion(rom=resultado.roms[0], recovery=resultado.recoveries[0], complementos=[resultado.complementos[0]])
		plan = controlador.plan(perfil, dispositivo, seleccion)
		monkeypatch.setattr(DialogoInstalacion, "_empezar", lambda self: None)
		dialogos = [
			DialogoOpciones(None, controlador.config),
			DialogoCatalogo(None, controlador, "enchilada", resultado),
			DialogoExplorar(None, controlador),
			DialogoCopias(None, controlador, dispositivo),
			DialogoInstalacion(None, controlador, plan, perfil, dispositivo, seleccion, Recursos({}, {})),
		]
		try:
			for dialogo in dialogos:
				problemas = [p for p in revisar_teclado(dialogo, teclas_propias=["Ctrl+R"]) if not p.aviso]
				assert not problemas, f"{dialogo.GetTitle()}:\n" + informe(problemas)
		finally:
			for dialogo in dialogos:
				dialogo.Destroy()
	finally:
		i18n.inicializar("es")


def test_ventana_de_tarea_avisa_y_pasa_a_cerrar_y_continuar(app_wx):
	from app.ui.dialogo_tarea import DialogoTarea

	dialogo = DialogoTarea(None, "Preparando", lambda avisar, c: 1, aviso_final="Todo listo. Pulse Cerrar y continuar.", etiqueta_cierre="&Cerrar y continuar con la instalación")
	try:
		assert dialogo.boton.GetId() != wx.ID_CANCEL
		dialogo._terminar(1, None)
		assert dialogo.boton.GetLabel() == "&Cerrar y continuar con la instalación"
		assert "Todo listo" in dialogo.historial.GetValue()
		assert dialogo.IsShown() is False  # no se cierra solo ni se muestra en las pruebas
		otro = DialogoTarea(None, "Preparando", lambda avisar, c: 1)
		otro._terminar(None, ValueError("sin red"))
		assert otro.boton.GetLabel() == "&Cerrar"
		assert "sin red" in otro.historial.GetValue()
		otro.Destroy()
	finally:
		dialogo.Destroy()


@pytest.mark.parametrize("idioma", ["es", "en"])
def test_gestor_del_telefono_se_construye_y_navega(controlador, monkeypatch, idioma):
	from app.core import i18n
	from app.ui import gestor_telefono as modulo
	from app.ui.accesibilidad.revision_teclado import informe, revisar_teclado

	if idioma == "en":
		monkeypatch.setattr(i18n, "carpeta_locales", lambda: __import__("app.core.paths", fromlist=["x"]).ruta_recursos() / "locales")
	i18n.inicializar(idioma)
	monkeypatch.setattr(modulo, "FILTROS", modulo.FILTROS)

	controlador.simulador.estado.modo = "android"
	controlador.simulador.estado.sistema = "LineageOS"
	# Las tareas se ejecutan en el mismo hilo para la prueba.
	monkeypatch.setattr(modulo, "_tarea", lambda padre, titulo, funcion, cerrar=True: funcion(lambda *a: None))
	monkeypatch.setattr(modulo, "confirmar", lambda *a, **k: wx.ID_YES)
	dispositivo = controlador.detectar()[0]
	dialogo = modulo.DialogoGestor(None, controlador, dispositivo)
	try:
		dialogo._cargar_pagina(0)
		assert dialogo.apps.lista.numero_filas() > 3
		dialogo.apps.filtro.SetSelection(1)
		dialogo.apps.rellenar()
		assert all(not a.sistema for a in dialogo.apps.visibles)
		dialogo.apps.lista.enfocar_fila(0, anunciar=False)
		dialogo.apps._al_desactivar(None)
		dialogo._cargar_pagina(1)
		assert dialogo.archivos.carpeta == "/sdcard" and dialogo.archivos.lista.numero_filas() >= 3
		dialogo.archivos.lista.enfocar_fila(0, anunciar=False)
		dialogo.archivos.abrir_actual()
		assert dialogo.archivos.carpeta == "/sdcard/DCIM"
		dialogo.archivos.subir_nivel()
		assert dialogo.archivos.carpeta == "/sdcard"
		problemas = [p for p in revisar_teclado(dialogo) if not p.aviso]
		assert not problemas, informe(problemas)
	finally:
		dialogo.Destroy()
		i18n.inicializar("es")
