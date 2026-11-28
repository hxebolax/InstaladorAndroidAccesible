# Decisiones de seguridad

- **Identidad inequívoca.** Cada orden lleva `-s SERIAL`. Tras cada reinicio se correlaciona por serial; si solo coincide el puerto USB se pregunta a la persona. Teléfonos de red y emuladores nunca se flashean. El perfil del OnePlus 6 excluye el 6T (`fajita`, A6010, A6013) y la ROM debe declarar `pre-device` del teléfono.
- **Particiones.** `fastboot.flashear` solo admite boot, recovery, dtbo, vbmeta, vbmeta_system, vendor_boot e init_boot. persist, modemst, EFS y userdata no se pueden escribir.
- **Desbloqueo.** Solo `oem unlock` o `flashing unlock` (con código si el fabricante lo exige), la orden que diga el perfil; nunca una tras otra.
- **Shell del teléfono.** `Adb.shell` admite solo argumentos con caracteres seguros; `shell_interno` solo órdenes escritas en el código.
- **TWRP.** Lista blanca de órdenes; el resultado se juzga con el registro nuevo porque la CLI devuelve 0 siempre. Con los parches de `twrp_accesible/` se usa el código real `__TWRC__`.
- **Resultado desconocido.** Una escritura sin evidencia queda «desconocida» y el ejecutor no la repite: hay que revisar el teléfono.
- **Integridad.** Hash publicado por la fuente; sin hash, solo con aceptación expresa. TLS, hash y firma son cosas distintas: TWRP publica firma OpenPGP (huella `95707D42307C9D41D09BF7091D8597D7891A43DF`).
- **Paquete de accesibilidad.** Solo cambia `ro.product.locale` y, si se elige, añade la clave pública de este PC a `/adb_keys` con `persist.sys.usb.config=mtp,adb`. No toca `ro.adb.secure`. El idioma y la clave se validan para que no puedan inyectar órdenes en el script.
- **Secretos.** El PIN de descifrado se pasa con `ocultar=` y no aparece en registros ni resultados. La clave ADB privada vive en `data/adb` y está fuera de Git y de la compilación.
- **Actualizaciones.** Manifiesto firmado con Ed25519, ZIP con SHA-256, sustitución que conserva `data` y vuelta atrás si la versión nueva no arranca.
