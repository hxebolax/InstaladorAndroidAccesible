# TWRP accesible para el OnePlus 6 (enchilada)

Estudio y parches para que TWRP sea más compatible y más fácil de manejar sin ver la pantalla, desde el PC con Instalador Android Accesible.

Estado: **parches escritos y comprobados contra el código (se aplican limpios con `git apply --check`), sin compilar ni probar en un teléfono.** No los use en su teléfono hasta completar las pruebas de la sección «Plan de pruebas».

## Por qué

- El cliente `twrp` siempre devuelve 0, y las órdenes `wipe`, `format`, `mount`, `unmount` y `cmd` descartan su propio resultado. Desde el PC no se puede saber si un formato falló sin leer el registro.
- La CLI no ofrece «borrar solo el almacenamiento interno» (Wipe_Media_From_Data), aunque la pantalla sí.
- La última imagen oficial para enchilada (3.7.0_11-0, 04-10-2022, base android-11) no descifra Android 14 o posterior, y LineageOS 23.2 y 24 usan cifrado v2 con /metadata en `logdump`.
- TWRP no tiene audio; la voz la pone el PC. La vibración (`/sys/class/leds/vibrator`) sí funciona y sirve de señal.

## Qué contienen los parches

Rama de partida: TeamWin/android_bootable_recovery `android-12.1`, commit `5c3d206a5eeb3d446bcda8248a405a4b278bab5c`.

### 0001-orscmd-codigo-real-y-buferes-seguros.patch

- `orscmd/orscmd.cpp`: la orden se compone con `snprintf` sin solapar búferes (el `sprintf` original era comportamiento indefinido).
- Espera a la FIFO con pausa y un máximo de 60 segundos (antes, bucle activo infinito). Si no responde, escribe `__TWRC__=124` y sale con 124.
- Lee la salida sin corromper los dos últimos bytes de cada bloque.
- Busca la línea `__TWRC__=<n>` y la devuelve como código de salida del proceso.

### 0002-ors-resultados-reales-wipe-media-y-api.patch

- `openrecoveryscript.cpp`:
  - Corrige la comparación con 51 (el carácter «3») por `'='`.
  - Guarda el resultado real en `ret_val` en `wipe cache|system|dalvik|data`, `format data`, `mount`, `unmount` y `cmd`.
  - Nueva orden `wipe media` (o `wipe internal`) → `Wipe_Media_From_Data()`.
  - `Run_CLI_Command` devuelve el resultado (runscript, decrypt y órdenes) y escribe `__TWRC__=<n>` al final de la salida.
  - Nueva orden `twrp api`: una línea JSON con versión, ranura activa y estado de cifrado.
- `openrecoveryscript.hpp`: `Run_CLI_Command` pasa a devolver `int`.
- `gui/action.cpp`: `twcmd` termina la operación con el resultado real (`operation_end(op_status)`).

Instalador Android Accesible ya entiende `__TWRC__=<n>`: con un TWRP parcheado usa ese código; con uno oficial, juzga por el registro.

## Árbol del dispositivo

Partir de `SIDDK24/TWRP_enchilada` (base 12.1, «A13 Encryption») o `snnbyyds/twrp_device_oneplus_enchilada`, y añadir el contenido de `arbol_dispositivo/`:

- `BoardConfig_accesible.mk`: idioma español por defecto (`TW_DEFAULT_LANGUAGE := es`), pantalla sin apagarse, cifrado FBE v2.
- `recovery/root/system/bin/postrecoveryboot.sh`: vibra tres pulsos cortos cuando TWRP está listo y uno largo cada vez que el registro escribe un error (`E:`).
- `recovery/root/etc/recovery.fstab.ejemplo`: las líneas de /data y /metadata según la ROM de destino. Hay que comprobar el fstab exacto con el de la ROM (LineageOS 22.2 usa `fileencryption=ice`; 23.2 y 24 usan `aes-256-xts:aes-256-cts:v2` y /metadata en `logdump`).

## Compilar

### Con GitHub Actions (sin Linux en casa)

1. Haga un fork de `TeamWin/android_bootable_recovery` (rama android-12.1) y aplique los dos parches.
2. Haga un fork del árbol del dispositivo y añada `arbol_dispositivo/`.
3. Copie `compilar_twrp.yml` en `.github/workflows/` de un repositorio propio y ajuste las URL de sus dos forks.
4. Lance el flujo desde la pestaña Actions. El resultado es un `boot.img` de TWRP (en enchilada el recovery va dentro de boot).

### Con WSL2 o Linux

- Ubuntu 22.04 o 24.04, unos 16 GB de RAM y 60-80 GB libres. Compile dentro del disco ext4 de WSL, nunca en `/mnt/d`.
- `repo init --depth=1 -u https://github.com/minimal-manifest-twrp/platform_manifest_twrp_aosp.git -b twrp-12.1`
- Añada un `.repo/local_manifests/accesible.xml` que sustituya `bootable/recovery` por su fork y añada el árbol del dispositivo.
- `repo sync`, `export ALLOW_MISSING_DEPENDENCIES=true; . build/envsetup.sh; lunch twrp_enchilada-eng; mka bootimage`.

## Cómo se usaría

Nunca se instala de forma permanente: se arranca con `fastboot boot` desde el PC (ruta «automatizada» del instalador, o el panel del recovery). Así no puede dejar el teléfono sin arrancar por un fstab equivocado, y la ROM instalada conserva su propio recovery.

## Plan de pruebas

1. Sin parches: arrancar la 3.7.0 oficial con `fastboot boot`; comprobar `adb shell twrp get tw_version`, la vibración por sysfs y que `twrp wipe cache` devuelve 0 aunque falle (prueba del fallo).
2. Con parches: cada orden con `adb shell 'twrp …; echo $?'`; `twrp api`; `twrp wipe media`; un formato fallido debe devolver 1.
3. Cifrado: con LineageOS 22.2 y con 23.2 o 24 y un PIN, `twrp decrypt <PIN>` y listar `/data/media/0`.
4. Flujo completo desde el instalador en modo «automatizado», con NVDA.
5. Medir los tiempos de respuesta de la FIFO y ajustar los tiempos máximos del instalador.

## Esfuerzo estimado

- Fase A (instalador con el TWRP actual, registro y vibración): hecha en Instalador Android Accesible.
- Fase B (árbol con fstab v2 y compilación en Actions): 2-5 días, riesgo alto en el descifrado.
- Fase C (parches de este directorio): escritos; faltan compilación y pruebas, 2-4 días.
- Fase D (página de tema accesible con teclas y vibraciones): 3-7 días, opcional.

## Regenerar los parches

```
python twrp_accesible/generar_parches.py <clon de android_bootable_recovery en android-12.1>
```

El script avisa si el código de partida no coincide.
