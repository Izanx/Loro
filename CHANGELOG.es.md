# Registro de cambios

Cambios importantes de Loro. El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y el proyecto está en
pre-lanzamiento (0.x): los detalles pueden cambiar entre versiones. [English version](CHANGELOG.md).

## [Sin publicar]

## [0.8.5] - 2026-12-19

Se salta el número 0.8.4: los arreglos de su revisión crecieron hasta ser una versión mayor.

### Seguridad
- Un motor que corre dentro de un entorno aislado (Codex en `workspace-write`) ya no puede salir de él con `loro_project_action`:
  el dueño ve antes la orden, porque sale de archivos del proyecto que el agente puede editar.
- Los otros servidores MCP que instaló el dueño ya no se preaprueban con «preguntar primero» y no se cargan en los turnos que
  solo pueden leer.
- Abrir un proyecto ya no ejecuta órdenes plantadas en su `.git/config` o `.git/hooks` (filtros, controladores de fusión, ganchos,
  `gpg`, `ssh` y ayudantes de credenciales).
- Un dispositivo de solo lectura ya no puede leer ni descargar `.env`, claves ni certificados del proyecto (explorador, zip y
  búsqueda), y ningún dispositivo recibe `.git/config` por la vista de artefactos.
- Un dispositivo completo ya no puede apagar el aviso de «dispositivo nuevo»: eso es solo del dueño.
- Un alcance de emparejamiento desconocido («read-only») ya no se convierte en acceso completo: queda en solo lectura, y la web
  enseña el alcance concedido.
- Abrir una conversación desde un dispositivo de solo lectura ya no borra las marcas de «sin leer» del dueño.

### Corregido
- Android: una respuesta reconstruida tras una caída de conexión podía mostrar un párrafo dos veces, con la segunda copia cortada por la mitad: la foto periódica de la tarea reemplazaba el texto mientras la repetición aún añadía sus eventos encima.
- Android: abrir un APK desde el chat no hacía nada: se había quitado por error el permiso de instalar paquetes y Android no dejaba lanzar el instalador desde la app.
- Claude con subagentes en segundo plano: el turno enseña un paso «Esperando a los subagentes en segundo plano» con la cuenta de los
  que siguen, los subagentes que despierta `SendMessage` tienen su tarjeta con el informe que devuelven, y un mensaje de error de la
  API (límite del plan, sesión caducada) cierra el turno como error con su tarjeta de cuota, en vez de dejarlo abierto.
- Límites que Loro no reconocía: el «this request would exceed your available credits» de OpenCode ahora sale como límite de cuota,
  y un resultado de Antigravity con estado de error y algo de texto ya no se da por turno terminado.
- «Detener» mientras un turno aún se prepara ahora lo detiene (el motor hacía el turno entero). Igual en una orquestación antes de
  lanzar un ejecutor.
- Un mensaje de la cola que el cliente reenvió tras perder la respuesta ya no se ejecuta dos veces.
- Un reinicio ya no tira el trabajo sin confirmar de las copias de los ejecutores: se guarda como parche en `interrupted-tasks`.
- Windows: los ámbitos anidados de las tareas en paralelo ahora se solapan; las recetas de test, lint y build se ejecutan
  (`cmd.exe`, `gradlew.bat`, `python`); el servidor y lo que lanza corren en modo UTF-8 (tildes y emojis en diffs y pull requests).
- Menos fallos conocidos de las pruebas en Windows (de 88 a 40).
- Proyecto abierto en una subcarpeta de su repositorio: el trabajo en paralelo de los ejecutores ya no cuenta todo como fuera
  de su ámbito ni deja de integrarse.
- Los motores instalados con npm (Homebrew, nvm) ya se lanzan con su `node` cuando Loro arranca solo al iniciar sesión, y las
  versiones de nvm se ordenan por número.
- Linux: desactivar el arranque automático desde la propia app ya no apaga el servidor.
- Cortar `POST /chat/stream` mientras se prepara la copia ya no deja el proyecto ocupado hasta reiniciar.
- Una base SQLite dañada ya no deja sin copia cifrada a las demás; si `copies.json` no se puede leer ya no se pisa con una lista
  vacía; los avisos de turnos abandonados y de tareas programadas ya no se pierden con escrituras simultáneas.
- Windows: git, gh, npm y el resto de programas que lanza el servidor ya no abren una ventana de consola en cada turno.
- Windows: un lanzador `.cmd` (Antigravity u OpenCode instalados así) ya no recibe por línea de órdenes un texto que `cmd.exe`
  ejecutaría como órdenes; Loro lo rechaza con un aviso claro.
- Los instaladores (`install.sh`, `install.ps1`) instalan la última versión publicada, no la rama de desarrollo.
- Web: «Copiar» ya no enseña el check sin haber copiado cuando se abre por `http://IP:puerto` (tiene un respaldo y avisa si
  falla); textos que salían siempre en español (ficha de motor, seguridad, asistente de bienvenida, Git) ahora siguen el
  idioma; los bloques de código, el diff de un turno y Mermaid ya no tienen fondo negro fijo en los temas claros (y los
  diagramas se repintan al cambiar de tema); 9 combinaciones de colores de las paletas llegan ahora a contraste AA.
- Android: el aviso de conexión ya no toca el estado desde el hilo de red; tocar un aviso con la app cerrada abre su
  conversación cuando hay conexión; el texto compartido desde otra app ya no se pierde en el arranque en frío; los
  interruptores sin rótulo propio tienen nombre para TalkBack.
- Los textos de ayuda de las versiones (`git tag …`) ya no llevan números de versión de ejemplo antiguos.
- Los archivos de ajustes y de recetas guardados con marca de orden de bytes (Bloc de notas, PowerShell 5.1) se leen en vez de descartarse.
- «Adjuntar al chat» copia el archivo con permisos solo para ti; la raíz de una unidad de Windows ya no se puede abrir como proyecto.
- «Reiniciar motor» también termina los procesos hijos del motor, y un CLI que aún no ha escrito se detiene tras una caída.
- Los conflictos de fusión muestran sus tres versiones con los mismos finales de línea en Windows.
- Web: importar de Antigravity avisa de un error como error, la lista de actualizaciones traduce sus etiquetas, el menú del móvil
  recibe el foco y se cierra con Escape, y la zona de mensajes se anuncia como registro.
- Android: lo escrito en los diálogos de notas, nueva carpeta y checkpoints sobrevive al girar el móvil; un archivo de memorias
  o skills demasiado grande lo dice; la pérdida de conexión se avisa una sola vez; se traducen algunos textos.
- Web: las pestañas de herramientas se mueven con las flechas y la paleta de comandos anuncia sus opciones a los lectores de pantalla.
- Android: el terminal deja de sondear con la app en segundo plano y espacia los reintentos tras un fallo; cancelar un trabajo
  ya no muestra un error.
- Los textos de licencia de las fuentes (OFL, Apache-2.0, Ubuntu) van en `licenses/`; Dependabot vigila también el bundle del
  editor y la compilación de la versión fija PyInstaller.
- Un mensaje retenido por un cliente ya no detiene el resto de la cola: solo espera ese mensaje.
- Un `runs.sqlite3` dañado ya no impide arrancar el servidor: se guarda como `.unreadable` y empieza un diario nuevo.
- Web: una campana en la barra (y «Avisos recientes» en «Más») abre el historial de avisos con sus acciones.
- Android: el chat pinta citas, títulos `####` y listas anidadas como la web.
- La bandeja avisa cuando un reinicio interrumpió tareas delegadas y dónde se guardó su trabajo sin terminar.
- `SECURITY.es.md` documenta que los comandos del proyecto y la comprobación automática del orquestador ejecutan el código del propio proyecto.
- CI: las acciones de GitHub de los flujos van fijadas a un commit (Dependabot las mantiene al día); en Windows pasan varias pruebas que fallaban solo por su preparación y la lista de fallos conocidos es más corta.
- Android: mantener pulsado un mensaje para abrir sus acciones tarda ahora el doble que la pulsación larga del sistema y se cancela si mueves el dedo o arrastras un asa de selección, así que se puede seleccionar texto sin que salte el menú.
- Web: la campana de avisos y el foco del menú del móvil funcionan en un navegador real; el bloque de permisos de macOS ya no se ve en Linux y Windows; Android: el diálogo «Nueva carpeta» sobrevive al girar el móvil.
- Windows: toda la suite de pruebas del servidor pasa sin fallos conocidos. De paso: un ámbito de delegación como `/etc` también se rechaza en Windows (allí no es «absoluta», pero sale del proyecto); la carpeta de datos antigua recibe una unión (junction) cuando no se permiten enlaces simbólicos; el conector de ejemplo Eco funciona en todos los sistemas.

## [0.8.3] - 2026-12-19

### Añadido
- La app empaquetada (`Loro.app`, `Loro.exe`, `loro-api`) puede actualizarse sola desde la release en macOS, Windows y Linux: descarga
  el programa de su sistema, comprueba su SHA-256, cambia el programa (guarda el anterior hasta que arranque el nuevo y lo devuelve si
  algo falla) y se vuelve a abrir.
- `scripts/package_release.py` y el flujo `Release builds` construyen la app empaquetada en macOS (Apple Silicon e Intel), Windows y
  Linux (x64 y arm64) al publicar una release.
- Formularios de issues, plantilla de pull request y código de conducta.
- Un APK de Android firmado en cada release (`Loro-<versión>-foss.apk` con su `.sha256`) y firma de lanzamiento opcional desde un
  `keystore.properties` local (nunca en Git).
- Los ajustes del equipo (aptitud y capacidades) se aplican o se ignoran desde Actividad, en la web y en Android.
- El instalador da una pista cuando falla: sin red, sin permisos o espacio, un Python demasiado viejo (con su versión) o carpetas que
  no se pueden crear. En macOS, Linux y Windows.
- Documentación completa en inglés, con versión en español: manual de usuario, documento técnico, `SECURITY`, avisos de terceros,
  primeros pasos, resolución de problemas y arquitectura. El README trae un diagrama de arquitectura más completo y la huella medida
  del servidor.
- Dependabot y CodeQL.
- Capturas del README rehechas con la interfaz actual.

### Corregido
- La build de lanzamiento de Android fallaba en lint (`InvalidFragmentVersionForActivityResult`) porque otra librería traía un
  `androidx.fragment` antiguo.
- Bienvenida: tras aplicar la conexión, el servidor pasaba a HTTPS y el navegador mostraba «Unauthorized». Ya se abre con normalidad.
- Instalador: un puerto ocupado por otro programa ya no se toma por Loro en marcha, y desinstalar para el servidor.
- Windows: el icono de la bandeja se fija junto al reloj también en instalaciones con entorno virtual.
- Windows: detener un agente mata también sus procesos hijos, y los sockets se liberan tras un reinicio de conexión.
- Windows: la escritura atómica de archivos reintenta si otro hilo cambia el mismo archivo.
- Windows: rechazar cambios de Codex en archivos con saltos CRLF ya no duplica el retorno de carro.
- Windows: borrar una copia de trabajo quita sus uniones de directorio sin entrar en ellas.
- Una subida que pasa el límite ya no deja abierto su archivo temporal.
- Actividad cuenta de nuevo al abrirse, y los botones de una fila ya no se cruzan.
- El actualizador vuelve a arrancar con sus argumentos y sin el entorno de PyInstaller; `loro doctor` no muestra rutas ni correos.
- Android: en la hoja de editar un mensaje en cola, tocar la imagen del servidor la selecciona, para verla grande y quitarla.
- Android: «Compactar» solo sale en los motores que lo admiten.

## [0.8.2] - 2026-12-18

### Añadido
- Voz española natural y sin internet (DaveFX, de Piper) como extra de la voz local, usada por defecto en español. Si falta un extra de
  la voz local, Loro lo avisa y ofrece actualizar.
- Las órdenes para instalar Claude Code, Codex, OpenCode y Antigravity en Windows están en el README y en el manual.

### Corregido
- Windows: Loro no arrancaba solo al iniciar sesión (`pythonw.exe` no tiene consola y el servidor se paraba antes de poder escribir).
- Windows: `loro` escrito en una consola se paraba al cerrar la ventana. Ahora sigue en segundo plano (`--foreground` mantiene lo de antes).
- Windows: las herramientas de Loro se cortaban con «Connection closed» si una respuesta traía caracteres como `→` o `≤` (el puente
  habla ahora UTF-8 sea cual sea la codificación del sistema), y una llamada que falla ya no cierra el puente.
- Windows: el reinicio desde la bandeja se abortaba con conexiones abiertas; cientos de líneas inofensivas de `ConnectionResetError` ya
  no tapan los errores de verdad.
- Las copias de trabajo pueden compartir carpetas pesadas como `node_modules` en Windows sin permisos de administrador (se usa una
  unión de directorios cuando no se permite un enlace simbólico).
- Una conversación hecha en una copia que ya no existe sigue en el proyecto en vez de dar error.
- La web en el móvil: herramientas en tema claro, adjuntos largos, preguntas del orquestador, bienvenida, estado sin conexión y límite
  de intentos de acceso.

## [0.8.1] - 2026-12-17

### Corregido
- Si Loro se cierra mientras sigues la guía de bienvenida, lo dice con claridad en vez de mostrar «Failed to fetch».
- Primera versión a la que se llega desde la 0.8.0 con el botón de actualizar.

## [0.8.0] - 2026-12-17

Primera versión pública en pre-lanzamiento: el servidor puente, el cliente web y la app Android para manejar Claude Code, Codex,
Antigravity y OpenCode desde el móvil o el navegador, con un orquestador que reparte el trabajo entre agentes, memorias y skills
compartidas, voz e instaladores para macOS, Linux y Windows.

También en los primeros días: actualizar Loro desde sus ajustes, encontrar agentes instalados fuera del `PATH` del servidor (con la
orden de instalación de cada sistema), arreglos del instalador de Windows (un Python recién instalado, la versión de Python sin las
comillas que rompen PowerShell 5.1, los tipos de archivo de la web diga lo que diga el registro de Windows) y cómo desinstalar en los
tres sistemas.

[Sin publicar]: https://github.com/Izanx/Loro/compare/v0.8.5...HEAD
[0.8.5]: https://github.com/Izanx/Loro/compare/v0.8.3...v0.8.5
[0.8.3]: https://github.com/Izanx/Loro/compare/v0.8.2...v0.8.3
[0.8.2]: https://github.com/Izanx/Loro/compare/v0.8.1...v0.8.2
[0.8.1]: https://github.com/Izanx/Loro/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/Izanx/Loro/releases/tag/v0.8.0
