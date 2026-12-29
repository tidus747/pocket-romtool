<div align="center">

# Pocket ROMtool

**Dos bibliotecas, una sola vista.** Compara las ROMs de tu PC y tu consola, completa las fichas de EmulationStation y elige qué copiar en cada sentido.

[Web interactiva](https://tidus747.github.io/pocket-romtool/) · [Probar la demo](#inicio-rápido) · [Conectar una R36](#conectar-una-r36) · [Terminal](#terminal) · [Contribuir](CONTRIBUTING.md) · [GPLv3](LICENSE)

![Pocket ROMtool en Linux con una colección de demostración y un conflicto sin resolver](docs/assets/library.png)

</div>

**0.1.0 · primera versión para Linux.** Escritorio Qt y CLI en español. R36 Plus es el primer objetivo de hardware. Las pruebas usan directorios temporales y OpenSSH local. Aún falta validar una R36 física. El soporte depende del firmware y del formato de la biblioteca.

**English** · A local-first EmulationStation manager for Linux. Compare a PC library with a mounted card or an SSH/SFTP handheld, preview additive transfers, verify files and curate artwork. Try `uv run pocket-romtool --demo`. Device reports and translations are welcome. [Contributor guide](CONTRIBUTING.md).

## Inicio rápido

Con Python 3.11 o posterior y [uv](https://docs.astral.sh/uv/) en el PC, desde una carpeta de proyectos:

```bash
git clone https://github.com/tidus747/pocket-romtool.git
cd pocket-romtool
uv run pocket-romtool --demo
```

La demo genera 14 títulos de ficción en un directorio temporal. Filtra **Solo PC**, selecciona *Black Orbit*, pulsa **Revisar copia** y comprueba la dirección. Después de copiar pulsa **Verificar**. *Echo Falls* tiene un conflicto intencionado. Al cerrar se descartan ambas bibliotecas de prueba. Los CSV que exportes a otra carpeta se conservan.

Para trabajar con tu colección ejecuta `uv run pocket-romtool`. También puedes usar un entorno virtual con `python3 -m venv .venv`, `.venv/bin/python -m pip install .` y `.venv/bin/pocket-romtool`. No hace falta instalar nada en la consola si ya ofrece SFTP. No ejecutes la aplicación como root.

## Conectar una R36

1. **Abrir carpeta PC** apunta a la carpeta que contiene `gba/`, `psx/`, `snes/` y las demás carpetas de sistema. Se recorre cada sistema y se lee su `gamelist.xml` si existe. Para comparar, usa nombres de sistema y rutas relativas coincidentes.
2. **SSH / SFTP** permite consultar el Linux en ejecución y elegir rutas de distintos montajes. Verifica primero la huella del servidor por un canal de confianza y conéctate una vez con `ssh usuario@equipo` en el PC. Se usa `~/.ssh/known_hosts`. Si cambia la clave, investiga el motivo. La aplicación rechaza claves desconocidas. Usa un agente, una clave privada o una contraseña para la sesión.
3. En **Conectar R36** introduce el host, usuario y puerto reales. **Diagnóstico SSH** consulta distribución, kernel, herramientas, modelo, montajes, resolución si está disponible y directorios candidatos. No instala ni reinicia servicios. Usa **…** para explorar por SFTP y selecciona la raíz de ROMs. Puedes indicar otra carpeta de recursos. Los perfiles se guardan al conectar. Para cambiar, desconecta y vuelve a conectar.
4. **SD o USB montado** funciona si el PC ve la biblioteca como directorio. Apaga la consola antes de extraer una tarjeta. Evita montar una partición simultáneamente en los dos equipos. Para una primera carga grande usaría lector de tarjetas. Para mantenimiento incremental usaría SSH. No se implementa MTP.
5. Antes de escribir, prueba en una copia de un solo sistema, comprueba el espacio disponible, cierra EmulationStation y evita ediciones concurrentes. Si el firmware no permite cerrar el frontend sin perder SSH, trabaja con la tarjeta desmontada de la consola. Al terminar, vuelve a abrir el frontend o expulsa la tarjeta desde el PC.

## Entender la vista

| Estado | Significado |
| --- | --- |
| Solo PC / Solo consola | Ruta presente en un lado. Sin el otro conectado se muestra solo la biblioteca abierta. |
| Por verificar | Misma ruta y tamaño. **Verificar** lee el contenido completo por ambos lados, también sobre Wi-Fi. |
| Igual | SHA-256 coincidente para todos los archivos de la ROM. Las fichas pueden diferir. |
| Conflicto | Cambia el contenido, el tamaño o el conjunto de pistas. Copia bloqueada. |
| Revisar | Lista XML incompatible o conjunto incompleto. Consulta **Diagnóstico XML**. |

**P** portada, **M** miniatura, **S** sinopsis, **N** nota. El selector de ficha prioriza PC o consola. Si solo existe en el otro lado se muestra ese origen, indicado encima de la ruta. Los filtros y la exportación usan la ficha visible. Las rutas de imagen rotas cuentan como faltantes. Se aceptan rutas relativas dentro del sistema. Los enlaces simbólicos, rutas absolutas y referencias externas requieren revisión. Los archivos ZIP y 7z se tratan como unidades. CUE, GDI y M3U sencillos en UTF-8 agrupan sus pistas. Los formatos admitidos están en [catalog.py](pocket/catalog.py).

**Revisar copia** actúa sobre las filas seleccionadas con Ctrl o Mayús y la dirección indicada debajo de la ficha. Revisa las rutas, el tamaño de las ROMs y los campos a añadir antes de confirmar. Las ROMs ya existentes se comparan por contenido antes de completar metadatos. No se borran ROMs ni se sincronizan partidas, favoritos o estadísticas. Las ediciones manuales de ficha sí pueden sustituir campos. Un dato en blanco se ignora.

## Portadas, sinopsis y notas

**Editar ficha y portada** permite elegir una imagen local o buscar por juego. Cada portada nueva genera una miniatura. La nota se introduce sobre 10 y se almacena entre 0 y 1. Los proveedores solo reciben consultas explícitas. Nunca se envían los bytes de la ROM.

* [Libretro Thumbnails](https://github.com/libretro-thumbnails/libretro-thumbnails) intenta la portada por nombre de archivo y sistema. Puede fallar si la edición o el nombre difieren. Envía el nombre de archivo sin extensión.
* [IGDB](https://api-docs.igdb.com/) usa `IGDB_CLIENT_ID` e `IGDB_TOKEN` de tu entorno. Usa tu propio cliente y token de aplicación vigente. Envía el título normalizado y la plataforma. Elige el resultado y revisa la portada, la nota de usuarios y la sinopsis disponible, normalmente en inglés. No guardes credenciales en el repositorio. Revisa las condiciones y atribución de cada fuente.
* Las búsquedas dependen de la cobertura de [providers.py](pocket/providers.py). No se redistribuyen ROMs comerciales ni arte de terceros en este proyecto.

## Imágenes y temas

Conecta el dispositivo y abre **Imágenes y temas**. Se buscan imágenes compatibles en `launchimages/`, `splash/`, `splashscreens/` y `themes/`, así como nombres concretos en la raíz elegida. Puedes verlas y previsualizar una sustitución recortada a las dimensiones originales. Selecciona solo recursos de usuario cuyo propósito conozcas. No elijas particiones de arranque, imágenes binarias del cargador ni carpetas de sistema como destino.

Una imagen de lanzamiento y el logo de arranque pueden ser distintos. El programa muestra los archivos encontrados, sin determinar cuál está activo. En algunas versiones de [ArkOS](https://github.com/christianhaitian/arkos/wiki/Frequently-Asked-Questions---RG351MP) existe `launchimages/loading.jpg`. Confirma la ruta en tu unidad. **Instalar tema local** copia una carpeta de confianza con `theme.xml` a un nombre nuevo bajo `themes/`. Para personalizar sin tocar el original, instala una copia con otro nombre y edita los recursos de esa copia. Actívala desde el menú de EmulationStation. Los archivos de audio de un tema se copian, su reproducción depende del frontend.

## Terminal

Desde la raíz del proyecto. Si ya activaste el entorno, puedes omitir `uv run`.

```bash
uv run romtool list ~/ROMs --system psx
uv run romtool audit ~/ROMs
uv run romtool export ~/ROMs --missing image --output faltan.csv
uv run romtool export ~/ROMs --format json --output biblioteca.json
uv run romtool export ~/ROMs --device /media/usuario/EASYROMS --verify --output comparativa.csv
uv run romtool duplicates ~/ROMs
uv run romtool compare ~/ROMs --device /media/usuario/EASYROMS --verify
uv run romtool sync ~/ROMs --device /media/usuario/EASYROMS --system gba
uv run romtool sync ~/ROMs --device /media/usuario/EASYROMS --pull --path 'gba/Ejemplo.gba'
uv run romtool enrich ~/ROMs --provider igdb --path 'gba/Ejemplo.gba'
uv run romtool probe --host equipo --user usuario
uv run romtool compare ~/ROMs --device /roms --host equipo --user usuario
uv run romtool backups ~/ROMs
uv run romtool --help
```

Sustituye las rutas por las verificadas en tu equipo. Con `--device`, solo ese extremo usa SSH. Sin él, `--host` convierte la raíz principal en remota. Añade `--password` para pedir la contraseña sin pasarla en argumentos. El listado se ordena alfabéticamente. Al exportar con ambas bibliotecas se añaden `sync_state`, `pc_missing` y `device_missing`. Cada fila conserva los datos del lado preferente, PC por defecto. El CSV protege frente a fórmulas, usa JSON para conservar los textos literales.

**Simulación por defecto** para `sync`, `enrich` y `restore`. Añade `--apply` tras revisar. Sin `--path`, sync selecciona todas las ROMs ausentes del ámbito, salvo las bloqueadas. Usa `--rom-only` para omitir fichas. Para completar una ficha ya presente en ambos lados indica la ruta de la ROM con `--path`. Enrich requiere `--pick N --apply` para elegir un resultado y solo escribe campos vacíos.

## Cambios y recuperación

* Nuevos archivos en la ruta relativa de cada ROM y en `SISTEMA/media/pocket/`. Las fichas se escriben en `SISTEMA/gamelist.xml`. El XML puede cambiar de formato. Los recursos editados se reemplazan en la ruta mostrada. Se verifica el archivo temporal antes del renombrado. Las sustituciones remotas requieren `posix-rename` de OpenSSH.
* Preferencias en la ubicación de configuración de Qt, normalmente `~/.config/pocket-romtool/profiles.json`. Copias de XML y recursos en `$XDG_STATE_HOME/pocket-romtool/backups/` o `~/.local/state/pocket-romtool/backups/` del PC. Conserva una copia independiente de la tarjeta.
* **Copias y restauración** muestra el historial de la raíz conectada. También puedes usar `uv run romtool restore ~/ROMs --id ID` y repetir con `--apply`. Solo se restaura si coincide el contenido esperado. Para un XML creado desde cero se retira esa lista. No se retiran medios ni ROMs añadidas. Para desactivar un tema, vuelve al previo en la consola.
* La escritura es por archivo, no por lote. Una desconexión puede dejar un subconjunto copiado, temporales o registros de intentos fallidos. Vuelve a analizar y verificar antes de reintentar. No hay resolución automática de conflictos, reanudación parcial ni equivalencias entre nombres regionales.

[Formato gamelist](https://github.com/AmberELEC/emulationstation/blob/main/GAMELISTS.md) · [Temas ArkOS](https://github.com/christianhaitian/arkos/wiki/Themes) · [Hoja de ruta](ROADMAP.md)
