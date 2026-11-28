"""Paquete «Primer arranque accesible»: ZIP instalable desde el recovery.

Lo genera la aplicación en el momento (no se descarga nada de terceros) y se
instala por sideload después de la ROM y de las GApps. Hace tres cosas, cada
una opcional:

1. Idioma por defecto: sustituye ``ro.product.locale`` (que la ROM fija al
   compilar, normalmente ``en-US``) por el elegido, por ejemplo ``es-ES``.
   Android lo usa en el primer arranque si no hay ``persist.sys.locale``.
2. Depuración USB autorizada SOLO para este PC: copia la clave pública de la
   aplicación a ``/adb_keys`` (adbd la lee además de
   ``/data/misc/adb/adb_keys``) y pone ``persist.sys.usb.config=mtp,adb`` como
   valor por defecto. Así la aplicación puede activar TalkBack y la voz en el
   primer arranque sin que nadie toque la pantalla. Después ofrece desactivar
   la depuración.
3. Autorización también dentro del recovery actual: copia la clave a
   ``/adb_keys`` del ramdisk del recovery (en memoria) para que el PC pueda
   leer el registro de instalación y reiniciar sin más botones.

Decisiones de seguridad: solo se autoriza la clave de esta instalación de la
aplicación; ``ro.adb.secure`` NO se toca (sigue pidiendo autorización a
cualquier otro PC). Una actualización OTA del sistema elimina estos cambios.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

PATRON_IDIOMA = re.compile(r"^[a-z]{2,3}(-[A-Z]{2})?$")
PATRON_CLAVE = re.compile(r"^[A-Za-z0-9+/=]+$")

UPDATER_SCRIPT = "# Paquete generado por Instalador Android Accesible. La lógica está en update-binary.\n"

# Script del recovery. Se escribe con LF: lo ejecuta el shell del teléfono.
# Variables sustituidas: @@IDIOMA@@, @@ADB@@ (1/0), @@CLAVE@@.
PLANTILLA_UPDATE_BINARY = r"""#!/system/bin/sh
# Primer arranque accesible - Instalador Android Accesible
OUTFD="/proc/self/fd/$2"
ZIPFILE="$3"
IDIOMA="@@IDIOMA@@"
ADB="@@ADB@@"
CLAVE="@@CLAVE@@"

ui_print() {
  echo "ui_print $1" > "$OUTFD"
  echo "ui_print" > "$OUTFD"
}
fallar() {
  ui_print "ERROR: $1"
  umount /mnt/iaa_system 2>/dev/null
  exit 1
}

ui_print "Primer arranque accesible"
SLOT="$(getprop ro.boot.slot_suffix)"
BLOQUE=""
for candidato in /dev/block/mapper/system$SLOT /dev/block/bootdevice/by-name/system$SLOT /dev/block/by-name/system$SLOT; do
  if [ -e "$candidato" ]; then BLOQUE="$candidato"; break; fi
done
[ -n "$BLOQUE" ] || fallar "no se encuentra la particion system$SLOT"
ui_print "Particion de sistema: $BLOQUE"

mkdir -p /mnt/iaa_system
umount /mnt/iaa_system 2>/dev/null
blockdev --setrw "$BLOQUE" 2>/dev/null
if ! mount -o rw "$BLOQUE" /mnt/iaa_system && ! mount -t ext4 -o rw "$BLOQUE" /mnt/iaa_system; then
  # Sistemas de solo lectura (EROFS, ext4 deduplicado): no es un fallo de la
  # instalacion; el idioma y TalkBack se ponen despues con las teclas de volumen.
  ui_print "AVISO: el sistema de este telefono es de solo lectura; no se puede preparar el primer arranque."
  ui_print "TalkBack se activa manteniendo las dos teclas de volumen en el asistente."
  exit 0
fi

if [ -f /mnt/iaa_system/system/build.prop ]; then
  RAIZ=/mnt/iaa_system
  SISTEMA=/mnt/iaa_system/system
elif [ -f /mnt/iaa_system/build.prop ]; then
  RAIZ=""
  SISTEMA=/mnt/iaa_system
else
  fallar "system no tiene build.prop"
fi

# Sustituye una propiedad en todos los archivos que la definen; si no esta, la anade a build.prop.
poner_propiedad() {
  CLAVEP="$1"; VALOR="$2"; ENCONTRADA=0
  for f in "$SISTEMA/build.prop" "$SISTEMA/product/etc/build.prop" "$SISTEMA/system_ext/etc/build.prop" "$SISTEMA/etc/prop.default"; do
    if [ -f "$f" ] && grep -q "^$CLAVEP=" "$f"; then
      sed -i "s|^$CLAVEP=.*|$CLAVEP=$VALOR|" "$f" || fallar "no se pudo editar $f"
      ENCONTRADA=1
      ui_print "$CLAVEP=$VALOR en ${f#$SISTEMA}"
    fi
  done
  if [ "$ENCONTRADA" = "0" ]; then
    echo "$CLAVEP=$VALOR" >> "$SISTEMA/build.prop" || fallar "no se pudo escribir build.prop"
    ui_print "$CLAVEP=$VALOR anadida a build.prop"
  fi
}

if [ -n "$IDIOMA" ]; then
  poner_propiedad ro.product.locale "$IDIOMA"
fi

if [ "$ADB" = "1" ] && [ -n "$CLAVE" ]; then
  poner_propiedad persist.sys.usb.config "mtp,adb"
  # /adb_keys suele ser un enlace a /product/etc/security/adb_keys (comprobado en
  # LineageOS 22.2, OnePlus 6). Seguirlo desde el recovery apuntaria fuera del
  # sistema montado: se resuelve a mano dentro de $RAIZ.
  DESTINO_CLAVE=""
  if [ -n "$RAIZ" ]; then
    if [ -L "$RAIZ/adb_keys" ]; then
      ENLACE="$(readlink "$RAIZ/adb_keys")"
      for candidato in "$RAIZ/system$ENLACE" "$SISTEMA${ENLACE#/system}"; do
        if [ -d "$(dirname "$candidato")" ] && [ ! -L "$(dirname "$candidato")" ]; then DESTINO_CLAVE="$candidato"; break; fi
      done
      if [ -z "$DESTINO_CLAVE" ] && [ -d "$RAIZ/system/product/etc" ]; then
        mkdir -p "$RAIZ/system/product/etc/security" && DESTINO_CLAVE="$RAIZ/system/product/etc/security/adb_keys"
      fi
    else
      DESTINO_CLAVE="$RAIZ/adb_keys"
    fi
  elif [ -d "$SISTEMA/product/etc" ]; then
    mkdir -p "$SISTEMA/product/etc/security" && DESTINO_CLAVE="$SISTEMA/product/etc/security/adb_keys"
  fi
  if [ -n "$DESTINO_CLAVE" ] && echo "$CLAVE" > "$DESTINO_CLAVE"; then
    chmod 0644 "$DESTINO_CLAVE"
    chcon u:object_r:adb_keys_file:s0 "$DESTINO_CLAVE" 2>/dev/null
    ui_print "Clave del PC autorizada para el primer arranque (${DESTINO_CLAVE#$RAIZ})"
  else
    ui_print "AVISO: no se pudo autorizar el PC (product en otra particion o de solo lectura)."
    ui_print "TalkBack se activa manteniendo las dos teclas de volumen en el asistente."
  fi
  # Tambien en el recovery actual (en memoria): permite al PC leer el registro.
  echo "$CLAVE" >> /adb_keys 2>/dev/null && chmod 0644 /adb_keys 2>/dev/null
fi

sync
umount /mnt/iaa_system
ui_print "Listo"
exit 0
"""


@dataclass
class OpcionesPaquete:
	"""Qué debe hacer el paquete."""

	idioma: str = "es-ES"
	autorizar_pc: bool = True
	clave_publica: str | None = None


def solo_clave(clave_publica: str) -> str:
	"""Parte en base64 de ``adbkey.pub`` (sin el comentario «usuario@equipo»).

	El comentario puede llevar el nombre de usuario de Windows con espacios o
	caracteres raros; dentro de un script de shell no se quiere nada de eso.
	"""
	return clave_publica.strip().split()[0] if clave_publica.strip() else ""


def validar(opciones: OpcionesPaquete) -> None:
	"""Rechaza valores que pudieran inyectar órdenes en el script."""
	if opciones.idioma and not PATRON_IDIOMA.match(opciones.idioma):
		raise ValueError(f"Código de idioma no válido: {opciones.idioma!r}")
	if opciones.autorizar_pc:
		if not opciones.clave_publica:
			raise ValueError("Falta la clave pública del PC para autorizarlo.")
		if not PATRON_CLAVE.match(solo_clave(opciones.clave_publica)):
			raise ValueError("La clave pública no tiene el formato de adbkey.pub.")


def generar_script(opciones: OpcionesPaquete) -> str:
	validar(opciones)
	clave = f"{solo_clave(opciones.clave_publica or '')} instalador-accesible@pc" if opciones.autorizar_pc else ""
	return (
		PLANTILLA_UPDATE_BINARY.replace("@@IDIOMA@@", opciones.idioma or "")
		.replace("@@ADB@@", "1" if opciones.autorizar_pc else "0")
		.replace("@@CLAVE@@", clave)
	)


def generar_zip(opciones: OpcionesPaquete, destino: Path) -> Path:
	"""Escribe el ZIP instalable. Devuelve la ruta.

	El recovery avisará de que la firma no es la de la ROM (es lo esperado,
	igual que con cualquier complemento).
	"""
	script = generar_script(opciones)
	memoria = io.BytesIO()
	with zipfile.ZipFile(memoria, "w", compression=zipfile.ZIP_DEFLATED) as archivo:
		archivo.writestr("META-INF/com/google/android/update-binary", script.replace("\r\n", "\n"))
		archivo.writestr("META-INF/com/google/android/updater-script", UPDATER_SCRIPT)
		archivo.writestr(
			"LEEME.txt",
			"Paquete generado por Instalador Android Accesible.\n"
			f"Idioma por defecto: {opciones.idioma or 'sin cambios'}\n"
			f"Autoriza la depuracion USB para el PC que lo genero: {'si' if opciones.autorizar_pc else 'no'}\n",
		)
	destino.parent.mkdir(parents=True, exist_ok=True)
	destino.write_bytes(memoria.getvalue())
	return destino
