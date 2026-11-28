# TWRP accesible: añadir al final del BoardConfig.mk del árbol de enchilada.
# Sin probar en hardware: revise cada línea con el árbol de partida.

# Mensajes de TWRP en español (también los que llegan al PC por la FIFO).
TW_DEFAULT_LANGUAGE := es

# La pantalla no se apaga: una persona ciega no sabe si se ha bloqueado.
TW_NO_SCREEN_BLANK := true
TW_DEFAULT_BRIGHTNESS := 80

# Cifrado basado en archivos v2 (LineageOS 23.2 y 24 en enchilada).
TW_INCLUDE_CRYPTO := true
TW_INCLUDE_CRYPTO_FBE := true
TW_INCLUDE_FBE_METADATA_DECRYPT := true
TW_USE_FSCRYPT_POLICY := 2

# Herramientas que usa el instalador desde el PC.
TW_INCLUDE_REPACKTOOLS := true
TW_INCLUDE_RESETPROP := true
TW_INCLUDE_LPTOOLS := true

# Registro más detallado para diagnosticar desde el PC.
TWRP_INCLUDE_LOGCAT := true
TARGET_USES_LOGD := true
