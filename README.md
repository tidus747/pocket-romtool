<div align="center">

# Pocket ROMtool

**Dos bibliotecas, una sola vista.** Compara las ROMs de tu PC y tu consola, completa las fichas de EmulationStation y elige qué copiar en cada sentido.

[English guide](README.en.md) · [Web interactiva](https://tidus747.github.io/pocket-romtool/) · [Probar la demo](#inicio-rápido) · [Conectar una R36](#conectar-una-r36) · [Terminal](#terminal) · [Contribuir](CONTRIBUTING.md) · [GPLv3](LICENSE)

![Pocket ROMtool en Linux con una colección de demostración y un conflicto sin resolver](docs/assets/library.png)

</div>

**0.2.8 · Linux.** Escritorio Qt en español e inglés y CLI. Cambia de idioma con **EN / ES** o inicia con `--lang en`. La interfaz recuerda tu elección en `~/.config/pocket-romtool/language` salvo en la demo. R36 Plus es el primer objetivo de hardware. Las pruebas usan directorios temporales y OpenSSH local. Aún falta validar una R36 física. El soporte depende del firmware y del formato de la biblioteca.

**English** · A local-first EmulationStation manager for Linux. Compare a PC library with a mounted card or an SSH/SFTP handheld, preview additive transfers, verify files and curate artwork. Try `uv run pocket-romtool --demo`. See the [English instructions](README.en.md). Device reports and translations are welcome. [Contributor guide](CONTRIBUTING.md).

## Inicio rápido

### Debian 13

[Descargar .deb](https://github.com/tidus747/pocket-romtool/releases/download/v0.2.8/pocket-romtool_0.2.8-1_all.deb) · [SHA256SUMS](https://github.com/tidus747/pocket-romtool/releases/download/v0.2.8/SHA256SUMS) · [Notas de la versión](https://github.com/tidus747/pocket-romtool/releases/tag/v0.2.8)

Guarda ambos archivos en una misma carpeta del PC. Desde esa carpeta ejecuta primero la comprobación. Continúa solo si indica que el .deb es correcto.

```bash
sha256sum --ignore-missing --check SHA256SUMS
sudo apt install ./pocket-romtool_0.2.8-1_all.deb
pocket-romtool --demo
```

Si tienes la 0.2.7, cierra la aplicación e instala encima el nuevo .deb con el mismo comando. APT conserva los datos de usuario. Para volver a la versión previa, instala el [paquete anterior](https://github.com/tidus747/pocket-romtool/releases/tag/v0.2.7) con `sudo apt install --allow-downgrades ./pocket-romtool_0.2.7-1_all.deb`.

APT instala las dependencias del sistema. Abre **Pocket ROMtool** desde el menú de juegos o ejecuta `pocket-romtool` como usuario normal. El lanzador incluye una acción para la demo. Para escuchar audio en el PC puedes instalar `ffmpeg`. Con `sudo apt remove pocket-romtool` se desinstala la aplicación y se conservan los perfiles y copias de usuario.

### Otros escritorios Linux

Descarga el [paquete Python](https://github.com/tidus747/pocket-romtool/releases/download/v0.2.8/pocket_romtool-0.2.8-py3-none-any.whl) y usa [uv](https://docs.astral.sh/uv/) con Python 3.11 o posterior y un entorno gráfico compatible con Qt. La primera ejecución descarga las dependencias desde PyPI. No requiere permisos de administrador.

```bash
uvx --from ./pocket_romtool-0.2.8-py3-none-any.whl pocket-romtool --demo
```

[Crear los paquetes](packaging/README.md)

### Desde el código fuente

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
2. **SSH / SFTP** admite agente, clave privada o contraseña de sesión. Puedes conectar, explorar o ejecutar **Diagnóstico SSH** directamente. Si el equipo y puerto son nuevos, la app muestra el algoritmo y la huella SHA-256 antes de enviar credenciales. Contrástala por otra vía de confianza y acepta solo si coincide. Cancelar no guarda nada. La app consulta `~/.ssh/known_hosts` sin modificarlo. Las claves que apruebas se guardan en `$XDG_CONFIG_HOME/pocket-romtool/known_hosts` (por defecto `~/.config/pocket-romtool/known_hosts`). Si cambia la clave, la conexión se bloquea. Comprueba el equipo, su IP y si has reinstalado el firmware antes de revisar la entrada. La CLI requiere una clave conocida.
3. En **Conectar R36** introduce equipo, puerto y usuario. **Diagnóstico SSH** muestra los montajes y las carpetas candidatas. Con **…** elige la raíz **ROMs · SD 1** y, si usas dos tarjetas, **ROMs · SD 2**. Por ejemplo, `/roms` y `/roms2` solo si coinciden con tus montajes. Deben ser carpetas distintas sin anidar. El campo **Recursos** es independiente y opcional. Se conservan los perfiles antiguos y se guarda la segunda ruta al conectar. Si falta una de las tarjetas, deja su campo vacío y usa la que esté disponible como primera raíz.
4. **SD o USB montado** funciona si el PC ve la biblioteca como directorio. Apaga la consola antes de extraer una tarjeta. Evita montar una partición simultáneamente en los dos equipos. Para una primera carga grande usaría lector de tarjetas. Para mantenimiento incremental usaría SSH. No se implementa MTP.
5. Antes de escribir, prueba en una copia de un solo sistema, comprueba el espacio disponible, cierra EmulationStation y evita ediciones concurrentes. Si el firmware no permite cerrar el frontend sin perder SSH, trabaja con la tarjeta desmontada de la consola. Al terminar, vuelve a abrir el frontend o expulsa la tarjeta desde el PC.

### Identificar varias consolas

1. Conecta una consola con sus dos raíces de ROMs, por ejemplo `/roms` y `/roms2`. Comprueba qué tarjetas tienes montadas. La detección inicial solo lee. Si no registras la consola, se mantiene el historial anterior por ruta y transporte.
2. Pulsa **Identificar consola → Registrar consola**. Dale un nombre como *R36 Plus azul*. Revisa las rutas antes de confirmar. Se crea `.pocket-romtool-id.json` en la raíz de ROMs de cada tarjeta. Contiene una versión, un UUID común y un UUID distinto por tarjeta. El nombre se queda en el PC. No se toca la partición de arranque.
3. Al conectar esa misma consola por otro transporte, selecciona **Recuperar → ＋ Nueva conexión** y configura las rutas de ese transporte. El identificador se lee automáticamente. Si conectas solo la segunda tarjeta, conserva su historial aunque la elijas en la primera casilla. Para añadir una tarjeta nueva, conecta una ya registrada junto a ella y confirma la vinculación.
4. Para cambiar de consola, desconecta la actual y usa **＋ Nueva conexión** con otro perfil. El botón lateral con el nombre y el ID abre **Consolas**. Desde ahí puedes cambiar el nombre o consultar **Ver sin conexión** para cada biblioteca guardada. Se mantiene una conexión activa a la vez.

El identificador pertenece al conjunto de tarjetas. Si las mueves a otra carcasa o clonas una SD, también mueves o copias su identidad. No autentica el equipo ni reemplaza la comprobación de la clave SSH. Se rechazan marcadores inválidos, dos copias con el mismo ID de tarjeta y parejas de distintas consolas. Tras un registro interrumpido, vuelve a conectar las mismas tarjetas y comprueba la vinculación pendiente.

Los perfiles y nombres están en `~/.config/pocket-romtool/profiles.json`. El índice SQLite y las copias nuevas usan la identidad de cada tarjeta. Las copias anteriores al registro conservan su ubicación por ruta y transporte. Para consultarlas usa la ruta y el transporte originales con `--legacy-history` en `save-history` o `backups`. También se admite en `save-restore` y `restore`. Comprueba el origen de cada copia antes de restaurar, especialmente si reutilizaste el mismo montaje para varias SD.

```bash
romtool identify /media/usuario/ROMS --root2 /media/usuario/ROMS2
romtool identify /roms --root2 /roms2 --host nombre-consola --user usuario
romtool save-history /media/usuario/ROMS --legacy-history
```

Solo `identify --apply` crea marcadores desde la terminal. Para deshacer el registro, desconecta la consola y guarda los archivos de identidad de cada raíz en carpetas separadas del PC. Retíralos de las raíces y abre un perfil nuevo. Puedes restaurarlos en sus ubicaciones originales para recuperar la asociación. No borres la base de datos ni las copias.

### Informe de compatibilidad

En **Consolas → Compatibilidad** se comprueban las carpetas de temas, música, imágenes, menús y ajustes. Por SSH también se consultan las utilidades Wi-Fi disponibles. Marca únicamente lo que hayas comprobado en el hardware y añade el modelo y el firmware si los conoces. El JSON se guarda en el PC. No incluye automáticamente ID, direcciones, nombres de usuario, rutas ni juegos. Revisa los campos que hayas escrito antes de compartirlo.

### Biblioteca local y modo sin conexión

La primera lectura de cada sistema construye el índice SQLite del PC y de las tarjetas. Al volver a abrir la aplicación, o al desconectar la R36, puedes buscar, filtrar y exportar la última colección guardada. El aviso de solo lectura indica la fecha de la lectura más antigua de la selección. Los resultados SHA-256 no se mantienen como verificados entre sesiones.

- **Conectar R36** abre de nuevo las tarjetas. **Abrir PC** vuelve a leer solo la carpeta local. La edición y las copias requieren una biblioteca abierta en directo.
- **Actualizar** comprueba nombres, tipos, tamaños y fechas dentro de los sistemas seleccionados. Con SSH y Python, Linux calcula el resumen de cada sistema en la consola. En SFTP se usan los listados de directorio. Se reconstruyen las fichas de los sistemas que han cambiado. El resto se recupera de SQLite. Un análisis parcial conserva los sistemas excluidos.
- **Verificar** fuerza una lectura completa de la selección y compara con SHA-256 los archivos coincidentes en ambos equipos. Úsalo si una herramienta externa ha conservado el tamaño y las fechas, o si la tarjeta registra tiempos con poca precisión. Antes de preparar una copia con datos reutilizados se vuelven a leer los sistemas implicados.
- El escritorio guarda las fichas, las rutas y hasta 128 vistas previas recientes de hasta 1 MiB cada una en `$XDG_STATE_HOME/pocket-romtool/library.sqlite3`. La ruta predeterminada es `~/.local/state/pocket-romtool/library.sqlite3`. Las ROMs, partidas y credenciales SSH quedan fuera de esta base. El modo demo y los comandos de terminal funcionan aparte.

Para reconstruir el índice desde cero, cierra la aplicación y cambia de nombre solo `library.sqlite3` y los archivos auxiliares del mismo nombre si existen. Conserva los originales para poder volver atrás. Abre la biblioteca y conecta de nuevo las tarjetas. Las copias de seguridad se guardan por separado.

### Guardar una ficha

El diálogo identifica la lectura del XML, la preparación de las imágenes, la copia local, la escritura temporal, la verificación y el reemplazo. Se admiten tildes, emojis, `&` y `<`. Si el texto contiene un carácter prohibido en XML, corrige el campo y la posición indicados. Ante un corte de red, actualiza la biblioteca para comprobar el resultado antes de reintentar. Cierra EmulationStation antes de editar. El límite de cada `gamelist.xml` es 24 MiB.

### Elegir sistemas

En **Conectar R36 → Sistemas**, escribe `psx` o varios nombres de carpeta separados por comas, por ejemplo `psx, gba`. Respeta las mayúsculas de las carpetas. Con las rutas configuradas, pulsa **Elegir…** para ver las carpetas del primer nivel del PC y de las tarjetas. Marca las que quieras y pulsa **Usar selección**. El campo vacío incluye todos los sistemas.

La selección se guarda en el perfil y se aplica antes de recorrer los juegos del PC y de cada SD. También limita **Actualizar**, **Verificar**, la comparación, la exportación y la lectura posterior a una copia. Para copiar, elige la SD de destino, selecciona los juegos y pulsa **Revisar copia**. Los sistemas excluidos quedan fuera de la comparación.

Cambia la selección desde **Sistemas** en el panel izquierdo. Los botones inferiores de cada sistema filtran los títulos ya cargados. Para recuperar la colección completa, abre **Sistemas** y pulsa **Todos**. Si un análisis ya está en marcha, pulsa **Elegir sistemas…** en el progreso. La app espera al siguiente punto de cancelación, descarta el resultado parcial y abre el selector.

En **Partidas y slots**, desmarca **Solo carpetas seleccionadas** para buscar también en rutas compartidas como `saves/`. **Otra carpeta** siempre se lee completa. El historial de copias se conserva.

Para iniciar la interfaz con una selección temporal, ejecuta `pocket-romtool --system psx`. Puedes repetir `--system` para incluir más carpetas.

### Rendimiento por SSH

La barra de estado indica el tiempo de lectura y el método usado. Pasa el puntero por encima para comprobar cada tarjeta. Con **SSH + Python**, la consola recorre los directorios y envía el índice y los metadatos por lotes. Al verificar, calcula SHA-256 en la propia tarjeta. La velocidad depende también de la CPU y la microSD.

Se ejecuta un programa de solo lectura por SSH con Python 3.7 o posterior, sin instalar archivos ni servicios. Si el firmware no lo permite, la aplicación recurre a **SFTP**. Las transferencias y escrituras siguen usando SFTP. Para comparar, cierra la aplicación, ejecuta `POCKET_ROMTOOL_SFTP_ONLY=1 pocket-romtool` y conecta las mismas tarjetas. Inicia de nuevo de forma normal para recuperar la selección automática.

Puedes editar la ficha mientras se descarga la portada. Las últimas 32 vistas previas se conservan en memoria hasta actualizar la biblioteca. Al guardar se actualiza la ficha sin releer las dos tarjetas. Si otra aplicación ha cambiado `gamelist.xml`, actualiza la biblioteca y revisa la ficha antes de repetir la edición.

### Dos tarjetas y progreso

**Ambas tarjetas** reúne las rutas de los dos índices. La columna SD y el campo `device_card` de CSV/JSON indican el origen. Una misma ruta en ambas aparece una sola vez, marcada **1+2 · Revisar**. Selecciona **SD 1** o **SD 2** en el panel izquierdo para comparar cada copia, sincronizar o editar fichas. Para personalizar la consola puedes mantener la vista conjunta. Cambiar de vista reutiliza el último análisis. Pulsa **Actualizar** tras modificar archivos fuera de la aplicación. En **Partidas y slots**, el selector distingue los dos orígenes y sus historiales. La terminal trabaja con una raíz por ejecución.

Durante el análisis verás la ruta, el sistema actual, un contador de ROMs y el tiempo transcurrido. La barra indica actividad. Tras cinco segundos sin cambios aparece el tiempo desde la última actualización. **Cancelar lectura** espera a que termine la operación en curso y descarta el análisis parcial. Pulsa **Actualizar** para repetirlo.

## Juegos multidisco

Una lista M3U indica qué archivos abrir y en qué orden. Pocket ROMtool conserva una ficha por lista. El contador **3/4 discos** indica que tres de las cuatro entradas están completas. En **Ver discos** puedes revisar la ruta, la tarjeta y el tamaño de cada disco y desplegar las pistas de los CUE o GDI. El asterisco identifica un origen con discos sueltos que comparten ruta relativa con la lista. La presencia se comprueba por archivo. Usa **Verificar** para comparar el contenido entre bibliotecas.

- Selecciona **Listas M3U** o **Discos pendientes** en el filtro de datos. Busca también por archivo de disco o pista. Para probarlo sin consola, abre `pocket-romtool --demo` y busca **Nova Strike**.
- Se admiten M3U y M3U8 en UTF-8, comentarios, subcarpetas y directorios como `.hidden` y `.discs`. Las referencias deben quedar dentro del mismo sistema y la misma raíz. Una ruta absoluta dentro de esa raíz se muestra para revisión y bloquea la copia de la lista. Los enlaces y las referencias externas no se siguen.
- Al comparar, un CHD o CUE suelto se reconoce también dentro de una lista de la otra biblioteca si coincide la ruta relativa. El propio M3U puede existir solo en un lado. Los discos existentes se reutilizan tras verificar SHA-256. Se copian primero pistas y discos, y la lista al final. Los conjuntos incompletos y los conflictos quedan bloqueados. No se crean listas a partir de nombres parecidos.
- Tras actualizar la aplicación, conecta la consola y pulsa **Actualizar** en el sistema elegido para renovar el índice anterior. El detalle queda disponible sin conexión.

El CSV general añade `disc_count`, `discs_present`, `disc_paths` y `missing_files`. Para obtener una fila por entrada de la lista, usa uno de estos comandos sobre tu raíz de ROMs.

```bash
romtool discs ~/ROMs --system psx --output discos.csv
romtool discs ~/ROMs --system psx --format json --output discos.json
```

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

## Partidas y slots

El panel muestra el origen, la ruta, el tiempo transcurrido y cuántas carpetas, archivos y partidas ha encontrado. El contador abarca toda la raíz, incluso al abrir un juego concreto. Después comprueba el historial de copias del PC. Tras cinco segundos sin novedades se indica cuánto tiempo lleva esperando. **Cancelar lectura** descarta los resultados parciales en el siguiente punto de control. Una operación de red en curso puede tardar en responder. Pulsa **Actualizar** para repetir la lectura sin cerrar el panel. Las copias verificadas actualizan el historial local sin volver a recorrer la tarjeta.

Abre **Partidas del juego** en una ficha o **Partidas y slots** para explorar toda la colección. Selecciona PC o R36. El filtro por juego usa la ruta exacta o un nombre de archivo sin extensión que sea único. Si dos juegos comparten nombre y la asociación es ambigua, pulsa **Ver todos**. No se asignará una partida al azar.

![Vista de partidas con el slot 3 y su captura](docs/assets/saves.png)

1. Cierra el juego desde el emulador para que termine de escribir. Comprueba el origen y la ruta. **Otra carpeta** permite abrir un directorio diferente en ese extremo, por ejemplo si RetroArch separa los estados de los guardados.
2. Elige una fila y pulsa **Ver captura** si existe un PNG asociado. Usa **Copiar selección** o **Copiar visibles**. Este último respeta el filtro. Cada archivo se vuelve a leer y se compara por SHA-256. No hay deduplicación ni purga automática. Revisa el espacio libre.
3. En **Versiones locales** comprueba fecha UTC, nombre y huella. Selecciona una versión y pulsa **Exportar copia** para obtener los archivos sin convertir, o **Restaurar versión** para devolverlos a su ruta original en la raíz abierta. Al abrir el panel sin filas seleccionadas se muestran también copias de archivos que ya no están. Reabre el mismo origen para ver su historial.
4. Si el destino existe, se crea una versión de recuperación antes de reemplazarlo. Para deshacer, restaura esa versión. Si faltaba, no hay una versión previa. Los archivos se publican de uno en uno. Si se interrumpe la restauración, comprueba el estado y su captura antes de volver a jugar.

| Tipo | Nombres reconocidos |
| --- | --- |
| Progreso del juego, reloj y tarjetas | `.srm`, `.sav`, `.rtc`, `.psrm`, `.mcr`, `.mcd`, `.sra`, `.eep`, `.fla`, `.dsv` |
| Estados | `.state` (0), `.state1`, `.state2` y demás índices, `.state.auto` |
| Vista previa opcional | Nombre del estado seguido de `.png`, por ejemplo `Juego.state3.png` |

Las extensiones identifican candidatos, sin validar internamente el formato. No se mezclan slots, no se convierten tarjetas ni se presume compatibilidad entre núcleos o builds. Mantén juntos los archivos de memoria y reloj cuando el juego use ambos. Para estados conserva la misma ROM, núcleo y versión. Las carpetas completas de emuladores independientes como PPSSPP quedan fuera de esta detección.

**R36 Plus**. [plumOS](https://github.com/game-de-it/plumOS-R36Plus/blob/main/README_EN.md) documenta guardados y estados de RetroArch junto a las ROMs. La [configuración de RetroArch](https://github.com/libretro/RetroArch/blob/master/retroarch.cfg) permite otras ubicaciones. **Diagnóstico SSH** muestra los ajustes que encuentre, incluidos `savefile_directory` y `savestate_directory`. Los ajustes por juego pueden prevalecer. Confirma la ruta creando un slot de prueba y revisando su fecha.

Las copias están en `$XDG_STATE_HOME/pocket-romtool/saves/` o `~/.local/state/pocket-romtool/saves/`, agrupadas por origen, con un manifiesto JSON por versión. En SD el origen se identifica por ruta de montaje. Comprueba que sea la tarjeta correcta si reutilizas el lector. En SFTP se usa la identidad del servidor, el usuario y la ruta. La sincronización de ROMs continúa separada.

```bash
uv run romtool saves ~/ROMs
uv run romtool save-backup ~/ROMs --path 'gba/Ejemplo.state3'
uv run romtool save-backup ~/ROMs --path 'gba/Ejemplo.state3' --apply
uv run romtool save-history ~/ROMs
uv run romtool save-restore ~/ROMs --id ID
uv run romtool saves /roms --host equipo --user usuario
```

Sin `--path`, **save-backup** incluye todas las partidas de la raíz elegida. Con **save-restore**, comprueba el manifiesto y añade `--apply` para escribir. No uses la carpeta de copias como raíz de la biblioteca.

## Pocket Tools

La instalación se inicia desde **Pocket Tools**. Selecciona un script incluido o un `.sh` local de confianza. Revisa el texto completo y el destino antes de confirmar. Se añade solo un archivo nuevo con permiso de ejecución. La aplicación no lo lanza ni instala servicios. En tarjetas con permisos fijos, verifica las opciones de montaje. Si falla el cambio de permisos puede quedar un archivo copiado sin permiso de ejecución.

* **Pocket-Status.sh** muestra el kernel, espacio y herramientas disponibles.
* **Pocket-Network.sh** muestra la red. Con NetworkManager, `nmtui` y un terminal interactivo abre el selector de conexiones. Con ConnMan lista servicios. No guarda contraseñas ni cambia la red automáticamente. Si el lanzador no tiene terminal, usa el menú Wi-Fi nativo.
* **Pocket-Send-Saves.sh** envía archivos compatibles dentro de la raíz de ROMs al directorio `PocketSaves/FECHA-PID/` del usuario remoto. Requiere `rsync` en ambos equipos, cliente OpenSSH en la consola y servidor SSH en el PC. Crea antes `~/PocketSaves` en el PC y configura en la consola el alias SSH `pocket-pc` con un usuario de permisos limitados, autenticación sin interacción y huella verificada. Prueba desde la consola `ssh -o BatchMode=yes -o StrictHostKeyChecking=yes pocket-pc true`. El script no incluye credenciales ni borra archivos. Usa una carpeta nueva por ejecución y respeta archivos existentes. Este envío es independiente de los manifiestos de versiones. Abre la carpeta recibida con **Otra carpeta** para revisarla. La copia con verificación desde el PC es la opción recomendada.

**Menú**. En plumOS para R36 Plus se documenta `ports/` para scripts. Elige esa carpeta si existe y el frontend la reconoce. Otra opción es **toolings** y **Exportar menú**. Indica la ruta absoluta de la biblioteca vista desde la consola, incluso si tienes la tarjeta en el PC. Obtendrás un elemento `<system>` con el nombre Pocket Tools. Es para lanzadores compatibles con [el esquema clásico de EmulationStation](https://github.com/Aloshi/EmulationStation#configuring). Solo usa scripts POSIX sh en esa opción.

El fragmento no es un archivo de configuración completo. Antes de integrarlo, identifica el fichero activo y comprueba que admite sistemas de usuario. Con el frontend cerrado guarda el original e inserta el elemento dentro de `<systemList>` en una copia de usuario que preserve los demás sistemas. No sustituyas la configuración del fabricante por ese fragmento. Recarga el frontend y comprueba que los sistemas originales siguen visibles. Para revertir, vuelve a la configuración guardada y retira únicamente los scripts añadidos. Si tu firmware regenera la lista o no admite sistemas personalizados, utiliza el menú ya existente.

## Música y Piensa 3D

**Música del menú** usa la carpeta de música seleccionada. Para el audio de un tema concreto, abre **Imágenes y temas → Sonidos del tema**. La preescucha en el PC usa `ffplay` si está disponible. Añade MP3 u Ogg con nombres nuevos a una carpeta de música existente. Solo se reemplazan recursos de audio por otros de la misma extensión con confirmación y copia previa. También se permiten WAV existentes de temas. Para volver atrás, usa **Copias y restauración → R36**. Retira manualmente las pistas nuevas si ya no las quieres.

En [algunos perfiles ArkOS](https://github.com/christianhaitian/arkos/wiki/Frequently-Asked-Questions---RG351P) se usa `bgmusic/` y **Sound Settings → Frontend Music**. Confirma el ajuste en tu versión. La reproducción y las transiciones corresponden al propio frontend. No se fuerza la reproducción con un proceso residente.

**Imágenes y temas → Pack** admite la [plantilla Piensa 3D](packs/piensa3d/README.md). Carga los archivos de tu carpeta local. Revisa la previsualización y cada ruta indicada. El pack usa los destinos de imágenes y música por separado, incluso si están en tarjetas distintas. Las imágenes nuevas requieren una carpeta de lanzamiento compatible. Los originales de marca los aporta cada usuario.

## Imágenes y temas

1. Configura tus dos raíces de ROMs y deja **Recursos** y **Ajustes ES** vacíos para la detección automática. **Diagnóstico SSH** muestra directorios y enlaces. Al abrir **Imágenes y temas** se examinan las raíces y ubicaciones habituales sin recorrer las ROMs.
2. Pulsa **Ver rutas habituales**. Prueba `/roms/themes`, `/roms2/themes`, `/roms/bgmusic` o `/roms/music`. Las rutas dependen del firmware. Por ejemplo, [dArkOS](https://github.com/christianhaitian/dArkOS/blob/master/finishing_touches.sh) enlaza recursos de EmulationStation con carpetas de las tarjetas. Por SSH, la marca **ruta de ES** señala una carpeta encontrada desde EmulationStation. Si hay varias candidatas equivalentes, elige tú. **Guardar rutas** recuerda cada destino en el perfil local de `~/.config/pocket-romtool/profiles.json`.
3. Si faltan recursos, indica una raíz adicional en **Recursos**. Para los ajustes, indica en **Ajustes ES** la carpeta real de `es_settings.cfg`, por ejemplo `/home/ark/.emulationstation` o `/storage/.config/emulationstation`. Si montas las SD en el PC quizá necesites también la partición del sistema. Con una ruta manual de ajustes incorrecta se desactiva la activación.
4. **Instalar tema local** copia los archivos. **Tema configurado** muestra el valor guardado. Cierra EmulationStation para evitar que sobrescriba el archivo. Elige un tema instalado y pulsa **Activar tema**. Revisa las dos rutas y confirma. Si el mismo nombre existe en dos carpetas, el firmware elige qué copia usar. Usa nombres únicos.
5. Se necesita un `theme.xml` reconocible y un único ajuste de texto `ThemeSet` en XML UTF-8. Solo se sustituye el valor de ese atributo. Se guarda una copia local en `~/.local/state/pocket-romtool/backups/` y se verifica el resultado. **Deshacer cambio** permite volver al archivo anterior si sigue intacto. Si hay cambios externos, vuelve a leerlo. Inicia de nuevo EmulationStation para ver el resultado. La app no reinicia procesos ni confirma qué tema está en pantalla.

Puedes practicar con **Pocket Dark** y **Pocket Mint** en `pocket-romtool --demo`. Son ejemplos mínimos para probar el ajuste.

Conecta el dispositivo y abre **Imágenes y temas**. Se buscan imágenes compatibles en `launchimages/`, `splash/`, `splashscreens/` y `themes/`, así como nombres concretos en la raíz elegida. Puedes verlas y previsualizar una sustitución recortada a las dimensiones originales. Selecciona solo recursos de usuario cuyo propósito conozcas. No elijas particiones de arranque, imágenes binarias del cargador ni carpetas de sistema como destino.

Una imagen de lanzamiento y el logo de arranque pueden ser distintos. El programa muestra los archivos encontrados, sin determinar cuál está activo. En algunas versiones de [ArkOS](https://github.com/christianhaitian/arkos/wiki/Frequently-Asked-Questions---RG351MP) existe `launchimages/loading.jpg`. Confirma la ruta en tu unidad. **Instalar tema local** copia una carpeta de confianza con `theme.xml` a un nombre nuevo bajo `themes/`. Para personalizar sin tocar el original, instala una copia con otro nombre y edita los recursos de esa copia. Los archivos de audio de un tema se copian, su reproducción depende del frontend.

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
