# Proveedores del catálogo

Formatos comprobados el 28-11-2026 con peticiones reales. Si un proveedor cambia, falla con `ProveedorNoDisponible` y la interfaz dice «no se pudo comprobar».

| Proveedor | Origen | Hash |
|---|---|---|
| LineageOS | `download.lineageos.org/api/v2/devices/<c>/builds` | SHA-256 de ZIP, boot, dtbo, vbmeta |
| LineageOS for microG | listado JSON de `download.lineage.microg.org/<c>/` | `.sha256sum` de cada archivo |
| /e/OS | `images.ecloud.global/api/v2/devices/<c>/downloads?type=community` | SHA-256 |
| crDroid | `raw.githubusercontent.com/crdroidandroid/android_vendor_crDroidOTA/<rama>/<c>.json` | SHA-256 del ZIP (boot sin hash) |
| DerpFest 17 | `data/catalogo/roms_manuales.json` | SHA-256 publicado (nombre discrepante) |
| TWRP | `dl.twrp.me/<c>/` (necesita `Referer`) | `.sha256` + firma OpenPGP |
| OrangeFox | `api.orangefox.download/v3/releases/?codename=<c>` | solo MD5 |
| MindTheGapps | API de publicaciones de GitHub `MindTheGapps/<ver>-<arq>` | `digest` SHA-256 |
| NikGApps | índice `nikgapps/nikgapps-packages` (GitHub) | SHA-256 en el manifiesto |
| LiteGApps | API de publicaciones de GitHub | `digest` SHA-256 |
| F-Droid | `f-droid.org/api/v1/packages/<pkg>` + hashes conocidos del índice | SHA-256 |
| Platform-Tools | `dl.google.com/android/repository/repository2-3.xml` | SHA-1 |
| Google USB Driver | `dl.google.com/android/repository/addon2-1.xml` | SHA-1 |

## Añadir un proveedor

1. Una función en `app/catalogo/proveedores/` que devuelva `OpcionRom`, `OpcionRecovery` o `PaqueteComplemento` con `Artefacto` y su hash publicado.
2. Llamarla desde `catalogo.consultar` dentro de `paso(...)`.
3. Una prueba con una respuesta real guardada en `tests/test_nucleo.py`.
4. Nunca ejecutar nada que venga en la respuesta: solo metadatos.
