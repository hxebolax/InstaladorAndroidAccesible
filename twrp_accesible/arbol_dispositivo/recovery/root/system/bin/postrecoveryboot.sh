#!/system/bin/sh
# TWRP accesible: señales por vibración para una persona que no ve la pantalla.
#   - Tres pulsos cortos: TWRP ha arrancado y escucha órdenes.
#   - Un pulso largo: el registro acaba de escribir un error (línea «E:»).
# Sin probar en hardware.

VIBRADOR=/sys/class/leds/vibrator

vibrar() {
  [ -w "$VIBRADOR/duration" ] || return 0
  echo "$1" > "$VIBRADOR/duration"
  echo 1 > "$VIBRADOR/activate"
  sleep 1
}

(
  sleep 3
  vibrar 120; vibrar 120; vibrar 120
  REGISTRO=/tmp/recovery.log
  VISTOS=0
  while true; do
    if [ -f "$REGISTRO" ]; then
      ERRORES=$(grep -c '^E:' "$REGISTRO" 2>/dev/null)
      [ -z "$ERRORES" ] && ERRORES=0
      if [ "$ERRORES" -gt "$VISTOS" ]; then
        vibrar 900
        VISTOS=$ERRORES
      fi
    fi
    sleep 2
  done
) &

exit 0
