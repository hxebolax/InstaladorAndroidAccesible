# Novedades de Instalador Android Accesible

Cada versión tiene su apartado, de la más reciente a la más antigua.

## Versión 1.0.5 - 2026-11-28

- Corregido (ruta con TWRP): tras instalar la ROM, TWRP 3.7.0 se cierra a medias y, al volver, repite la orden «sideload» que tenía en su cola; esa orden bloqueaba el reinicio al bootloader y la instalación se paraba en «Volver al bootloader». Ahora la aplicación vacía esa cola tras cada instalación y antes de reiniciar, reinicia por adb y, si no llega, prueba otras dos formas. Comprobado en un OnePlus 6 real.
- Nuevo: una instalación que se detuvo o falló se puede **reanudar desde el paso en que se quedó** (Instalación, Reanudar o revisar una instalación), con los mismos archivos ya comprobados y sin volver a formatear. Un paso que escribe en el teléfono y quedó con resultado desconocido nunca se repite solo: usted decide si darlo por hecho o repetirlo.

## Versión 1.0.4 - 2026-11-28

- Primera actualización automática completa: desde la 1.0.3, Ayuda, Buscar actualizaciones la descarga, comprueba su firma, cierra adb, la instala conservando su carpeta `data` y vuelve a abrir el programa.
- Sin otros cambios de funcionamiento respecto a la 1.0.3.

## Versión 1.0.3 - 2026-11-28

- adb se cierra SIEMPRE al cerrar la aplicación, y también antes de actualizarla. Antes, el servidor de adb seguía en marcha, bloqueaba sus propios archivos y la actualización no podía sustituirlos: volvía atrás diciendo que la versión nueva «no arrancó». Solo se cierran las herramientas de esta instalación (adb, fastboot y samloader); el adb de otros programas no se toca.
- Si la actualización no puede copiar algún archivo, el aviso lo dice así, esa versión no se descarta, y el registro de la actualización dice qué archivo falló.
- Si tiene la 1.0.0, la 1.0.1 o la 1.0.2, descargue esta versión a mano una vez y descomprímala encima de su carpeta (conserva sus datos). Desde la 1.0.3, las actualizaciones son automáticas.

## Versión 1.0.2 - 2026-11-28

- Corregido: la versión compilada decía «Falta el componente que verifica las firmas; no se puede actualizar de forma segura» y no podía actualizarse. La parte nativa del verificador de firmas (cryptography) no cargaba porque se incluía una DLL equivocada de Python 3.15 (`python3t.dll`). Ahora se incluye la correcta y, antes de publicar, la compilación comprueba de verdad una firma: si falla, no se publica.
- Si tiene la 1.0.0 o la 1.0.1, descargue esta versión a mano una sola vez (esas versiones no pueden comprobar la firma). Desde la 1.0.2, las actualizaciones vuelven a ser automáticas.

## Versión 1.0.1 - 2026-11-28

Primera versión publicada en GitHub. Sirve también para comprobar que el actualizador funciona: si tenía la 1.0.0, Ayuda, Buscar actualizaciones la encuentra, comprueba su firma, la instala conservando su carpeta `data` y vuelve a abrir el programa.

- Los modelos que la wiki de LineageOS divide en variantes (por ejemplo, POCO F3, Redmi K40 y Mi 11X) ya se reconocen: 571 modelos compatibles en lugar de 487. Si una variante se desbloquea de otra forma, su perfil lo avisa.
- Estadísticas de compatibilidad en el README.
- Opciones, Lectura de las listas: elija si al moverse por las columnas se dice el número de fila, el nombre de la columna y el contenido de la celda, como en las preferencias de accesibilidad de SocialRSS.
- Al recompilar ya no se pierden la clave ADB, la configuración, las sesiones ni las descargas de la versión compilada.
- El aviso de preparación de los binarios vuelve a decir «data\bin».

## Versión 1.0.0 - 2026-11-28

### Novedades de la segunda prueba

- Instalación completa y autónoma comprobada en un OnePlus 6 real con la ruta TWRP: LineageOS 22.2, MindTheGapps, eSpeak NG, idioma español, TalkBack y voz activos.
- Un perfil para cada uno de los 571 teléfonos compatibles, con todos sus sistemas y rutas, y la lista en Ayuda, Teléfonos compatibles.
- GrapheneOS en los Google Pixel del 6 al 10: instalación por fastboot desde el zip oficial firmado, con la firma comprobada y la opción de volver a bloquear.
- Samsung (experimental, sin probar): modo Download y samloader-rs, avisando por voz del momento de cambiar de botón.
- Motorola: lectura de los datos de desbloqueo para la web del fabricante.
- Gestor del teléfono (Ctrl+G): instalar, desinstalar, quitar y restaurar apps del sistema, desactivar, extraer el APK y explorar, subir y bajar archivos.

### Correcciones (tras la primera prueba con un OnePlus 6 real)

- Si el servidor de adb lo arrancó otro programa sin la clave de la aplicación, el teléfono quedaba «sin autorizar» tras el primer arranque. Ahora se reinicia el servidor con la clave.
- TWRP volvía al modo sideload tras reiniciarse solo; ahora se reinicia por adb y se comprueba el modo al que llega.
- El paquete accesible ya escribe la clave del PC en la ruta real de adb_keys dentro del sistema.
- Ya no se ofrece el TWRP de otro teléfono con el mismo nombre en clave.

- La versión compilada no detectaba ningún teléfono: el servidor de adb no arrancaba por la ruta de su registro. Ahora arranca y, si algún día no puede, la aplicación lo dice.
- La ruta automatizada con TWRP daba por fallida una instalación correcta: TWRP escribe errores del servidor MTP que no afectan a nada. Ahora se juzga por el resultado real de la instalación.
- La ventana «Preparando los archivos» se cierra sola cuando todo está descargado y comprobado, lo anuncia y empieza la instalación.
- El diagnóstico ya no cuenta como teléfonos los periféricos de marcas que también hacen móviles.
- Nueva opción `--diagnostico <archivo>` para obtener el diagnóstico sin abrir ventanas.

### Novedades

- Primera versión.
- Detección de teléfonos por adb, fastboot y Windows, con su modo, batería, desbloqueo y compatibilidad, sin mover el foco al actualizarse.
- Catálogo con las fuentes oficiales: LineageOS, LineageOS for microG, /e/OS, crDroid, DerpFest 17, TWRP, OrangeFox, MindTheGapps, NikGApps, LiteGApps y voces de F-Droid, con la descripción completa de cada opción.
- Perfil revisado a mano para el OnePlus 6 y recetas generadas para más de 700 teléfonos de la wiki de LineageOS.
- Asistente de instalación en siete pasos con plan detallado y confirmación escrita.
- Descarga y comprobación de todos los archivos antes de tocar el teléfono.
- Dos rutas: oficial con el recovery de la ROM (botones guiados y comprobados por USB) y automatizada con TWRP temporal.
- Paquete «Primer arranque accesible»: Android en español desde el primer arranque y TalkBack y voz activados por el PC.
- Panel del recovery para manejarlo desde el PC.
- Copias de fotos y documentos al PC.
- Modo simulación para practicar sin teléfono.
- Interfaz en español e inglés, manual completo, actualizaciones firmadas desde GitHub.
