<div align="center">

<img src="server/loro_api/web/icon-192.png" width="96" alt="Loro" />

# Loro

**Tus agentes de programación, en tu bolsillo. Y trabajando en equipo.**

Maneja Claude Code, Codex CLI, Antigravity, OpenCode y una docena de agentes más desde el móvil o el navegador, con la voz si quieres,
mientras corren en tu propio ordenador, con tus proyectos y tus cuentas. Dales un trabajo y siguen mientras no estás,
y Loro te enseña la prueba de lo que dicen.

**Autoalojado · Usa tus propias suscripciones, sin coste extra · Sin nube de Loro, sin telemetría**

<p><a href="README.md">English</a> | <b>Español</b></p>

[![CI](https://github.com/Izanx/Loro/actions/workflows/ci.yml/badge.svg)](https://github.com/Izanx/Loro/actions/workflows/ci.yml)
![Versión](https://img.shields.io/badge/versi%C3%B3n-0.9.0%20pre--lanzamiento-orange)
![Licencia: MIT](https://img.shields.io/badge/licencia-MIT-blue)
![Android](https://img.shields.io/badge/Android-Jetpack%20Compose-3ddc84)
![Web](https://img.shields.io/badge/web-PWA-5a67d8)
![Servidor](https://img.shields.io/badge/servidor-Python%20%2F%20FastAPI-009688)

**🦜 [Loro 0.9: un equipo que trabaja mientras no estás →](../../discussions/12)**

<img src="docs/screenshots/loro.gif" width="840" alt="Un paseo rápido por Loro: todos tus agentes en un sitio, voz manos libres, revisar cambios, pasar el trabajo a otro agente, agentes en equipo, memoria compartida, el libro de pruebas y los autómatas" />

> **Versión 0.9, pre-lanzamiento.** Loro se usa a diario en macOS y ha pasado dos revisiones a fondo, pero todavía no es la 1.0: puedes encontrar pequeños fallos de maquetación y detalles sin pulir en la interfaz y en algunos comportamientos, sobre todo en Windows y Linux (los instaladores y las pruebas se ejecutan en máquinas reales de Windows, macOS y Linux en la integración continua, pero el uso diario ha sido en macOS) y en algunos tamaños de pantalla. Si encuentras uno, [abre una incidencia](../../issues).

[Novedades](#novedades-de-la-09) · [Inicio rápido](#inicio-rápido) · [Funciones](#qué-puedes-hacer) · [Autómatas](#un-equipo-que-trabaja-mientras-no-estás) · [Requisitos](#requisitos) · [La app Android](#la-app-android) · [Seguridad](#tu-máquina-tus-reglas) · [Comunidad](#comunidad) · [Publicación](../../discussions/12)

</div>

## Novedades de la 0.9

- **[Autómatas](#un-equipo-que-trabaja-mientras-no-estás).** Puestos que trabajan solos (un secretario con su parte diario, un guardián de calidad, traducciones, seguridad), cada uno con un mandato que Loro hace cumplir.
- **[Fíate de lo que dice el agente](#fíate-de-lo-que-te-dice-el-agente).** Libro de pruebas, contratos de tarea, detective de bucles y motores sujetos por el propio sistema operativo.
- **Más motores.** Trece más por ACP (Gemini CLI, Copilot CLI, Kiro, goose, Cursor…) y modelos locales con OpenCode.
- **Memoria que sigue donde lo dejó**, reglas aprendidas de tus correcciones, una consola real en Windows y muchos más ajustes, cada uno explicado.

Todo lo demás está en el [registro de cambios](CHANGELOG.es.md).

## Por qué Loro

Los agentes de programación son potentes, pero viven en una terminal sobre tu mesa.

- **Si te levantas, el trabajo se para.** Con Loro pides, revisas y sigues el trabajo desde cualquier sitio. Si el móvil pierde la conexión, el agente sigue y tú te vuelves a enganchar.
- **Un agente se queda sin cuota a mitad de tarea.** Pásasela a otro, con el objetivo, tus correcciones y el estado real del trabajo.
- **Cada agente olvida lo que aprendieron los demás.** Las memorias y las skills son de todos, y solo se guardan cuando las apruebas.
- **Nadie vigila el proyecto mientras duermes.** Tus puestos revisan, traducen o vigilan las comprobaciones en una copia, y te dejan un parte por la mañana.
- **«Las pruebas pasan», dice el agente. ¿Seguro?** Loro enseña el comando de ese mismo turno que lo demuestra, o te avisa de que ninguno lo hace.

## Qué puedes hacer

### Hablar con tu código

Dicta, escucha las respuestas en voz alta o usa el **modo Live** para una conversación con las manos libres, en la que puedes interrumpir.

<div align="center"><img src="docs/screenshots/02-live.png" width="270" alt="El modo Live escuchando, con las manos libres" /></div>

### Seguir y revisar desde el móvil

<div align="center">
<img src="docs/screenshots/03-working.png" width="240" alt="Pasos del agente y archivos editados, en directo" />
&nbsp;
<img src="docs/screenshots/04-diff.png" width="240" alt="Revisando un diff de Git" />
&nbsp;
<img src="docs/screenshots/05-terminal.png" width="240" alt="Terminal del proyecto y acciones rápidas" />
</div>

Pasos y archivos editados en directo, diffs de Git con aceptar o deshacer por archivo, commits, un explorador de archivos, un visor de código con diagramas Mermaid sin conexión y un terminal con acciones por proyecto.

### No te quedes atascado en un solo agente

<div align="center">
<img src="docs/screenshots/06-handoff.png" width="240" alt="Continuar una tarea con otro agente" />
&nbsp;
<img src="docs/screenshots/07-usage.png" width="240" alt="Límites de uso de cada motor" />
</div>

Cuatro motores tras una sola interfaz (y trece más por ACP, desde Gemini CLI hasta Kiro, goose o Cursor), modelos locales con OpenCode, sus límites de uso uno junto a otro y un **relevo** que puedes leer antes de enviarlo, con los secretos ocultos.

### Ponlos a trabajar en equipo

<img src="docs/screenshots/08-orchestrator.png" width="900" alt="El orquestador repartiendo trabajo entre varios agentes" />

El **orquestador** es un modo de chat más: un agente principal reparte el trabajo entre ejecutores, en serie o en paralelo sobre copias de trabajo aisladas de Git, revisa sus informes y recurre a otro motor cuando uno agota su cuota. Cada tarea puede llevar la comprobación que debe correr (el ejecutor pega su salida real), cada informe nombra el modelo que de verdad ejecutó y una **revisión final** opcional deja que un agente de solo lectura de otro motor lea el cambio antes de la respuesta. Una orquestación ya empezada sigue tu perfil actual, y pregunta antes de pasar a otro principal.

En uso real hasta ahora (del 5 al 17 de diciembre de 2026), el orquestador repartió **160 encargos en 12 días** en 9 orquestaciones, con hasta 5 a la vez, hechos por Claude Code, Codex y Antigravity. De los 150 encargos valorados, **el 90 % se marcó como «bien»** (135), 15 como «regular» y ninguno como «mal». Loro avisó 67 veces de que dos encargos iban a tocar los mismos archivos.

### Un equipo que trabaja mientras no estás

<div align="center"><img src="docs/screenshots/13-team.png" width="420" alt="Autómatas, un equipo de bots: cada puesto con su cara, su estado, su último parte, sus últimas actuaciones y lo que gastó hoy" /> <img src="docs/screenshots/15-bot.png" width="395" alt="La ficha de un bot: su último parte, su consumo de la semana, su historial y su contrato" /></div>

Las tareas programadas viven ahora en **Autómatas**: creas **puestos**, cada uno con su nombre, lo que cuida, lo que puede hacer (solo leer, o cambiar archivos en su propia copia) y sus límites (actuaciones por hora y por día, minutos, archivos). Loro hace cumplir el mandato por sí mismo, no se lo pide al modelo: un puesto solo trabaja en una copia, las herramientas de Loro nunca hacen push por él y sus cambios se descartan si solo puede leer o se pasa de su límite. En macOS, además, el sistema no le deja llegar a los sitios donde se publica código (salvo que le des red libre); en Linux y Windows esa última barrera no existe.

- **Un equipo que se ve.** Cada puesto es un robot con su cara; su anillo y su etiqueta dicen si está en espera, trabajando, si te necesita o si está desactivado. Su tarjeta enseña el principio de su último parte, sus últimas actuaciones y lo que gastó hoy, y su ficha tiene el parte entero, los tokens de la semana, su historial y su contrato, sin abrir la conversación.
- **Un parte cada día.** El *secretario* es un puesto de solo lectura que cada mañana te cuenta qué te espera, qué hicieron tus otros puestos y qué cuotas se agotan. Si no hay nada nuevo, no gasta cuota.
- **Qué despierta a un puesto:** una hora, el comienzo de tu día, un commit nuevo, una comprobación que falla, un disco casi lleno o menos del 20 % de cuota. Hay plantillas de secretario, guardián de calidad, traducciones, seguridad y publicación.
- **Un auditor de otro fabricante.** Un puesto puede hacer que un motor de otra empresa intente romper sus cambios, en solo lectura, antes de que lleguen a ti. Solo los aplica por sí mismo tras una auditoría limpia, y solo en las carpetas que permitas.
- **Compara modelos con tus tareas.** Loro repite algunas de tus tareas recientes con dos modelos, cada uno en una copia del proyecto como estaba, y pasa tus comprobaciones. Puede probar de noche cada modelo nuevo que traiga un motor (apagado de serie).

### Fíate de lo que te dice el agente

<img src="docs/screenshots/14-proof.png" width="900" alt="Una respuesta que dice que las pruebas pasan, con la tarjeta del libro de pruebas que enseña el npm test que lo demuestra" />

- **Libro de pruebas.** Cuando una respuesta dice «las pruebas pasan», una tarjeta muestra el comando de ese mismo turno que lo demuestra, o por qué no puede fiarse de ello.
- **Contrato de la tarea.** Convierte lo que pediste en criterios de aceptación, cada uno con un comando que debe terminar bien, y apruébalos antes de que el agente empiece.
- **Detective de bucles.** Si el agente repite el mismo comando y falla igual, Loro te avisa y tú eliges: seguir, darle una pista o parar.
- **Límites del sistema.** El propio sistema operativo sujeta a los motores: solo escriben en la carpeta de su turno y no pueden leer tus claves ni los datos de Loro. De serie solo se encierra a los puestos de Autómatas; puedes encerrar todos los turnos. Funciona en macOS y en Linux con bubblewrap instalado; en Windows todavía no. En macOS puedes además limitar la red a su fabricante y a lo que permitas.
- **Contenido de fuera.** Tras leer una página web o una herramienta ajena, Git y los comandos del proyecto piden permiso antes, incluso en automático.

### Comparte lo que aprenden

<img src="docs/screenshots/09-knowledge.png" width="900" alt="Memorias compartidas y una propuesta pendiente" />

**Memorias** y **skills** del proyecto y generales, entregadas a todos los motores, con una categoría de *descartado* (qué falló y por qué) y un aviso cuando cambian los archivos de los que habla una memoria. En una tarea larga el agente guarda su **estado**, así que un turno cortado sigue donde estaba. Loro también puede sugerir **reglas a partir de tus correcciones** y llevar un **banco de casos** local. Los agentes proponen, tú decides. También eliges qué se envía al agente (memorias y skills, herramientas de Loro, la petición de título, propuestas), por defecto, por perfil del orquestador o por conversación.

### Deja que los agentes usen Loro (MCP)

Loro da a cada agente que lanza un pequeño servidor MCP con 25 herramientas `loro_*`, para que los agentes no solo conversen: puedan usar lo que Loro sabe y hace.

- **Memoria y skills:** buscar y leer lo que tú y los demás agentes habéis guardado, y *proponer* memorias, skills o un equipo del orquestador. Nada se guarda hasta que lo apruebas.
- **Trabajo en equipo:** el agente principal del orquestador delega, lee informes y te hace preguntas con botones; los ejecutores preguntan al principal, dejan notas al equipo y esperan respuestas.
- **Tu proyecto:** Git seguro (estado, diff, historial, ramas, commits), las acciones de lint, pruebas, compilación y despliegue que hayas definido, otras conversaciones del proyecto, estado y cuotas de los motores, enviarte un archivo al móvil y avisos de progreso hablados.

Cada turno recibe un acceso propio y de corta vida: atado a ese motor, conversación y proyecto, guardado en un archivo privado (nunca en la línea de comandos) y retirado al terminar el turno. Los turnos en modo plan son de solo lectura, y subir cambios o desplegar solo se permite con permiso completo y fuera del modo seguro. Puedes apagar cualquier herramienta para todos los agentes en **Ajustes → MCP**, e instalar servidores MCP de terceros desde *Descubrir* tras leer su análisis. La lista completa está en el [manual de usuario](docs/user-guide.es.md) (apartado 5.2) y el diseño en [`docs/architecture.es.md`](docs/architecture.es.md).

### Hazlo tuyo

<div align="center"><img src="docs/screenshots/10-themes.png" width="900" alt="Tres de los temas disponibles" /></div>

11 temas de color, 10 tipografías, 6 estilos predefinidos, prompts guardados y comandos `/`. En **Automatización** eliges lo que Loro hace por su cuenta, cada ajuste con su explicación: qué cuenta como un *cambio grande* para la revisión posterior, la cuota que se guarda para ti y las horas de la noche.

**Y además**

- **Pull requests y comprobaciones** desde el panel de Git, y **checkpoints** para volver a antes de un turno.
- **Vista previa** de la aplicación que estás construyendo, y una lista de **artefactos** con los documentos que escriben los agentes.
- **Secretos por proyecto** que solo llegan al agente de ese proyecto, y **copias de seguridad cifradas** programadas.
- **Avisos** en el móvil cuando termina un turno o un agente te necesita, incluso con la app cerrada.
- Una **consola real en Windows** (PowerShell con pestañas, Ctrl+C y colores) y un arranque automático de Windows sin ventana que parpadea.
- Un **terminal remoto** (apagado por defecto) y acciones del proyecto para lint, pruebas, compilación y despliegue.

<details>
<summary><b>Comandos con barra</b></summary>

Loro tiene comandos locales que no gastan turno del agente (como `/estado`, `/tests`, `/lint`, `/run`) y cada motor añade los suyos. Escribe `/ayuda` en un chat para ver los de ese motor; la lista completa está en el manual de usuario (`docs/user-guide.es.md`).
</details>

## Tu máquina, tus reglas

- Autoalojado: el puente corre en tu ordenador. No hay nube de Loro ni telemetría. Cada agente sigue hablando con su propio proveedor, como en la terminal, con tu propia suscripción: Loro no añade coste. Las funciones que activas (por ejemplo las voces de Microsoft o *Descubrir*) contactan con sus propios servicios y lo dicen en los ajustes.
- Emparejamiento por QR con claves por dispositivo que se pueden revocar, incluidos dispositivos de solo lectura.
- TLS autofirmado con huella fijada, límite de intentos, rutas protegidas y un terminal remoto apagado por defecto.
- Motores sujetos por el propio sistema, y Git y comandos que piden permiso antes de actuar sobre contenido de fuera.

<div align="center"><img src="docs/screenshots/11-pairing.png" width="700" alt="Emparejar un móvil con un código QR" /></div>

## Cómo funciona

```mermaid
flowchart LR
    subgraph Clientes
        A[App Android]
        W[Web / PWA]
    end
    subgraph PC[Tu ordenador]
        B[Puente Loro<br/>FastAPI]
        K[(Ajustes, historial,<br/>copias de trabajo)]
        T[Orquestador de equipo<br/>principal + ejecutores]
        B <--> K
        B <--> T
        B --> C[Claude Code]
        B --> X[Codex CLI]
        B --> G[Antigravity]
        B --> O[OpenCode]
        B --> M[Más agentes<br/>por ACP]
        C & X & G & O & M --> P[(Tus proyectos)]
        C & X & G & O -. herramientas MCP .-> B
        T -. puestos de Autómatas<br/>en su propia copia .-> P
    end
    A & W -->|tu red o Tailscale,<br/>clave o token de dispositivo| B
```

Nada pasa por una nube de Loro: el móvil habla directo con el puente y los agentes funcionan con tus propias cuentas. Más detalle en la [visión general de la arquitectura](docs/architecture-overview.md).

La interfaz está en español e inglés (y sigue al navegador por defecto), pero la traducción es parcial. El servidor se usa a diario en macOS; Linux y Windows están soportados y comprobados en la integración continua (instaladores y pruebas en máquinas reales), pero han tenido menos uso diario.

## Requisitos

- **Python 3.11 o más reciente** en el ordenador que ejecutará Loro (el instalador lo comprueba).
- **Al menos una CLI de agente**, instalada y con la sesión iniciada en ese ordenador, con tu propia cuenta: [Claude Code](https://docs.anthropic.com/en/docs/claude-code), [Codex CLI](https://github.com/openai/codex), [Antigravity](https://antigravity.google/docs/cli/install) (`agy`; basta la línea de comandos) u [OpenCode](https://opencode.ai). La orden de instalación de cada una está en [Configurar cada motor](#inicio-rápido). También sirven Gemini CLI, Copilot CLI, Kiro y otros agentes [ACP](https://agentclientprotocol.com), desde **Ajustes → Motores → Más motores**, y los modelos locales (Ollama, LM Studio, llama.cpp) con OpenCode. Para repartir trabajo entre motores distintos hacen falta dos o más.
- **Ligero.** En Apple Silicon la página de bienvenida carga en unos 0,7 s y el servidor en reposo usa unos 90 MB de memoria; la app de Mac son 36 MB de descarga y 83 MB en disco.
- **Git** es opcional pero recomendable: las copias de trabajo, los diffs y los parches lo necesitan.

## Inicio rápido

Una línea en macOS y Linux (crea un entorno aislado, instala Loro, hace tres preguntas con las flechas del teclado y arranca el servidor):

```bash
curl -fsSL https://raw.githubusercontent.com/Izanx/Loro/main/install.sh | sh
```

En Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/Izanx/Loro/main/install.ps1 | iex
```

En un Windows PowerShell 5.1 antiguo (Windows 10 sin actualizaciones recientes) `irm` puede fallar con un error de TLS: ejecuta antes `[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12`.

<img src="docs/screenshots/12-installer.png" width="700" alt="El instalador en una terminal: comprobaciones, tres preguntas con las flechas y el enlace de bienvenida" />

Añade `--yes` para saltarte las preguntas, `--no-autostart` para que Loro no arranque al iniciar sesión y `--uninstall` para quitarlo (más en `sh install.sh --help`). ¿Prefieres que lo haga un agente de IA? Pégale esto a Claude Code, Codex u OpenCode:

> Instala Loro en este ordenador siguiendo INSTALL-AGENT.md del repositorio de Loro.

Desde una copia del repositorio, ejecuta `sh install.sh` (Windows: `powershell -ExecutionPolicy Bypass -File install.ps1`).

Para ejecutarlo desde el código fuente:

```bash
cp .env.example .env
pip install -r server/requirements.txt
python server/main.py
```

Abre `http://127.0.0.1:8765/setup` en ese ordenador y escanea el código QR con la app (o abre el cliente web).

### ¿Algo no funciona?

Mira los [primeros pasos](docs/getting-started.md) y la [resolución de problemas](docs/troubleshooting.md) (en inglés). Ejecuta `loro doctor`: imprime un informe (cómo está instalado Loro, si está en marcha y dónde, qué agentes y herramientas encuentra y los últimos avisos de su registro) que puedes pegar en un [issue](https://github.com/Izanx/Loro/issues/new/choose). No lleva claves, tokens ni contenido de archivos, y tu carpeta personal sale como `~`. `loro doctor --no-network` se salta la única conexión que hace (comprobar si se llega a GitHub).

### Actualizar

Vuelve a ejecutar la orden de instalación: actualiza Loro y conserva tus datos. También puedes hacerlo desde **Ajustes → Mantenimiento → Actualizaciones**, donde Loro avisa cuando hay una versión nueva publicada y la instala con un botón (y, si lo activas, él solo cuando el servidor esté libre: viene apagado). La aplicación empaquetada se actualiza en el mismo sitio; una copia ejecutada desde el código fuente, no.

**Si vienes de la 0.8.5 o anterior, cierra Loro y copia antes su carpeta de datos** (`~/Library/Application Support/Loro` en macOS, `~/.config/loro` en Linux, `%APPDATA%\Loro` en Windows): la actualización la hace el actualizador de la versión antigua, que no copia las bases de datos ni vuelve atrás solo si algo falla.

### Desinstalar

El mismo instalador quita Loro (el programa, el comando, el arranque al iniciar sesión y el entorno). Tus datos se quedan, salvo que añadas `--purge`.

```bash
# macOS y Linux
curl -fsSL https://raw.githubusercontent.com/Izanx/Loro/main/install.sh | sh -s -- --uninstall
# y borrar también tus datos (te pide confirmar)
curl -fsSL https://raw.githubusercontent.com/Izanx/Loro/main/install.sh | sh -s -- --uninstall --purge
```

```powershell
# Windows (PowerShell)
$env:LORO_ARGS = '--uninstall'; irm https://raw.githubusercontent.com/Izanx/Loro/main/install.ps1 | iex
# y borrar también tus datos (te pide confirmar)
$env:LORO_ARGS = '--uninstall --purge'; irm https://raw.githubusercontent.com/Izanx/Loro/main/install.ps1 | iex
```

En Windows, **cierra esa ventana de PowerShell antes de volver a instalar**: la variable `LORO_ARGS` se queda guardada en ella y volvería a desinstalar. Tus datos están en `~/Library/Application Support/Loro` (macOS), `~/.config/loro` (Linux) o `%APPDATA%\Loro` (Windows). Los agentes (Claude Code, Codex, Antigravity, OpenCode) son programas aparte y se quedan instalados.

### La app Android

También hay un cliente web que funciona en cualquier navegador (y se instala como PWA desde el botón *Instalar app*), así que la app es opcional. Para Android, descarga `Loro-<versión>-foss.apk` desde la página de [Releases](../../releases) (la más nueva, aunque esté marcada como pre-lanzamiento) e instálalo a mano: Android te pide permitir instalar desde el navegador o el gestor de archivos. Comprueba la descarga con el archivo `.sha256` que va al lado. Es la versión de código abierto: sin servicios de Google, paquete `dev.sergiomoral.loro.foss`. Mientras Loro esté en pre-lanzamiento, es de pruebas. Loro no actualiza la app por sí solo: para actualizar, instala el APK nuevo encima del anterior (van firmados con la misma clave). O compílalo tú:

```bash
cp local.properties.example local.properties
./gradlew assembleFossDebug   # solo dependencias de código abierto (CameraX + ZXing)
./gradlew assemblePlayDebug   # usa el lector de códigos de Google Play Services
```

La carpeta de compilación se redirige a `~/.gradle/builds/Loro/`, así que el APK queda en `~/.gradle/builds/Loro/app/outputs/apk/<variante>/debug/` (no en `app/build`).

<details>
<summary><b>Configurar cada motor</b></summary>

#### Codex CLI

Instala Codex en el servidor (`brew install --cask codex`, o `npm install -g @openai/codex`) y ejecuta `codex login` con la cuenta que ejecuta Loro. Reinicia el puente y elige **Codex CLI** en **Motor del servidor**, en la barra lateral de la web o de Android. Si Loro no encuentra el ejecutable, abre **Ajustes** desde la barra lateral de la web en el servidor y guarda su ruta absoluta en **Motores**. Las instalaciones sin pantalla también pueden definir `LORO_CODEX_BIN` en el entorno del servidor o en `.env`.

El selector de modelos usa el catálogo que da Codex. Si el catálogo no está disponible, el modelo por defecto de Codex sigue pudiéndose elegir. La lista de conversaciones incluye las sesiones locales de Codex de la cuenta que ejecuta el puente, también las empezadas en la terminal. Loro reanuda cada conversación en la carpeta de su proyecto original. Con el modo seguro activado, Codex corre mediante `codex app-server` con la política de aprobación `untrusted` y pregunta antes de cada acción. Solo es de solo lectura si el chat está en modo **Plan** o el turno no tiene a quién preguntar. Sin modo seguro puede editar el proyecto dentro del sandbox de Codex, sin preguntar.

#### Claude Code

Instala Claude Code en el servidor (`curl -fsSL https://claude.ai/install.sh | bash`; en Windows, en PowerShell: `irm https://claude.ai/install.ps1 | iex`) y ejecuta `claude` una vez (con la cuenta que ejecuta Loro) para iniciar sesión. Reinicia el puente y elige **Claude Code** en **Motor del servidor**. Si Loro no encuentra el ejecutable, indica su ruta absoluta en **Ajustes → Motores**, o define `LORO_CLAUDE_BIN`.

La lista de conversaciones incluye las sesiones locales de Claude Code (también las empezadas en la terminal), y cada una se reanuda en la carpeta de su proyecto original. Los modelos son los que ofrece tu Claude Code, con su versión exacta, cada uno con un nivel de esfuerzo opcional. El selector de modo del chat corresponde a los modos de permiso de Claude Code: **Plan** → `plan` (solo lectura), **Accept Edits** → `acceptEdits` (edita archivos; los comandos de shell no aprobados de antemano se deniegan) y **Auto** → `auto` (Claude Code aprueba por sí mismo las acciones seguras). Con el modo seguro activado, Claude Code arranca con `--permission-prompt-tool stdio` y pregunta antes de cada acción; solo es de solo lectura si el chat está en **Plan** o el turno no tiene a quién preguntar. El grupo de permisos **¿Cuánta libertad le das al agente?** en **Ajustes → Motores** (Editar archivos / Automático / Sin restricciones, o `LORO_CLAUDE_PERMISSION_MODE`), puesto en **Sin restricciones** (`bypassPermissions`), hace que **Auto** corra sin ninguna comprobación de permisos; ese ajuste es también el valor por defecto cuando un cliente no envía modo.

#### Antigravity

Instala solo la línea de comandos, sin la app (`curl -fsSL https://antigravity.google/cli/install.sh | bash`; en Windows `irm https://antigravity.google/cli/install.ps1 | iex`; [guía de Google](https://antigravity.google/docs/cli/install)). Ejecuta `agy` una vez en una terminal e inicia sesión con tu cuenta de Google. Si ya tienes la app Antigravity, trae también el comando `agy` (si Loro no lo encuentra, ábrela una vez y ejecuta `agy install`). Reinicia el puente y elige **Antigravity** en **Motor del servidor**. Si Loro no encuentra el ejecutable, indica su ruta absoluta en **Ajustes → Motores**, o define `LORO_AGY_BIN`.

Con el modo seguro activado, Loro usa `agy acp` y Antigravity te pregunta antes de cada acción, en la misma conversación. Solo es de solo lectura si el chat está en **Plan** o el turno no tiene a quién preguntar.

#### OpenCode

Instala OpenCode en el servidor (`curl -fsSL https://opencode.ai/install | bash`; en Windows: `npm install -g opencode-ai`) y ejecuta `opencode auth login` (o `opencode providers login`) con la cuenta que ejecuta Loro. Reinicia el puente y elige **OpenCode** en **Motor del servidor**. Si Loro no encuentra el ejecutable, indica su ruta absoluta en **Ajustes → Motores**, o define `LORO_OPENCODE_BIN`.

Las sesiones de OpenCode se leen directamente de su base de datos local, también las empezadas en la terminal o en otro cliente de OpenCode. Loro reanuda cada conversación en la carpeta de su proyecto original. El modo seguro y **Plan** usan el agente `plan` de OpenCode (solo lectura); **Auto** usa el agente `build` con `--auto`. El selector de modelos lista los que da `opencode models`. Las aprobaciones interactivas y el diff o la reversión no están disponibles en este adaptador.

#### Más motores (ACP)

Gemini CLI, Qwen Code, GitHub Copilot CLI, Kiro, goose, Cursor, Cline, Kilo, Auggie, Mistral Vibe, Devin, Qoder y Kimi hablan el Agent Client Protocol. Instala tú el que quieras (Loro nunca descarga ni instala agentes), inicia sesión y actívalo en **Ajustes → Motores → Más motores**.

</details>

<details>
<summary><b>Para desarrolladores: añadir un motor, pruebas</b></summary>

Toda la ejecución propia de cada CLI y la lectura de sus transcripciones está en `server/loro_api/adapters/`:
- `base.py`: el protocolo `AgentAdapter` y el esquema normalizado de `AgentRunContext` y de eventos (`init`, `delta`, `status`, `checklist`, `question`, `subagent`, `artifact`, `permission_request`, `done`, `error`, `cancelled`).
- `agy.py`: `AgyAdapter`, la implementación para la CLI de Antigravity (`agy`).
- `codex.py`: ejecuta `codex exec --json` y abre las sesiones locales de Codex mediante el servidor de aplicación de Codex.
- `claude.py`: ejecuta `claude -p --output-format stream-json` y lee las sesiones locales de Claude Code de `~/.claude/projects`.
- `opencode.py`: ejecuta `opencode run --format json` y lee las sesiones nativas de OpenCode de su base de datos local.
- `acp.py`: adaptador genérico para los agentes que hablan el Agent Client Protocol.
- `registry.py`: búsqueda de adaptadores y descubrimiento de capacidades en `/engines`.

Para añadir un motor nuevo (por ejemplo `gemini.py`), implementa `AgentAdapter` y regístralo en `registry.py`.

**Comprobaciones**

- Python: `ruff check server/loro_api`, `mypy server/loro_api`, `cd server && python -m unittest discover -s tests`.
- Android: `./gradlew testPlayDebugUnitTest detekt`.

</details>

## Documentación

- Qué cambió en cada versión: el [registro de cambios](CHANGELOG.es.md).
- El [manual de usuario](docs/user-guide.es.md) (también en [inglés](docs/user-guide.md)) y el [documento técnico](docs/architecture.es.md) (también en [inglés](docs/architecture.md)).
- En inglés: [primeros pasos](docs/getting-started.md), [uso básico](docs/using-loro.md), [resolución de problemas](docs/troubleshooting.md), [resumen de arquitectura](docs/architecture-overview.md) y [conectores](docs/conectores/README.es.md) (también en español).

## Contribuir y seguridad

Mira [CONTRIBUTING.md](CONTRIBUTING.md) para ayudar y [SECURITY.md](SECURITY.es.md) para saber qué protege Loro y cómo avisar de una vulnerabilidad. El software y las tipografías de terceros están en [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.es.md).

## Comunidad

Las preguntas, las ideas y lo que quieras enseñar van a las [Discusiones](../../discussions); los fallos, a las [incidencias](../../issues).

Todo lo nuevo de la 0.9, y un sitio para contarnos qué le pedirías a un autómata: [Loro 0.9: un equipo que trabaja mientras no estás](../../discussions/12).

## Licencia

Licencia MIT, ver [LICENSE](LICENSE).

---

<sub>Loro es un control remoto de código abierto para Claude Code, Codex CLI, Antigravity (agy), OpenCode y agentes ACP como Gemini CLI: usa tus agentes de programación desde el móvil (app Android o web móvil) o desde cualquier navegador, autoalojado en Windows, macOS y Linux, con orquestador multiagente, puestos de agentes programados, herramientas MCP y dictado por voz.</sub>
