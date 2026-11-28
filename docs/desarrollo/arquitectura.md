# Arquitectura

## Flujo de una instalación

1. **Detección** (`app/dispositivos/inventario.py`): `adb devices -l`, `fastboot devices -l` y, si no hay ninguno, `Get-PnpDevice` de Windows. Cada teléfono es un `Dispositivo` con su `Modo`, propiedades y variables de fastboot. Lo que no se puede leer queda como `None` (desconocido).
2. **Perfil** (`app/catalogo/catalogo.py`): ficha de la wiki de LineageOS más, si existe, el perfil revisado (`data/catalogo/perfiles/<codename>.json`). `PerfilDispositivo.coincide_con()` comprueba nombre en clave, alias, modelos y exclusiones; `soportado` dice si el método de instalación es de fastboot estándar.
3. **Catálogo** (`catalogo.consultar`): proveedores de `app/catalogo/proveedores/` en serie; un proveedor que falla queda en `errores` y no impide los demás. El resultado se guarda en `data/cache/catalogo_<codename>.json` con su fecha.
4. **Selección** (`app/ui/asistente.py`) → `Seleccion` (ROM, recovery, complementos, ruta, opciones de accesibilidad).
5. **Plan** (`app/motor/planificador.py`): lista de `Paso` tipados (operación, riesgo, autonomía A/B/C, parámetros, tiempo). Si falta algo crítico, `bloqueos` y no se ejecuta.
6. **Recursos** (`Controlador.preparar_recursos`): descarga, verificación con el hash publicado, extracción de imágenes de ZIP, comprobación de `pre-device` y generación del paquete de accesibilidad. Todo antes de tocar el teléfono.
7. **Ejecución** (`app/motor/ejecutor.py`): un hilo; cada paso llama a `_op_<operacion>`; la sesión se guarda tras cada paso en `data/sessions/<id>.json`. La interfaz implementa `InterfazMotor` (`app/ui/dialogo_instalacion.py`).

## Familias de receta

- `lineage_recovery`: particiones previas (dtbo), recovery de la ROM en boot o recovery, entrada al recovery (orden de fastboot o guía del menú), ADB en el recovery (guía), formato (guía + registro), sideload (orden `adb reboot sideload` o guía), ROM, complementos con aceptación de firma, paquete accesible, registro y reinicio.
- `twrp_temporal`: `fastboot boot` de TWRP, sondeo del servicio de órdenes, `twrp format data`, reinicio al bootloader, ROM por `twrp sideload`, comprobación del cambio de ranura, TWRP de nuevo en la ranura nueva, complementos y reinicio.
- `eos_recovery`: como la oficial, con el recovery que publica /e/OS.

## Esperas y guías

`Ejecutor.esperar(condicion, tiempo, guia, mostrar_guia_tras, permitir_confirmar)` sondea cada 2 segundos una condición observable por USB. Con una guía física la muestra, atiende «Repetir», «Cancelar» y «Ya lo he hecho». Si la condición no se puede observar y `permitir_confirmar` es cierto, la confirmación de la persona se acepta como evidencia débil (paso de autonomía C).

## Teléfono simulado

`app/motor/simulador.py` imita adb, fastboot, Lineage Recovery y TWRP con sus formatos reales y responde a las guías según su campo `accion`. Lo usan las pruebas (`tests/test_motor_simulado.py`, `tests/test_interfaz.py`) y el «Modo simulación» de la aplicación.

## Rutas

`app/core/paths.py`: los datos generados (`config`, `logs`, `cache`, `downloads`, `sessions`, `backups`, `adb`, `tools`, `temp`) siguen `APP_DATA_DIR`; los recursos distribuidos (`catalogo`, `docs`, `locales`, `bin`, `icons`, `sounds`) se leen siempre de la carpeta `data` del programa.
