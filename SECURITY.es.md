[English](SECURITY.md) | **Español**

# Seguridad de Loro

Loro deja controlar desde el móvil o el navegador a agentes que ejecutan cosas en tu ordenador. Este documento dice qué protege y qué no.

## La regla que importa

Quien tenga acceso completo puede pedir a un agente que lea, cambie, borre o ejecute cosas con tus permisos de usuario. Trata la clave y los dispositivos emparejados como el acceso a tu propio ordenador.

## Quién puede hacer qué

- **Dueño** (clave de acceso, o la web abierta desde el icono de Loro): todo, incluido emparejar, revocar, cambiar ajustes, ver el registro de seguridad y gestionar secretos.
- **Dispositivo completo** (emparejado por QR): conversar con los agentes y usar los proyectos. No cambia ajustes ni empareja a otros. La terminal remota está apagada salvo que la actives.
- **Dispositivo de solo lectura:** mirar, sin ejecutar ni cambiar.
- **Otro proceso de tu ordenador:** puede leer parte de la configuración en `/api/setup/*`, sin la clave. Para cambiar algo necesita ser el dueño. Un proceso que corra con tu mismo usuario y lea el disco puede obtener la clave de `config.json`: Loro no protege frente a eso.
- **Agente:** corre con tu usuario. Los permisos de cada motor y el techo del equipo del orquestador limitan lo que hace, pero no son un aislamiento del sistema.
- **Red local e internet:** necesitan la clave o el token de su dispositivo. Los intentos fallidos se limitan por dirección y en total.

## Conexión

- Es directa: no hay servidores intermedios de Loro.
- Con certificado propio, la app fija su huella y rechaza otro certificado o uno caducado.
- HTTP sin cifrar solo tiene sentido en este equipo, la red local o Tailscale. La app lo limita a esos casos; Android no permite expresarlo en su configuración de red.
- Con Tailscale puedes usar su certificado de Let's Encrypt. Un dominio propio con Let's Encrypt hay que obtenerlo por tu cuenta e indicarlo como certificado personalizado.
- Si publicas el servidor con un proxy o túnel, usa HTTPS y configura la dirección pública. El límite de intentos confía en las cabeceras de un proxy que corra en tu mismo equipo. Con un proxy o túnel delante, activa «Detrás de un proxy o un túnel» en la configuración: sin él, todo lo que llega por el proxy parece venir de este equipo y se salta las claves de las rutas de dueño. Con el ajuste, el panel de configuración y esas rutas piden la clave de acceso.
- Con un proxy inverso que no añade `X-Forwarded-For` (nginx lo hace solo si se lo pides con `proxy_set_header X-Forwarded-For $remote_addr;`), Loro vería a todos los visitantes como si estuvieran en este ordenador y les dejaría leer sin clave las páginas de `/setup` y sus registros. Si usas uno, añade esa cabecera y activa «Detrás de un proxy o un túnel». Cloudflare Tunnel y Tailscale Serve ya la añaden.

## Qué pueden hacer los agentes con las herramientas de Loro (MCP)

Loro ofrece a cada agente 24 herramientas `loro_*`. Las usa con tus permisos de usuario, así que cuentan como parte de lo que el agente puede hacer:

- Cada turno recibe un acceso propio, atado a su motor, conversación y proyecto. Vive en un archivo privado (0600 en macOS y Linux; en Windows lo protegen los permisos de tu carpeta de usuario) de la carpeta de datos, nunca en la línea de comandos, y desaparece al terminar el turno (como mucho a las 6 horas si el turno no avisa de su fin).
- En un turno en **modo plan** (solo lectura) no pueden escribir en Git ni publicar. Publicar (subir cambios, desplegar) solo se permite en turnos con permiso completo y fuera del modo seguro; con «aceptar ediciones» o en modo seguro, las herramientas te preguntan antes. `loro_git` rechaza archivos sensibles (`.env`, claves, temporales) y exige confirmación explícita para fusionar o subir.
- `loro_project_action` solo ejecuta las acciones que definiste para el proyecto (revisar, compilar, probar, publicar); desplegar exige confirmación explícita. `loro_send_file` sigue las mismas reglas de descarga que el servidor.
- Memorias, skills y equipos del orquestador que un agente propone quedan pendientes hasta que los apruebes. Las herramientas del orquestador solo las ve su agente principal, y las del equipo, sus ejecutores.
- Los comandos del proyecto (lint, test, build) y la comprobación automática del orquestador tras una delegación ejecutan el código del propio proyecto (`npm test`, `make`, `gradlew`, `python -m unittest`…) con tus permisos, y ese código puede escribir archivos. El modo plan los rechaza; en los demás es igual que ejecutarlos tú, así que no abras un repositorio en el que no confíes para que un agente lo pruebe. Riesgo aceptado (revisión 0.8.4).
- Puedes apagar cualquier herramienta para todos los agentes en Ajustes → MCP. Un servidor MCP de terceros se ejecuta con tus permisos: lee su análisis en «Descubrir» antes de instalarlo y revisa lo que pide.

## Actualizaciones de Loro

El botón **Actualizar ahora** (y la actualización automática, **apagada por defecto**) descarga la versión nueva del repositorio del proyecto en GitHub, la instala con `pip` en el entorno propio de Loro y reinicia el servidor. Eso significa ejecutar código que baja de ese repositorio: solo se usa una etiqueta de versión de la dirección configurada, por HTTPS y desde GitHub, y solo el dueño puede pedirlo. Si no te fías de recibir cambios sin revisarlos, deja la actualización automática apagada y actualiza a mano cuando hayas mirado qué cambia. La app empaquetada (`Loro.app`, `Loro.exe`, `loro-api`) descarga en su lugar el programa de su sistema de la release y comprueba su suma SHA-256 antes de tocar nada; esa suma viaja en la misma release, así que protege de una descarga rota, no de una cuenta comprometida. Guarda el programa anterior hasta que arranca el nuevo y lo devuelve si algo falla. No hay firma de las versiones: la confianza es la de la cuenta del repositorio.

## Qué sale de tu ordenador

Loro no tiene servidor propio, no envía telemetría ni estadísticas de uso y la web no carga nada de terceros (ni tipos de letra ni scripts de una CDN). Estas son las conexiones que el servidor puede hacer por su cuenta, y cuándo:

- **Buscar versiones nuevas:** al abrir Ajustes → Mantenimiento → Actualizaciones y, solo si activaste la actualización automática, cada pocas horas. Pide las etiquetas del repositorio del proyecto en GitHub (`git ls-remote`) y, para cada agente instalado, su última versión en GitHub (API de releases), Homebrew (`formulae.brew.sh`) o npm (`registry.npmjs.org`).
- **Actualizar Loro:** cuando lo pides (o, si lo activaste, con el servidor libre). Descarga de GitHub la etiqueta nueva, o en la app empaquetada el programa de tu sistema y su suma de comprobación de la release.
- **Voces:** las voces del sistema y las locales no usan red. Las voces en la nube (apagadas por defecto) envían a Microsoft el texto que se va a leer. Descargar los modelos de voz local baja archivos de GitHub (`k2-fsa/sherpa-onnx`) y de PyPI.
- **Descubrir skills y servidores MCP:** solo cuando buscas en Conocimiento → Descubrir. Consulta la búsqueda de GitHub, `raw.githubusercontent.com`, el registro de MCP (`registry.modelcontextprotocol.io`) y un buscador público de skills (`claudeskills.info`). Se envía el texto de tu búsqueda.
- **OpenCode con una clave de OpenRouter:** para enseñar el crédito que te queda, Loro consulta `openrouter.ai` con esa clave al cargar el panel de uso.
- **`loro doctor`:** solo cuando lo ejecutas tú. Comprueba si puede llegar a `github.com` (HEAD, sin datos); `--no-network` lo evita. El informe no lleva claves ni contenido de la configuración, y oculta tu carpeta personal, tu usuario y los correos.
- **Aviso por webhook:** solo si pones una dirección. Recibe un aviso corto de texto cuando termina una tarea, falla algo o hay un evento del registro de seguridad.
- **Los agentes:** Claude Code, Codex, Antigravity y OpenCode hablan con sus propios proveedores con tus cuentas. Es cosa de cada agente y de lo que le pidas; Loro no lo intermedia.
- **La app Android** solo se conecta a los servidores que tú añades. La versión `play` usa el lector de QR de los servicios de Google Play; la `foss`, no.

Si ves una conexión que no está en esta lista, es un fallo: avísanos (más abajo).

## Datos en el ordenador

- Las copias programadas van cifradas (AES-256-GCM). La clave es `backup.key`, en la carpeta de datos: protege las copias que saques de ahí, no frente a quien lea esa carpeta. Guárdala aparte para poder restaurar con `--restore-backup`.
- Las bases de datos en uso y las copias previas a una migración no van cifradas.
- Los secretos por proyecto se guardan en `project_secrets.json` (solo tu usuario, sin cifrar). El agente de ese proyecto los recibe como variables de entorno y puede usarlos o enviarlos. Loro oculta su valor en lo que muestra, pero no si llega partido en varios trozos o transformado, ni en el historial propio de cada motor.

## Conectores propios

Un archivo en la carpeta `connectors` de los datos se ejecuta dentro del servidor con tus permisos. Copia solo código que entiendas. Un agente que pueda escribir en esa carpeta podría instalar uno, que se cargaría al reiniciar; los conectores cargados aparecen en los registros. Con un agente por ACP, Loro solo decide sobre los permisos que el propio agente le consulta, y el modo plan no impide lo que haga sin preguntar.

## Avisos

El registro de seguridad anota accesos, intentos fallidos, emparejamientos y cambios sensibles. El aviso sobre rutas sensibles en una respuesta es una pista ante instrucciones ocultas en archivos o webs, no una barrera.

## Si algo va mal

Revoca el dispositivo o genera una clave nueva en Ajustes, revisa el registro de seguridad y cambia los secretos que el agente pudiera leer.

## Avisar de un fallo

No publiques los detalles en abierto. Escribe a **contacto@sergiomoral.dev**, indicando la versión y cómo reproducirlo. Respondo lo antes posible y te aviso cuando haya arreglo.
