# Instrucciones para una IA que trabaje en este repositorio

Trabaje en español. Aplicación Python 3.15 + wxPython para Windows, accesible con lector de pantalla, portable (todo en `data/`) y compilada con cx_Freeze.

- Lea `README.md` (sección para quien programa) y `docs/desarrollo/`.
- La carpeta `adjuntos/` es material privado del autor (investigación, clones, claves): no se sube a Git ni se modifica sin permiso.
- Ninguna operación que escriba en un teléfono se habilita sin identidad comprobada, receta revisada y confirmación expresa. No convierta texto descargado en órdenes.
- Cada cambio de interfaz: etiqueta antes del control, `&` sin repetir en la misma ventana, ayuda Ctrl+H, foco inicial útil, nada de bloquear el hilo de la interfaz.
- Cadenas visibles con `_()`; constantes con `N_()`. Tras cambiarlas: `tools/extraer_cadenas.py`, `tools/actualizar_po.py` y traducir `data/locales/en`.
- Pruebas: `python -m pytest`. Ninguna prueba usa red ni teléfono real: use `app/motor/simulador.py`.
- No afirme que algo funciona en un teléfono real si no se ha probado.
