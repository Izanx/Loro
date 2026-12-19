# Registro de cambios

Cambios importantes de Loro. El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y el proyecto está en
pre-lanzamiento (0.x): los detalles pueden cambiar entre versiones. [English version](CHANGELOG.md).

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

[Sin publicar]: https://github.com/Izanx/Loro/compare/v0.8.3...HEAD
[0.8.3]: https://github.com/Izanx/Loro/compare/v0.8.2...v0.8.3
[0.8.2]: https://github.com/Izanx/Loro/compare/v0.8.1...v0.8.2
[0.8.1]: https://github.com/Izanx/Loro/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/Izanx/Loro/releases/tag/v0.8.0
