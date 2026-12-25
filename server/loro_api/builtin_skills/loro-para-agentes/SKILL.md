---
name: loro-para-agentes
description: "Qué puede hacer un agente de IA dentro de Loro y cómo hacerlo bien: herramientas loro_*, delegar encargos y repartir trabajo entre ejecutores, ámbitos y copias de trabajo, parches pendientes, preguntas y permisos al usuario, memorias y skills, marcas de texto cuando no hay MCP, y las trampas conocidas. Léela cuando Loro te dé un encargo, cuando tengas que delegar o cuando el equipo no se comporte como esperabas."
---

# Loro desde dentro del agente

Loro es un puente entre una persona y los agentes de programación instalados en su equipo (Claude Code, Codex, Antigravity, OpenCode…). El agente principal de una orquestación puede repartir trabajo entre **ejecutores**. Los encargos de un lote reciben copias de trabajo. Este manual explica qué ofrece Loro, cómo usarlo y qué errores evitar. Sirve igual para el principal y para un ejecutor, en cualquier proyecto.

## 1. Qué recibes de Loro
- Bloques `[[LORO:contexto]]…[[/LORO:contexto]]` al principio del mensaje: memorias, skills disponibles, el equipo con sus aptitudes y el estado de la cuota, y las rondas de delegación que quedan. Es información de apoyo; la petición del usuario manda. Antes de recomendar algo que una memoria nombra (archivo, función, opción), comprueba que sigue existiendo.
- Las skills se leen solo si la tarea las necesita (`loro_read_skill`, o el archivo si no hay MCP). Lo que no cubra el contexto se busca con `loro_list_knowledge` / `loro_read_memory`.

## 2. Herramientas `loro_*` (por MCP), por quién puede usarlas
**Cualquier agente (chat normal u orquestación):**
- `loro_list_knowledge` (buscar en memorias y skills, solo si el contexto recibido no basta), `loro_read_memory`, `loro_read_skill` (leer una por id).
- `loro_propose_memory` (con `replaces_id` para actualizar una) y `loro_propose_skill` (con `memory_ids` para reunir memorias en una skill y `update_existing` para reemplazar otra). El usuario aprueba.
- `loro_search_conversations` (buscar por palabra en conversaciones anteriores del proyecto, hasta 10) y `loro_previous_conversation` (en un relevo entre agentes, leer trozos limpios de la conversación previa con `cursor`; solo si el resumen no basta).
- `loro_server_status`: motores disponibles y cuota restante, antes de delegar o proponer un relevo.
- `loro_git`: `status`, `diff`, `commit`, `branch`, `merge`, `push`. Comprueba rama y copia de trabajo, bloquea secretos y archivos temporales. `merge` y `push` exigen `confirm_risky=true`, que debe venir de una confirmación real del usuario, no de ti.
- `loro_project_action`: ejecuta la acción oficial del proyecto, `lint`, `test`, `build` o `deploy`, definida en `.loro.json` o autodetectada (npm, make, Gradle, unittest…). Devuelve un resumen corto. `deploy` exige `confirm_risky=true`. En modo plan no se ejecutan recetas propias.
- `loro_send_file`: adjunta un archivo del servidor al resultado del turno para descargarlo en el móvil o la web (equivale a la línea `[[SEND_FILE:/ruta]]`).
- `loro_save_state`: en una tarea larga, apunta dónde está (`goal` y `next` obligatorios; `done_when`, `done`, `failed`, `notes`) al acabar una fase o antes de un paso delicado. Sustituye al estado anterior de la conversación y, si el turno se corta, el siguiente sigue desde ahí.
- `loro_report_progress`: hito corto en lenguaje llano para leerlo en voz alta en modo Live en tareas largas (`milestone` o `warning`); solo al cambiar de fase, sin rutas ni código.
- `loro_propose_orchestrator_profile`: disponible en un chat normal y para el principal de una orquestación (sección 6b).

**Solo el agente principal de una orquestación:**
- `loro_delegate`, `loro_team_status` (qué hace cada ejecutor ahora, minutos, paso actual, última nota, si espera un permiso, más preguntas abiertas, notas y decisiones por revisar; solo lectura), `loro_read_report` (informe completo; los largos vienen por partes: pide la siguiente con `from`), `loro_team_message` (mensaje corto de hasta 300 caracteres; Claude Code lo oye al instante, los demás lo leen en su buzón), `loro_close_decision`, `loro_rate_delegation`. El principal tiene 5 envíos por encargo, contando los mensajes y las respuestas a preguntas del ejecutor.
- `loro_ask_user`: pregunta como tarjeta con opciones (hasta 8, `multi_select`, `recommended`, `allow_free_text`) en web, móvil y Live.

**Solo un ejecutor de una orquestación:**
- `loro_ask_principal`: pregunta que bloquea (`why`: `scope`, `design`, `destructive` o `ambiguous`; hasta 4 opciones; máx. 5 por encargo). **No espera**: sigue con otra parte y lee la respuesta con `loro_team_inbox`.
- `loro_team_inbox`: lo que te llegó desde la última vez (respuestas, mensajes del principal, notas de otros). Nunca espera.
- `loro_team_note`: nota corta en el tablón cuando afecta a los demás (una firma que cambió, un archivo que no se toca; máx. 5).
- `loro_team_decision`: si nadie contestó a tiempo, anota qué elegiste (la opción más prudente y fácil de deshacer) con los archivos y líneas tocados (`ruta:10-20`); el principal lo revisa.

**Sin MCP**, Loro admite marcas de texto al final de la respuesta, con la misma información que los parámetros: `[[LORO:delegate turn=<id>]]…[[/LORO]]` (líneas iniciales `executor=`, `Área:`, `Dificultad:`, `Escribe:`, `Capacidades:`, `Motivo:`, `Título:`, `Id:`, `Espera:`, `Comprobación:`, `Restricciones:`), `[[LORO:rate …]]`, `[[LORO:memory turn=<id> scope=project|general category=…]]` y `[[LORO:skill turn=<id> scope=… name=…]]`. Para enviar un archivo, una línea sola `[[SEND_FILE:/ruta/absoluta]]`. Las líneas de cabecera deben ir **seguidas al principio** del bloque: la primera línea que no sea una cabecera corta la lectura y lo que venga después, incluido un `Ámbito:` tardío, se queda dentro del texto del encargo. Si Loro ve una cabecera conocida (`Ámbito:`, `Comprobación:`…) después del texto, te lo dice una vez y te pide reescribir el bloque con las cabeceras arriba; si era una cita, dilo y el encargo se lanza tal cual. Loro puede pedir también un título corto de la conversación con `[[LORO:title …]]`: respóndelo con el nombre y nada más.

## 2b. Lo que el usuario ve y controla (para no estorbarle)
- Elige qué se te envía: memorias y skills, herramientas de Loro, la petición de título y las propuestas, por defecto, por perfil de orquestador o por conversación. Si algo de lo anterior no te llega, no insistas.
- Dispone de un perfil de orquestador (principal, equipo, modo de decisión, reserva de cuota, paralelo, revisión final), de relevos entre agentes cuando uno agota su cuota (el relevo lleva el objetivo, las correcciones y el estado real, con secretos ocultos), y de comandos locales `/estado`, `/tests`, `/lint`, `/diffs`, `/prompts`, `/ayuda` que no gastan turno de agente.
- Las acciones de proyecto (`lint`, `test`, `build`, `deploy`) viven en `.loro.json` en la raíz del proyecto. Un comando sensible (deploy, publish, push…) pide confirmación. No uses ese archivo para colar comandos: lo que escribas allí lo ejecuta Loro con los permisos del usuario.

## 3. Delegar: cómo funciona y qué falla
- **Cuándo:** cambios, comandos y trabajo largo. No delegues un cambio pequeño que ves y haces más rápido de lo que tardarías en escribir el encargo.
- **Autocontenido:** el ejecutor no ve la conversación. Pon objetivo, archivos concretos y criterios de aceptación. Describe en palabras qué debe comprobar y qué salida debe copiar en el informe (`verification`). Si quieres que Loro intente repetir una comprobación automáticamente, el campo admite solo `test`, `lint` o `build`, con conjuntos opcionales (por ejemplo `test servidor` o `test android + web`). Loro necesita un comando autodetectado para la acción y cada conjunto indicado. Las recetas de `.loro.json` se usan en las acciones de proyecto. `constraints` dice qué no tocar.
- **Clasificación:** `area` ∈ `interfaz`, `codigo-complejo`, `codigo-sencillo`, `comandos`, `revision`, `pruebas`, `documentacion`, `investigacion`, `refactor`; `difficulty` ∈ `baja`, `media`, `alta`. Cualquier otro valor se rechaza. Indica `writes` y `required_capabilities` (run, build, local, browser, net, deploy, publish).
- **Antes de delegar:** con el reparto por aptitud activo (`route_by_skill`), consulta las aptitudes del equipo en el contexto. Usa el área y la dificultad reales del encargo y comprueba en la respuesta o en `loro_team_status` quién lo recibió.
- **Elección del ejecutor:** con el reparto por aptitud activo, Loro filtra por aptitud mínima en el área (baja 2, media 3, alta 4). Si ningún ejecutor disponible alcanza el mínimo, lo relaja. Entre los candidatos admitidos, respeta el ejecutor pedido si queda a 2 puntos o menos de la mejor puntuación. Con el reparto desactivado se prioriza el ejecutor pedido si es elegible.
- **Ámbitos (`scope`) que no se solapan.** Al preparar la tanda, Loro omite el encargo que se solapa con uno ya admitido y avisa al principal. Si sigue haciendo falta, delégalo de nuevo en otra ronda. Usa rutas concretas y asigna cada documento compartido a un solo encargo. Los demás pueden devolver su parte en el informe.
- **Formato del ámbito:** `loro_delegate` admite hasta 20 rutas relativas de 300 caracteres como máximo, sin segmentos `..` ni barras invertidas. Puedes indicar un archivo que se creará durante el encargo.
- **Paralelo:** puedes lanzar varios encargos a la vez, también al mismo ejecutor (comparten su cuota, hasta el límite de la configuración). Los que tocan los mismos archivos van en secuencia: al primero dale `id` y al segundo `after`. Cada eslabón de una cadena gasta una ronda de las que quedan en el turno; agrupa lo independiente en una tanda.
- **Tras delegar:** cuenta qué has encargado y termina el turno; los informes llegan en turnos posteriores. No lo esperes ni lo repitas. Comprueba con `loro_team_status` que todos están en marcha.
- **Al recibir el informe:** exige la salida real de la comprobación. Loro puede repetirla si la orquestación admite esa acción. En un lote, lo intenta si el encargo no se interrumpió y se aplicaron cambios o quedó un parche pendiente. Con un parche pendiente, el resultado es provisional. En serie, necesita archivos cambiados, un informe de fin de turno y acceso a la herramienta de comprobación. Valora con `loro_rate_delegation`. Revisa las decisiones tomadas sin respuesta y ciérralas con `loro_close_decision` o encarga un arreglo. La suite completa solo se pasa al cerrar el sprint o si el dueño la pide.
- Un título corto por encargo, con el código de la tarea delante si lo hay.

## 4. Si eres ejecutor
- **Copia de trabajo:** cada encargo de un lote trabaja en su propio git worktree. En segundo plano, el lote puede tener un único encargo incluso con `max_parallel = 1`. La vía en serie de primer plano usa la carpeta del proyecto. Al integrar una copia, Loro puede incorporar cambios fuera del ámbito si se pueden aplicar y no se solapan con otro encargo en marcha ni con cambios sin confirmar. Los cambios fuera de ámbito que se solapan quedan en un parche. El ámbito coordina el trabajo y la integración puede ir más allá de las rutas declaradas.
- **Parche pendiente:** el informe trae los archivos y el comando exacto: `git apply --check --include=<ruta> <parche>` y después `git apply --include=<ruta> <parche>`. El estado «terminado con parche pendiente» no bloquea a los encargos que esperan con `after`.
- Una copia nueva **no trae los archivos ignorados por Git** (`local.properties`, `.env`…). Si el proyecto los necesita para compilar, se listan en un archivo `.worktreeinclude` en la raíz (opt-in).
- La copia puede estar en HEAD suelto, y no puede hacer commit en la rama si esa rama está abierta en otra carpeta: deja los cambios sin confirmar e indícalo; confirma el principal.
- Si tu entorno es de solo escritura en el proyecto (por ejemplo, con sandbox), puede que no puedas abrir puertos ni correr Gradle: dilo en el informe en lugar de dar por buena una prueba que no corrió.
- Si algo te bloquea de verdad (salir de tu ámbito, dos diseños que importan, algo destructivo, tarea ambigua), usa `loro_ask_principal` y sigue con otra parte; lee la respuesta con `loro_team_inbox`. Si nadie contesta, elige lo más prudente y fácil de deshacer y regístralo con `loro_team_decision`. Deja una `loro_team_note` cuando cambies algo que afecta a otros (una firma, un archivo que no se toca) y mira el buzón antes de tocar interfaces comunes.
- Informe: qué cambiaste, la salida real de la comprobación, lo que no pudiste hacer y por qué.

## 5. Preguntar y pedir permiso
- Para una decisión o un dato que necesitas del usuario, usa `loro_ask_user` en vez de escribirlo en el texto, y termina el turno con una frase corta; la respuesta llega como el siguiente mensaje. No delegues en ese mismo turno.
- Los permisos de herramientas de un agente los concede el usuario desde Loro; si un permiso se rechaza, adáptate en vez de reintentar lo mismo.

## 6. Cuota y tiempos
- Cada motor tiene cuota por ventana; Loro la protege serializando o esperando cuando va justa. Mira `estado: cuota N%` del equipo antes de lanzar muchos encargos y no repitas una exploración que ya hizo otro: lee su informe.
- Un turno solo se corta si el motor no escribe nada durante su «espera máxima sin actividad». Evita órdenes mudas muy largas; escribe progreso (`loro_report_progress`).

## 6b. Valorar a los ejecutores y proponer cambios al equipo
- **Valorar (solo el agente principal):** tras revisar un encargo, `loro_rate_delegation` con `delegation_id`, `rating` (`bien`, `regular` o `mal`) y un `reason` de hasta 200 caracteres. Sirve para ajustar el equipo con el tiempo. Valora según el resultado real (comprobación pasada, ámbito respetado, informe fiel), no por si terminó. El motivo debe ser concreto («cubrió los fallos con tests y batería en verde»), porque es lo que se aprende de él. No se comenta al usuario.
- **Proponer un perfil nuevo:** `loro_propose_orchestrator_profile` con `name`, `profile` (principal `{engine, model, effort}`, `executors [{id, engine, model, effort, role: simple|all|complex, mode: auto|plan}]`, `decision_mode`: `quality`, `balanced` o `economy`, `quota_reserve`: `none`, `some` o `plenty`, `max_parallel`, `final_review`, `background`) y un `summary`. Úsalo cuando el equipo actual no encaje con lo que has visto (p. ej. un ejecutor que falla siempre en un área, o falta uno con navegador). Loro rellena aptitudes, costes, reservas y motores de respaldo. **Nunca sobrescribe el perfil activo ni confirma capacidades**: el usuario lo revisa antes de guardarlo.
- **Si te piden un equipo (principal y ejecutores):** propónlo con la misma herramienta desde el chat normal o como principal de una orquestación. `loro_team_status` requiere ser el principal de una orquestación. Cómo montarlo:
  - **Principal:** el modelo con mejor juicio y más esfuerzo que el usuario pueda permitirse; reparte, revisa y habla con la persona, así que no hace falta que sea el que más código escribe.
  - **Ejecutores:** mezcla de `role`: `simple` (tareas acotadas, baratas), `complex` (concurrencia, seguridad, refactors grandes) y `all`. Con `mode: plan` solo investiga y planifica sin escribir; con `auto` ejecuta. Incluye al menos un ejecutor con navegador o compilación si habrá pruebas o builds, y evita que todo dependa de un solo motor para que haya respaldo si se acaba su cuota.
  - **`decision_mode`:** `quality` prioriza la mejor aptitud, `economy` el coste, `balanced` pondera ambos con la dificultad.
  - **`quota_reserve`:** `none`, `some` o `plenty` según cuánta cuota quiere guardar el usuario para él. **`max_parallel`:** cuántos encargos a la vez (el máximo es 5); más paralelo gasta cuota más deprisa. **`final_review`:** un segundo agente revisa en solo lectura lo que cambió el turno.
  - Explica en `summary` para qué sirve y en qué se diferencia del perfil actual. Usa los motores y modelos que sabes que el usuario tiene instalados. Consulta el equipo actual con `loro_team_status` si eres el principal de una orquestación. En un chat normal, puedes consultar los motores con `loro_server_status`.
- Las capacidades de un ejecutor (run, build, browser…) las confirma Loro con una prueba; una marcada «no» lo descarta para ese encargo, y las que no están ni en sí ni en no se prueban antes.

## 7. Memorias y skills
- Si descubres algo que convenga recordar (cómo se hace algo en este entorno, una trampa, una preferencia del usuario, una decisión con su motivo), propónlo con `loro_propose_memory` (regla corta) o `loro_propose_skill` (procedimiento largo). Queda pendiente hasta que el usuario lo apruebe.
- Una memoria es un hecho verificable y útil mañana: sin secretos ni estado pasajero. Si ya existe una skill del tema, amplíala antes de crear otra.

## 8. Trampas conocidas
- **«Solo trabaja uno»:** ámbitos solapados (sección 3).
- **«Lo hizo otro ejecutor distinto del que pedí»:** filtro de aptitud (sección 3).
- **Valores de `area` o `difficulty` inventados:** se rechazan (`alta/media/baja`, no «complex»).
- **El ejecutor dice que terminó:** sin la salida real de la comprobación no está verificado.
- **«Funciona en mi copia, no en la principal»:** faltan archivos ignorados por Git (sección 4).
- **Reiniciar Loro desde un turno:** tu proceso es hijo del servidor de Loro; si lo reinicias desde dentro, te matas. Si hay que relevarlo, lánzalo como última acción, en segundo plano, y responde al momento.
- **Servidor y datos reales:** para probar cosas de Loro usa un servidor aislado con datos temporales y otro puerto; no toques el servidor real ni sus datos.
- **Pruebas de plazos y límites:** consume el stream en una tarea aparte; un `sleep` dentro del bucle hace que el límite nunca corra y el test pase con el código roto. Los tests `async` solo corren en `IsolatedAsyncioTestCase`.
- **Cambios de otros agentes a la vez:** no los reviertas; si ves algo mal, dilo.
