# Instalador Android Accesible

Programa para Windows que permite a una persona ciega instalar desde cero una ROM Android (LineageOS, GrapheneOS y otras) en su teléfono, sin ayuda de nadie que vea la pantalla. Interfaz en español (y en inglés), pensada para NVDA, JAWS y Narrador, manejable por completo con el teclado.

Autor: Héctor J. Benítez Corredera. Licencia GPL v3. Versión actual: **1.0.2** ([descargar](https://github.com/hxebolax/InstaladorAndroidAccesible/releases/latest)).

Si te gusta este trabajo, puedes [invitarme a un café](https://www.paypal.com/paypalme/hjbcdonaciones?country.x=ES&locale.x=es_ES).

## Para quien lo usa

### Qué hace

- **Identifica el teléfono** por USB (Android, bootloader, recovery o sideload) y comprueba de verdad su modelo: el OnePlus 6 no se confunde con el 6T.
- **Busca en las fuentes oficiales** las ROMs, los recoveries y los paquetes de Google disponibles para ese modelo, con su fecha, su parche de seguridad y su suma de comprobación:
  - ROMs: LineageOS, LineageOS for microG, /e/OS, crDroid y DerpFest 17 (Android 17).
  - Recoveries: Lineage Recovery (el de la propia ROM), TWRP y OrangeFox.
  - Paquetes: MindTheGapps (con TalkBack y voz de Google), NikGApps (todas sus variantes y los complementos TalkBack y Google TTS), LiteGApps y las voces libres eSpeak NG y RHVoice de F-Droid.
- **Describe cada opción**: qué contiene cada paquete, si trae lector de pantalla y voz, sus archivos y sumas, problemas conocidos y de dónde sale.
- **Descarga y comprueba todo antes de tocar el teléfono**: suma publicada por la fuente, tamaño y que la ROM declare ser para su modelo.
- **Le guía en cada pulsación de botón** con instrucciones habladas y comprueba por USB que el teléfono llega al estado esperado.
- **Varias rutas de instalación**:
  - La oficial de LineageOS (recovery de la ROM, botones guiados).
  - Una automatizada con TWRP arrancado desde el PC (casi sin botones).
  - GrapheneOS por fastboot en los Pixel.
  - El modo Download de Samsung (experimental).
- **Maneja el recovery desde el PC** (panel del recovery): formatear, instalar, montar, descifrar, reiniciar y leer el registro, con TWRP por órdenes ADB y con Lineage Recovery por órdenes o guías habladas.
- **Primer arranque accesible**: un paquete generado por el propio programa deja Android en español desde el primer arranque y autoriza solo a este PC para que active TalkBack y la voz sin tocar la pantalla.
- **Copias de seguridad** de fotos y documentos al PC antes de borrar.
- **Gestor del teléfono** (Ctrl+G): instalar .apk, .apks, .xapk y .apkm; desinstalar, quitar y restaurar apps del sistema; desactivar; extraer el APK; y un explorador de archivos para subir y bajar entre Windows y el teléfono. Protege lo que hace falta para que el teléfono siga siendo accesible.
- **Lectura de las listas a su gusto** (Opciones): decir o no el número de fila, el nombre de la columna y el contenido de la celda, como en SocialRSS.
- **Modo simulación** para practicar la instalación completa sin teléfono.
- **Diagnóstico** de solo lectura (Windows, controladores, herramientas, teléfonos) sin datos personales.
- **Portable**: no se instala; todo lo que guarda va en su carpeta `data`.
- **Actualizaciones firmadas** desde las publicaciones de este repositorio.

### Teléfonos compatibles

- **OnePlus 6 (enchilada)**: perfil revisado a mano. La instalación autónoma con TWRP se ha probado entera en un teléfono real (28-11-2026).
- **571 modelos con perfil propio**, generado a partir de la wiki oficial de LineageOS, la lista oficial de TWRP y la de GrapheneOS. Cada perfil trae los sistemas que admite, sus rutas (autónoma con TWRP o guiada con Lineage Recovery), el desbloqueo, los botones en español y las particiones. La lista completa está en [data/docs/compatibles.md](data/docs/compatibles.md) y en Ayuda, Teléfonos compatibles.
- **GrapheneOS** en los Google Pixel del 6 al 10 (21 modelos): instalación autónoma por fastboot desde el zip oficial, con la firma comprobada.
- **Samsung** (95 modelos, experimental y sin probar todavía en ninguno): modo Download con samloader-rs, como indica la guía oficial de LineageOS.
- Los que se desbloquean con una herramienta del fabricante (Xiaomi, OPPO, realme, Huawei, Amazon) se pueden instalar una vez desbloqueados con esa herramienta.
- **Gestor del teléfono** (Herramientas): instalar, desinstalar, quitar y restaurar apps del sistema, desactivar, extraer el APK y explorar, subir y bajar archivos.

<!-- estadisticas:inicio (las escribe tools/generar_perfiles.py; no editar a mano) -->

### Estadísticas de compatibilidad (2026-11-28)

**571 modelos compatibles**, de 649 que conocen las fuentes oficiales. Cada uno tiene su propio perfil en `data/catalogo/perfiles/generados/`.

**Por sistema:**

| Sistema | Modelos | Del total |
|---|---|---|
| LineageOS | 571 | 100 % |
| GrapheneOS | 21 | 4 % |
| Los dos (LineageOS y GrapheneOS) | 21 | 4 % |

**Por ruta de instalación** (un modelo puede tener varias):

| Ruta | Modelos | Del total |
|---|---|---|
| TWRP arrancado desde el PC: autónoma | 228 | 40 % |
| Lineage Recovery: guiada por voz | 571 | 100 % |
| GrapheneOS por fastboot: autónoma | 21 | 4 % |
| Lineage Recovery escrito en modo Download de Samsung (experimental) | 95 | 17 % |

**Por autonomía de la mejor ruta:**

| Autonomía | Modelos | Del total |
|---|---|---|
| Autónoma: tras confirmar el desbloqueo, todo lo hace el PC | 249 | 44 % |
| Guiada: pulsaciones en el recovery, explicadas por voz | 322 | 56 % |

**Por desbloqueo del bootloader:**

| Desbloqueo | Modelos | Del total |
|---|---|---|
| orden de fastboot | 210 | 37 % |
| herramienta del fabricante, antes | 142 | 25 % |
| código del fabricante | 132 | 23 % |
| solo Desbloqueo OEM | 73 | 13 % |
| ya desbloqueado | 14 | 2 % |

**Por tipo de aparato:**

| Tipo | Modelos | Del total |
|---|---|---|
| teléfonos | 485 | 85 % |
| tabletas | 50 | 9 % |
| reproductores para el televisor | 15 | 3 % |
| consolas portátiles | 10 | 2 % |
| teléfonos plegables | 5 | 1 % |
| teléfonos con teclado deslizante | 4 | 1 % |
| televisores | 2 | 0 % |

**Por fabricante** (47 marcas):

| Fabricante | Modelos | Del total |
|---|---|---|
| Samsung | 95 | 17 % |
| Xiaomi | 85 | 15 % |
| Motorola | 80 | 14 % |
| Google | 58 | 10 % |
| OnePlus | 46 | 8 % |
| Sony | 45 | 8 % |
| LG | 23 | 4 % |
| ASUS | 16 | 3 % |
| BQ | 10 | 2 % |
| HTC | 10 | 2 % |
| Nubia | 10 | 2 % |
| Huawei | 8 | 1 % |
| AYN | 7 | 1 % |
| Lenovo | 7 | 1 % |
| NVIDIA | 6 | 1 % |
| OPPO | 6 | 1 % |
| Realme | 6 | 1 % |
| Fairphone | 5 | 1 % |
| Nokia | 4 | 1 % |
| Amazon | 3 | 1 % |
| LeEco | 3 | 1 % |
| Razer | 3 | 1 % |
| YU | 3 | 1 % |
| F(x)tec | 2 | 0 % |
| Freebox | 2 | 0 % |
| Nothing | 2 | 0 % |
| Retroid Pocket | 2 | 0 % |
| SHIFT | 2 | 0 % |
| Wileyfox | 2 | 0 % |
| Zinwa | 2 | 0 % |
| ZUK | 2 | 0 % |
| 10.or | 1 | 0 % |
| ARK | 1 | 0 % |
| Daylight | 1 | 0 % |
| DroidLogic | 1 | 0 % |
| Dynalink | 1 | 0 % |
| Essential | 1 | 0 % |
| Nextbit | 1 | 0 % |
| OSOM | 1 | 0 % |
| SDMC | 1 | 0 % |
| Smartisan | 1 | 0 % |
| Solana | 1 | 0 % |
| Vsmart | 1 | 0 % |
| Walmart | 1 | 0 % |
| Wingtech | 1 | 0 % |
| Yandex | 1 | 0 % |
| ZTE | 1 | 0 % |

**No compatibles todavía** (78 modelos):

| Motivo | Modelos |
|---|---|
| método de instalación sin fastboot estándar (dd) | 33 |
| Samsung con pasos previos especiales (vbmeta y restablecimiento) | 21 |
| método de instalación sin fastboot estándar (amlogic_update) | 8 |
| método de instalación sin fastboot estándar (apx) | 4 |
| método de instalación sin fastboot estándar (fastboot_realme_china) | 3 |
| método de instalación sin fastboot estándar (nintendo) | 2 |
| método de instalación sin fastboot estándar (oor) | 2 |
| método de instalación sin fastboot estándar (edl_custom) | 2 |
| método de instalación sin fastboot estándar (desconocido) | 1 |
| Este teléfono no tiene USB para datos. | 1 |
| método de instalación sin fastboot estándar (fastboot_zte) | 1 |

Probado en un teléfono real: solo el OnePlus 6 (ruta TWRP, 28-11-2026). Los demás perfiles se generan de las fuentes oficiales y la aplicación comprueba cada paso. La lista completa, modelo por modelo, está en [data/docs/compatibles.md](data/docs/compatibles.md).

<!-- estadisticas:fin -->

### Lo que hay que saber antes

- Instalar una ROM **borra todo el teléfono**. Haga copias antes.
- El programa comprueba cada paso, se detiene ante cualquier duda y nunca repite por su cuenta una escritura cuyo resultado no conoce. Aun así, se usa bajo su responsabilidad y sin garantía.
- Las secuencias de botones del bootloader y del recovery se han deducido del código fuente oficial y se indican como «pendientes de validar» hasta probarlas en cada teléfono.
- Solo se ha probado en un teléfono real la instalación autónoma con TWRP en el OnePlus 6. Lo demás (otros modelos, GrapheneOS, Samsung y el gestor) está probado con el teléfono simulado y comprobado contra el código fuente oficial, pero no en esos teléfonos.

### Empezar

1. Descargue el ZIP de la última versión en [Publicaciones](https://github.com/hxebolax/InstaladorAndroidAccesible/releases).
2. Descomprímalo en una carpeta con permiso de escritura (por ejemplo, Documentos).
3. Abra `InstaladorAndroidAccesible.exe`.
4. Pulse F1 para leer el manual completo. Ctrl+F1 muestra la lista de teclas.

Para actualizar no hace falta descargar nada a mano: Ayuda, Buscar actualizaciones (o el aviso al iniciar) descarga la versión nueva, comprueba su firma, la instala conservando su carpeta `data` y vuelve a abrir el programa. Si la versión nueva no arranca, vuelve sola a la anterior.

## Para quien programa

### Requisitos

- Windows 10 u 11 de 64 bits.
- Python 3.15 (el proyecto declara `requires-python = ">=3.15"`; wxPython 4.3.2 y cx_Freeze 8.7 tienen ruedas para 3.15).
- Git.

### Preparar el entorno

```
git clone https://github.com/hxebolax/InstaladorAndroidAccesible.git
cd InstaladorAndroidAccesible
entorno.bat crear
```

`entorno.bat` sin argumentos abre un menú accesible. Órdenes: `crear`, `instalar`, `ejecutar`, `depurar`, `pruebas`, `compilar`, `comprobar`, `limpiar`, `datos`.

### Ejecutar desde el código

```
entorno.bat ejecutar
```

La primera vez, el programa ofrece descargar las Platform-Tools; también puede prepararlas con `python tools\preparar_binarios.py`.

### Pruebas

```
entorno.bat pruebas
```

Unas 480 pruebas con pytest. Ninguna usa la red ni un teléfono real: el motor de instalación se prueba de punta a punta contra un teléfono simulado (`app/motor/simulador.py`) y los proveedores con respuestas reales guardadas.

### Compilar

```
entorno.bat compilar
```

Hace, en este orden:

1. `tools/preparar_binarios.py`: descarga las Platform-Tools oficiales de Google en `data/bin/platform-tools` (comprueba el SHA-1 publicado en su repositorio XML) y samloader-rs en `data/bin/samloader` (SHA-256 fijado). Los binarios no se guardan en Git.
2. `tools/compilar_traducciones.py`: convierte los `.po` en `.mo` comprobando marcadores y aceleradores.
3. `setup_cx.py build`: compilación con cx_Freeze en `build/InstaladorAndroidAccesible`, con los runtimes de Visual C++ y una carpeta `data` limpia (solo `bin`, `catalogo`, `docs`, `locales`, `icons`, `sounds`, `plugins`). Si ya había una compilación probada, sus datos personales (clave ADB, configuración, sesiones, descargas) se apartan a `conservado_de_build/` con `tools/conservar_datos.py` y se devuelven al final.
4. Arranque de prueba del ejecutable (`--comprobar-arranque`).
5. `tools/empaquetar.py`: ZIP de la versión y `version.json` con su SHA-256, firmado con Ed25519 si existe la clave privada en `tools/claves/`.
6. `tools/conservar_datos.py devolver`: devuelve los datos personales a la compilación.

### Publicar una versión

1. Suba `APP_VERSION` en `app/core/version.py` y `version` en `pyproject.toml`, y añada la entrada en `data/docs/changelog.md` (y en `data/docs/en/changelog.md`).
2. `entorno.bat compilar` con la clave privada de firma en `tools/claves/firma_ed25519.key`.
3. Cree una publicación en GitHub con la etiqueta `vX.Y.Z` y adjunte el ZIP y `version.json` (por ejemplo: `gh release create v1.0.1 build\InstaladorAndroidAccesible_v1.0.1.zip build\version.json --title "Versión 1.0.1" --notes-file notas.md`). El actualizador consulta `releases/latest/download/version.json` y rechaza cualquier manifiesto sin firma válida.

Sin la clave privada no se pueden publicar versiones que acepten las instalaciones existentes. Para crear una propia: `python tools\firmar_version.py generar` y sustituya la clave pública en `app/services/actualizador.py`.

### Traducir

```
python tools\extraer_cadenas.py
python tools\actualizar_po.py
python tools\compilar_traducciones.py
```

El español es el idioma del código. El inglés está en `data/locales/en/LC_MESSAGES/instalador_android.po` y los documentos en `data/docs/en/`. Para otro idioma: `python tools\actualizar_po.py --nuevo fr`.

### Actualizar el catálogo de teléfonos

```
python tools\generar_catalogo_lineage.py
```

Clona la wiki de LineageOS (o use `--wiki <carpeta>`) y regenera `data/catalogo/dispositivos_lineage.json`. Los perfiles revisados a mano están en `data/catalogo/perfiles/` y tienen prioridad. Los generados están en `data/catalogo/perfiles/generados/` y se rehacen, junto con la lista de compatibles, con:

```
python tools\generar_perfiles.py
```

Las ROMs sin API oficial están en `data/catalogo/roms_manuales.json`. `tools\preparar_binarios.py` descarga también samloader-rs (Samsung) en `data/bin/samloader`, con su SHA-256 fijado en `app/transportes/samloader.py`.

### Estructura

- `main.py`: arranque (registro, configuración, idioma, wx, instancia única, ventana).
- `app/core`: rutas portables, configuración, registro, idioma, red, descargas, tareas, herramientas, clave ADB.
- `app/transportes`: ejecutor de procesos seguro, `adb`, `fastboot` y `samloader` (con análisis de su salida real).
- `app/dispositivos`: modelo del teléfono, inventario (adb, fastboot y PnP de Windows) y correlación tras reinicios.
- `app/catalogo`: modelos, perfiles, recetas de cada teléfono, proveedores oficiales (`proveedores/`), firma de GrapheneOS, descarga y verificación de artefactos.
- `app/recovery`: Lineage Recovery (menús, guías y registro) y TWRP (órdenes, sondeo, juicio por registro).
- `app/motor`: pasos tipados, planificador, ejecutor persistente y teléfono simulado.
- `app/primer_arranque`: paquete «Primer arranque accesible» y configuración de TalkBack y voz por ADB.
- `app/services`: controlador de la aplicación, gestor del teléfono (apps y archivos) y actualizador firmado.
- `app/ui`: ventanas y diálogos accesibles (`accesibilidad/` con listas, casillas, diálogos, voz y revisión de teclado).
- `data/catalogo`, `data/docs`, `data/locales`: recursos que viajan con el programa.
- `twrp_accesible/`: estudio y parches para un TWRP más automatizable y accesible en el OnePlus 6.
- `docs/desarrollo/`: arquitectura, proveedores y decisiones de seguridad.
- `tools/`: compilación, empaquetado, firma, traducciones, catálogo y comprobación de teclas.
- `tests/`: pruebas con pytest.

### Principios

- Ningún texto descargado se convierte en una orden: los proveedores solo aportan metadatos y las recetas son código revisado.
- Desconocido no es falso: una propiedad o un resultado que no se puede leer se trata como desconocido, y una escritura con resultado desconocido nunca se repite sola.
- Cada operación lleva `-s SERIAL`; los transportes de red y emuladores no se aceptan para flashear.
- Las particiones con datos únicos del teléfono (persist, modemst, EFS) no se pueden escribir desde el programa.
- Todo lo generado vive en `data/`; nada en `%APPDATA%` ni en el registro de Windows.

## Licencias de terceros

- Platform-Tools (adb y fastboot): Google, «Android Software Development Kit License»; se descargan del canal oficial al compilar.
- samloader-rs: Apache-2.0 (con código de Heimdall, MIT); se descarga de su publicación oficial al compilar.
- wxPython (wxWindows Library Licence), cx_Freeze (PSF), requests, certifi, urllib3, PyYAML, cryptography, accessible_output2: sus licencias respectivas.
- Datos de dispositivos: wiki de LineageOS (CC BY-SA 3.0), lista oficial de TWRP (TeamWin/twrpme) y lista de dispositivos de GrapheneOS.
