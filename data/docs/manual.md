# Manual de Instalador Android Accesible

## Qué es

Instalador Android Accesible es un programa para Windows que permite a una persona ciega instalar desde cero una ROM (un sistema Android alternativo, como LineageOS) en su teléfono, sin ayuda de nadie que vea la pantalla.

El programa:

- Identifica el teléfono conectado por USB y comprueba si es compatible.
- Busca en las fuentes oficiales las ROMs, los recoveries y los paquetes de Google (GApps) disponibles para ese modelo, con su fecha, su parche de seguridad y su suma de comprobación.
- Descarga y comprueba la integridad de cada archivo ANTES de tocar el teléfono.
- Le dice en cada momento qué botón del teléfono pulsar y cuántas veces, y comprueba por el cable USB que el teléfono ha llegado al estado esperado.
- Maneja el recovery desde el PC con órdenes cuando el recovery lo permite.
- Deja Android en español y con TalkBack hablando desde el primer arranque.

Está pensado sobre todo para el OnePlus 6, que tiene un perfil revisado a mano y ya se ha probado en un teléfono real. Además trae un perfil para cada uno de los 571 modelos que puede instalar: LineageOS en cientos de teléfonos de muchas marcas, y también GrapheneOS en los Google Pixel del 6 al 10. Ayuda, Teléfonos compatibles muestra la lista completa.

### Aviso importante

Instalar una ROM borra el teléfono por completo y, si algo sale mal, puede dejarlo sin arrancar. El programa comprueba cada paso, se detiene ante cualquier duda y nunca repite por su cuenta una operación cuyo resultado no conoce, pero se usa bajo su responsabilidad y sin garantía. Lea este manual entero antes de la primera instalación.

## Requisitos

- Windows 10 u 11 de 64 bits.
- Un lector de pantalla: NVDA, JAWS o Narrador. El programa también habla por su cuenta los avisos importantes (se puede desactivar).
- Conexión a Internet para consultar las fuentes y descargar los archivos (más de 2 GB en total con una ROM y sus GApps).
- Un cable USB de datos en buen estado. Muchos cables solo cargan: si el teléfono no aparece, pruebe otro cable y otro puerto, mejor uno USB 2.0 de la parte trasera del PC.
- El teléfono con al menos un 60 % de batería.
- Espacio libre en el disco: unos 5 GB.

No necesita instalar nada en Windows. El programa es portable: todo lo que guarda va en su carpeta `data`.

## Primeros pasos

1. Descomprima el ZIP del programa en una carpeta donde pueda escribir, por ejemplo en Documentos. No lo ponga en Archivos de programa.
2. Abra `InstaladorAndroidAccesible.exe`.
3. Si el programa no encuentra adb y fastboot (las herramientas oficiales de Google que hablan con el teléfono), le ofrecerá descargarlas. Acepte: son unos 8 MB y se comprueba su suma oficial.
4. El foco empieza en la lista de teléfonos conectados.

## La ventana principal

La ventana tiene, de arriba abajo:

- **Lista de teléfonos conectados.** Cada fila tiene cinco columnas: teléfono, modo, serial, compatibilidad y batería. Con las flechas arriba y abajo elige un teléfono; con izquierda y derecha lee cada columna. Intro abre el asistente de instalación. La tecla Aplicaciones abre un menú con las acciones del teléfono.
- **Ficha del teléfono.** Un campo de solo lectura con todo lo que se sabe del teléfono elegido: modelo, versión de Android, si el bootloader está desbloqueado, ranura activa, batería, y si el programa puede instalarle una ROM. Recórralo con las flechas.
- **Botones:** Detectar (F5), Instalar una ROM, Panel del recovery y Diagnóstico.
- **Barra de estado** con el último mensaje.

El programa vuelve a buscar teléfonos cada pocos segundos sin mover el foco ni cambiar la selección. Cuando un teléfono se conecta, se desconecta o cambia de modo, lo anuncia.

### Qué significa la columna Modo

- **Android en marcha, depuración autorizada:** el programa puede leerlo todo y reiniciarlo.
- **Falta autorizar la depuración USB en el teléfono:** acepte en el teléfono el aviso «¿Permitir depuración USB?» marcando «Permitir siempre desde este ordenador».
- **Bootloader (modo fastboot):** el modo en el que se desbloquea y se escriben las particiones.
- **Modo recovery:** el recovery está en marcha y deja dar órdenes por ADB.
- **Recovery esperando un paquete (sideload):** el recovery espera que el PC le envíe un ZIP.
- **Windows ve el teléfono pero no tiene un controlador funcional:** vea el apartado de controladores.
- **Modo de descarga de emergencia de Qualcomm (EDL 9008):** el teléfono está en un modo de rescate de bajo nivel que este programa no maneja.

### Qué significa la columna Compatibilidad

- **revisado:** hay un perfil escrito y revisado a mano para ese modelo (OnePlus 6).
- **documentado:** el modelo está en la wiki oficial de LineageOS y su método de instalación usa fastboot estándar; la receta se genera a partir de esa ficha.
- **no compatible:** el modelo necesita una herramienta que este programa no maneja (por ejemplo, los Samsung con Odin).
- **no coincide:** el teléfono no es el modelo que dice el perfil (por ejemplo, un OnePlus 6T que se hace pasar por un 6).
- **sin perfil** o **sin identificar:** no se ha podido leer el modelo; arranque Android con la depuración autorizada.

## Preparar el teléfono

Esto se hace una sola vez, en el Android que trae el teléfono, con TalkBack:

1. Abra Ajustes, Información del teléfono, y toque siete veces «Número de compilación». Android dirá que ya es desarrollador.
2. Vuelva a Ajustes, Sistema, Opciones para desarrolladores.
3. Active «Depuración USB».
4. Active «Desbloqueo OEM» (en el OnePlus 6 se llama así). Puede pedirle el PIN.
5. Conecte el teléfono al PC. En el teléfono aparece «¿Permitir depuración USB?»: marque «Permitir siempre desde este ordenador» y pulse Permitir.
6. En el programa, pulse F5. La columna Modo debe decir «Android en marcha, depuración autorizada».

### OnePlus 6: firmware

LineageOS para el OnePlus 6 necesita que antes esté instalado el firmware de OxygenOS 11 (Android 11). Si su teléfono tiene OxygenOS 11 sin cambios, ya está. Si tiene otra ROM, lo seguro es volver antes a OxygenOS 11. El programa lo comprueba y, si no puede confirmarlo, le pregunta.

## El asistente de instalación

Ábralo con Ctrl+I o con el botón «Instalar una ROM». Tiene siete pasos (cinco con GrapheneOS, que no usa recovery ni paquetes). En cada uno, el programa anuncia «Paso N de M» y su título. Use Tab para moverse, «Siguiente» (Alt+S) para avanzar y «Anterior» (Alt+A) para volver. Si algo impide seguir, el programa le dice por qué.

### Paso 1: su teléfono

La ficha completa del teléfono y su compatibilidad. Si el fabricante exige un código de desbloqueo (Motorola, Sony, Lenovo, Fairphone), aparece un campo para escribirlo.

En los Motorola aparece además el botón «Leer los datos para la web del fabricante» (Alt+W). Con el teléfono en modo fastboot (o en Android con la depuración autorizada: el programa lo reinicia), lee los datos de desbloqueo, los une en una sola línea como pide la web de Motorola y los copia al portapapeles. Péguelos en la web, y cuando le llegue el código por correo, escríbalo en el campo. En los Sony, el código se pide en la web de Sony con el IMEI; el programa lo envía como «oem unlock 0x» seguido del código.

### Paso 2: elegir la ROM

El programa consulta las fuentes oficiales (puede tardar un minuto) y muestra una lista con proyecto, versión, versión de Android, fecha y estado. Debajo, la descripción completa de la ROM seleccionada: parche de seguridad, archivos, sumas, si trae servicios de Google o lector de pantalla, problemas conocidos y fuente.

Para el OnePlus 6 encontrará normalmente:

- **LineageOS oficial** (Android 15, actualizaciones semanales). La recomendada.
- **LineageOS for microG** (Android 15, con microG en lugar de los servicios de Google).
- **/e/OS** (Android 14 y 15, con su propio recovery).
- **crDroid** (Android 15, de la comunidad).
- **DerpFest 17** (Android 17, la única con Android 17 localizada). Sale como «descubierta»: no tiene guía oficial revisada y su recovery no está comprobado.

En los Google Pixel compatibles aparece también **GrapheneOS**, un sistema centrado en la privacidad y la seguridad. Lea su apartado más abajo antes de elegirlo.

Si una fuente no responde, el programa lo dice en el diálogo de consulta: «no se pudo comprobar», nunca «no hay».

### Paso 3: ruta de instalación y recovery

Dos rutas:

- **Oficial, con el recovery de la propia ROM (recomendada).** Es la que indica la guía oficial de LineageOS. Necesita unas 25 pulsaciones de botón en todo el proceso; el programa le dice cada una y comprueba por USB el resultado de casi todas.
- **Automatizada, con TWRP arrancado desde el PC.** TWRP se arranca de forma temporal (no se escribe en el teléfono) y se maneja por órdenes: formatea, instala y reinicia sin tocar la pantalla. Solo hay que confirmar el desbloqueo. Pero la versión de TWRP del OnePlus 6 es de 2022 y su compatibilidad con ROMs de Android 15 o posterior no está garantizada; si algo no se puede comprobar, el programa se detiene.

Debajo, la lista de recoveries de esa ruta con su descripción. Si para su teléfono no hay TWRP ni OrangeFox oficial, la ruta automatizada aparece desactivada. El programa tampoco ofrece el TWRP de otro teléfono que tenga el mismo nombre en clave (hay varios casos entre marcas distintas).

### Paso 4: servicios de Google, lector de pantalla y voces

Una lista de casillas con los paquetes compatibles con la ROM elegida. Marque o desmarque con la barra espaciadora. Debajo se describe lo que contiene el paquete seleccionado. Más abajo, un resumen dice si con lo marcado habrá lector de pantalla y voz en el primer arranque.

- **MindTheGapps** (recomendado por LineageOS): servicios de Google Play, Play Store, asistente de configuración de Google, **TalkBack**, **voz de Google** y el atajo de las teclas de volumen ya preparado. Es la opción que deja el primer arranque hablando.
- **NikGApps** (core, basic, omni, stock, full, go): paquetes más o menos completos. Ninguno trae TalkBack; stock y full traen la voz de Google. Hay complementos sueltos «GoogleTalkback» y «GoogleTTS».
- **LiteGApps:** versión reducida; no se ha comprobado que traiga TalkBack.
- **eSpeak NG** y **RHVoice:** voces libres de F-Droid. eSpeak NG funciona sin Internet y en español; suena robótica, pero es una buena reserva. Se instalan al terminar el primer arranque.

No marque dos paquetes de GApps a la vez ni mezcle GApps con microG: el programa no le dejará seguir.

### Paso 5: primer arranque accesible

- **Instalar el paquete «Primer arranque accesible».** El programa genera un pequeño paquete que se instala después de la ROM y que pone el idioma elegido como idioma del teléfono desde el primer arranque.
- **Idioma del teléfono.** Español de España por defecto.
- **Autorizar la depuración USB solo para este PC.** Así el programa puede activar TalkBack y la voz en cuanto arranque Android, sin que usted toque la pantalla. Solo este PC queda autorizado; al terminar se le ofrece desactivar la depuración.
- **Activar TalkBack y la voz automáticamente.**
- **Activar ADB dentro del recovery** (solo ruta oficial). Son nueve pulsaciones al principio que permiten al programa comprobar que el formato terminó bien y entrar solo en el modo de instalación.

### Paso 6: copias de seguridad

Recuerda lo que se pierde y le ofrece copiar al PC sus fotos, documentos y descargas. Esa copia no incluye los datos privados de las aplicaciones, los SMS ni los chats de WhatsApp: expórtelos antes desde cada aplicación. Quite también las cuentas de Google del teléfono. Hay que marcar la casilla de confirmación para seguir.

### Paso 7: plan y confirmación

El plan completo en un campo de solo lectura: resumen, bloqueos (si los hay, no se puede seguir), advertencias y la lista de pasos con su riesgo y si son automáticos o con botones. Léalo entero.

Si ha elegido algo sin guía oficial o sin suma publicada, aparece una casilla para aceptarlo bajo su responsabilidad.

Para confirmar, escriba BORRAR en mayúsculas y pulse «Descargar, comprobar e instalar».

El programa descarga entonces todos los archivos, comprueba sus sumas, comprueba que la ROM declara ser para su teléfono y genera el paquete de accesibilidad. Si algo falla aquí, no se ha tocado el teléfono.

## Durante la instalación

Se abre la ventana de instalación. Tiene:

- **Progreso del paso** con su porcentaje.
- **Instrucciones para usted:** lo que tiene que hacer en el teléfono, paso a paso. Cuando no tiene que hacer nada, lo dice.
- **Ya lo he hecho** (Alt+Y): avisa de que terminó una instrucción. Casi siempre no hace falta: el programa detecta solo el cambio por USB.
- **Repetir instrucciones** (Ctrl+R).
- **Cancelar esta espera** (Alt+N): para la espera actual sin hacer nada en el teléfono.
- **Pasos del plan:** lista con número, paso, estado y evidencia.
- **Historial** de todo lo ocurrido.
- **Detener después de este paso** (Alt+D): termina la operación actual y se para. Nunca se corta una escritura a medias.
- **Ver el informe** y **Cerrar** (solo al terminar).

El programa anuncia cada paso, los porcentajes cada 10 % y cada instrucción.

### Cómo pulsar los botones

El OnePlus 6 tiene en el lado derecho el botón de encendido (y encima el selector de alertas de tres posiciones) y en el lado izquierdo los dos botones de volumen: Volumen arriba es el de arriba.

- Pulse cada botón una vez y suéltelo; espere medio segundo entre pulsaciones.
- En los menús del bootloader y del recovery, Volumen abajo baja una opción, Volumen arriba sube y Encendido elige.
- Cada menú del recovery empieza en su primera opción.

Las secuencias de pulsaciones de los menús se han deducido del código fuente de Lineage Recovery 22.2 y del bootloader. Hasta que se prueben en su teléfono, la instrucción lo indica, y el programa comprueba el resultado por USB siempre que puede. Si no detecta el cambio, se lo dice y puede repetir la instrucción.

### Recorrido de la ruta oficial en el OnePlus 6

Para que sepa qué esperar. Las pulsaciones son las del momento en que el programa se las pide:

1. El programa comprueba el teléfono, los archivos, la batería y el firmware.
2. Le pide activar el desbloqueo OEM si el teléfono no informa de que está activado.
3. Reinicia el teléfono al bootloader solo.
4. Envía la orden de desbloqueo. En el teléfono aparece la pregunta de desbloqueo: Volumen arriba una vez y Encendido una vez. El teléfono se borra y se reinicia.
5. Si arranca Android, el programa le dice cómo volver al bootloader con los botones: apagar manteniendo Encendido unos 15 segundos y después Volumen arriba y Encendido a la vez hasta que vibre.
6. Comprueba el desbloqueo, escribe dtbo, reinicia el bootloader y escribe el recovery en boot. Todo solo.
7. Intenta entrar en el recovery con una orden; si el bootloader no lo admite, le guía: Volumen abajo dos veces y Encendido.
8. Activar ADB en el recovery: Volumen abajo tres veces, Encendido, Volumen abajo cuatro veces, Encendido. El programa detecta que ya puede dar órdenes.
9. Formatear: Volumen abajo dos veces, Encendido, Encendido, Volumen abajo una vez, Encendido. El programa lee el registro del recovery y confirma «Data wipe complete».
10. El programa pone solo el recovery en modo de instalación y envía la ROM. El porcentaje puede quedarse en torno al 47 %: es normal.
11. Al terminar, el recovery pregunta si quiere reiniciar al recovery para instalar más paquetes: Volumen abajo una vez y Encendido (Yes).
12. Para cada paquete (GApps y el de accesibilidad): Volumen abajo una vez, Encendido, Encendido (Apply update, Apply from ADB). Cuando el recovery avise de que la firma no es la de LineageOS (es lo normal con los complementos): Volumen abajo una vez y Encendido (Yes).
13. Tras el paquete de accesibilidad, el recovery ya confía en el PC: el programa lee su registro para confirmar cada instalación y reinicia solo a Android.
14. Primer arranque (hasta 15 minutos). En cuanto Android responde, el programa activa TalkBack y la voz española. Ya puede seguir el asistente de Android con TalkBack.

### Si algo sale mal

Una instalación que se detuvo o falló no hay que empezarla de nuevo. En Instalación, Reanudar o revisar una instalación, elija la instalación y pulse **Reanudar desde ese paso** (Alt+R). El programa sigue desde el paso en que se quedó, con los mismos archivos ya comprobados y sin volver a formatear. Antes, vuelve a identificar el teléfono. Si el paso pendiente escribe en el teléfono y su resultado quedó desconocido, no lo repite solo: le pregunta si darlo por hecho (porque lo ha comprobado) o repetirlo. Si falta algún archivo, se lo dice: vuelva entonces a abrir el asistente.

- **Fallido:** el paso no se pudo hacer y no ha cambiado nada que no se sepa. Puede corregir la causa (cable, batería) y volver a abrir el asistente.
- **Resultado desconocido:** el programa no ha podido confirmar si una escritura o un borrado terminó (por ejemplo, porque se desconectó el cable). Se detiene y NO lo repite por su cuenta. Use el diagnóstico y el panel del recovery para ver en qué estado está el teléfono antes de decidir.
- El historial y el informe (guardados en `data/sessions`) explican todo lo ocurrido.

## El primer arranque

Si instaló el paquete de accesibilidad con la autorización del PC, el programa:

1. Espera a que Android termine de arrancar.
2. Instala las voces elegidas (eSpeak NG).
3. Activa TalkBack y elige la voz y el idioma.
4. Le enseña un informe: idioma, TalkBack instalado y activo, motor de voz.
5. Le ofrece desactivar la depuración USB. Es lo más seguro.

Si no lo instaló, o si algo no responde: cuando aparezca el asistente de bienvenida, mantenga pulsadas a la vez las dos teclas de volumen unos tres segundos. La primera vez Android lee un aviso; suelte y vuelva a mantenerlas otros tres segundos y TalkBack se activa. Esto funciona si la ROM o las GApps incluyen TalkBack (MindTheGapps sí).

## El panel del recovery

Ctrl+E. Sirve para manejar el recovery desde el PC sin mirar la pantalla. Detecta el modo del teléfono y muestra solo las acciones posibles, con su descripción:

- **Con TWRP u OrangeFox:** consultar estado (versión, cifrado, ranura, montajes, espacio), leer el registro, instalar un ZIP por sideload, formatear datos, restablecimiento de fábrica, borrar Dalvik o cache, montar y desmontar /data, descifrar con el PIN (no se guarda en ningún registro), vibración de prueba, reiniciar al sistema, al recovery o al bootloader, y apagar.
- **Con Lineage Recovery con ADB activo:** leer el registro y el estado de la última instalación, entrar en modo sideload por orden y reiniciar.
- **En modo sideload:** enviar un ZIP y reiniciar.
- **Lineage Recovery sin ADB:** guías habladas para activar ADB, Apply from ADB, formatear y reiniciar.
- **En el bootloader:** leer las variables, arrancar un recovery temporal (por ejemplo TWRP) y reiniciar.

Las acciones que escriben piden confirmación; las que borran piden escribir BORRAR. Los resultados de TWRP se juzgan con su registro, porque TWRP siempre devuelve «correcto» aunque falle.

## El catálogo

- **Catálogo, ROMs, recoveries y GApps del teléfono seleccionado:** pestañas con cada lista y su descripción completa.
- **Catálogo, Explorar los teléfonos compatibles:** un buscador con todos los modelos conocidos (más de 700), su método de instalación y si este programa puede instalarlos.
- **Catálogo, Actualizar la ficha del teléfono:** descarga la ficha vigente desde la wiki de LineageOS.

### Estados de cualificación

- **Descubierta:** encontrada en un proveedor, sin guía oficial revisada. Solo se instala si lo acepta expresamente.
- **Documentada:** hay guía oficial; la receta se genera automáticamente.
- **Revisada:** receta escrita y revisada a mano (OnePlus 6), sin probar todavía en un teléfono real con este programa.
- **Probada en hardware** y **Cualificada:** niveles reservados para combinaciones probadas de verdad.

## Copias de seguridad

Teléfono, Copiar fotos y documentos al PC. Elija las carpetas (fotos de la cámara, imágenes, documentos, descargas, música, vídeos, grabaciones y archivos de WhatsApp). Se guardan en `data/backups`. Compruebe que puede abrirlas antes de borrar el teléfono.

## Herramientas

- **Descargar o actualizar adb y fastboot:** descarga las Platform-Tools oficiales de Google y comprueba su suma publicada.
- **Controlador USB de Google:** lo descarga, lo comprueba y le ofrece instalarlo (Windows pedirá permiso de administrador). Solo hace falta si el diagnóstico dice que Windows ve el teléfono sin controlador, normalmente en modo fastboot. Pruebe antes otro cable y otro puerto.
- **Diagnóstico completo** (Ctrl+D): informe de solo lectura con Windows, herramientas, interfaces USB y teléfonos. Se puede copiar y guardar; no contiene datos personales (los seriales se acortan).
- **Ver el registro** (Ctrl+L).
- **Gestor del teléfono** (Ctrl+G): aplicaciones y archivos. Tiene su propio apartado más abajo.

## Modo simulación

Instalación, Modo simulación. Sustituye el teléfono por uno simulado que se comporta como un OnePlus 6: puede recorrer una instalación completa, oír todas las instrucciones y practicar sin ningún riesgo. Nada se envía a un teléfono real. Vuelva a elegir la opción para desactivarlo.

## Opciones

Herramientas, Opciones (Ctrl+coma): idioma de la aplicación (automático, español o inglés; se aplica al reiniciar), avisos hablados, porcentajes, lectura de las listas, búsqueda de actualizaciones al iniciar, cada cuántos segundos buscar teléfonos, el puerto del servidor de adb y los valores iniciales del asistente.

### Lectura de las listas

Al moverse por las columnas de cualquier lista con las flechas izquierda y derecha, o con Control más un número, el programa dice de cada celda lo que elija en Opciones:

- **Decir el número de fila** (Alt+F): «Fila 1».
- **Decir el nombre de la columna** (Alt+M): «Modelo», «Estado»...
- **Decir el contenido de la celda** (Alt+N).

Las tres vienen activadas. Si desactiva las tres, se dice igualmente el contenido. El cambio se aplica al momento en todas las listas, sin reiniciar.

## Actualizaciones del programa

Ayuda, Buscar actualizaciones. El programa consulta las publicaciones de GitHub. Cada versión va firmada: si la firma o la suma no coinciden, no se instala. La actualización conserva su carpeta `data` y, si la versión nueva no arranca, vuelve sola a la anterior.

## Otros teléfonos

Cada modelo compatible trae un perfil (en `data/catalogo/perfiles/generados`) creado a partir de las fuentes oficiales:

- Los sistemas que admite (LineageOS, GrapheneOS o los dos).
- Las rutas posibles y cuál es la más autónoma.
- El método de desbloqueo.
- Las combinaciones de botones, traducidas al español.
- Las particiones y el firmware que necesita.

Estos perfiles se marcan como «documentados», nunca como revisados: no se han probado en esos modelos, y el programa comprueba cada paso igual que con el OnePlus 6.

- **Autónoma:** después de confirmar el desbloqueo con los botones, todo lo hace el PC. Es el caso de los teléfonos con TWRP oficial (228) y de GrapheneOS.
- **Guiada:** hay pulsaciones de botón en el recovery, todas explicadas por voz y comprobadas por USB cuando es posible.
- **Desbloqueo con herramienta del fabricante** (Xiaomi, OPPO, realme, Huawei, Amazon): desbloquee antes el teléfono con esa herramienta y después use el programa.

La lista completa está en Ayuda, Teléfonos compatibles.

## GrapheneOS en los Google Pixel

GrapheneOS es un sistema para Pixel centrado en la privacidad y la seguridad, sin servicios de Google (se pueden añadir después en un entorno aislado desde su tienda).

Cómo lo instala el programa:

- Todo se hace desde el PC por fastboot, siguiendo el `script.txt` del zip oficial de cada modelo. Antes de tocar el teléfono, comprueba la firma del zip con la clave oficial de GrapheneOS.
- Solo se ejecutan las órdenes que el programa conoce y que son para ese modelo: cualquier otra cosa en el script detiene la instalación.
- No hay recovery ni paquetes, así que el asistente se salta esas páginas y muestra una propia.

Lo único que se hace con los botones es confirmar el desbloqueo (Volumen abajo una vez y encendido) y, si marca la casilla «Volver a bloquear el bootloader al terminar», confirmar el nuevo bloqueo. Se recomienda volver a bloquearlo: así el arranque verificado protege el sistema. Bloquear vuelve a borrar los datos, pero el teléfono está recién instalado.

**Accesibilidad:** GrapheneOS trae TalkBack. En su asistente se activa manteniendo pulsadas las dos teclas de volumen unos segundos, pero su voz es solo en inglés de Estados Unidos. Para tener voz en español: al terminar el asistente, active la depuración USB y use Herramientas, Gestor del teléfono, para instalar eSpeak NG o RHVoice.

## Samsung (experimental)

Los Samsung no tienen fastboot. Siguiendo la guía oficial de LineageOS, el programa:

1. Reinicia el teléfono en modo Download con «adb reboot download».
2. Escribe Lineage Recovery con samloader-rs.
3. Le guía para forzar el reinicio directo al recovery.

La guía oficial dice que hay que soltar los botones justo cuando se apaga la pantalla. El programa detecta ese momento por USB y le dice «¡Ahora!», así que no hace falta ver la pantalla. A partir de ahí, la instalación es la misma que la ruta oficial.

Limitaciones:

- **No se ha probado todavía con ningún Samsung real.** Por eso el plan exige marcar la casilla de responsabilidad.
- Necesita el controlador USB de Samsung instalado en Windows.
- En los Galaxy con Exynos recientes (S10, Note10…), desbloquee antes el bootloader desde el modo Download («Device unlock mode») y vuelva a activar el Desbloqueo OEM tras el asistente de Samsung.
- Los modelos que necesitan escribir vbmeta y restablecer de fábrica antes (los Galaxy A y M recientes con Qualcomm) todavía no son compatibles.

## Gestor del teléfono

Herramientas, Gestor del teléfono (Ctrl+G). Funciona con el teléfono encendido en Android y la depuración USB autorizada para este PC. Tiene dos pestañas; Ctrl+Tab cambia de una a otra.

### Aplicaciones

- **Mostrar** (Alt+M) filtra la lista: todas, las instaladas por usted, las del sistema, las desactivadas o las quitadas. **Buscar** (Alt+B) filtra por nombre de paquete.
- **La lista** (Alt+A) tiene cuatro columnas: paquete, tipo, estado y versión. Debajo, los **Detalles** (Alt+D) de la app enfocada.
- **Instalar desde el PC** (Alt+I): admite .apk, y también los paquetes divididos .apks, .xapk y .apkm. De los divididos se instalan solo las partes de este teléfono (procesador, densidad de pantalla e idioma), y los archivos OBB de los .xapk se copian a su sitio. Si falla, el programa explica el motivo en español.
- **Desinstalar o quitar** (Alt+E o Supr): una app suya se desinstala. Una del sistema se quita solo para su usuario: el APK sigue en el teléfono y se puede volver a poner con **Restaurar** (Alt+R).
- **Desactivar o activar** (Alt+T): la app deja de funcionar sin borrarse.
- **Forzar detención** (Alt+F), **Borrar datos** (Alt+O, pide confirmación), **Borrar la caché** (Alt+H, Android 13 o posterior), **Extraer el APK al PC** (Alt+X), **Abrir la app en el teléfono** (Alt+P) y **Actualizar** (Alt+U o F5).
- La tecla Aplicaciones (o Mayús+F10) abre un menú con todas las acciones.

**Aplicaciones protegidas:** no se pueden quitar ni desactivar desde aquí las imprescindibles para que el teléfono funcione y siga siendo accesible:

- El lector de pantalla activo, la voz activa y el teclado activo.
- El escritorio, el marcador y la app de SMS que estén en uso.
- Ajustes, la interfaz del sistema, el teléfono, el instalador de apps, el gestor de permisos y los servicios de Google si los tiene.

El programa calcula esta lista en cada teléfono, leyendo su configuración.

### Archivos

Un explorador del almacenamiento compartido, que empieza en `/sdcard`. **Carpeta actual** (Alt+L) dice dónde está y cuánto espacio libre queda. En la **lista** (Alt+V), con las columnas nombre, tipo, tamaño y fecha, funcionan estas teclas:

- Intro abre la carpeta y Retroceso sube a la superior.
- F2 cambia el nombre, Supr borra (con confirmación) y F5 actualiza.

Los botones son **Subir archivos del PC** (Alt+S), **Guardar en el PC** (Alt+G) y **Nueva carpeta** (Alt+N). La tecla Aplicaciones abre el menú con todas las acciones, también subir una carpeta entera y ver el espacio libre. Los nombres con espacios, tildes o comillas funcionan sin problema.

## Problemas frecuentes

- **El teléfono no aparece:** cable de datos, otro puerto USB 2.0, depuración USB activada y autorizada. Pulse F5. Use el diagnóstico.
- **«Falta autorizar la depuración USB»:** acepte el aviso en el teléfono; si no aparece, desactive y active la depuración USB.
- **Windows ve el teléfono sin controlador en fastboot:** Herramientas, Controlador USB de Google.
- **La transferencia se queda en el 47 %:** es normal en los teléfonos A/B; espere.
- **El primer arranque tarda:** hasta 15 minutos es normal. No lo apague.
- **No habla al arrancar:** mantenga las dos teclas de volumen tres segundos, dos veces.
- **Otro programa usa adb:** ciérrelo o cambie el puerto de adb en las opciones.
- **El teléfono sale como «sin autorizar» aunque instaló el paquete accesible:** puede que el servidor de adb lo arrancara otro programa (Android Studio, otra consola) sin la clave de esta aplicación. El programa lo detecta y reinicia el servidor una vez; si persiste, cierre los otros programas que usan adb y pulse F5.

## Privacidad y seguridad

- Todo se guarda en la carpeta `data` del programa: configuración, registros, descargas, copias, sesiones y la clave ADB propia.
- La clave ADB privada no sale nunca de `data/adb`. Al teléfono solo va la pública.
- No se envía ningún dato suyo a ningún servidor. Las consultas a las fuentes solo piden el nombre en clave del teléfono.
- Los registros no guardan PIN ni contraseñas, y el diagnóstico acorta los seriales.
- Nunca se tocan las particiones con datos únicos del teléfono (persist, modemst, EFS) ni se vuelve a bloquear el bootloader.

## Créditos

Autor: Héctor J. Benítez Corredera. Licencia GPL v3.

Si le gusta este trabajo, puede invitarme a un café desde Ayuda, «Invítame a un café si te gusta mi trabajo».

Gracias a los proyectos LineageOS, TeamWin (TWRP), MindTheGapps, NikGApps, F-Droid, eSpeak NG y Google (Platform-Tools y TalkBack), cuyas fuentes oficiales usa el programa.
