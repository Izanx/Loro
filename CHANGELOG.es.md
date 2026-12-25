# Registro de cambios

Cambios importantes de Loro. El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y el proyecto está en
pre-lanzamiento (0.x): los detalles pueden cambiar entre versiones. [English version](CHANGELOG.md).

## [Sin publicar]

### Corregido
- Rechazar varios cambios casi a la vez ya no propone dos veces la misma regla.

## [0.9.0] - 2026-12-25

Se salta de la 0.8.5 a la 0.9.0: reúne las versiones 0.8.6 a 0.8.9 y las dos revisiones previas.

**Si vienes de la 0.8.5 o anterior, cierra Loro y copia antes su carpeta de datos** (`~/Library/Application Support/Loro` en macOS, `~/.config/loro` en Linux, `%APPDATA%\Loro` en Windows): la actualización la hace el actualizador de la versión antigua, que no copia las bases de datos ni vuelve atrás solo si algo falla.

### Añadido
- **Autómatas, un equipo de bots:** cada puesto es un robot de la familia de Loro (doce caras dibujadas para Loro, cada una con algo de su oficio, para elegir, o una sacada de su nombre) en un avatar redondo cuyo anillo, punto y etiqueta dicen cómo está: desactivado, en espera con la cuenta atrás, trabajando, necesitándote o tras un fallo. Su tarjeta enseña de qué se encarga, el principio de su último parte, sus diez últimas actuaciones como puntos de colores, lo que gastó hoy y sus actuaciones frente al tope diario; encima, cuatro cifras del equipo, y las plantillas se ofrecen con su cara. Al tocar un bot se abre su ficha: el último parte entero, su consumo (última actuación, hoy, actuaciones frente a su tope, tokens de los últimos 7 días), su historial como línea de tiempo y su contrato, sin abrir la conversación. Cada actuación guarda ahora sus tokens. Web y Android.
- **La pestaña del navegador dice cómo va la conversación:** el título empieza por Trabajando, Te necesita, Terminado, Error o Sin cuota, y el icono del loro lleva un punto de color. Los finales solo se muestran si el turno acaba mientras miras otra pestaña, y se quitan al volver.

**Autómatas**
- **Autómatas.** Las tareas programadas pasan a una sección nueva, en la web y en Android. Además de las tareas de siempre, puedes crear **puestos**: nombre, de qué se encargan, qué pueden hacer (solo leer o cambiar archivos en su copia), topes de actuaciones por hora y por día, de minutos y de archivos, y si te avisan en el móvil o leen su parte en voz alta. Nacen en solo lectura.
- **Los puestos cumplen su mandato.** Loro lo impone, no se lo pide al modelo: un puesto solo trabaja en una copia, las herramientas de Loro no hacen push por él, descarta sus cambios si solo puede leer o si cambia más de lo permitido, y se detiene al llegar a su tope.
- **Parte diario.** El secretario es un puesto de solo lectura que cada mañana cuenta qué te espera, qué hicieron los otros puestos y qué cuotas se acaban. Si no hay novedades, lo escribe Loro sin gastar cuota.
- **Qué despierta a un puesto.** Además de su hora: el principio de tu día, un commit nuevo o un cambio de rama, una comprobación que falla, el disco casi lleno o menos del 20 % de cuota.
- **Plantillas de puesto.** Secretario, Guardián de calidad, Traducciones, Seguridad y Publicación.
- **Autonomía a mano y tres historiales.** Puedes dejar que un puesto aplique sus cambios solo en ciertas carpetas, solo si el turno terminó bien y el libro de pruebas no tiene nada sin probar.
- **Auditor de otro fabricante.** Quien revisa un cambio se elige por el fabricante del modelo, no por el motor. Un puesto puede encender el auditor: un motor de otro fabricante intenta romper los cambios en solo lectura antes de que te lleguen, y el puesto solo aplica por su cuenta tras una auditoría limpia.
- **Comparar modelos con tus encargos.** Loro repite algunos de tus encargos recientes con dos modelos, cada uno en una copia del proyecto anterior al encargo, y pasa las comprobaciones del proyecto. Con «Probar de noche los modelos nuevos» (apagado de serie) compara cada modelo nuevo que traiga un motor.

**Seguridad y confianza en el trabajo del agente**
- **Límites del sistema.** Ajustes → Seguridad → «Límites del sistema»: el propio sistema operativo encierra a los motores. Un motor encerrado solo escribe en la carpeta de su turno y no lee tus claves ni los datos de Loro. «Limitar la red» (apagado de serie) deja pasar solo a su fabricante y a lo que permitas. En macOS usa el encierro del sistema; en Linux, bubblewrap; en Windows aún no está disponible.
- **Contenido de fuera.** Cuando un turno lee una web o una herramienta MCP ajena, el Git de Loro que escribe y los comandos del proyecto piden permiso antes, también en «auto».
- **Libro de pruebas.** Cuando una respuesta dice «las pruebas pasan» o «compila», una tarjeta muestra la orden del mismo turno que lo prueba, o por qué no se puede fiar.
- **Contrato de tarea.** En el menú «+», «Con contrato» convierte lo que escribes en criterios de aceptación, cada uno con una orden que debe terminar bien. Los editas y apruebas antes de empezar.
- **Detective de bucles.** Si el agente repite la misma orden y falla de la misma forma, Loro te avisa y tú decides: seguir, darle otra pista o parar.
- **Aviso de proxy sin declarar** junto al ajuste «Detrás de un proxy o un túnel».

**Motores**
- **Más motores (ACP).** Ajustes → Motores → «Más motores»: Gemini CLI, Qwen Code, GitHub Copilot CLI, Kiro, goose, Cursor, Cline, Kilo, Auggie, Mistral Vibe, Devin, Qoder y Kimi. Loro no los instala ni ejecuta órdenes que le manden.
- **Modelos locales vía OpenCode** (Ollama, LM Studio, llama.cpp), con la insignia «Local» y sin contar cuota.
- **Motor auxiliar.** Elige quién escribe los textos pequeños (commit, resumen y nombre de una conversación).
- **Canario de compatibilidad.** Cada noche, desde la primera hora de las «Horas de la noche» (las 02:00 de serie), cada motor responde dos peticiones fijas para comprobar que Loro lo sigue entendiendo (apagado de serie).
- **Cortes de seguridad dichos con claridad.** Cuando el fabricante del motor corta una respuesta con sus controles de seguridad (una negativa de Claude, un «posible riesgo de ciberseguridad» de Codex), el turno termina diciéndolo, y que no es un fallo de Loro, en vez de parecer terminado o enseñar solo el texto del fabricante.

**Memoria y seguimiento**
- **Estado de la tarea.** En una tarea larga el agente apunta dónde está con `loro_save_state`, y si el turno se corta, el siguiente retoma desde ahí.
- **Memorias.** Categoría «descartado» (lo que falló y por qué) y memorias que avisan «puede estar desfasada» cuando cambian los archivos que nombran.
- **Reglas a partir de tus correcciones** y **banco de casos**, ambos locales.
- **Revisión después de los cambios grandes** y **revisión cruzada adversarial** (apagadas de serie porque gastan cuota).

**Web y Android**
- Notificación de tarea en curso con proyecto, paso, modelo y cuota, y los botones «Abrir» y «Detener».
- Aviso «Copia aparte» en una conversación que trabaja en una copia.
- Un turno que ya contestó y solo espera órdenes en segundo plano lo dice («Esperando órdenes en segundo plano…») con un botón «Detener las órdenes»; Detener pregunta antes de terminarlas, y un mensaje en cola dice que espera a que acaben.
- Android: bienvenida en el primer arranque sin servidor vinculado.
- Al actualizar un motor, su fila muestra el progreso y el resultado.
- **Más ajustes a tu medida**, en Automatización (web y Android), cada uno con su explicación: qué cuenta como «cambio grande» para la revisión posterior (archivos y líneas, de serie 5 y 150), la cuota que los trabajos automáticos guardan para ti (de serie 20 %; 0 a 50) y las «Horas de la noche» (de serie de 2 a 6; pueden cruzar la medianoche).
- **Android** ya tiene lo que solo estaba en la web: los tipos de archivo que van a la galería de artefactos, la frecuencia de las copias de seguridad cifradas y «Actualizar sola cuando el servidor esté libre».
- **Red libre para un puesto:** un interruptor en el formulario del puesto (web y Android) hace que sus turnos no pasen por el filtro de red; Loro avisa de que ya no puede impedir que publique y sugiere escribir el límite en sus instrucciones («No publiques nada»), y al motor se le pide que las cumpla. Sigue encerrado en su carpeta y el sello de Git contra el push se mantiene. Apagado de serie.

### Cambiado
- **Los modelos se llaman como los llama su motor** (web y Android): Claude Code muestra sus modelos y versiones reales («Opus 5.6», «Sonnet 5.5»…) en lugar de «Opus (último)», y se guarda el modelo exacto, así que una actualización no lo cambia por debajo. Los predeterminados de Claude, Codex y OpenCode dicen qué modelo son. OpenCode muestra nombres en vez de identificadores, también en la versión 2. Los agentes ACP ofrecen sus modelos y se puede elegir uno. Tarjetas, historiales, orquestador y avisos usan el mismo nombre.
- **Límites del sistema dice quién pidió cada sitio bloqueado:** «Bloqueados hace poco» muestra el puesto (o el motor) que lo pidió, y la sección explica que en macOS los puestos de Autómatas pasan por el filtro de red aunque «Limitar la red» esté apagado, salvo los que tengan red libre (web y Android).
- **Secciones del panel en una línea:** en Autómatas (Puestos, Tareas programadas y Comparar modelos), el título queda a la izquierda y su botón a la derecha, con la explicación debajo; todos los botones de acción llevan icono, y las explicaciones ya no van en tarjeta como los datos, sino como texto con una raya de color a la izquierda, en toda la interfaz: panel de herramientas, Opciones y diálogos (web y Android).
- **Subagentes de Antigravity y Codex como los de Claude.** Cada uno es una sola tarjeta de principio a fin, con sus pasos y su informe o el motivo del fallo.
- **Windows: consola de verdad.** La pestaña Terminal abre PowerShell (el 7 si está instalado) con pestañas, Ctrl+C, colores y tamaño ajustable.
- **Windows: inicio automático sin parpadeo.** Arranca `Loro.exe` con `conhost.exe --headless`.
- **Claude Code 2.1.352.** El turno vuelve a decir que espera a sus subagentes.
- **Comprobadas** las versiones de Claude Code `2.1.352`, Codex CLI `0.180.0`, OpenCode `v2.6.6` y Antigravity `1.6.4`. Codex 0.180 cuenta algunas de sus herramientas como un paso nuevo, `tool_call`: Loro lo enseña, y no repite un comando que ya muestra; una tarea MCP larga enseña ahora cómo va en su paso, en directo.
- Los textos que estaban fijos en español en la web se traducen.
- Un equipo recién encendido ya no espera diez minutos para leer la cuota.
- Las rutas largas de Windows en «Archivos modificados» muestran nombre y carpeta.
- Se quitan los botones de sugerencias bajo la última respuesta («Ejecuta las pruebas», «Revisa estos cambios…», «Resúmelo en tres líneas») y su ajuste, en la web y en Android.
- **Parar un puesto que trabaja** (web y Android): su ficha tiene **Detener**, y al desactivarlo o borrarlo se para también lo que estaba haciendo. Una actuación que paras tú sale como «Detenido», no como un fallo.
- **El Guardián de calidad pasa solo las pruebas de los archivos que cambian**, no la suite completa. Vale para los puestos nuevos; en uno ya creado se cambia en **Ver y editar**.

### Seguridad
- Un motor retenido tampoco puede cambiar la carpeta `.git` entera por otra con sus propios hooks, ni los ajustes de Git de otras copias de trabajo o submódulos del proyecto.
- Un puesto no puede hacer push ni desplegar con las herramientas de Loro. En macOS pasa además por el filtro de red, salvo que le des red libre; en Linux y Windows no hay filtro, y la pantalla lo dice.
- Un motor retenido no puede cambiar los hooks ni la configuración de Git, mover o borrar su carpeta de ajustes, ni arrancar aplicaciones en macOS.
- Git a través de Loro ignora filtros por `include`, remotos `ext::` y programas propios de subida o recepción.
- Cada turno lee solo el permiso de sus propias herramientas.
- El auditor toma el objetivo y la respuesta como datos, no como instrucciones.
- El contrato aprobado solo vale para su proyecto y su chat, y aprobarlo desde un dispositivo exige la terminal remota.
- Las órdenes de un contrato se ejecutan dentro de los límites del motor cuando lo retienen; `curl.exe` (PowerShell) cuenta como leer de fuera y una carpeta con nombre de programa de descarga (`ls src/http`) ya no; un motor retenido no llega a `storage.googleapis.com`; el modelo y la variante de OpenCode no pueden leerse como opciones.
- Un archivo de contratos o del día después ilegible se aparta como `.unreadable` en vez de sobrescribirse.
- Limitación conocida: «Limitar la red» deja `localhost` abierto al motor (OpenCode lo necesita). Queda para después.
- Un motor retenido no puede cambiar los programas ni los plugins que tu próximo turno ejecutaría sin límites (versiones de Claude Code, `~/.bun`, plugins y órdenes de OpenCode, Codex y Antigravity), ni mover carpetas enteras para leer una clave escondida, ni usar Docker o tmux para salir de sus límites con la red limitada.
- «Limitar la red» ya no deja pasar todo `googleapis.com`: solo los nombres exactos que usan los motores, ninguno de los que guardan archivos. `www.googleapis.com`, que Antigravity necesita para comprobar la cuenta, solo admite envíos muy pequeños.
- Se esconden también los inicios de sesión de Antigravity y de los agentes ACP.
- Dar red libre a un puesto queda en el registro de seguridad. La carpeta de datos de Loro solo la lee tu usuario.
- Una clave correcta ya no se rechaza porque otro equipo de la misma red falle muchas veces.
- El Git de Loro ignora también `gpg.ssh.defaultKeyCommand` de un repositorio.

### Corregido
- **Al reabrir la app, los archivos enviados y las tarjetas siguen en su sitio.** La copia de la conversación que guarda el móvil reducía los archivos a su nombre y perdía el libro de pruebas y el contrato hasta que llegaba el historial. Ahora los guarda, el historial se descarga una sola vez aunque la conexión vaya y venga, y viaja comprimido (en una conversación larga, menos de un tercio).
- **Tu trabajo a medias en Git se respeta:** si tienes un merge, rebase, cherry-pick o revert sin terminar, Loro ya no toca la rama al acabar un encargo; deja un parche guardado y lo dice.
- **Una copia de trabajo nunca se borra sin guardar lo que tiene:** un subproyecto creado con `git init` llega al proyecto como archivos normales, y si Git no puede leer la copia se conserva entera y Loro dice dónde.
- **Desinstalar con `--purge` solo borra la carpeta de Loro:** desde un proyecto con `.env` y `state.json` propios podía borrar ese proyecto, y al instalar, pisar su `config.json`.
- **Actualizar exige una copia completa de las bases de datos:** si no se puede hacer (por ejemplo, con el disco lleno), no se actualiza. Antes, la vuelta atrás podía restaurar una copia a medias.
- Una respuesta con muchos bloques de memoria seguidos de texto podía congelar el servidor.
- Android: editar una tarea o un puesto ya no deja su modelo en blanco cuando el motor no da su lista completa.
- **Los puestos que despiertan con un commit saben qué revisar:** el aviso lleva el rango exacto desde la última vez (`antes..ahora`, cuántos commits y cómo verlos), en lugar de «el último commit», con lo que un modelo barato miraba uno y respondía «Sin novedades». El parte de un puesto ya no muestra la marca del título de Loro (`[[LORO:title …]]`) cuando el modelo la escribe en una sola línea.
- **Ajustes en Android con el teclado abierto:** el campo con el foco sube por encima del teclado en todas las páginas de Ajustes y en cualquier campo de texto de la app (antes quedaba tapado, por ejemplo «Sitios que permites»).
- **Ajustes → Espacio en Android:** la tarjeta de copias de seguridad y artefactos se dibujaba encima de la lista de tamaños; ahora van una debajo de la otra, con un solo desplazamiento.

**Turnos y conversaciones**
- El Libro de pruebas ya no dice «el fallo se tapó» sin saberlo: si no puede confirmarlo, lo dice, y enseña solo la orden de las pruebas. Lee también la salida, así que reconoce las pruebas lanzadas desde un guion y no da por buena una orden como `pytest | tail` que en realidad falló.
- **Antigravity vuelve a pedir permiso en «Modo seguro»:** con las versiones actuales el turno no llegaba a empezar. Ahora pregunta antes de cada acción, sigue en la misma conversación y enseña la orden entera antes de aprobarla.
- Parar un turno de Antigravity o de un agente ACP lo deja como cancelado; antes salía como error («interrupted») o como terminado.
- Un turno en marcha ya no sale dos veces al abrir o recargar el chat (web y Android).
- Con dos turnos a la vez en conversaciones distintas, un cliente ya no da por terminado el del otro.
- Un mensaje en cola que arrancaba mientras la web recargaba ya no desaparece.
- El libro de pruebas ya ve las pruebas que van al final de una orden larga (por ejemplo, tras escribir un archivo en la misma orden): antes solo se guardaban sus primeros 220 caracteres y la afirmación salía «sin probar».
- Un puesto o una tarea parados ya no salen «En pausa» sino «Desactivado», con los botones Activar y Desactivar; las plantillas se crean desactivadas y un puesto que espera un suceso dice «En espera de que pase algo».
- Web: la tarjeta «Archivos modificados» ya no se sale por el borde del chat con muchos archivos o rutas largas, lo que escondía sus botones «Abrir», «Ver cambios» y «Diff»; los nombres y carpetas largos acaban en «…» (afectaba a todas las tarjetas plegables).
- Una tarea o un puesto que ya había terminado seguía diciendo «Iniciada»: su tarjeta ahora dice cómo acabó (informó, falló o paró en su tope de tiempo).
- El formulario de una tarea o un puesto enseña solo los campos que corresponden a lo elegido en «Cuándo» (hora, día, fecha u horas), en la web y en Android; «Solo si el proyecto ha cambiado» se oculta en una ejecución única.
- «Abrir» en el aviso de compatibilidad de un motor, en Actividad, no hacía nada; ahora lleva a Ajustes › Automatización, donde están sus resultados (web y Android).
- «Detener» funciona mientras un turno se prepara y en el `/compact` de Codex y OpenCode.
- Un mensaje de la cola que ya está empezando no se puede quitar ni editar.
- OpenCode ya no ejecuta dos veces un mensaje al retomar una conversación.
- Reabrir una conversación de Claude ya no muestra sus errores de API como respuestas.
- Un error de cuota con redacción nueva cuenta igualmente como cuota.
- Una respuesta tardía del estado ya no termina un turno nuevo.
- «Continuar con otro agente» vuelve a funcionar en la web.
- Las pestañas de conversaciones ya no desaparecen al cambiar de motor.
- Claude: una orden en segundo plano ya no deja el turno «trabajando» sin mostrar nada; los agentes ACP ya no mueren por silencio mientras decides un permiso.
- Claude: una tarea que callaba más que el tiempo límite del motor cuando el agente ya había contestado convertía la respuesta en un error; ahora el turno termina con la respuesta y una nota de que las órdenes en segundo plano se detuvieron.
- Claude: el fin de un subagente en segundo plano cierra su tarjeta con su informe (`task_notification`).
- Detener un turno de Claude o de OpenCode también detiene los procesos que el agente dejó fuera del grupo del motor (una orden con `nohup … &` o la shell propia de Claude Code).
- Cada conversación se abre con su motor y cambiar de motor no saca del proyecto.
- Una respuesta que el motor terminó antes de empezar el turno ya no se oculta cuando la nueva es idéntica (web y Android).
- Descartar una copia sigue adelante aunque no se puedan leer sus archivos para aprender de ello.
- Android: una respuesta rehecha tras una caída ya no repite párrafos.
- Web: la pantalla de la consola se dibuja de nuevo («FitAddon is not a constructor»).
- Una línea enorme de un motor (una imagen, un archivo largo) ya no corta el turno: se salta esa línea y el turno sigue.
- Dos permisos pedidos a la vez por un agente ACP o Antigravity se contestan los dos, uno detrás de otro; al contestar uno, su tarjeta se cierra en todas las pantallas.
- Un turno de un agente ACP que falla deja en la conversación lo que preguntaste y lo que llegó a contestar.
- Detener un turno de Codex, Antigravity o un agente ACP también detiene los procesos que dejó sueltos.
- Antigravity y OpenCode 2 vuelven a servir como motor auxiliar para los textos pequeños.
- Un motor que no sabe dar su lista de modelos ya no retrasa cada carga de la página.
- Web: Intro acepta en todos los formularios, y uno que el servidor rechaza sigue abierto con su error y lo que habías escrito.
- Web: un mensaje enviado antes de que termine de cargar la página espera y sale después, y un contrato o un «Detener» ya no pueden acabar en otra conversación al cambiar de una a otra.
- Web: el grafo de Git ya no enseña las referencias internas de Loro.
- La lista de conversaciones y la búsqueda no detienen el resto del servidor mientras leen historiales grandes.
- Al borrar una conversación se borra también lo que Loro guardaba de sus turnos.
- Un archivo de ajustes con un valor imposible ya no impide arrancar, y un archivo de datos ilegible se aparta como `.unreadable` en vez de perderse.
- Una ruta imposible (demasiado larga o con caracteres nulos) da un error claro en vez de un fallo interno.
- Si compactar una conversación falla en el motor, el mensaje lo dice.
- Cambiar de motor con una conversación nueva en marcha y volver abre esa conversación y sigue su respuesta en directo; antes salía la pantalla de bienvenida.
- Web en pantallas estrechas: los avisos ya no tapan las pestañas de herramientas, el botón del orquestador no se monta sobre otros, y se leen enteros los nombres de Apariencia, la orden para iniciar sesión y los filtros de Repositorio.
- Web: la cabeza del loro se distingue en el tema claro, los botones que faltaban llevan icono y Contexto y Uso enseñan nombres en vez de valores internos.
- Con un turno en marcha, cambiar a otro motor ya no deja en pantalla la conversación anterior: un chat nuevo solo sigue un turno de su mismo motor, y nunca el de un autómata, una tarea programada o una comparación. «Detener» en un chat nuevo tampoco los alcanza.

**Puestos y comparaciones**
- Si falla algo entre reservar el turno de un puesto y lanzarlo, se devuelven el turno, el sello y la copia.
- Las carpetas de un puesto cuentan desde el proyecto cuando este es una subcarpeta.
- Una tarea programada que no cambió nada ya no deja su copia aparte.
- La comparación de modelos ya no crea una copia cada segundo durante una actualización.
- Un puesto solo aplica si sigue existiendo, activo y con sus carpetas, y solo los cambios que vio el auditor o la comprobación. «Varias versiones» enseña el diff después de la comprobación y rechaza una versión que cambió después de enseñarla.
- Quitar o editar el permiso de un puesto espera a una aplicación que está decidiendo; una aplicación automática ya no sale si el modelo cambió o se activó el auditor entre medias; borrar una tarea mientras trabaja ya no rompe su turno; un mensaje reenviado por otro socket mientras el primero aún se reserva ya no se ejecuta dos veces.
- Un puesto que trabaja en una copia solo fusiona sus cambios si el proyecto sigue en la rama en la que empezó; si has cambiado de rama, te lo dice y los cambios esperan.
- Los cambios de un puesto que deben revisarse ya no se quedan en una rama antes de que alguien los juzgue, así que «aplicado» quiere decir que están en el proyecto.
- Cada ejecución de un puesto conserva el mandato con el que empezó, aunque lo edites mientras trabaja.
- Un puesto que despierta mientras otro turno ocupa el proyecto, o demasiado seguido, queda pendiente en vez de perderse, y varios commits seguidos se revisan juntos, sin saltarse ninguno.
- Las tareas de una sola vez se reintentan si no pudieron empezar, no se lanzan dos veces tras un reinicio ni al volver la cuota, y las que se cortaron a medias aparecen como cortadas.
- El cambio de hora no adelanta ni repite las tareas «cada varias horas».
- Una comparación de modelos interrumpida por un reinicio se cierra y sus copias del proyecto se borran.
- Al abrir un puesto o una tarea programada mientras trabaja, el chat ya no enseña como mensaje tuyo las instrucciones internas de Loro (`[[LORO:contexto]]`), sino solo lo que le pides.
- El parte de un puesto se guarda entero en su ficha (hasta 6.000 caracteres; antes se cortaba a 1.200) y ya no empieza contando los pasos que va dando.
- El resumen de Autómatas dice «1 activo», en singular.

**Actualizaciones**
- `/health` responde sin clave a este mismo ordenador. Antes una actualización empaquetada nunca se confirmaba y siempre se deshacía.
- Si una actualización falla, las bases de datos migradas vuelven a como estaban.
- Una actualización deshecha ya no se reinstala cada 6 horas.
- El reinicio conserva los argumentos con espacios en Windows y para solo el proceso exacto.
- En Linux, el vigilante vive en su propia unidad y sobrevive a la salida del servicio.
- Actualizar OpenCode de una versión principal a otra ya no falla.
- Si actualizar la aplicación instalada se corta a mitad del cambio, la versión anterior vuelve a su sitio.
- Repetir el comando de instalación actualiza de verdad: si hay un Loro anterior abierto, se reinicia con la versión nueva; si tiene una tarea en marcha, lo dice y espera a que tú lo reinicies.
- Desinstalar para el servidor también con el Python de Homebrew, y `--home` acepta una carpeta relativa.
- Instalar ya no necesita compilar nada con Python 3.15 (allí, sin voces locales) ni en un Mac Intel, y pide versiones mínimas de las dependencias sin fallos de seguridad corregidos después.
- Un Loro abierto desde la terminal de un escritorio Linux vuelve a arrancar solo después de actualizarse.
- El programa empaquetado y el APK llevan las licencias de lo que incluyen (faltaban las de los iconos Lucide y el editor de código), y los avisos de terceros están al día.
- El QR de emparejar se describe como lo que es: un código de un solo uso, no tu clave de acceso.
- Los textos y el manual mandan a los apartados que existen en Ajustes, y el manual y la documentación de arquitectura ya no llevan notas internas ni puntos por confirmar. El manual en inglés nombra los botones y ajustes como salen en la app (más de 200 eran distintos), y la arquitectura recoge todos los módulos y rutas.

**Windows**
- La salida de git, npm, los motores y `winget` se lee con su codificación real.
- `Loro.exe doctor` y `--print-token` imprimen en el paquete de Windows.
- Dos copias de una base de datos en el mismo tic del reloj ya no se pisan.
- La consola abre con PowerShell 7 instalado en «Program Files».
- El `.cmd` del canario de motores vuelve a funcionar.
- Las comillas como ’ en el nombre de una carpeta de Windows ya no rompen el reinicio de la actualización.
- El arranque automático que dejó una versión anterior se reescribe para que no se vea una consola al iniciar sesión, y un Windows con procesador ARM encuentra su actualización.
- Al repetir el comando de instalación con un Loro anterior abierto, este se reinicia con la versión nueva también en Windows, donde decía «Ya hay otro Loro abierto» y seguía con la antigua.

**Linux, macOS y otros**
- macOS: un turno en la carpeta personal (sin proyecto) ya no se queda esperando para siempre: al buscar los documentos que escribe entraba en Música o Fotos, donde el sistema se para a pedir un permiso. La carpeta personal no se recorre y el límite de tiempo cuenta también las carpetas.
- En Linux con escritorio, el servidor empaquetado ya no muere al arrancar por la «—» del título de la bandeja.
- El instalador en un Mac limpio ya no escribe «Solo hay Python ?».
- Las copias de seguridad de carpetas con `?` o `#` en el nombre funcionan.
- «Cerrar todas las sesiones web» muestra su resultado, y una copia con Git roto ya no tumba «Pendiente de ti».
- Kiro ya no cuenta como «otro fabricante»; una línea JSON que no es un evento ya no rompe un turno de Antigravity; el interruptor de correcciones se vuelve a leer pasado un minuto; el canario ya no ve un cambio cada noche cuando un motor usa un identificador como nombre de campo (`toolu_…`).
- La aplicación empaquetada de Linux funciona desde Ubuntu 22.04 y Debian 12, y ya no pasa sus bibliotecas a Git, SSH ni la terminal.

**Android**
- Dictar sin decir nada avisa de que no se ha oído ninguna voz; antes decía que el servidor tardaba demasiado.
- «Continuar con otro agente» ya no ofrece un «Default» suelto junto al modelo predeterminado del motor, tampoco en la web.
- «Comparar modelos» sigue actualizando su progreso.
- La tarjeta «Límites del sistema» ya no desaparece tras un error de red.
- Un mensaje quitado o editado mientras se entrega a la cola del servidor se quita o edita también allí.
- Un chat nuevo ya no se une al turno de otra conversación con un servidor 0.8.x.
- Un mensaje enviado mientras la aplicación se reconecta ya no se pierde ni sale dos veces, y uno en cola conserva el modelo, el modo y el esfuerzo con que lo escribiste.
- Un mensaje que el servidor rechaza para siempre se queda en la cola con su motivo en vez de reintentarse sin fin.
- La notificación de tarea sigue a cada turno en marcha y dice cómo acabó de verdad.
- El formulario de una tarea o un puesto sigue abierto si el servidor lo rechaza, y pregunta antes de tirar lo que has escrito.
- La ficha de un puesto enseña lo que dijo el auditor, por qué se descartaron sus cambios y su historial completo.
- La copia de seguridad del sistema Android ya no incluye las claves ni las conversaciones guardadas en el teléfono.
- Lo que envías se ve siempre, aunque estuvieras leyendo más arriba.
- Con la letra al doble, Opciones, el modo de ejecución y los errores ya no parten palabras.
- TalkBack dice en el idioma de Loro lo que pone el sistema («Cerrar hoja»), un archivo que exportas no se pierde si Android cierra la app mientras eliges dónde guardarlo y varios botones pequeños son más grandes.
- La franja oscura que se veía bajo la cabecera del chat ya no sale: el texto se desvanece ahí sin ningún fondo pintado encima. Y con avisos arriba, el buscador del chat ya no queda debajo de ellos.
- «Copia aparte» y el aviso de revisión salen en una etiqueta bajo la cabecera del chat: dentro de ella descolocaban el nombre del ordenador.
- El aviso «Hay una tarea en otra conversación», con «Seguir», aparece en cuanto otra conversación empieza a trabajar, sea del motor que sea, y su «Detener» para esa tarea y no la que está abierta.
- El motor sale siempre con su nombre en la ficha del autómata, las tareas programadas y Actividad, y el botón del modelo muestra el motor cuando este no dice cuál usa.
- Con la letra grande, los botones de la tarjeta de error ya no quedan pegados.
- Los botones que aún no llevaban icono («Buscar», «Ver diff», «Detalles», «Mostrar más», «Reintentar» del aviso sin conexión…) ya lo tienen, como los demás.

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

[Sin publicar]: https://github.com/Izanx/Loro/compare/v0.9.0...HEAD
[0.9.0]: https://github.com/Izanx/Loro/compare/v0.8.5...v0.9.0
[0.8.5]: https://github.com/Izanx/Loro/compare/v0.8.3...v0.8.5
[0.8.3]: https://github.com/Izanx/Loro/compare/v0.8.2...v0.8.3
[0.8.2]: https://github.com/Izanx/Loro/compare/v0.8.1...v0.8.2
[0.8.1]: https://github.com/Izanx/Loro/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/Izanx/Loro/releases/tag/v0.8.0
