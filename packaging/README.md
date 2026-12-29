# Linux packages · Paquetes Linux

[Instalar en español](../README.md#inicio-rápido) · [Install in English](../README.en.md#start-on-linux)

Build from the repository root with Python 3.11+, dpkg and uv. No root privileges are needed. Start from a clean checkout so only one version is in `dist/`.

Desde una copia limpia del repositorio con Python 3.11+, dpkg y uv, ejecuta en la raíz sin privilegios de administrador.

```bash
export SOURCE_DATE_EPOCH="$(git log -1 --format=%ct)"
python3 packaging/deb.py
uv build --wheel
desktop-file-validate packaging/pocket-romtool.desktop
dpkg-deb --info dist/*.deb
dpkg-deb --contents dist/*.deb
(cd dist && sha256sum *.deb *.whl > SHA256SUMS)
```

The .deb uses Debian 13 packages, including the distribution's Paramiko 3.5.1. The wheel uses the PyPI versions in pyproject.toml and requires compatible Qt binaries. No services or post-install downloads. The .deb places the application in `/usr/share/pocket-romtool/`, launchers in `/usr/bin/`, a desktop entry in `/usr/share/applications/`, an icon in `/usr/share/icons/hicolor/scalable/apps/` and documentation in `/usr/share/doc/pocket-romtool/`.

El .deb utiliza las dependencias de Debian 13, incluido Paramiko 3.5.1. El wheel usa las versiones de PyPI de pyproject.toml y requiere binarios Qt compatibles. No se crean servicios ni se descargan archivos en scripts de instalación. Para ver todas las rutas usa `dpkg-deb --contents`.

## Isolated test · Prueba aislada

Run only in a disposable Debian container. The test creates a temporary user, runs the installed app under Xvfb, backs up and restores a synthetic slot over loopback SSH and removes the package. No device or host SSH configuration needed.

Ejecutar solo en un contenedor desechable. La prueba crea un usuario temporal, ejecuta la interfaz con Xvfb, copia y restaura un slot ficticio por SSH local y desinstala el paquete. No usa la consola ni el SSH del anfitrión.

```bash
docker run --rm -v "$PWD:/src:ro" debian:13-slim bash /src/packaging/test-debian.sh
```

## GitHub Releases

A push to main with the exact commit subject `Release vX.Y.Z`, a matching project version and `releases/vX.Y.Z.md` creates a prerelease after all tests pass. Use a fresh version each time. The workflow never replaces a published binary. Other changes only generate CI artifacts.

Para publicar una versión preliminar, usa una versión nueva en pyproject.toml, actualiza el lockfile, las notas en `releases/vX.Y.Z.md`, los enlaces y las instrucciones. El título exacto del commit en main debe ser `Release vX.Y.Z`. Solo se publica si pasan las pruebas. Los demás cambios generan artefactos de CI.
