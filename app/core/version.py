"""Nombre y versión de la aplicación: ÚNICA fuente de verdad.

``setup_cx.py`` la lee con una expresión regular (sin importar la
aplicación) y ``pyproject.toml`` debe coincidir; una prueba lo comprueba.
Para publicar una versión nueva solo se cambia ``APP_VERSION`` aquí.
"""

# Nombre visible: título de la ventana, «Acerca de», anuncios y registros.
NOMBRE_APLICACION = "Instalador Android Accesible"
# Identificador sin espacios: ejecutable, instancia única, carpeta de compilación.
ID_APLICACION = "InstaladorAndroidAccesible"
APP_VERSION = "1.0.4"
# Autoría y enlaces (Acerca de, «Invítame a un café», actualizaciones).
AUTOR = "Héctor J. Benítez Corredera"
ANIO_COPYRIGHT = "2026"
LICENCIA = "GPL v3 (Licencia Pública General de GNU, versión 3)"
URL_REPOSITORIO = "https://github.com/hxebolax/InstaladorAndroidAccesible"
URL_PUBLICACIONES = URL_REPOSITORIO + "/releases"
URL_MANIFIESTO_ACTUALIZACION = URL_PUBLICACIONES + "/latest/download/version.json"
URL_DONACION = "https://www.paypal.com/paypalme/hjbcdonaciones?country.x=ES&locale.x=es_ES"
