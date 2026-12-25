# Loro: manual de usuario

*English version: [user-guide.md](user-guide.md).*

Guía completa para instalar y usar Loro, en la web y en la app Android: conversar con los agentes, el orquestador, proyectos y herramientas, memorias, ajustes y ayuda.

> **Versión 0.9 (anterior a la 1.0).** Aún puede haber fallos pequeños de maquetación y detalles sin pulir en la interfaz y en algunos comportamientos, sobre todo en Windows, Linux y en algunos tamaños de pantalla. Si encuentras uno, abre una incidencia en el repositorio.
>
> **Estado:** manual de la versión 0.9 (pre-lanzamiento). Las capturas son de macOS, el navegador y Android con datos de demostración. Loro se usa a diario en macOS; en Windows y Linux (Ubuntu) se prueban el instalador, el servidor y las pruebas automáticas, con mucho menos uso real.

## Contenido

1. [Instalación de Loro](#1-instalación-de-loro)
2. [Conversar con los agentes](#2-conversar-con-los-agentes)
3. [El orquestador](#3-el-orquestador)
4. [Proyectos y herramientas](#4-proyectos-y-herramientas)
5. [Memorias, ajustes y ayuda](#5-memorias-ajustes-y-ayuda)

---

# 1. Instalación de Loro

Este capítulo te lleva de cero a tener Loro funcionando: el servidor en tu ordenador, la web en el navegador y la app en el móvil. No hace falta saber programar. Si algo no aparece como aquí, mira al final la sección de problemas habituales (capítulo 1, apartado 11).

### 1. Qué es Loro y para quién es

Loro es un puente entre tu móvil (o tu navegador) y los agentes de programación que tienes instalados en tu ordenador. Un agente de programación es un programa que lee tu código, lo cambia y ejecuta comandos para hacer un trabajo: Claude Code, Codex CLI, Antigravity u OpenCode son ejemplos.

Con Loro puedes:

- Pedir trabajo a tu agente desde el móvil, hablando o escribiendo.
- Seguir sus pasos en directo y revisar los cambios que hace.
- Cambiar de agente si uno se queda sin cuota a mitad de tarea.
- Dejar que varios agentes trabajen en equipo bajo la dirección de un orquestador.

Loro no tiene nube propia. El servidor corre en tu ordenador, con tus proyectos y tus cuentas. Cada agente sigue hablando con su proveedor, como cuando lo usas desde la terminal. Loro no cobra nada y no ve tus datos: es solo el puente.

Es para ti si usas agentes de programación y quieres seguir su trabajo desde otro sitio distinto de tu mesa.

![La misma conversación en el escritorio y en el móvil](screenshots/01-hero.png)

### 2. Qué necesitas antes de empezar

Necesitas cuatro cosas:

1. **Un ordenador donde se ejecute el servidor.** Hoy el servidor se usa a diario en **macOS**. En Windows y Linux también funciona, con menos uso real (ver apartado 4).
2. **Git** (explicado en el apartado 2.1). Es imprescindible para muchas funciones.
3. **Al menos un agente instalado y con sesión iniciada** (apartado 2.3).
4. **Un móvil Android** si quieres la app. También puedes usar Loro desde el navegador de cualquier ordenador o tableta.

#### 2.1 Git: por qué lo necesitas

Git es el programa que lleva el historial de los cambios en un proyecto. Loro lo usa para:

- **Copias de trabajo** (`worktrees`): cuando un agente trabaja en paralelo, cada uno tiene su propia copia del proyecto para no pisar a los demás.
- **Ver los cambios** (diffs): la lista de líneas modificadas que revisas en el móvil.
- **Parches**: guardar cambios pendientes de aplicar.
- **El orquestador**: el modo en el que un agente reparte trabajo entre otros; se apoya en copias de trabajo.
- **Autómatas**: puestos y tareas programadas, que trabajan solos en una copia del proyecto.

**Sin git, muchas de estas funciones no funcionan.** Loro sigue arrancando, y los proyectos que no son repositorios se pueden usar para chatear con el agente, pero no tendrás diffs, copias de trabajo ni orquestador. Si falta git, el asistente de instalación te avisa: «Sin git, Loro no puede hacer copias de trabajo, mostrar cambios ni aplicar parches.»

Comprueba si lo tienes abriendo la aplicación Terminal y escribiendo:

```bash
git --version
```

Si aparece un número de versión, ya lo tienes. Si no, en macOS instálalo con:

```bash
xcode-select --install
```

Se abrirá una ventana para instalar las herramientas de línea de comandos de Apple, que incluyen Git. Espera a que termine.

#### 2.2 Python y espeak-ng

- **Python:** la versión empaquetada para macOS (Loro.app) **no necesita Python instalado**. Solo si ejecutas el servidor desde el código fuente hace falta Python 3.11 o más reciente.
- **espeak-ng:** **no hace falta instalarlo a mano.** La voz local (Kokoro) trae dentro de su propio archivo los datos que necesita. Si lo ves citado en otros textos, ignóralo para la instalación normal.
- **Node.js:** solo si instalas algún agente con npm (ver apartado 2.3).

#### 2.3 Los agentes (motores)

Loro usa los programas que tú ya usarías en la terminal. Instala los que quieras; con uno basta para empezar. Para cada uno hay que instalarlo y después iniciar sesión con tu cuenta.

**Claude Code**

1. Instálalo en el ordenador donde corre Loro con el instalador oficial. En la Terminal de macOS o Linux:

   ```bash
   curl -fsSL https://claude.ai/install.sh | bash
   ```

   En Windows, en PowerShell: `irm https://claude.ai/install.ps1 | iex`.

2. Ejecuta `claude` una vez en la Terminal, con la misma cuenta de usuario que usará Loro, y sigue los pasos para iniciar sesión.

**Codex CLI**

1. Instálalo con Homebrew (o con npm, que necesita Node.js):

   ```bash
   brew install --cask codex
   ```

   En Windows y Linux se instala con npm: `npm install -g @openai/codex`.

2. Inicia sesión:

   ```bash
   codex login
   ```

**OpenCode**

1. Instálalo con el instalador oficial. En la Terminal de macOS o Linux:

   ```bash
   curl -fsSL https://opencode.ai/install | bash
   ```

   En Windows se instala con npm: `npm install -g opencode-ai`.

2. Inicia sesión:

   ```bash
   opencode auth login
   ```

**Antigravity (`agy`)**

1. Instala solo la línea de comandos de Antigravity, sin la aplicación. En la Terminal de macOS o Linux:

   ```bash
   curl -fsSL https://antigravity.google/cli/install.sh | bash
   ```

   En Windows, en PowerShell: `irm https://antigravity.google/cli/install.ps1 | iex`. Si ya tienes la aplicación Antigravity, también trae el comando `agy`; si Loro no lo encuentra, ábrela una vez y ejecuta `agy install` en la Terminal.

2. Ejecuta `agy` una vez en una terminal e inicia sesión con tu cuenta de Google (también vale iniciar sesión desde la aplicación).

Notas:

- Usar un agente exige su propia suscripción o cuenta, igual que en la terminal. Loro no añade ningún coste.
- Si Loro no encuentra un programa aunque esté instalado, puedes indicar su ruta exacta en Ajustes → Motores, o con las variables `LORO_CLAUDE_BIN`, `LORO_CODEX_BIN` y `LORO_OPENCODE_BIN` si instalas sin pantalla.
- Los pasos de inicio de sesión son los que muestra cada programa; si cambian, prevalecen sus instrucciones (en macOS y Linux suelen ser `claude`, `codex login`, `agy` y `opencode auth login`).

### 3. Instalación del servidor en macOS (probado)

El servidor se entrega como una aplicación: **Loro.app**. Es la forma probada por el autor.

1. Descarga Loro.app y ábrela desde la carpeta de descargas. Si prefieres no usar la app, el instalador por comando del apartado 4.1 también funciona en macOS.
2. Arrastra **Loro** a la carpeta **Aplicaciones** (Applications).
3. Abre **Loro** desde Aplicaciones. Si macOS muestra un aviso de seguridad la primera vez, Loro.app no está firmada con un certificado de pago de Apple, así que macOS avisa de que no puede comprobarla. Pulsa con el botón derecho sobre Loro y elige **Abrir**, o permítela en Ajustes del Sistema → Privacidad y seguridad.
4. Loro se queda en la barra de menús, arriba a la derecha, con el icono de un loro. Desde ahí puedes abrir la web, la configuración y el asistente de bienvenida.

Al arrancar, Loro crea su carpeta de datos en `~/Library/Application Support/Loro`. Ahí guarda la configuración, las conversaciones y las claves de emparejamiento. No la borres salvo que quieras perder todo (ver apartado 9).

#### 3.1 Permisos de macOS

macOS protege algunas carpetas y la red. Sin estos permisos, el agente no puede abrir ciertos proyectos y el móvil no encuentra el ordenador. El asistente de bienvenida te los pide (apartado 5):

- **Acceso completo al disco**: necesario si tus proyectos están en Documentos, Escritorio, iCloud o un disco externo. Pulsa el botón del asistente, busca Loro en la lista y actívalo. Si no aparece, pulsa + y elígelo en Aplicaciones.
- **Red local**: deja que el móvil encuentre este Mac en tu Wi-Fi. Pulsa el botón del asistente y activa Loro en la lista de Red local.

### 4. Instalación en Windows y Linux

**Estado: compatibles, con menos uso que macOS.** El instalador, el servidor y las pruebas automáticas se han ejecutado en Windows y en Ubuntu, pero el uso diario del autor es en macOS. Si los usas, cuenta lo que falle.

#### 4.1 Instalación por comando

Una sola orden instala Loro en macOS, Linux y Windows. Solo necesita Python 3.11 o más reciente. Crea un entorno propio (`~/.loro` en macOS y Linux, `%LOCALAPPDATA%\Loro` en Windows), instala Loro en él, añade el comando `loro` y arranca el servidor. No pide permisos de administrador y no firma nada: en macOS no salta el aviso de «desarrollador no identificado», porque no hay ninguna descarga por el navegador.

En macOS y Linux, en la Terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/Izanx/Loro/main/install.sh | sh
```

En Windows, en PowerShell:

```powershell
irm https://raw.githubusercontent.com/Izanx/Loro/main/install.ps1 | iex
```

Si el instalador no encuentra Python 3.11 o más reciente, te dice cómo instalarlo y se detiene. En Windows, además, ofrece instalar Python (y Git, si falta) con `winget`, siempre preguntando antes.

**Qué te pregunta.** Tres opciones con las flechas del teclado (↑ ↓ mueven, Espacio marca o desmarca, Intro acepta):

- **Abrir Loro al iniciar sesión** (recomendado): crea el arranque automático de tu sistema.
- **Mantener este ordenador despierto mientras Loro funciona**: para servidores y portátiles que se dejan solos.
- **Abrir la página de bienvenida cuando esté lista**.

Antes de preguntar te enseña qué hay en tu equipo: Python, `git` (sin él, Loro no puede hacer copias de trabajo, mostrar cambios ni aplicar parches), los agentes que ha encontrado y si el puerto 8765 está libre. Al terminar te da la dirección de la página de bienvenida.

**Opciones.** Se añaden al final de la orden. En macOS y Linux: `curl … | sh -s -- --yes`. En Windows: `$env:LORO_ARGS = '--yes'; irm … | iex`.

- `--yes`: no pregunta nada y usa lo recomendado.
- `--no-autostart`, `--keep-awake`, `--no-open`, `--no-start`: cambian una de las tres respuestas o no arrancan el servidor.
- `--uninstall`: quita Loro (el arranque automático, el comando y el entorno). Tus datos se quedan; añade `--purge` para borrarlos también (pide confirmación).
- Ejecutar la orden otra vez **actualiza** Loro sin tocar tus datos.

**Pedírselo a un agente.** Si prefieres que lo haga un agente de IA, pégale esto en Claude Code, Codex u OpenCode:

> Instala Loro en este ordenador siguiendo INSTALL-AGENT.md del repositorio de Loro.

![El instalador en macOS: el menú con las flechas y la barra espaciadora](screenshots/guia/instalador-menu.png)

![El instalador al terminar: Loro en marcha y el enlace de bienvenida](screenshots/guia/instalador-listo.png)

#### 4.2 Instalación manual

1. Instala Git y, si lo vas a usar, los agentes del apartado 2.3 con sus instrucciones oficiales.
2. Instala Python 3.11 o más reciente.
3. Descarga el código de Loro y, en la carpeta del proyecto, instala sus dependencias del servidor (`server/requirements.txt`).
4. Arranca el servidor con `python server/main.py`. En un servidor sin pantalla, añade `--headless`.

### 5. Primer arranque y asistente de configuración

Al arrancar por primera vez, Loro abre el asistente de bienvenida en tu navegador. Si no se abre, usa **Asistente de bienvenida** desde el menú del loro (la dirección es `/welcome`).

El asistente tiene estos pasos, en este orden:

1. **Bienvenida**: pulsa **Empezar**.
2. **Permisos en Mac**: concede acceso completo al disco y red local (apartado 3.1). Pulsa **Ya lo he hecho, comprobar de nuevo** para revisarlo.
3. **Agentes**: el asistente comprueba qué tienes instalado y con sesión iniciada. Necesitas al menos uno listo. Si ninguno está listo, puedes continuar y terminarlo después en **Ajustes**.
4. **Proyectos**: escribe la ruta completa de la carpeta donde guardas tus proyectos y pulsa **Añadir**. Cada subcarpeta aparece como un proyecto. Necesitas al menos una carpeta para continuar. En macOS, arrastrar una carpeta desde Finder a una ventana de Terminal muestra su ruta.
5. **Conexión**: elige desde dónde vas a usar Loro (apartado 7).
6. **Seguridad**: se crea tu clave de acceso. Puedes activar la **terminal remota** para abrir una consola en el ordenador desde el móvil; viene desactivada por defecto y es mejor dejarla así si no la necesitas. Cualquiera con tu clave podría ejecutar comandos.
7. **Emparejar el móvil**: aparece un código QR (apartado 6).
8. **Listo**: resumen de agentes, carpetas y dirección de conexión. Pulsa **Abrir Loro**.

Más tarde puedes cambiar todo esto en **Ajustes** (en la web y en la app Android).

![Emparejar el móvil con el código QR](screenshots/11-pairing.png)

### 6. Abrir la web

La web es la misma interfaz que la app, en el navegador.

- **En el mismo ordenador:** abre el menú del loro y elige **Abrir Loro Web**. Por defecto la dirección es `http://127.0.0.1:8765` (puerto 8765).
- **En otro ordenador o tableta de tu red:** usa la dirección que aparece en el paso «Listo» del asistente (la IP de tu ordenador con el puerto 8765), por ejemplo `http://192.168.1.20:8765`. Introduce tu clave de acceso cuando te la pida.
- **Ajustes:** desde el menú del loro, **Abrir configuración (/setup)**.

#### 6.1 HTTPS y el aviso del navegador

Puedes activar HTTPS en **Ajustes → Seguridad** (apartado «Cifrado (HTTPS)»). Así la conexión se cifra y nadie de tu red puede leerla.

- **Certificado autofirmado:** Loro genera uno propio. Como no lo emite una autoridad conocida, **el navegador mostrará un aviso** la primera vez. Pulsa **Avanzado** y luego **Continuar** (los nombres varían según el navegador). Puedes evitar el aviso instalando el certificado en tu sistema. La app Android confía en él automáticamente al escanear el código QR.
- **Let's Encrypt:** si tienes Tailscale en el ordenador, el asistente de Ajustes puede pedir un certificado de Let's Encrypt. Así el navegador no muestra aviso. Hace falta que tu red de Tailscale tenga activados MagicDNS y los certificados HTTPS (en su panel de administración).
- **Certificado propio:** también puedes subir tu certificado y tu clave (formato .crt/.pem y .key/.pem).

### 7. Conectar desde el móvil o desde fuera de casa

Elige la opción en el paso «Conexión» del asistente o en **Ajustes → Conexión**:

1. **En casa, en la misma Wi-Fi.** La opción más sencilla. Móvil y ordenador deben estar en la misma red y no necesitas nada más.
2. **En casa y fuera.** Para usarlo desde la calle o el trabajo necesitas un servicio que cree un túnel seguro hasta tu ordenador. La opción recomendada es **Tailscale**:
   1. Descarga Tailscale desde tailscale.com/download e instálalo en el ordenador.
   2. Instálalo también en el móvil y entra con la **misma cuenta**.
   3. La app de Tailscale del ordenador muestra su nombre, algo como `mi-mac.tailnet.ts.net`. Escríbelo en el campo de dirección de Loro.
   
   También puedes usar un Cloudflare Tunnel o un dominio propio: escribe su dirección (por ejemplo `https://loro.tudominio.com`).
3. **Solo en este ordenador.** Nadie más puede conectar. Sirve para probar Loro en el navegador, pero la app del móvil no funcionará.

Si eliges una dirección de fuera de casa, Loro la incluye en el código QR de emparejamiento, así el móvil también la encuentra desde fuera.

### 8. Instalar la app Android y emparejarla

#### 8.1 Instalar el APK

La app Android se instala como archivo APK. Puedes obtenerla de estas formas:

- **Descargándola** de la página de [Releases](https://github.com/Izanx/Loro/releases) del proyecto: `Loro-<versión>-foss.apk`, con su suma de comprobación en el archivo `.sha256`.
- **Compilándola** desde el código: `./gradlew assemblePlayDebug` (o `assembleFossDebug` si prefieres la versión sin servicios de Google). El APK queda en la carpeta de salida de Gradle.
- **Recibiéndola** de quien la haya compilado.

Para instalarla en el móvil, copia el archivo APK al teléfono y ábrelo. Android pedirá permiso para instalar desde esa fuente: concédelo solo para ese archivo. Si usas un ordenador con cable, también puedes instalarla por adb.

#### 8.2 Emparejar con el código QR

1. Abre la app Loro en el móvil.
2. Añade el servidor. En la app, abre **Ajustes → Nodos y conexión**: el botón **Añadir** crea uno a mano y **QR** lo configura escaneando.
3. Elige **Scan QR** (en la app: «Escanear QR») y apunta a la pantalla del ordenador donde aparece el código del paso «Emparejar el móvil».
4. Cuando veas tus proyectos en la app, el emparejamiento está listo.

El código QR contiene la dirección de tu ordenador y un código de emparejamiento de un solo uso (no tu clave de acceso), así que no tienes que escribir nada. Caduca a los 2 minutos; si caduca, genera otro desde **Ajustes → Seguridad → Nuevo código (2 min)**.

Puedes revocar un móvil en cualquier momento desde **Ajustes → Seguridad → Dispositivos emparejados**, y crear dispositivos de solo lectura si quieres que alguien solo mire.

#### 8.3 Ver Loro desde el navegador del móvil

También puedes abrir la dirección de Loro en el navegador del móvil e introducir tu clave de acceso. No hace falta instalar la app.

### 9. Actualizar y desinstalar

#### 9.1 Actualizar Loro

- **El servidor, si lo instalaste con el comando:** en **Ajustes → Mantenimiento → Actualizaciones** (en la web) Loro avisa cuando hay una versión nueva y ofrece el botón **Actualizar ahora**. Descarga la versión nueva del repositorio del proyecto (GitHub), la instala en su propio entorno y se reinicia solo; tus datos no se tocan. Solo lo puede pedir el dueño y no empieza si hay una tarea en marcha o mensajes en cola. Con la opción **Actualizar sola cuando el servidor esté libre** (apagada por defecto), Loro lo hace él mismo: mira si hay versión nueva unos minutos después de arrancar y luego cada seis horas, y solo actualiza cuando no hay nada en marcha. Si prefieres hacerlo a mano, vuelve a ejecutar la orden de instalación (apartado 4.1): actualiza igual y sin tocar tus datos.
- **La app empaquetada (Loro.app en macOS, Loro.exe en Windows, loro-api en Linux):** también tiene el botón **Actualizar ahora**. Descarga de la versión publicada en GitHub el programa de tu sistema y su suma de comprobación; si la suma no coincide, no toca nada. Después sustituye el programa por el nuevo (guardando el anterior hasta que arranque el nuevo; si algo falla, lo devuelve), se cierra y se vuelve a abrir sola. Necesita poder escribir en la carpeta donde está instalada; si no puede, te lo dice y hay que actualizar a mano. La primera vez que tengas una versión con esta función hay que instalarla a mano; las siguientes se actualizan solas.
- **El servidor ejecutado desde el código fuente:** no se actualiza solo; actualiza el código con Git.
- **Los agentes:** desde **Ajustes → Mantenimiento** puedes ver la versión instalada y la última de cada agente, y actualizarlo con un botón. Loro no actualiza un agente mientras hay una tarea en marcha: espera a que termine.
- **La app Android:** instala el APK nuevo encima del anterior, igual que la primera vez; no se actualiza sola.

Tus datos siguen en `~/Library/Application Support/Loro` al actualizar.

#### 9.2 Desinstalar

**Si lo instalaste con el comando** (apartado 4.1), el mismo instalador lo quita: el programa, el comando `loro`, el arranque al iniciar sesión y el entorno. Si Loro está abierto, lo cierra él.

En macOS y Linux, en la Terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/Izanx/Loro/main/install.sh | sh -s -- --uninstall
```

En Windows, en PowerShell:

```powershell
$env:LORO_ARGS = '--uninstall'; irm https://raw.githubusercontent.com/Izanx/Loro/main/install.ps1 | iex
```

Tus datos se quedan. Para borrarlos también (configuración, conversaciones y claves de emparejamiento), añade `--purge`: `... | sh -s -- --uninstall --purge` en macOS y Linux, o `$env:LORO_ARGS = '--uninstall --purge'` en Windows. Te pide confirmar y **es irreversible**. Los datos están en `~/Library/Application Support/Loro` (macOS), `~/.config/loro` (Linux) o `%APPDATA%\Loro` (Windows).

En Windows, **cierra esa ventana de PowerShell antes de volver a instalar**: la variable `LORO_ARGS` se queda guardada en ella y la orden de instalación volvería a desinstalar.

**Si usas Loro.app en macOS:**

1. Sal de Loro desde el menú del loro (**Salir**).
2. Si Loro arranca solo al iniciar sesión, desactiva **Arranque automático** en el menú del loro antes de salir.
3. Arrastra Loro.app de Aplicaciones a la papelera.
4. Si quieres borrar también tu configuración, conversaciones y claves, borra la carpeta `~/Library/Application Support/Loro`. **Esto es irreversible.** Haz antes una copia de seguridad si la necesitas.
5. En el móvil, desinstala la app Loro como cualquier otra. Para que el ordenador deje de aceptarlo, revoca el dispositivo en **Ajustes → Seguridad** antes de desinstalar.

Los agentes (Claude Code, Codex, OpenCode, Antigravity) son programas aparte: si quieres quitarlos, hazlo con sus instrucciones.

### 10. Comprobar que todo funciona

Antes de dar por buena la instalación, haz esta prueba:

1. Con Loro abierto, abre el menú del loro en la barra de menús: la primera línea debe decir «Estado: En marcha».
2. Abre la web con **Abrir Loro Web** y comprueba que ves tus proyectos.
3. Escribe a tu agente una pregunta sencilla como «Explica en una frase qué hace este proyecto» y comprueba que responde.
4. Si tienes móvil, empareja la app y repite la pregunta desde él.

### 11. Solución de problemas habituales

**No conecta el móvil ni otro ordenador**
- Comprueba que Loro está abierto en el ordenador (icono del loro en la barra de menús).
- El móvil debe estar en la misma Wi-Fi, o tener activa tu VPN o Tailscale.
- Comprueba que el firewall de macOS no bloquea Loro (Ajustes del Sistema → Red → Firewall).
- Si cambiaste la clave, vuelve a emparejar con un código QR nuevo.

**Aviso de certificado en el navegador**
- Es normal con un certificado autofirmado (apartado 6.1). Continúa, o instala el certificado para que no vuelva a salir.
- Si el móvil no conecta por HTTPS, comprueba que escaneaste el código QR (el móvil confía en el certificado al escanearlo).

**Puerto ocupado**
- Loro usa el puerto 8765 por defecto. Si otro programa lo tiene ocupado, el servidor no puede usarlo. El instalador lo comprueba antes de empezar («El puerto 8765 está libre») y te avisa si no lo está; para cambiarlo, usa otro puerto en la configuración del servidor.
- Para averiguar qué lo usa, en la Terminal: `lsof -i :8765`. Si es otra copia de Loro, ciérrala. Si no, cambia el puerto con la variable `LORO_PORT` (o `--port` al arrancar desde el código).

**Motor no encontrado**
- Significa que Loro no encuentra el programa del agente. Comprueba que está instalado escribiendo su nombre en la Terminal (`claude`, `codex`, `opencode` o `agy`).
- Si está instalado en otra ruta, indícala en **Ajustes → Motores** o con su variable `LORO_*_BIN`.
- Si el agente dice que no tiene sesión iniciada, vuelve al apartado 2.3 y completa el inicio de sesión desde la Terminal.

**Falta Git**
- Muchas funciones (diffs, copias de trabajo, orquestador, tareas programadas) no funcionan sin Git. Instálalo (apartado 2.1) y reinicia Loro.

**Un proyecto no aparece**
- Solo aparecen las subcarpetas de las carpetas de proyectos que añadiste. Revísalas en **Ajustes → Proyectos y trabajo**.
- Si la carpeta está en Documentos, Escritorio o iCloud, comprueba el permiso de acceso completo al disco (apartado 3.1).

**No veo mis cambios de la app**
- Asegúrate de que la app y el servidor son de la misma versión. Actualiza ambos (apartado 9.1).

---

# 2. Conversar con los agentes

Este capítulo explica la pantalla de chat de Loro: dónde está cada cosa y para qué sirve. Loro tiene dos clientes de chat, la **web** (en el navegador del ordenador o del móvil) y la **app de Android**. Hacen lo mismo, pero no tienen exactamente la misma disposición. Cuando algo cambia de un sitio a otro, se indica en las subsecciones «En la web» o «En Android».

Los nombres entre comillas o en negrita son los textos que ves en pantalla en español.

---

### 2.1 Mapa rápido

En la web, la pantalla tiene tres zonas:

- **El menú lateral** (a la izquierda): proyectos, lista de conversaciones y el botón de nueva conversación.
- **El chat** (en el centro): la cabecera con el título de la conversación y los mensajes.
- **La barra inferior**: la caja de texto, el modelo y modo del agente, y los botones de dictar, hablar en Live y enviar.

A la derecha, en pantallas anchas, aparece el **panel de herramientas** (archivos, diffs, terminal…). En pantallas estrechas se abre encima del chat.

En Android, la lista de conversaciones está en un **cajón** que se abre desde el botón de menú de la barra superior. La barra superior, el chat y la barra inferior ocupan la pantalla principal.

---

### 2.2 La lista de conversaciones

#### En la web

El menú lateral tiene, de arriba abajo:

- **Nueva conversación** (icono de lápiz). Atajo: `Alt+N`.
- **Buscar conversaciones o proyectos**. Escribe para filtrar la lista. La búsqueda consulta el servidor, así que no depende solo de lo que se ve en pantalla.
- El selector de **motor del servidor**: el agente que sirve el chat (Claude, Antigravity, OpenCode, Codex…).
- La sección **Proyectos**. Cada proyecto es una carpeta de tu ordenador. El botón «Añadir o cambiar carpeta del proyecto» (icono de carpeta nueva) añade otra. Cada proyecto se puede plegar.
- La sección **Conversaciones**, con los botones **Actualizar conversaciones** y **Ordenar por**.

Dentro de **Conversaciones**, la lista se reparte en grupos que se pliegan y despliegan: **Te esperan** (el agente necesita algo de ti), **Fijadas**, **Recientes** y **Archivadas**. La opción **Agrupar por proyecto** separa la lista por carpeta.

Para trabajar con una conversación:

- **Abrirla**: pulsa su título. Loro recuerda dónde te quedaste leyendo en cada conversación y vuelve a ese punto al abrirla de nuevo.
- **Su menú**: se abre con el clic derecho o con una pulsación larga (en el móvil). El menú tiene **Abrir**, **Abrir en una segunda columna** (solo en pantallas anchas y con el mismo motor), **Renombrar**, **Regenerar título**, **Notas…**, **Resumir**, **Fijar** o **Desfijar**, **Copiar título**, **Archivar** o **Desarchivar**, y **Eliminar**.
- **Renombrar**: cambia el título que ves en la lista. **Regenerar título** pide a Loro uno nuevo.
- **Fijar**: la conversación sube a **Fijadas**. Sirve para las que usas todos los días.
- **Archivar**: la quita de la lista principal sin borrarla. La encuentras en **Archivadas** y ahí puedes **Desarchivar**.
- **Eliminar**: pide confirmación con «¿Eliminar esta conversación?». En Android, el aviso dice que no se puede deshacer. Úsalo solo cuando de verdad no la necesites.

Las acciones de renombrar, regenerar título y archivar están en el menú de la conversación («⋯»).

#### En Android

El cajón de conversaciones agrupa las conversaciones por estado. En el código, los grupos son estos, en este orden: primero las que esperan algo de ti o terminaron con problema; después las que están en curso; luego las que tienen cambios para revisar o están terminadas; después **Fijadas**; y por último el resto. Se llaman **Te necesitan**, **Trabajando**, **Para revisar**, **Fijadas** y **Recientes**.

Para gestionar una conversación, mantén pulsada su fila. Se abre el menú **Opciones de la conversación**, con las mismas acciones que en la web. Pulsar la fila la abre.

<img src="screenshots/guia/cajon.png" width="260" alt="El cajón de Android: motores, proyectos y conversaciones">

#### Proyectos y carpetas

Cada conversación pertenece a un proyecto: la carpeta donde el agente lee y escribe. En la web, el proyecto activo aparece en el menú lateral y en el diálogo de modelo y modo. En Android, cambiar la carpeta de trabajo está en **Más opciones**, con **Establecer ubicación de trabajo**. El atajo `Alt+P` abre la lista para **abrir otro proyecto**.

En la web, las carpetas recuerdan si estaban plegadas y el ancho que les diste. Android también recuerda lo que dejaste plegado o con qué anchura.

#### Recientes y «Te esperan»

- **Recientes**: las conversaciones que usaste por última vez, arriba.
- **Te esperan**: las que tienen algo pendiente de ti. Es el primer grupo, y en la web también aparece en el buzón **Actividad**, que muestra qué espera tu decisión y qué ha pasado en los últimos turnos. Se abre con el icono de bandeja o con `Alt+I`.

Si hay algo esperando, el contador de **Te esperan** lo indica.

---

### 2.3 La cabecera del chat

#### En la web

La cabecera queda encima de los mensajes. De izquierda a derecha:

- **Mostrar u ocultar el menú** (`Alt+B`).
- El **título** de la conversación.
- **Modo seguro** (icono de escudo): cuando está activo, el agente te pide permiso antes de acciones sensibles. El texto de ayuda es «Modo seguro: pedir permiso antes de acciones sensibles». El botón cambia de aspecto cuando está encendido.
- **Vista dividida** (icono de columnas): abre una segunda conversación al lado, con su propio chat y su propia caja de texto. Solo en pantallas anchas.
- **Buscar en esta conversación** (lupa): `Ctrl+F` en Windows y Linux, `⌘F` en Mac.
- **Configurar orquestador** y el aviso de **Sugerencias del orquestador**, cuando el orquestador tiene algo que revisar (ver el capítulo del orquestador).
- **Conocimiento**: la memoria compartida del agente y sus skills.
- **Más** (`more_horiz`): **Compactar la conversación** (si el motor lo permite), **Continuar con otro agente**, **Qué se envía al agente**, **Qué se envía por defecto** y **Exportar conversación (.md)**.
- **Actividad** (bandeja de entrada): lo que espera por ti y lo que ha pasado.
- **Lectura automática (TTS)** (icono de altavoz): lee las respuestas en voz alta (§2.9).
- **Cambiar claro o oscuro** (icono de sol o luna).
- **Más opciones** (tres puntos verticales) y **Ajustes**.

En pantallas estrechas, varias de estas acciones se agrupan en el menú de opciones o en una hoja de acciones.

#### En Android

La barra superior del chat tiene:

- **Menú** (tres rayas): abre el cajón de conversaciones.
- Un distintivo de conexión, **Conectado** o **Sin conexión**. Sin conexión, los mensajes se guardan en cola y salen al volver la red.
- **Herramientas del proyecto**: archivos, cambios de Git, terminal y lo demás del proyecto.
- **Lectura TTS** o **Silenciar voz**: activa o silencia la lectura en voz alta.
- **Más opciones**: **Establecer ubicación de trabajo**, **Configurar orquestador**, compactar, continuar con otro agente, exportar y el resto de acciones de la conversación.

---

### 2.4 Los mensajes

Cada turno tiene dos partes: el mensaje que escribiste y la respuesta del agente.

#### Tu mensaje

Tu mensaje aparece en una burbuja con su texto y las imágenes o archivos adjuntos. En la web, una imagen se abre a pantalla completa al pulsarla. Al mantener o pasar el ratón sobre el mensaje aparecen sus acciones:

- **Copiar mensaje**.
- **Citar**: pone el texto como cita en la caja de texto para responder a esa parte. Se quita con **Quitar la cita**.
- **Editar y reenviar**: cambia el texto y lo envía como un turno nuevo.
- **Guardar como prompt**: lo añade a la biblioteca de prompts (§2.8).
- **Ramificar desde aquí**: crea una conversación nueva que empieza en este mensaje. La original no cambia (§2.5).

#### La respuesta del agente

La respuesta lleva el icono del loro. Mientras trabaja, el mensaje muestra **Pensando…**, y después el texto llega poco a poco.

Debajo de cada respuesta hay una fila de acciones:

- La **hora** del mensaje.
- **Escuchar** (leer en voz alta) y **Copiar**.
- **Regenerar**: vuelve a generar la respuesta a tu mismo mensaje.
- **Reintentar con otro modelo**.
- **Salió bien** y **Salió mal**: valoración de la respuesta.
- **Guardar como memoria**: guarda un dato de la respuesta en la memoria compartida (§2.3).
- **Qué significan estos tokens**: explica el consumo de esa respuesta. Un token es, más o menos, tres cuartas partes de una palabra. Se separa lo que el agente leyó por primera vez (lo nuevo) de lo que releyó de la caché.

Si la respuesta incluye código, se muestra con formato. Los bloques de código tienen un botón **Copiar** y, en la web, **Descargar**. Los diagramas Mermaid se dibujan en la conversación; en Android, **Ver diagrama** y **Ampliar diagrama** los muestran a pantalla completa.

#### Pasos y herramientas

Mientras el agente trabaja, cada turno muestra sus **pasos**: las herramientas que usa, los comandos que ejecuta y los archivos que lee o cambia. Cada paso lleva un icono de estado:

- Un **círculo girando** indica un paso en curso.
- Un **check verde** indica un paso terminado.
- Una **marca roja** indica un paso fallido.

Pulsa un paso para ver su detalle completo. **Mostrar más** y **Ver todo** despliegan lo que está oculto. En Android, la píldora de pasos resume lo que hizo el turno («N pasos completados») y se despliega al pulsarla.

Las herramientas que corrieron a la vez se agrupan como «N en paralelo».

Si el agente hace una lista de tareas, aparece dentro de la respuesta con lo hecho y lo pendiente.

![Un turno con los pasos en directo y los archivos cambiados](screenshots/03-working.png)

#### Cambios de un turno y diffs

Cuando el agente cambia archivos, la respuesta incluye la lista de **archivos modificados**. Pulsa uno para ver su **diff**: las líneas quitadas y las añadidas. En la web, **Ver diff** abre el visor, y en Android también. Desde el visor puedes aprobar o descartar los cambios, o dejar comentarios de revisión que se envían al agente.

![Archivos modificados y visor de diff](screenshots/04-diff.png)

#### Preguntas del agente

A veces el agente pregunta antes de seguir. La pregunta aparece encima de la caja de texto, con sus opciones como botones.

- Elige una opción, o varias si la pregunta lo permite.
- Si ninguna sirve, escribe tu respuesta en **Escribe tu respuesta**.
- Pulsa **Enviar respuestas** para contestar. **Dejar de responder a esta pregunta** lo cancela.

Las respuestas se envían como texto normal dentro de la conversación.

#### Permisos

Cuando el agente necesita permiso para una acción sensible (ejecutar un comando, escribir en un archivo, enviar algo a Git), la barra sobre la caja de texto muestra el permiso con sus botones:

- **Aprobar**: deja seguir al agente.
- **Rechazar**: no deja hacerlo. En Android, **Rechazar y decirle qué hacer** permite escribir qué quieres en su lugar, y se envía al agente.

Mientras espera, la conversación figura como **Esperando tu permiso** en la lista. Con el modo seguro activo, el agente pide permiso también en acciones que de otro modo haría solo.

En Android, si la app está en segundo plano, el permiso llega como notificación con los botones **Permitir** y **Denegar** (§2.12).

#### Avisos dentro del chat

- **Respuesta parada**: aparece cuando detienes al agente. El texto que llegó se conserva.
- **Sin cuota**: el motor se ha quedado sin cuota. Loro dice que el turno se reanuda solo cuando el motor vuelva a tener cuota. Puedes elegir otro motor o esperar.
- **Hay que volver a iniciar sesión**: el motor necesita que entres otra vez en Ajustes → Motores.
- Los **avisos** flotantes del chat se descartan con **Cerrar aviso** o arrastrándolos hacia un lado.

---

### 2.5 Conversación larga, notas y ramas

#### «Conversación larga» y compactar

Cuando la conversación se llena, aparece el aviso **Conversación larga**, con el texto «Esta conversación se está llenando» y el porcentaje que ocupa en la memoria de trabajo del agente. Tienes tres salidas:

- **Compactar la conversación** («Compactar ahora» en el aviso): el agente resume lo importante y sigue con ese resumen. Cada turno siguiente cuesta menos. En el hilo queda la marca **Contexto compactado aquí**.
- **Nueva conversación**: si cambias de tema, empezar de cero es más barato.
- **Continuar con otro agente**: pasa la tarea a otro motor. Está en el menú «Más».

El botón **Entendido** cierra el aviso sin hacer nada.

Loro no compacta por su cuenta: solo cuando lo pides, con el botón del aviso, desde el menú o con el comando `/compact` (§2.7).

#### Notas de la conversación

Las **notas** son un texto que acompaña a la conversación, y que el agente recibe en cada turno como recordatorio. Se abren con **Notas…** en el menú de la conversación.

- Escribe lo que el agente debe tener siempre presente.
- La opción **Incluir las notas al comienzo de cada turno** decide si se envían. Las notas ocupan parte de la memoria del agente, así que conviene que sean breves.
- Las notas no se escriben en los registros del servidor.

**Resumir** (en el menú de la conversación) pide al agente un resumen de la conversación. Usa un pequeño turno de tu cuota, y el texto avisa de ello. El resumen queda guardado en la conversación. Si todavía no hay ninguno, aparece «Esta conversación aún no tiene resumen.»

#### Ramas y copias

Una **rama** es una conversación nueva que parte de un mensaje anterior. Se crea con **Ramificar desde aquí** y no cambia la conversación original. Sirve para probar otro camino sin perder el que ya tenías.

Una **copia** es una conversación nueva con el mismo contexto. **Seguir en una copia** la crea cuando la actual no puede continuar: por ejemplo, si el proyecto está en solo lectura, Loro ofrece seguir en una copia. Si se rechaza un mensaje que estaba en cola, también puede enviarse a una copia o devolverse a la caja de texto.

---

### 2.6 La caja de texto y la barra inferior

La caja de texto está en la parte inferior, dentro de una tarjeta. Su texto de ayuda es «Ask Loro…» en la web (y «Pregunta al Loro…» en Android). Tiene, de izquierda a derecha:

- **+** («Adjuntar archivo, imagen o prompt»): abre el menú de adjuntos y los prompts guardados (§2.6.2).
- **La caja de texto**: **Enter** envía; **Shift + Enter** hace un salto de línea.
- **Modelo y modo** (la píldora, por ejemplo «Auto»): pulsarla abre el selector (§2.6.1).
- **Dictado por voz** (icono de micrófono): convierte tu voz en texto dentro de la caja (§2.9).
- **Loro Live** (icono de onda): abre el modo de voz continua (§2.10).
- **Enviar** (icono de enviar). Mientras el agente trabaja, el botón se convierte en **Detener respuesta** (icono de cuadrado).

Encima de la caja pueden aparecer, cuando hay algo que mostrar: la **cola** de mensajes (§2.6.3), la barra del **orquestador** (si está activo), y la barra de **permisos y preguntas** (§2.4).

#### En Android

La barra inferior tiene las mismas piezas en una tarjeta: **Adjuntar**, la caja de texto, la píldora **Elegir modelo y modo**, **Dictar**, **Loro Live** y **Enviar** (que pasa a **Detener** mientras el agente trabaja). Encima aparecen la cola (**En cola**), los adjuntos pendientes y los avisos.

La hoja de adjuntos ofrece **Cámara**, **Galería**, **Archivo** y **Carpeta de proyecto**. Las imágenes pasan antes por una pantalla de revisión, donde puedes quitar alguna o editarla.

#### 2.6.1 Modelo, modo y esfuerzo

Pulsa la píldora de modelo y modo para abrir el diálogo de modelo y contexto (en la web, **Configuración de agente y contexto**). Ahí eliges:

- **Motor**: el agente que sirve la conversación.
- **Modelos disponibles**: el modelo concreto, con el nombre y la versión que le da su motor. El predeterminado dice cuál es.
- **Esfuerzo de razonamiento**: cuánto piensa el modelo antes de responder. Los niveles son los que admite cada modelo (por ejemplo, Bajo, Medio y Alto).
- **Modo de ejecución**. En la web hay tres:
  - **Auto**: «Ejecuta directo». El agente actúa sin pedir confirmación, salvo lo que exija el modo seguro.
  - **Plan**: «Solo diseña plan». El agente propone un plan y no cambia nada hasta que lo apruebes.
  - **Accept Edits**: «Pide OK por archivo». El agente puede escribir, pero cada archivo espera tu aprobación. No aparece con OpenCode.
- **Límites de uso**: la cuota que queda por modelo, con su botón de actualizar.
- **Adjuntar al contexto**: archivos o diffs del proyecto que van con el mensaje.
- **Proyecto activo**: la carpeta en la que trabaja la conversación.

En Android, la hoja **Elegir modelo y modo** trae agente, modelo y modo de ejecución. Los modos son plan («Diseña plan»), cambios («Acepta cambios») y automático.

Los modos de plan y de aprobación por archivo sirven para revisar antes de que cambie algo. Úsalos en proyectos delicados.

#### 2.6.2 Adjuntar archivos, imágenes y prompts

En la web, el botón **+** muestra:

- **Subir archivo o imagen**: elige archivos de tu equipo o del móvil.
- **Prompts guardados**: abre la biblioteca de prompts (§2.8).

Antes de enviar, cada adjunto aparece como miniatura o como chip con su nombre. Una imagen se puede editar con **Editar imagen**: el editor de capturas permite recortarla o dibujar sobre ella. El agente recibe la versión editada.

Si una imagen ya no está en el servidor, aparece «Esta imagen ya no está en el servidor»: hay que volver a adjuntarla.

#### 2.6.3 Cola de mensajes

Si escribes mientras el agente trabaja, el mensaje no se pierde: entra en la **cola**, bajo el título **En cola**. Cada elemento tiene sus botones:

- **Enviar ya**: interrumpe el turno en curso y envía este mensaje cuando el agente confirma que se ha parado. No hay una espera fija.
- **Editar**: cambia el texto o los adjuntos del mensaje en espera.
- **Quitar**: lo borra de la cola.
- **Pausar** y **Reanudar**: detienen o reanudan el envío de la cola. Con la cola en pausa, el aviso dice que no se envía nada hasta que la reanudes.
- **Vaciar**: borra toda la cola.
- **Plegar la cola** y **Mostrar la cola**: ocultan o muestran la lista.

Un mensaje en espera por falta de cuota se queda esperando y sale solo cuando el motor vuelve a tener cuota.

Si el mensaje está en otra conversación abierta, aparece como **Pendiente en otro chat**.

Si se pierde la conexión, lo que escribes se guarda en el navegador o en el teléfono y se envía al volver la red. Los mensajes que recuperas tras recargar la página **no salen solos**: esperan a que los revises.

#### 2.6.4 Borradores e historial de envíos

Lo que escribes sin enviar se guarda como **borrador** en cada conversación. Al volver a ella, el texto está donde lo dejaste. No hay botón para esto.

Con la flecha **arriba** en una caja vacía recuperas tus últimos envíos, del más reciente al más antiguo.

#### 2.6.5 Cuota

La barra inferior muestra la **cuota** del modelo activo cuando el motor la informa: cuánto se ha usado y cuándo se renueva. La cuota se cuenta por modelo, no por conversación; por eso cambia según el modelo y el modo que elijas. Si se agota, el aviso **Sin cuota** explica que el turno espera o que puedes elegir otro motor.

---

### 2.7 Comandos con barra (/)

Escribe `/` al principio de la caja de texto para abrir el menú de **comandos y prompts**. La paleta de comandos de la web, que se abre con `Ctrl+K` o `⌘K`, es otra cosa: sirve para ir a una conversación, un proyecto o un archivo (§2.13).

Hay tres grupos de comandos.

#### Comandos de Loro (sin gastar turno)

Los resuelve Loro en el servidor, sin pedir nada al agente:

- `/estado`: muestra la rama del proyecto y los cambios de Git.
- `/tests`: ejecuta las pruebas del proyecto.
- `/lint`: ejecuta la comprobación de estilo del proyecto.
- `/run`: ejecuta el proyecto.
- `/diffs`: abre los cambios pendientes del proyecto.
- `/prompts`: abre la biblioteca de prompts.
- `/ayuda`: lista los comandos disponibles para el motor activo.

`/tests`, `/lint` y `/run` usan los comandos que el proyecto tenga definidos (en `.loro.json` o en `package.json`). Si no hay ninguno, Loro lo dice. Un comando nuevo o cambiado se muestra primero y solo se ejecuta cuando lo repites: así el agente no puede cambiar en silencio lo que se ejecuta.

#### Comandos del motor

Son los del propio agente. Solo funcionan si los escribes al principio del mensaje, y cambian según el motor:

- **Claude**: `/compact` (compacta el historial), `/context` (qué ocupa el contexto), `/cost` (uso y cuota de la cuenta), `/mcp` (ver y gestionar los servidores MCP), `/review` (revisar cambios o un pull request), `/security-review` (revisar los cambios pendientes por problemas de seguridad) e `/init` (crear el `CLAUDE.md` del proyecto).
- **Antigravity**: `/plan`, `/compact`, `/grill-me` (entrevista rápida para afinar decisiones), `/boost` (más profundidad y comprobación), `/learn` (guardar una lección para más adelante), `/goal` (modo autónomo hasta cumplir el objetivo), `/teamwork` (coordinar un equipo de agentes) y `/browser` (el navegador integrado de Antigravity).
- **OpenCode** y **Codex**: `/compact`.

#### Prompts guardados

Cada prompt guardado aparece también como comando, con su nombre convertido en barra: un prompt titulado «Revisar tests» se usa como `/revisar-tests`. Si el nombre ya existe, se añade «-prompt».

En la web, los comandos se buscan mientras escribes. Elige uno con **Enter** o con un clic.

![Los comandos que salen al escribir /](screenshots/guia/comandos.png)

---

### 2.8 Biblioteca de prompts

La **biblioteca de prompts** guarda textos que usas a menudo. Se abre con **Prompts guardados** desde el botón **+**, con el comando `/prompts` o desde el menú de opciones.

- **Guardar**: desde un mensaje tuyo, con **Guardar como prompt**, o creándolo en la biblioteca.
- **Usar**: lo insertas en la caja de texto o lo envías como comando.
- **Plantillas**: algunos prompts tienen variables que se rellenan al usarlos. Las variables automáticas se completan solas.

Los prompts son una lista para tu uso. Si una instrucción debe valer para un proyecto concreto, conviene guardarla en la memoria compartida (Conocimiento) del agente, no en la biblioteca: los prompts guardados valen para todos los proyectos.

---

### 2.9 Dictado por voz y respuesta hablada

#### Dictado

El botón de **micrófono** («Dictado por voz») convierte tu voz en texto dentro de la caja. Pulsa para empezar y pulsa otra vez para terminar. El texto aparece en la caja sin enviarse: tú decides cuándo mandarlo. Si está activado el envío automático al terminar de dictar, Loro lo envía al terminar de dictar. En **Live** puedes elegir una cuenta atrás de hasta unos segundos antes del envío.

En la web, el dictado usa el reconocimiento de voz del navegador cuando lo hay, o el reconocimiento del servidor (Whisper) en otro caso. En Android usa el reconocedor del sistema o el del servidor. Las palabras que el reconocedor suele fallar se corrigen con el diccionario de voz de Ajustes.

Algunas órdenes habladas las resuelve Loro sin gastar turno del agente, como «abre la terminal», «muestra los cambios», «abre los archivos» o «qué me espera». Funcionan en español e inglés.

#### Respuesta hablada

- **Lectura automática (TTS)**: lee cada respuesta cuando termina. En la web se activa en la cabecera; en Android, con **Lectura TTS**.
- **Escuchar**: lee una respuesta concreta desde su fila de acciones.
- **Silenciar voz**: para la lectura. En Android, el mismo botón silencia la voz.

La voz y la velocidad se eligen en Ajustes, en la sección de voz. No se leen las partes internas de Loro (memorias, propuestas, marcas de archivo).

---

### 2.10 Modo Live por voz

Live es una conversación de voz continua: hablas, el agente responde en voz alta y puedes seguir hablando sin tocar la pantalla. Se abre con el icono de onda de la barra inferior o con `Alt+V`. El texto de la pantalla de inicio es «Modo Live»; la pantalla se titula **Loro Live**.

Sus partes son:

- **Estado**: «Ready to listen» en la web, traducido a «Listo para escuchar» en pantalla, y el consejo «Toca el micrófono para hablar con Loro». El micrófono inicia, interrumpe o pausa.
- **Transcripción**: lo que dices aparece como **Tú** y la respuesta como **Loro**.
- **Pausa antes de enviar**: el mensaje se envía cuando hay silencio. Los botones **Pausa más corta** y **Pausa más larga** cambian el tiempo de espera; el rango va de 1 a 8 segundos y el valor por defecto en la web es de 4.
- **Cuenta atrás**: antes de enviar, Loro cuenta. **Cancelar** lo detiene, y **Editar** cambia el texto antes de mandarlo.
- **Silenciar el aviso de envío** (sonido de envío) y **Silenciar respuesta**.
- **Adjuntar foto o cámara**: añade una imagen al mensaje de voz.
- **Cerrar Loro Live**: sale del modo.

Live mantiene la pantalla encendida mientras está activo. En Android, si la pantalla se bloquea, el micrófono puede cortarse, y Loro dejaría de oírte hasta que desbloquees.

Con auriculares, Live funciona mejor, porque el micrófono no capta la respuesta de Loro. Sin ellos, puedes interrumpir al agente hablando. En Android, cuando la salida de audio devuelve el sonido al micrófono (Bluetooth del coche, por ejemplo), Loro no interrumpe, para no oírse a sí mismo.

Mientras el agente tarda, Loro dice frases cortas de progreso, para que no quede en silencio.

---

### 2.11 Estados de la conversación y avisos

Cada conversación muestra un estado con su icono, en la lista y en la cabecera. En la web, los estados se llaman así:

- **Procesando** («Working»): el agente trabaja. Si cierras la app, Loro sigue el turno en segundo plano y te avisa al terminar.
- **Te esperan** («Waiting for you»): el agente necesita algo de ti (una respuesta, un permiso o una elección). Es el estado que más atención pide, y aparece primero.
- **Cambios esperando tu aprobación**: el agente ha terminado y hay cambios que todavía no han llegado al proyecto. Revísalos y aprueba o descarta.
- **Terminó con un problema** («Ended with a problem»): el turno acabó con error. Loro indica qué falló y ofrece reintentar o ver la tarea.
- **Terminado** («Finished»): el turno acabó bien.
- **Libre** («Idle»): no hay nada en curso.

**En la pestaña del navegador** (web) también se ve cómo va la conversación abierta: el título empieza por **Trabajando**, **Te necesita**, **Terminado**, **Error** o **Sin cuota**, y el icono del loro lleva un punto azul, ámbar, verde o rojo. Terminado, Error y Sin cuota solo aparecen si el turno acaba mientras miras otra pestaña, y se quitan al volver.

Cuando el agente termina con cambios sin aprobar, la conversación muestra **Revisar** y **Aprobar**. En Android, el resumen de cambios aparece como **Cambios del borrador**.

Los avisos aparecen en la parte superior del chat o encima de la caja de texto. Se descartan con **Cerrar aviso** o arrastrándolos a un lado. Algunos te ofrecen una salida, como **Otro agente**, **Seguir** o **Continuar**.

El aviso **Tarea en curso en otra conversación** significa que hay un turno activo en otro chat del mismo proyecto. Puedes ir a él con **Ir a su conversación**.

---

### 2.12 Notificaciones y avisos del sistema

#### En la web

Si el navegador tiene permiso para notificaciones, Loro avisa al terminar un turno cuando la página no está a la vista. Un permiso o una pregunta pendientes también pueden avisarte. El aviso se cierra solo al volver a la pestaña. Las notificaciones se activan en **Ajustes → Apariencia** («Avisos»), y el navegador te pide permiso.

#### En Android

- **Tareas**: avisa cuando una tarea termina, aunque la app esté en segundo plano. Mientras la tarea sigue, aparece una notificación en curso.
- **Decisiones**: avisa de los permisos y las preguntas pendientes. La notificación de permiso tiene los botones **Permitir** y **Denegar**, para contestar sin abrir la app.
- Si ya estás viendo esa conversación, no te avisa de lo que ya has visto.

El seguimiento en segundo plano se detiene solo: al volver a la app, al terminar el turno o al cumplirse dos horas. Si el servidor no responde durante unos dos minutos, Loro deja de seguir la tarea.

Si Android ha desactivado los avisos de Loro, la app lo indica. Los canales de avisos se ajustan en los ajustes del sistema.

---

### 2.13 Atajos de teclado y paleta de comandos (web)

«Mod» es `⌘` (Cmd) en Mac y `Ctrl` en Windows y Linux. Las letras se leen por la tecla física, así que funcionan con cualquier distribución de teclado.

Chat:

- `Alt+N`: nueva conversación.
- `Alt+]` y `Alt+[`: siguiente y anterior conversación abierta.
- `Mod+F`: buscar en esta conversación.
- `Alt+S`: detener al agente.
- `Alt+M`: cambiar modelo y esfuerzo.
- `Alt+V`: abrir Loro Live.

Navegación:

- `Mod+K`: ir a una conversación, proyecto o archivo.
- `Alt+P`: abrir otro proyecto.
- `Alt+I`: abrir la actividad.
- `Alt+,`: ajustes.

Diseño:

- `Alt+B`: mostrar u ocultar el menú.
- `Alt+T`: mostrar u ocultar el panel de herramientas.
- `Alt+Z`: modo foco (sin menú ni herramientas).
- `Alt+Shift+D`: densidad compacta o normal.
- `Alt+Shift+L`: claro u oscuro.

Herramientas:

- `Alt+E`: archivos.
- `Alt+G`: diffs.
- `Alt+R`: terminal.
- `Alt+W`: vista previa.
- `Alt+Shift+T`: expandir las herramientas.

Ayuda:

- `?`: lista de todos los atajos.

Los atajos se cambian en Ajustes, en la sección de chat. Si dos acciones usan la misma combinación, Loro lo indica.

En la caja de texto: **Enter** envía, **Shift+Enter** salta de línea y `/` abre los comandos.

#### Paleta de comandos

Pulsa `Mod+K` (o el botón de búsqueda del menú). La paleta busca por nombre entre:

- **Acciones**: nueva conversación, ajustes, cambiar de tema, etc.
- **Conversaciones**: abiertas o recientes.
- **Proyectos**, con la etiqueta «Proyecto».
- **Archivos** del proyecto, con la etiqueta «Archivo».

Escribe unas letras y pulsa **Enter**. Las flechas mueven la selección.

---

### 2.14 Diferencias entre web y Android

- **Lista de conversaciones**: en la web, una columna lateral que se pliega y se ensancha. En Android, un cajón que se abre desde el menú.
- **Menú de una conversación**: en la web, clic derecho o pulsación larga. En Android, pulsación larga en la fila.
- **Vista dividida**: solo en la web, en pantallas anchas.
- **Atajos de teclado y paleta** (`Mod+K`): solo en la web.
- **Modo seguro**: en la web es un botón de la cabecera. En Android, el permiso llega en cada acción, y el modo seguro se cambia en **Ajustes → Seguridad**.
- **Diffs y terminal**: en la web, en el panel de herramientas de la derecha. En Android, a pantalla completa desde **Herramientas del proyecto**.
- **Notificaciones**: en la web, las del navegador. En Android, las del sistema, con botones de permiso.
- **Modos de ejecución**: en la web, Auto, Plan y Accept Edits. En Android, Plan, Cambios y Auto. Los nombres cambian, pero la idea es la misma.
- **Modelo y modo**: en la web, un diálogo grande. En Android, una hoja con agente, modelo y modo.

---

### 2.15 Si algo no aparece

- Si no ves la lectura automática ni Live, revisa que el navegador o la app tengan permiso de micrófono y de audio, y la sección de voz en Ajustes.
- Si la lista no se actualiza, pulsa **Actualizar conversaciones**. Si la conexión cae, el icono de conexión se vuelve ámbar y el aviso ofrece **Reintentar**.
- Si un comando de barra no funciona, comprueba que lo escribiste al principio del mensaje.
- Si el agente no responde, mira el estado: **Te esperan** significa que tiene una pregunta o un permiso pendiente.

### 2.16 Fiarte de lo que dice el agente

Un agente puede decir «las pruebas pasan» sin haberlas pasado, o repetir el mismo error diez veces. Loro tiene varias ayudas para que no tengas que creerle a ciegas.

#### Libro de pruebas

Cuando una respuesta dice que **las pruebas pasan**, que **compila** o que **el lint está limpio**, debajo aparece una tarjeta, **Libro de pruebas · probado: N · sin probar: N**. Cada afirmación dice qué orden de ese **mismo turno** la demuestra, o por qué no te puedes fiar:

- **Probado:** la orden se ejecutó en este turno y terminó bien.
- **Falló:** la orden se ejecutó y falló.
- **No se puede confirmar:** la orden se ejecutó de una forma que podría esconder un fallo (por ejemplo, con `|| true`) y su salida no dice cómo acabó. No significa que haya fallado.
- **Solo una parte:** solo se ejecutó una parte (unas pruebas concretas, no todas).
- **Antes del último cambio:** se ejecutó, pero después se cambiaron archivos.
- **Sin comprobar:** nada la ejecutó en este turno.

También avisa si las pruebas que se pasaron no tocan los archivos que se cambiaron. Si la tarjeta sale en naranja, abre la orden que cita antes de dar el trabajo por bueno.

#### Contrato de la tarea

En el menú **+** de la caja de texto, **Con contrato** convierte lo que escribes en **criterios de aceptación**. Cada criterio tiene **Qué tiene que cumplirse** y la **Orden que lo demuestra (termina con 0)**. Los propone el motor de la conversación; si ninguno puede, se parte de las comprobaciones del propio proyecto. Puedes **Añadir criterio**, **Quitar criterio** y cambiar lo que quieras: apruebas qué tiene que cumplirse, no cómo.

Al pulsar **Empezar con este contrato**, después de cada respuesta Loro ejecuta esas órdenes en el proyecto (o en su copia). Si alguna falla, le pide al agente que lo arregle, hasta tres rondas. El contrato aprobado solo vale para ese proyecto y esa conversación, y aprobarlo desde otro dispositivo exige la terminal remota.

#### Detective de bucles

Si el agente ejecuta la misma orden, falla de la misma forma una y otra vez y cambia archivos entre medias, aparece **Parece que se repite**: «La orden `…` ha fallado N veces de la misma forma». Tú decides: **Seguir**, **Cambiar de enfoque** (con **Dile qué probar en su lugar**, el turno se reinicia con tu nota) o **Detener**. Loro solo avisa: nunca para nada por su cuenta. Se enciende o se apaga en Ajustes › Automatización, «Vigilar los bucles».

#### Contenido de fuera

Cuando un turno lee una página web o usa una herramienta MCP de otro, lo que leyó puede llevar instrucciones escondidas. Desde ese momento, el Git de Loro que escribe y las órdenes del proyecto **te piden permiso antes**, también en el modo automático.

#### Cortes del fabricante

Si el fabricante del motor corta una respuesta con sus controles de seguridad (una negativa de Claude, un «posible riesgo de ciberseguridad» de Codex), el turno termina diciéndolo, y que **no es un fallo de Loro**, en vez de parecer terminado.

#### Tareas largas que siguen tras un corte

En una tarea larga, el agente apunta dónde está («Guardar en qué punto están las tareas largas», en Automatización). Si el turno se corta por cuota, un reinicio o un cambio de modelo, el siguiente sigue desde ahí.

#### Órdenes en segundo plano

Un turno que ya contestó pero aún espera órdenes que dejó corriendo lo dice: **Esperando órdenes en segundo plano…**, con un botón **Detener las órdenes**. **Detener** pregunta antes de terminarlas, y un mensaje en cola dice que espera a que acaben.

---

# 3. El orquestador

Este capítulo explica el orquestador de Loro: qué es, cuándo conviene usarlo, cómo se monta un equipo de agentes, cómo se sigue su trabajo y qué hacer cuando algo se atasca. Los nombres de botones, pestañas y textos son los que ves en pantalla. Cuando la web y la app Android se comportan distinto, se indica con **En la web** y **En Android**.

Si ya usas el chat normal, te resultará familiar: el orquestador usa las mismas burbujas, los mismos pasos y la misma cola de mensajes.

---

### 3.1 Qué es el orquestador

Un chat normal habla con un solo agente. Ese agente lee, escribe y ejecuta todo por sí mismo.

El **orquestador** reparte el trabajo entre varios agentes. Funciona así:

- Hay un **agente principal**. Es con quien hablas. Entiende tu petición, decide qué partes hacer, reparte encargos y, al final, te resume el resultado.
- Hay uno o más **ejecutores**. Son agentes de un equipo que el principal puede usar. Cada ejecutor recibe un **encargo** concreto (una tarea con sus instrucciones), trabaja en el proyecto y devuelve un **informe**.
- Opcionalmente, hay un **revisor final**: un agente de solo lectura que lee el cambio antes de que te llegue la respuesta final. Si puede, es de otro motor distinto al que escribió.

Loro se encarga de lo que hay entre medias: elige qué ejecutor hace cada encargo según sus aptitudes, su coste y su cuota; lo lanza; recoge el informe; comprueba la tarea si lo pediste; y avisa cuando algo necesita tu decisión.

Desde fuera, una orquestación es **una conversación más**. En la lista de conversaciones aparece igual que cualquier otra, con el chip **Orquestador** en el selector de motor (En la web) o como motor dentro del selector de modelo y modo (en Android). Lo que cambia es lo que ves dentro: encargos, estados de cada ejecutor y tarjetas de decisión.

![El orquestador con dos ejecutores](screenshots/08-orchestrator.png)

#### Diferencia con los subagentes

Algunos motores pueden lanzar subagentes dentro de un mismo chat. El orquestador es distinto: los ejecutores son **agentes del equipo que tú configuras**, con su propio motor, modelo, aptitudes y cuota, y cada encargo queda registrado, con su informe, sus archivos y su coste. Si solo quieres que un agente haga una cosa rápida, el chat normal basta.

---

### 3.2 Cuándo usarlo y cuándo no

**Úsalo cuando:**

- La tarea tiene **partes independientes** que pueden hacerse a la vez (por ejemplo, tres pantallas que no se tocan entre sí). Con «Trabajar en paralelo», cada parte corre en su propia copia de Git y Loro las une al final.
- Quieres una **segunda opinión** sobre un diseño o un cambio antes de tocar nada. Es el modo **Segunda opinión**.
- Quieres **comparar** dos o tres enfoques distintos y elegir uno. Es el modo **Varias versiones**.
- Quieres que un **motor distinto revise** lo que escribió otro. Para eso sirven la **Revisión final**, que se activa en los ajustes, y el **Comité**, que pide la opinión de dos ejecutores a la vez.
- Una tarea larga no debe bloquear el chat: con **En segundo plano** el principal te responde enseguida y avisa cuando los ejecutores terminan.
- Un motor se queda sin cuota a mitad de trabajo y quieres que otro continúe con el estado real.

**No lo uses cuando:**

- La pregunta es corta o el cambio es de una línea. Un orquestador gasta más: cada encargo es un turno completo de otro agente, y el principal relee su conversación en cada respuesta. En un chat normal, el coste es mucho menor.
- La tarea es secuencial y depende de un único archivo. Varios ejecutores sobre el mismo archivo se estorban; el orquestador lo evita con ámbitos (ver 3.8), pero el resultado es más lento y más caro que un agente solo.
- No tienes Git en el proyecto. El trabajo en paralelo y en segundo plano necesita Git.

> Regla práctica: si al principio de la conversación puedes decir «esto son tres cosas que no se pisan», el orquestador compensa. Si no, usa un chat normal.

---

### 3.3 Antes de empezar

Necesitas:

1. **Al menos un motor instalado y con sesión iniciada** (Claude Code, Codex CLI, Antigravity u OpenCode). Con uno basta para el principal, pero para repartir trabajo entre motores distintos hacen falta dos o más.
2. **Un proyecto con carpeta de trabajo.** Las copias de trabajo se crean desde ella.
3. **Git en el proyecto** si quieres trabajo en paralelo, en segundo plano o varias versiones. Sin Git, el orquestador funciona en serie: un encargo cada vez.

Si falta algo, el propio orquestador lo dice. Por ejemplo, «Varias versiones» necesita ejecutores de dos motores distintos disponibles ahora, y si no los hay, el botón te lo indica sin lanzar nada.

---

### 3.4 Crear una orquestación

Hay dos pasos: **configurar** el equipo una vez, y **empezar** una conversación con él.

#### Paso 1: configurar el equipo

**En la web:**

1. En la barra de la conversación, pulsa **Configurar orquestador** (con el icono de loro; en pantallas estrechas solo se ve el icono). Si el orquestador tiene sugerencias pendientes, aparece además un icono de sugerencias del orquestador junto a él.
2. Se abre la pantalla de **Ajustes del orquestador**. Tiene estas secciones, de arriba abajo: **Perfil**, **Agente principal**, **Equipo**, **Cómo trabaja** y **Avanzado**.

**En Android:**

1. Abre **Configurar orquestador** desde la barra del orquestador.
2. Verás las mismas secciones, con el título **Ajustes del orquestador**.

Lo más rápido es **Empezar con una plantilla**. Una plantilla rellena todo el perfil de una vez. Las que aparecen dependen de los motores que tengas instalados:

| Plantilla | Para qué sirve |
|---|---|
| **Rápido y barato** | Tareas sencillas. Ejecutores ligeros y coste bajo. |
| **Solo Claude** | Solo si tienes Claude Code instalado. Todo el equipo es de Claude. |
| **Mezcla de motores** | Reparte entre motores distintos según aptitud y cuota. |
| **Máxima calidad** | Ejecutores más capaces y revisión final activada. |
| **Libre** | El principal elige quién hace cada encargo. Sin aptitudes ni comprobación de permisos. |

Una plantilla **sustituye lo que hay en pantalla**. No se guarda nada hasta que pulsas **Guardar**. Si ya tenías un perfil, pulsa antes **Duplicar** para no perderlo.

![Ajustes del orquestador: perfil y plantillas](screenshots/guia/orquestador-ajustes.png)

#### Paso 2: elegir el principal

El **agente principal** es el que habla contigo. En la sección **Agente principal** eliges:

- El **motor** (por ejemplo Claude Code o Codex CLI), en tarjetas.
- El **modelo**. Si lo dejas en «Predeterminado del motor», se usa el que el motor tenga por defecto.
- El **esfuerzo**, si el motor lo admite.

Por defecto, el principal es el primer motor instalado en este orden: Claude Code, Codex CLI, Antigravity y OpenCode.

Debajo aparece la cuota del principal (ver 3.13). Si su cuota conocida está por debajo de la reserva, Loro intenta cambiar de motor (si lo tienes configurado) o te avisa antes de arrancar el turno.

#### Paso 3: empezar la conversación

1. Abre una conversación nueva.
2. **En la web**, elige **Orquestador** en el selector de motor. **En Android**, elígelo en el selector de modelo y modo.
3. Escribe tu petición en la caja de texto y envíala. Puedes dictarla, como en cualquier chat.

Desde ese momento, la conversación es una orquestación. El principal lee tu petición, decide si delega y, si lo hace, las tarjetas de encargo empiezan a aparecer.

> Una orquestación **no congela su perfil**. Si cambias el equipo, el cambio vale desde el siguiente turno. Si cambias el motor del principal, Loro te pide confirmación antes de seguir, porque la conversación continuaría con otro agente y se resume lo que ha pasado.

---

### 3.5 El equipo

La sección **Equipo** de los ajustes lista a los ejecutores. Puedes tener **hasta seis**. Cada uno es una tarjeta con sus datos.

#### Qué hay en cada ejecutor

- **Motor y modelo.** Como en el principal, con esfuerzo si el motor lo admite.
- **Papel.** Elige uno de tres, que rellena una tabla de aptitudes de partida:
  - **Para lo sencillo**: coste bajo; bueno en código sencillo, comandos y documentación.
  - **Para todo**: coste normal; igual de bueno en todas las áreas.
  - **Para lo complejo**: coste alto; bueno en código complejo, revisión y refactorización.
- **Aptitudes.** Un número del 1 al 5 por área. El 1 es poca experiencia, el 3 es normal y el 5 es especialidad. Las áreas son: código sencillo, código complejo, comandos, pruebas, documentación, investigación y refactorización, además de la revisión y la interfaz.
- **Coste.** Barato, Normal o Caro. Entra en la puntuación con la que Loro elige ejecutor: a igual aptitud, pesa más el ejecutor más barato (según la prioridad que elijas, ver 3.6).
- **Capacidades.** Lo que el ejecutor puede hacer en el proyecto: **Ejecutar comandos**, **Compilar y probar**, **Usar herramientas locales**, **Usar navegador**, **Acceso a red**, **Instalar y desplegar** y **Publicar cambios**. Cada una puede estar en **Sí**, **No** o **No se sabe**.
- **Etiquetas y notas.** Las etiquetas se escriben separadas por comas, y las notas son texto libre (por ejemplo, «muy bueno en interfaces Android»). El principal lee las notas al repartir.
- **Predeterminado.** Solo puede haber uno. Es el ejecutor que se usa cuando el principal no pide uno concreto.
- **Reserva de cuota propia.** «No delegar por debajo de (%)». Si el ejecutor baja de ese porcentaje, no recibe encargos.

Para añadir uno, pulsa **Añadir ejecutor** (el equipo admite seis como máximo). Para quitarlo, **Quitar**. El cambio vale desde el siguiente turno del orquestador; en la vista en directo, un ejecutor que ya no está en el equipo sigue apareciendo con lo que hizo.

#### Aptitudes y sugerencias

Las aptitudes no se cambian solas. Loro mira cómo han salido los encargos de cada ejecutor y, cuando hay suficientes valoraciones (al menos cinco), puede **sugerir** subir o bajar una aptitud. Aparece una sugerencia en la pantalla con el icono de sugerencias del orquestador («Sugerencias del orquestador»), y tú decides si la aplicas o la descartas. Si la descartas, no vuelve a salir hasta que haya más datos.

Las valoraciones las das tú con el pulgar arriba o abajo en cada encargo. El principal también valora los informes que lee, con **bien**, **regular** o **mal**. Las tuyas cuentan el doble.

#### Capacidades que se deducen

Algunas capacidades no las sabe Loro hasta que las prueba. Si un ejecutor está en **modo solo lectura**, Loro deduce que no puede construir, instalar ni publicar. Lo que no se sabe se **prueba antes del primer encargo que lo necesite**. Así no tienes que marcar todo a mano.

---

### 3.6 Perfil y ajustes

#### El perfil

Un **perfil** es un conjunto completo de ajustes con nombre (principal, equipo y opciones). Puedes tener varios y cambiar entre ellos.

- **Nuevo**: crea un perfil desde cero.
- **Duplicar**: copia el perfil activo. Útil para probar un cambio sin perder el anterior.
- **Renombrar**: cambia el nombre (hasta 60 caracteres).
- **Borrar perfil**: quita el perfil. Debe quedar al menos uno.
- **Guardar como perfil nuevo**: aparece cuando un agente propone un perfil. Acepta o descarta la propuesta.

Loro guarda las **últimas versiones** del perfil (hasta diez). Puedes **restaurar** una versión anterior, y la restauración también queda registrada como una versión nueva. Así nunca pierdes el estado anterior.

Si editas el archivo del perfil a mano, fuera de Loro, Loro lo detecta y te avisa de que **el perfil se modificó fuera de Loro**. Lo sigue usando hasta que confirmes el cambio.

#### Cómo trabaja: los interruptores

En la sección **Cómo trabaja** hay seis interruptores. Solo aparecen cuando el perfil tiene ejecutores.

| Interruptor | Qué hace | Efecto si está activado |
|---|---|---|
| **Trabajar en paralelo** | Permite encargos a la vez, cada uno en su copia de Git. | Pone «Encargos a la vez» en 2. Puedes subir hasta 5. |
| **Revisión al final** | Un revisor de solo lectura lee el cambio antes de la respuesta final. | Cuesta una ronda más. Usa otro motor si el equipo lo tiene. |
| **En segundo plano** | El principal entrega el trabajo y te responde enseguida. | Avisa cuando los ejecutores terminan. Necesita Git. |
| **Mostrar el plan antes de delegar** | El principal enseña el plan y espera tu «Adelante». | Nada se delega hasta que lo apruebes. Cuesta un turno más. |
| **Elegir por aptitudes** | Loro puntúa a cada ejecutor por aptitud, coste y cuota. | Puede dar el encargo a otro distinto del que pidió el principal. |
| **Comprobar permisos** | Loro descarta ejecutores sin las capacidades que la tarea necesita. | Apagado: el ejecutor lo intenta sin comprobarlo antes. |

Dos cosas que no cambian aunque apagues un interruptor: **Instalar y desplegar** y **Publicar cambios** siguen protegidas, y solo se permiten si las confirmas tú expresamente; y los permisos que pida el propio motor siguen llegando a ti.

#### El modo «Libre»

**Libre** es una plantilla con dos interruptores apagados: **Elegir por aptitudes** y **Comprobar permisos**. Con ella:

- El principal decide quién hace cada encargo. Loro solo comprueba que el ejecutor esté disponible y tenga cuota.
- No hay puntuación ni filtro por aptitud.
- Lo que sigue protegido: **desplegar** y **publicar**, que siempre requieren un «sí» tuyo.

Úsalo cuando confías en el principal y quieres que decida todo él.

#### Prioridad

Tres opciones que indican cómo pesa Loro la aptitud frente al coste:

- **Calidad**: ignora el coste. Manda la aptitud.
- **Equilibrio**: pesa aptitud, coste y cuota. Es la opción por defecto.
- **Ahorro**: prefiere los modelos ligeros.

#### Guardar cuota para mí

Reserva un porcentaje de la cuota de cada motor, para que el orquestador no lo gaste entero:

- **Nada**: sin reserva (0 %).
- **Un poco**: 15 %.
- **Bastante**: 30 %.

Un motor por debajo de la reserva no recibe encargos. Si Loro no conoce la cuota de un motor, la reserva **nunca bloquea**. Esta opción sustituye a las reservas por ejecutor.

#### Permiso máximo del equipo

Limita lo que pueden hacer los ejecutores:

- **Solo lectura**: ningún ejecutor edita.
- **Como el principal**: ningún ejecutor puede más que el principal.
- **Cada ejecutor**: cada uno con su permiso.

Si el principal es de solo lectura pero dejas **Cada ejecutor**, la pantalla te avisa: «El principal es de solo lectura, pero sus ejecutores pueden editar». Elige **Como el principal** para impedirlo.

#### Rondas máximas por petición

De 1 a 6. Es cuántas veces puede volver el principal a delegar dentro de un mismo turno tuyo. Con más rondas, el principal puede corregir lo que sale mal, pero también gasta más.

#### Encargos a la vez

Aparece solo si **Trabajar en paralelo** está activo. De 2 a 5. Son los encargos que pueden correr a la vez.

#### Si un agente se queda sin cuota

Dos opciones:

- **Avisarme**: Loro te dice que el motor se ha quedado sin cuota y tú decides si cambias de agente.
- **Usar motores de respaldo**: el siguiente agente continúa el encargo y revisa primero el estado real del proyecto. Puedes dejar los respaldos en **Automático** (los instalados con cuota, del más barato al más caro) o **Elegidos por mí**.

Con **Usar motores de respaldo**, el cambio de agente se hace solo. Con **Avisarme**, nunca se hace sin ti.

#### Topes de cuota

En **Avanzado** hay dos límites, en porcentaje de la cuota (0 = sin tope):

- **Tope por encargo (% de cuota)**: si un encargo gasta ese porcentaje de la ventana de su motor, Loro lo para. El principal recibe el fallo con su causa, y no se cambia de agente por eso.
- **Tope por orquestación (% de cuota)**: cuando una conversación gasta esa parte de un motor, no se le dan más encargos a ese motor.

Los dos vienen apagados.

#### Qué recibe cada agente

En **Avanzado** también decides qué información recibe cada agente de la orquestación. Son tres ajustes:

- **Memorias y skills**: **Todas**, **Solo memorias**, **Solo títulos** o **Nada**. Son el conocimiento que Loro comparte entre todos los motores.
- **Herramientas de Loro**: **Todas**, **Solo las que leen** o **Ninguna**. Son las herramientas `loro_*` que el agente puede llamar, por ejemplo para preguntar o dejar una nota en el tablón.
- **Detalle del equipo**: **Detalle del equipo activado** o **desactivado**. Cuando está activado, el principal lee las aptitudes y notas de cada ejecutor al repartir. Es lo que le permite elegir bien. Desactivado, reparte con menos información.

Estos ajustes se pueden fijar por perfil o por conversación, como el resto de la configuración de Loro.

---

### 3.7 Cómo delega el principal y qué ves tú

Cuando el principal decide delegar, no lo hace por arte de magia: escribe encargos concretos, y Loro los valida contra el perfil antes de lanzar nada. Solo entonces empieza el trabajo de un ejecutor. Lo que ves depende de si el encargo es normal, en paralelo o en segundo plano.

#### Las tarjetas de encargo

Cada encargo aparece como una **tarjeta** con:

- El **ejecutor** que lo hace, con su motor y su modelo.
- El **área** y la **dificultad** (baja, media o alta).
- Si el encargo **escribe** en el proyecto o solo lee.
- Su **ámbito**: los archivos que el encargo puede tocar.
- El **motivo** de la elección. Si el principal pidió un ejecutor concreto y Loro cambió por otro, el motivo lo dice.
- El **estado**.

Pulsa la tarjeta para ver el **encargo completo** («Encargo completo»), con su instrucción, su comprobación y sus restricciones.

#### Los estados

Estos son los textos que ves, en orden aproximado de vida de un encargo:

| Estado (lo que ves) | Qué significa |
|---|---|
| **Planificados** | El plan lo tiene, pero aún no ha arrancado (con «Mostrar el plan»). |
| **En cola** | Espera a que la carpeta del proyecto quede libre. |
| **Encargo no iniciado** | Otro encargo del que depende terminó mal, así que este no arranca. |
| **En marcha** | El ejecutor está trabajando. |
| **Esperando tu respuesta** | El ejecutor te ha hecho una pregunta. |
| **Esperando tu permiso** | El ejecutor pide permiso para una acción. |
| **Esperando cuota** | El motor no tiene cuota ahora mismo. |
| **Hecho** | Terminó y el informe dice que está hecho. |
| **Hecho con problemas** / **Con problemas** | Terminó, pero la comprobación no pasó o el informe lo indica. |
| **Sin terminar** | El ejecutor no pudo completar el encargo. |
| **Falló** | Hubo un error que no se pudo recuperar. |
| **Detenido** / **Detenido por ti** | Lo paraste tú (ver 3.12). |

La lista anterior son los textos que ves en la web. En Android se usan los mismos estados, con textos parecidos.

#### El informe

Al terminar, el ejecutor escribe un **informe** con estas partes:

- **Cambios**: qué cambió y dónde.
- **Comandos**: los comandos que ejecutó y su resultado.
- **Pendiente**: lo que no hizo.
- **Riesgos**: lo que puede fallar.
- **Estado**: hecho, hecho con problemas o sin terminar.

El principal lee el informe, y tú lo puedes leer entero en la vista del encargo («Informe completo»). Si el informe es muy largo, lo que ve el principal se recorta, pero el texto completo queda guardado.

Loro también ve los **archivos que cambió** el ejecutor, y revisa si caen fuera del ámbito que el encargo declaraba. Si un archivo está fuera del ámbito, aparece el aviso **Archivos fuera del ámbito**.

#### La comprobación

Un encargo puede llevar una **comprobación**: el comando que hay que correr para verificar el trabajo. Por ejemplo, `npm test`.

Hay dos cosas que conviene saber:

1. **El ejecutor debe pegar la salida real** del comando en su informe. Si no lo hace, su estado baja a «Hecho con problemas».
2. **Loro vuelve a ejecutar la comprobación por su cuenta** tras el informe. Solo acepta `test`, `lint` o `build`, con el comando que Loro detecta en tu proyecto. No ejecuta un texto libre. Si la comprobación no encaja, Loro lo dice con «No se ejecutó».

El resultado aparece en la tarjeta como **Comprobación**, o como **Sin comprobar** si no se pidió. Confía en la comprobación de Loro más que en el texto del informe.

#### Tandas

Una **tanda** es todo lo que provoca un mensaje tuyo: el turno del principal, sus encargos y sus informes. Están en el botón **Tandas** de la barra (con el número entre paréntesis: «Tandas (3)»). En la web, la lista abre con **la tanda más reciente arriba**.

Cada tanda muestra:

- Su duración.
- Cuántos agentes trabajaron a la vez.
- Los tokens y la cuota que gastó.
- Cómo quedaron sus cambios: **solos** (Loro los aplicó al proyecto) o **a mano** (quedaron en un parche que hay que aplicar tú).

Es la forma más rápida de ver si el equipo compensó, comparado con un chat normal.

#### Qué ves en Android

En Android la vista es parecida, pero más compacta:

- La barra del orquestador muestra una **línea de estado** y, debajo, los **encargos en segundo plano** («Ejecutores en segundo plano») con su tiempo.
- Un encargo que espera tu permiso aparece como **Esperando tu permiso**, con el botón de respuesta.
- Un encargo en marcha tiene **Ver encargo** y **Detener** (ver 3.12).
- En la caja de escritura, la píldora del modelo muestra solo el motor y el modelo del **principal**, para que no se corten. Tocarla abre la **cuota** del equipo (ver 3.13).

<img src="screenshots/guia/orquestador-movil.png" width="260" alt="El orquestador en Android: encargos y botones de la barra">

---

### 3.8 Copias de trabajo y parches pendientes

Cuando dos o más encargos corren a la vez, no pueden tocar el mismo sitio del proyecto a la vez. Por eso cada encargo en paralelo trabaja en su **copia de trabajo**: una carpeta aparte, creada con Git, que parte del estado actual de tu proyecto (lo confirmado y también lo que aún no has confirmado).

#### Cómo se crea una copia

- La copia se crea desde tu proyecto en ese momento. Si tienes cambios sin confirmar, la copia los incluye.
- Los archivos que la copia necesita para compilar (por ejemplo `.env` o `node_modules`) se copian si el proyecto los declara en su archivo `.worktreeinclude`. Si no están declarados, la copia puede no compilar al principio. Es un detalle que conviene revisar en proyectos con archivos ignorados.
- Si la rama del proyecto está abierta en otra carpeta, la copia **no puede confirmar** en esa rama. En ese caso deja los cambios sin confirmar, y el informe lo dice.

#### Cómo se unen los cambios

Al terminar, Loro une cada copia al proyecto, **una cada vez**:

1. Lo que cae dentro del **ámbito** del encargo entra si se aplica limpio.
2. Lo que cae **fuera** del ámbito entra solo si no choca con otro encargo que sigue en marcha ni con cambios tuyos sin confirmar.
3. Los commits del ejecutor llegan a la rama si no hay choques. Si los hay, sus cambios llegan como cambios sin confirmar, y el informe explica por qué.
4. Si un archivo choca, Loro intenta una **fusión a tres bandas** de ese archivo. Lo que sigue chocando **no se fuerza**.
5. Si un encargo falló o lo paraste, **no se aplica nada**: todo queda guardado como parche.

Loro **nunca sube** nada al remoto (no hace `push`).

#### El ámbito

Cada encargo declara los **archivos o carpetas** que puede tocar: su **ámbito**. Sirve para tres cosas:

- Dos encargos solo corren a la vez si sus ámbitos **no se solapan**. Si se solapan (por ejemplo, `web` y `web/static`), el segundo espera o se hace en serie. El aviso lo verás en la tarjeta.
- Si un encargo cambia archivos fuera de su ámbito, aparece el aviso **Archivos fuera del ámbito**.
- Un encargo **sin ámbito** no corre a la vez que otro que sí lo declara.

Los ámbitos amplios que abarcan carpetas enteras también generan un aviso, porque son fáciles de solapar sin querer.

#### Parches pendientes

Un **parche pendiente** son cambios de un encargo que **no entraron** en el proyecto. Se guardan en un archivo, en la carpeta de la orquestación, y el proyecto **no los tiene** hasta que alguien los aplique.

Cuando pasa, el informe del encargo dice:

- Qué archivos entraron.
- Qué archivos quedaron en el parche.
- La orden exacta para aplicarlo a mano, si hace falta.

En la web, el encargo muestra **Cambios guardados en un parche** («Changes kept in a patch.») y la ruta del parche (**Parche guardado en {}**). Los botones que tienes son **Aplicar** y **Descartar**. Aplicar mete el parche en el proyecto; Descartar lo borra. En Android, lo mismo aparece como **Cambios esperando tu aprobación**, con **Aprobar** o **Descartar cambios**.

Cuando el parche solo contiene **conflictos** (y nada más falta), el encargo cuenta como terminado, pero sus cambios en conflicto esperan en el parche. Ese estado sí desbloquea a los encargos que dependen de él, pero el parche sigue sin aplicar hasta que lo apliques tú.

Los conflictos no se resuelven solos. Quedan guardados en una carpeta con tres versiones de cada archivo: la base, la del ejecutor y la actual del proyecto. Puedes resolverlos a mano o volver a encargar la tarea.

> Trampa: un parche pendiente no está aplicado. El resto del proyecto no tiene ese cambio, aunque la tarea salga como terminada. Antes de dar algo por hecho, mira si hay parches pendientes en la tanda.

#### Diff recortado

Cuando el cambio es muy grande, la vista del diff se recorta. El diff completo sigue en la copia de trabajo hasta que lo abras o elijas qué hacer. Puedes **Ver diferencia** y **Ver a pantalla completa**.

---

### 3.9 Preguntas y permisos

Durante un encargo puede aparecer algo que necesita una decisión tuya. Hay tres tipos.

#### Preguntas del equipo

Un ejecutor **no te pregunta directamente** salvo en casos muy concretos. Primero consulta al principal, que es quien puede decidir la mayoría de las cosas. Si el principal tampoco puede decidir (por ejemplo, porque la decisión es irreversible, o cambia de producto), crea una **tarjeta para ti**.

La tarjeta aparece en la conversación con el texto **Pregunta para ti** o **El equipo te pregunta**, y en la barra aparece **Esperando tu respuesta**. Tienes estas opciones:

- **Responder**: eliges una de las opciones que propuso el ejecutor (hasta cuatro).
- **Escribir mi respuesta**: escribes la tuya.
- **Ignorar**: descartas la pregunta. La parte afectada queda sin hacer y el informe lo dice.

Si no contestas, el ejecutor espera hasta **diez minutos**. Pasado ese tiempo, esa parte queda sin hacer, y el ejecutor decide lo que pueda con la opción más prudente. Lo registra como decisión para revisar (ver «Decisiones sin respuesta», más abajo).

Mientras tanto, el ejecutor sigue con otras partes del encargo, así que no todo se para.

#### Permisos de los ejecutores

Si el ejecutor quiere hacer algo que requiere permiso (por ejemplo, ejecutar un comando que no está pre-aprobado), la petición **llega a ti**, no al principal. Aparece como tarjeta con **Esperando tu permiso**, y puedes **Aprobar** o **Rechazar**.

- Si nadie contesta en **tres minutos**, Loro **deniega** la petición. El ejecutor recibe el motivo y sigue sin esa acción, en lugar de quedarse colgado.
- Cuando el motor no da un título a lo que pide, la tarjeta se llama **Confirmar acción**.
- Con la voz, aprobar un permiso exige una palabra explícita. Un «sí» suelto no basta.

Un permiso del **principal** en segundo plano funciona distinto: si nadie lo contesta en tres minutos, el trabajo se cancela y queda en **Esperando tu permiso** para que lo retomes.

#### El tablón del equipo

Los ejecutores pueden dejarse **notas** entre ellos, por ejemplo «cambié esta firma, no toques ese archivo». Es el **tablón del equipo**. Lo ves como **Notas del tablón** y, en la web, en la pestaña **Equipo** del panel derecho (la **Conversación del equipo**). Tú no contestas al tablón: solo lo lees.

#### Decisiones sin respuesta

Cuando un ejecutor decide algo sin que nadie le conteste, deja constancia de la decisión. Esa decisión aparece como **Pendiente de revisar** hasta que el principal la revisa contra el código y la cierra (entonces pasa a **Decisión revisada**). Es normal que un informe empiece con una lista de decisiones que el principal debe revisar.

---

### 3.10 Planes

Si activas **Mostrar el plan antes de delegar**, el principal no ejecuta nada en cuanto recibe tu petición. Primero lee el proyecto, sin cambiar nada, y te enseña un **plan**.

El plan muestra, para cada encargo:

- Qué hace y en qué **paso** va.
- Qué ejecutor lo haría ahora, y su motor.
- Si hay encargos que esperan a otros (`after`), que van en un paso posterior.
- Las **rondas** estimadas.

Los encargos de un mismo paso van a la vez si pueden (ámbitos que no se solapan y paralelo activado). Los del paso siguiente arrancan cuando termina el anterior.

#### Responder al plan

- **Adelante**: aprueba el plan tal cual. El principal lo ejecuta sin añadir ni quitar encargos.
- **Cambiar el plan**: escribes un mensaje normal, con los cambios. El principal rehace el plan y te lo vuelve a enseñar.
- **Cancelar**: anula el plan. No se ejecuta nada.

Un plan aprobado dos veces se ejecuta **una sola vez**. Los estados que ves son **Plan aprobado**, **Plan cambiado** y **Plan cancelado**.

El plan cuesta un turno más del principal, así que úsalo cuando la tarea tenga muchas partes o cuando quieras ver el reparto antes de que se gaste cuota.

---

### 3.11 Modos rápidos: Segunda opinión, Comité y Varias versiones

Estos tres modos están en la barra del orquestador como botones con icono. No necesitas escribir una petición especial: pulsas el botón, escribes la pregunta o la tarea, y Loro prepara el turno.

En la web, los tres botones son **Segunda opinión**, **Comité** y **Varias versiones**. En Android están en la misma barra del orquestador, con los mismos nombres. «Varias versiones» pide antes una confirmación, con quién hace cada una y lo que cuesta.

#### Segunda opinión

Un agente de **otro motor distinto** del principal responde a tu pregunta. Es de **solo lectura**: nadie edita nada.

- Necesitas al menos un ejecutor de un motor distinto al del principal.
- El principal delega **una sola vez**.
- Úsalo cuando quieras que alguien revise un diseño, una decisión o una explicación antes de tocar el código.

#### Comité

Dos ejecutores de **motores distintos** responden a la **misma pregunta**, cada uno sin ver la respuesta del otro. Luego el principal resume las dos opiniones.

- Necesitas ejecutores de al menos dos motores distintos.
- También es de solo lectura.
- Úsalo cuando quieras contrastar una decisión con dos criterios independientes.

#### Varias versiones

Varias versiones pide **la misma tarea** a dos o tres ejecutores de **motores distintos**. Cada uno la hace en su propia copia de trabajo, con su propia rama. Para elegir:

1. Pulsa **Varias versiones**. Eliges **Cuántas versiones** (2 o 3).
2. Escribes la tarea que tiene que hacer cada versión. Ese texto es el que reciben todas.
3. Antes de lanzar nada, ves **quién haría cada versión ahora** y cuánta cuota le queda a cada motor.
4. Al terminar, un revisor de solo lectura compara los cambios y **recomienda** una. Si no recomienda ninguna, lo dice: «El revisor no recomendó ninguna. Decides tú.»
5. Tú decides:
   - **Comparar versiones** para mirarlas en paralelo.
   - **Aplicar esta** para quedarte con una. Esa entra en el proyecto como un encargo normal, y las otras pasan a parches.
   - **Descartar todas** para no quedarte con ninguna. Todas quedan como parches y se borran sus copias.

Las versiones **nunca se fusionan solas**. Hasta que elijas, siguen pendientes, y la decisión queda registrada, así que si la aplicación se corta a mitad, no pierdes el trabajo.

> Trampa: «Varias versiones» no es un atajo para hacer una tarea más rápido. Gasta cuota de dos o tres motores. Úsalo cuando la elección entre enfoques importe más que el coste.

---

### 3.12 Parar un encargo

Puedes parar **un solo encargo** sin parar el resto de la orquestación.

**En la web:** en la tarjeta del encargo, pulsa **Detener este encargo**. Se abre **¿Detener este encargo?** con un campo opcional **Motivo (opcional)**. Confirma con **Detener**.

**En Android:** en la lista de encargos en marcha, pulsa **Detener** en el encargo. Aparece el mismo diálogo, **¿Detener este encargo?**.

Qué pasa después:

- El proceso del ejecutor se termina y el encargo queda como **Detenido por ti**.
- El principal recibe tu motivo, para no volver a lanzar lo mismo sin más. Decide qué hacer a continuación.
- Si el encargo era paralelo, sus cambios **no se aplican**: quedan en un parche para que los mires.
- Parar **no cambia de agente**: no hay relevo, porque la parada fue decisión tuya y no un fallo del motor.

Hay un punto de no retorno. Cuando Loro ya empezó a **unir** los cambios de ese encargo al proyecto, ya no se puede parar. Si el encargo ya tiene informe o ya no está en marcha, la app te lo dice con **Este encargo ya había terminado.**

Si la parada falla, verás **No se pudo detener el encargo. Inténtalo de nuevo.**

> Para parar **toda** la orquestación, no un encargo, usa el botón de parar de la caja de escritura mientras el principal trabaja. Si hay encargos en segundo plano, Loro te avisa de que también se detendrán (en Android: «También se detienen los otros N encargo(s) que trabajan en segundo plano»).

---

### 3.13 Cuotas, relevos y la conversación larga

#### Ver la cuota

Cada agente de la orquestación tiene una cuota: qué porcentaje le queda en la ventana de uso que aplica su motor, y cuándo se renueva.

**En la web:** toca la **píldora del modelo** en la barra de la conversación. Se abre el panel **Cuota** con el principal y cada ejecutor. Si dos participantes comparten la misma cuota, solo aparecen una vez. Un ⚠ junto al nombre indica que está **por debajo de su reserva**.

**En Android:** toca la píldora del modelo en la caja de escritura. Se abre el diálogo de cuota con las mismas filas.

Si Loro no tiene datos de cuota de un agente, lo dice (**Sin datos de cuota**). Con datos desconocidos, la reserva **nunca bloquea**: Loro no puede saber si queda cuota, así que no frena a nadie por eso.

#### Qué pasa cuando un agente se queda sin cuota

Depende de la opción **Si un agente se queda sin cuota** (ver 3.6):

- **Avisarme**: Loro te avisa y no cambia el encargo de agente sin preguntarte. Tú decides si esperas, si lo lanzas con otro agente o si lo haces tú.
- **Usar motores de respaldo**: Loro busca el siguiente ejecutor del equipo, o un motor de respaldo, y lanza el encargo otra vez. Si el fallo había tocado archivos, la nueva tarea recibe la instrucción de **revisar el estado real** del proyecto antes de repetir nada. Así no se duplica trabajo que ya estaba hecho.

En los dos casos, el intento nuevo es un encargo que sigue al anterior. El número de intento sube cada vez que cambia de agente.

Un **tope de cuota** es distinto: si un encargo gasta más de lo que le has permitido, Loro lo para con el motivo **Parado por el presupuesto de cuota**. Eso **no** cambia de agente. El principal recibe el fallo y decide.

#### Cuando se queda sin cuota el principal

Si el principal se queda sin cuota o su sesión caduca en mitad de un turno, Loro intenta un **relevo**: otro motor de respaldo continúa la conversación. El nuevo principal recibe un resumen de lo que ha pasado, y la primera instrucción es **comprobar el estado real de la carpeta** antes de afirmar nada.

Si no hay ningún motor de respaldo disponible, el turno se para con un aviso. Tú decides qué hacer.

> Si cambias el principal del perfil a otro motor, la conversación seguiría con él, con un resumen. Loro te pide confirmación antes (**¿Cambiar el principal?**).

#### Continuar con otro agente

Si quieres pasar el trabajo de una conversación a otro motor **a mano**, usa **Continuar con otro agente**. Antes de enviar nada, Loro prepara un **paquete** con la conversación de origen, y lo muestra para que lo revises. Los datos sensibles (claves, tokens, rutas personales) salen **redactados**. Si el paquete tiene algo sensible sin redactar, Loro no arranca la orquestación y te pide una vista previa nueva.

Tienes dos decisiones distintas: **Decido yo si continuar con otro agente** (lo que hace la opción de avisar) y **Usar motores de respaldo** (lo que hace el cambio automático).

![Continuar con otro agente, con el resumen para revisar](screenshots/06-handoff.png)

#### La conversación larga del principal

Cada turno, el principal relee toda su conversación. Cuando se hace larga, cada turno cuesta más. Loro lo avisa con **Conversación larga** («El principal ya lleva X tokens y los relee en cada turno»). Tienes dos salidas:

- **Compactar**: pide al motor que resuma su propia conversación. Solo funciona en los motores que lo soportan.
- **Seguir en una conversación nueva**: empieza una conversación nueva del principal, con un resumen y la lista de encargos recientes.

Ninguna de las dos se hace **con encargos en marcha** sin que lo sepas. Si los hay, Loro te pregunta **¿Compactar con encargos en marcha?** o **¿Conversación nueva con encargos en marcha?**, y explica que el informe de esos encargos llegará a la conversación ya compactada o nueva.

Hay una opción para que Loro lo haga solo: **Compactar solo al acabar cada tanda**. Cuando el principal acaba un turno sin encargos en segundo plano y su conversación es larga, el siguiente turno empieza con resumen. Si lo dejas apagado, solo te avisa.

---

### 3.14 Cola de mensajes compartida (móvil y web)

La cola de mensajes es **la misma** en la web y en Android. Si envías algo desde el móvil mientras la web tiene una orquestación en marcha, el mensaje entra en la misma cola y lo ves en las dos.

#### Qué pasa al enviar

- Si la carpeta del proyecto está libre, el mensaje sale **al momento**.
- Si está ocupada, el mensaje queda **En cola**: «En cola: saldrá cuando el proyecto quede libre.» Sale solo en cuanto quede libre.
- Un mensaje para una orquestación que no existe **no se encola**: arranca una orquestación nueva con su primer turno.

#### Cuando hay una orquestación trabajando

Si mandas un mensaje mientras el orquestador trabaja, Loro te da opciones, porque el mensaje podría parar el trabajo:

- **Esperar en la cola** (el mensaje espera a que la carpeta quede libre).
- **Seguir en una copia** (el mensaje se atiende en una copia aparte, al lado del trabajo en curso, sin parar nada. Dentro de esa copia, la respuesta solo puede leer; no cambia archivos del proyecto).
- **Parar y enviar** (para la orquestación y envía tu mensaje). Pide confirmación, porque para el trabajo en curso.

Tras **Detener** o tras un error, lo que espera en esa carpeta espera a tu decisión. Si la cola se detuvo por **cuota**, se reanuda sola cuando vuelve a haber cuota.

---

### 3.15 Segundo plano, seguir y reenganchar

#### Trabajo en segundo plano

Activa **En segundo plano** para que el principal te responda **enseguida**. El principal entrega el trabajo, y tú puedes seguir escribiéndole cosas mientras los ejecutores terminan.

- Lo que está en curso aparece como **Trabajando en segundo plano** (web) o **Ejecutores en segundo plano** (Android), con el tiempo de cada uno.
- Cuando todos terminan, el informe **vuelve solo** al principal, que lo resume en una respuesta nueva.
- Si el proyecto está ocupado en ese momento, Loro reintenta durante **30 minutos**. Si el principal no arranca, lo intenta tres veces.
- Si nada de eso funciona, el informe queda en **Te esperan** con el motivo. Pulsa **Entregar ahora** para intentarlo a mano. Cuando se entrega, aparece **Entregó**.

Necesitas Git para el trabajo en segundo plano.

> Trampa: si el servidor se reinicia, los encargos que **estaban en marcha no se reanudan**. Los informes ya terminados sí sobreviven y aparecen en **Te esperan**. Un encargo a medias hay que volver a pedirlo.

#### Seguir una orquestación

Puedes cerrar la app o bloquear el móvil. Los agentes **siguen trabajando en el ordenador** mientras tanto.

Al volver:

- **En la web**: si se cortó la conexión, verás **Se cortó la conexión. Abre la conversación para volver a engancharte.** Abre la conversación y la vista vuelve a mostrar lo que pasó, desde donde se quedó.
- **En Android**: la app muestra **Reconectando…** y, si no se recupera sola, el botón **Reconectar**. Al reconectar se recupera el estado de la orquestación: el principal, los encargos y el informe.

Si el trabajo ya terminó mientras no mirabas, lo verás en la conversación con su informe completo.

---

### 3.16 Costes, informes y exportar

#### Costes

Cada tanda y cada orquestación tienen un **coste**: tokens (lo que se procesó) y cuota (cuánto de la ventana de cada motor consumió). Lo verás en:

- El panel de **Tandas**, con tokens y cuota por tanda (ver 3.7).
- La vista de la orquestación, con el **Coste**: total, por principal, por ejecutor y por encargo.
- Las **consultas al equipo** del principal aparte, y la **revisión final** aparte de los encargos.

La cuota es **aproximada**. Se mide como la caída de porcentaje entre dos lecturas de la misma ventana. Si las lecturas no son comparables (por ejemplo, la cuota era desconocida), esa parte no cuenta.

Las orquestaciones antiguas no tienen todos los datos de cuota. En ese caso verás tokens, pero no siempre cuota.

#### Línea de tiempo y diagrama

La vista de la orquestación incluye una **Línea de tiempo** (cada evento en orden) y un **Diagrama** de ejecución, con una fila por evento y los encargos numerados en orden de delegación (#1, #2…). Si un encargo espera a otro, el diagrama lo dice («espera a #2»).

#### Exportar

**En la web:**

- **Exportar informe**: genera un informe HTML que puedes **imprimir a PDF** desde el navegador. Incluye el coste, la línea de tiempo, las decisiones sin respuesta y el diagrama, con el texto completo de cada encargo y de cada informe.
- **Descargar diagrama (SVG)**: solo el diagrama, como imagen.

**En Android:** la vista en directo permite exportar el informe en los mismos dos formatos (HTML y SVG). Está en el botón **Exportar informe** de la cabecera.

Antes de exportar, Loro oculta los secretos, el token de la API y la carpeta personal en todos los textos.

> No confundas este informe con **Exportar .md**, que exporta una conversación normal a Markdown.

---

### 3.17 Tres ejemplos paso a paso

#### Ejemplo 1: una tarea con tres partes independientes (En Android)

Quieres añadir tres cosas que no se tocan entre sí: una pantalla de ajustes, la documentación de un endpoint y las pruebas de otro módulo.

1. **Prepara el equipo.** Abre **Configurar orquestador** y pulsa **Empezar con una plantilla** → **Mezcla de motores**. Activa **Trabajar en paralelo**. El campo **Encargos a la vez** queda en 2; súbelo a 3 para que las tres partes vayan a la vez.
2. **Revisa el equipo.** En **Equipo**, comprueba que hay ejecutores de al menos dos motores y que el predeterminado es el que quieres. Pulsa **Guardar**.
3. **Empieza la conversación.** Elige **Orquestador** en el selector de modelo y modo. Escribe la petición en tres partes, una por línea, y envíala.
4. **Sigue el progreso.** El principal reparte tres encargos. En la barra aparecen los tres como **En marcha**, cada uno con su ejecutor. Pulsa **Ver encargo** para ver lo que hace.
5. **Revisa los informes.** Cuando terminan, el principal te responde con un resumen. Cada encargo tiene su **Estado** y su **Comprobación**. Si alguno dice **Con problemas**, léelo antes de dar nada por hecho.
6. **Mira los parches.** Si una tarjeta dice **Cambios guardados en un parche**, esos cambios no están en el proyecto. Pulsa **Aprobar** o **Descartar cambios** según corresponda.
7. **Comprueba en el proyecto.** Compila y prueba tú, o pide la comprobación. Mira la **Tanda** para ver cuánto ha costado.

#### Ejemplo 2: una segunda opinión antes de tocar nada (En la web)

Dudas entre guardar una caché en el servidor o en el cliente, y quieres una opinión antes de cambiar código.

1. Abre la conversación de orquestación.
2. Pulsa **Segunda opinión** en la barra del orquestador.
3. Escribe la pregunta: «¿Conviene guardar esta caché en el servidor o en el cliente, con estos requisitos?». Envía.
4. Un ejecutor de **otro motor** distinto al del principal responde. Es de **solo lectura**: no toca archivos.
5. El principal te resume la respuesta. Si la opinión te convence, escribe la petición de cambio en la misma conversación o en un chat normal.

Nada del proyecto cambia en este flujo. Si al final pides el cambio, ese sí es un encargo nuevo.

#### Ejemplo 3: un motor se queda sin cuota a mitad de un encargo (En la web)

Pediste un refactor grande. A mitad, el ejecutor de Codex CLI se queda sin cuota.

1. **Antes**, en **Ajustes del orquestador** → **Avanzado**, dejaste **Si un agente se queda sin cuota** en **Usar motores de respaldo**, con **Automático**.
2. **Lo que ves**: la tarjeta del encargo pasa a **Esperando cuota** y después aparece un intento nuevo. Loro lo lanza con otro ejecutor o motor de respaldo, y le dice que **revise el estado real** antes de repetir cambios.
3. **Qué compruebas**: lee el informe del intento nuevo. Mira en **Archivos** qué cambió y si hay un **parche pendiente**.
4. **Si prefieres decidir tú** (opción **Avisarme**): cuando Loro te avisa, puedes esperar a que vuelva la cuota, o usar **Continuar con otro agente**. Revisa el paquete que te enseña (con los secretos redactados) y confirma.

---

### 3.18 Lo que el orquestador no hace

- **No sube nada al remoto.** No hace `push`; los cambios quedan en tu copia del proyecto.
- **No aplica parches solo.** Un parche pendiente espera a que lo apliques tú.
- **No reanuda encargos tras un reinicio.** Los que estaban en marcha hay que volver a pedirlos.
- **No ejecuta comprobaciones libres.** Solo `test`, `lint` o `build`, con el comando que Loro detecta en tu proyecto.
- **No congela el perfil.** Un cambio en la configuración vale desde el siguiente turno.
- **No decide por ti lo sensible.** **Instalar y desplegar** y **Publicar cambios** siempre necesitan tu confirmación, también en modo **Libre**.
- **No cuenta la cuota con exactitud.** El coste y la cuota son aproximados.

---

---

# 4. Proyectos y herramientas

Un **proyecto** es la carpeta del ordenador donde trabaja el agente: normalmente tu código, con su historial de Git. Loro no tiene una copia de tus proyectos; el agente trabaja directamente sobre la carpeta que has abierto.

Alrededor de cada proyecto tienes un conjunto de herramientas: el explorador de archivos, la revisión de cambios, Git, la terminal, la vista previa, los artefactos, las tareas programadas, la actividad y los avisos. Este capítulo las explica una a una.

Los nombres que aparecen entre comillas son los que ves en pantalla. Casi todo lo que describo aquí funciona igual en la web y en Android; cuando no es así, lo digo.

### 4.1 Proyectos

#### Abrir un proyecto

- **En la web:** en la barra lateral, pulsa «Añadir carpeta de proyecto». Puedes escribir la ruta completa o elegir la carpeta en el explorador. Si cambias de proyecto más tarde, el selector del proyecto activo te deja elegir otro.
- **En Android:** el proyecto activo se cambia en el cajón lateral; el botón «Cambiar proyecto» de un chat vacío lo abre. Solo aparecen los proyectos que el servidor conoce.
- Loro recuerda las últimas carpetas que has usado (hasta 12), para volver a ellas sin buscarlas.
- No se pueden abrir como proyecto: la raíz del disco, tu carpeta personal (la de tu usuario) ni las carpetas protegidas de la lista de abajo. Si lo intentas, Loro lo rechaza.

#### Qué carpetas ve Loro

Loro no muestra todo tu disco. Ve estas carpetas:

- **Carpetas de proyectos.** En Ajustes, en la sección «Proyectos y trabajo», está el apartado «Carpetas de proyectos». Cada subcarpeta de esas carpetas aparece como un proyecto en la lista. Si no has configurado ninguna, Loro usa las carpetas habituales del Mac que existan (`~/proyectos`, `~/Projects`, `~/Developer`) o, si no hay ninguna, tu carpeta personal, pero solo como sitio de partida y nunca como proyecto.
- **Carpetas compartidas.** Son proyectos en los que varias conversaciones trabajan a la vez en la misma carpeta, en lugar de tener cada una su copia. Se elige en **Ajustes → Seguridad → «Compartir la carpeta del proyecto»**, en la web.
- **Los proyectos que abres a mano**, aunque no estén en esas carpetas.
- **El sitio donde empieza el agente si no eliges proyecto.** En la misma sección hay una línea que dice «Dónde empieza a trabajar el agente si no eliges ningún proyecto».

Si renombras o mueves la carpeta de un proyecto, las conversaciones que estaban abiertas en ella no encuentran su carpeta, y cada mensaje falla con un aviso de que la carpeta de trabajo no existe. Vuelve a añadir el proyecto en su carpeta nueva y sigue.

#### Qué no ve Loro, y por qué

- **Archivos y carpetas ocultos** (los que empiezan por punto). El explorador no los muestra, salvo que actives «Mostrar archivos ocultos».
- **Enlaces que apuntan fuera del proyecto.** Loro no los muestra ni los sigue.
- **Rutas protegidas.** Son lugares que Loro nunca enseña ni entrega al chat, aunque el agente los pida: las claves SSH, las credenciales de AWS, Azure, Google Cloud, GitHub CLI, npm y PyPI, los archivos `.env`, los tokens de cada motor, las credenciales de Git, los archivos de inicio de la shell (como `.zshrc`) y el llavero, los mensajes y las cookies del Mac. Tampoco se ven en el explorador.
- **La carpeta de datos de Loro**, salvo las carpetas donde los agentes trabajan (copias y worktrees).
- **Carpetas de macOS sin permiso.** Si el proyecto está en Documentos, Escritorio, iCloud o un disco externo, macOS puede impedir que Loro lo lea. En ese caso, en Ajustes, sección «Seguridad», hay que dar «Acceso total al disco» a Loro.

#### Permisos por proyecto

Loro no tiene una tabla de permisos por proyecto donde marques qué puede hacer el agente en cada uno. Lo que sí depende del proyecto es esto:

- **En qué carpeta trabaja el agente.** En la del proyecto, y Loro solo abre las que le has dado. El motor, sin embargo, corre con tus permisos: para que el sistema le impida salir de ahí, enciende los «Límites del sistema» (**Ajustes → Seguridad**).
- **Los secretos del proyecto** (apartado siguiente).
- **El perfil del orquestador de ese proyecto.** La opción de cada proyecto dice «Solo afectan a este proyecto; General usa el ajuste de arriba».
- **Los comandos guardados del proyecto** y su archivo de acciones, `.loro.json`.
- **La cola de mensajes**, que se puede pausar por proyecto.

El modo seguro y el modo de cada chat (Plan, Auto y Aceptar cambios) no se eligen por proyecto. Están en la sección 4.11.

#### Secretos por proyecto

Un secreto es un valor que el agente necesita para trabajar, como una clave de una API o la contraseña de un servicio, pero que no quieres escribir en el chat. Se guarda en Loro y el agente lo recibe como variable de entorno cuando trabaja en esa carpeta.

- **Dónde:** en la web, en Ajustes, tarjeta «Secretos por proyecto». Eliges el proyecto, escribes el nombre y el valor, y guardas. En Android no hay pantalla para los secretos: se gestionan en la web o en el ordenador.
- **El nombre:** debe empezar por una letra mayúscula y seguir con mayúsculas, números o guion bajo, entre 2 y 64 caracteres (por ejemplo `API_KEY`). No se aceptan nombres que cambian cómo funcionan los programas, como los que empiezan por `PATH`, `HOME`, `SHELL`, `LD_`, `DYLD_`, `PYTHON`, `NODE_OPTIONS`, `LORO_` o `VOXNODE_`.
- **El valor:** al menos 6 caracteres. Si guardas un valor vacío, el secreto se borra.
- **Qué pasa después:** el valor no vuelve a verse en la pantalla. Si el agente lo imprime en una respuesta, Loro lo sustituye por el nombre entre comillas, por ejemplo «API_KEY». La ocultación solo funciona si el texto coincide exactamente: si el agente lo codifica (en base64, por ejemplo) o lo parte con un salto de línea, no se oculta.
- **Las copias de trabajo** de ese proyecto reciben también sus secretos.
- **Aviso importante:** el archivo donde se guardan (`project_secrets.json` en la carpeta de datos de Loro) no está cifrado. Tu usuario de macOS lo puede leer, y el agente también puede leer los secretos de su proyecto. Guarda solo lo que el agente necesita.
- **El informe de diagnóstico no oculta estos secretos.** Si un registro los contiene, saldrán tal cual. Lo explico también en la sección de copias y mantenimiento.

### 4.2 Explorador de archivos

El explorador te deja ver y cambiar los archivos del proyecto desde el móvil o desde el navegador, sin abrir el ordenador.

#### Dónde está

- **En la web:** en el panel «Herramientas del proyecto» (el botón que dice «Archivos, Git y terminal»), en la pestaña «Archivos».
- **En Android:** en la hoja de herramientas del proyecto, con la opción «Archivos del proyecto», o en la pestaña «Archivos» del visor de cambios.

#### Navegar

- Las carpetas van primero. Puedes ordenar por nombre, por fecha o por tamaño, con el botón «Orden».
- Las carpetas grandes se cargan por tandas; «Cargar más» trae el resto.
- Los archivos nuevos y los modificados llevan una marca de Git, y las carpetas que contienen cambios también. Así ves de un vistazo qué ha tocado el agente.
- «↑ Carpeta superior» (en la web) y «Carpeta superior» (en Android) te suben un nivel.

<img src="screenshots/guia/archivos.png" width="380" alt="El explorador de archivos del proyecto">

#### Crear, subir, descargar y mover

- **Nuevo archivo** y **Nueva carpeta** crean elementos vacíos en la carpeta donde estás. Al crear una carpeta desde el explorador de carpetas de Loro se puede pedir que se inicialice como repositorio de Git, con la casilla **Iniciar Git en ella**.
- **Subir archivos** y **Subir una carpeta** llevan elementos de tu móvil o de tu navegador al proyecto. Si ya existe un archivo con ese nombre, Loro te pregunta: puedes guardar los dos («Guardar las dos») o sustituir el existente («Sustituir»). Cada archivo puede pesar hasta 100 MB.
- **Descargar** baja un archivo. **Descargar ZIP** baja varios a la vez en un único archivo comprimido, con un límite de 1 GB y 20 000 elementos.
- **Renombrar**, **Mover** y **Duplicar**. Duplicar crea una copia junto al original con un nombre libre, por ejemplo «archivo copia.txt».
- **Eliminar** manda el archivo a la Papelera del Mac, desde donde se puede recuperar. Si el sistema no tiene papelera, el borrado es definitivo, pero solo para archivos o carpetas vacías (es un caso poco frecuente en macOS).
- **Copiar ruta** y **Copiar ruta completa** copian la ruta al portapapeles.
- **Adjuntar al chat** envía el archivo al mensaje que estás escribiendo. Solo se admiten imágenes, PDF, texto y código.

#### Abrir en el ordenador

- **Abrir en el ordenador** (en la web) muestra el archivo seleccionado en el Finder. En Android, «Abrir en el ordenador» pregunta si lo abre como texto o lo muestra en su carpeta, siempre en la pantalla del ordenador.
- **Abrir como texto** muestra el archivo en un editor de texto del ordenador.

Loro nunca ejecuta un archivo que le pidas abrir. Un script se queda como texto.

#### Buscar

El botón «Buscar» abre la búsqueda del proyecto. Eliges dónde buscar:

- **Nombres en el proyecto:** busca por el nombre de los archivos.
- **Texto en el proyecto:** busca dentro del contenido de los archivos.

Hay que escribir al menos dos letras. Se muestran hasta 100 resultados; si hay más, Loro te pide que acotes la búsqueda.

#### Límites

- Solo se editan archivos de texto de hasta 2 MB. Un binario o un archivo de otra codificación no se abre en el editor; puedes descargarlo o abrirlo en el ordenador.
- Los archivos que Loro no entrega (los de la lista de rutas protegidas) no aparecen en el explorador.

### 4.3 Editor de código y visores

#### Editor

- **En la web**, al tocar un archivo de texto se abre en el editor, en su pestaña. Tiene «Guardar», «Deshacer», «Rehacer», «Ir a la línea», «Buscar y reemplazar» (dentro del archivo abierto) y «Opciones del editor».
- **En Android**, el archivo se abre a pantalla completa, con «Guardar», «Deshacer», «Rehacer», «Ir a la línea» y «Buscar y reemplazar». Si intentas cerrar con cambios sin guardar, Loro pregunta «¿Cerrar sin guardar?» con la opción «Seguir editando».
- **Cambios de otro en medio:** si un agente cambia el archivo mientras lo editas, Loro no lo sobrescribe en silencio. Te avisa de que el archivo cambió en el disco y tú eliges: **Recargar** (pierdes tu borrador) o **Conservar lo mío**.
- **Recuperación:** si cierras la página con cambios sin guardar, al volver Loro los recupera y lo dice con el aviso «Se han recuperado tus cambios sin guardar».
- **Android y secretos:** los archivos que suelen guardar claves no se guardan como borrador en el teléfono.
- **Diagramas Mermaid:** la vista de lectura de un archivo Markdown dibuja sus diagramas Mermaid, sin conexión a internet.

#### Vista previa de documentos

Los archivos Markdown, HTML y SVG tienen una vista previa. En la web, el botón «Vista previa» de la barra del editor alterna entre el código y lo que se ve. La vista previa no ejecuta scripts: lo que se muestra es estático.

#### Imágenes

- Las imágenes se abren en un visor a pantalla completa, con el botón «Vista previa» en la web.
- Cuando adjuntas imágenes al chat, Loro las revisa antes de enviarlas. Desde esa revisión puedes recortar y dibujar sobre la imagen («Editar imagen»: herramientas de recorte, dibujo y texto, con «Deshacer», «Rehacer», «Cancelar» y «Listo»).

### 4.4 Revisión de cambios

Cuando el agente cambia archivos, puedes revisar exactamente qué ha cambiado antes de dar el visto bueno. Esta revisión está en la pestaña «Diffs» (en la web, «Diffs»; en Android, la pestaña «Diffs» del visor de cambios, o «Diffs y consola» en la hoja de herramientas).

#### Qué fuente de cambios ver

- **Sesión IA** (en la web, «Sesión IA»): lo que cambió el agente en la conversación. Puedes elegir entre «Último turno» (solo lo del último mensaje del agente) y «Toda la conversación».
- **Git** (en la web, «Git»): lo que cambió frente al último commit, sea del agente o tuyo. En Android, el alcance de Git se elige entre todo, lo preparado para el commit (en Android, «Preparados para commit») y lo que no está preparado («Sin preparar»).

#### Aprobar y descartar

- **Aprobar** marca el archivo como revisado. No cambia nada en el disco: solo deja constancia de que lo has visto.
- **Descartar** devuelve el archivo a como estaba antes del agente. Lo deshace en el disco. No se puede descartar mientras un agente trabaja en el mismo proyecto: Loro lo rechaza hasta que termine.

#### Línea a línea y por bloque

- Cada cambio se muestra con las líneas añadidas en verde y las quitadas en rojo, con la parte exacta que cambió resaltada.
- Un **bloque** es un grupo de cambios seguidos. Con los cambios de Git, cada bloque tiene su botón: «Preparar bloque» para añadirlo a lo que se va a confirmar, y «Descartar bloque» para devolverlo a como estaba. Descartar pide confirmación («Estas líneas vuelven a como estaban. No se puede deshacer.»).
- Si el bloque ha cambiado desde que lo viste, Loro no lo aplica y te pide que recargues los cambios.
- En la web, «Cambio anterior» y «Cambio siguiente» te llevan de un bloque a otro en archivos largos.

#### Comentarios de revisión

En Android puedes comentar una línea concreta del diff («Comentario en línea N»). Cuando envías los comentarios, Loro los une en un solo mensaje para el agente, que empieza así: «Revisión de los cambios. Atiende estos comentarios:». Así el agente recibe todas tus observaciones a la vez, con su línea de referencia.

En la web también puedes comentar una línea del diff: los comentarios se juntan y se envían todos al agente en un mensaje.

### 4.5 Git

Loro usa Git para mostrar el estado del repositorio y para confirmar, ramificar y publicar. Todas estas operaciones pasan por el ordenador donde corre Loro, con tu configuración de Git.

Hay reglas que no se rompen, aunque lo pida el agente o tú desde el móvil:

- **Nunca se fuerza un push.** Si la subida no cabe, Git la rechaza.
- **Un pull nunca crea una fusión.** Solo se actualiza si puede avanzar limpio (lo que Git llama «fast-forward»). Si hay conflictos, no cambia nada.
- **Loro no ejecuta scripts del repositorio.** Loro llama a Git sin ejecutar sus hooks ni sus monitores de archivos, así que un repositorio no puede lanzar código en tu ordenador a través de Loro.
- **Nunca pide una contraseña en el servidor.** Si el remoto pide usuario y contraseña, Loro te dice que abras Terminal en el ordenador, vayas al proyecto y hagas un `git push` una vez para guardar el acceso en el llavero.

#### Estado, preparar y confirmar

- En la pestaña de Git verás los archivos agrupados: «Preparados para commit» y «Sin preparar».
- **Preparar** añade un archivo, o un bloque, a lo que se va a confirmar. **Quitar de preparados** lo saca.
- **Commit** confirma lo que está preparado. Escribes un título (obligatorio) y, si quieres, una descripción.
- El botón **Commit IA** (en Android, «Mensaje de commit (IA)») le pide al agente de la conversación un título con el formato de Conventional Commits y una descripción a partir de los cambios preparados. Si el agente no responde bien, Loro propone un título por defecto con los nombres de los archivos, y puedes cambiarlo antes de confirmar.
- Puedes confirmar y subir a la vez con la opción de subir. Si la subida falla, **el commit sí queda hecho**: Loro te muestra el error de la subida. Revisa el aviso.
- **Descartar cambios de un archivo** (en la web, «Revertir»). Cuidado: si el archivo es nuevo y Git no lo sigue, Loro lo borra del disco, y esa acción no pasa por la Papelera.

<img src="screenshots/guia/git.png" width="380" alt="La pestaña de Git con los archivos sin preparar y nuevos">

#### Sincronizar: Fetch, Pull y Push

- **Fetch** descarga la información del remoto (ramas y commits nuevos) sin tocar tus archivos.
- **Pull** actualiza tu rama con lo del remoto, solo si puede avanzar sin conflictos. Si hay cambios que chocan, Git se niega y no cambia nada.
- **Push** sube tu rama al remoto. Si la rama no tiene remoto asociado, Loro lo crea. Nunca fuerza la subida.
- En la pantalla aparecen los contadores «Commits por subir» y «Commits por bajar», para saber cuánto te separa del remoto.

#### Ramas

- La pestaña «Repositorio» tiene el apartado «Ramas, remotos y etiquetas». Muestra las ramas locales, las ramas remotas y las etiquetas.
- **Nueva rama** crea una rama desde la actual. **Nueva rama aquí** (desde el historial) la crea en un commit concreto.
- **Cambiar a** la rama elegida. Si tienes cambios sin confirmar, Loro pregunta «¿Cambiar de rama con cambios sin confirmar?». Git los conserva si no chocan con la otra rama; si chocan, se niega y no cambia nada.
- **Borrar la rama** solo funciona si ya está fusionada. Git se niega a borrar una rama con commits sin fusionar, para no perderlos.
- Una rama cuya versión remota se borró aparece marcada como «Su rama remota se borró».

#### Historial

- El historial dibuja las ramas y los commits como un grafo de carriles. Muestra hasta 1000 commits; «Cargar más commits» trae los siguientes.
- Al tocar un commit ves su autor, sus fechas, sus referencias, sus archivos y sus cambios. «Copiar SHA» copia su identificador.
- Puedes filtrar por mensaje, autor o SHA («Filtrar por mensaje, autor o SHA»).
- «Ver en Diffs» te lleva a los cambios de ese commit en la pestaña de cambios.

#### Apartar cambios (stash)

Si quieres dejar a un lado tus cambios para trabajar en otra cosa, usa **Apartar los cambios actuales**. Aparecen como «Cambios apartados (stash)», incluidos los archivos nuevos. Desde ahí puedes **Recuperar** los cambios en tu carpeta o **Eliminar** el apartado, que pide confirmación («¿Borrar estos cambios apartados?»).

#### Copias de trabajo

Una copia de trabajo es una segunda carpeta del mismo repositorio, en otra rama. Sirve para trabajar en algo sin tocar tu carpeta principal.

- **Nueva copia en una rama** crea esa carpeta junto al proyecto, con el nombre de la rama.
- **Quitar esta copia** borra su carpeta. La rama y sus commits se conservan. Si la copia tiene cambios sin confirmar, Git no la borra.
- Las copias que crea Loro para las conversaciones aparecen con el nombre «Copia de Loro».

#### Pull requests (solo GitHub)

Las solicitudes de fusión solo funcionan con repositorios de GitHub, y necesitan el programa `gh` instalado en el ordenador y con sesión iniciada. Si el proyecto usa otro servicio, como GitLab o Gitea, Loro dice «Las solicitudes de fusión solo funcionan con repositorios de GitHub de momento» y no intenta nada.

Con GitHub, el panel de la rama muestra:

- Si hay solicitud abierta. Si no, «No hay pull request para esta rama.» y el botón «Crear pull request», con un título (si lo dejas vacío, se toma de los commits) y la opción de borrador.
- Las comprobaciones de integración continua, marcadas como pasadas, fallidas o pendientes. También si hay «Tiene conflictos».
- **Fusionar.** Pide confirmación («¿Fusionar esta pull request?») y avisa de que se fusiona en la rama base en GitHub, con todos los commits juntos (squash).

#### Puntos de control (checkpoints)

Un punto de control es un momento en el que el agente cambió el proyecto. Puedes volver a cualquiera de ellos.

- En la web, el botón «Checkpoints» (o «Puntos de control») aparece en la barra de cambios de la sesión IA. En Android, es el diálogo «Checkpoints» de la pestaña de cambios.
- La lista muestra los turnos de la conversación que cambiaron archivos del proyecto. Cada uno tiene «Volver a antes de este turno».
- Volver cambia los archivos del proyecto a como estaban **antes** de ese turno, y también deshace los turnos posteriores. Lo que hay ahora se guarda como un turno más, así que puedes deshacer la vuelta atrás.
- Si un turno está trabajando ahora, volver espera a que termine: «Un turno está trabajando ahora: volver espera a que termine».
- Si hay un conflicto con los archivos, Loro no cambia nada y te lo dice.

#### Qué no funciona sin Git

El proyecto puede no tener Git, o el ordenador puede no tener Git instalado. Esto es lo que pasa:

- **Sin Git instalado**, Loro responde «No se pudo lanzar Git» con el motivo. Las pestañas de Git no funcionan.
- **Carpeta sin repositorio**, Loro responde «Este proyecto no es un repositorio Git.» (en la web, «El proyecto actual no es un repositorio Git»). Las acciones de Git no se pueden hacer.
- **Los cambios de la sesión IA** dependen de Git para calcularse. Sin Git, la revisión no muestra archivos.
- **Los puntos de control** dependen de la misma lógica, así que tampoco aparecen en un proyecto sin Git.
- **Las tareas programadas** necesitan un repositorio de Git. Si el proyecto deja de tenerlo, la tarea aparece como «El proyecto ya no tiene Git».
- **El principal del orquestador en paralelo** también necesita Git («Necesita Git.»).
- **Sí funcionan sin Git:** el explorador de archivos, el editor, la búsqueda, las acciones del proyecto, la terminal, la vista previa, los artefactos, la actividad y las copias de seguridad.

### 4.6 Terminal remota

La terminal remota te da una consola real en el ordenador, dentro de la carpeta del proyecto, desde la app o desde la web. Es la herramienta más potente de Loro y la más arriesgada, así que se explica con cuidado.

#### El riesgo

- **Da un shell en tu ordenador**, con tus permisos de usuario. Quien tenga tu clave de acceso puede ejecutar cualquier comando: leer, cambiar o borrar archivos, usar la red o instalar programas.
- **Está apagada por defecto.** Solo se puede activar desde el propio ordenador, no desde la app.
- **La clave de acceso es la única barrera.** Por eso Loro pide confirmación al activarla.

Actívala solo si la vas a usar, y apágala cuando termines.

#### Cómo se activa

- En el ordenador, en Ajustes, en la tarjeta «Terminal remota». Al activarla, Loro pregunta «¿Activar la terminal remota?» y explica el riesgo antes de cambiar nada.
- En Android no se activa: la pantalla te dice que la clave de acceso, los dispositivos emparejados y la terminal remota se gestionan en el ordenador, en **Ajustes → Seguridad**.
- Si la apagas, las consolas se cierran y la vista previa deja de funcionar.

#### Consolas

- **Nueva terminal** abre una consola en la carpeta del proyecto. Puedes tener hasta 8 por proyecto y 24 en total.
- Las consolas **sobreviven a la desconexión**: si el móvil se duerme o pierde la red, al volver encuentras la sesión como la dejaste. Si una consola se cierra porque su programa terminó, su última salida se conserva unos 10 minutos.
- **Buscar en la salida** busca texto en lo que ha escrito la consola. «Copiar» y «Pegar» funcionan como en cualquier terminal.
- **Reiniciar esta terminal** cierra la sesión y abre otra nueva. Loro pide confirmación («¿Reiniciar esta terminal?») porque los procesos de esa sesión se detienen.
- **Cerrar** una consola pide confirmación («¿Cerrar esta terminal?»).
- Las consolas solo funcionan en Mac y Linux. En Windows, Loro no las ofrece.
- Cuando un comando largo (de 10 segundos o más) termina, Loro avisa con «Ha terminado un comando en la terminal».

![El terminal del proyecto](screenshots/05-terminal.png)

#### Comandos del proyecto

Los comandos que usas a menudo se pueden guardar para el proyecto:

- Aparecen en «Comandos recientes» y en la lista de comandos del proyecto. Puedes guardar uno con «Guardar comando», con un nombre.
- Cada comando tiene una opción de confirmación: **«Ejecutar directo»** lo lanza sin preguntar, y **«Pedir confirmación»** pide permiso antes de ejecutarlo. Loro recomienda la confirmación para los comandos sensibles, como los de publicar (deploy), subir (push) o reiniciar.
- Borrar un comando guardado pide confirmación y lo quita solo de este proyecto.

#### Terminal en Android

En Android, la pestaña «Terminal» del visor de herramientas abre las consolas del proyecto para ejecutar comandos en tu ordenador. La pantalla te recuerda que es un shell del ordenador: «Abre una consola en la carpeta del proyecto para ejecutar comandos en tu ordenador.».

### 4.7 Acciones rápidas del proyecto

Las acciones son botones para las tareas habituales del proyecto: probar, revisar el estilo del código (lint), compilar, publicar o arrancar el programa. Aparecen con el nombre «Acciones del proyecto», tanto en la web como en Android.

Hay tres fuentes, que se combinan sin duplicarse:

- **Las que guardas tú** en la terminal.
- **La receta del proyecto**, el archivo `.loro.json` de la raíz del repositorio. Se edita desde «Herramientas MCP».
- **Las que Loro detecta** en los archivos del proyecto. Por ejemplo, si hay un `package.json` con scripts, ofrece sus `lint`, `test` y `build`. Si hay un `gradlew`, ofrece pruebas y compilación de Android. Si hay un `pyproject.toml` o un `requirements.txt`, ofrece pruebas de Python y el lint con ruff.

Las acciones que publican (cuyo nombre o comando contiene `deploy`, `publish`, `release`, `push`, `swap` o `prod`) **piden confirmación** antes de ejecutarse. En la receta, la acción `deploy` siempre pide confirmación.

Las acciones corren en la carpeta del proyecto, con los secretos del proyecto disponibles como variables de entorno. Para cada ejecución, Loro guarda la salida y resume el resultado en una frase (por ejemplo, «todas las pruebas pasaron» o «fallaron 2 pruebas»).

En el chat también puedes usar los comandos `/tests` y `/lint`. Ejecutan la acción del proyecto sin gastar un turno del agente. En la web aparece también «Ejecutar el proyecto (sin gastar turno)».

### 4.8 Vista previa

La vista previa te deja ver en el móvil o en el navegador una aplicación que estás ejecutando en tu ordenador, por ejemplo un servidor de desarrollo en `127.0.0.1`.

- **Dónde está:** la pestaña «Vista previa» (en la web, «Preview»; en Android, «Vista previa web»). Hay también «Vista previa del proyecto» en la web.
- **Requisito:** la terminal remota debe estar activada (sección 4.6). Si no, la vista previa no responde.
- **Qué puerto:** eliges un puerto local. Loro guarda los últimos 8 puertos que has usado en cada proyecto, para elegirlos de nuevo sin escribirlos.
- **Caducidad:** cada vista previa tiene un enlace válido 30 minutos. Si caduca o apagas la terminal remota, aparece «La vista previa caducó o se desactivó». Vuelve a abrirla.
- **Solo lectura:** la vista previa solo acepta peticiones de lectura (GET).
- **Puertos bloqueados:** Loro no abre el puerto suyo, ni el del motor de los agentes (4096), ni los de depuración del navegador (9222 y 9229), ni los de bases de datos habituales (MySQL, PostgreSQL, Redis, memcached, Ollama y MongoDB).
- **Redirecciones:** la vista previa solo sigue redirecciones dentro del mismo puerto. Si la aplicación redirige a otro sitio, aparece «La vista previa recibió una redirección fuera del puerto permitido».

### 4.9 Galería de artefactos

Un artefacto es un archivo que el agente ha creado como documento, por ejemplo un informe o una guía. Cuando un agente crea un documento del proyecto, Loro lo guarda en la galería.

- **Dónde está:** la pestaña «Artefactos» (en la web, «Artifacts»; en Android, «Artefactos» en el visor de herramientas).
- **Qué ves:** la lista de artefactos del proyecto, con la conversación que lo creó. El buscador «Buscar artefactos…» filtra la lista.
- **Abrir:** muestra el archivo. Si el archivo ya no existe, aparece «El archivo ya no existe».
- **Quitar de la lista:** quita el artefacto de la galería, pero **el archivo se queda en el proyecto**. Es solo una lista.
- La galería guarda hasta 200 artefactos por proyecto. Cuando hay más, se quedan los más recientes.

### 4.10 Autómatas: puestos y tareas programadas

**Autómatas** reúne lo que trabaja por su cuenta, sin que estés delante: los **puestos** y las **tareas programadas**. Las dos cosas trabajan siempre en una **copia del proyecto**, nunca en tu carpeta, y lo que cambien espera tu aprobación.

#### Dónde está

- **En la web:** la pestaña **Autómatas** (el icono de un grupo de personas) del panel de herramientas.
- **En Android:** la opción **Autómatas** de la hoja de herramientas.

![Autómatas en la web: cifras del equipo, un bot por puesto y las plantillas](screenshots/13-team.png)

#### Puestos y tareas: la diferencia

- Una **tarea programada** es un encargo que se repite (una vez, cada día, cada semana o cada pocas horas). Cada ejecución hace lo que pone el encargo y ya está.
- Un **puesto** es un encargo con **mandato**: tiene un nombre, de qué se encarga, qué puede hacer y unos topes. Loro hace cumplir ese mandato por sí mismo, no se lo pide al modelo. Además, un puesto puede despertarse por cosas que pasan en el proyecto, recuerda lo que hizo y te deja un **parte** cada vez que actúa.

#### El equipo de bots

Cada puesto aparece como un **bot**: un robot con su cara y su color. Encima de los bots hay cuatro cifras del equipo: cuántos bots hay (y cuántos están activos), cuántos **te necesitan** (o, si ninguno, cuántos trabajan ahora), los **tokens de hoy** entre todos y las **actuaciones de esta semana**.

El avatar de cada bot dice cómo está:

| Cómo se ve | Estado | Qué significa |
|---|---|---|
| Punto verde, etiqueta «En espera» | En espera | Activo, esperando su hora («Actúa en 3 h 20 min») o algo que lo despierte («En espera de que pase algo»). |
| Anillo azul que late, etiqueta «Trabajando» | Trabajando | Está actuando ahora; la tarjeta se actualiza sola hasta que acaba. |
| «!» naranja, etiqueta «Te necesita» | Te necesita | Dejó un cambio o una propuesta que espera tu decisión. |
| «!» rojo, etiqueta «Falló» | Falló | Su última actuación falló, se salió de su mandato o se paró en su tope de tiempo. |
| Gris con punto gris, etiqueta «Desactivado» | Desactivado | No actúa solo. «Actuar ahora» sigue funcionando. |

La **tarjeta** de cada bot enseña de qué se encarga, el principio de su último parte (o «Aún no ha actuado»), cuándo actúa, sus diez últimas actuaciones como puntos de colores (verde: dio su parte; azul: se aplicó; gris: lo descartaste; naranja: espera tu decisión; rojo: falló), los tokens que gastó hoy y una barra con sus actuaciones de hoy frente a su tope diario.

#### La ficha de un bot

Al tocar un bot se abre su **ficha**, sin abrir la conversación:

![La ficha de un bot: parte, consumo, historial y contrato](screenshots/15-bot.png)

- **Botones:** **Actuar ahora** (**Detener** mientras trabaja), **Desactivar** (para también lo que esté haciendo) o **Activar**, **Ver y editar**, **Abrir la conversación** (la de su última actuación) y **Eliminar**.
- **Último parte:** el texto entero y **Escuchar** para oírlo.
- **Consumo:** tokens y minutos de su última actuación, tokens de hoy, actuaciones de hoy frente a su tope y una barra por día con los tokens de los últimos 7 días.
- **Historial:** cada actuación con su resultado, fecha, modelo, minutos, tokens y archivos, su resumen y un botón para abrir su conversación. Un modelo nuevo hereda este historial, y se le recuerda al puesto.
- **Su contrato:** lo que puede hacer, sus topes, lo que lo despierta, su autonomía, el encargo y un resumen por modelo.

#### Crear un puesto

Pulsa **Puesto nuevo**, o empieza desde una **plantilla** (las fichas con cara y un «+»: Guardián de calidad, Traducciones, Seguridad y Publicación; el Secretario se ofrece mientras no tengas uno). Un puesto creado desde una plantilla **se crea desactivado**: revísalo y actívalo desde su ficha cuando te convenga.

Rellena:

- **Nombre del puesto** y **Su cara:** doce caras para elegir. Si no eliges ninguna, se saca una de su nombre.
- **Qué pedirle:** de qué se encarga, con el mismo texto que escribirías en el chat.
- **Motor, modelo, modo y esfuerzo.**
- **Cuándo:** igual que una tarea (ver más abajo), o **Solo cuando pase algo**.
- **Qué puede hacer:** **Solo leer e informar** o **Cambiar archivos en su copia (te esperan)**. Nace en solo lectura.
- **Topes:** **Actuaciones por hora como máximo** (1 a 12, de serie 2), **Actuaciones al día como máximo** (1 a 48, de serie 6), **Minutos por actuación como máximo** (1 a 240, de serie 20) y **Archivos cambiados por actuación como máximo** (1 a 500, de serie 30). Los fabricantes de los motores pueden limitar el uso automático de las suscripciones: deja los topes bajos.
- **Carpetas donde aplica sus cambios solo:** solo si puede cambiar archivos. Vacío: siempre pregunta (ver «Autonomía»).
- **Auditor de otro fabricante:** ver más abajo.
- **También actúa cuando pasa alguna de estas cosas:** ver «Qué despierta a un puesto».
- **Red libre: sus turnos no pasan por el filtro de red** (apagado de serie): ver los Límites del sistema, en la sección 5.4.3.
- **Avisarme en el móvil cuando dé su parte** y **Leer su parte en voz alta**.

El formulario solo enseña los campos que tocan: por ejemplo, con «Cada día» no aparecen la fecha ni el día de la semana.

#### Lo que Loro le impone

- Trabaja **solo en una copia** del proyecto y **no puede hacer push** ni desplegar con las herramientas de Loro (la sección 5.4.3 dice qué lo sujeta en cada sistema).
- Si solo puede leer, **descarta** lo que cambie. Si cambia más archivos de los permitidos, lo descarta también y la actuación queda como «Se salió de su mandato».
- Al llegar a su tope de minutos **se detiene** («Parado al llegar a su tope de tiempo»). Al llegar a su tope de actuaciones por hora o por día, espera.
- Con los **Límites del sistema** encendidos para los puestos (sección 5.4.3), el sistema operativo lo encierra además en la carpeta de su turno.

#### Qué despierta a un puesto

Además de su hora, un puesto puede actuar cuando pasa alguna de estas cosas. Loro las vigila sin gastar cuota, y lo que llega en cinco minutos va junto en una sola actuación:

- **Al empezar mi día.**
- **Un commit nuevo** en su proyecto, o **un cambio de rama**. La primera vez solo apunta en qué commit está el proyecto: los commits de antes no lo despiertan.
- **Falla una comprobación del proyecto.**
- **El disco está casi lleno.**
- **A un motor se le acaba la cuota** (menos del 20 %).

#### El Secretario y su parte diario

El **Secretario** es un puesto de solo lectura que cada mañana te cuenta qué te espera, qué hicieron tus otros puestos y qué cuotas se acaban. Si no hay novedades, el parte lo escribe Loro **sin gastar cuota**.

#### Autonomía

Un puesto que puede cambiar archivos deja sus cambios esperando tu aprobación. Si le das **carpetas donde aplica sus cambios solo**, los aplica por su cuenta, pero solo si todo lo que cambió está dentro de esas carpetas, el turno terminó bien y el libro de pruebas no tiene nada sin probar. Con el auditor encendido, además, solo tras una auditoría limpia. En el historial queda como «Aplicado por el puesto».

#### Auditor de otro fabricante

Con el **auditor** encendido, antes de que te lleguen los cambios de un puesto, un motor de **otro fabricante** (se elige por el fabricante del modelo, no por el motor) intenta romperlos, en solo lectura. Gasta más cuota.

#### Comparar modelos

Debajo de las tareas está **Comparar modelos**: Loro repite algunos de tus encargos recientes (de 1 a 6) con dos modelos, cada uno en una copia del proyecto como estaba antes del encargo, y pasa las comprobaciones que esos encargos pasaron. La primera vez solo calcula lo que cuesta. Gasta cuota de los dos. Lo que no mide: lo bueno que es el código más allá de las comprobaciones, ni los encargos sin comprobación.

Con **Probar de noche los modelos nuevos** (apagado de serie), cuando un motor trae un modelo que Loro no conocía, esa noche lo compara con el que usas y el parte de la mañana dice cómo fue. No cambia nada sin ti: si te convence, **Usarlo en esos puestos**.

#### Tareas programadas

Una **tarea programada** sirve, por ejemplo, para revisar cada mañana si fallan las pruebas o para resumir los cambios de la semana. Pulsa **Tarea nueva** y rellena:

- **Qué pedirle:** el encargo.
- **Motor, modelo, modo y esfuerzo.** Los niveles de esfuerzo son «Bajo», «Medio» y «Alto».
- **Cuándo:** **Una vez** (con **Fecha y hora**), **Cada día** (con **Hora**), **Cada semana** (con **Día** y **Hora**) o **Cada tantas horas** (con las **Horas entre ejecuciones**, de 1 a 743). Solo aparecen los campos de la opción elegida.
- **Solo si el proyecto ha cambiado desde la última vez:** la tarea no llama al agente si el proyecto no cambió desde su última ejecución («Omitida: el proyecto no ha cambiado»). No aparece en una ejecución única.
- **Seguir siempre en la misma conversación:** las ejecuciones se suman a una misma conversación. Si cambias el motor o el proyecto, empieza una nueva.

Loro admite hasta 50 tareas y puestos. Solo se admiten proyectos con Git; si el proyecto deja de tenerlo, aparece «El proyecto ya no tiene Git».

Si la tarea no tiene nada que contar, el agente responde exactamente «Sin novedades» y Loro no te molesta. Si dice algo más, aparece como resultado en la **Actividad** (sección 4.11) y, si configuraste un aviso fuera de la app, recibes «Tarea programada terminada».

**Acciones:** **Ver y editar**, **Ejecutar ahora** (sin comprobar si el proyecto cambió; **Detener** mientras trabaja), **Desactivar** (para también lo que esté haciendo) o **Activar** (al activarla recalcula su próxima ejecución, «Siguiente») y **Eliminar** (pregunta «¿Borrar esta tarea?»). La tarjeta dice cómo acabó la última ejecución: informó, falló o se paró en su tope de tiempo. Si el dispositivo desde el que la creaste deja de estar emparejado, Loro desactiva sus tareas.

#### Si el ordenador dormía

El ordenador debe estar encendido. Una ejecución perdida mientras dormía se hace **una sola vez** al despertar, aunque se hayan perdido varias. «Mantener el ordenador despierto» (Ajustes › Conexión) evita que se duerma.

#### Conversaciones que siguen solas tras quedarse sin cuota

Si un motor se queda sin cuota en medio de una conversación, esa conversación puede seguir sola un minuto después de que vuelva la cuota: «Esta conversación puede seguir sin ti un minuto después de que vuelva la cuota». Aparece en Autómatas, donde puedes cancelarla.

### 4.11 Actividad y avisos al dueño

La **Actividad** responde a dos preguntas: qué está trabajando ahora, y qué espera tu decisión.

#### Lo que espera tu decisión

En la web, el panel «Actividad» muestra la lista «Lo que necesita tu decisión o tu revisión». En Android, la opción «Actividad» de la hoja de herramientas muestra el mismo contenido, con un número que indica cuántas cosas esperan. Esto incluye:

- **Permisos y preguntas** de un agente que está trabajando.
- **Trabajos en segundo plano**, como una orquestación que trabaja sola. Cancelar la fila **detiene** ese trabajo.
- **Cambios pendientes de aprobar** de las copias de una conversación.
- **Resultados de las tareas programadas y los partes de los puestos** (sección 4.10).
- **Informes sin entregar**, cuando un ejecutor de una orquestación no llegó a su principal, por ejemplo porque el proyecto siguió ocupado o el servidor se reinició.
- **Turnos interrumpidos**: un turno que el servidor no terminó porque se reinició.
- **Permisos abandonados**: cancelados porque nadie contestó.

> Quitar de la lista una fila de trabajo que sigue en marcha **la detiene**. No es solo ocultarla.

#### Historial

Abajo de la lista, la Actividad guarda un historial de los turnos que han terminado, del más reciente al más antiguo, con las alertas de seguridad. Las alertas avisan de un dispositivo emparejado, de una clave de acceso cambiada, de la terminal remota activada, de muchos intentos fallidos o de rutas sensibles mencionadas en una respuesta.

#### Marcas en la lista de conversaciones

Cada conversación de la lista muestra una marca según su estado: esperando (a ti), en marcha, con cambios, fallida o lista. Mirar la conversación quita la novedad, salvo que queden cambios por aplicar. Si **tú** paras un turno, no queda ninguna marca, porque lo has hecho tú.

#### Avisos dentro de la app

- En Android, los avisos llegan a «Avisos de Loro» (notificaciones de la app).
- En la web, los avisos se muestran en la esquina superior derecha y se guardan en la campana (**Avisos recientes**).

#### Permisos que pide una herramienta

Cuando una herramienta de Loro necesita tu aprobación (por ejemplo, una acción que publica algo), aparece una tarjeta de permiso. Solo se muestra una tarjeta a la vez. Si no respondes en 10 minutos, Loro rechaza la acción y el agente lo sabe.

#### Aviso fuera de la app

Puedes configurar **un aviso fuera de la app** en Ajustes: «Aviso fuera de la app (opcional)». Es una dirección web (`http` o `https`) a la que Loro envía un texto corto cuando pasa algo que espera tu decisión:

- Un permiso o una pregunta.
- Un error o el fin de un turno.
- Un comando de la terminal que ha terminado.
- Cambios pendientes de aprobar.
- Una tarea programada terminada.
- Una alerta de seguridad.

El aviso **nunca incluye** la conversación ni la respuesta del agente. Solo lleva una frase corta. Puedes usarlo con servicios de notificación como ntfy, Telegram o Home Assistant.

Ten en cuenta tres cosas:

- Loro envía el aviso en segundo plano, con un límite de 5 segundos. Si el servicio no responde, el aviso **se pierde**: no hay reintentos.
- La dirección se guarda en claro en el ordenador. Usa una dirección que no te importe que alguien lea en el disco.
- Las alertas de seguridad usan el mismo aviso. Si lo configuras, recibirás también las alertas de acceso.

### 4.12 Copias de seguridad cifradas

Loro guarda sus datos de trabajo en bases de datos del ordenador: conversaciones, la cola de mensajes, el conocimiento compartido, la actividad y las tareas. Las copias de seguridad cifradas guardan una copia de esas bases en un formato que solo se puede abrir con una clave.

#### Cómo se configura

En Ajustes, en «Copias de seguridad cifradas», eliges la frecuencia:

- **No hacer copias.**
- **Cada día.** Es la opción por defecto.
- **Cada semana.**

Si cambias la frecuencia, Loro lo guarda y dice «Copias de seguridad actualizadas.».

#### Dónde quedan

- Se guardan en la carpeta de datos de Loro, dentro de `db_backups/programadas`. Cada copia tiene la extensión `.enc`.
- Loro conserva las **7 últimas copias** de cada base de datos y borra las más antiguas.

#### La clave: backup.key

- Las copias se cifran con una clave que Loro crea la primera vez, en el archivo `backup.key`, dentro de la carpeta de datos.
- **Sin ese archivo no se puede abrir ninguna copia.** Guárdalo también fuera del ordenador, en un lugar seguro.
- Es una clave propia de las copias. Cambiar la clave de acceso de Loro no la cambia, así que las copias antiguas siguen siendo legibles.

#### Qué no cubren

- **No copian el código de tus proyectos**: solo las bases de datos de Loro (según el código). Tus proyectos deben estar en Git con un remoto, o en otra copia de seguridad.
- **Las copias de una base antes de una actualización de Loro** se hacen aparte, y **no van cifradas**. Loro guarda las cinco últimas, en la carpeta de datos.
- **Las bases en uso** tampoco están cifradas: solo las copias programadas lo están.

#### Restaurar

No hay una pantalla para restaurar una copia: se hace en el ordenador, con la orden `loro --restore-backup ARCHIVO.enc`, que deja la base descifrada junto al archivo. Si necesitas recuperar una base, haz primero una copia de la carpeta de datos entera y pide ayuda antes de tocar nada.

### 4.13 Modo seguro y permisos del agente

El modo seguro hace que el agente pida tu permiso antes de acciones sensibles. Y hay otros mecanismos que siempre están activos.

#### Modo seguro

- **En la web:** «Modo seguro: pedir permiso antes de acciones sensibles» (en el chat, «Modo seguro (pedir permiso)»).
- **En Android:** en Ajustes, la sección «Acciones de riesgo y modo seguro», con el interruptor «Modo seguro» y la explicación «Pedir confirmación antes de acciones sensibles».
- Es un ajuste general de la sesión: no se elige por proyecto.

Con el modo seguro activo:

- **Claude Code** y **Codex** te preguntan antes de cada acción. Solo quedan en solo lectura si el chat está en modo Plan o si el turno no tiene a nadie a quien preguntar.
- **Antigravity** también te pregunta antes de cada acción y te enseña la orden entera. Sigue en la misma conversación. Si el turno no tiene a nadie a quien preguntar, queda en solo lectura.
- **Los agentes de «Más motores (ACP)»** preguntan cuando su propio programa lo pide.
- **OpenCode** usa su agente de plan (solo lectura): no pregunta, y tampoco cambia nada.
- Las herramientas de Loro, como las que publican o cambian algo, **te piden permiso** con la tarjeta de permiso de la Actividad.

#### Modos del chat

Cada chat tiene un modo que decide qué puede hacer el agente. Para Claude Code, los modos son:

- **Plan:** solo lectura. El agente analiza y propone, pero no cambia archivos.
- **Acepta cambios** (así lo llama Android; en la web, **Aceptar ediciones**): el agente puede editar archivos. Los comandos que no estén aprobados de antemano se deniegan.
- **Auto:** Claude Code decide por sí mismo qué acciones son seguras.

En Ajustes → Motores, el grupo «¿Cuánta libertad le das al agente?» de Claude Code (Editar archivos / Automático / Sin restricciones) cambia lo que hace el modo Auto. Con «Sin restricciones» (`bypassPermissions`), Auto se ejecuta **sin ninguna comprobación de permisos**. Úsalo solo si confías del todo en el encargo.

#### Otras barreras que siempre están

- **Rutas protegidas:** las claves y credenciales de tu usuario nunca se entregan al chat, aunque el agente las pida (sección 4.1).
- **Secretos del proyecto:** lo que el agente imprime con un secreto aparece oculto en la pantalla (sección 4.1).
- **Acciones que publican:** piden confirmación antes de ejecutarse (sección 4.7).
- **Terminal remota:** apagada por defecto (sección 4.6).

---

# 5. Memorias, ajustes y ayuda

Este capítulo explica cuatro cosas: cómo los agentes comparten lo que aprenden (memorias y skills), cómo conectar Loro con herramientas externas (servidores MCP), la biblioteca de prompts, y todas las pantallas de **Ajustes**. El último apartado es una ayuda: preguntas frecuentes, qué hacer cuando algo falla, un glosario y un resumen de seguridad.

Las pantallas se describen tal y como aparecen en la web y en la app Android. Cuando algo cambia de un sitio a otro, verás «En la web» o «En Android».

![Ajustes en la web: menú de secciones y buscador](screenshots/guia/ajustes-web.png)

---

### 5.1 Memorias y skills

Los agentes olvidan lo que aprendieron en cuanto termina una conversación. Las **memorias** y las **skills** son la forma de que no lo olviden, y de que lo que aprende uno lo sepan todos los motores (Claude Code, Codex, Antigravity y OpenCode).

#### Qué es cada cosa

**Memoria.** Es una nota breve: una frase o dos. Por ejemplo: «El servidor de pruebas se reinicia con `make dev-restart`» o «Prefiero que los commits vayan en español». Cada memoria puede tener hasta 2000 caracteres. Al empezar una conversación, el agente recibe las memorias en un bloque de contexto. Ese bloque tiene un presupuesto total de **1500 caracteres** por proyecto; si las memorias ocupan más, las que no caben quedan fuera (ver «Cuando la memoria está llena», más abajo).

**Skill.** Es una guía o un procedimiento largo: cómo desplegar una aplicación paso a paso, cómo revisar un cambio, cómo preparar una base de datos de pruebas. Una skill vive en una carpeta con un archivo `SKILL.md`. El agente no recibe la guía completa al empezar: solo recibe su **nombre** y su **descripción**, y la lee cuando una tarea la necesita. Por eso una skill no ocupa espacio en la memoria.

Regla práctica: si cabe en una frase, es una **memoria**; si son pasos, es una **skill**.

#### Dónde está

**En la web.** En la barra del chat hay un botón de **Conocimiento**. Muestra un número cuando hay propuestas pendientes. El panel tiene cuatro pestañas: **Memorias**, **Propuestas**, **Skills** y **Descubrir**.

**En Android.** Se abre desde la hoja de acciones del chat, con la opción **Conocimiento**. Ahí también aparece el número de propuestas pendientes.

![Conocimiento: memorias y propuestas pendientes](screenshots/09-knowledge.png)

#### Memorias por proyecto o generales

Cada memoria tiene un **ámbito**:

- **Proyecto:** solo la reciben los agentes que trabajan en ese proyecto.
- **General:** la reciben todos los agentes, en cualquier proyecto.

En la pestaña Memorias puedes filtrar por **Todas**, **Proyecto** o **General**. Una subcarpeta de un proyecto comparte la memoria de su proyecto (Loro busca la raíz del repositorio).

#### Crear una memoria

1. Abre Conocimiento y pulsa **Nueva memoria**.
2. Escribe el texto. Puedes poner un título; si lo dejas vacío, Loro usa la primera línea.
3. Elige la **categoría**:
   - **Entorno**: cómo está montado algo («la base de datos corre en el puerto 5433»).
   - **Trampa**: algo que da problemas y conviene recordar.
   - **Preferencia**: cómo prefieres que trabaje el agente.
   - **Decisión**: algo que ya se decidió y no hay que volver a discutir.
   - **Ubicación**: dónde están las cosas (carpetas, servidores, cuentas).
   - **Otro**.
4. Elige el **ámbito**: este proyecto o todos.
5. Guarda.

Reglas que Loro aplica:

- **Nunca guardes contraseñas ni claves.** Loro rechaza los textos que parecen un secreto. Guarda solo dónde están.
- Si ya hay una memoria parecida, Loro te avisa con «Ya hay una memoria parecida. ¿Guardar las dos?». Puedes elegir **Guardar como nueva** o cancelar y editar la existente.

#### Editar, quitar y borrar

- **Editar:** cambia el texto, el título, la categoría, el ámbito o el proyecto de una memoria. Al guardar, el agente recibe la versión nueva en la siguiente conversación en la que haga falta.
- **Borrar memoria:** la elimina. Antes te pregunta; los agentes dejan de recibirla.

Si quieres conservar una copia de tus memorias, expórtalas antes (ver «Importar y exportar»). Una memoria borrada no se puede recuperar.

#### Cuando la memoria está llena

Si las memorias de un proyecto ocupan más de 1500 caracteres, el panel muestra el aviso **«Las memorias pasan del límite»**, con el texto «Las memorias ocupan X caracteres. Solo caben 1500 caracteres al inicio de cada conversación». Debajo aparece la lista de las memorias que **se quedan fuera**: ningún agente las recibe.

Tienes tres salidas:

1. **Agrupar varias en una skill.** Marca las memorias (en la web, con la casilla de cada una) y pulsa **Agrupar en una skill**.
2. **Editar a mano** la skill que corresponda y borrar después las memorias.
3. **Pedírselo a un agente.** Cualquier agente puede leer memorias y skills y proponer una skill que retire las memorias cuando la apruebes.

Una memoria que no cabe se **salta**, no se corta: las siguientes sí pueden entrar.

#### Convertir una memoria en skill

Cuando una memoria crece o es un procedimiento, pulsa **Convertir en skill** en esa memoria. Se abre el editor de skill con el texto ya copiado:

- **Nombre:** en minúsculas y con guiones (por ejemplo, `desplegar-staging`).
- **Descripción:** cuándo usarla. Es lo único que verá el agente antes de leerla, así que conviene que sea clara.
- **Procedimiento:** el contenido en Markdown.
- **Para:** este proyecto o todos los proyectos.

Pulsa **Revisar y crear**. Si vienes de varias memorias, verás la lista de las que se van a **retirar** («Al crearla se retiran estas memorias»): se quitan de la memoria porque su contenido ya está en la skill.

Si ya existe una skill con ese nombre, el editor te ofrece **Actualizar la existente**. Se sustituye la anterior, pero Loro guarda una copia de la versión previa.

#### Propuestas: los agentes proponen, tú decides

Los agentes **no guardan nada por su cuenta**. Cuando un agente descubre algo útil, lo propone: una memoria nueva, un cambio en una memoria o una skill nueva. La propuesta queda en la pestaña **Propuestas** hasta que la revisas.

Para cada propuesta puedes:

- **Aprobar.** Pasa a ser una memoria (o una skill) activa, y todos los agentes la recibirán desde la siguiente conversación en la que haga falta. En Android, el botón es **Aprobar**; si hay varias, **Aprobar todo**.
- **Editar y guardar.** Cambias el texto antes de aprobarla.
- **Descartar.** La propuesta desaparece. Loro no vuelve a proponer algo parecido durante 14 días.
- **Guardar las dos.** Si la propuesta reemplaza a una memoria existente y prefieres conservar ambas, elige esta opción. Si no la eliges, la propuesta actualiza la memoria existente y no se crean duplicados.

Si la propuesta es de una skill nueva, el texto **Revisar propuesta de skill** te deja ver y editar el contenido, el ámbito y la ruta. Si ya existe una skill con el mismo nombre, eliges **Actualizar la existente** o no la creas.

**El contador de propuestas.** El número de propuestas pendientes aparece:

- En la web, como una insignia sobre el botón de Conocimiento.
- En Android, en la hoja de acciones del chat, en la opción Conocimiento.
- Dentro del panel, en la pestaña Propuestas.

Cuando el número llega a cero, no hay nada que revisar. El texto vacío dice: «No hay propuestas pendientes. Cuando un agente descubra algo útil, aparecerá aquí para que decidas».

**Pedir cambios a un agente.** También puedes pedírselo en el chat, con frases como «actualiza la memoria sobre el despliegue» o «convierte las memorias de despliegue en una skill». Lo que proponga el agente espera tu aprobación igual que cualquier otra propuesta.

#### Skills

La pestaña **Skills** lista las skills disponibles para el proyecto actual: las del propio proyecto (en la carpeta `.agents/skills` del proyecto o en `.claude/skills`) y las generales (guardadas en la carpeta de datos de Loro o en carpetas que tú registres).

- Una skill del **proyecto** gana a una **general** con el mismo nombre.
- Puedes **activar o desactivar** cada skill. Una skill desactivada no aparece a los agentes.
- **Ver** muestra su contenido; **Editar y guardar** lo cambia.
- Si quieres usar skills que tienes en otra carpeta de tu ordenador, usa **Añadir carpeta** (en la pestaña Skills, sección **Carpetas de skills generales**). Te pide la ruta de una carpeta que contiene carpetas con un `SKILL.md`.

Loro **no copia ni instala** skills que encuentra en tus carpetas: solo las lista y las entrega a los agentes.

#### Descubrir: skills y servidores MCP de otras personas

La pestaña **Descubrir** busca skills hechas por otras personas y servidores MCP (herramientas externas, ver el apartado 5.2). Tiene dos fuentes: **Skills** y **Servidores MCP**. En Android aparece como **Descubrir**, con las mismas dos opciones.

El flujo es siempre el mismo:

1. Escribe lo que buscas («Qué buscar»).
2. Abre la **ficha** de un resultado. Antes de instalar nada, la ficha te enseña:
   - El texto completo de la skill, o lo que ejecutaría un servidor MCP.
   - Un **análisis del texto**: si menciona comandos de terminal, borrados de archivos, variables de entorno o claves, si intenta cambiar las reglas del agente, o qué direcciones de internet cita.
   - La **salud del repositorio**: si está archivado, si no tiene licencia, si es una copia de otro repositorio o si no se actualiza desde hace más de un año.
3. Pulsa **Proponer instalación** (en una skill) o **Instalar en Loro** (en un servidor MCP).

Lo que instalas **no se activa solo**: una skill pasa a Propuestas y la apruebas tú; un servidor MCP se instala **desactivado** y tú decides para qué proyectos se enciende.

El análisis es automático y se basa solo en el texto. Un resultado sin avisos **no es una garantía**: la propia pantalla lo dice. Lee la skill antes de aprobarla. Un agente seguirá lo que diga.

#### Qué recibe cada agente

Al empezar una conversación, Loro prepara un bloque de contexto con las memorias que caben y la lista de skills. Si nada ha cambiado desde la última vez en esa conversación, el agente solo recibe un recordatorio corto, para no repetir el bloque entero en cada mensaje.

- **Con herramientas de Loro (MCP):** el agente ve los títulos de las memorias que no caben y puede leerlas cuando las necesita. Lee las skills completas bajo demanda.
- **Sin herramientas de Loro:** recibe las memorias completas (dentro del presupuesto) y la ruta de cada skill.
- **Antigravity** no puede usar servidores MCP externos: recibe las memorias completas dentro del presupuesto y la ruta de cada skill (ver 5.2).

El agente también puede **proponer** memorias y skills (lo que hace que aparezcan en Propuestas), pero nunca las guarda por su cuenta.

#### Importar y exportar

- **Exportar** guarda las memorias activas y las skills del proyecto en un archivo JSON. Los secretos que aparezcan en el texto se ocultan antes de exportar.
- **Importar** lee ese archivo. Las **memorias** se añaden directamente. Las **skills** llegan como **propuestas**, para que las revises antes de que los agentes las usen.

Antes de importar, Loro te pide confirmación con el recuento: «Memorias: X · Skills: Y. Los agentes leen todo esto: importa solo archivos de confianza». Al terminar muestra el resultado: **Memorias**, **Skills por revisar** y **Omitidas**. Las omitidas son las que ya existían con el mismo texto o no eran válidas.

Un archivo que no es de conocimiento de Loro se rechaza con «Ese archivo no es de conocimiento de Loro».

#### Resumen de memorias y skills

| Qué es | Cuánto ocupa | Quién la guarda | Cómo llega al agente |
|---|---|---|---|
| Memoria | Hasta 2000 caracteres; el conjunto de cada proyecto cabe en 1500 | Tú, o tú tras aprobar una propuesta | Al empezar la conversación, dentro del presupuesto |
| Skill | Hasta 50 000 caracteres por skill; no ocupa el presupuesto de memorias | Tú, o tú tras aprobar una propuesta | Nombre y descripción; el contenido se lee cuando hace falta |

---
### 5.2 Servidores MCP y herramientas

**MCP** es una forma estándar de dar herramientas extra a un agente: poder leer tu conocimiento de Loro, consultar el estado de los motores, ejecutar las pruebas del proyecto o usar una herramienta de terceros. En Loro hay dos tipos:

1. **Herramientas de Loro.** Son 25, todas empiezan por `loro_`, y vienen con Loro. Puedes ver cuáles están activas y apagar las que no quieras que use ningún agente.
2. **Servidores externos.** Son programas de terceros que instalas desde **Descubrir** (ver 5.1). Cada uno añade sus propias herramientas.

Además, cada proyecto puede tener sus **acciones del proyecto**: los comandos de revisar código, compilar, probar y desplegar que el agente puede ejecutar.

#### Herramientas de Loro

**En la web:** Ajustes → **MCP**, sección **Herramientas disponibles para los agentes**.
**En Android:** Ajustes → **Herramientas MCP**, sección **Herramientas disponibles**.

Cada herramienta tiene un interruptor. Si la apagas, el agente no la ve en su lista de herramientas. Al guardar, Loro avisa: «Guardado. Se aplica en el siguiente turno». Un turno que ya está en marcha sigue con la lista que tenía.

Estas son las 25 herramientas, con el nombre con el que aparecen en la pantalla:

**Memoria y skills (disponibles en todos los turnos)**

- `loro_list_knowledge`: Buscar en memoria y skills.
- `loro_read_memory`: Leer una memoria.
- `loro_read_skill`: Leer una skill.
- `loro_propose_memory`: Proponer memorias.
- `loro_propose_skill`: Proponer skills.
- `loro_propose_orchestrator_profile`: Proponer equipo del orquestador.

**Orquestador (solo el agente principal)**

- `loro_delegate`: Delegar encargos (orquestador).
- `loro_read_report`: Leer el informe de un ejecutor.
- `loro_team_status`: Ver qué hace cada ejecutor.
- `loro_team_message`: Escribir a un ejecutor en marcha.
- `loro_close_decision`: Cerrar decisiones del equipo.
- `loro_rate_delegation`: Valorar encargos.
- `loro_ask_user`: Preguntar al usuario con tarjeta.

**Equipo (solo los ejecutores del orquestador)**

- `loro_ask_principal`: Preguntar al principal.
- `loro_team_note`: Dejar notas en el tablón del equipo.
- `loro_team_inbox`: Leer lo que llega del equipo.
- `loro_team_decision`: Apuntar decisiones sin respuesta.

**Git, proyecto y utilidades**

- `loro_git`: Git seguro.
- `loro_project_action`: Lint, test, build y deploy.
- `loro_previous_conversation`: Leer la conversación anterior (relevo).
- `loro_send_file`: Enviar archivos al móvil.
- `loro_search_conversations`: Buscar conversaciones del proyecto.
- `loro_server_status`: Estado de motores y cuotas.
- `loro_report_progress`: Avisos de progreso por voz.
- `loro_save_state`: Guardar el estado de la tarea.

Algunas reglas que aplican las herramientas, sin importar si están activadas:

- `loro_git` solo hace escrituras (guardar cambios, ramas, fusionar o subir) fuera de los turnos de **solo lectura**. Bloquea archivos sensibles (claves, `.env`, temporales) y exige confirmación para fusionar o subir cambios.
- `loro_send_file` solo envía archivos según las reglas de descarga del servidor (ver el resumen de seguridad, en la ayuda).
- `loro_search_conversations` busca solo dentro del **mismo proyecto**.

#### Servidores externos

Un servidor externo es un programa que alguien publicó y que se añade a Loro para que los agentes lo usen. Puede ejecutarse en tu ordenador (**local**) o estar en el equipo de otra persona (**remoto**). Esa diferencia importa, así que la ficha la marca:

- **Local:** ejecuta código en tu equipo, con tus permisos. Puede leer tus archivos y usar la red.
- **Remoto:** es un servicio en el equipo de otra persona. Lo que el agente le envía sale de tu máquina.

Pasos para añadir uno:

1. Busca el servidor en **Descubrir → Servidores MCP** y abre su ficha. La ficha dice qué ejecutaría, qué claves pide y qué salud tiene el repositorio.
2. Pulsa **Instalar en Loro**. Se instala **apagado**.
3. Si pide claves (por ejemplo, un token de un servicio), guárdalas en la ficha. Los valores se guardan y nunca se vuelven a mostrar; la pantalla solo indica si la clave está puesta.
4. **Enciende** el servidor para **Este proyecto** o para **Todos los proyectos**.

Reglas importantes:

- Si falta una clave obligatoria, el servidor **no se da a ningún turno**, y la pantalla lo indica con «Faltan claves, así que no se da a ningún turno».
- Un turno que **solo lee** nunca recibe servidores externos.
- **Antigravity no puede usar servidores MCP externos.** Claude Code, Codex y OpenCode sí.
- Un servidor remoto que necesita cabeceras de autenticación no se pasa a Codex. La pantalla no lo avisa.
- **Desinstalar** un servidor borra también sus claves. Antes te pregunta: «¿Quitar este servidor MCP? Sus claves también se borran».

#### Acciones del proyecto

Las acciones del proyecto son los comandos que el agente puede ejecutar en ese proyecto para comprobar su trabajo.

**En la web:** Ajustes → **MCP**, sección **Acciones del proyecto**.
**En Android:** Ajustes → **Herramientas MCP**, sección **Acciones del proyecto**.

Hay cuatro comandos:

- **Lint (revisar código):** busca errores de estilo o de calidad.
- **Pruebas:** ejecuta la batería de pruebas del proyecto.
- **Compilar** (`build`): genera la versión del proyecto.
- **Desplegar** (`deploy`): publica el proyecto. Es la acción más delicada; según el modo de trabajo, Loro puede pedirte confirmación antes de ejecutarla.

Escribe el comando como lo escribirías en una terminal dentro de la carpeta del proyecto. Si lo dejas **vacío**, Loro lo detecta solo (aparece la etiqueta **Autodetectado**). Si no encuentra nada, aparece **Sin definir**.

Lo que guardas se escribe en el archivo `.loro.json` del proyecto. En modo **Plan** el agente no ejecuta estos comandos.

Además:

- **Tiempo máximo por acción:** entre 30 y 900 segundos. Si una acción tarda más, súbelo.
- Si ves «command not found», el programa no está en el PATH del servidor. Escribe su **ruta completa** (en Windows, búscala con `where`).

---

### 5.3 Biblioteca de prompts y plantillas

Un **prompt guardado** es una instrucción que usas a menudo («revisa este cambio buscando problemas de seguridad», «resume lo hecho hoy en un párrafo»). En vez de volver a escribirla, la guardas una vez y la adjuntas al chat con un toque.

#### Crear y usar prompts

**En la web:** pulsa el botón **+** del compositor (adjuntar) y elige **Prompts guardados**.
**En Android:** escribe `/` en el compositor y elige **Prompts guardados**.

La lista muestra tus prompts. Para cada uno puedes:

- **Adjuntar:** pone el texto en el chat, listo para enviar. Si el prompt tiene variables, te las pide antes (ver «Plantillas»).
- **Editar:** cambia el título, el texto o el proyecto.
- **Eliminar prompt:** lo borra. Pide confirmación.

Para crear uno, pulsa **Nuevo prompt** y rellena:

- **Título** (opcional). Si lo dejas vacío, Loro usa la primera línea del texto.
- **Texto del prompt**: la instrucción completa, de hasta 20 000 caracteres.
- **Solo para este proyecto**: si lo marcas, el prompt solo aparece en ese proyecto. Si no, aparece en todos.

Los prompts de este proyecto aparecen primero en la lista. Si el texto está vacío, Loro te pide que lo escribas antes de guardar: «Escribe el contenido del prompt antes de guardarlo».

#### Plantillas: prompts con variables

Un prompt puede tener huecos entre dobles llaves, por ejemplo `Revisa los cambios de {{rama}} del proyecto {{proyecto}}`. Cuando lo usas, Loro rellena los huecos así:

- **Automáticos.** Loro sabe por sí mismo qué poner en estos:
  - `{{proyecto}}` (o `{{project}}`): el nombre de la carpeta del proyecto.
  - `{{rama}}` (o `{{branch}}`): la rama de Git en la que estás.
  - `{{portapapeles}}` (o `{{clipboard}}`): lo que tengas copiado en el portapapeles.
- **Preguntados.** Cualquier otro nombre (por ejemplo `{{modulo}}`) se pregunta en el diálogo **Rellena la plantilla**. Pulsa **Usar** para insertar el texto ya completo.

Si pulsas **Cancelar** en ese diálogo, no se inserta nada.

#### Relación con otras pantallas

- Las **tareas programadas** y los **puestos** de **Autómatas** (sección 4.10) son otra cosa: encargos que corren por su cuenta a una hora o cuando pasa algo. Se gestionan aparte.
- Los **comandos de barra** (`/estado`, `/tests`, `/lint`, `/diffs`, `/prompts`, `/ayuda`) son atajos del chat. `/prompts` abre esta misma biblioteca.

---

### 5.4 Ajustes

**Ajustes** es donde configuras Loro: cómo se conecta el móvil, qué motores están disponibles, cómo se ve la aplicación, cómo hablas con ella y qué hace el servidor en el ordenador.

#### Dónde están

**En la web:** pulsa el icono de **Ajustes** (engranaje) de la barra. Se abre una página con un menú de secciones a la izquierda (en pantallas pequeñas, arriba). Las secciones son: **Resumen**, **Conexión**, **Seguridad**, **Motores**, **Proyectos y trabajo**, **Chat**, **Voz**, **Apariencia**, **Límites de uso**, **MCP** y **Mantenimiento**.

**En Android:** abre el menú y pulsa **Ajustes**. Arriba hay un resumen en tarjetas de dos columnas (Actualizaciones, Herramientas MCP, Espacio y diagnóstico, entre otras) que lleva a cada página.

Las secciones de Android son: **Resumen**, **Conexión** («Nodos y conexión»), **Seguridad**, **Motores** («Motores y modelos»), **Proyectos y trabajo**, **Chat** («Chat y actividad»), **Voz** («Voz y Live»), **Apariencia**, **Notificaciones**, **Límites de uso**, **Diagnóstico**, **Actualizaciones**, **Herramientas MCP** y **Espacio y diagnóstico**.

Ambas tienen un buscador («Buscar en los ajustes»): escribe una palabra y verás solo las opciones que coinciden, en cualquier sección.

<img src="screenshots/guia/ajustes.png" width="260" alt="Ajustes en Android, en tarjetas">

#### Dónde se guarda cada cosa

Es importante saber qué ajustes son de **este dispositivo** y cuáles son del **servidor**:

- **Del servidor (el ordenador):** conexión, seguridad, motores, proyectos, copias de seguridad y registros. Afectan a todos tus dispositivos. Se guardan en la carpeta de datos de Loro en el ordenador.
- **Del dispositivo:** apariencia, chat, voz y avisos. Se guardan **en este navegador** (en la web) o **en este móvil** (en Android). Por eso, la app Android tiene sus propios ajustes de apariencia y voz, separados de los de la web.

En la web, el texto de cada sección lo indica: por ejemplo, «Estas preferencias se guardan en este navegador».

Para volver a los valores de fábrica de un grupo, hay botones de restablecer: **Restablecer apariencia**, **Restablecer ajustes del chat** y **Restablecer voz y dictado** (Android), y **Restaurar los de fábrica** en los atajos de teclado (web).

---

#### 5.4.1 Resumen

El **Resumen** es lo primero que ves. Te dice cómo está tu servidor ahora mismo y qué te falta por configurar.

**En la web** muestra, entre otras cosas:

- **Motores:** si hay alguno listo. Si no, aparece «Ningún motor listo». Mientras se comprueban, «Comprobando motores…».
- **Accesibilidad:** «Accesible desde el móvil» o «Solo accesible desde este ordenador». Si estás en la segunda situación, el aviso dice «Cámbialo en Conexión para usar la app».
- **Terminal remota:** «Terminal remota activada» o «desactivada» (ver Seguridad).
- **Cuotas:** cuánto te queda en cada motor («Consultando límites…»).
- **Proyectos** y el estado de la conexión.

**En Android** es un resumen de tarjetas: el estado de Loro de un vistazo, con una tarjeta por página de ajustes.

---

#### 5.4.2 Conexión

Aquí decides desde dónde puedes usar Loro.

**En la web**, la sección **Conexión** tiene estos bloques:

**¿Quién puede conectarse?**
- **Solo este ordenador.** Nadie más puede conectarse. Sirve para probar, pero el móvil no funcionará.
- **Este ordenador y mis dispositivos.** El móvil y otros ordenadores de tu red (o de Tailscale) pueden conectarse con la clave de acceso.

**Puerto.** Es el «número de puerta» por el que entra la app. Por defecto es el 8765. Cámbialo solo si otro programa ya lo usa.

**Usarlo fuera de casa.** Para conectarte desde la calle necesitas un «puente» seguro hasta el ordenador. Hay dos opciones:
- **Tailscale** (recomendada): instálalo en el ordenador y en el móvil con la misma cuenta. Es gratis, no abre puertos y funciona en minutos. Después escribe en el campo el nombre que te da Tailscale (por ejemplo, `mi-mac.tailnet.ts.net`).
- **Cloudflare Tunnel o dominio propio:** te da una dirección web pública (por ejemplo `https://loro.tudominio.com`). Requiere más pasos, pero funciona desde cualquier dispositivo sin instalar nada.

**Dirección para el código QR (opcional).** Si lo dejas vacío, el QR lleva la dirección de tu Wi-Fi. Si quieres que el móvil funcione también fuera de casa, pon aquí la dirección de Tailscale o de tu dominio.

**Aviso fuera de la app (opcional).** Cuando un agente necesite tu decisión o termine con un error, Loro envía un aviso corto a esa dirección, sin el contenido de la conversación. Por ejemplo, un tema de ntfy.sh (como `https://ntfy.sh/mi-tema`). Si lo dejas vacío, no se envía nada.

**Cifrado (HTTPS).** Cifra la comunicación para que nadie de tu red pueda leerla. Tiene tres opciones:
- **Sin cifrado propio.** Lo normal en casa, o si usas Tailscale o Cloudflare, que ya cifran la conexión.
- **Cifrado automático.** Loro crea su propio certificado. La app Android lo acepta al escanear el QR. En el navegador verás un aviso la primera vez; puedes evitarlo instalando el certificado.
- **Mi propio certificado.** Si ya tienes un certificado para tu dominio (por ejemplo, de Let's Encrypt), indica el archivo del certificado (`.crt` o `.pem`) y la clave privada (`.key` o `.pem`).

**Detrás de un proxy o un túnel.** Actívalo si llegas a Loro a través de un proxy o un túnel que corre en este mismo ordenador. Si no lo activas, las conexiones que llegan por ese camino parecen venir del propio ordenador y se saltan las comprobaciones de clave. Con el ajuste, el panel de Ajustes y las acciones de dueño piden la clave de acceso.

**Mantener este ordenador despierto.** Evita que el ordenador se suspenda por inactividad mientras Loro está abierto, para que puedas llegar a él desde el móvil a cualquier hora. Las pantallas sí pueden apagarse: lo que sigue en marcha es el sistema, con la red y el disco. Está apagado por defecto. Funciona en macOS, Windows y Linux (en Linux hace falta `systemd-inhibit`; si no está, el ajuste aparece desactivado y lo explica). Cerrar la tapa del portátil o elegir «Suspender» a mano sí lo suspende, y un portátil gasta más batería. En Android está en **Ajustes › Nodos y conexión**, y se cambia sin tocar el ordenador.

Al pulsar **Guardar conexión**, el servidor **se reinicia**. La página se recarga sola. Ten en cuenta que las tareas en marcha se cortan.

**En Android**, la conexión se gestiona en **Nodos y conexión**. Cada servidor al que te conectas es un **nodo** (en la app aparecen en la lista «Nodos», y su nombre en algunos textos es «estancia»). Desde ahí puedes:

<img src="screenshots/guia/nodos.png" width="260" alt="Nodos y conexión en Android">

- **Escanear QR** de `/setup` para configurar la conexión y el token de un servidor sin escribir nada.
- **Añadir**, **Editar** o **Eliminar** una estancia. Si quitas un servidor, Loro pregunta antes: «¿Eliminar servidor?».
- Cambiar entre servidores locales y remotos con el selector.
- Activar **Exigir HTTPS** (o «Bloquear conexiones HTTP sin cifrar»). Con HTTP, la app solo acepta la red local o una VPN activa; fuera de ellas exige `https://`.
- Ver o copiar el **token API Bearer** (botón «Ver token»).
- Comprobar la conexión con **Comprobar conexión**.

Si la huella del certificado de un servidor cambia, la app te avisa: «La huella del certificado es distinta de la guardada» Sucede si se ha renovado o rehecho el certificado del ordenador, pero también si alguien se hace pasar por él. Acepta solo si acabas de generar tú ese código QR.

---

#### 5.4.3 Seguridad

La sección **Seguridad** controla quién puede entrar a Loro y qué puede hacer. Lee también el resumen de seguridad al final de este capítulo.

**Permisos de Loro (solo web, en Mac).** Muestra si Loro tiene los permisos del sistema que necesita. Cada uno dice «Allowed» o «Permission missing» (en la web: «Permitido» o «Falta permiso»):
- **Acceso total al disco:** para leer y escribir en tus carpetas de proyectos. Botón **Abrir ajustes de disco**.
- **Red local:** para que el móvil encuentre el Mac en tu Wi-Fi. Botón **Abrir ajustes de red**.

Si cambias un permiso en los ajustes del Mac, pulsa **Comprobar de nuevo**.

**Clave de acceso.** Es la contraseña que usan la app y la web para entrar. No viaja dentro del código QR (este lleva un código de emparejamiento de un solo uso), así que el emparejamiento no te obliga a copiarla.
- **Mostrar u ocultar** la clave con el ojo.
- **Copiar**.
- **Generar una nueva.** Antes pregunta «¿Generar una clave nueva?» y avisa de que los dispositivos emparejados tienen que volver a escanear el QR. Puedes marcar **Expulsar también a los móviles y ordenadores emparejados** para cerrar también sus conexiones abiertas.

Genera una nueva si crees que alguien ha visto tu clave.

**Dispositivos emparejados.** Lista cada teléfono u ordenador que se ha conectado. Cada uno tiene su propio token, que puedes revocar sin afectar a los demás. Los botones son:
- **Nuevo código (2 min):** crea un código QR para emparejar un dispositivo con **acceso completo**. Caduca a los 2 minutos.
- **Solo lectura:** crea un código QR para un dispositivo que solo puede mirar (ver «Niveles de acceso», más abajo).
- **Cerrar sesiones:** cierra todas las sesiones de la web en todos los navegadores. Pregunta antes.
- **Código con Tailscale:** genera el código usando la dirección de Tailscale del ordenador.
- **Usar un certificado de Let's Encrypt:** cambia al certificado de Tailscale. Los móviles emparejados dejarán de conectar hasta que vuelvas a escanear el QR; el cambio se aplica al reiniciar el servidor.

Para revocar un dispositivo, pulsa **Revocar** y confirma «¿Revocar este dispositivo?». Pierde el acceso al momento y sus programaciones se desactivan.

Cuando emparejas un dispositivo nuevo, Loro te muestra un aviso de **dispositivo nuevo** con **Es mío** y **Revocar**, hasta que decidas. Así detectas a tiempo un emparejamiento que no hiciste tú.

**Terminal remota.** Permite abrir una consola de este ordenador desde la app y la web. Está **apagada** por defecto. Al activarla, Loro pregunta: «¿Activar la terminal remota?» y avisa: «Desde la app y la web se podrán ejecutar comandos en este ordenador. Asegúrate de no compartir tu clave de acceso». Tenerla encendida es útil, pero quien tenga tu clave podría ejecutar cualquier comando.

**Secretos por proyecto.** Guarda pares de **nombre** y **valor** (por ejemplo, `API_KEY`) que el agente recibe como variables de entorno cuando trabaja en ese proyecto. Así no hace falta escribirlos en el chat. Ten en cuenta que:
- El agente puede leerlos y usarlos. Guarda solo lo que necesite.
- Loro oculta su valor en lo que muestra, pero no siempre si el agente lo transforma o lo parte en trozos.
- Se guardan en un archivo `project_secrets.json` de tu usuario, sin cifrar.

**Registro de seguridad.** Muestra los accesos recientes, los intentos fallidos, los emparejamientos y los cambios sensibles. Pide tu clave de acceso para verlo («Entra con tu clave para ver el registro»). Las alertas también llegan a tu aviso fuera de la app, si lo configuraste.

**Rutas sensibles en una respuesta.** Es un aviso que aparece en el registro cuando una respuesta del agente menciona rutas sensibles. Es una pista, no una barrera: sirve para detectar instrucciones escondidas en archivos o páginas web.

**Límites del sistema (macOS y Linux).** El propio sistema operativo **encierra a los motores**: un motor encerrado solo escribe en la carpeta de su turno (o en su copia), no lee tus claves, las sesiones de otros motores ni los datos de Loro, y no puede cambiar sus propios ajustes ni los hooks o la configuración de Git. En macOS usa el encierro del sistema; en Linux, bubblewrap; en Windows aún no está disponible.
- **A quién se encierra:** **Solo a los puestos de Autómatas**, **En todos los turnos** o **A nadie**.
- **Limitar la red** (apagado de serie, solo macOS): un motor encerrado solo llega a los servicios de su fabricante y a los **Sitios que permites**; las direcciones del propio ordenador siguen abiertas. No llega a GitHub: un motor encerrado no puede publicar. En macOS los puestos de Autómatas pasan siempre por este filtro, aunque esté apagado: así Loro se asegura de que no publican. En Linux y Windows no hay filtro: Loro les cierra el push de Git, pero un agente podría saltárselo. La excepción es un puesto al que le das **Red libre** en su formulario: ese no pasa por el filtro (salvo que «Limitar la red» esté encendido para todos), así que escribe en «De qué se encarga» lo que no puede hacer, por ejemplo «No publiques nada». En **Bloqueados hace poco** ves cada sitio rechazado, cuántas veces y quién lo pidió (el nombre del puesto o el motor); suelen ser avisos de uso de los motores, que no hacen falta para trabajar.
- Después de que un turno lea una página web o una herramienta de otro, el Git de Loro y las órdenes del proyecto te piden permiso antes (sección 2.16).

**En Android**, la sección Seguridad tiene dos interruptores:
- **Modo seguro:** el agente pregunta antes de editar archivos y de ejecutar comandos, y las herramientas de Loro preguntan antes de publicar. Al desactivarlo, Loro avisa: «Modo seguro desactivado».
- **Pedir huella en acciones delicadas:** pide tu huella antes de permitir al agente algo sensible, como usar el modo automático, la terminal o `git push`.

Android también avisa de que la clave de acceso, los dispositivos emparejados y la terminal remota **se gestionan en el ordenador**: «Loro > Ajustes > Seguridad».

##### Niveles de acceso

Cada dispositivo tiene un nivel de acceso. Ten en cuenta que quien tiene **acceso completo** puede pedir a un agente que lea, cambie, borre o ejecute cosas con tus permisos de usuario. Trata la clave y los dispositivos emparejados como el acceso a tu propio ordenador.

- **Dueño** (la clave de acceso o la web abierta desde el icono de Loro): puede hacerlo todo, incluido emparejar, revocar, cambiar ajustes, ver el registro de seguridad y gestionar secretos.
- **Dispositivo con acceso completo** (emparejado por QR): puede conversar con los agentes y usar los proyectos. No cambia ajustes y no empareja a otros dispositivos. La terminal remota sigue apagada salvo que la actives.
- **Dispositivo de solo lectura:** puede mirar, pero no ejecutar ni cambiar nada.

El detalle completo está en el resumen de seguridad (al final de este capítulo).

---

#### 5.4.4 Motores

Un **motor** es el agente de inteligencia artificial que trabaja en tu ordenador: Claude Code, Codex, Antigravity u OpenCode, y los de «Más motores (ACP)». Puedes tener varios instalados y cambiar entre ellos desde el chat. Cada uno se configura por separado.

**En la web**, la sección **Motores** tiene:

- **Motores visibles.** Elige qué motores aparecen en el selector del chat. Se aplica a este navegador. Debes dejar visible al menos uno disponible («Deja visible al menos un motor disponible»).
- **Una tarjeta por motor**, con su estado:
  - **Instalado** o **No instalado**.
  - **Sesión iniciada** o **Falta iniciar sesión**.
  - Botón **Detectar**: busca el programa en las rutas habituales. Si no lo encuentra, dice «No lo he encontrado en las rutas habituales. ¿Está instalado?».
  - Botón **Probar** (con el icono de play): envía un mensaje de prueba al motor. Puede tardar unos segundos.
  - Si falta iniciar sesión, la tarjeta te muestra cómo hacerlo: **Copiar** el comando, **Ver instrucciones oficiales** y, cuando termines, **Comprobar de nuevo**.

Los motores se instalan y se inician sesión **en el ordenador**, con sus propias herramientas oficiales. Los motores de reserva (en el orden que los marques) se configuran en el orquestador, no aquí.

**Ajustes de cada motor:**
- **Programa.** Déjalo vacío: Loro lo busca solo. Solo hace falta si lo instalaste en un lugar poco habitual.
- **Modelo por defecto** y **Razonamiento por defecto** (cuánto esfuerza el modelo). Cada conversación puede cambiarlos.
- **¿Cuánta libertad le das al agente?** Depende del motor. Claude Code: Edit files, Automatic o No restrictions. Codex: Edit the project, Read only o Full access. OpenCode: Automatic o Read only. Antigravity: Automatic o Always ask. Los modos Auto, Accept Edits y Plan son del chat, no de este ajuste.
- **Espera máxima sin actividad.** Una tarea puede durar lo que necesite. Solo se detiene si el agente no escribe nada durante ese tiempo.

Si quitas las restricciones de un motor, Loro te pide confirmación: «¿Seguro que quieres quitar las restricciones?».

**Más motores (ACP).** Además de los cuatro de siempre, Loro trabaja con los agentes que hablan **ACP** (Agent Client Protocol), sin un adaptador propio para cada uno: Gemini CLI, Qwen Code, GitHub Copilot CLI, Kiro, goose, Cursor, Cline, Kilo, Auggie, Mistral Vibe, Devin, Qoder y Kimi. **Loro no los instala:** instala el que quieras siguiendo su página y añádelo aquí. Te pregunta antes de cualquier cosa sensible, pero Loro solo decide sobre lo que el agente le pide, y nunca ejecuta órdenes que el agente le mande.

**Modelos locales con OpenCode.** Si tienes Ollama, LM Studio o llama.cpp, sus modelos aparecen en OpenCode con la insignia **Local** y no cuentan cuota.

**Al actualizar un motor**, su fila muestra el progreso y el resultado.

**En Android**, la sección **Motores y modelos** te deja:
- Elegir el **motor del servidor**. Los motores aparecen una vez conectado el servidor. Si uno aparece como «Sin configurar en el servidor», instálalo en el ordenador: abre Loro → Ajustes → Motores.
- Marcar **favoritos** en el selector de modelos.
- Cambiar el **orden en el menú**.

El último modelo y el último modo que usaste se recuperan al volver a cambiar de motor desde este móvil.

---

#### 5.4.5 Proyectos y trabajo

Aquí indicas dónde guardas tu código y cómo deben trabajar los agentes sobre él.

**Carpetas de proyectos.** Son las carpetas donde guardas tu código. Cada **subcarpeta** aparece como un proyecto. Por ejemplo, si pones `~/Projects`, cada carpeta dentro de `Projects` será un proyecto. Pulsa **Añadir** para incluir otra carpeta y **Guardar proyectos**.

**Carpeta inicial.** Es donde empieza a trabajar el agente si no eliges ningún proyecto.

**Sandbox transaccional por turno.** Si lo activas, cada turno normal del agente trabaja sobre una **copia temporal de Git**. Antes de que los cambios lleguen a tu carpeta real, revisas el diff y decides si los aplicas o los descartas. Es la forma más segura de dejar que un agente edite. Cuando está activado, la pantalla lo confirma con «Sandbox por turno activado».

**Cambios hechos en copias.** Una conversación trabaja en una copia cuando su proyecto está ocupado (otro agente está escribiendo en él) o cuando el sandbox está activado. Eliges cómo llegan esos cambios a tu proyecto:
- **Los apruebo en Loro:** los revisas y los aplicas desde Loro.
- **Dejarlos en una rama de Git:** quedan en una rama para revisarlos y fusionarlos con Git.

**Archivos que se guardan como artefactos.** Los archivos nuevos que crea un turno de los tipos que marques van a la **galería de artefactos** del proyecto. Puedes elegir: Markdown (`.md`), páginas web (`.html`), texto plano (`.txt`), tablas (`.csv`), datos (`.json`), dibujos (`.svg`) y PDF (`.pdf`).

**Compartir la carpeta del proyecto.** Varias conversaciones de ese proyecto trabajan a la vez en su carpeta, en lugar de que cada una nueva tenga una copia. Pueden pisarse y sus cambios pueden mezclarse.

En Android, esta sección se llama **Proyectos y trabajo** y tiene como subtítulo «Copias, ramas y uso compartido de las carpetas». Incluye el mismo interruptor de sandbox, con el texto «Ejecuta turnos normales en copia Git temporal para revisar antes de aplicar».

---

#### 5.4.6 Chat

Estos ajustes cambian cómo se ve el chat y cómo se comporta.

**En la web**, la sección **Chat** agrupa:

- **Pasos del agente:** cuánto detalle ves mientras trabaja. **Compactar** (lo mínimo), **Normal** o **Desplegados** (todos los pasos y su salida).
- **Mostrar contador de tokens:** muestra cuánto consume cada respuesta.
- **Mostrar cuota en el selector:** enseña cuánto te queda del motor en el selector.
- **Revisar imágenes antes de adjuntarlas con +:** te deja ver las imágenes antes de enviarlas.
- **Avisar para compactar las conversaciones largas:** te sugiere resumir una conversación cuando se alarga y cada turno cuesta más.
- **Estadísticas se abre con:** 7, 30 o 90 días, el periodo que se muestra al abrir las estadísticas (ver 5.5).
- **La cola empieza plegada:** los mensajes en espera se pliegan. Solo ves cuántos hay hasta que los abres.
- **Mostrar el contador de «Actividad».**
- **Avisos de escritorio cuando algo termina:** y **Mostrar el principio de la respuesta en el aviso**.
- **Idioma de los agentes:** **Español**, **English** o **Según el navegador**. Cambia en qué idioma responden los agentes. Según la propia pantalla, la web y esta página están traducidas; otras pantallas pueden seguir en español.
- **Atajos de teclado:** puedes cambiar los atajos. Usa Alt, o Ctrl o Cmd, con una tecla. Esc cancela y Retroceso borra. Si eliges una combinación que ya usa otra acción, Loro te avisa («ya lo usa…»). **Restaurar los de fábrica** devuelve los originales.

**En Android**, la sección **Chat y actividad** tiene:

- **Cuando Loro se abre:** **Último chat**, **Conversaciones** o **Chat nuevo**.
- **Pasos del agente:** **Compactar**, **Normal** o **Desplegados**.
- **Herramientas en la barra** (acceso a Archivos, Diffs y Terminal desde la barra) y **Lectura en la barra** (botón de lectura automática).
- **Contador de tokens:** muestra el consumo debajo de cada respuesta.
- **Preguntar antes de interrumpir un turno largo:** «Enviar ya» pregunta antes si el turno lleva más de 2 minutos trabajando.
- **Difuminado del chat en los bordes.**
- **La cola empieza plegada.**
- **Cuota en la píldora del modelo:** el borde de la píldora muestra el porcentaje restante más bajo.
- **Copia sin conexión de las últimas conversaciones:** guarda las últimas 20 en el móvil, cifradas, para abrirlas al instante y leerlas sin el Mac. **Borrar copia local** la elimina.
- **Avisos para compactar la conversación.**
- **Revisar las imágenes antes de adjuntarlas.**
- **Tiempo bajo cada mensaje:** la hora y cuánto tiempo trabajó.
- **Recargar el orquestador al volver tras:** nunca, 10 s, 30 s o 1 min.
- **Restablecer ajustes del chat.**

---

#### 5.4.7 Voz

La voz tiene dos partes: cómo **te escucha** Loro (dictado) y cómo **te habla** (lectura de las respuestas). También tiene el modo **Live**, para conversar sin tocar la pantalla. Los ajustes de voz de la web se guardan en este navegador; la app Android tiene los suyos.

**En la web**, la sección **Voz** tiene:

**Cómo te escucho (dictado).** Lo que convierte tu voz en texto:
- **En el Mac con Whisper:** el texto aparece uno o dos segundos después de que termines de hablar. Es mucho más preciso con nombres, palabras técnicas y acentos. Se ejecuta en tu Mac y el audio no sale de tu red.
- **El navegador:** el texto aparece mientras hablas. Es menos preciso y, en Chrome, el audio pasa por el servicio de Google.
- **Pausa antes de cortar el micrófono:** cuánto debe callarte para dar la frase por terminada. La pantalla muestra 4 segundos como valor inicial. Si te corta mientras piensas, súbela.

**Espera antes de enviar en Live:** el tiempo para cancelar o corregir lo que se ha entendido antes de enviarlo. Opciones: **Sin espera**, **1 s**, **2 s** o **3 s**.

**Cómo te hablo.** Quién lee las respuestas en voz alta:
- **El Mac, sin internet (natural):** natural y privada, se ejecuta en tu Mac. Tarda un poco más en empezar a hablar. Las voces en español tienen acento latinoamericano.
- **Microsoft, por internet (la más natural):** la voz más natural, pero el texto de las respuestas se envía a Microsoft para leerlo. Al activarla, Loro pregunta: «¿Activar las voces en la nube?».
- **Velocidad** de lectura.
- **Leer las respuestas en voz alta:** cada respuesta se lee al terminar.
- **Qué se lee en voz alta:** **Todo**, **El resultado** (la respuesta final) o **Solo avisos** (errores, permisos, preguntas y cambios por aprobar).

**Modo Live.** Hablar con Loro sin tocar la pantalla.
- **Interrumpir hablando en Live:** tu voz puede cortar la lectura. Úsalo solo con **auriculares**: con altavoces, Loro se oiría a sí mismo y se callaría.

**Voz local (modelos descargados).** Algunas voces funcionan sin internet porque se descargan en el ordenador:
- **Dictado con Whisper.**
- **Voz natural sin internet (Kokoro).** La descarga incluye también la voz española **DaveFX** (unos 21 MB más), muy rápida; es la que se usa por defecto en español cuando está descargada.

Cada una tiene **Descargar**, o **Quitar** si ya la tienes. Durante la descarga verás «Descargando…», y al terminar «Descargado». Si falla, «La descarga ha fallado». Si esta instalación no puede usar modelos de voz, aparece «Esta instalación no puede usar modelos de voz».

**En Android**, la sección **Voz y Live** (subtítulo «Dictado, lectura y manos libres») tiene:

- **Cómo te escucho:** **Móvil (Google)**, inmediata y en el propio dispositivo (menos precisa; usa el servicio de Google), o **Mac (Whisper)**, algo más lenta pero mucho más precisa.
- **Enviar al terminar de dictar:** envía el texto en cuanto terminas de dictar.
- **Pausa antes de cortar el micrófono** y **Espera antes de enviar en Live**, como en la web.
- **Cómo te hablo:** **Móvil**, **Mac, sin internet** o **Microsoft, internet**. Puedes probar la voz con **Probar voz**.
- **Velocidad TTS** y **Tono de voz**.
- **Auto-respuesta por voz:** habla al usar el micrófono. **Lectura automática (TTS)** y **Leer también al escribir por teclado**.
- **Qué se lee en voz alta:** Todo, El resultado o Solo avisos.
- **Modo Live manos libres:** **Reactivar micrófono al terminar de hablar** y **Pantalla encendida en Live**. Si la pantalla se bloquea, Android puede cortar el micrófono y Live dejaría de escucharte.
- **Interrumpir hablando** (igual que en la web, con auriculares).
- **Órdenes por voz y palabras:**
  - Órdenes que puedes decir: «abre la terminal», «muestra los cambios», «abre los archivos», «cambia al proyecto X» o «qué me espera».
  - **Palabras que el micrófono confunde:** una lista de lo que dices → cómo debe escribirse. Por ejemplo, «box node» → «Loro». Vale para todos los proyectos.
- **Restablecer voz y dictado.**

---

#### 5.4.8 Apariencia

Cambia cómo se ve Loro. Todo lo que eliges aquí es solo visual y se guarda en el dispositivo.

**Tema.** **Oscuro**, **Claro** o **Sistema** (sigue el modo del dispositivo).

**Estilos predefinidos (6).** Un estilo combina una paleta, una tipografía y un tema en una sola elección:

- **Loro:** el original, en oscuro.
- **Terminal 1984:** fósforo verde de pantalla de terminal antigua.
- **Tokyo IDE:** neón con JetBrains Mono.
- **Drácula Dev:** morado con Fira Code.
- **Gruvbox Lab:** ámbar con IBM Plex.
- **Paper Docs:** claro con Literata.

**Paleta de colores.** Los colores de la interfaz. Hay **11 paletas** en la web y **10 en Android**. Las paletas son:

- Loro
- Dracula
- One Dark
- Nord
- Tokyo Night
- Catppuccin
- Gruvbox
- Solarized
- Rosé Pine (solo en la web)
- Monokai Pro
- Terminal Retro

Cada paleta tiene versión oscura y clara. La versión de Android no incluye Rosé Pine.

**Tipografía.** La letra de la interfaz. Hay **10 tipografías**: **Loro** (Alata e Instrument), **Inter**, **JetBrains Mono**, **Fira Code**, **IBM Plex**, **Space Grotesk**, **Retro CRT** (terminal de 1984), **Ubuntu**, **Plus Jakarta** y **Literata**.

**Icono del asistente.** El dibujo que representa al asistente en el chat: **Loro**, **Terminal**, **Code**, **Braces**, **Neon**, **Moon**, **Arctic**, **Coffee**, **Fire** y **Sun**. En Android, la opción **Según el tema de color** hace que el icono siga a la paleta elegida.

**Tamaño del chat.** **Pequeño**, **Normal** o **Grande**.

**Ancho del chat (tableta y escritorio).** **Estrecho**, **Medio** o **Ancho**.

**Chat compacto** (Android): reduce el espacio entre mensajes.

**Idioma** (en Apariencia en Android, y en la pestaña Chat de los Ajustes de la web). Elige **Español** o **English**. La web guarda el idioma de la interfaz en el navegador y lo recuerda en el servidor.

**Permitir rotación** (Android). Si la desactivas, la pantalla se bloquea en vertical.

**Restablecer apariencia** vuelve a los valores de fábrica.

![La misma pantalla en tres temas](screenshots/10-themes.png)

##### El loro de marca y sus estados

El loro es el dibujo de Loro. Aparece como avatar del asistente en el chat y cambia de postura según lo que esté haciendo el agente. Estas son sus posturas (los nombres son los del manual):

- **Inactivo:** sin trabajo en curso.
- **Pensando:** el agente está pensando (con puntos).
- **Trabajando:** el agente está ejecutando algo (con un engranaje).
- **Esperando:** el agente espera tu respuesta o un permiso.
- **Dudando:** el agente tiene una duda (con un signo de interrogación).
- **Escuchando:** Live o el dictado te escuchan (con ondas de sonido).
- **Hablando:** el agente está respondiendo.
- **Terminado:** la última respuesta acabó bien (con destellos).
- **Sin cuota:** el motor se quedó sin cuota (con una «z»).
- **Error:** algo salió mal (con un signo de admiración).

Los estados se animan mientras el mensaje está en curso; los mensajes antiguos mantienen la postura con la que terminaron. El detalle de los dibujos puede variar un poco entre la web y Android.

---

#### 5.4.9 Automatización

Lo que Loro hace por su cuenta. Cada interruptor se puede apagar, y cada ajuste tiene su explicación en pantalla. Está en la web y en Android.

- **Guardar un registro de las tareas terminadas:** Loro recuerda qué se pidió, cómo estaba el proyecto antes y después y qué hiciste con el resultado, para medir después qué funciona. Se queda en este ordenador y no usa IA. **Borrarlas** las elimina.
- **Avisar de las memorias que pueden estar desfasadas:** cuando cambian los archivos de los que habla una memoria, Loro deja de enviarla entera y te pide que la revises.
- **Vigilar los bucles:** el detective de bucles (sección 2.16).
- **Guardar en qué punto están las tareas largas:** los agentes apuntan su avance para que una tarea siga tras un corte de cuota, un reinicio o un cambio de modelo.
- **Motor auxiliar:** quién escribe los textos pequeños de Loro (mensajes de commit, resúmenes y nombres de conversaciones, y las reglas a partir de tus correcciones). Con **Ninguno**, cada uno usa el motor de la conversación. Nunca revisa trabajo.
- **Revisar después los cambios grandes** (apagado de serie): tras un cambio grande, un agente más barato lo lee en una copia y solo te avisa si encuentra algo. Gasta cuota. **Cambio grande: archivos** y **Cambio grande: líneas** dicen qué cuenta como grande (de serie, 5 archivos o 150 líneas; basta una de las dos). Súbelos para que revise menos y gaste menos.
- **Revisión cruzada adversarial** (apagada de serie): en el orquestador, otro motor intenta romper cada cambio antes de que lo veas, y el autor arregla lo que se demuestre. Necesita «Revisión final» encendida en el perfil del orquestador.
- **Proponer reglas a partir de mis correcciones:** cuando rechazas cambios parecidos varias veces, Loro te propone una regla corta para que la apruebes. Tus notas se quedan en este ordenador; solo se envía una petición corta al motor que elijas para redactarla.
- **Comprobar cada noche que Loro entiende a los motores** (apagado de serie): el **canario de compatibilidad**. Cada motor instalado responde dos peticiones cortas fijas en una carpeta vacía. Si Loro deja de entender a uno, o su salida cambia tras una actualización, te llega un aviso en «Te esperan»; su botón **Abrir** te trae aquí. **Comprobar ahora** lo lanza en el momento, y **Fallos antes de avisarte** evita avisos por un fallo suelto. Gasta un poco de cuota cada día.
- **Cuota que se guarda para ti:** el porcentaje de la cuota de cada motor que los trabajos automáticos (revisiones, el canario, las comparaciones de modelos, el motor auxiliar y las reglas) nunca tocan. De serie 20 %, de 0 a 50; 0 quiere decir que pueden gastarla toda.
- **Horas de la noche:** cuándo hace Loro su trabajo tranquilo. El canario empieza a la primera hora y los modelos nuevos se comparan dentro de la ventana. De serie de 2 a 6; puede cruzar la medianoche (por ejemplo, de 23 a 5).

Las alertas de cuota baja que despiertan a los puestos usan un 20 % fijo.

---

#### 5.4.10 Límites de uso

Cada motor tiene límites: una cantidad de uso dentro de un periodo. Esta sección te dice cuánto te queda y cuándo se reinicia.

**En la web**, **Límites de uso** muestra las **Cuotas** de cada motor. Pulsa **Actualizar** para consultarlas de nuevo. Una cuota puede ser semanal («Semanal») u otra, según el motor.

**En Android**, **Límites de uso** tiene el subtítulo «Cuotas y reinicios por motor».

Las cuotas también aparecen en otros sitios:
- En el **selector de modelos** del chat, si activaste **Mostrar cuota en el selector**.
- En la **píldora del modelo** de Android, con el borde que marca el porcentaje más bajo.
- En el **resumen** de Ajustes.

Si un motor se queda sin cuota en mitad de una tarea, el agente se detiene, el loro adopta su postura de «Sin cuota» y Loro puede ofrecerte pasar la tarea a otro motor con un relevo (**Continuar con otro agente**). El aviso de cuota también llega como aviso de Android si lo tienes activado (ver Notificaciones).

El orquestador tiene sus propias cuotas, que se muestran como **Cuotas del orquestador**.

![Límites de uso de los motores](screenshots/07-usage.png)

---

#### 5.4.11 Notificaciones (Android)

Solo en Android. Controla los avisos que llegan cuando la app está en segundo plano.

- **Tarea terminada:** avisa cuando la tarea acaba.
- **Aprobación pendiente:** avisa cuando el agente espera una decisión tuya.
- **Error de ejecución:** avisa cuando una tarea falla.
- **Out of quota** (Sin cuota): avisa cuando un motor se queda sin cuota.
- **Avisos privados:** oculta los detalles de la conversación en el aviso.
- **Contador de «Te esperan»:** muestra en el botón de opciones cuántas cosas esperan tu respuesta.
- **Tarea en curso en la pantalla de bloqueo:** muestra «Trabajando» y el reloj. Apagado, no aparece hasta que desbloqueas.
- **Píldora mientras trabaja:** qué mostrar en la barra de estado mientras trabaja una tarea: **Último paso**, **Proyecto** o **Nada**.

Si Android tiene desactivadas las notificaciones de Loro, verás el aviso **«Android ha desactivado las notificaciones de Loro»** con el botón **Abrir notificaciones de Android**. Antes de pedir el permiso, Loro te muestra un ejemplo: «Avisos de Loro. Loro te avisa cuando un agente termina, necesita tu aprobación o te pregunta algo». Puedes elegir **Permitir avisos** o **Ahora no**.

En la web, los avisos de escritorio dependen del navegador y se activan en Chat. Si están bloqueados, aparece «Las notificaciones están bloqueadas en los ajustes del navegador».

---

#### 5.4.12 MCP

Esta sección se explica en el apartado 5.2: herramientas de Loro, servidores externos y acciones del proyecto.

---

#### 5.4.13 Mantenimiento (web) y Diagnóstico, Actualizaciones y Espacio (Android)

Aquí están las tareas de cuidado del servidor: versiones, espacio, copias de seguridad, registros y reinicio. La web lo agrupa en **Mantenimiento**; la app, en **Diagnóstico**, **Actualizaciones** y **Espacio y diagnóstico**.

##### Actualizaciones

Muestra las versiones de Loro, de los agentes instalados en el servidor y de los modelos de voz.

- **Loro (servidor):** instalada, con el botón **Actualizar ahora** y la casilla de actualización automática cuando la instalación puede actualizarse sola (ver 9.1), y si hay una versión nueva, el aviso **«Hay una versión nueva: actualiza para tenerla»**. Si la hay pero no está lista, dice «Hay una versión más nueva publicada», que llegará en una actualización de Loro.
- **Agentes** (Claude Code, Codex, Antigravity, OpenCode): cada uno muestra **Instalado** o **No instalado**. Cuando hay una versión nueva aparece el botón **Actualizar**.
- **Modelos de voz y dictado.**
- **App de Android:** su versión.
- **Repositorio del proyecto:** de dónde se leen las versiones. Para saber si hay versiones nuevas, el servidor consulta las etiquetas del repositorio git del proyecto.

Al actualizar aparece **Actualizando** y después **Actualización terminada.** o **La actualización falló.** Si no se puede comprobar, verás «No se pudo comprobar:» seguido del motivo.

En Android, si la versión del agente no está probada por Loro, aparece «bloqueada: Loro aún no ha probado esa versión mayor». En la misma pantalla hay **Cómo instalarlo** y **Cómo solucionarlo**, con los pasos.

**Novedades** muestra las notas de la versión instalada, para saber qué ha cambiado: en Android está en Mantenimiento, y en la web, en la paleta de comandos.

##### Espacio y copias de seguridad

**Memoria en uso** y **Procesador** (en Android, RAM y carga de CPU) muestran la salud del ordenador. **Contenedores Docker** aparece si usas Docker.

**Espacio.** Muestra cuánto ocupan:
- **Archivos adjuntos.**
- **Registros del servidor.**
- **Cambios de copias eliminadas** (lo que quedaba sin aplicar en una copia de trabajo cuando Loro la borró, guardado como parche).
- **Versiones anteriores de skills.**

Puedes **Vaciar** cada uno. Pide confirmación y avisa: «No se puede deshacer». Aquí nunca se borran conversaciones, proyectos ni conocimiento.

**Copias de seguridad cifradas.** Puedes programar copias automáticas: **No hacer copias**, **Cada día** o **Cada semana**. Se guardan en la carpeta de datos de Loro, en `db_backups/programadas`.

Ten en cuenta:
- Las copias van cifradas. Para abrirlas hace falta el archivo **`backup.key`**, que está en la carpeta de datos.
- **Guarda `backup.key` aparte**, por ejemplo en un gestor de contraseñas. Si la pierdes, no podrás abrir las copias. Si alguien la tiene, puede abrirlas: protege la copia donde la guardes.
- Para restaurar una copia se usa la línea de comandos del servidor (`loro --restore-backup ARCHIVO.enc`): deja junto al archivo la base descifrada, acabada en `.sqlite3`. Con Loro cerrado, ponla en la carpeta de datos con su nombre original.
- **Las copias cifradas solo llevan las bases de datos** (`*.sqlite3`: memorias, actividad, colas). Los ajustes, los puestos de Autómatas, los contratos y sus historiales son archivos `.json` de la carpeta de datos: para guardarlos, copia esa carpeta entera.

##### Arrancar al iniciar sesión

**Arrancar al encender el ordenador:** Loro se abre solo al iniciar sesión, para que el móvil siempre pueda conectarse.

##### Registros

**Configuración y registro de logs.** Los registros son el diario técnico del servidor. Para que sean útiles y no ocupen de más:

- **Nivel mínimo:** **DEBUG**, **INFO**, **WARNING** o **ERROR**. Con DEBUG se guarda todo; con ERROR, solo los fallos.
- **Tamaño por archivo:** 1, 2, 5 o 10 MB.
- **Copias rotadas:** cuántos archivos antiguos se guardan: 3, 5 o 10.
- **Retención:** cuántos días se guardan: 3, 14 o **Sin límite**.
- **Categorías:** **Peticiones HTTP**, **Agentes**, **Orquestador** y **Errores web/app**. Apagar una categoría quita su ruido; los avisos y errores del servidor se guardan siempre.
- **Ocultar tokens y prompts:** oculta los tokens y el texto de tus instrucciones en los registros.

Puedes **Actualizar** el visor, **Descargar** los registros y **Vaciar** (borra el archivo activo y las copias rotadas; pide confirmación). El visor tiene un filtro («Filtrar líneas por texto o nivel…»).

En Android puedes ver y descargar los registros desde el móvil. Cambiarlos o vaciarlos se hace en el ordenador (**Ajustes → Mantenimiento**).

##### Diagnóstico y reinicio

- **Guardar informe de diagnóstico:** crea un informe con el estado del servidor para pedir ayuda. En Android, **Copiar diagnóstico** copia el del móvil (los datos de la app y sus últimos sucesos, no los del servidor).
- **Reiniciar servidor:** reinicia Loro. Pide confirmación: «¿Reiniciar el servidor? Se cortará cualquier tarea en curso». Después la página se recarga sola.

---

### 5.5 Estadísticas

Las estadísticas muestran el uso de Loro: tokens consumidos, turnos y relevos, por motor, modelo y ejecutor.

**En la web**, están en la pestaña **Uso** del panel de herramientas, y se abren con el periodo que elijas en Chat (7, 30 o 90 días).

**En Android**, la página se llama **Estadísticas**.

Muestra:
- **Tokens consumidos** y **Tokens nuevos** (los que no venían de la caché).
- **Turnos** y **Con caché**.
- **Tokens por día** (un gráfico).
- **Por motor**, **Por modelo** y **Por ejecutor** (rankings).
- **Detalle.**

Además cuenta **relevos**, **rechazos por cuota**, **encargos** del orquestador y **propuestas** de memoria o skill. Solo se guardan **recuentos**: nunca el contenido de tus conversaciones ni de tus memorias.

Si todavía no hay datos, aparece «Aún no hay datos en este periodo. Se irán llenando al usar relevos, memoria y el orquestador».

---
### 5.6 Ayuda

Este apartado es para cuando algo no funciona o cuando quieres entender un término. Está ordenado en cuatro partes: preguntas frecuentes, solución de problemas por síntoma, glosario y resumen de seguridad.

#### 5.6.1 Preguntas frecuentes

**¿Qué necesito para empezar?**
Un ordenador (en la práctica, un Mac) con Loro abierto y al menos un motor instalado y con la sesión iniciada. Después puedes usarlo desde el navegador de otro dispositivo o desde la app Android, emparejándolo con el código QR.

**¿Loro envía mi código a una nube propia?**
No. Loro corre en tu ordenador y no tiene servidores propios. Cada motor sigue hablando con su proveedor, igual que cuando lo usas desde la terminal.

**¿Puedo usar Loro desde fuera de casa?**
Sí. Configura **Usarlo fuera de casa** en Ajustes → Conexión, con Tailscale (recomendado) o con un dominio propio. En Android, indica la dirección de Tailscale o de tu dominio en el campo de la dirección del QR.

**¿Si pierdo la conexión con el móvil, se para el agente?**
No. El agente sigue trabajando en el ordenador. Cuando vuelvas a conectar, Loro se reengancha a la tarea en curso y muestra lo que hizo mientras no estabas.

**¿Cómo emparejo un móvil nuevo?**
En Ajustes → Seguridad, pulsa **Nuevo código (2 min)** (acceso completo) o **Solo lectura**, y escanea el QR con la app. El código caduca a los 2 minutos.

**¿Cómo quito un móvil o un ordenador que ya no uso?**
En Ajustes → Seguridad → Dispositivos emparejados, pulsa **Revocar** y confirma. Pierde el acceso en el momento.

**¿Y si creo que alguien ha visto mi clave de acceso?**
Pulsa **Generar una nueva** en Seguridad. Los dispositivos emparejados tendrán que volver a escanear el QR. Si además quieres cortar sus conexiones abiertas, marca la casilla de expulsar a los emparejados. Revisa también el registro de seguridad.

**¿Un agente puede cambiar mis ajustes o emparejar otros dispositivos?**
No. Solo el dueño (la clave de acceso o la web abierta desde el icono de Loro) puede cambiar ajustes, emparejar o revocar. Un dispositivo con acceso completo tampoco puede hacerlo.

**¿Por qué el agente me pide confirmación para algunas cosas?**
Depende del modo de trabajo y de los ajustes. En modo **Plan** el agente solo lee y propone. Con el **Modo seguro** de Android, Loro pide confirmación antes de acciones sensibles. Publicar (`push`, desplegar) con las herramientas de Loro solo se puede en turnos con permiso total y sin modo seguro; en los demás, Loro te pregunta antes.

**¿Qué diferencia hay entre memoria y skill?**
Una memoria es una nota de una o dos frases que el agente recibe al empezar. Una skill es un procedimiento largo que el agente solo lee cuando lo necesita. Ver 5.1.

**¿Los agentes guardan memorias por su cuenta?**
No. Solo proponen. Nada entra en la memoria hasta que lo apruebas en Propuestas.

**¿La voz funciona sin internet?**
Sí, con las voces locales: el **dictado con Whisper** y la **voz natural sin internet (Kokoro)**, que descargas una vez. La voz **de Microsoft** necesita internet y envía el texto de las respuestas fuera de tu equipo.

**¿Mis conversaciones se guardan en el móvil?**
En Android se guarda una copia cifrada de las últimas 20 conversaciones, para abrirlas al instante, con las tarjetas de los archivos enviados, el libro de pruebas y el contrato. Los archivos en sí siguen en el ordenador: para descargarlos hace falta conexión. Puedes borrarla desde **Borrar copia local**. Las conversaciones completas siguen en el ordenador.

**¿Dónde están mis datos en el ordenador?**
En la carpeta de datos de Loro. En macOS es `~/Library/Application Support/Loro`. Ahí están, entre otras cosas, la base de conocimiento, los prompts, las copias de seguridad y la clave de las copias (`backup.key`).

**¿Hago copias de seguridad?**
Puedes programarlas en Mantenimiento: **Cada día** o **Cada semana**. Son cifradas. Guarda aparte el archivo `backup.key`, sin el que no podrás abrirlas.

**¿Cómo reporto un fallo de seguridad?**
No lo publiques en abierto. Escribe en privado al mantenedor del repositorio, indicando la versión de Loro y cómo reproducirlo (ver `SECURITY.md`).

---

#### 5.6.2 Solución de problemas por síntoma

Busca lo que ves y prueba los pasos en orden. Si ninguno funciona, pulsa **Guardar informe de diagnóstico** (en Mantenimiento) y envíalo a quien te ayude.

**El móvil no conecta con Loro.**
1. Comprueba que el ordenador está encendido y despierto, y que Loro aparece en la barra de menús.
2. El móvil y el ordenador deben estar en la misma red Wi-Fi, o tener **Tailscale** activo en los dos.
3. La dirección de la app debe ser la que muestra Loro. En Android, pulsa **Comprobar conexión** en Nodos y conexión (la app también ofrece «¿No conecta?» con estos tres pasos).
4. Si cambiaste la clave de acceso o el certificado, el móvil necesita volver a emparejarse: escanea el QR nuevo desde Ajustes → Seguridad.
5. Si el puerto está ocupado por otro programa, cámbialo en Ajustes → Conexión.

**Fuera de casa no conecta, pero en casa sí.**
Falta la dirección exterior. Configura Tailscale o tu dominio en Ajustes → Conexión, y pon esa dirección en **Dirección para el código QR**. Luego empareja de nuevo.

**Aviso de certificado en el navegador.**
Es normal la primera vez con el certificado automático. Puedes instalar el certificado en el navegador, o usar Tailscale o Cloudflare, que ya cifran la conexión.

**Android dice «HTTP solo se admite en tu red local o con una VPN activa».**
Estás usando una dirección `http://` desde fuera de tu red. Usa la dirección `https://` o conecta la VPN.

**«La huella del certificado es distinta de la guardada».**
El certificado del servidor ha cambiado. Puede ser una actualización o un cambio no esperado. Si no lo esperabas, revisa el registro de seguridad y el servidor antes de confiar en él.

**La web dice «Ningún motor listo» o no encuentra un motor.**
1. Ve a Ajustes → Motores y pulsa **Detectar** en el motor.
2. Si dice «No lo he encontrado en las rutas habituales», instálalo, o escribe su ruta en **Programa**.
3. Si dice «Falta iniciar sesión», pulsa **Copiar** el comando, ejecútalo en el ordenador, termina el inicio de sesión y pulsa **Comprobar de nuevo**.

**Un motor aparece como «Sin configurar en el servidor» en Android.**
Configúralo en el ordenador (Ajustes → Motores). La app no puede instalarlo por ti.

**«Sin cuota» o el agente se detiene porque no le queda uso.**
Mira los límites en Ajustes → Límites de uso. Espera al reinicio de la cuota o pasa la tarea a otro motor con un relevo (**Continuar con otro agente**).

**«command not found» al ejecutar una acción del proyecto.**
El programa no está en el PATH del servidor. Escribe su ruta completa en la acción (en Windows, búscala con `where`).

**El agente no ve un servidor MCP que instalé.**
Revisa, en este orden: que el servidor esté encendido para este proyecto; que tenga todas sus claves guardadas (si falta una, «Faltan claves, así que no se da a ningún turno»); que el turno no sea de solo lectura; y que el motor no sea Antigravity, que no admite servidores externos.

**Mi memoria no llega al agente.**
Puede que el texto sea de otro proyecto (las de proyecto solo llegan a su proyecto); que la memoria esté como propuesta pendiente (hay que aprobarla); que el panel diga «Las memorias pasan del límite» y la memoria quede fuera; o que la skill esté desactivada.

**Un proyecto no aparece en la lista.**
Su carpeta debe estar dentro de una **carpeta de proyectos** (Ajustes → Proyectos y trabajo). Cada subcarpeta de esa carpeta aparece como proyecto.

**El micrófono me corta las frases mientras pienso.**
Sube **Pausa antes de cortar el micrófono** (Ajustes → Voz).

**Live no me escucha cuando bloqueo la pantalla.**
Activa **Pantalla encendida en Live** en Android. Si la pantalla se bloquea, Android puede cortar el micrófono.

**Loro se calla cuando hablo por el altavoz.**
Es normal con **Interrumpir hablando en Live** activado por el altavoz: Loro se oye a sí mismo. Usa auriculares, o desactiva esa opción.

**El dictado se equivoca con nombres o palabras técnicas.**
Usa **Mac (Whisper)** en Android o **En el Mac con Whisper** en la web. En Android, añade la palabra en **Palabras que el micrófono confunde** (por ejemplo, «box node» → «Loro»).

**La voz de Microsoft no suena o no se lee.**
Necesita internet y que **Voces en la nube** esté activado. En la web se activa con la confirmación «¿Activar las voces en la nube?».

**La descarga de una voz falla.**
Pulsa de nuevo **Descargar**. Si aparece «Esta instalación no puede usar modelos de voz», esta instalación de Loro no puede ejecutar voces locales; usa otra voz. Pasa, por ejemplo, con Python 3.15 o en un sistema para el que no hay paquete de voz.

**No me llegan avisos en el móvil.**
Si ves «Android ha desactivado las notificaciones de Loro», pulsa **Abrir notificaciones de Android** y permítelas. En Ajustes → Notificaciones revisa cada tipo de aviso. En la web, revisa que el navegador permita las notificaciones de escritorio.

**No se puede abrir la terminal remota.**
Está apagada por defecto. Actívala en Ajustes → Seguridad (pide confirmación). Un dispositivo de solo lectura nunca puede usarla.

**Un dispositivo queda bloqueado tras varios intentos.**
Loro limita los intentos fallidos por dirección y en total. Tras 20 fallos en un minuto desde una dirección, espera un minuto; una clave correcta entra aunque otros fallen. Mira en el registro de seguridad qué pasó.

**Me he quedado sin espacio en el ordenador.**
Ajustes → Mantenimiento → Espacio: puedes vaciar los registros del servidor y los adjuntos. Nunca se borran conversaciones, proyectos ni conocimiento desde esa pantalla.

**No consigo abrir una copia de seguridad.**
Las copias van cifradas y necesitan el archivo `backup.key` de la misma instalación. Sin él no se puede abrir. Si lo tienes, la restauración se hace con la línea de comandos del servidor (`--restore-backup`).

**Actualicé y un agente aparece como «bloqueada: Loro aún no ha probado esa versión mayor».**
Esa versión del agente no está validada con esta versión de Loro. Revisa la pantalla de Actualizaciones en Android, en «Cómo solucionarlo».

**Cuando pulso reiniciar, se cortan las tareas.**
Es lo esperado: **Reiniciar servidor** avisa de que se cortará cualquier tarea en curso. Hazlo cuando no haya trabajo importante. Si el móvil no vuelve a conectar, comprueba los pasos de «El móvil no conecta».

---

#### 5.6.3 Glosario

**Acciones del proyecto.** Comandos de revisar código, probar, compilar y desplegar que el agente puede ejecutar en un proyecto. Se guardan en `.loro.json`.

**Agente.** Programa de inteligencia artificial que lee tu código, lo cambia y ejecuta comandos. En Loro, cada agente es un motor.

**Artefacto.** Archivo que un turno crea (un documento, una página o una tabla) y que se guarda en la galería del proyecto.

**Carpeta de datos.** Carpeta donde Loro guarda sus archivos en tu ordenador (en macOS, `~/Library/Application Support/Loro`).

**Clave de acceso.** La contraseña del dueño. La app y la web la usan para entrar. El código QR no la contiene: lleva un código de emparejamiento de un solo uso.

**Código QR.** Código que escaneas con la app para emparejarla con el servidor, sin escribir nada.

**Compactar.** Resumir una conversación larga para que cada turno cueste menos. Aparece en la barra y en los avisos.

**Contexto.** Lo que el agente tiene a la vista al responder: el mensaje, el historial y las memorias. Tiene un límite; cuando se llena, conviene compactar o empezar otra conversación.

**Cuota.** Cantidad de uso que te permite un motor en un periodo. Al agotarse, el motor no responde hasta el reinicio.

**Dispositivo emparejado.** Un teléfono u ordenador que tiene su propio token para conectarse. Se puede revocar sin afectar a los demás.

**Diff.** Vista de los cambios de un archivo, línea a línea, para revisarlos antes de aceptarlos.

**Ejecutor.** Agente al que el orquestador encarga una tarea concreta. Trabaja en su propia copia del proyecto y entrega un informe.

**Estancia.** Nombre que la app Android da a cada servidor al que te conectas (la sección se titula «Nodos y conexión»).

**Estados del loro.** Las posturas del loro en el chat: Pensando, Trabajando, Esperando, Terminado, Sin cuota, Error, entre otras (ver 5.4.8).

**Encargo.** Tarea que el agente principal delega en un ejecutor del orquestador.

**Herramientas `loro_*`.** Las 25 herramientas que Loro da a los agentes, con las que pueden leer memoria, delegar, consultar cuotas o proponer cambios.

**HTTPS.** Conexión cifrada. Impide que alguien de tu red lea lo que envías. Se activa en Ajustes → Conexión.

**Live.** Modo de conversación manos libres: hablas y Loro responde en voz alta, sin tocar la pantalla.

**Memoria.** Nota breve que los agentes reciben al empezar una conversación (1500 caracteres en total por proyecto).

**Modo Auto, Accept Edits y Plan.** Formas de trabajo del agente: **Auto** deja que el agente apruebe solo las acciones seguras, **Accept Edits** acepta cambios de archivos y **Plan** solo lee y propone.

**Modo seguro.** Ajuste con el que el agente te pide permiso antes de cada acción sensible, en la web y en Android (sección 4.13).

**Motor.** Agente de inteligencia artificial instalado en tu ordenador: Claude Code, Codex, Antigravity, OpenCode o uno de los de «Más motores (ACP)».

**MCP.** Forma estándar de dar herramientas extra a un agente. Loro usa sus propias herramientas (`loro_*`) y permite instalar servidores externos.

**Orquestador.** Modo del chat en el que un agente principal reparte el trabajo entre varios ejecutores y revisa sus informes.

**Principal.** El agente que coordina el trabajo en el orquestador.

**Propuesta.** Memoria o skill que un agente sugiere y que tú apruebas o descartas.

**Proyecto.** Carpeta de código que Loro tiene abierta. Normalmente es un repositorio de Git.

**Rama.** Línea de trabajo separada dentro de Git. Un turno en sandbox puede dejar sus cambios en una rama para revisarlos.

**Relevo.** Pasar una conversación a otro motor, con su contexto, por ejemplo cuando el primero se queda sin cuota.

**Registro (logs).** Diario técnico del servidor, útil para diagnosticar fallos.

**Sandbox.** Copia temporal de Git donde el agente trabaja antes de que sus cambios lleguen a tu proyecto.

**Servidor externo.** Herramienta MCP de terceros que instalas desde Descubrir.

**Skill.** Guía o procedimiento largo que el agente lee cuando lo necesita. Vive en una carpeta con un archivo `SKILL.md`.

**Tailscale.** Servicio que crea una red privada entre tus dispositivos, para conectar desde fuera de casa sin abrir puertos.

**Terminal remota.** Consola del ordenador a la que puedes acceder desde la app o la web. Apagada por defecto.

**Token.** Clave que identifica a un dispositivo al conectarse. Cada dispositivo emparejado tiene la suya.

**Turno.** Cada vez que envías un mensaje y el agente trabaja y responde.

**TTS.** Lectura en voz alta de las respuestas.

**Whisper.** Modelo de dictado que corre en tu Mac. Es más preciso que el del navegador o el del móvil.

**Kokoro.** Modelo de voz natural que corre en tu Mac sin internet.

---

#### 5.6.4 Resumen de seguridad en lenguaje llano

Loro deja controlar desde el móvil o el navegador a agentes que ejecutan cosas en tu ordenador. Esta es la regla que importa: **quien tenga acceso completo puede pedir a un agente que lea, cambie, borre o ejecute cosas con tus permisos de usuario. Trata la clave y los dispositivos emparejados como el acceso a tu propio ordenador.**

Cada dispositivo tiene un nivel de acceso:

- **El dueño** (la clave de acceso, o la web abierta desde el icono de Loro) puede hacerlo todo: emparejar, revocar, cambiar ajustes, ver el registro de seguridad y gestionar secretos.
- **Un dispositivo con acceso completo** (emparejado por QR) puede conversar con los agentes y usar los proyectos. No puede cambiar ajustes ni emparejar a otros. La terminal remota sigue apagada salvo que la actives.
- **Un dispositivo de solo lectura** puede mirar, pero no ejecutar ni cambiar nada, ni abrir la terminal.
- **Otro programa de tu ordenador** puede leer parte de la configuración, pero no puede cambiarla sin la clave. Un programa que corra con tu mismo usuario y lea tus archivos puede llegar a la clave: Loro no protege frente a eso.
- **Un agente** corre con tu usuario. Los permisos de cada motor y los límites del orquestador limitan lo que hace, pero no son un aislamiento del sistema.
- **La red local y internet** necesitan la clave o el token de su dispositivo. Los intentos fallidos se limitan por dirección y en total.

Algunas cosas que conviene saber:

- **La conexión es directa.** No hay servidores intermedios de Loro. Con certificado propio, la app fija su huella y rechaza otro certificado o uno caducado.
- **HTTP sin cifrar** solo tiene sentido en este ordenador, en la red local o con Tailscale. La app lo limita a esos casos.
- **Con un proxy o un túnel delante**, activa «Detrás de un proxy o un túnel». Sin ese ajuste, las conexiones que llegan por el proxy parecen venir de este ordenador y se saltan las comprobaciones de clave.
- **Los secretos por proyecto** (variables que recibe el agente) son visibles para el agente, que puede usarlos o enviarlos. Guarda solo lo que necesite.
- **Las copias de seguridad** van cifradas, pero la clave (`backup.key`) está en la carpeta de datos. Guárdala aparte.
- **Los conectores propios** (archivos de la carpeta `connectors` de los datos) se ejecutan dentro del servidor con tus permisos. Copia solo código que entiendas.

Qué hacer si algo va mal:

1. **Revoca el dispositivo** en Ajustes → Seguridad, o genera una **clave nueva**.
2. **Revisa el registro de seguridad**: accesos, intentos fallidos, emparejamientos y cambios sensibles.
3. **Cambia los secretos** que el agente pudiera haber leído.
4. Si descubres un fallo de seguridad, **no lo publiques**: escribe en privado al mantenedor.

| Dispositivo | Puede ver | Puede hacer | No puede |
|---|---|---|---|
| Dueño (clave o web del icono de Loro) | Todo, incluido el registro y los secretos | Todo: ajustes, emparejar, revocar, terminal, secretos | — |
| Acceso completo (QR) | Conversaciones y proyectos | Conversar con los agentes y usar los proyectos | Cambiar ajustes, emparejar o revocar a otros; usar la terminal si no la activaste |
| Solo lectura (QR) | Lo que el dueño permite ver | Mirar | Ejecutar, cambiar o usar la terminal |

---

