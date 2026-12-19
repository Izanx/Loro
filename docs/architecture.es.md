# Loro: documento técnico

*English version: [architecture.md](architecture.md).*

Arquitectura completa de Loro: servidor, motores, orquestador, conocimiento compartido, cliente web y app Android. Está escrito leyendo el código real (diciembre de 2026). Donde algo no se pudo confirmar, el capítulo lo dice en «Pendiente de verificar» o «Trampas».

## Contenido

1. [Servidor: núcleo, arranque, seguridad y persistencia](#1-servidor-núcleo-arranque-seguridad-y-persistencia)
2. [Motores y turnos](#2-motores-y-turnos)
3. [El orquestador](#3-el-orquestador)
4. [Conocimiento compartido, servidor MCP, proyectos y automatización](#4-conocimiento-compartido-servidor-mcp-proyectos-y-automatización)
5. [Cliente web](#5-cliente-web-páginas-scripts-estilos-estado-local-y-pruebas)
6. [App Android](#6-app-android-compose-datos-red-voz-y-pruebas)

Cada capítulo tiene su propio índice. Las rutas HTTP se describen en los capítulos 1 a 4; los clientes (5 y 6) las citan tal como las llaman.



---

# 1. Servidor: núcleo, arranque, seguridad y persistencia

> Capítulo técnico del servidor Loro (`server/loro_api`). Está escrito leyendo el código real; cuando algo no
> se entiende del todo, se dice explícitamente en la sección «Trampas» o en «Pendiente de verificar».
> Las rutas se citan tal como las registra FastAPI. Las rutas con dos decoradores (p. ej. `/config` y
> `/api/setup/config`) son alias: responden lo mismo.

### Índice

1. [Alcance y mapa general](#1-alcance-y-mapa-general)
2. [`server.py`: ensamblado de la aplicación](#2-serverpy-ensamblado-de-la-aplicación)
3. [`config.py`: ajustes, token y rutas de datos](#3-configpy-ajustes-token-y-rutas-de-datos)
4. [`middleware.py`: autenticación, orígenes y límites](#4-middlewarepy-autenticación-orígenes-y-límites)
5. [`tls.py`: HTTPS autofirmado y materiales TLS](#5-tlspy-https-autofirmado-y-materiales-tls)
6. [`tailscale.py`: acceso directo por Tailscale y certificado Let's Encrypt (DNS-01)](#6-tailscalepy-acceso-directo-por-tailscale-y-certificado-lets-encrypt-dns-01)
7. [Autenticación y emparejamiento](#7-autenticación-y-emparejamiento)
8. [Protección de rutas, salida y auditoría](#8-protección-de-rutas-salida-y-auditoría)
9. [Índice de endpoints de §2 a §9](#9-índice-de-endpoints-de-2-a-9)
10. [Sesiones y ejecuciones](#10-sesiones-y-ejecuciones): `session_store`, `run_slots`, `run_service`, `live_run`, `run_journal`, `abandoned_runs`, `sends`
11. [Cola de mensajes](#11-cola-de-mensajes-prompt_queuepy): `prompt_queue.py` y rutas `/queue`
12. [Sockets y flujos](#12-sockets-y-flujos-routessocketspy-y-routesstreamspy): WebSocket del chat y de la terminal, SSE y cursor `seq`
13. [Persistencia](#13-persistencia): inventario, escritura atómica, lectura defensiva, SQLite, copias cifradas, cachés
14. [Mantenimiento y arranque](#14-mantenimiento-y-arranque): `cli.py`, bandeja, arranque automático, actualizaciones, registro, métricas, cuotas, idioma
15. [Estructura del repositorio, pruebas y flujo de trabajo](#15-estructura-del-repositorio-pruebas-y-flujo-de-trabajo)
16. [Comprobaciones realizadas en esta revisión](#16-comprobaciones-realizadas-en-esta-revisión)
17. [Pendiente y riesgos del capítulo](#17-pendiente-y-riesgos-del-capítulo)

---

### 1. Alcance y mapa general

Loro es un servidor FastAPI local (`server/loro_api`) que el dueño usa desde la web (`server/loro_api/web`),
la app Android y el orquestador. Este capítulo cubre el **núcleo**: cómo arranca, cómo se configura, quién puede
entrar y cómo se guarda el estado.

```mermaid
flowchart LR
    subgraph Clientes
        W[Web / PWA]
        A[App Android]
        T[Bandeja del Mac]
    end
    subgraph Servidor["server.py · create_app()"]
        M[BearerAuthMiddleware]
        R[routes/* registrados]
        S[(Almacenes JSON y SQLite<br/>en la carpeta de datos)]
    end
    W -- HTTPS / WS / SSE --> M
    A -- HTTPS + token de dispositivo --> M
    T -- sesión local de un solo uso --> M
    M --> R --> S
```

Paquetes de apoyo que aparecen en el ensamblado y que tienen su propio capítulo: `run_service`, `prompt_queue`,
`orchestrator/`, `adapters/`, `knowledge_*`. Aquí solo se describe lo que este capítulo necesita de ellos.

---

### 2. `server.py`: ensamblado de la aplicación

**Para qué sirve.** Es el único punto donde se construyen todos los servicios y se registran todas las rutas.
La función `create_app(cfg_mgr=None, on_restart_requested=None) -> FastAPI` no arranca nada por sí misma: devuelve
la aplicación. Quien la arranca (uvicorn, en `cli.py` y en la bandeja) está fuera de este capítulo.

**Archivos.** `server/loro_api/server.py` (574 líneas). Reexporta constantes de `server_shared.py` (límites,
extensiones de subida, `API_LEVEL`, `SERVER_FEATURES`, etc.) para pruebas y llamadores.

#### 2.1 Orden de arranque dentro de `create_app`

El orden importa porque varios pasos dependen de los anteriores:

| Paso | Qué hace | Nota |
|---|---|---|
| 1 | `ConfigManager` (o el recibido) y `ProjectUse` | `project-use.json` en la carpeta de datos |
| 2 | `protect_data_dir(data_dir)` | La carpeta de datos (token, bases) queda fuera de `[[SEND_FILE]]` |
| 3 | `purge_old_files` | Adjuntos `UPLOAD_PREFIX` de más de 30 días; zips `loro_archive_` de más de 24 h |
| 4 | `apply_log_settings` y `prune_expired_logs` | Configura el registro antes de tocar nada más |
| 5 | `create_registry(data_dir)` | Adaptadores de motores (`adapters/`) |
| 6 | Almacenes SQLite e inicialización | `turn-activity.sqlite3`, `knowledge.sqlite3`, `prompts.sqlite3`, `runs.sqlite3`, `orchestrations.sqlite3`, `metrics.sqlite3` |
| 7 | `task_store.interrupt_running_relays()` | Al arrancar, los relevos que quedaron a medias se marcan interrumpidos |
| 8 | `run_journal.recover()` | Cada turno interrumpido cuenta en métricas como `turno_interrumpido` |
| 9 | `worktrees.discard_orphans(...)` | Borra copias de trabajo huérfanas, salvo las de versiones que esperan decisión del dueño |
| 10 | `SessionStore`, `ProjectAccess`, helpers de git | Estado de sesión (`state.json`) |
| 11 | `UsageService`, `ProbeStore`, `ScheduleStore`, `ResultStore` | Cuotas, sondas de capacidad, programaciones |
| 12 | `lifespan` (tareas de fondo) | Ver 2.3 |
| 13 | `app.add_middleware(BearerAuthMiddleware, ...)` | Autenticación para todo |
| 14 | `PromptQueue` con `QueueStore` | Cola de mensajes (ver §11) |
| 15 | `TeamBoard`, `TeamTalk`, `ActivityService`, `RunService`, `TurnPipeline` | Servicios compartidos |
| 16 | `ServerContext` y `routes_*.register(app, ctx)` | Todas las rutas, ver 2.4 |

#### 2.2 Middleware HTTP propio

Además de `BearerAuthMiddleware`, `create_app` registra un middleware `@app.middleware("http")`
(`log_slow_requests`) que:

- avisa en el registro cuando una petición tarda más de `SLOW_REQUEST_SECONDS` (5 s), indicando si hay un
  turno ocupando el servidor (`slots.busy()`) y si el estado de sesión está bloqueado (`state_lock.locked()`);
  se excluyen `/chat/stream` y `/ws/`;
- deja traza (`API <método> <ruta> -> <código>`) de las rutas auditadas (`AUDITED_PATHS`) cuando son
  escrituras o fallan.

También hay un manejador de `HTTPException` que traduce `detail` con `i18n.translate_error`. El mensaje
`BUSY_MESSAGE` añade la cabecera `X-Loro-Error: busy`, para que los clientes reaccionen por código y no por
texto, sea cual sea el idioma.

#### 2.3 `lifespan`: tareas de fondo

Al arrancar el servidor, el `lifespan` lanza estas tareas asíncronas y las cancela al apagarse:

| Tarea | Cada | Qué hace |
|---|---|---|
| `renew_certificate` | 24 h | Solo si el certificado es el de Tailscale (ver §6): pide la renovación a `tailscale cert`. La renovación se aplica en el siguiente arranque |
| `scheduled_backups` | 600 s | `backup_if_due(data_dir, backup_every_hours)` de `db_backup.py` (copias cifradas; ver §13.5) |
| `warm_up` | una vez | Pide uso de motores y `describe_engines` para que la primera pantalla no espere |
| `warm_up_voice` | una vez | Precarga voz local (`local_speech`) en el idioma actual |
| `dispatch_queue` | `QUEUE_POLL_SECONDS` = 15 s | Reintenta el despacho de la cola (`prompt_queue.dispatch()`) |
| `daily_log_prune` | 86400 s | Poda registros caducados |
| `follow_terminals` | 1 s | `terminals.tick`; si cambia algo, notifica por webhook |
| `follow_schedules` | 30 s | Ejecuta las programaciones vencidas (`app.state.run_due_tasks`) |

Nota: `dispatch_queue` no es el mecanismo principal. La mayoría de los cambios en la cola despachan al
instante; esta tarea cubre lo que se quedó esperando mientras el servidor estaba ocupado.

#### 2.4 Rutas: quién las registra

`create_app` construye un `ServerContext` (`routes/context.py`) con todos los servicios y llama a cada
`register(app, ctx)` en este orden: `auth`, `setup`, `voice`, `projects`, `git`, `terminal`,
`conversation_list`, `relays`, `knowledge`, `activity`, `conversations`, `conversation_notes`,
`conversation_team`, `artifacts`, `chat_runs`, `sandbox`, `tools`, `streams`, `schedules`, `maintenance`,
`orchestrator`, `orchestrator_settings`, `background`, `orchestration_live`, `versions`, `sockets`, `engines`.

Algunos registros devuelven dependencias que se reinyectan en el contexto para las rutas siguientes:

- `relays` devuelve `RELAY_SOURCES` y `read_source_messages`;
- `knowledge` devuelve `_current_workdir`;
- `conversation_list` devuelve `_list_enriched_conversations`;
- `streams` devuelve `start_queued`, que `start_queued_item` usa para despachar mensajes de la cola;
- `orchestrator` devuelve `available_engines`, `orchestration_child_runner`, `orchestration_runs`,
  `parallel_tools_for`, `capability_prober`, `take_probe_notices`, `touched_files`;
- `orchestrator_settings` devuelve `start_orchestration_turn` y `principal_context_stream`;
- `background` devuelve `start_background` y `begin_orchestration_turn`.

**Trampa — orden de registro:** las dependencias se pasan por el contexto mutable después de cada `register`.
Si una ruta de un módulo que se registra antes usa `ctx.X` antes de que otro módulo lo asigne, falla en tiempo de
ejecución (no al importar). Cualquier cambio en el orden hay que comprobarlo con la suite de tests.

**Trampa — `start_queued_item`:** un mensaje de la cola con `engine == "orchestrator"` no va por el camino
normal de turnos. Se redirige a `begin_orchestration_turn` (C-105: la cola del servidor también sirve al
orquestador, compartida entre móvil y web). Si el perfil del orquestador ha cambiado, el turno no arranca y
se lanza `RuntimeError`: el dueño debe reenviar el mensaje para decidir.

#### 2.5 Estado global y bloqueos

| Objeto | Clave | Notas |
|---|---|---|
| `state_lock` (de `SessionStore.lock`) | Protege `state.json` | Siempre `async with state_lock` antes de `load_state()` |
| `session_update_lock` | Serializa actualizaciones de sesión en `RunService` | Distinto de `state_lock` |
| `workspace_write_lock` | Escrituras en el área de trabajo | Operaciones de archivos del proyecto |
| `slots` (`RunSlots`) | Un turno por carpeta, salvo carpetas compartidas | Ver §10.3 |
| `background_jobs` | Delegaciones que siguen solas, por orquestación | Lo leen las pruebas |
| `background_tasks` | Conjunto de `asyncio.Task` vivos | Compartido por varias rutas |

#### 2.6 Endpoints

`server.py` no define rutas propias: solo registra middleware y los `register` de cada módulo. Las rutas de
este capítulo están en `routes/auth.py` (§7), `routes/setup.py` (token, §7.6; ajustes y registros, §14.7),
`routes/sockets.py` y `routes/streams.py` (§12). El `StaticFiles` se monta en `/static` cuando existe `web/static`.

#### 2.7 Trampas

- `create_app` tiene efectos al llamarse: crea carpetas, abre bases de datos, purga archivos y puede
  reconstruir copias de trabajo. Las pruebas que la invocan deben apuntar a un directorio de datos temporal.
- `AUDITED_PATHS`, `AUDITED_EVENTS` y `AUDITED_FIELDS` vienen de `server_shared.py`; añadir una ruta sensible
  sin añadirla ahí deja a esa ruta fuera de la traza.
- La importación de `server_shared` reexporta muchos nombres con `# noqa: F401`. Muchas pruebas dependen de
  ellos; no se pueden borrar sin mirar `tests/`.

---

### 3. `config.py`: ajustes, token y rutas de datos

**Para qué sirve.** Es la única fuente de la configuración del servidor: dónde está la carpeta de datos,
qué puerto y host usar, el token de acceso del dueño, los ajustes por motor y los de registro. También
contiene utilidades de archivo (escritura atómica, bloqueo de la carpeta, limpieza de temporales).

**Archivos.** `config.py` (649 líneas). Lo usan prácticamente todos los módulos a través de `cfg_mgr`.

#### 3.1 Funciones y clases clave

| Nombre | Función |
|---|---|
| `atomic_write_text(path, content, mode=None)` | Escribe en un temporal hermano con nombre único, `fsync` y `os.replace`. Si falla, borra el temporal y deja el original intacto |
| `acquire_data_dir_lock(data_dir)` | Bloqueo exclusivo no bloqueante (`fcntl.flock` en macOS/Linux, `msvcrt.locking` en Windows) sobre `.loro.lock` **y** `.voxnode.lock`. Escribe el PID en el archivo. Lanza `RuntimeError("Ya hay otro servidor Loro usando …")` |
| `env_value(name)` | Lee `LORO_X`; si falta, `VOXNODE_X` (compatibilidad) |
| `current_tool_name(name)` | Traduce nombres antiguos `voxnode_x` a `loro_x` |
| `get_default_data_dir()` | Carpeta de datos: `LORO_DATA_DIR`, o el directorio actual si tiene `.env` y `state.json`, o la ruta estándar del sistema |
| `migrate_default_data_dir()` / `migrate_legacy_data_dir(...)` | Mueve la carpeta de datos del nombre antiguo (`VoxNode`) al nuevo (`Loro`) y deja un enlace simbólico con el nombre antiguo. Devuelve `none`, `linked`, `moved`, `both` o `busy` |
| `detect_agy_bin()` | Busca el binario `agy` en rutas típicas de Windows, macOS y Linux |
| `default_projects_dirs()` | Carpetas de proyectos por defecto (`~/proyectos`, `~/Projects`, `~/Developer`…) que existan, o la carpeta personal |
| `purge_old_files(directory, prefix, max_age)` | Borra archivos con ese prefijo y antigüedad mayor. No toca nada más |
| `EngineSettings` | Preferencias por motor: `bin`, `default_model`, `default_effort`, `timeout_seconds` (30–7200, por defecto 900), `permission`, `sandbox`, `knowledge_mcp` |
| `LogSettings` | Nivel, categorías (`http`, `agents`, `orchestrator`, `client`), `privacy_mask`, `max_file_mb` (1–50), `backup_count` (1–20), `retention_days` (0–365) |
| `ServerConfig` | Dataclass con todos los ajustes (ver 3.2). `to_public_dict()` omite `api_token` |
| `ConfigManager` | Carga, guarda y actualiza `config.json`. Métodos: `_load`, `_save`, `update(patch)`, `reload()`, `regenerate_token()` |

#### 3.2 Ajustes principales (`ServerConfig`)

| Campo | Por defecto | Efecto |
|---|---|---|
| `api_token` | Generado con `secrets.token_urlsafe(32)` | Token maestro del dueño |
| `host` / `port` | `127.0.0.1` / `8765` | Dirección de escucha |
| `public_url` | vacío | Dirección pública (proxy o túnel); se usa en validación de `Host` y en el QR |
| `default_workdir` | carpeta personal | Carpeta de trabajo por defecto |
| `projects_dirs` | ver `default_projects_dirs` | Carpetas que cuentan como proyectos |
| `allow_remote_terminal` | `False` | Terminal remota (ejecuta comandos en el equipo) |
| `allow_cloud_voice` | `False` | Envía el texto de las respuestas a voces en la nube de Microsoft (REV-013) |
| `sandbox_turns` | `False` | Turnos transaccionales en copia |
| `artifact_kinds` | `["md", "html", "txt"]` | Tipos de archivo que van a la galería |
| `copy_changes` | `"approve"` | `"approve"` (Loro) o `"branch"` (rama Git) |
| `shared_folders` | `[]` | Carpetas donde varios proyectos pueden trabajar a la vez |
| `language` | `"es"` | `es`, `en` o `auto` |
| `backup_every_hours` | `24` | Copias cifradas de las bases; `0` desactiva (máximo 720) |
| `mcp_disabled_tools` | `[]` | Herramientas MCP desactivadas |
| `context_defaults` | `{}` | Qué añade Loro por defecto a un turno (`context_options.py`) |
| `mcp_action_timeout` | `240` | Espera de acciones MCP |
| `update_repository` | vacío | Repositorio de actualizaciones (`updates.py`) |
| `onboarding_completed` | `False` | Primera configuración hecha |
| `tls_mode` | `"off"` | `off`, `self_signed` o `custom` |
| `keep_awake` | `False` | Mantiene el ordenador sin suspenderse por inactividad mientras corre el servidor (§14.4) |
| `behind_proxy` | `False` | Hay un proxy o túnel delante: ninguna petición cuenta como «este equipo» |
| `tls_cert_path` / `tls_key_path` | vacío | Certificado propio (modo `custom`) |
| `notify_webhook_url` | vacío | Aviso al dueño cuando un turno necesita atención |
| `logs` | `LogSettings()` | Ajustes de registro |

#### 3.3 Carga y precedencia

`ConfigManager._load()` aplica esta precedencia para cada valor:

1. Valor en `config.json` (si existe y es un objeto JSON).
2. Variable de entorno `LORO_*` (o `VOXNODE_*`, compatibilidad).
3. Valor por defecto del código.

Antes de todo, lee `.env` en la carpeta de datos y en el directorio actual, con `override=False`: lo ya definido
en el entorno no se sustituye.

Otras reglas de carga:

- Si `config.json` no se puede leer, se copia a `config.json.bad` y se usan valores por defecto (SEC-14).
  Así el siguiente guardado no sobrescribe el archivo sin dejar copia.
- Si falta el token en el archivo y en el entorno, se genera uno nuevo.
- Migración: si el archivo no tiene `engines` o no tiene `api_token`, se guarda de nuevo al cargar.
- Motores: si `engines` no existe, se leen las claves planas antiguas (`agy_bin`, `codex_bin`,
  `claude_permission_mode`, `agy_timeout_seconds`…) y se convierten al formato por motor.
- `permission` de cada motor cae al primer valor del manifiesto del motor si está vacío.
- `tls_mode` se normaliza a minúsculas. Un valor desconocido se trata como `off` en el arranque, y `update()`
  solo acepta `off`, `self_signed` o `custom`.

#### 3.4 Escritura

`ConfigManager.update(patch)` aplica solo las claves reconocidas y valida cada una. Después llama a
`_save`, que usa `atomic_write_text` con modo `0600` (contiene el token). Las claves inválidas se ignoran en
silencio; no hay error de validación.

**Trampa — `update` ignora en silencio:** un valor fuera de rango (p. ej. `port` fuera de 1–65535, `tls_mode`
desconocido o `copy_changes` distinto de `approve`/`branch`) no cambia nada y no informa. Quien llama debe
releer la configuración si necesita confirmar el valor.

**Trampa — `port` sin validar en `_load`:** en el arranque se usa `int(raw.get("port") or ...)` sin rango.
Un valor no numérico en `config.json` hace fallar la carga.

#### 3.5 Carpeta de datos y bloqueo

- Ruta por defecto: `~/Library/Application Support/Loro` (macOS), `%APPDATA%\Loro` (Windows) o
  `~/.config/loro` (Linux). Los nombres antiguos (`VoxNode`, `voxnode`) se migran con `migrate_default_data_dir`
  en el arranque de la bandeja y quedan como enlace simbólico.
- `acquire_data_dir_lock` pone la carpeta en modo `0700` y toma los dos archivos de bloqueo. Dos servidores
  no pueden compartir el mismo estado.
- Los archivos de la carpeta de datos (token, bases de datos, claves y registros) se consideran privados:
  `protected_paths.protect_data_dir` la marca como protegida (§8).

**Quién lo llama:** `cli.py` (paso 8 de §14.1), antes de arrancar el servidor o la bandeja.

---

### 4. `middleware.py`: autenticación, orígenes y límites

**Para qué sirve.** Es un middleware ASGI puro (`BearerAuthMiddleware`) que decide, antes de cualquier ruta,
si una petición HTTP o WebSocket puede pasar. Además aplica cabeceras de seguridad, límites de tamaño de
subida, límite de intentos fallidos y reconexión forzada de sockets y flujos cuando se revoca un dispositivo.

**Archivos.** `middleware.py` (614 líneas). Dependencias: `audit`, `i18n`, `config`, `devices`, `secret_compare`.

#### 4.1 Piezas

| Pieza | Descripción |
|---|---|
| `SESSION_COOKIE_NAME = "loro_session"`, `session_cookie_name(host)` | Cookie de sesión web. Lleva el puerto del servidor en el nombre (`loro_session_8775`) porque el navegador comparte las cookies entre puertos del mismo equipo y, sin él, un servidor de pruebas en `127.0.0.1:8799` y el real se pisaban la sesión. Si el `Host` no trae puerto, el nombre es `loro_session`. Se acepta también `loro_session` sin número y `voxnode_session` (compatibilidad) |
| `WEB_SHELL_PATHS` | `/`, `/app`, `/chat`, `/auth/session`, `/manifest.webmanifest`, `/sw.js`, `/icon-192.png`, `/icon-512.png` más `/static/*`. Son públicas: sirven la página, no datos |
| `CSP` | Content-Security-Policy de las páginas: `default-src 'self'`, sin orígenes de script externos; `frame-src 'self' https: http:` (el explorador de proyectos muestra sitios desplegados); `frame-ancestors 'self'` |
| `SECURITY_HEADERS` | `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` |
| `_behind_proxy` | Variable global fijada en cada petición desde `config.behind_proxy` |
| `is_direct_local_scope(scope)` | Verdadero solo si el par es loopback, no hay cabeceras de proxy y `behind_proxy` está apagado |
| `is_loopback_host_header(scope)` | Protección frente a DNS rebinding: la cabecera `Host` debe ser loopback |
| `origin_allowed(scope, extra_hosts)` | Comprueba `Sec-Fetch-Site` (solo `same-origin` o `none`) y `Origin` frente a `Host`, `X-Forwarded-Host` y el host de `public_url` |
| `host_allowed(scope, cfg_mgr)` | Acepta loopback, IP, nombres `.local/.home/.lan/.internal/.ts.net` y el host de `public_url`. Cualquier otro nombre con punto se rechaza con 421 |
| `limiter_key(ip)` | Para IPv6 cuenta por red de 64 bits (SEC-09): quien tiene un /64 no puede rotar direcciones |
| `_client_ip_from_scope` | Usa cabeceras de proxy solo si el par es loopback (un proxy local); de otro modo, la IP real del par |
| `close_live_connections(subjects, code, reason)` | Cierra WebSockets (código 4401) y termina flujos SSE de los sujetos indicados, o de todos |
| `_limited_receive(receive, limit)` | Corta el cuerpo al superar el límite (sirve también para cuerpos chunked sin longitud declarada) |
| `UPLOAD_BODY_LIMITS` | `/upload` 128 MiB, `/workspace/upload` 512 MiB, comprobados antes de que Starlette copie a disco |
| `_live_sockets`, `_live_streams` | Registros de conexiones abiertas por sujeto (id de dispositivo o `"master"`) |

#### 4.2 Flujo de decisión de `BearerAuthMiddleware.__call__`

```mermaid
flowchart TD
    A[Petición http/ws] --> B{tipo http o websocket?}
    B -- no --> Z[paso directo]
    B -- sí --> C{WS con Origin no permitido?}
    C -- sí --> R403[403 / cierre 4403]
    C -- no --> D{POST /auth/session o /pair?}
    D -- sí --> E[Origen OK + límites por origen y global + tamaño 64 KiB]
    E --> EE[ruta de login]
    D -- no --> F{Web shell, preview, /mcp/call local, o setup local sin escritura?}
    F -- sí --> G[paso sin token]
    F -- no --> H{¿Límite de fallos por origen alcanzado?}
    H -- sí --> R429[429]
    H -- no --> I[Extraer token: Bearer o cookie]
    I --> J{Token = dispositivo activo, sesión o token maestro?}
    J -- no --> K{¿Límite global alcanzado?}
    K -- sí --> R429
    K -- no --> R401[Contar fallo + 401]
    J -- sí --> L{Sin Authorization y no es auth: host y origen válidos?}
    L -- no --> R421[421 / 403]
    L -- sí --> M[Permisos por ámbito: dueño, solo lectura, logs, actualizaciones]
    M --> N{WebSocket?}
    N -- sí --> O[Registrar socket por sujeto]
    N -- no --> P[Límite de subida + _run_revocable]
```

#### 4.3 Reglas de acceso por ámbito

- **Sin token** solo pasan: la web shell (`WEB_SHELL_PATHS`, `/static/`), las vistas previas `/preview/*`
  (que llevan su propio ticket caducable por puerto), `POST /mcp/call` desde el propio equipo (con el
  secreto de turno del proceso MCP de Loro), y las rutas de configuración inicial `/setup`, `/ui`, `/welcome`,
  `/favicon.ico` y `/api/setup/*` **solo** si la petición es local directa y no escribe.
- **Token maestro o dispositivo**: `auth_info = {"device_id": ..., "scope": ...}`. Un dispositivo tiene
  `scope` `full` o `readonly`; el maestro tiene `scope = "master"`.
- **Solo el dueño** (maestro o el propio Mac): `/devices*`, `/api/setup/*` (en escritura), `/pair/code`,
  `/audit`; `/logs/config` y `/logs/clear`; `/updates` y `/mcp/config` en escritura. Un dispositivo emparejado
  recibe 403 "Only the owner…".
- **Solo lectura**: bloquea WebSockets, cualquier escritura (salvo `/auth/logout`), `/terminal*`, `/logs*` y
  `/maintenance/diagnostics*`.
- **Cookies**: una petición autenticada con cookie y sin cabecera `Authorization` debe tener `Host` conocido
  (421 si no) y, si escribe, `Origin` correcto (403 si no). `/auth/session` y `/auth/logout` están exentos.

#### 4.4 Límite de intentos fallidos

- Por clave de límite (IP o red IPv6 /64): máximo **20 fallos en 60 segundos** (`_max_failures`, `_window_seconds`).
- Límite global: **200 fallos en 60 segundos** de todas las direcciones (`_max_global_failures`). Nunca se aplica
  a direcciones loopback.
- En la API general, el middleware aplica el límite por origen **antes de autenticar** y solo consulta el
  global si la autenticación falla. En `POST /auth/session` y `POST /pair` comprueba ambos antes de pasar a la ruta.
- La auditoría registra `access_failed` cuando un origen abre una ventana nueva de fallos (no en cada fallo, para
  que una avalancha no desplace los eventos reales); al llegar a 20 se registra `too_many_failures`, que sí se envía
  por webhook.
- Hay un tope de 10 000 direcciones seguidas; al superarlo se podan las más antiguas.
- `/auth/session` y `/pair` también cuentan como fallo cualquier 400, 401 o 403 de la respuesta (REV-001).

**Trampa — el token maestro también puede quedar limitado:** el límite se aplica antes de comprobar el token.
Un equipo que ha fallado 20 veces (p. ej. con una clave antigua) queda bloqueado 60 segundos aunque después
escriba la clave correcta.

#### 4.5 Límites de tamaño

- `LOGIN_BODY_LIMIT` = 64 KiB para `/auth/session` y `/pair`.
- `UPLOAD_BODY_LIMITS` para `POST /upload` y `POST /workspace/upload` (ver tabla de §4.1). Se comprueba la
  cabecera `Content-Length` y, además, se corta el cuerpo al leerlo, por si es chunked.

#### 4.6 Cabeceras

- Todas las respuestas reciben `SECURITY_HEADERS`.
- Salvo en `/preview/`, se añade la CSP (`CSP`) si la respuesta no trae ya una.
- Los recursos de `/static/` (que no sean de `/vendor/`) reciben `Cache-Control: no-cache` (WEB-21): tras una
  actualización el navegador revalida y no mezcla archivos antiguos con una página nueva.

#### 4.7 Idioma

Cada petición fija el idioma de respuesta (`i18n.set_language`) con esta prioridad: cabecera `X-Loro-Lang`
(o la antigua `X-VoxNode-Lang`), cookie `loro_lang` (o `voxnode_lang`), `Accept-Language`, y por último el
idioma de la configuración.

#### 4.8 Revocación en caliente

- `_run_revocable` ejecuta cada petición como tarea. Si la respuesta es `text/event-stream`, la petición queda
  registrada por sujeto. Revocar un dispositivo (`DELETE /devices/{id}`) o cerrar todas las sesiones
  (`POST /devices/logout-all`) llama a `close_live_connections`, que termina esos flujos y cierra sus sockets.
- Un WebSocket solo se registra después de pasar todas las comprobaciones: un socket rechazado nunca queda
  en la lista.

#### 4.9 Trampas

- `_behind_proxy` es una **variable global de módulo**, escrita en cada petición. Con varias instancias de
  la aplicación en el mismo proceso (pruebas), el valor de una puede afectar a otra.
- El token maestro se compara con `same_secret` (tiempo constante). Los dispositivos se buscan por hash SHA-256
  con `hmac.compare_digest`.
- `WEB_SHELL_PATHS` incluye `/auth/session`, pero esa ruta se trata aparte antes de llegar aquí.
- Un WebSocket sin `Origin` se permite (clientes nativos); solo se rechaza si el `Origin` no coincide.
- El manejo de `_reject` para WebSocket usa códigos de cierre 4401, 4403 y 4429 en vez de HTTP.

---

### 5. `tls.py`: HTTPS autofirmado y materiales TLS

**Para qué sirve.** Decide si el servidor habla HTTPS y con qué certificado. Hay tres modos (`tls_mode`):
`off` (HTTP plano), `self_signed` (certificado propio generado en la carpeta de datos) y `custom` (certificado
y clave que aporta el dueño).

**Archivos.** `tls.py` (305 líneas). Lo usan el arranque del servidor, la bandeja y la pantalla de
emparejamiento (`server_shared.pairing_address`).

#### 5.1 Funciones clave

| Función | Qué hace |
|---|---|
| `normalize_tls_mode(raw)` | Valor válido o `off` |
| `_collect_san_entries(public_url)` | Nombres DNS: `localhost` y el nombre del equipo. IP: `127.0.0.1`, `::1`, IP LAN detectada (conexión UDP de prueba a 8.8.8.8, sin enviar datos) y el host de `public_url` |
| `compute_cert_sha256(cert_path)` | SHA-256 en hexadecimal del DER del certificado. Con `cryptography` o, si no está, decodificando el PEM en base64 a mano |
| `_generate_with_cryptography(...)` | RSA 2048, validez 3650 días, SAN con DNS e IP, `BasicConstraints ca=False`. La clave se escribe con `_write_private` (modo 0600 desde la creación) |
| `_generate_with_openssl(...)` | Plan B: `openssl req -x509 -newkey rsa:2048 -nodes -days 3650` con `-addext subjectAltName=…` |
| `_usable_pair(cert, key)` | Carga la pareja con `ssl`, comprueba que coincide y que no caduca en 30 días |
| `_adopt_legacy_cert(...)` | Renombra `voxnode-selfsigned.*` a `loro-selfsigned.*` (los teléfonos ya fijaban ese certificado) |
| `ensure_self_signed_cert(data_dir, public_url)` | Devuelve `(cert, key, sha256)`. **Solo regenera si el par no sirve**; cambiar la IP o el nombre no obliga a regenerar |
| `resolve_tls_materials(...)` | Devuelve `(ssl_certfile, ssl_keyfile, sha256)` para uvicorn. En `custom` sin archivos válidos, vuelve a HTTP con un aviso |
| `listen_host(host, tls_mode, certfile)` | Si TLS está activado pero no hay certificado y el host no es loopback, **escucha solo en 127.0.0.1** y lo recuerda en `fallback_host()` |

#### 5.2 Ubicación de los archivos

- Autofirmado: `data_dir/certs/loro-selfsigned.crt`, `loro-selfsigned.key` y la marca de nombres
  `loro-selfsigned.san` (lista de nombres e IP con los que se generó).
- Tailscale (ver §6): `data_dir/tls/tailscale.crt` y `tailscale.key`.

#### 5.3 Decisiones de diseño que hay que conocer

- **El certificado autofirmado se fija en el teléfono.** La app Android comprueba la huella
  (`cert_sha256`) que va en el código QR, no el nombre. Por eso no se regenera cuando cambia la IP: se
  rompería el emparejamiento de todos los teléfonos.
- **Si TLS está activo, nunca se escucha en la red sin certificado.** `listen_host` lo impide: sin certificado,
  el servidor solo atiende a 127.0.0.1 y lo deja escrito en el registro, la configuración y la bandeja.
- La clave privada se crea siempre con permisos 0600 (`O_EXCL`), para que no haya un instante en el que otro
  usuario local pueda leerla.

#### 5.4 Trampas

- `compute_cert_sha256` depende de que el certificado esté en PEM. Un certificado DER no se lee.
- `_usable_pair` solo mira la fecha de caducidad si `cryptography` está instalado; sin ella, un certificado
  caducado se acepta.
- `_collect_san_entries` tiene la IP LAN de la interfaz de salida, que puede cambiar: el certificado no se
  regenera, pero tampoco se añade la IP nueva. Un cliente que valide el nombre (no la huella) fallará con la
  IP nueva.
- `resolve_tls_materials` captura cualquier excepción de `ensure_self_signed_cert` y devuelve `None`; el
  servidor arranca en HTTP con solo un error en el registro. `listen_host` cubre el caso de red, no este.
- `_fallback_host` es una variable global de módulo. Tras un cambio de configuración hay que reiniciar para
  que se aplique.

---

### 6. `tailscale.py`: acceso directo por Tailscale y certificado Let's Encrypt (DNS-01)

**Para qué sirve.** Permite llegar al servidor desde fuera de la red local a través de Tailscale, con un
nombre DNS de la red privada y un certificado público de Let's Encrypt emitido por Tailscale (DNS-01). Todo
es opcional: sin Tailscale en marcha, cada función lo dice y nada más cambia.

**Archivos.** `tailscale.py` (67 líneas). Lo usan `routes/auth.py` (`pair/code` con `via: "tailscale"`),
`routes/setup.py` (`/api/setup/tailscale*`) y el arranque del servidor (`renew_certificate`).

#### 6.1 Funciones

| Función | Qué hace |
|---|---|
| `_binary()` | `tailscale` del PATH o `/Applications/Tailscale.app/Contents/MacOS/Tailscale` |
| `dns_name()` | Ejecuta `tailscale status --json` (5 s de tiempo máximo). Devuelve el `DNSName` del equipo sin el punto final, o `""` si no está en estado `Running` |
| `answers(host, port)` | Prueba de conexión TCP (3 s) para comprobar que el servidor responde por ese nombre |
| `certificate_paths(data_dir)` | `data_dir/tls/tailscale.crt` y `.key` |
| `fetch_certificate(data_dir, name)` | Ejecuta `tailscale cert --cert-file … --key-file … <nombre>` (90 s). Crea la carpeta con modo 0700. Lanza `RuntimeError` con el texto que devuelve Tailscale |

#### 6.2 Flujo del certificado

```mermaid
sequenceDiagram
    participant Dueño
    participant Setup as routes/setup.py
    participant TS as tailscale.py
    participant CLI as tailscale CLI
    participant Srv as lifespan (renew_certificate)
    Dueño->>Setup: POST /api/setup/tailscale/certificate
    Setup->>TS: dns_name()
    TS->>CLI: status --json
    Setup->>TS: fetch_certificate(data_dir, nombre)
    TS->>CLI: cert --cert-file ... --key-file ... nombre
    CLI-->>TS: certificado Let's Encrypt (DNS-01 lo gestiona Tailscale)
    Note over Srv: cada 24 h, si tls_cert_path apunta a tailscale.crt
    Srv->>TS: fetch_certificate(...) (renovación)
    Note over Srv: el certificado nuevo se usa en el siguiente arranque
```

Puntos concretos:

- El desafío DNS-01 lo hace Tailscale; Loro no contacta con Let's Encrypt ni maneja registros DNS.
- Let's Encrypt emite certificados de 90 días. La tarea `renew_certificate` pide uno nuevo cada 24 h
  mientras la configuración apunte a `tailscale.crt`. **El certificado renovado no se carga en caliente:** se
  aplica en el siguiente arranque.
- `POST /pair/code` con `via: "tailscale"` construye la dirección del QR con el nombre de Tailscale y el puerto
  del servidor. Antes comprueba que el servidor responde por ese nombre; si no, responde **409**.

#### 6.3 Trampas

- `dns_name()` devuelve `""` en cualquier error (binario ausente, JSON inválido, tiempo agotado). El llamador
  debe tratar `""` como «no disponible», no como nombre válido.
- `fetch_certificate` no valida que el nombre sea el de este equipo: pasa lo que reciba. Quien llama lo obtiene
  de `dns_name()`.
- En `renew_certificate` el bucle se detiene solo si `tls_cert_path` deja de ser el de Tailscale; no comprueba
  la caducidad. Renueva cada día sin mirar la fecha.
- En macOS, la CLI puede no estar en el PATH de un proceso de fondo; el respaldo es la ruta del `.app`.

---

### 7. Autenticación y emparejamiento

Esta sección cubre cómo se entra en Loro y cómo se dan de alta los dispositivos: el token maestro, las sesiones
web, los dispositivos emparejados con su propio token y los códigos de emparejamiento de un solo uso.

**Archivos.** `routes/auth.py`, `devices.py`, `secret_compare.py`, `request_body.py` (validación de cuerpos
con `json_model`), `schemas.py` (`AuthSessionReq`, `PairRequest`, `RenameDeviceRequest`), `server_shared.py`
(`pairing_address`, `_make_qr_data_uri`). Y `SECURITY.md` en la raíz del repositorio (resumen en §7.7).

#### 7.1 Tipos de credencial

| Credencial | Quién la tiene | Cómo se usa | Dónde se guarda |
|---|---|---|---|
| **Token maestro** (`api_token`) | El dueño | `Authorization: Bearer` o login web | `config.json` (0600). Lo regenera `POST /api/setup/token/regenerate` |
| **Token de dispositivo** | Cada teléfono o cliente emparejado | `Authorization: Bearer` | `devices.json`, solo su **hash SHA-256** |
| **Sesión web** (`loro_session`) | Un navegador que hizo login | Cookie `HttpOnly`, `SameSite=Strict` | `devices.json` (hash del id de sesión), 30 días |
| **Código de emparejamiento** | El dueño, para un dispositivo nuevo | Una vez, `POST /pair` | Solo en memoria, 120 s |
| **Ticket local** | La bandeja o la consola del Mac | Una vez, en `POST /auth/session` | Solo en memoria, 600 s |

#### 7.2 `devices.py`: `DeviceStore`

`DeviceStore(path)` guarda en `devices.json` (0600) dos listas: `devices` y `sessions`.

| Método | Qué hace |
|---|---|
| `create_pairing_code(scope, name_hint)` | Código de 8 caracteres hexadecimales (`token_hex(4)`), en mayúsculas. Caduca en 120 s. Como mucho 5 pendientes |
| `pairing_code_for_setup(scope, min_seconds=30)` | Reutiliza un código vigente que tenga al menos 30 s, para que recargar la página no cree códigos nuevos |
| `exchange_pairing_code(code, name, ip)` | Busca el código con comparación en tiempo constante. **Lo consume** (y borra los demás pendientes). Crea un dispositivo con token de 32 bytes aleatorios; guarda solo el hash. Devuelve `{device_id, name, scope, token}` |
| `authenticate_token(raw, ip)` | Busca el dispositivo por hash. Actualiza `last_used_at` y `last_ip` como mucho una vez por minuto, o si cambia la IP |
| `create_session(subject_id, scope)` | Genera un id de sesión de 32 bytes, guarda su hash con caducidad de 30 días |
| `authenticate_session(sid)` | Valida la sesión. Si el sujeto no es `master` y su dispositivo ya no existe, la sesión no vale. Renueva la caducidad como mucho cada hora (caducidad deslizante) |
| `revoke_session(sid)`, `revoke_sessions_of(subject)` | Borra sesiones |
| `revoke_device(id)`, `revoke_all_sessions()` | Revocación (ver §7.4) |
| `acknowledge(id)`, `rename_device(id, name)`, `list_devices()` | Gestión de la lista |

Constantes: `PAIRING_TTL_SECONDS = 120`, `MAX_PAIRING_CODES = 5`, `TOUCH_INTERVAL_SECONDS = 60`,
`SESSION_TTL_SECONDS = 30 días`, `SESSION_REFRESH_AFTER_SECONDS = 3600`, `VALID_SCOPES = {full, readonly}`,
`LOCAL_TICKET_TTL_SECONDS = 600`.

**Protección de lectura.** Si `devices.json` existe pero no se puede leer (`StoreUnreadable`), la tienda marca
`_unreadable`: nadie entra con ese archivo y **no se guarda nada encima**, para no perder los dispositivos
emparejados. Cada escritura lo comprueba.

**Tickets locales.** `create_local_ticket()` genera un ticket de un solo uso en memoria (guarda su hash). Lo
crean la bandeja y la consola. `consume_local_ticket` lo gasta al primer uso.

#### 7.3 Emparejar un teléfono (flujo)

```mermaid
sequenceDiagram
    participant Dueño as Dueño (web o bandeja)
    participant Srv as routes/auth.py
    participant Dev as devices.py
    participant Tel as App Android
    Dueño->>Srv: POST /api/setup/pair-code {scope, name_hint, via?}
    Srv->>Dev: create_pairing_code(scope, name_hint)
    Srv-->>Dueño: código + QR (JSON: name, url, code, cert_sha256 si self_signed)
    Dueño->>Tel: escanea el QR
    Tel->>Srv: POST /pair {code, name}
    Srv->>Dev: exchange_pairing_code(code, name, ip)
    Dev-->>Srv: {device_id, token, scope}
    Srv-->>Tel: token (solo una vez)
    Note over Tel: guarda el token y comprueba cert_sha256 en cada conexión
```

- `POST /pair` consume el código **y vacía todos los demás pendientes** (`self._pairing_codes.clear()`).
- Un código caducado, o uno que no existe, devuelve 401. Eso cuenta como intento fallido (§4.4).
- El evento `device_paired` se audita y se envía por webhook.
- Un dispositivo nuevo queda con `acknowledged: false`. Los clientes muestran una alerta hasta que el dueño
  pulsa «es mío» (`POST /notices/new-device/{id}/ack`).

#### 7.4 Revocar

- `DELETE /devices/{id}`: revoca el dispositivo, lo quita de `devices`, **desactiva sus programaciones**
  (`schedules.disable_of`) y cierra sus sockets y flujos (`close_live_connections([id])`). Solo el dueño puede
  hacerlo.
- `POST /devices/logout-all`: borra todas las sesiones web y cierra todas las conexiones vivas.
- Un dispositivo revocado no puede autenticarse con su token (ya no está en la lista) ni con su sesión (el
  middleware comprueba que el sujeto sigue activo).

#### 7.5 Login web: `POST /auth/session`

1. Si la petición es local directa y el token es un ticket local válido, se usa el token maestro.
2. Busca el token como dispositivo; si no es, compara con el token maestro (`same_secret`).
3. Crea sesión (`master` o el id del dispositivo) y devuelve `{ok: true}` con la cookie `loro_session`
   (`HttpOnly`, `SameSite=Strict`, `Secure` si la petición es HTTPS, caduca con la sesión del servidor).
4. Token inválido: 401 `Invalid token`. Cuenta como fallo.

`POST /auth/logout` revoca la sesión de la cookie y borra las dos cookies (nueva y antigua).

#### 7.6 Endpoints de autenticación y dispositivos

| Método | Ruta (alias) | Quién | Qué hace |
|---|---|---|---|
| POST | `/auth/session` | cualquiera (con límite) | Login web con token maestro, dispositivo o ticket local. Pone cookie |
| POST | `/auth/logout` | con cookie | Cierra la sesión web |
| POST | `/pair/code`, `/api/setup/pair-code` | dueño | Crea código de emparejamiento (`scope`, `name_hint`, `via: "tailscale"`). Devuelve código, `pairing` y QR |
| POST | `/pair` | cualquiera (con límite) | Canjea código por token de dispositivo |
| POST | `/notices/new-device/{device_id}/ack` | autenticado | «Es mío»: quita la alerta del dispositivo nuevo |
| GET | `/devices`, `/api/setup/devices` | dueño | Lista dispositivos (sin hashes) |
| PATCH | `/devices/{id}`, `/api/setup/devices/{id}` | dueño | Renombra |
| DELETE | `/devices/{id}`, `/api/setup/devices/{id}` | dueño | Revoca |
| POST | `/devices/logout-all`, `/api/setup/devices/logout-all` | dueño | Cierra todas las sesiones web |

El token maestro se regenera con `POST /api/setup/token/regenerate` (`routes/setup.py`, ~línea 380). Hace lo siguiente:

1. Registra `token_regenerated` en la auditoría (con alerta por webhook).
2. `cfg_mgr.regenerate_token()`: token nuevo de 32 bytes, guardado en `config.json`.
3. `revoke_sessions_of("master")`: las cookies del token anterior dejan de valer.
4. **Por defecto** (salvo que el cuerpo traiga `"expel_devices": false`): `revoke_all_devices()` expulsa a **todos** los dispositivos emparejados y `schedules.disable_of(None)` desactiva todas las programaciones.
5. `close_live_connections(None)` cierra todas las conexiones vivas; con `expel_devices: false` solo cierra las del maestro.

Es decir: regenerar la clave equivale, por defecto, a volver a emparejar todos los teléfonos.

#### 7.7 Lo que dice `SECURITY.md` (raíz del repositorio)

El documento público fija el modelo de confianza que este capítulo implementa:

- **Regla principal:** quien tiene acceso completo puede pedir a un agente que lea, cambie, borre o ejecute
  cosas con los permisos del usuario del equipo. La clave y los dispositivos emparejados equivalen al acceso al
  propio ordenador.
- **Roles:** dueño (todo, incluido emparejar, revocar, ajustes, registro y secretos); dispositivo completo
  (conversar y usar proyectos, sin ajustes ni emparejar; la terminal remota está apagada salvo que se active);
  dispositivo de solo lectura.
- **Procesos locales:** otro proceso del mismo usuario que lea `config.json` obtiene la clave. Loro no protege
  frente a eso. Sin la clave solo puede leer parte de `/api/setup/*`.
- **Conexión:** directa, sin servidores intermedios de Loro. Con certificado propio, la app fija la huella. HTTP
  sin cifrar solo en este equipo, la red local o Tailscale. Con proxy o túnel hay que activar «Detrás de un
  proxy o un túnel»; si no, el tráfico parece local y salta las claves (ver `behind_proxy` en §3 y §4).
- **Datos:** las copias programadas van cifradas con AES-256-GCM y la clave (`backup.key`) está en la carpeta de
  datos. Las bases en uso y las copias previas a una migración no van cifradas. Los secretos por proyecto
  (`project_secrets.json`) son legibles por el usuario y se entregan al agente como variables de entorno.
- **Conectores propios:** un archivo de la carpeta `connectors` se ejecuta dentro del servidor con tus
  permisos. Un agente que pueda escribir allí podría instalar uno.
- **Avisos:** el registro de seguridad anota accesos, fallos, emparejamientos y cambios sensibles; el aviso de
  rutas sensibles es una pista, no una barrera.
- **Si algo va mal:** revocar el dispositivo o regenerar la clave, revisar el registro y cambiar los secretos
  que el agente pudiera leer.

#### 7.8 Trampas

- Comparar tokens: los dispositivos se buscan por hash con `hmac.compare_digest`; el maestro con `same_secret`.
  No mezclar las dos comparaciones.
- `exchange_pairing_code` es síncrono y toma `self._lock`. Un `/pair` lento bloquea a los demás llamadores
  de la tienda.
- Un código de emparejamiento sirve una sola vez, pero se puede generar hasta 5 a la vez; cada apertura de
  la página de ajustes reutiliza el vigente.
- `AuthSessionReq` y `PairRequest` validan el cuerpo con Pydantic; un cuerpo roto cuenta como fallo de
  autenticación (REV-001).

---

### 8. Protección de rutas, salida y auditoría

#### 8.1 `secret_compare.py`

Una sola función, `same_secret(known, given)`, con `hmac.compare_digest` sobre bytes UTF-8 (con
`surrogatepass`). Existe porque `compare_digest` lanza `TypeError` con texto no ASCII, y una cabecera puede
llevar latin-1 (`Authorization: Bearer é`). Así, ese caso es un mismatch normal y no un 500.

#### 8.2 `protected_paths.py`: lugares que Loro nunca entrega

Protege contra que un agente, bajo una inyección de instrucciones, adjunte credenciales al chat con
`[[SEND_FILE:…]]`.

- Lista relativa a la carpeta personal (`_HOME_PROTECTED`): `.ssh`, `.aws`, `.gnupg`, `.kube`, `.azure`,
  `.docker`, `.config/gcloud`, `.config/gh`, `.netrc`, `.npmrc`, `.pypirc`, `.git-credentials`, tokens de
  CLI de motores (`.codex/auth.json`, `.claude/.credentials.json`, `.gemini/oauth_creds.json`…), `Library/Keychains`,
  archivos de inicio de shell (`.zshrc`, `.bashrc`, `.profile`…), `.claude.json`, `.env`, `.pgpass`,
  `.my.cnf`, `.vault-token`, `.m2/settings.xml`, tokens de Hugging Face, `Library/Messages` y `Library/Cookies`.
- `protect(path)` añade rutas (la carpeta de datos). `allow(path)` crea excepciones.
- `protect_data_dir(data_dir)` protege la carpeta de datos, **salvo** `worktrees`, `sandbox_worktrees`,
  `skills` y `copies`, donde los agentes trabajan.
- `is_protected(path)` resuelve enlaces simbólicos y compara por partes, sin distinguir mayúsculas
  (macOS abre `~/.SSH` como `~/.ssh`).

**Trampa:** la comparación no distingue mayúsculas en ningún sistema. En Linux, que sea sensible a mayúsculas
solo protege de más, lo que es el lado seguro.

#### 8.3 `project_access.py`: qué carpetas puede usar una petición

`ProjectAccess` decide si una carpeta es un proyecto abierto por el dueño.

- `ensure_registered(directory)`: rechaza carpetas protegidas (403), la carpeta personal o cualquier carpeta
  por encima de ella (403) y las que no están registradas (403, «Open the project before accessing its files»).
  Son válidas las carpetas registradas (`workdir`, `default_workdir`, `recent_workdirs`), las que cuelgan de
  `projects_dirs` y las de trabajo de Loro (`worktrees/`, `copies/`).
- `ensure_agent_folder(directory)`: para agentes. Es más laxa solo para la carpeta por defecto, que puede ser la
  personal. Resto de casos: igual que `ensure_registered`.
- `opened_roots()`: lista de proyectos abiertos, sin la carpeta personal.
- `workspace_root(project)`: resuelve la raíz del proyecto y devuelve 404 si no es una carpeta.
- `workspace_call(operation, ...)`: ejecuta una operación del espacio de trabajo en un hilo y traduce sus
  excepciones (`WorkspaceForbidden` → 403, `WorkspaceConflict` → 409, `WorkspaceTooLarge` → 413,
  `FileNotFoundError` → 404, `FileExistsError` → 409, `ValueError` → 400, `OSError` → 400 genérico).

**Trampa:** `ensure_registered` compara con `Path.home().resolve().is_relative_to(root)`. Si `root` es la carpeta
personal o cualquier antecesor, se rechaza; por eso el proyecto nunca puede ser `~`.

#### 8.4 `output_guard.py`: avisos por rutas sensibles en la respuesta

Es un aviso, no una barrera. Busca en la respuesta del agente rutas `file://…`, `~/…` o `/Users/…/.…` que
apunten a lugares protegidos y que el dueño no haya mencionado en su petición (el nombre del archivo no aparece
en el texto). Devuelve hasta 5 rutas y un texto de advertencia («⚠️ Loro notice: …»). El motivo es que las
instrucciones escondidas en un archivo o una web suelen terminar en una de esas rutas.

**Trampa:** la comprobación usa solo el **nombre** del archivo como prueba de que el dueño lo pidió. Si el
dueño menciona `id_rsa` en otra palabra, la advertencia no se lanza.

#### 8.5 `audit.py`: registro de seguridad

- Archivo `data_dir/audit.jsonl` (permisos 0600), que se rota a `audit.old.jsonl` al superar **512 000 bytes**.
- Cada entrada: `at` (ISO UTC), `kind`, `detail` (máximo 200 caracteres), `ip` y `alert` (si el tipo es de alerta).
- `record(kind, detail, ip)` escribe; si el tipo está en `ALERTS` y hay webhook configurado, envía el aviso con
  `notify_webhook.send` en segundo plano (sin bloquear).
- Tipos con alerta: `device_paired`, `token_regenerated`, `remote_terminal_enabled`, `too_many_failures`,
  `sensitive_output`.
- Otros tipos que se registran (de los puntos vistos): `access_failed`, `web_login`, `web_logout`,
  `device_revoked`, `sessions_closed`.
- `recent(limit=100)` lee el archivo actual y, si hace falta, el rotado, del más nuevo al más antiguo.
- `GET /audit` (en `routes/setup.py`) lo expone al dueño.

**Trampa:** `record` escribe **sin esperar** al aviso del webhook y sin reintentos. Si no hay bucle de eventos
en marcha (`RuntimeError`), el aviso se omite sin registrarlo.

---

### 9. Índice de endpoints de §2 a §9

Los endpoints de §10 a §14 están en la tabla de cada sección.

| Método | Ruta | Capítulo | Qué hace |
|---|---|---|---|
| POST | `/auth/session` | §7.5 | Login web |
| POST | `/auth/logout` | §7.5 | Cierra sesión web |
| POST | `/pair/code` · `/api/setup/pair-code` | §7.3 | Crea código de emparejamiento |
| POST | `/pair` | §7.3 | Canjea código por token de dispositivo |
| POST | `/notices/new-device/{id}/ack` | §7.6 | Acepta un dispositivo nuevo |
| GET | `/devices` · `/api/setup/devices` | §7.6 | Lista dispositivos |
| PATCH | `/devices/{id}` · `/api/setup/devices/{id}` | §7.6 | Renombra dispositivo |
| DELETE | `/devices/{id}` · `/api/setup/devices/{id}` | §7.4 | Revoca dispositivo |
| POST | `/devices/logout-all` · `/api/setup/devices/logout-all` | §7.4 | Cierra todas las sesiones web |
| GET | `/audit` | §8.5 | Registro de seguridad |

Las rutas de `routes/setup.py` (configuración, certificado, Tailscale, registros, reinicio y token) tienen su
se describen en §14 cuando afectan al arranque o al mantenimiento; aquí solo se mencionan cuando el núcleo las usa.

---

---

### 10. Sesiones y ejecuciones

Esta sección cubre cómo se reserva un turno, cómo corre sin depender de la conexión del cliente, cómo se
guarda lo que pasó si el servidor se reinicia y cómo se detiene. Los archivos son `session_store.py`,
`run_slots.py`, `run_service.py`, `live_run.py`, `run_journal.py`, `abandoned_runs.py` y `sends.py`.
El núcleo del turno (`turn_pipeline.py`, adaptadores) tiene su propio capítulo.

#### 10.1 Mapa de piezas

```mermaid
flowchart TD
    REQ[Petición: WS /ws/chat, POST /chat/stream, cola] --> RS[RunService.reserve_slot]
    RS -->|hueco libre| SL[RunSlot en RunSlots]
    RS -->|proyecto ocupado| BUSY[Error busy / refusal_of]
    SL --> LR[LiveRun: tarea propia que consume el generador]
    LR --> EV[(Eventos numerados con seq)]
    EV -->|follow after_seq| CL1[WebSocket / SSE de clientes]
    SL --> TJ[TrackedRun → RunJournal runs.sqlite3]
    SL --> SV[SessionView: copia de state.json]
    SV -->|save si sigues en ese chat| SS[(state.json)]
    LR -->|fin| REL[release + turn_ended en la cola + ENDED]
```

#### 10.2 `session_store.py`: la sesión compartida (`state.json`)

**Para qué sirve.** `state.json` guarda el estado que comparten todos los dispositivos y pestañas: motor,
modelo, modo, esfuerzo, carpeta de trabajo, conversación abierta, carpetas recientes, títulos, fijadas,
archivadas y las elecciones de modelo por conversación.

| Pieza | Detalle |
|---|---|
| `SessionStore.lock` | `asyncio.Lock`. Toda lectura o escritura de la sesión desde una ruta va bajo `async with state_lock` |
| `load()` | Valores por defecto (`engine: agy`, `mode: auto`, `effort: medium`, `workdir`, `turns: 0`…) más lo guardado. Devuelve una copia profunda |
| Caché | Guarda el objeto analizado en forma `marshal` y solo vuelve a leer el archivo si cambia su firma (`st_ino`, `st_mtime_ns`, `st_size`) (C-19/REV-018) |
| `save(state)` | Invalida la caché, escribe con `atomic_write_text` (sin modo especial, 0644 por defecto) |
| `remember_engine_conversation`, `remember_conversation_choice` | Recuerdan la carpeta, modelo y esfuerzo de cada conversación |
| `add_recent_workdir` | Lista de hasta 12 carpetas recientes; también avisa a `ProjectUse` |
| `forget_conversation(state, cid)` | Quita de la sesión todo lo de una conversación borrada (REV-034) |

**Trampa — escritura sin `mode: 0600`.** `state.json` no contiene el token, pero sí rutas y títulos. Se escribe
con los permisos por defecto del umask, a diferencia de `config.json` y `devices.json`.

**Trampa — modo `accept-edits` en OpenCode.** Al cargar, si el motor es `opencode` y el modo es `accept-edits`,
pasa a `plan` sin avisar.

#### 10.3 `run_slots.py`: qué turnos están corriendo

**Regla central.** Un turno ocupa una «ranura» de su carpeta de proyecto. Dos turnos no escriben en la misma
carpeta a la vez, salvo que el dueño haya compartido esa carpeta (`shared_folders`, y nunca con
`sandbox_turns`). Un proyecto y sus subcarpetas o carpetas padre cuentan como el mismo (`same_project`), excepto
la carpeta personal y la raíz del disco, que solo chocan consigo mismas.

| Clase / función | Qué hace |
|---|---|
| `SessionView` | Copia de la sesión tomada al empezar el turno. Al guardar, solo traslada a la sesión compartida las claves de `SESSION_KEYS` (`model`, `mode`, `effort`, `workdir`, `conversation_id`, `turns`, `total_tokens`) **y solo si el usuario sigue en esa misma conversación y carpeta** (`still_here`). Un turno que nadie mira (`detached`) nunca mueve la sesión |
| `RunSlot` | Ranura de un turno: `id`, `project`, `origin` (la carpeta que abrió el usuario), `copy` (copia de trabajo si la hay), `engine`, `conversation_id`, `runtime`, `direct` (turno de chat), `read_only` (modo plan junto a otro turno), `children` (delegaciones paralelas), `cancel_event` y `live` |
| `RunSlots.reserve(...)` | Comprueba y añade la ranura **sin ningún `await` entre medias**: dos peticiones no pueden tomar el mismo proyecto. Devuelve `None` si hay bloqueo o si hay mantenimiento en curso (`maintenance`) |
| `RunSlots.blockers(project, cid)` | Todos los turnos que impiden empezar: el de la misma conversación y los que ocupan la carpeta. Los de solo lectura no bloquean (C-32) |
| `RunSlots.pick(...)`, `of_conversation`, `new_in` | Localizan el turno que pide un cliente: por conversación, por carpeta (conversación nueva sin nombre) o el más reciente |
| `RunSlots.maintenance` | `asyncio.Lock`. Lo toma el servidor al reemplazar un CLI o cambiar de rama: no empieza ningún turno mientras |
| `CURRENT_SLOT` | `ContextVar` con la ranura del turno en curso, para que el código del turno la encuentre sin pasarla |
| `folder_key(path)` | Ruta absoluta resuelta, o `""` |

**Trampa — `SessionView.save` requiere el candado de sesión.** Su comentario lo dice: se llama con
`state_lock` tomado. Si una ruta nueva lo llama sin él, se pierde una escritura.

**Trampa — `reserve` con `read_only`.** Un turno de solo lectura comparte carpeta, pero no puede haber dos
turnos de solo lectura nuevos sin nombre en el mismo proyecto (no se distinguirían). Esa restricción es
específica de este caso.

#### 10.4 `run_service.py`: reservar, lanzar, seguir y detener

**Para qué sirve.** Es la capa de servicio que usan las rutas de chat, la cola, los relevos y el orquestador.
No ejecuta el agente: lo lanza a través de `TurnPipeline` y lo envuelve en un `LiveRun`.

**Archivo.** `run_service.py` (551 líneas). Constructor `RunService(...)` con las dependencias.

##### Reservar (`reserve_slot`)

1. Toma `session_update_lock` y `session.lock` y copia el estado.
2. Si se cambia de motor (`switch_engine`), reinicia conversación, turnos y tokens de la sesión.
3. Determina la carpeta (`project` o `workdir` o la sesión) y la conversación (`conversation_id`; vacío = nueva).
4. Si la conversación ya tiene **copia de trabajo** (`copies.of_conversation`), el turno corre en esa copia.
5. Si `sandbox_turns` está activo, el turno no es de plan y el motor puede continuar en otra carpeta, se crea
   una copia nueva (`turn_copies.new_copy`).
6. `take(...)` intenta reservar la ranura hasta 40 veces con 50 ms de espera **solo si el bloqueador ya se está
   deteniendo** (enviar justo después de Parar).
7. Si el proyecto está ocupado y la petición admite copia (`allow_copy`) y es conversación nueva, la
   **copia automática** (CONV-06): el mensaje arranca en una copia en vez de esperar.
8. Si el proyecto sigue ocupado y el motor puede solo leer (`read_only_mode`), arranca **en modo plan** como
   turno de solo lectura (`read_only_when_busy`, C-32).
9. Una conversación sin id que aún no ha nacido no puede tener otro turno a la vez (`unnamed`).

##### Cola y reserva de mensajes encolados

- `reserve_queued(item)`: para `engine == "orchestrator"` devuelve `True` o `None` sin reservar (el turno del
  orquestador se reserva al empezar). Para el resto, llama a `reserve_slot(..., switch_engine=True)`.
- `queue_blockers(item)`: un mensaje para una orquestación solo espera a su propio turno (C-105).
- `blocker_kind` y `blocker_reason` alimentan la explicación que ve el usuario en la cola (UX-12).
- `cancel_blocker(item)` detiene a todos los bloqueadores, no solo al primero (C-32).

##### Lanzar y seguir

- `launch(slot, events, label, refusal)` crea un `LiveRun` sobre `_slot_events(...)` y lo asigna a `slot.live`.
- `_slot_events` es el envoltorio de todos los turnos. Aplica, en este orden: ocultación de secretos de proyecto
  (`project_secrets.hide`, y `SplitSecretGuard` para secretos partidos entre dos trozos de texto), registro de
  `init` y `done` (la conversación se nombra solo al final, C-97), aviso de rutas sensibles
  (`output_guard`), auditoría (`audit_event`), webhook, guardado de artefactos y documentos nuevos
  (`_keep_new_documents`) y, al final (`finally`): libera la ranura, cierra la copia, avisa al tablero,
  llama a `prompt_queue.turn_ended(...)` y guarda el resultado en `ended` (últimos 20, C-59).
- Si la ranura es `None`, el evento que sale es `{"type": "error", "error_kind": "busy", ...}` con el texto de
  `BUSY_MESSAGE`.

##### Parar

- `cancel_run(slot)`: activa `cancel_event` (una orquestación deja de delegar), y detiene los procesos de
  `runtimes()` (el principal y sus hijos) con `cancel_runtime_proc`.
- `cancel_chat(conversation_id, workdir)`: sin conversación ni carpeta **no hace nada** (REV-062: adivinar desde la
  sesión podría parar el chat de otro dispositivo).
- `abandon_run(slot)`: para turnos atascados esperando un permiso; los guarda en `abandoned-runs.json` y avisa
  por webhook (AVI-08).

**Trampa — eventos `error` en el turno.** `_with_error_kind` marca como `error_kind: "auth"` los errores de
inicio de sesión, para que la tarjeta explique cómo arreglarlo (UX-3).

**Trampa — orden del `finally`.** Se libera la ranura **antes** de avisar a la cola (`turn_ended`). Así, cuando la
cola reintenta, el proyecto ya está libre.

#### 10.5 `live_run.py`: el turno no depende del cliente

**Por qué existe.** Los teléfonos cortan la conexión a menudo. Si el generador del agente se consumiera
directamente desde la respuesta WebSocket/SSE, una desconexión lo cerraría a mitad del turno. `LiveRun` ejecuta
el generador en su propia tarea (`_drive`) y deja que cualquier número de oyentes lo sigan. Un oyente que se
va no detiene nada.

| Elemento | Detalle |
|---|---|
| `_events` y `seq` | Cada evento recibe un número `seq` creciente. Los clientes se reconectan dando su último `seq` (`after_seq`) |
| `follow(after_seq)` | Generador de eventos con `seq > after_seq` hasta que el turno termina. Aplica `with_tool_label` |
| `_follow` | Usa `bisect` sobre `seq`; por eso la compactación no rompe los cursores |
| `compact_events` | Con más de `MAX_RUN_EVENTS` (4000) une deltas de texto consecutivos guardando sus trozos (`_parts`); después descarta pasos de estado (`status`) antiguos. **Nunca descarta texto, permisos ni el evento final** |
| `_unseen` | Recorta de un evento unido el texto que el oyente ya recibió |
| `push(event)` | Añade un evento fuera de banda mientras el turno está activo (p. ej., progreso de MCP) |
| `_watch` | Cada `WATCHDOG_INTERVAL` (15 s) registra los turnos sin oyentes. Si el último evento es `permission_request` durante más de **180 s** sin oyentes, cancela el turno (`abandon_if_stuck`). Los permisos de ejecutores (`agent_role == "executor"`) no se cancelan así (72) |
| `keep_awake()` | Mientras corre el turno en macOS, lanza `caffeinate -i -w <pid>` para que no entre en reposo |
| `pending_kind(permission_id, questions)` | `permission`, `question` o `none` |

**Trampa — el número de evento no es una posición.** Al compactar, la lista cambia de tamaño. Por eso hay que
usar `seq` y no el índice. Un cliente que guarde el índice perderá eventos.

**Trampa — `_running`.** Un conjunto de tareas a nivel de módulo guarda referencias fuertes; sin él, el
recolector podría eliminar un turno a mitad.

#### 10.6 `run_journal.py`: diario durable de turnos (`runs.sqlite3`)

**Para qué sirve.** Cada turno se escribe **antes** de que arranque el CLI y se cierra al terminar. Si el
servidor se cae, al volver se sabe qué turnos quedaron a medias (diseño §5).

- Esquema versión 1, tabla `runs`: `id`, `kind` (`chat`, `relay`…), `engine`, `conversation_id`, `task_id`,
  `workdir`, `prompt` (recortado a 600 caracteres y con secretos ocultos), `pid`, `process_started`, `state`,
  `had_effects`, `acknowledged`, `started_at`, `ended_at`.
- Estados terminales: `finished`, `failed`, `cancelled`, `interrupted`.
- `attach_process(run_id, pid)` guarda el PID **y su hora de inicio** (con `psutil`).
- `recover()` (al arrancar): todos los `running` pasan a `interrupted`; si el proceso sigue vivo **y es el mismo**
  (misma hora de inicio con tolerancia de 1 s), se termina su grupo de procesos (SIGTERM y, tras 3 s, SIGKILL,
  ORC-15). Borra los turnos terminados de hace más de **60 días**.
- `interrupted()` lista los turnos interrumpidos no reconocidos (`acknowledged = 0`) para que el cliente pregunte al
  dueño.
- Nunca se reanuda nada automáticamente: el turno pudo haber cambiado archivos.

`TrackedRun` observa los eventos: fija el PID la primera vez, anota la conversación en `init`, marca
`had_effects` cuando aparece un efecto (`had_side_effects`) y decide el estado final (`done` → `finished`,
`error` → `failed`, `cancelled`). Si el turno termina sin evento final, `close()` lo marca `interrupted`.

**Trampa — `process_started` con tolerancia de 1 segundo.** Un PID reutilizado por otro proceso tendría otra hora
de inicio; si la diferencia supera 1 s, no se mata nada.

**Trampa — `RunJournal.finish` solo cambia `running`.** Un turno ya cerrado no se reabre.

#### 10.7 `abandoned_runs.py`: turnos que nadie contestó

Guarda hasta **20** turnos cancelados por no haber recibido respuesta a un permiso, en `abandoned-runs.json`
(0600), para la bandeja «Esperando por ti» (AVI-08). Campos: `run_id`, `detail` (120 caracteres), `conversation_id`,
`engine`, `at`. `dismiss(run_id)` lo quita. Lo escribe `RunService.record_abandoned`.

#### 10.8 `sends.py`: envíos ya aceptados (idempotencia)

`SendLedger` recuerda los últimos **500** `client_message_id` que el servidor ha aceptado, en memoria. Un envío con un
id conocido se confirma como `duplicate: true` y no se ejecuta de nuevo (CONV-03). Se marca como aceptado **solo
cuando la reserva ha salido bien**, así un envío rechazado se puede reenviar. Al reiniciar el servidor, la memoria
se pierde, lo que se acepta durante unos minutos.

#### 10.9 Endpoints de sesión y turnos (resumen)

Están en `routes/chat_runs.py`, `routes/streams.py`, `routes/sockets.py` y `routes/conversations.py`. Los de
streaming están en §12. Aquí los que más dependen de este módulo:

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/runs/current/events?after_seq=&conversation_id=` | Se vuelve a conectar a un turno de chat en curso. **410** si no hay turno |
| POST | `/chat/stream` | Lanza un turno y devuelve sus eventos como SSE (el turno sigue aunque se corte el HTTP) |
| POST | `/tasks/relays/{id}/stream` | Arranca un relevo entre agentes (estado `pending` → `claim_relay`); **409** si ya empezó |
| GET | `/tasks/relays/{id}/events?after_seq=` | Se vuelve a conectar a un relevo en curso; **410** si ya no corre |

**Trampa — dos «410» con significados distintos.** `/runs/current/events` devuelve 410 cuando no hay turno;
`/tasks/relays/{id}/events` devuelve 410 cuando el relevo ya no corre, y en ese caso el estado persistido
(`GET /tasks/relays/{id}`) es la fuente de verdad.

#### 10.10 Trampas generales de esta sección

- Una ruta que llame a `RunSlots.reserve` sin pasar por `RunService.reserve_slot` se salta la copia automática, la
  lectura en modo plan y la comprobación de conversación sin id.
- `RunService.ended` está en memoria: al reiniciar, los clientes que estaban fuera pierden el resultado de los
  últimos turnos.
- Un `LiveRun` sin oyentes que se queda en un permiso se cancela a los 180 s; un cliente que vuelve tarde no
  puede aprobar un permiso que ya no existe.

---

### 11. Cola de mensajes (`prompt_queue.py`)

**Para qué sirve.** Guarda los mensajes que esperan al agente y los envía en cuanto su proyecto queda libre, sea
cual sea la conversación en pantalla. La cola vive en el servidor, así que el móvil y la web ven lo mismo (CONV-02).
Tras un Stop o un error, lo que espera a ese proyecto espera al usuario; tras un corte de cuota, se reanuda solo
cuando vuelve la cuota (MOT-04).

**Archivos.** `prompt_queue.py` (501 líneas). Piezas: `QueueStore` (SQLite), `PromptQueue` (decisiones),
`queue_router` (rutas `/queue`). El cableado con el servidor está en `server.py` (ver §2.4 y §2.3).

#### 11.1 Almacenamiento: `queue.sqlite3`

- Tabla `queue (id TEXT PK, position INTEGER, item TEXT JSON)`; tabla `state (key, value)` para las pausas.
- Clave de pausa: `paused:` (global) o `paused:<carpeta>` (por proyecto).
- Esquema versión 1 con copia previa a migración (`backup_before_migration`).
- `QueueStore.adopt(engine, workdir, cid)` asigna el id de conversación a los mensajes que se encolaron cuando la
  conversación aún no tenía uno.

#### 11.2 Campos de un mensaje

`QueueRequest`: `id` (idempotencia: reenviar el mismo id no duplica), `prompt`, `engine`, `workdir`,
`conversation_id`, `model`, `mode`, `effort`, `attachments`, `voice_mode`, `hold`. Al guardar se añaden
`workdir` (por defecto), `language` y `created_at`. Los cambios del usuario (`QueueChange`): texto, `paused` y lista
completa de adjuntos.

#### 11.3 Motivos de espera (`waiting_for`)

Cada mensaje muestra por qué espera, en orden de cola:

| Motivo | Significado |
|---|---|
| `stopped` | El usuario paró un turno o falló; espera al usuario |
| `quota` | Sin cuota; se reanuda sola |
| `restart` | El servidor se reinició con mensajes en cola: **nada sale solo** |
| `held` | El usuario lo retuvo al encolarlo (`hold`) |
| `behind` | Otro mensaje de la misma carpeta va antes |
| `own_turn`, `orchestration`, `other_conversation`, `maintenance` | Lo que ocupa la carpeta (calculado por `RunService`) |

#### 11.4 Despacho (`dispatch`)

- Un cerrojo `_lock` evita despachos simultáneos. Recorre la cola en orden y salta los mensajes pausados
  individualmente, de modo que los siguientes pueden salir.
- Si `reserve(item)` no consigue hueco, los siguientes de la misma carpeta esperan (lista `waiting`). En una
  carpeta compartida, cada conversación tiene su propio orden (`proyecto|conversación`).
- Con hueco, llama a `start(item, slot)`. **El mensaje se borra de la cola después de arrancar** (ORC-13).
  Si el arranque devuelve `NotYet`, mantiene el orden y programa otro intento sin pausar la cola.
  Si lanza otra excepción, `requeue` devuelve el mensaje al principio y pausa su carpeta con `stopped`.
- Se dispara al encolar (`kick()`), al terminar un turno y cada `QUEUE_POLL_SECONDS` (15 s) desde el `lifespan`.

#### 11.5 Acciones del usuario

| Acción | Efecto |
|---|---|
| Añadir (`add`) | Máximo **50** mensajes (409 «The queue is full»). Si la cola estaba vacía, quita pausas. Si la carpeta del mensaje no tenía nada en la cola, quita su pausa. Con `hold`, pone pausa global `held` |
| Editar (`change`) | Texto, pausa individual o adjuntos. 404 si ya salió |
| Quitar (`remove`) / vaciar (`clear`) | `clear` también quita las pausas |
| Reanudar (`resume`) | Quita todas las pausas y despacha |
| Enviar ya (`send_now`) | Pone el mensaje primero, quita su pausa, para lo que lo bloquea (`cancel`) y despacha. **Si el bloqueador es una orquestación, sin `stop: true` responde 409 con `X-Loro-Error: stops_orchestration`** |
| Envío directo (`sent_directly`) | Si el usuario envió algo sin encolarlo, lo que esperaba en esa carpeta puede seguir |

#### 11.6 Tras un turno

`turn_ended(project, outcome, error_kind)`: si el turno no terminó bien y no fue elegido por «Enviar ya», pausa
los mensajes de ese proyecto con `quota` (si fue por cuota) o `stopped`. Si fue por cuota, arranca
`_wait_for_quota`, que cada **60 s** comprueba la cuota restante del motor y, si supera el **5 %**, quita la
pausa.

#### 11.7 Eventos a los clientes

`snapshot()` es el estado completo (`{type: "queue", items, paused}`), con `waiting_for` por mensaje. Cada cambio
se envía a los oyentes (`_tell`) —los WebSockets de `/ws/chat`—. `announce(message)` difunde cualquier otro
mensaje a todos (lo usan el tablero y los avisos de cuota).

#### 11.8 Endpoints (`queue_router`, prefijo `/queue`)

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/queue` | Estado actual |
| POST | `/queue` | Añade (para `engine == "orchestrator"` exige que la orquestación exista: 404) |
| DELETE | `/queue` | Vacía la cola |
| DELETE | `/queue/{id}` | Quita un mensaje |
| PATCH | `/queue/{id}` | Edita texto, pausa o adjuntos |
| POST | `/queue/resume` | Reanuda |
| POST | `/queue/{id}/now` | Envía ya (cuerpo `{stop: bool}`) |

Al encolar con un `workdir`, se comprueba con `ensure_agent_folder`: solo proyectos abiertos (§8.3).

#### 11.9 Trampas

- **`hold` pausa toda la cola**, no solo ese mensaje: `pause(HELD)` sin proyecto. Quitar la retención exige
  `resume` o quitar el mensaje.
- **Tras reiniciar**, si había mensajes, todo queda pausado con `restart`. Es intencionado: no se reenvía a ciegas.
- `dispatch_queue` del `lifespan` es un respaldo: la mayoría de los despachos ocurren al momento.
- Un mensaje para una orquestación se despacha con `start_queued_item` (server.py), no con el camino de turnos normal.
- `MAX_QUEUED = 50`; el límite se comprueba antes de añadir, sin cerrojo entre la comprobación y la inserción
  (`store.items()` y luego `store.add`).

---

### 12. Sockets y flujos (`routes/sockets.py` y `routes/streams.py`)

**Para qué sirven.** Dos WebSockets y tres flujos SSE mantienen a los clientes al día. Todos dependen de la
numeración `seq` de `LiveRun` (§10.5) para retomar tras una caída.

#### 12.1 `/ws/chat` (WebSocket)

Cliente → servidor (campo `type`):

| `type` | Qué hace el servidor |
|---|---|
| `chat` | Envía un mensaje. Con `client_message_id` ya conocido responde `accepted` con `duplicate: true` y no lo ejecuta (§10.8). Si entra, responde `accepted` y empieza a seguir el turno. Si el proyecto está ocupado, `refusal_of` puede ofrecer continuar en una copia |
| `attach` | Vuelve a seguir el turno de la conversación desde `after_seq`. **Solo un seguidor por socket**: un segundo `attach` cancela el anterior |
| `cancel` | Para el turno de `conversation_id` o de `workdir` |
| `permission_response` | Responde a un permiso (`request_id`, `approved`); devuelve `permission_result` con `ok` |
| `ping` | Responde `pong` |

Servidor → cliente: los eventos del turno (con `stream_id` = id del envío, si lo hay), `queue` (snapshot de la cola),
`queue_started` (un mensaje encolado ha empezado) y `accepted`.

Detalles:

- Un turno sigue aunque el socket se cierre (`run_chat` no depende del socket). Al cerrar, se cancelan solo los
  seguidores y la escucha de la cola; los turnos continúan.
- Antes de lanzar, `ensure_agent_folder` comprueba la carpeta (REV-061); si falla, responde `error`.
- Los mensajes de cola de una orquestación se envían como `queue_started` sin seguirlos aquí: los clientes siguen
  los eventos de la orquestación (C-105).
- Los WebSockets registrados se cierran al revocar un dispositivo (§4.8).

#### 12.2 `/ws/terminal` (WebSocket)

- **Desactivado por defecto** (`allow_remote_terminal = false`). Si está apagado, el servidor cierra con código
  **4403** «Remote terminal disabled». Se puede apagar con el socket abierto: se comprueba también en `_start`.
- Mensajes: `exec` (`command`, `workdir`) y `cancel`. Solo un comando a la vez (si no, responde `error`).
- El comando va con `create_subprocess_shell` en la carpeta del proyecto (`workspace_root`, §8.3), con
  `agy_env()` y en su propio grupo de procesos, para que cancelar pare también lo que lanzó.
- Salida por `stdout`/`stderr` como `{type, text}`; al terminar, `{type: "done", returncode}`.
- Una línea de más de 64 KiB se sustituye por un aviso (SEC-06).
- Al cerrar, `terminate_process_tree` mata el proceso.

**Trampa — es un shell completo.** Con la terminal activada, cualquier dispositivo con acceso *completo* puede
ejecutar comandos en el Mac. Por eso es opción explícita y la lista del dueño (`SECURITY.md`) la dice.

#### 12.3 Flujos SSE (`routes/streams.py`)

| Método | Ruta | Cuerpo / parámetros | Respuesta |
|---|---|---|---|
| POST | `/chat/stream` | `ChatRequest` (prompt, engine, workdir, conversation_id, mode, model, effort, image_ids) | SSE con los eventos del turno. Si el proyecto está ocupado, el primer evento es `error` con `error_kind: busy` |
| GET | `/runs/current/events` | `after_seq`, `conversation_id` | SSE desde `after_seq`; **410** sin turno |
| POST | `/tasks/relays/{id}/stream` | `copy` (continuar en una copia) | SSE del relevo; **409** si ya empezó |
| GET | `/tasks/relays/{id}/events` | `after_seq` | SSE; **410** si el relevo ya no corre |

Cada evento de SSE es `data: <json>\n\n`. `sse(run, after_seq)` es el único formateador.

Los relevos (`/tasks/relays/...`) se guardan en `turn-activity.sqlite3` (§13.4). Al terminar, se conservan
`RELAY_RUN_RETENTION_SECONDS` antes de quitarse de `relay_runs`, para que un cliente que vuelve tarde reciba el
resultado.

#### 12.4 Cola y turnos encadenados

`start_queued` (de `routes/streams.py`) arranca un mensaje de la cola como turno normal. Con `kept_if_not_started`:
si el turno falla **antes** de que el motor acepte el mensaje (sin evento `init`), el mensaje vuelve a la cola
(`requeue`) y el error lleva `requeued: true` (C-32). Así un fallo de arranque nunca pierde el mensaje.

#### 12.5 Trampas

- Un `attach` con un `after_seq` mayor que el último `seq` no devuelve nada hasta que llegue un evento nuevo.
- Loro no fija límite de tamaño para los mensajes WebSocket; no se ha comprobado si Starlette lo hace por defecto.
  Los límites de §4.5 protegen solo las subidas HTTP.
- Si un cliente nunca responde a `permission_request` y no está conectado, el turno se cancela a los 180 s.
- Un flujo SSE que se corta no detiene el turno. Quien quiera parar debe llamar a `cancel` (WebSocket) o a la ruta
  de parada, no basta con cerrar la conexión.

---

### 13. Persistencia

Loro no tiene servidor de base de datos: todo está en la carpeta de datos (§3.5). Esta sección inventaria lo que
hay, cómo se escribe sin corromperlo, cómo se lee sin tomar un archivo roto por uno vacío y cómo se copia.

#### 13.1 Inventario de la carpeta de datos

Ruta por defecto: `~/Library/Application Support/Loro` (macOS); `LORO_DATA_DIR` la cambia.
«Sensible» significa que contiene secretos o contenido de conversaciones.

| Archivo o carpeta | Formato | Quién lo escribe | Permisos | Sensible |
|---|---|---|---|---|
| `config.json` | JSON | `config.py` (`ConfigManager`) | 0600 | Sí: token maestro |
| `config.json.bad` | copia | `config.py` si el original no se puede leer | — | Sí |
| `state.json` | JSON | `session_store.py` | por defecto (0644) | Sí: rutas, títulos |
| `devices.json` | JSON | `devices.py` | 0600 | Sí: hashes de tokens y sesiones |
| `audit.jsonl` (+ `audit.old.jsonl`) | JSON Lines | `audit.py` | 0600 | Sí: IPs y eventos |
| `loro-api.log` (+ rotados) | texto | `logging_setup.py` | — | Enmascarado (§14.7) |
| `runs.sqlite3` | SQLite | `run_journal.py` | — | Sí: prompts recortados |
| `turn-activity.sqlite3` | SQLite | `activity.py` y `task_store.py` (mismo archivo, tablas distintas) | — | Sí: respuestas |
| `knowledge.sqlite3` | SQLite | `knowledge_store.py` | — | Sí: memorias y habilidades |
| `prompts.sqlite3` | SQLite | `prompt_store.py` | — | Sí |
| `queue.sqlite3` | SQLite | `prompt_queue.py` | — | Sí: mensajes en espera |
| `orchestrations.sqlite3` | SQLite | `orchestrator/store.py` | — | Sí |
| `metrics.sqlite3` | SQLite | `metrics.py` | — | No (contadores) |
| `abandoned-runs.json` | JSON | `abandoned_runs.py` | 0600 | Sí: prompts recortados |
| `conversation_notes.json`, `artifact_gallery.json` | JSON | notas y galería | — | Sí |
| `copies.json`, `copies/`, `worktrees/`, `sandbox_worktrees/` | JSON y carpetas | copias de trabajo | — | Sí: código del proyecto |
| `project-use.json`, `preview_ports.json`, `capability_probes.json` | JSON | recencia, vistas previas y sondas | — | No |
| `project_secrets.json` | JSON | `project_secrets.py` | solo el usuario | **Sí, sin cifrar** |
| `external_mcp.json`, `external_mcp_secrets.json`, `mcp/` | JSON | `external_mcp.py`, `mcp_grants.py` | — | Sí (secretos y concesiones por turno) |
| `builtin_skills.json`, `skills/` | JSON y carpetas | `builtin_skills.py` | — | No |
| `schedules.json`, `schedule-results.json` | JSON | `scheduler.py` | — | Sí: prompts de las tareas programadas |
| `orchestrator.json`, `orchestrator-meta.json` | JSON | `orchestrator/profiles.py` | — | No |
| `turn_changes/<cid>.json` | JSON | `turn_changes.py` | — | Sí: cambios de cada turno |
| `certs/`, `tls/` | PEM | `tls.py`, `tailscale.py` | clave 0600 | Sí: clave privada |
| `backup.key` | 32 bytes | `db_backup.py` | 0600 | **Sí** |
| `db_backups/` | SQLite | copias antes de migrar | 0600 | Sí |
| `db_backups/programadas/*.enc` | cifrado AES-256-GCM | `db_backup.backup_all` | 0600 | Cifrado |
| `models/` | modelos de voz | `local_speech.py` | — | No |
| `copies-removed/`, `skill_backups/` | copias | `maintenance.py` | — | Sí |
| `.loro.lock`, `.voxnode.lock` | PID | `config.acquire_data_dir_lock` | — | No |

Fuera de la carpeta de datos, en la carpeta temporal del sistema, están los adjuntos de chat (prefijo
`UPLOAD_PREFIX`, 30 días) y los zips de descarga (`loro_archive_`, 24 horas), según el arranque de `server.py`.

**Trampa — secretos en claro.** `project_secrets.json` no está cifrado y se entrega al agente de su proyecto como
variables de entorno. `SECURITY.md` lo dice tal cual.

#### 13.2 Escritura atómica (`config.atomic_write_text`)

1. Crea la carpeta si falta.
2. Escribe en un temporal hermano con nombre único (`.nombre.<pid>.<hilo>.<uuid>.tmp`), con el modo pedido.
3. `fsync` y `os.replace` sobre el original.
4. Si algo falla, borra el temporal y el original queda intacto.

Es la única forma de escritura usada por los almacenes JSON. Protege de un corte a mitad, pero **no coordina
escritores concurrentes**: dos escrituras a la vez siguen siendo «gana la última». La coordinación se hace con
los cerrojos de cada almacén (`threading.Lock` en `DeviceStore`, `asyncio.Lock` en `SessionStore`).

#### 13.3 Lectura defensiva (`json_store.py`)

- `read_store(path)` devuelve `None` si el archivo **no existe** (un almacén nuevo) y lanza `StoreUnreadable` si
  existe pero no se puede leer o no es JSON válido.
- Si no es JSON, guarda una copia `<nombre>.unreadable` (una sola vez) para que el dueño pueda recuperar los datos.
- `DeviceStore` aplica la idea: si la última lectura falló, **no escribe nada** (`_unreadable`), para no vaciar
  `devices.json` por accidente.

**Trampa — el criterio general.** Un almacén que trate «no se pudo leer» como «vacío» y guarde encima, borra todo
lo que tenía. Por eso `read_store` distingue los dos casos. No todos los almacenes usan `read_store`: hay que
mirar cada uno antes de asumir la protección.

#### 13.4 Esquemas SQLite y migraciones

Cada base usa `PRAGMA user_version` como versión de esquema:

| Base | Versión actual | Notas |
|---|---|---|
| `runs.sqlite3` (`run_journal.py`) | 1 | Una tabla `runs` |
| `queue.sqlite3` (`prompt_queue.py`) | 1 | Tablas `queue` y `state` |
| `turn-activity.sqlite3` (`task_store.py`) | 3 | Tablas `tasks`, `task_conversations`, `task_events` y `relay_requests`. `ActivityStore` (`activity.py`) crea su tabla `activity` en el mismo archivo y le añade `timing` si falta |
| `knowledge.sqlite3` (`knowledge_store.py`) | 3 | Migraciones 1, 2 y 3 en el mismo módulo |
| `metrics.sqlite3` (`metrics.py`) | sin versión | `CREATE TABLE IF NOT EXISTS` (`metric_events`, `turn_usage`) |

Reglas de todas las migraciones:

- Si la versión guardada es **mayor** que la del código, el arranque falla con `RuntimeError` (no se intenta
  leer un esquema del futuro).
- Antes de migrar, `db_backup.backup_before_migration` copia la base con la API de copia de SQLite
  (`src.backup(dst)`) a `db_backups/<nombre>.v<antigua>-to-v<nueva>.<fecha>.sqlite3`, conservando las **5** últimas.
  No copia bases nuevas y vacías (versión 0 sin tablas).
- Las transacciones de escritura usan `BEGIN IMMEDIATE`, así dos procesos no escriben a la vez.

**Trampa — `turn-activity.sqlite3` es compartida.** `ActivityStore` y `TaskStore` abren el mismo archivo. El
comentario de `task_store.py` dice que el segundo «nunca cambia la tabla de ActivityStore». Cambiar el esquema de
una de las dos exige revisar la otra.

**Trampa — `task_store.interrupt_running_relays()`.** Se ejecuta en cada arranque (`server.py`). Un relevo que quedó
en `running` pasa a `interrupted` con un evento en `task_events`. **Nunca se reintenta solo**: su efecto externo es
desconocido.

#### 13.5 Copias de seguridad cifradas (`db_backup.py`)

| Parte | Detalle |
|---|---|
| Clave | `backup.key`: 32 bytes aleatorios, creada al primer uso. Es **independiente del token**: cambiar la clave de acceso no hace ilegibles las copias (SVR-10) |
| Cifrado | AES-256-GCM. Formato del archivo: nonce de 12 bytes seguido del texto cifrado |
| Qué copia | Cada `*.sqlite3` de primer nivel de la carpeta de datos, con la API de copia de SQLite. La copia en claro vive en un directorio temporal que se borra al terminar |
| Dónde | `db_backups/programadas/<base>.<fecha>.enc`. Se conservan **7** por base |
| Cuándo | `backup_if_due(data_dir, backup_every_hours)`: cada 600 s el `lifespan` lo comprueba, y solo copia si la última copia tiene más antigüedad que `backup_every_hours` (24 por defecto; 0 = apagado) |
| Restaurar | `python main.py --restore-backup ARCHIVO.enc` escribe la base descifrada **junto al archivo** |

**Trampa — `backup.key` dañada.** Si no tiene 32 bytes, `_backup_key` lanza `ValueError` y ninguna copia se puede
crear ni leer. El mensaje pide no borrarla si hay copias que leer.

**Trampa — la clave es la llave de las copias.** Quien pierde `backup.key` pierde las copias, no solo el acceso a
ellas. La documentación pide guardarla aparte.

**Trampa — nombre de la restauración.** `--restore-backup` calcula el destino con `with_suffix(".sqlite3")`. Para
`base.sqlite3.20261214-101500-123456.enc`, el resultado es `base.sqlite3.20261214-101500-123456.sqlite3`: el sello de
tiempo sigue en el nombre. Hay que renombrar el archivo antes de usarlo como base.

**Trampa — solo copia la carpeta de primer nivel.** `glob("*.sqlite3")` no mira `db_backups/` ni subcarpetas.

**Pendiente de verificar:** no se ha restaurado una copia real durante esta revisión; el flujo descrito es el del
código y sus pruebas.

#### 13.6 Cachés en memoria

| Módulo | Clase | Uso | Comportamiento |
|---|---|---|---|
| `stale_cache.py` | `StaleCache(fresh_seconds)` | `engine_setup.login_cache` (120 s): «¿tiene sesión el motor?» | Un valor reciente se devuelve al momento; uno viejo se devuelve **y** se renueva en segundo plano. Solo la primera consulta espera. Una sola consulta en vuelo por clave |
| `timed_value.py` | `TimedValue[T](segundos)` | `orch_suggestions_cache` (15 s) y la base de `TtlCache` en `server_shared.py` | Un valor con marca de tiempo monótona; `get(now)` devuelve `None` si caducó |

**Trampa — `StaleCache.put` no programa nada.** `put` guarda un valor sin tarea de renovación; el siguiente `get`
con valor caducado sí lanza la renovación.

**Trampa — sin cerrojo.** `TimedValue` no tiene cerrojo: dos hilos que escriben a la vez dejan el último valor. Es
aceptable para contadores; no lo sería para estado que deba ser exacto.

---

### 14. Mantenimiento y arranque

#### 14.1 `cli.py`: el punto de entrada

`server/loro_api/cli.py` es el único punto de entrada. Tres maneras de llegar a él: `server/main.py` (un envoltorio de
tres líneas que PyInstaller empaqueta con `loro.spec` y que se usa desde el código fuente), `python -m loro_api`
(`__main__.py`, la forma de una instalación con pip) y el comando `loro` (`[project.scripts]` de `pyproject.toml`).
`launch.server_command()` decide cuál usan el arranque automático y los motores (`mcp_grants.mcp_command`): el
ejecutable empaquetado, `main.py` si existe junto al paquete, o `-m loro_api`. Pasos de `main()`:

0. Si el primer argumento es `setup`, ejecuta el asistente de instalación (`setup_wizard.run`, §14.13) y termina.
1. Si el primer argumento es `--mcp-stdio <concesión>`, **no hace nada más** y arranca el servidor MCP de Loro por
   stdio (`mcp_server.serve`). Lo lanzan los motores; su salida es JSON-RPC.
2. Configura el bucle de eventos (`ProactorEventLoop` en Windows).
3. Lee los argumentos (§14.1.1).
4. Si no se indica carpeta de datos ni `LORO_DATA_DIR`, migra la carpeta `VoxNode` → `Loro` (compatibilidad). Si el
   resultado es `busy` (la app antigua sigue abierta sobre ella) **sale sin arrancar**. La migración del arranque
   automático solo corre en la app empaquetada (`sys.frozen`).
5. Crea `ConfigManager` y aplica `--host`/`--port` si vienen.
6. Atiende los comandos que terminan ahí: `--install-autostart`, `--uninstall-autostart`, `--restore-backup`,
   `--print-token`.
7. Resuelve los materiales TLS (`resolve_tls_materials`) y **imprime la URL de configuración con un ticket local de
   un solo uso** (`/setup#ticket=…`).
8. Toma el bloqueo de la carpeta de datos (`acquire_data_dir_lock`). Si ya hay otro servidor, **sale con código 0**:
   el agente de arranque de macOS reinicia los fallos, y una segunda copia no lo es (CAL-08).
9. Con `--headless`: `uvicorn.run(create_app(...), host=listen_host(...), port, ssl si hay certificado)`.
   Sin él: `run_tray(cfg_mgr)` (bandeja).

##### 14.1.1 Argumentos

| Argumento | Efecto |
|---|---|
| `--headless` | Sin icono de bandeja (servidores Linux, systemd) |
| `--host`, `--port` | Sustituyen la configuración (se guardan en `config.json`) |
| `--data-dir` | Carpeta de datos |
| `--install-autostart`, `--uninstall-autostart` | Gestionan el arranque automático y salen |
| `--print-token` | Imprime el token maestro y sale |
| `--restore-backup ARCHIVO.enc` | Descifra una copia programada (§13.5) |
| `--mcp-stdio <concesión>` | Servidor MCP de Loro para los motores (fuera de este capítulo) |

**Trampa — `--print-token` escribe el token en la salida.** No lo oculta; quien ejecute el comando lo ve.

**Trampa — `--host` persiste.** `cfg_mgr.update(patch)` guarda el cambio en `config.json`, no es solo para esa
ejecución.

#### 14.2 `tray.py`: la bandeja del Mac

**Para qué sirve.** Muestra un icono en la barra de menús y arranca el servidor en un hilo de fondo
(`TrayController`). Lo hace con `pystray` y `Pillow`; la plantilla de icono en Retina se adapta a la barra.

| Elemento del menú | Acción |
|---|---|
| Estado | «Running» o «Stopped» y el puerto |
| Abrir Loro Web (acción por defecto) | Abre `…/#ticket=<ticket local>` en el navegador |
| Abrir ajustes (`/setup`) y guía (`/welcome`) | Igual, con su ruta |
| Copiar el token | Copia `api_token` al portapapeles |
| Reiniciar el servidor | `restart_server()` |
| Iniciar automáticamente | Activa o desactiva el arranque del sistema (§14.3) |
| Salir | Para el servidor y el icono |

Detalles:

- Cada apertura de la web crea un **ticket local** (`create_local_ticket`), de un solo uso y 10 minutos (§7.2).
- `_start_server` recarga la configuración antes de arrancar y aplica TLS igual que el modo sin bandeja.
- `_stop_server` espera hasta 8 s el cierre.
- Si la carpeta de datos está en uso por otro servidor, el arranque de la bandeja también sale (§14.1, paso 8).

**Trampa — el token se copia en claro al portapapeles.** Es una acción explícita del usuario, pero el portapapeles
lo conserva hasta que lo cambie.

#### 14.3 `autostart.py`: arrancar al iniciar sesión

| Sistema | Mecanismo | Identificador |
|---|---|---|
| macOS | LaunchAgent: `~/Library/LaunchAgents/dev.sergiomoral.loro-api.plist` | `APP_ID` |
| Linux | systemd de usuario: `~/.config/systemd/user/loro-api.service` | `systemctl --user is-enabled` |
| Windows | Clave `HKCU\…\Run`, valor `LoroServer` | `winreg` |

- `_launch_command_args()` llama a `launch.server_command(windowless=True)`: el ejecutable empaquetado (`sys.frozen`), `python main.py` del código fuente o `python -m loro_api` de una instalación con pip. En Windows prefiere `pythonw.exe` para que el arranque no abra una consola.
- `enable_autostart` y `disable_autostart` devuelven `(ok, mensaje)`. Con `load=True` cargan el servicio.
- `migrate_legacy_autostart()` retira las entradas con el nombre antiguo (`VoxNode`) y crea las nuevas. Solo lo llama
  la app empaquetada.

**Trampa — el código fuente no toca el arranque del dueño.** El comentario de `cli.py` lo explica: un servidor
arrancado desde el código (pruebas, emulador, comprobaciones por CDP) nunca cambia la entrada de inicio. Un cambio
de nombre del identificador rompe la entrada existente.

#### 14.4 `keep_awake.py`: que el Mac no se duerma

`keep_awake()` lanza `caffeinate -i -w <pid del servidor>` mientras dura un turno. La opción `-w` hace que caffeinate
termine si muere el servidor. Solo actúa en macOS y, si `caffeinate` no existe, no hace nada.

**Trampa — solo evita el reposo por inactividad.** La pantalla puede apagarse; el turno sigue.

**`AwakeHolder` y el ajuste `keep_awake`.** Además del contexto por turno, el ajuste «Mantener el ordenador despierto»
(`keep_awake`, apagado por defecto) mantiene el sistema despierto todo el tiempo que corra el servidor, para poder usar
Loro desde el móvil aunque no haya ningún turno. Lo gestiona `AwakeHolder` (`apply(enabled)`, `stop()`, `active()` y
`available()`), creado en `create_app` y compartido por `ServerContext.awake`. Cada sistema usa lo equivalente a
`caffeinate -i`: pide que el sistema no se suspenda, nunca que la pantalla siga encendida.

| Sistema | Mecanismo |
|---|---|
| macOS | `caffeinate -i -w <pid>`: termina solo si muere el servidor |
| Windows | `SetThreadExecutionState(ES_CONTINUOUS \| ES_SYSTEM_REQUIRED)` en un hilo propio, porque el estado pertenece al hilo que lo fija; al soltar, `ES_CONTINUOUS` |
| Linux | `systemd-inhibit --what=idle:sleep --mode=block` envolviendo un proceso que vigila el pid del servidor |

Sin `systemd-inhibit` en Linux, `available()` es falso, el ajuste no hace nada y las pantallas de ajustes lo dicen.
Se aplica al arrancar, al cambiar el ajuste (`PUT /config` y `POST /api/setup/config`, sin permiso de dueño local: no
baja ninguna protección) y cada cinco segundos en `watch_resources`, que lo reanuda si el proceso murió. `GET /config`
y el estado de Ajustes traen `keep_awake`, `keep_awake_available` y `keep_awake_active`. Cerrar la tapa del portátil o
elegir «Suspender» sigue suspendiendo el equipo.

#### 14.5 `updates.py`: versiones de motores y de Loro

**Para qué sirve.** Dice qué versión de cada motor hay instalada y cuál es la última, y permite actualizar un motor
desde la app.

- **Repositorio de versiones** (`update_repository`, configurable con `PUT /updates`): se lee con
  `git ls-remote --tags` (sin pedir contraseña: `GIT_TERMINAL_PROMPT=0`, `BatchMode`). La dirección debe empezar por
  `https://` o ser `git@servidor:ruta`; `protocol.ext.allow=never` impide transportes externos.
- **Última versión de un motor**: consulta la API de Homebrew de cada `cask` o la del propio motor
  (`latest_engine_version`).
- **Salto de versión mayor**: `is_major_jump` y `major_blocked` impiden actualizar a una versión mayor sin `major: true`.
- **Actualizar** (`update_command`): la orden la fija el servidor (un cliente solo elige el motor). Si el motor está
  instalado con Homebrew, `brew upgrade --cask`; OpenCode pide su versión exacta; el resto, `<binario> update`.
- **Tiempo máximo**: 600 s. Algunas CLI imprimen «failed» y salen con 0: el texto cuenta igual que el código de salida.

Endpoints (`routes/tools.py`):

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/updates` | Vista de versiones (instaladas, últimas y repositorio) |
| PUT | `/updates` | Cambia el repositorio (400 si la dirección no es válida). Solo el dueño (§4.3) |
| POST | `/updates/engines/{id}` | Actualiza un motor. **409** si hay un turno («A task is running»); toma `slots.maintenance` para que no empiece ningún turno |

**Trampa — `curl` en vez de `urllib`.** `_fetch_json` usa `curl` si existe porque, según el propio comentario, las
mismas peticiones con `urllib` se quedaban conectando varios minutos en la app empaquetada de macOS (causa no
identificada).

#### 14.6 `release_notes.py`: novedades

`NOTES` es una lista de entradas, de la más nueva a la más antigua, cada una con textos en español (`es`) e inglés
(`en`). `latest()` devuelve la primera en el idioma de la petición. `GET /news` la sirve.

**Regla** (comentario del propio módulo): cada entrega al dueño añade una entrada arriba. Una entrada sin texto en
inglés no se ve en la interfaz en inglés.

#### 14.7 `logging_setup.py`: registro

- Formato: `%(asctime)s [%(levelname)s] %(name)s: %(message)s`.
- **Enmascarado** (`mask_sensitive_text`): sustituye tokens `Bearer`, valores de claves (`token`, `password`,
  `secret`, `api_key`, `authorization`…), fragmentos de prompt de 24 o más caracteres (→ `[texto oculto]`) y la
  carpeta personal (→ `~`). Se aplica si `privacy_mask` está activo (por defecto sí).
- **Categorías** (`classify_log_category`): `http` (uvicorn), `orchestrator` (nombre o prefijo `[Orquestador]`),
  `client` (prefijo `Cliente `) y `agents` (el resto). Cada una se puede apagar en `logs.categories`.
- **Búfer en memoria** (`RingBufferHandler`) para mostrar el registro en la web; y **archivo rotado**
  (`RotatingFileHandler`, `max_file_mb` 1–50, `backup_count` 1–20).
- `prune_expired_logs` borra copias rotadas de más de `retention_days` (0–365; 0 = no borrar por días). Se ejecuta al
  arrancar y cada 86 400 s.
- `clear_logs` vacía el archivo y el búfer. `export_logs_text` produce el texto de la descarga.

Endpoints (`routes/setup.py`): `GET /logs` y `/api/setup/logs` (lectura, también para dispositivos emparejados);
`PUT|POST /logs/config` y `/api/setup/logs/config` (solo dueño, §4.3); `POST /logs/clear`; `GET /logs/download`.

**Trampa — el registro no reemplaza a la auditoría.** `audit.jsonl` es otro archivo, con otras reglas (§8.5). Un
`logs/clear` no borra la auditoría.

**Trampa — `privacy_mask` apagado.** Con la máscara desactivada, los tokens y prompts aparecen en claro en el
archivo. Es una opción del dueño, pero el valor por defecto es seguro.

#### 14.8 `metrics.py`: contadores de uso

- Guarda **solo contadores y etiquetas cortas**: nunca prompts, respuestas ni contenido de archivos. Su propio
  comentario lo dice y `record` acepta solo los tipos de `KINDS` (relevos, rechazos por cuota, sustituciones,
  memorias propuestas o aprobadas, turnos interrumpidos, valoraciones de encargos, ajustes de aptitud…).
- `record` es de mejor esfuerzo: si la base falla, el error se ignora para no romper la función que informa.
- `record_usage(engine, model, nuevos, procesados)` guarda los tokens de cada turno terminado en `turn_usage`.
- `summary(days)` devuelve los totales de los últimos días; `GET /metrics?days=` (1–365, por defecto 30) está en
  `routes/knowledge.py`.

**Trampa — tipos desconocidos se ignoran sin aviso.** Un tipo nuevo que no esté en `KINDS` no aparece en las
estadísticas y no produce error.

#### 14.9 `usage_service.py`: cuotas y fallos de cada motor

`UsageService` es el único sitio que pregunta a un motor por su cuota y que recuerda sus fallos recientes:

- `all(refresh)`: cuota de todos los motores, con una caché de `USAGE_CACHE_SECONDS` (60 s) y un tiempo máximo
  `USAGE_TIMEOUT_SECONDS`.
- `quota_remaining(engine, model)`: porcentaje restante para la cola (§11.6).
- `describe_failure(engine_id, message, tool_events, model, orchestration_id, conversation_id)`: clasifica un error (`classify_error`) y lo describe al
  usuario. Si es de cuota, deja un aviso (`QuotaNotices`) y avisa al dueño (`_tell_owner`).
- `record_turn_usage`: alimenta `metrics.record_usage`.
- `recent_failure(engine, model)` y `failure_key`: se pasa a `team_versions` como `recent_failure`, para que el orquestador
  evite un motor que acaba de fallar al repartir un encargo.

**Trampa — la cuota es una estimación del motor.** Lo que devuelve cada CLI es lo que dice ese CLI; Loro no sabe más.
Por eso `quota_errors.py` clasifica también por el texto del error.

#### 14.10 `i18n.py` y los textos del servidor

- **Idioma por petición**: `resolve(configurado, pedido, Accept-Language)`. El cliente lo indica con `X-Loro-Lang` o
  la cookie `loro_lang`; si no, decide la configuración (`es`, `en` o `auto`). Con `auto`, cualquier idioma que no
  sea español cuenta como inglés (§4.7).
- **Textos**: `server_es.txt` (1159 líneas) y `errors_es.txt` (221). Formato `Inglés => Español`, una línea por texto;
  `{}` es un valor y `\n` un salto de línea. Los textos de `errors_es.txt` se traducen con `translate_error`
  (errores HTTP); los de `server_es.txt`, con `t()`.
- `t(english, *valores)`: si no hay traducción, devuelve el inglés tal cual. `localize` traduce estructuras anidadas.
  `mark(texto)` solo marca un texto para traducirlo más tarde (tablas creadas al arrancar).
- `tr(es, en)`: forma directa para textos sueltos.
- Los textos que escribe el **agente** nunca se traducen (cabecera del módulo).

**Trampa — el texto que no está en el archivo sale en inglés.** Si alguien añade un mensaje en el código y no lo
añade a `server_es.txt`, el usuario en español lo verá en inglés sin ningún aviso. Las pruebas no lo detectan.

**Trampa — `mark` no traduce.** Quien construye una tabla al arrancar y la muestra después debe pasar sus textos
por `localize` en cada respuesta.

#### 14.11 `maintenance.py` y `routes/maintenance.py`: almacenamiento y diagnóstico

**Categorías de limpieza** (`maintenance.CATEGORIES`): `attachments` (adjuntos de chat en la carpeta temporal),
`logs` (registros), `removed_copies` (`copies-removed/`) y `skill_backups` (`skill_backups/`). Nunca se tocan
conversaciones, proyectos, conocimiento, ajustes ni copias pendientes de aplicar.

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/news` | Novedades de la última entrega (§14.6) |
| GET | `/maintenance/storage` | Archivos y bytes por categoría |
| POST | `/maintenance/clean` | Limpia una categoría. **409** si hay un turno («Wait for the agent to finish»). Los adjuntos de mensajes en cola se conservan. Para `logs` exige dueño o acceso directo |
| GET | `/maintenance/diagnostics` | Informe de texto para adjuntar a un fallo: versión, sistema, ajustes sin token, motores, almacenamiento y las últimas 400 líneas del registro. Oculta el token y sustituye la carpeta personal por `~` |

**Trampa — el informe redacta por texto.** `diagnostics` usa `redact_secrets` con el token como secreto conocido. Un
secreto que no esté en `known_secrets` (p. ej., una clave de un motor) solo se oculta si lo reconoce el patrón.

#### 14.12 Trampas generales de mantenimiento y arranque

- `cli.py` imprime el ticket de configuración en la salida estándar: quien mire el terminal lo ve. Es de un solo uso,
  pero conviene no compartir esa salida.
- `--headless` no tiene bandeja: el reinicio desde la web solo funciona si hay `on_restart_requested`
  (`POST /api/setup/restart` responde «Manual restart required in headless mode»).
- Cambiar host, puerto, modo TLS, certificado o (con TLS autofirmado) la dirección pública pide reinicio: la respuesta
  de ajustes trae `restarting`.

#### 14.13 Instalación: `install.sh`, `install.ps1`, `setup_wizard.py` y el empaquetado

Cuatro piezas, para que lo vistoso y la lógica se escriban una sola vez:

- **`install.sh` (macOS y Linux) e `install.ps1` (Windows)**, en la raíz del repositorio. Hacen lo mínimo: buscan
  Python 3.11 o más (si no, explican cómo instalarlo y paran), crean un entorno aislado (`~/.loro/venv`;
  `%LOCALAPPDATA%\Loro\venv`), instalan Loro con `pip install --upgrade <origen>`, enlazan el comando `loro`
  (`~/.local/bin/loro`; en Windows la carpeta `Scripts` del entorno va al PATH del usuario) y pasan el relevo a
  `loro setup`. Opciones iguales en los dos: `--yes --no-autostart --keep-awake --no-open --no-start --source
  --python --home --uninstall --purge --help` (en Windows también por `$env:LORO_ARGS`). El origen sale de
  `--source`, de `LORO_SOURCE`, de la copia del repositorio donde está el script, o de `DEFAULT_SOURCE` (vacío hasta
  publicar). `install.ps1` es ASCII puro: los acentos son escapes `\u`, porque Windows PowerShell lee un archivo sin
  BOM como ANSI y un BOM rompe `irm | iex`.
- **`setup_wizard.py` (`loro setup`)**: comprueba requisitos (Python, git, agentes, puerto), pregunta con una lista de
  casillas que se maneja con flechas, Espacio e Intro (`checklist`; `read_key` usa `termios` en macOS y Linux y
  `msvcrt` en Windows; sin terminal usa los valores por defecto), escribe el arranque automático
  (`enable_autostart(load=False)`: arranca el servidor el propio asistente), guarda `keep_awake`, arranca el servidor
  desacoplado de la terminal y lee de su registro (`setup-start.log`) la dirección `/setup#ticket=…`, que lleva el
  ticket de un solo uso (los tickets viven en memoria del servidor, por eso no se puede crear desde otro proceso).
  Las filas de la lista nunca ocupan más que el ancho de la terminal: una fila que se parte rompe el redibujado.
  Sus textos van por `i18n.t` y el idioma sale de `LORO_LANG` o de la configuración regional del sistema.
- **El loro de las terminales** (`scripts/installer/logo.txt`): sale de `branding/loro-cabeza.svg` con
  `scripts/gen_installer_logo.py render` (Chrome y Pillow) y se copia a `install.sh`, `install.ps1` y `setup_wizard.py`
  con `… inject`. `test_installer.py` falla si las copias se separan. Solo se dibuja con colores de 24 bits.
- **Empaquetado con pip**: `pyproject.toml` declara `setuptools` como sistema de compilación, el paquete `loro_api`
  (carpeta `server/`), sus datos (`web`, `builtin_skills`, `*.txt`), la versión de `loro_api.__version__` y las
  dependencias de `server/requirements.txt`. El instalador usa la propia rueda (`pip wheel` genera `loro_server-<versión>`).

**Probado:** macOS real (instalar, repetir, desinstalar, `--purge`, español e inglés, a 104 y 80 columnas, con
teclado en una pseudoterminal) y los tests de `test_installer.py`. **Sin ejecutar en un equipo real:** Windows
(`install.ps1`, `pythonw.exe` en el arranque, `msvcrt`) y Linux (systemd de usuario, la rama de Linux del script).

---

### 15. Estructura del repositorio, pruebas y flujo de trabajo

#### 15.1 Mapa del repositorio

| Ruta | Contenido |
|---|---|
| `AGENTS.md` | Instrucciones para agentes de IA que trabajan en el repositorio (cada dueño puede añadir las suyas en archivos locales) |
| `README.md`, `SECURITY.md`, `LICENSE` | Documentación pública y seguridad |
| `app/` | App Android (Jetpack Compose), con su propia Gradle |
| `build.gradle.kts`, `settings.gradle.kts`, `gradle/`, `detekt.yml`, `detekt-baseline.xml` | Compilación y análisis estático de Android |
| `server/` | Servidor Python (ver §15.2) |
| `scripts/` | Utilidades de comprobación y capturas (ver §15.3) |
| `tools/` | Herramientas de compilación de la web: `tailwind-build` y `editor-bundle` (ver §15.3) |
| `docs/` | Documentación, sprints, capturas y análisis |
| `interno/sprints/` | Un directorio por sprint (ver §15.5). Solo en el ordenador del dueño: no se sube a GitHub (está en `.gitignore`) |
| `.agents/skills/` | `loro-para-agentes`: la guía de lo que un agente puede hacer dentro de Loro (se publica y va incluida en el servidor) |
| `branding/` | Logotipos e iconos de marca |

#### 15.2 Dentro de `server/`

| Ruta | Contenido |
|---|---|
| `main.py` | Envoltorio del punto de entrada: llama a `loro_api.cli.main` (§14.1) |
| `loro.spec` | Especificación de PyInstaller: empaqueta `main.py`, lee la versión de `loro_api/__init__.py` (SVR-09) |
| `requirements.txt` | Dependencias de ejecución: FastAPI, uvicorn, python-dotenv, python-multipart, psutil, edge-tts, sherpa-onnx (fijado a 1.13.8), pystray, pillow, qrcode, cryptography |
| `requirements-dev.txt` | Incluye `requirements.txt` y añade PyInstaller |
| `loro.icns` | Icono de la app de macOS |
| `scripts/` | `build_macos.sh`, `build_linux.sh`, `build_windows.bat` (empaquetado) |
| `loro_api/` | El paquete de la aplicación (§2–§14 y el resto de capítulos) |
| `tests/` | 290 archivos de prueba (§15.4) |

Subpaquetes de `loro_api/`:

- `routes/` (30 módulos): cada uno tiene `register(app, ctx)` (§2.4).
- `adapters/`: un adaptador por motor (`agy.py`, `codex.py`, `claude.py`, `opencode.py`, `acp.py`…) y `registry.py`.
- `orchestrator/`: orquestador (`store`, `turns`, `routing`, `profiles`, `usage`, `parallel`, `plan`…).
- `web/`: `chat.html`, `setup.html`, `welcome.html`, `sw.js`, `manifest.webmanifest`, `static/`.
- `builtin_skills/`: habilidades que vienen con Loro.

#### 15.3 `scripts/` y `tools/`

`scripts/` (raíz del repositorio). Nota: `scripts/__pycache__` es caché de Python, no contenido.

| Archivo | Para qué |
|---|---|
| `isolated_server_config.py` | `config.json` de los servidores aislados de prueba: cada motor apunta a `fake_engine.sh` |
| `fake_engine.sh` | Sustituto de los binarios de motor en los servidores aislados: responde a la comprobación de versión y falla cada turno con un mensaje claro |
| `loro-check.sh` | Acciones de proyecto que ejecuta la herramienta MCP de Loro (`lint`, `test`, `build`), según `.loro.json` |
| `cache_dir.sh`, `cache_paths.py` | Dónde vive un entorno en caché (`~/.cache/loro-NOMBRE`, o el nombre anterior si existe) |
| `build_tailwind.sh` | Regenera `web/static/vendor/tailwind.css` cuando cambian clases de la web |
| `capturas_anchos.py` | Capturas de la web a anchos de móvil y tableta, con servidor aislado |
| `verify_web_cdp.py` | Recorre flujos de la web en Chrome sin ventana, por CDP, contra un servidor aislado (puerto 8799) |
| `a11y_audit.js`, `layout_audit.js`, `auditoria_maquetacion.py` | Auditorías de accesibilidad, maquetación y textos cortados, sin mirar capturas |
| `brand_icons.py` | Genera los iconos de la app a partir de `branding/` |
| `android_emulator.sh` | Arranca el emulador de Android para probar contra un servidor aislado |

`tools/`:

- `tailwind-build/`: `input.css` y `tailwind.config.js`; sus dependencias las fija `package-lock.json`. El script `scripts/build_tailwind.sh` genera `web/static/vendor/tailwind.css`.
- `editor-bundle/`: paquete de npm (`loro-editor-bundle`) que construye el editor de código (CodeMirror) que comparten la web y la app Android; sus fuentes están en `src/` (`editor.js`, `highlight.js`).

#### 15.4 Pruebas del servidor

**Comando** (el de `CONTRIBUTING.md`):

```
cd server && ~/.cache/loro-server-venv/bin/python -m unittest discover -s tests -q
```

El entorno virtual es `~/.cache/loro-server-venv` (en esta máquina es un enlace al entorno creado con el nombre anterior, `voxnode-server-venv`).

**Resultado comprobado en esta revisión** (ver §16): `Ran 1838 tests`, `OK (skipped=4)`, tiempo de 155 s.

Ayudas de prueba:

- `tests/asgi_client.py`: cliente ASGI mínimo que usa el middleware y las rutas reales, sin red.
- `tests/fakes.py`: motor falso con escenarios que imitan a los adaptadores reales, para probar relevos y chats
  sin gastar cuota. Solo para pruebas; no se empaqueta.

**Trampas de las pruebas:**

- Los avisos `DeprecationWarning` de Pillow en `test_tray_icon.py` no son fallos: aparecen en la salida y no cambian el
  resultado.
- `create_app()` abre bases y purga archivos; las pruebas deben usar carpetas de datos temporales.
- En esta revisión, la primera ejecución de la suite en segundo plano terminó sin escribir resultado (causa no
  investigada); la ejecución en primer plano, con límite de tiempo, sí dio el resultado de §16.

#### 15.5 Flujo de ramas y sprints

Fuentes: `AGENTS.md` y `CONTRIBUTING.md`. La forma de trabajar del dueño (sprints, ramas, diario) vive en archivos locales que no se publican.

- Cada sprint trabaja en su rama `sprint/NN-nombre`. Nunca se confirma en `main`.
- Antes de empezar un sprint: `git merge --ff-only main` en su rama.
- **Un commit por tarea.** Antes de cada commit, comprobar la rama (`git branch --show-current`).
- Al cerrar un sprint, se revisa `docs/loro-readme.html` y se unen los cambios a `main` con el visto bueno del
  dueño.
- Los sprints se ejecutan en orden (`interno/sprints/README.md`). Los nueve están listados allí, del 01 (base segura) al
  09 (publicación).
- Los documentos de sprint viven en `interno/sprints/NN-nombre/`. Los de `final`, `base`, `optimizacion` y
  `post-optimizacion` son anteriores y están cerrados.

#### 15.6 Trampas del flujo

- Las rutas de la documentación de sprint llevan nombres de rama anteriores (`sprint/07-publicacion`,
  `sprint/08-post-lanzamiento`) que se renombraron; el README lo indica.
- Un agente que trabaje en un `HEAD` suelto (copia de trabajo de un encargo) no puede confirmar si la rama del sprint
  está abierta en otra carpeta; deja los cambios sin confirmar .

---

### 16. Comprobaciones realizadas en esta revisión

| Comprobación | Resultado |
|---|---|
| Suite del servidor: `cd server && ~/.cache/loro-server-venv/bin/python -m unittest discover -s tests -q` | `Ran 1838 tests in 155.013s`, `OK (skipped=4)`, código de salida 0 |
| Lectura del código | Módulos del núcleo, sesiones, cola, sockets, persistencia y mantenimiento leídos en lo que define su comportamiento. De algunos (`tray.py`, `updates.py`, `logging_setup.py`, `autostart.py`, `usage_service.py`, `metrics.py`) se leyeron las funciones principales, no cada línea |
| Verificación de endpoints | Lista extraída de los decoradores `@app.*` de `routes/` y de `server.py` |

**No verificado en esta revisión:** restauración real de una copia cifrada; despliegue del ejecutable empaquetado;
comportamiento de la bandeja en macOS (solo se leyó el código); compilación de la web. Ninguno de ellos se ha
ejecutado.

---

### 17. Pendiente y riesgos del capítulo

**Pendiente de verificar o de documentar en otro capítulo:**

- `scheduler.py` (programaciones), `orchestrator/` (salvo lo que el núcleo necesita), `adapters/` y `turn_pipeline.py`
  tienen sus propios capítulos.
- El comportamiento exacto de `knowledge_store.py` y de `prompt_store.py` (migraciones) no se ha leído en detalle; solo
  se ha anotado su versión de esquema y su archivo.
- No se ha comprobado si los mensajes WebSocket tienen un límite de tamaño propio en Starlette (no lo fija Loro).

**Riesgos que conviene vigilar:**

1. `project_secrets.json` y `external_mcp_secrets.json` en claro (§13.1).
2. `backup.key` sin copia en otro sitio: sin ella, las copias programadas no se pueden leer (§13.5).
3. Los textos sin traducción salen en inglés en la interfaz en español sin aviso (§14.10).
4. `hold` pausa toda la cola, no solo un mensaje (§11.9).
5. La terminal remota, cuando está activa, da un shell completo a cualquier dispositivo con acceso completo (§12.2).
6. `interrupt_running_relays` no reintenta, pero un relevo interrumpido puede haber cambiado archivos fuera de Loro
   (§13.4).
7. La protección de `devices.json` depende de que su última lectura fuera correcta; los demás almacenes no siempre
   usan `read_store` (§13.3).



---

# 2. Motores y turnos

> Capítulo del documento técnico de Loro. Describe el código de `server/loro_api` tal como está en la rama
> `la rama del sprint`. Donde algo no se ha podido confirmar leyendo el código, se dice
> expresamente («no verificado»).

### Índice

1. [Visión general: qué es un motor y qué es un turno](#1-visión-general-qué-es-un-motor-y-qué-es-un-turno)
2. [Ciclo completo de un mensaje](#2-ciclo-completo-de-un-mensaje)
3. [Protocolo unificado de eventos](#3-protocolo-unificado-de-eventos)
4. [Adaptadores: contrato, registro y capacidades](#4-adaptadores-contrato-registro-y-capacidades)
   - 4.1 `adapters/base.py`
   - 4.2 `adapters/registry.py`
   - 4.3 `engine_manifests.py` y `engines.py`
5. [Motor Claude Code (`adapters/claude.py`, `claude_notices.py`, `claude_subagents.py`)](#5-motor-claude-code)
6. [Motor Codex (`adapters/codex.py`, `codex_app.py`, `codex_changes.py`)](#6-motor-codex)
7. [Motor OpenCode (`adapters/opencode.py`)](#7-motor-opencode)
8. [Antigravity (`adapters/agy.py` y `agy_*.py`)](#8-antigravity-agy)
9. [Conectores genéricos: CLI y ACP (`adapters/cli.py`, `adapters/acp.py`, `adapters/acp_sessions.py`)](#9-conectores-genéricos-cli-y-acp)
10. [Aprobaciones y permisos (`adapters/approvals.py`)](#10-aprobaciones-y-permisos)
11. [Cuotas y límites (`adapters/usage.py`, `quota_errors.py`, `quota_notices.py`)](#11-cuotas-y-límites)
12. [Motores: catálogo, manifiestos, instalación, procesos y proyectos](#12-motores-catálogo-manifiestos-instalación-procesos-y-proyectos)
13. [Textos del motor: títulos, envíos de archivos y limpieza (`engine_messages.py`)](#13-textos-del-motor-títulos-envíos-de-archivos-y-limpieza)
14. [Sonda de capacidades (`capability_probe.py`)](#14-sonda-de-capacidades)
15. [Conectores cargables (`plugins.py`)](#15-conectores-cargables)
16. [Comandos (`commands.py`)](#16-comandos)
17. [La tubería de un turno](#17-la-tubería-de-un-turno)
18. [Rutas HTTP de chat, conversaciones, contexto, motores, versiones y herramientas](#18-rutas-http)
19. [Cómo se guarda y se reanuda una conversación](#19-cómo-se-guarda-y-se-reanuda-una-conversación)
20. [Trampas conocidas](#20-trampas-conocidas)
21. [Lo que no se ha podido confirmar](#21-lo-que-no-se-ha-podido-confirmar)

---

### 1. Visión general: qué es un motor y qué es un turno

Un **motor** (*engine*) es un programa de IA que Loro controla en el ordenador del dueño: Antigravity (`agy`), Codex
CLI, Claude Code, OpenCode, o un conector propio. Loro no implementa ningún modelo: lanza el motor como subproceso,
le pasa el mensaje, lee lo que escribe y lo traduce a un protocolo único de eventos que consumen la web y la app
Android.

Un **turno** es una petición del usuario y la respuesta completa del motor a ella. Un turno tiene estas propiedades:

- Empieza cuando el usuario envía un mensaje (`POST` de chat, ver §18) y acaba con un evento `done`, `error` o
  `cancelled`.
- No tiene límite de duración total. Solo se corta si el motor **no escribe nada** durante el tiempo de «espera máxima
  sin actividad» configurado por motor (`timeout_seconds`, en Configurar → Motores). Es un plazo de silencio, no de
  duración.
- Se ejecuta bajo un **cerrojo de ejecución** (`exec_lock`) por motor: dos turnos del mismo motor no corren a la vez
  dentro del mismo proceso de Loro (salvo los motores que lo permiten, ver §4.1 `read_only_mode`). Los encargos del
  orquestador usan la misma maquinaria pero en copias de trabajo separadas.

Piezas principales (y dónde viven):

| Pieza | Archivo | Papel |
|---|---|---|
| Contrato del adaptador | `adapters/base.py` | Protocolo `AgentAdapter`, `AgentCapabilities`, `AgentRunContext`, instrucciones del turno |
| Registro | `adapters/registry.py` | Crea y guarda una instancia por motor; añade conectores cargados |
| Catálogo fijo | `engine_manifests.py` | Id, nombre, binario por defecto, modos de permiso de cada motor |
| Motores integrados | `adapters/claude.py`, `codex.py`, `opencode.py`, `agy.py` | Un adaptador por CLI |
| Conectores genéricos | `adapters/cli.py`, `adapters/acp.py` | Base para «un comando por mensaje» y para el protocolo ACP |
| Tubería del turno | `turn_pipeline.py` y los `turn_*.py` | Lo que Loro añade al mensaje antes y lo que hace con la respuesta después |
| Rutas | `routes/chat_runs.py`, `routes/conversations.py`, … | Endpoints HTTP que arrancan turnos y leen conversaciones |

### 2. Ciclo completo de un mensaje

Diagrama del recorrido de un mensaje desde que el usuario lo envía hasta que queda guardado:

```mermaid
sequenceDiagram
    autonumber
    participant U as Web / Android
    participant R as routes/chat_runs.py
    participant P as turn_pipeline.py (+ turn_*.py)
    participant S as run_service / run_slots
    participant A as Adaptador (claude, codex, ...)
    participant M as Motor (proceso CLI)
    participant D as Disco (estado, conversación)

    U->>R: POST de mensaje (texto, archivos, motor, modo, modelo)
    R->>P: preparar turno (contexto, instrucciones, memorias, archivos)
    P->>S: pedir hueco (run_slots) y registrar el turno activo
    S->>A: stream_prompt(ctx, prompt, ...)
    A->>M: lanza el CLI (argumentos, cwd, secretos del proyecto)
    loop mientras el motor escribe
        M-->>A: líneas de salida (JSON / texto / ACP)
        A-->>S: eventos normalizados (init, delta, status, ...)
        S-->>U: eventos por WebSocket / SSE
    end
    A-->>S: done (respuesta limpia, adjuntos, uso de tokens)
    S->>D: guarda mensajes, estado y turnos
    S-->>U: done
```

Los pasos, con el módulo que interviene:

1. **Llegada** (`routes/chat_runs.py`): recibe el mensaje y lo delega en `turn_pipeline`.
2. **Preparación** (`turn_pipeline.py`, `turn_knowledge.py`, `turn_documents.py`, `turn_copies.py`, `context_hints.py`,
   `context_options.py`, `task_hints.py`, `spoken.py`): añade las instrucciones del sistema del turno
   (`instructions_for_turn`), el contexto de conocimiento de Loro, los documentos adjuntos, las pistas de contexto,
   y decide la carpeta de trabajo (o una copia aislada para encargos).
3. **Ejecución** (`run_service.py`, `run_slots.py`, `live_run.py`, `run_journal.py`): reserva un hueco de ejecución,
   guarda el estado del turno en `runtime` y registra cada evento en el diario del turno.
4. **Motor** (`adapters/<motor>.py`): `stream_prompt` lanza el CLI con sus argumentos, escribe el mensaje por la entrada
   estándar (o por ficheros temporales) y traduce su salida.
5. **Eventos hacia el cliente**: cada evento se reenvía por el canal del chat (WebSocket / SSE; ver §18). El cliente
   reconstruye la burbuja con `delta`, los pasos con `status`, y el cierre con `done`.
6. **Cierre y guardado** (`turn_changes.py`, `handoff.py`, `conversation_notes.py`, `engine_messages.py`): al terminar,
   se limpia la respuesta (títulos, bloques de memoria, envíos de archivo), se calcula el uso de tokens, se actualiza
   el estado de la conversación y se emite `done`.

Los detalles de la tubería están en §17; el guardado y la reanudación, en §19.

### 3. Protocolo unificado de eventos

Todo adaptador es un **generador asíncrono** que produce diccionarios Python con un campo `type`. Los clientes solo
conocen estos tipos. Se usan en el orden: `init` → (`status`, `delta`, `checklist`, `subagent`, `retrying`,
`permission_request`, `question`, `artifact`…) → `done` | `error` | `cancelled`.

Tabla de tipos (según el código real; las frecuencias se refieren a cuántas veces aparecen en los adaptadores):

| `type` | Quién lo emite | Campos principales | Significado |
|---|---|---|---|
| `init` | Claude (al recibir `system/init`), Codex (`thread.started`), ACP (al empezar), `cli` no lo emite | `conversation_id`, `model`, `workdir` | Conversación asignada o confirmada y carpeta real. |
| `delta` | Todos los que hablan en streaming | `text` (solo lo nuevo) | Texto visible que se añade a la respuesta. |
| `status` | Claude, Codex, ACP, OpenCode, Antigravity | `state` (`thinking` / `tool`), `tool_name`, `detail`, `step_state` (`RUNNING`/`DONE`/`FAILED`), `step_index`, `command`, `output`, `exit_code`, `paths`, `started_at` | Un paso de actividad (pensamiento o herramienta). |
| `checklist` | Claude (`TodoWrite`), Codex (`todo_list`), ACP (`plan`) | `steps: [{title, status}]` | Plan del agente. |
| `subagent` | Claude (subagentes de `Task`), Codex (`collab_tool_call`) | Tarjetas de subagente con actividad y resultado | Equipo de subagentes del turno (ver §5). |
| `retrying` | Claude | `active`, `reason`, `attempt`, `max_retries`, `retry_delay_ms`, `error_status` | El motor reintenta una petición a la API. |
| `permission_request` | Claude, Codex (`app-server`), ACP, Approvals | `request_id`, `request_nonce`, `tool_name`, `detail`, `title`, `full`, `reason`, `paths`, `can_explain` | Pide al usuario permiso antes de actuar (modo seguro). |
| `question` | Antigravity (`ask_question`) | `questions`: preguntas con opciones y `allow_free_text` | El agente hace una pregunta al usuario; su siguiente mensaje es la respuesta. |
| `artifact` | Antigravity (`write_file` de un `.md` en `.gemini`) | `path`, `name` | Documento producido por el agente; la galería lo guarda por referencia. |
| `permission_resolved` | Loro (al responder un permiso) | `request_id`, `approved`, `code` opcional (p. ej. `unanswered`) | Todos los clientes que siguen el turno saben que el permiso se resolvió. No lo emite el motor. |
| `done` | Todos | `conversation_id`, `response` (texto limpio), `usage`, `attachments`, `duration_seconds` | Fin correcto del turno. |
| `error` | Todos | `message` (texto ya traducido) | Fin con fallo. Puede llegar en mitad de un turno (p. ej. `error` de Codex). |
| `cancelled` | Todos | `message` o `response` | El usuario detuvo el turno. |

Notas:

- `done` en `cli` y en ACP lleva `conversation_id` vacío o el de la conversación de Loro; en Claude y Codex, el id real.
- `usage` (de `done`) tiene, cuando el motor lo informa: `input_tokens`, `output_tokens`, `cache_read_input_tokens`,
  `cache_creation_input_tokens`, `new_tokens`, `processed_tokens`, `total_tokens` (= `new_tokens`), `cost_usd`,
  `context_tokens`, `context_window`. Significados en §5 y §6.
- Los eventos que no son de contenido (por ejemplo `status` con `state: "thinking"`) se guardan en el campo `steps` del
  último mensaje del asistente para que una conversación reabierta muestre los pasos.

### 4. Adaptadores: contrato, registro y capacidades

#### 4.1 `adapters/base.py`

**Propósito.** Define el contrato que cumple cada motor (`AgentAdapter`, un `Protocol` con `runtime_checkable`), las
capacidades declaradas (`AgentCapabilities`), el contexto de ejecución (`AgentRunContext`) y las instrucciones que
Loro antepone a cada mensaje.

**Archivos.** `adapters/base.py`.

**Piezas clave.**

- `SYSTEM_WRAPPER` / `SYSTEM_WRAPPER_EN`: texto que se antepone a cada prompt. Pide respuesta directa y concisa, sin
  tablas complejas si se va a leer en voz, y la línea exacta `[[SEND_FILE:/ruta/absoluta]]` para enviar archivos.
  Las dos versiones existen porque `tr()` elige según el idioma del servidor; ambas se reconocen al leer transcripciones.
- `VOICE_STYLE` / `VOICE_STYLE_EN`: se añaden solo cuando el turno se escucha (modo voz, VOZ-06): respuestas breves,
  pocas frases, sin listas ni bloques de código salvo que se pidan.
- `set_voice_mode(enabled)` fija en un `ContextVar` (`loro_voice_mode`) si el turno actual es de voz;
  `instructions_for_turn()` devuelve lo que se antepone: instrucciones comunes + estilo de voz si procede.
- `strip_wrapper(text)` quita de un prompt guardado lo que Loro antepuso (instrucciones y contexto de conocimiento,
  vía `knowledge_context.strip_context`). Se usa al leer transcripciones para no mostrar el andamiaje.
- `AgentCapabilities` (dataclass congelada), con estos indicadores:

| Capacidad | Por defecto | Significado |
|---|---|---|
| `supports_streaming` | `True` | Emite `delta` mientras escribe. |
| `supports_conversations` | `True` | Guarda conversaciones que se pueden reabrir. |
| `supports_models` | `True` | Lista modelos. |
| `supports_quotas` | `False` | Informa de cuotas (`get_usage`). |
| `supports_subagents` | `False` | Lanza subagentes con tarjetas propias. |
| `supports_artifacts` | `False` | Produce artefactos. |
| `supports_diff_revert` | `False` | Permite revisar y revertir cambios de archivos de un turno. |
| `supports_interactive_permissions` | `False` | Pide permiso al usuario antes de actuar. |
| `native_search` | `False` | Busca en sus propios transcripts al listar con consulta. |
| `keeps_workdir` | `False` | La conversación pertenece a una carpeta; abrirla mueve la sesión allí. |
| `read_only_mode` | `False` | Su modo plan es de solo lectura y lo hace cumplir el motor; permite dos turnos a la vez en un mismo proyecto (C-32). |
| `hears_while_running` | `False` | Escucha mensajes nuevos mientras trabaja (CAP-13). |

- `AgentRunContext` (dataclass): lo que Loro pasa a cada `stream_prompt`: `cfg` (configuración del servidor),
  `runtime` (diccionario compartido del turno activo: `text`, `status`, `steps`, `checklist`, `subagents`,
  `active_proc`, `active_stdin`, `cancel_requested`, `pending_permission_id`, `unread_cids`…), `download_registry`
  (rutas de descarga de archivos enviados), `load_state`/`save_state` (estado persistente del servidor),
  `add_recent_workdir`, `exec_lock` y `state_lock` (cerrojos), `system_wrapper` (instrucciones ya preparadas) y `extra`
  (banderas por turno: `detached`, `asks_owner`, `read_only`, `mcp`, `team_listens`, `local_ports`).
- `AgentAdapter` (Protocol): `engine_id`, `display_name`, `capabilities`, y los métodos `is_available(cfg)`,
  `stream_prompt(ctx, prompt, model, mode, effort, workdir, conversation_id, file_paths, file_suffix)` (generador de
  eventos), `conversation_workdir`, `list_conversations`, `read_messages`, `search_conversations`, `list_models`,
  `get_usage`, `compact_conversation`, `delete_conversation`.

**Flujo.** `stream_prompt` es el único punto de entrada de un turno. Los parámetros llegan ya resueltos por la tubería
(modelo, modo, esfuerzo, carpeta, id de conversación, archivos adjuntos y sufijo con referencias a ellos).

**Estado en disco.** Ninguno propio: cada adaptador decide dónde guarda lo suyo (ver sus secciones).

**Trampas.**

- `AgentRunContext.system_wrapper` debe contener el prefijo ya elegido por idioma; si se deja vacío, el motor no recibe
  instrucciones.
- `strip_wrapper` reconoce ambas versiones (español e inglés) para que cambiar el idioma no deje instrucciones visibles
  en transcripciones antiguas.

#### 4.2 `adapters/registry.py`

**Propósito.** Guardar una instancia por motor y resolverla por id.

**Archivos.** `adapters/registry.py`.

**Piezas clave.**

- `AdapterRegistry(data_dir)`: crea `CodexAdapter`, `ClaudeAdapter` y `OpenCodeAdapter` con el directorio de datos del
  servidor, y `AgyAdapter()` sin argumentos. Guarda un diccionario `_adapters` por `engine_id`.
- `get_adapter(engine_id)`: normaliza el id a minúsculas y, si no existe, **devuelve Antigravity (`agy`) por defecto**.
  Es la regla de respaldo: un id desconocido no falla, se atiende con `agy`.
- `list_engines_info(cfg)`: lista de `{id, name, available, capabilities}` para la pantalla de motores.
- `create_registry(data_dir)`: crea un registro **por servidor**. Añade los conectores cargados por `plugins.loaded()` y
  toma del registro global el adaptador de Antigravity y los conectores registrados con `register_adapter`
  (no los de Codex, Claude y OpenCode, que se crean de nuevo con la carpeta de datos del servidor).
- Un registro global `_default_registry` con alias `get_adapter`, `list_adapters`, `list_engines_info`,
  `register_adapter`, para código que no recibe el registro del servidor.

**Flujo.** Al arrancar, `create_registry` se llama con la carpeta de datos; las rutas consultan el adaptador con
`get_adapter(engine)` según el motor elegido en el chat.

**Trampas.**

- Un motor cuyo id no está en el registro se atiende en silencio con Antigravity. Si un conector no aparece, revisa que
  `plugins.load()` lo haya cargado (ver §15) antes de buscar otra causa.
- `create_registry` reutiliza adaptadores del registro global, pero **no** los de Codex, Claude y OpenCode (que se
  crean de nuevo con la carpeta de datos correcta).

#### 4.3 `engine_manifests.py` y `engines.py`

**`engine_manifests.py`** describe lo que Loro necesita saber de cada motor **sin importar su adaptador**:

- `EngineManifest` (dataclass congelada): `id`, `name`, `default_bin` (programa que se busca en el PATH si el dueño no
  ha escrito uno), `permissions` (valores permitidos del ajuste de permisos; el primero es el predeterminado),
  `summary`, `vendor`, `icon`.
- `BUILT_IN`:

| id | nombre | binario | permisos permitidos (el primero, predeterminado) |
|---|---|---|---|
| `agy` | Antigravity | `agy` | `auto`, `ask` |
| `codex` | Codex | `codex` | `workspace-write`, `read-only`, `danger-full-access` |
| `claude` | Claude Code | `claude` | `acceptEdits`, `auto`, `bypassPermissions` |
| `opencode` | OpenCode | `opencode` | `auto`, `plan` |

- `register(manifest)` / `unregister(id)`: los conectores añaden o quitan manifiestos; `unregister` **no** quita los
  integrados (`is_built_in`). `NAMES` es un diccionario de nombres que se actualiza en sitio para que los módulos que lo
  importan lo vean.
- `ids()`, `get(id)` (lanza `KeyError` si no existe).

**`engines.py`** no tiene lógica: es el punto de entrada público que reexporta funciones de `agy_conversations`,
`agy_session_changes`, `agy_transcripts`, `engine_messages`, `engine_processes` y `engine_projects` para que las rutas y
los adaptadores importen de un solo sitio (`from ..engines import ...`). Su `__all__` lista las funciones
reexportadas.

**Trampas.**

- Los permisos de `EngineManifest.permissions` son **valores de configuración** que cada adaptador interpreta a su manera
  (p. ej. Claude traduce `acceptEdits`, `auto`, `bypassPermissions` a sus modos de CLI); no son lo mismo que el modo del
  chat (`auto`, `plan`, `accept-edits`, ver §5).

### 5. Motor Claude Code

**Propósito.** Ejecutar el CLI `claude` en modo `-p` con salida `stream-json` y traducir sus líneas JSON a eventos Loro.
Lee y escribe el historial de Claude Code (sus transcripts), así que una conversación de Claude se puede reabrir desde
Loro aunque se haya empezado en la terminal.

**Archivos.**

- `adapters/claude.py` (1174 líneas): adaptador `ClaudeAdapter` y todas las funciones de traducción.
- `adapters/claude_notices.py`: bloques `<task-notification>` (avisos de fin de subagente).
- `adapters/claude_subagents.py`: lectura de los ficheros de subagentes y actividad.
- `subagents.py` (nivel superior): `SubagentTracker`, tarjetas de subagente comunes a motores.
- `adapters/codex_changes.py`: reutilizado para revisar los cambios de archivos de Claude (formato `fileChange`).
- `adapters/usage.py`: cuotas (ver §11).

#### 5.1 Localizar el binario

- `resolve_claude_bin(cfg)`: si el dueño ha configurado un binario (`cfg.engine("claude").bin`) o existe la variable
  `LORO_CLAUDE_BIN`, lo busca con `shutil.which`; si no existe, devuelve `None` (no cae al autodetectado).
- `detect_claude_bin()`: busca `claude` en el PATH y en `/opt/homebrew/bin`, `/usr/local/bin`, `~/.local/bin` y
  `~/.claude/local/claude`.
- `ClaudeAdapter.is_available(cfg)` = `resolve_claude_bin(cfg) is not None`.

#### 5.2 Lanzamiento del CLI

Argumentos base (`_run`):

```
claude -p --output-format stream-json --verbose --include-partial-messages --permission-mode <modo>
```

y, según el turno:

| Condición | Argumento añadido |
|---|---|
| Modo seguro escuchando (`asking`) o equipo que escucha | `--input-format stream-json` (el mensaje entra como línea JSON y se pueden escribir más mensajes) |
| Modo seguro que pregunta | `--permission-prompt-tool stdio` (Claude pide permisos por su salida y Loro responde por la entrada) |
| Conversación existente | `--resume <session_id>` |
| Modelo distinto de `default` | `--model <alias>` |
| Esfuerzo válido | `--effort low\|medium\|high\|xhigh\|max` |
| Adjuntos | `--add-dir <carpeta de cada adjunto>` |
| Turno de solo lectura (`read_only`) | `--tools=Read,Glob,Grep`, `--disallowedTools=Edit,Write,MultiEdit,NotebookEdit,Bash`, `--strict-mcp-config` |
| Herramientas de Loro (`mcp`) | `--mcp-config <config>` y `--allowedTools=mcp__loro,...` |

Otros detalles del lanzamiento:

- El **prompt** se escribe en un fichero temporal (o, en modo escucha, como línea JSON por la entrada estándar) con
  `ctx.system_wrapper` + prompt + `file_suffix`. No se construye ninguna línea de shell.
- El proceso corre en el directorio del proyecto, con `project_secrets.environment(project)` (secretos del proyecto,
  ver §12) y en su propio grupo de procesos (`process_group_kwargs`) para poder terminarlo entero.
- El tamaño máximo de línea de la salida es de 16 MiB (`limit`).

#### 5.3 Modos de permiso

`_permission_mode(chat_mode, safe_mode, configured)`:

| Modo del chat | Modo seguro | Resultado (`--permission-mode`) |
|---|---|---|
| `plan` | (cualquiera) | `plan` |
| (cualquiera) | sí | `manual` (Claude pregunta antes de actuar) |
| `accept-edits` | no | `acceptEdits` |
| `auto` | no | `bypassPermissions` si el dueño lo configuró así; si no, `auto` |
| otro | no | el configurado si está en `PERMISSION_MODES` (`acceptEdits`, `auto`, `bypassPermissions`, `dontAsk`, `plan`); si no, `acceptEdits` |

Además, un turno **separado** (`detached`) que no tiene dueño al que preguntar (el principal del orquestador, una
prueba de capacidad) se trata como `plan` cuando el modo seguro está activo (`silent`). Un ejecutor de un encargo sí
puede preguntar al dueño a través de su orquestación (`asks_owner`).

#### 5.4 Traducción de la salida (`_run`)

Cada línea JSON de Claude se clasifica por `type` (`_run`):

| Línea de Claude | Acción de Loro |
|---|---|
| `control_request` | `_answer_control`: si es `can_use_tool`, crea una petición de permiso (`approvals.ask`) y emite `permission_request`; `AskUserQuestion` se deniega con «pregunta en la respuesta»; otros se responden con error «no soportado». |
| `control_cancel_request` | `approvals.cancel(request_id)`. |
| `system/init` | Guarda `conversation_id` (UUID real) y emite `init` con modelo y carpeta. |
| `system/api_retry` | Emite `retrying` (`retry_event`) con motivo y número de intento. Al recibir de nuevo progreso (`stream_event`, `assistant`, `user`, `result`) emite `retrying` con `active: false`. |
| `stream_event` / `text_delta` | Emite `delta` con el texto nuevo, después de filtrar los bloques `<task-notification>` (`NoticeStream`). |
| `stream_event` / `message_stop` | Vacía el resto del filtro de avisos y lo emite como `delta`. |
| `assistant` / `thinking` | Añade un paso `thought` y emite `status` con `state: "thinking"`. |
| `assistant` / `tool_use` | `_tool_started`: `TodoWrite` → `checklist`; `Task`/`Agent` → nuevo subagente (`tracker.start`); los demás → paso `tool` y `status` con `state: "tool"`, `step_state: "RUNNING"`. |
| `assistant` con `parent_tool_use_id` | Actividad de un subagente (`_feed_subagent`): sus palabras **no** entran en la respuesta. |
| `assistant` con `error` o `is_api_error_message` | Un error de la API escrito como mensaje (límite del plan, sesión caducada): su texto se guarda como `api_error` y no entra en la respuesta; una respuesta normal posterior lo borra. |
| `user` / `tool_result` | `_tool_finished`: cierra el paso (`DONE` o `FAILED`), con la salida de Bash (hasta 8000 caracteres). Si es el resultado de un `Task`, cierra la tarjeta de subagente. Si un `SendMessage` despertó a un subagente (`resumedAgentId`), abre una tarjeta con el id de esa llamada. |
| `user` con un informe devuelto (`origin.handback`, o el texto `<agent-message>`) | Cierra la tarjeta de ese agente con el informe que devolvió. |
| `rate_limit_event` | Guarda los límites del plan (`_save_rate_limits`) para servirlos entre turnos. |
| `result` | Guarda el resultado final; si la entrada está abierta, la cierra. Con subagentes aún trabajando en segundo plano, abre el paso `wait_background_subagents` (`BackgroundWait`): Claude Code sigue vivo hasta que acaban y cada fin abre un mini turno propio (más mensajes y más líneas `result`). El paso cuenta los que quedan y se cierra con el último. |

Al terminar el proceso:

- Si hubo cancelación → `cancelled`.
- Si no hay `result`, o `result.is_error`, o no hay `conversation_id`, o quedó un `api_error` → `error` con ese
  `api_error`, el mensaje del resultado, los `errors`, o los últimos 2000 bytes de `stderr`, en ese orden (un límite del
  plan pasa a la tarjeta de cuota por `classify_error`).
- Si el tiempo de silencio se agota (`TimeoutError`) → `error` «no respondió en N segundos».
- Si el proceso no arranca (`OSError`, `ValueError`, `KeyError`) → `error` «no se pudo ejecutar».

Al final (correcto), el adaptador:

1. Toma la respuesta final (`response` o `result.result`) y quita los avisos internos (`split_notices`).
2. Si el prompt era `/compact` y no hubo texto, pone «Conversación compactada».
3. Extrae los `[[SEND_FILE:…]]` (`extract_send_files`) y devuelve los adjuntos.
4. Calcula el uso (ver §5.6).
5. Si el turno no es `detached`, y la conversación activa sigue siendo esta, actualiza el estado: `conversation_id`,
   carpeta reciente, `turns` y `total_tokens`.
6. Añade el id a `runtime["unread_cids"]` (marca de no leído) y emite `done`.

#### 5.5 Conversaciones

- **Fuente de verdad**: los transcripts JSONL de Claude Code en `~/.claude/projects/*/<uuid>.jsonl` (o en
  `CLAUDE_CONFIG_DIR`). Loro **no guarda su propia copia**.
- `_transcript_files()` / `_find_transcript(id)`: solo cuentan los nombres que son UUID válidos.
- `_read_transcript(path, with_subagents)`: convierte el JSONL en `{id, title, workdir, updated_at, messages}`:
  - Ignora entradas de sidechain (`isSidechain`) y `isMeta`; trata `isCompactSummary` como «compactada» (marca el siguiente
    mensaje del usuario con `compacted: true`).
  - Quita los envoltorios de sistema (`<command-…>`, `<system-reminder>`, `<task-notification>`, `Caveat:`) con `_is_noise`.
  - Agrupa en un mismo mensaje del asistente los fragmentos de texto consecutivos (Claude escribe una línea por bloque).
  - Guarda `steps` (pensamientos y herramientas con `started_at`/`ended_at`) y `tokens`/`processed_tokens` por respuesta.
  - Convierte las horas UTC a local (`_local_minute`, C-15).
  - El título sale de `custom-title`, `ai-title` o `summary`; si no hay, de `generate_smart_title` del primer prompt.
- `_hidden()` / `_hide(id)` / `delete_conversation`: «borrar» una conversación de Claude solo la **oculta en Loro**
  (`claude-hidden.json` en la carpeta de datos). El transcript no se toca.
- `_recent_sessions(limit)`: ordena por fecha de modificación del fichero y parsea hasta `limit` (200 si hay consulta).
- `search_conversations` / `_search_snippet`: busca en el texto de los mensajes (último primero) y en el título.
- `conversation_workdir(id)` devuelve la `workdir` del transcript.
- `read_messages(…, limit)`: aplica `strip_title_blocks` y `extract_send_files` a cada respuesta del asistente.
- `read_session_patches(cfg, id)`: reconstruye los cambios de archivo (`Edit`, `Write`, `MultiEdit`, `NotebookEdit`
  con `toolUseResult.structuredPatch`) como items `fileChange` y los devuelve como `CodexChanges`, para revisar y
  revertir (`supports_diff_revert`).

#### 5.6 Uso de tokens y contexto

- `new_tokens` = `input_tokens` + `cache_creation_input_tokens` + `output_tokens` (lo que realmente se ha procesado de
  nuevo).
- `processed_tokens` = lo anterior + `cache_read_input_tokens`.
- `total_tokens` = `new_tokens`.
- `context_tokens` = tokens de la última petición (`_context_tokens` sobre el `usage` del último `assistant`); `context_window`
  = el mayor `contextWindow` de `modelUsage`. Con esto se calcula el porcentaje de memoria de la conversación.
- `cost_usd` se añade solo si el resultado trae `total_cost_usd`.

#### 5.7 Modelos

`list_models` devuelve `default` y, por cada alias (`opus`, `sonnet`, `haiku`, `fable`), el alias y sus variantes
`alias@nivel` para `low`, `medium`, `high`, `xhigh`, `max`. El `@nivel` se separa en `_run` y se convierte en `--effort`.

#### 5.8 Subagentes

- Una llamada `Task`/`Agent` de Claude abre una **tarjeta de subagente**. `SubagentTracker` (`subagents.py`) la sigue:
  `start`, `action` (cada herramienta del subagente), `usage` (tokens de sus mensajes), `said` (sus palabras, que no van
  a la respuesta), `finish` (con el informe o `failed`), y `close(failed)` al terminar el turno (un turno cortado deja
  los subagentes como fallidos).
- `due()` devuelve los cambios que esperaban turno para salir (emisión limitada por `EMIT_INTERVAL`).
- Los avisos `<task-notification>` (`claude_notices.py`) dicen cómo terminó un subagente lanzado en segundo plano; su
  resultado (`result`) y su `summary` se usan como informe. `notice_failed` decide si fue fallido por su `status`.
- `claude_subagents.py`: `subagent_files(session_path)` localiza los ficheros de cada subagente del turno;
  `enrich(...)` completa la tarjeta con su actividad leída del fichero; `activity_of(session, task_id)` devuelve sus
  últimas acciones (oldest first), que sirve para la pestaña de actividad de un subagente.
- Subagentes en una conversación ya guardada: `_read_transcript(..., with_subagents=True)` añade `subagents` a cada
  respuesta.

#### 5.9 Inyección de mensajes mientras trabaja (CAP-13)

`inject_message(runtime, text)` escribe un mensaje de usuario como línea JSON en la entrada estándar del proceso activo
(`runtime["active_stdin"]`). Devuelve `False` si el proceso no escucha, si ya cerró la entrada o si falla la escritura: en
ese caso el mensaje espera en la bandeja del ejecutor. Solo funciona cuando el turno se lanzó con `--input-format
stream-json` (modo seguro o equipo que escucha).

#### 5.10 Pedir permiso

Con modo seguro, `approvals.Approvals` (§10) mantiene **una petición en pantalla a la vez**. `_answer_control` crea la
petición; cuando el usuario responde, `reply(approved)` escribe un `control_response` con `behavior: allow`
(con el `updatedInput` original) o `deny` (con el mensaje de rechazo). `AskUserQuestion` no se puede mostrar, así que se
deniega con la indicación de preguntar en la respuesta.

#### 5.11 Errores y trampas de Claude Code

- Un `api_retry` sin reenviarlo deja el turno parado a la vista; por eso se emite `retrying`.
- Las horas del transcript están en UTC y se convierten con `_local_minute`.
- Los mensajes de usuario que Claude inserta solos (comandos, avisos, recordatorios) se filtran; si cambia su forma, el
  historial puede mostrar ruido.
- `compact_conversation` **no** se ejecuta desde la API: `/compact` se envía como mensaje (el adaptador lanza el turno
  normal y Claude lo compacta).
- Borrar una conversación de Claude no borra su transcript; solo la oculta en Loro.
- Un turno de Claude con `read_only` pierde Bash y la edición, aunque el modo sea `auto`; el lanzamiento usa una lista
  de herramientas permitidas, no una lista de denegadas (ORC-05).

### 6. Motor Codex

**Propósito.** Ejecutar Codex CLI en dos modos: `codex exec --json` (sin preguntas, aprobaciones desactivadas) y
`codex app-server` (con preguntas de permiso, modo seguro). Guarda una copia propia de cada conversación en
`codex-sessions/<uuid>.json`, y además lee las conversaciones nativas de Codex a través del app-server.

**Archivos.**

- `adapters/codex.py` (998 líneas): `CodexAdapter` y funciones auxiliares.
- `adapters/codex_app.py` (123 líneas): traduce las notificaciones del app-server a los mismos eventos que `exec --json`
  y resuelve las aprobaciones.
- `adapters/codex_changes.py` (243 líneas): revisión y reversión de parches de archivos (ver §6.6).
- `mcp_grants.py` (nivel superior): concesiones de herramientas MCP para los turnos (`McpGrants`).

#### 6.1 Localizar el binario

`resolve_codex_bin(cfg)` sigue el mismo patrón que Claude (configurado o `LORO_CODEX_BIN`, si no `detect_codex_bin`
que busca en PATH, `/opt/homebrew/bin`, `/usr/local/bin` y `~/.local/bin`).

#### 6.2 Dos formas de lanzarlo

| Modo | Cuándo | Comando |
|---|---|---|
| `exec` | Por defecto (no modo seguro, o modo plan, o encargo sin dueño) | `codex exec -c approval_policy="never" -c sandbox_mode="<sandbox>" [resume <id>] --json --skip-git-repo-check [--model=<slug>] [-c model_reasoning_effort="<nivel>"] [--image …] [MCP…] [<id>] -` |
| `app-server` | Modo seguro (`asking`) | `codex app-server --listen stdio://`, con `thread/start` o `thread/resume` y `turn/start` por JSON-RPC |

- `sandbox` = `read-only` si el modo es seguro o `plan`; si no, el ajuste del motor (`workspace-write`,
  `read-only` o `danger-full-access`).
- El prompt se escribe en un fichero temporal (`exec`) o como texto de `turn/start` (app-server), con las imágenes del
  turno como `localImage`.
- `-c sandbox_workspace_write.network_access=true` se añade si el ejecutor tiene `local_ports` (C-76), para poder abrir
  puertos locales.
- Las herramientas MCP de Loro se registran **solo para ese turno** con `-c mcp_servers.loro.*` (sin tocar
  `~/.codex`); `approval_policy="never"` exige `default_tools_approval_mode="approve"` para que las llamadas MCP no se
  rechacen.
- `exec` no puede preguntar nada; por eso el modo seguro usa siempre el app-server.

#### 6.3 Traducción de `exec --json`

`_exec_events` lee las líneas JSON y `_run` las interpreta:

| Evento de Codex | Acción |
|---|---|
| `thread.started` | Guarda `conversation_id` (UUID) y emite `init`. |
| `item.completed` con `agent_message` | Emite `delta` con el mensaje (separado por línea en blanco del anterior). |
| `item.started` / `item.updated` / `item.completed` | Plan (`todo_list`) → `checklist`. Razonamiento (`reasoning`) → `status` con `state: "thinking"` (acumula el resumen). Comando, cambio de archivo, herramienta MCP, búsqueda web, subagente (`collab_tool_call`) → `status` con `state: "tool"`, `step_state` `RUNNING`/`DONE`/`FAILED` y `output`/`exit_code` en comandos. |
| `turn.completed` | Guarda el `usage`. |
| `error` / `turn.failed` | Guarda el mensaje de error. |

El `step_index` de cada evento apunta a `steps[]` del turno; cada item se identifica por `id`
(`step_indexes`), de modo que las actualizaciones reemplazan el paso en lugar de añadir otro.

Al terminar (`exec`):

- Cancelado → `cancelled`.
- Código de salida distinto de cero, sin `usage`, o sin `conversation_id` → `error` con `error`, o las últimas 2000
  bytes de `stderr`, o «Codex terminó sin completar el turno (código)».
- Correcto → guarda la sesión (ver §6.5), actualiza el estado (salvo `detached`) y emite `done`.

#### 6.4 Uso de tokens

`codex_usage_totals(usage)`: Codex informa `input_tokens` **incluyendo** la parte cacheada; por eso
`new_tokens = input − cached + output` y `processed_tokens = input + output`. `total_tokens = new_tokens`.
Si el `exec` no trae el contexto, `_rollout_context` lo lee de la última entrada `token_count` del fichero de sesión
de Codex (`~/.codex/sessions/*/*/*/rollout-*<id>.jsonl`), leyendo solo los últimos 200 KB.

#### 6.5 Conversaciones y copia propia

- **Copia propia**: `codex-sessions/<uuid>.json` (escritura atómica con fichero temporal y `replace`). Contiene
  `id`, `workdir`, `title`, `updated_at`, `messages` y, si se ha borrado en Loro, `hidden: true`.
- **Conversaciones nativas**: `_resolve_session` y `list_conversations` consultan `thread/read` y `thread/list` del
  app-server (sin límite fijo: pagina con `nextCursor` hasta `limit` visibles). Una conversación nativa (`external: true`)
  se lee con `thread/turns/list` (`read_messages`), con respaldo en `thread/read` si el motor es antiguo.
- Si la conversación tiene copia propia y no es externa, `read_messages` usa solo la copia.
- `_thread_session` obtiene título (`name` o primer prompt limpio), carpeta (`cwd`) y `updatedAt`.
- `delete_conversation`: escribe `{id, hidden: true}` en la copia propia. No borra el hilo de Codex.
- `conversation_workdir`: la carpeta de la conversación (`workdir`).

#### 6.6 Cambios de archivos (`codex_changes.py`)

- `read_rollout_patches(path)`: lee del fichero de sesión de Codex los ítems `FileChange` completados y los eventos
  `patch_apply_end` con éxito, y los convierte en items `fileChange` (por id de parche, sin repetir). Quien la llama
  (`read_session_patches`) solo le pasa ficheros bajo `~/.codex/sessions` o `archived_sessions`.
- `CodexChanges(workdir, turns)`: calcula por archivo el diff antes/después y permite **revertir** (`_reverse_update`
  aplica el diff inverso; `_replace_file` escribe de forma segura). Se usa para la vista de cambios de Claude y de Codex.
- `read_session_patches` (en `CodexAdapter`): primero intenta el fichero de sesión; si no hay, reconstruye con
  `thread/turns/list`, y si el motor es antiguo, con `thread/read`.

#### 6.7 Compactar y cuotas

- `/compact` con conversación: `_compact_thread` abre un app-server, reanuda el hilo (`thread/resume`), lanza
  `thread/compact/start` y espera `turn/completed` (300 s como máximo). Emite `init`, `delta` «Conversación compactada.» y
  `done` sin consumo.
- `get_usage`: `account/rateLimits/read`; si no existe (motores antiguos), lee los `rate_limits` de los últimos 5
  ficheros de sesión (`_latest_rollout_quotas`). Las ventanas se nombran con `window_label` (p. ej. «5h»).

#### 6.8 Trampas de Codex

- `exec` no pregunta: con modo seguro **debe** usarse el app-server; cambiar esa condición rompe las aprobaciones.
- `input_tokens` de Codex incluye lo cacheado: sumarlo tal cual infla el consumo.
- `CODEX_HOME` cambia dónde busca los ficheros de sesión (`~/.codex` por defecto).
- `delete_conversation` no borra nada en Codex: solo se oculta en Loro.
- En el app-server, un error con `willRetry` se ignora (es un reintento interno), así que no aparece como fallo.

### 7. Motor OpenCode

**Propósito.** Ejecutar `opencode run --format json` y leer sus eventos JSON; listar y leer sesiones con el CLI
`opencode` (`session list`, `export`, `db`, `api`).

**Archivos.** `adapters/opencode.py` (1088 líneas): `OpenCodeAdapter` y funciones auxiliares, más la consulta de cuota
de OpenRouter (`_read_openrouter_key`, `_fetch_openrouter_usage`).

#### 7.1 Binario y versiones

- `resolve_opencode_bin(cfg)`: configurado o `LORO_OPENCODE_BIN`, si no `detect_opencode_bin` (PATH, `~/.opencode/bin`,
  `/opt/homebrew/bin`, `/usr/local/bin`, `~/.local/bin`).
- `run_flags(binary)`: lee una vez (y cachea por fecha de modificación del binario) las opciones largas que acepta
  `opencode run --help`. Las versiones cambian: la 2 quitó `--dir` y `--variant` (el modelo pasa a ser
  `proveedor/modelo#variante`). Si la ayuda no se puede leer, usa `--dir` y `--variant`.
- `_run_capture` escribe la salida en un fichero temporal (no en una tubería), porque una versión concreta trunca la
  salida grande por tubería (comentario del código: 1.19.6).

#### 7.2 Lanzamiento

```
opencode run --format json --thinking [--dir <proyecto>] [--session <id>]
  [--model <modelo> [--variant <variante>] | --model <modelo#variante>]
  (--agent plan | --agent build --auto) [-f <adjunto>]...
```

- El prompt se escribe en un fichero temporal que se pasa como entrada estándar (`stdin`).
- Modo **seguro o plan** → `--agent plan` (solo lectura). Modo **auto** → `--agent build --auto`.
- Solo se aceptan los modos `auto` y `plan`; `accept-edits` devuelve el error «OpenCode admite los modos Auto y Plan».
- Con MCP de Loro, la variable `OPENCODE_CONFIG` apunta a una configuración que **se fusiona** con la del usuario
  (solo para ese turno).
- El `/compact` como mensaje con conversación se resuelve con `compact_conversation` (`api POST
  /api/session/<id>/compact`), sin lanzar un turno.

#### 7.3 Traducción de eventos

Cada línea JSON de `opencode run` tiene `type` y `part`:

| Evento | Acción |
|---|---|
| Primer `sessionID` sin conversación | `init` con el id de sesión y la carpeta. |
| `text` (no sintético) | `delta`; separa con línea en blanco cuando cambia el `messageID`. |
| `reasoning` | Paso `thought` y `status` con `state: "thinking"`. |
| `tool_use` | `_tool_step` normaliza el nombre (`bash`/`shell` → `run_command`, `edit`/`write`/`patch`/`multiedit` → `edit_file`, `read` → `view_file`, `glob` → `find_files`, `grep` → `grep_search`, `webfetch` → `read_url`, `websearch` → `search_web`, `task` → `invoke_subagent`, `todowrite` → `update_checklist`). El mismo id de llamada reemplaza su paso. Emite `status` (y `checklist`, `subagent` según `_activity_events`). |
| `step_finish` | Acumula tokens: `input` + escritura de caché → nuevos; lectura de caché aparte; `output` + `reasoning` → salida; `cost` si viene. |
| `error` | Guarda el mensaje y corta el bucle. |

Al terminar: si hay error, código distinto de cero o sin sesión → `error` (mensaje, o últimas 2000 bytes de `stderr`).
Si hay JSON mal formado → `error` «respuesta incompleta». Si no hay texto → `error` «sin respuesta». Si todo va bien,
`done` con `usage` (`new_tokens` = entrada nueva + salida; `processed_tokens` = lo anterior + lectura de caché;
`cost_usd` solo si el motor lo informó).

#### 7.4 Conversaciones

- **Fuente de verdad**: el propio OpenCode. Se listan sesiones con `api GET /api/session` (versión 2), o con
  `db "select … from session"`, o con `session list --format json` como último recurso. Se excluyen las sesiones
  archivadas y las hijas (`parent_id`).
- `_session_info` busca una sesión por id (SQL con comillas escapadas; el comentario del código avisa de no quitar el
  escape). Si la base no responde, usa `session export`.
- `read_messages` usa siempre `session export` (JSON completo, hasta 90 s); `_export_messages` convierte partes de texto,
  herramientas y adjuntos.
- `search_native_conversations` busca en el texto de las partes con una consulta SQL sobre `part` (5 s), y si falla,
  busca en el título.
- `delete_conversation`: `session delete <id>` **borra la sesión en OpenCode**, a diferencia de Claude y Codex.
- `conversation_workdir`: el `directory` de la sesión.
- `list_models`: `models --verbose`, con respaldo en `models`.

#### 7.5 Cuota

`get_usage` lee la clave de OpenRouter de `~/.local/share/opencode/auth.json` (o `XDG_DATA_HOME`) o de la variable
`OPENROUTER_API_KEY`, y consulta `https://openrouter.ai/api/v1/key` (6 s). **Es una llamada de red externa** que
envía la clave del dueño a OpenRouter; no hay más consultas de cuota de OpenCode. Si no hay clave, no hay cuota.

#### 7.6 Trampas de OpenCode

- Borrar desde Loro borra la sesión de OpenCode de verdad.
- Solo dos modos; cualquier otro produce error antes de lanzar nada.
- Las opciones del CLI cambian entre versiones: no añadas flags sin consultar `run_flags`.
- Un `error` dentro del flujo corta la lectura, pero el proceso se espera hasta su fin o hasta el tiempo de silencio.

### 8. Antigravity (`agy`)

**Propósito.** Motor de Google (CLI `agy`). Es el motor **por defecto** y el respaldo del registro (§4.2). Lee sus
conversaciones desde las carpetas de Antigravity CLI y de la aplicación de escritorio.

**Archivos.**

- `adapters/agy.py` (1057 líneas): `AgyAdapter`, decodificación de uso (protobuf), subagentes y bucle del turno.
- `agy_conversations.py`: listados de conversaciones de escritorio y CLI, carpeta de trabajo, títulos.
- `agy_transcripts.py`: lectura de transcripciones y búsqueda; `agy_question_items` convierte preguntas.
- `agy_session_changes.py`: cambios de archivos del turno reconstruidos desde `transcript_full.jsonl`, y reversión.
- `engine_processes.agy_env()`: entorno para `agy` (sin variables de PyInstaller).

#### 8.1 Rutas de datos (no son de Loro)

| Ruta | Contenido |
|---|---|
| `~/.gemini/antigravity-cli/conversations/<id>.pb` o `.db` | Conversaciones de la CLI |
| `~/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/transcript.jsonl` (y `transcript_full.jsonl`) | Transcripción; la versión completa guarda las ediciones |
| `~/.gemini/antigravity-cli/conversation_summaries.db` | Resúmenes y relación padre-hijo de subagentes |
| `~/.gemini/antigravity-cli/conversations/<id>.db` | Tokens por conversación (`_decode_gen_metadata_usage`) |
| `~/.gemini/antigravity/conversation_summaries.db`, `~/.gemini/antigravity/brain/…` | Aplicación de escritorio |

#### 8.2 Lanzamiento

```
agy -p "<instrucciones + contexto + prompt + adjuntos>" --output-format stream-json --model <modelo>
    --print-timeout <7 días>s
    [--input-format stream-json]            (modo seguro)
    [--dangerously-skip-permissions]        (si no hay modo seguro ni permiso «ask»)
    [--mode auto|plan|accept-edits] [--effort <nivel>] [--sandbox] [--conversation <id>]
```

- `--print-timeout` se fija muy lejos a propósito: el límite real es el **silencio** (`timeout_seconds + 15`).
- `--effort` se omite si el modelo lleva el esfuerzo en su id (`…-low`) o es `orchestrator`
  (`model_accepts_effort`), porque `agy` rechaza la combinación.
- Si la conversación no existe en la CLI pero sí en el escritorio, Loro **no la reanuda**: antepone a la
  primera petición un resumen de los últimos 8 mensajes («Contexto previo de la conversación en Antigravity
  Desktop») y empieza una conversación nueva.
- stderr va a un fichero temporal, no a una tubería, para que un `agy` locuaz no bloquee el proceso.
- Un error al lanzar (programa inexistente o prompt demasiado largo para `argv`, ORC-12) → `error` «No se pudo
  iniciar agy».

#### 8.3 Traducción de la salida

Líneas JSON con campo `event`:

| `event` | Acción |
|---|---|
| `init` | `init` con `conversation_id` (y modelo y carpeta). |
| `permission_request` | Marca el permiso pendiente y emite `permission_request` con nonce. |
| `step_update` | Según `step_type`: `agent_response` con `text_delta` → `delta`. Otros pasos → `status` (con `step_state`, `tool_name`, `detail`, `output` de hasta 8000 caracteres, `command`, `paths`, `exit_code`). Además: `update_steps` → `checklist`; `ask_question` → `question`; `invoke_subagent` → `subagent` (id `step:<índice>`); `write_file` de un `.md` dentro de `.gemini` → `artifact`. Los tipos `user_input`, `system_message`, `ephemeral_message`, `checkpoint`, `planner_response` no se muestran. |
| `result` | Fin del turno: guarda modelo, modo, esfuerzo y carpeta (salvo `detached`), la conversación, el título propuesto (`custom_titles`, con el primer prompt si no hay), el uso (diferencia de la base de datos antes y después, `_decode_…`), y emite `done` con los subagentes actualizados. Si el resultado es `ERROR` sin texto, o con texto pero su error es un límite del plan o una sesión caducada (`classify_error`) → `error`. |

Si el proceso termina sin `result`: código distinto de cero → `error` con stderr; código cero → `done` con el texto
acumulado. Si el silencio supera el límite → se termina el árbol de procesos y `error` «Agotado el tiempo (N s)».

Mientras el turno corre, cada 1,4 s se sondean los subagentes en `conversation_summaries.db` (`_read_agy_subagents`,
`_sync_subagents`); si cambian, se emite `subagent` y un `status` con `state: "subagents"`, y eso cuenta como
actividad (no hay corte por silencio).

#### 8.4 Uso, contexto y cuota

- `read_agy_conversation_usage(id)` suma los tokens de la conversación y de sus hijos (BFS sobre
  `conversation_summaries.db`), leyendo `conversations/<id>.db`. Se toma una lectura antes y otra después del turno,
  y `d_in`, `d_out`, `d_cache` son la diferencia.
- `new_tokens` = `d_in + d_out`; `processed_tokens` = `new + d_cache`.
- `read_agy_context_tokens(id)` lee el tamaño del contexto que lleva la conversación (`context_tokens`).
- Cuota: `agy usage` (líneas separadas por tabulador: grupo, ventana, % restante, fecha de reinicio).
- `list_models`: `agy models` (id y nombre por tabulador o espacio).

#### 8.5 Preguntas, permisos y aprobaciones

- Modo seguro (o `permission == "ask"`): `--input-format stream-json` y stdin abierto; las aprobaciones pasan por
  el teléfono (`permission_request`). El `pending_permission_id` **pausa el reloj de silencio**: el usuario puede
  tardar.
- Sin modo seguro: `--dangerously-skip-permissions`. La ejecución no pide nada.
- `ask_question`: la pregunta se muestra como tarjeta; la respuesta del usuario es su siguiente mensaje (CAP-10).

#### 8.6 Conversaciones, listado y reversión

- `list_recent_conversations(cfg, limit)`: une conversaciones de la CLI (ficheros `.pb`/`.db` o carpetas `brain`) y de
  `conversation_summaries.db`; ignora prompts internos conocidos (inferencia de backend, transcripciones de
  resumen…).
- `read_conversation_messages(id, registry, limit)`: lee `transcript.jsonl` (o el completo); quita envoltorios
  (`_clean_user_transcript_content`), extrae adjuntos del usuario y `[[SEND_FILE:…]]`, y separa preguntas.
- `search_conversations_content`: busca en las transcripciones.
- `get_session_changes(id, workdir)`: reconstruye por archivo las operaciones `edit_file`/`write_file` de
  `transcript_full.jsonl` (campos `Target`/`Replacement`, `CodeEdit`…) y genera el diff. Funciona sin Git.
- `revert_session_file_changes(id, ruta)`: revierte las ediciones de un archivo deshaciendo sus operaciones; si no
  hay cambios, devuelve «No se han encontrado cambios de esta sesión para revertir».
- `compact_conversation`: `agy conversations compact --yes [id]`. `delete_conversation`: `agy conversations clean
  --yes <id>` (con el nombre base del id, para no salir de la carpeta).

#### 8.7 Trampas de Antigravity

- Loro no reanuda conversaciones solo de escritorio: las copia como contexto y empieza una nueva.
- `--effort` con modelos `…-low` o `orchestrator` rompe el turno; ya está controlado, no lo quites.
- El reloj de silencio se pausa durante un permiso pendiente, pero **no** durante el sondeo de subagentes: si los
  subagentes cambian, cuentan como actividad.
- Las cifras de tokens dependen de leer las bases de datos de Antigravity antes y después del turno: si el proceso
  escribe tarde, la diferencia puede salir a cero y el uso no se muestra.

### 9. Conectores genéricos: CLI y ACP

#### 9.1 `adapters/cli.py` — «un comando por mensaje»

**Propósito.** Clase base para un conector que ejecuta un comando por mensaje y muestra lo que imprime. Es la forma más
simple de añadir un agente.

**Cómo se usa.** Subclase con `manifest` (un `EngineManifest`), implementa `command(binary, prompt, model, mode)` que
devuelve la lista de argumentos (nunca una línea de shell) y expón la clase como `ADAPTER` en
`<datos>/connectors/<archivo>.py`.

**Flujo (`stream_prompt`).**

1. Resuelve el binario (`binary(cfg)`: configurado o `default_bin` en el PATH). Si no está, `error`.
2. Con el cerrojo de ejecución: calcula carpeta (`workdir`, estado o `default_workdir`), pone el estado en curso y lanza
   el proceso con `project_secrets.environment(carpeta)`, stdin cerrado (`DEVNULL`), y salida y errores juntos.
3. Lee la salida en trozos de 4096 bytes y emite `delta` por cada trozo. El límite es de **silencio**
   (`timeout_seconds`, 900 por defecto).
4. Al final: si se canceló → `cancelled` con la respuesta; código distinto de cero → `error` «terminó con código N»;
   si no → `done` con `conversation_id: ""`.
5. Timeout → `error` «superó el tiempo límite»; no arranca → `error`; siempre termina el árbol de procesos.

**Capacidades.** Por defecto `supports_conversations=False` y `supports_models=False`: no guarda conversaciones, no
lista modelos ni cuotas. Todas las consultas (`list_conversations`, `read_messages`…) devuelven vacío;
`compact_conversation` y `delete_conversation` lanzan error.

**Trampa.** Como no hay conversación, cada mensaje es independiente: el contexto no sobrevive entre turnos a menos que
el conector lo guarde por su cuenta.

#### 9.2 `adapters/acp.py` — Agent Client Protocol

**Propósito.** Conectar cualquier agente que hable ACP (JSON-RPC, una línea por mensaje, protocolo versión 1). Las
clases de ejemplo están en `docs/conectores/` (`acp_antigravity.py`, `acp_opencode.py`, `ejemplo_acp.py`).

**Piezas.**

- `AcpAgentAdapter(CliAgentAdapter)`: subclase con `command(binary, "", model, mode)` que devuelve el comando que
  arranca el agente en modo ACP (p. ej. `[binary, "--acp"]`). `extra_environment(ask)` permite añadir variables que
  pidan al agente que pregunte.
- `_Permissions`: traduce la decisión del dueño (`approved`) a la opción del agente: primero `allow_once`
  (o `reject_once`), y solo después las opciones «siempre», para que nada quede concedido para siempre por accidente.
- `acp_sessions.SessionStore` (`<datos>/acp_sessions/<engine>/`): guarda una copia propia de cada conversación
  (`id`, `session`, `workdir`, `title`, `messages`), con id de 32 hex (`fullmatch`). Como ACP no tiene forma estándar de
  leer historial, Loro guarda el suyo. `recap()` resume el historial (límite de 12 000 caracteres) para pasarlo al
  agente cuando no puede reanudar.

**Flujo de un turno (`stream_prompt`).** Mensajes JSON-RPC por la entrada estándar del agente:

1. `initialize` (id 0), con `protocolVersion: 1`. Si la versión del agente no coincide → `error`.
2. Si hay sesión guardada y el agente anuncia `resume` o `loadSession`, pide `session/resume` o `session/load`
   (id 1). Si falla, pide `session/new` y envía el historial resumido.
3. `session/prompt` (id 2) con el texto (instrucciones + historial + prompt + adjuntos).
4. Durante el turno: `session/update` con `agent_message_chunk` → `delta`; `tool_call`/`tool_call_update` → `status`
   (con `_TOOL_NAMES`: `read` → `view_file`, `edit` → `replace_file_content`, `execute` → `run_command`, `search` →
   `grep_search`, `fetch` → `read_url_content`); `plan` → `checklist`.
5. `session/request_permission` → `permission_request` (si el modo es `plan` se deniega; si no hay que preguntar se
   concede). Un método desconocido del agente se responde con «Method not found».
6. Respuesta del `session/prompt`: se guarda el intercambio (`remember`), y `done` (o `cancelled` si el motor dice
   `stopReason: cancelled`). Si el agente no escribió nada, se pone «El agente terminó sin escribir respuesta».

**Carpeta.** La conversación se queda en la carpeta donde empezó (`keeps_workdir=True`).

**Capacidades.** `supports_models=False`, `keeps_workdir=True`, `supports_interactive_permissions=True`. No se ofrece
acceso a archivos ni terminal de Loro, ni servidores MCP (`mcpServers: []`).

**Trampas.**

- ACP no reenvía las actualizaciones que el agente emite mientras **reproduce** el historial: `prompting` solo se
  activa al enviar el prompt.
- Un error de `session/resume` (id 1) no es fatal: se reemplaza por `session/new`.
- `ask` se calcula desde el modo seguro **o** la configuración `permission != auto`.

#### 9.3 Conectores: cómo se cargan

Ver §15.

### 10. Aprobaciones y permisos

**Archivo.** `adapters/approvals.py` (84 líneas): clase `Approvals`, usada por Claude, Codex (app-server), Antigravity
(en modo seguro) y ACP cuando procede.

**Regla central: una petición en pantalla a la vez.** Un agente puede pedir varios permisos seguidos; `Approvals`
los guarda en una cola (`deque`). Solo la primera se muestra (`pending_permission_id` en el estado del turno). Las
demás esperan hasta que se responda la anterior.

**Piezas.**

- `ask(request_id, tool, detail, title, reply, extra)`: encola la petición con sus datos (`detail` hasta 300
  caracteres; `extra` añade `full`, `reason`, `paths`, `can_explain`). Devuelve el evento solo si puede mostrarlo ya.
- `next()`: saca la siguiente, le asigna un **nonce** aleatorio (`request_nonce`) y emite `permission_request`.
- `cancel(request_id)`: el motor ya no necesita la respuesta; quita la petición de la cola.
- `lines(stream, silence)`: lee las líneas del motor y, a la vez, espera el evento `answered`. Cuando el usuario
  responde, muestra la siguiente. **El silencio solo cuenta cuando el motor trabaja**: mientras hay un permiso
  pendiente no hay límite de tiempo.

**Respuesta del usuario.** Llega por `WS` (`{"type": "permission_response", request_id, approved}`) o por
`POST /chat/permission` (`approved`, `request_id`, `explanation`). Ambos llaman a
`send_permission_decision(runtimes, approved, request_id, explanation, code)` (`server_shared.py`):

1. Si el `request_id` empieza por `loro-`, es una tarjeta de una herramienta de Loro (`answer_tool_permission`), no del motor.
2. Si no, busca el runtime cuyo `pending_permission_id` coincide, escribe la respuesta con el formato del motor
   (`permission_reply`), limpia el pendiente y deja `permission_resolution` para que todos los clientes sepan que se
   resolvió (`permission_resolved`, con `code` si la respuesta fue automática, p. ej. `unanswered`).

**Permisos y modos.** Con modo seguro (`safe_mode`), el motor pregunta antes de actuar (cada adaptador lo hace por su
vía: Claude por `control_request`, Codex por el app-server, Antigravity por `permission_request`, ACP por
`session/request_permission`). Sin modo seguro, cada motor aplica su propio modo de permiso (§5.3, §8.2). El modo
`plan` es de solo lectura en los motores que declaran `read_only_mode`.

**Abandono.** Un `permission_request` sin respuesta durante `ABANDONED_PERMISSION_SECONDS` (180 s) cancela el turno
cuando nadie lo mira (`LiveRun.abandon_if_stuck`), y guarda el aviso en la bandeja de abandonados. Un ejecutor de
orquestación se salta esta cancelación: su petición la niega sola el orquestador.

**Trampas.**

- `permission_request` se emite una vez por petición, no al reconectarse: el cliente que vuelve la recupera de
  `/status` (`pending_kind`) o de `/runs/current/events`.
- Aprobar por voz exige una palabra explícita (regla del proyecto).

### 11. Cuotas y límites

**Archivos.** `adapters/usage.py` (utilidades), `quota_errors.py` (clasificación del error), `quota_notices.py`
(avisos C-59), `usage_service.py` (registro del fallo y del aviso), y `get_usage` de cada adaptador.

#### 11.1 Forma de una cuota

Todas las cuotas usan el mismo esquema (`usage.quota_item`):

```json
{"group": "Claude", "window": "5h", "remaining_percent": 42, "reset_at": "2026-12-14T18:00:00+00:00", "model_scope": ""}
```

- `window_label(minutes)` pone la ventana en legible (`5h`, `Semanal`, `30d`…).
- `expire_elapsed_windows(quotas)`: si una ventana ya pasó su `reset_at`, vuelve a 100 % disponible.
- `read_json` / `write_json`: lectura y escritura atómica para guardar lo último que informó el motor.

| Motor | Fuente de la cuota | Guardado |
|---|---|---|
| Claude | Evento `rate_limit_event` durante un turno (`unifiedWindows`: `five_hour`, `seven_day`, `seven_day_opus`, `seven_day_sonnet`) | `claude-rate-limits.json` (las ventanas de Opus y Sonnet solo limitan su familia: `model_scope`) |
| Codex | RPC `account/rateLimits/read`; si no existe, `rate_limits` de los últimos 5 ficheros de sesión | ninguno (se lee al momento) |
| Antigravity | `agy usage` | ninguno |
| OpenCode | OpenRouter (`/api/v1/key`) si hay clave | ninguno |
| Conectores CLI y ACP | ninguna (`get_usage` vacío) | — |

`GET /usage` devuelve las cuotas de un motor; `GET /usage/all` las de todos los motores instalados, para mostrarlas
lado a lado. La guía del proyecto habla de una caché de 60 s en el servidor para esta consulta; no lo he encontrado en
`routes/engines.py`, así que no lo doy por verificado.

#### 11.2 Clasificar un fallo (`quota_errors.py`)

`classify_error(message, quota_snapshot, engine, model)` devuelve `ErrorKind = "quota" | "auth" | "other" | "unknown"`:

1. **Primero el texto** del error (expresiones regulares de cada CLI: límites, cuotas, sesión caducada…).
2. Si el texto no dice nada concreto, la **instantánea de cuota**: si la ventana que aplica al modelo tiene 0 % restante,
   es cuota. `remaining_quota_percent(…)` elige la ventana más ajustada que aplica a ese modelo; las ventanas de una
   sola familia (`opus`) solo cuentan cuando se usa esa familia (`_in_scope`).
3. `effective_quota_percent` y `limiting_quota` son lo que usa el orquestador para ordenar y filtrar ejecutores;
   `exhausted_reset` dice cuándo volverá a estar disponible (C-59).

`had_side_effects(tool_events)` dice si el turno ejecutó comandos o editó archivos antes de fallar: es lo que decide
si un relevo puede reintentarse sin riesgo.

#### 11.3 Registrar un fallo (`UsageService.describe_failure`)

Cada `error` del turno pasa por `_failed` (turn_pipeline) → `describe_failure`:

- Clasifica el error. Si es `quota` o `auth`, lo registra en métricas (`rechazo_cuota` / `sesion_caducada`) y bloquea
  el motor (o solo la familia del modelo, en el caso de cuota) durante **30 min** (cuota) o **15 min** (sesión).
- Si es `quota`, `_tell_owner` publica un aviso «sin cuota» (`QuotaNotices`) para todos los clientes conectados
  (`owner_notice` por el WebSocket) y lo guarda 30 minutos, para que un cliente que estuvo ausente lo vea en `/status`.
- Devuelve `{error_kind, had_effects}`, que se añade al evento `error`.

`reset_from_text(message)` lee del propio error cuándo vuelve la cuota, si el motor lo dice, en ISO 8601.

**Cola.** Un mensaje en cola de un proyecto sin cuota espera y **se reenvía solo** cuando hay cuota otra vez (MOT-04).

#### 11.4 Uso de tokens por turno

`usage_service.record_turn_usage(engine, model, usage)` suma el uso al contador del motor y modelo. Las cifras que
llegan en `done.usage` son las que describe §5.6 (Claude), §6.4 (Codex), §7.3 (OpenCode) y §8.4 (Antigravity).

#### 11.5 Trampas de cuotas

- Claude solo informa de sus límites **dentro de un turno**; entre turnos se sirve lo último guardado.
- Un fallo de cuota de una familia de modelos no bloquea las demás (Antigravity: Gemini frente a Claude/GPT).
- La consulta de cuota de OpenCode envía la clave a OpenRouter: es el único punto de salida de red de cuotas.
- `classify_error` prefiere el texto: si el texto dice «sesión caducada», no hay cuota aunque la ventana esté vacía.

### 12. Motores: catálogo, manifiestos, instalación, procesos y proyectos

#### 12.1 `engine_setup.py` — catálogo y comprobaciones

- `CATALOG`: por motor (`agy`, `codex`, `claude`, `opencode` y el genérico de conectores) describe qué es, cómo se
  instala (`install.command`, `url`, `explain`) y cómo se entra (`login.command`), con textos en español e inglés.
  Lo usa la página de configuración (`/api/setup/engines`) y el asistente de bienvenida; `engines-ui.js` pinta las
  páginas a partir de estos datos.
- `resolve_engine_bin(id, cfg)` / `detect_engine_bin(id)`: busca el binario (configurado, o en las rutas habituales).
- `engine_status(id, cfg)`: `{installed, path, version, logged_in, account}`. La sesión se mira con
  `claude auth status` (JSON: `loggedIn`, `authMethod`), `codex login status`, `opencode auth list` o `agy usage`;
  el resultado se guarda en caché 120 s (`login_cache`).
- `test_engine(id, cfg)`: envía un **prompt mínimo de solo lectura** en un directorio temporal vacío (Claude en
  `--permission-mode plan`, Codex en `sandbox_mode="read-only"`, OpenCode en `--agent plan`), y mide el tiempo.
  Los conectores no se prueban aquí («Los conectores se prueban desde el chat»).
- `describe_engines(…)`: lista para la pantalla de motores.

Ruta: `POST /api/setup/engines/{id}/detect` y `POST /api/setup/engines/{id}/test`; `GET /api/setup/engines`.

#### 12.2 `engine_manifests.py`

Ver §4.3.

#### 12.3 `engine_processes.py` — subprocesos

| Función | Qué hace |
|---|---|
| `subprocess_kwargs()` | En Windows, sin ventana de consola; en los demás sistemas, nada. |
| `process_group_kwargs()` | En POSIX, `start_new_session=True` (el proceso y sus hijos forman un grupo propio); en Windows, grupo nuevo sin ventana. |
| `read_run_lines(stream, silence)` | Líneas de un motor **hasta que termine**; corta solo si pasa `silence` segundos sin escribir. |
| `read_limited(stream, limit, tail)` | Lee como máximo `limit` bytes (la cola si `tail`). |
| `terminate_process_tree(proc, grace=3 s)` | `SIGTERM` al **grupo** (no solo al líder), espera 3 s y luego `SIGKILL` (ORC-15). En Windows, `terminate`/`kill`. |
| `option_value(v)` | Un valor que empieza por `-` se trata como opción y se rechaza. |
| `agy_env()` | Entorno para `agy`: sin variables de PyInstaller; `HOME` por defecto; `SSH_CONNECTION=1` en POSIX. |
| `get_docker_containers()` | Lista contenedores (lo usa la sección de diagnóstico). |

**Trampa.** Un motor atado a la conexión del cliente se corta al bloquear el móvil. Por eso los procesos son del
servidor (`LiveRun`), no de la conexión (§17).

#### 12.4 `engine_projects.py` — proyectos

`discover_projects(state, cfg)` busca carpetas de proyecto: las de `projects_dirs` del servidor, la carpeta por
defecto, y los proyectos abiertos en **Antigravity** a partir de su base de datos de espacios de trabajo
(`state.vscdb` de la IDE, `_ide_vscdb_candidates`). Salta nombres de sistema (`Library`, `Applications`, `Movies`…).
Es la lista de «proyectos» de la pantalla de inicio.

#### 12.5 `engine_messages.py` — textos del motor

Ver §13.

### 13. Textos del motor: títulos, envíos de archivos y limpieza

**Archivo.** `engine_messages.py` (234 líneas). Se usa al leer transcripciones y al terminar cada turno.

| Función | Qué hace |
|---|---|
| `generate_smart_title(prompt, max_words=4)` | Título corto a partir del primer prompt: quita muletillas de inicio (`_FILLER_PREFIX_RE`) y palabras finales vacías (`_TRAILING_STOPWORDS`), máximo 80 caracteres (`TITLE_MAX_CHARS`). |
| `_clean_user_transcript_content(raw)` | Limpia el texto del usuario de una transcripción: quita el envoltorio de instrucciones (`WRAPPER_STARTS`, en español e inglés) y el contexto de conocimiento. |
| `extract_send_files(text, registry)` | Saca de la respuesta las líneas `[[SEND_FILE:/ruta]]` **fuera de bloques de código** y, si el archivo existe y el registro lo permite, lo añade a `attachments` con su enlace de descarga. Devuelve el texto sin esas líneas. |
| `strip_title_blocks(text)` | Quita el bloque `[[LORO:title …]]` de una respuesta antigua al releerla (el nombre ya se aplicó). |
| `strip_proposal_blocks(text)` | Quita al final las propuestas de memoria y de habilidad (`[[LORO:memory …]]`, `[[LORO:skill …]]`), que se leen aparte al terminar el turno. |
| `_is_own_upload(path)` | Solo se ofrecen para descargar archivos que Loro guardó como subidas (prefijo de subida en la carpeta temporal). |
| `_extract_user_attachments` / `with_user_attachments` | Convierte la nota «Archivos adjuntos en el servidor…» de un mensaje del usuario en adjuntos (miniaturas en los clientes). |

**Trampa de seguridad.** `[[SEND_FILE:…]]` es una orden del agente: el servidor solo envía archivos que el propio
agente pidió en una línea propia y que no están en un bloque de código; no se envía nada por una mención en prosa.

### 14. Sonda de capacidades

**Archivo.** `capability_probe.py` (175 líneas). Regla **C-55**: una capacidad que nadie ha confirmado se prueba **antes**
de la primera tarea que la necesita, en vez de bloquearla.

- Solo un «No» bloquea. Si la capacidad no es «Sí» ni «No», Loro pide al ejecutor una **prueba mínima**: en una carpeta
  temporal vacía, sin memorias ni habilidades, un turno y una respuesta de una palabra, sin cambiar nada.
- `probe_command(capability, workdir)` y `probe_prompt(…)` dan la orden; `build_commands(workdir)` detecta por los
  archivos del proyecto qué herramientas de compilación probar (`package.json` → `node --version && npm --version`,
  `composer.json` → `php --version`…).
- `passed(answer)`: solo cuenta como superada una respuesta con «OK» claro y sin «FAIL».
- Si pasa, la tarea sigue y Loro **propone** al dueño marcar la capacidad como «Sí» (canal de sugerencias del
  orquestador, `/orchestrator/suggestions`). Nunca cambia sola.
- Se repite como mucho una vez al día hasta que el dueño acepte, y de nuevo si cambian motor, modelo o modo.
- `OWNER_ONLY = ("install_and_deploy", "publish_changes")`: instalar y publicar **nunca** se prueban; solo los
  confirma el dueño.
- `ProbeStore` guarda los resultados en `capability_probes.json` (uno por ejecutor, proyecto y capacidad).

### 15. Conectores cargables

**Archivo.** `plugins.py` (76 líneas). Un conector es un archivo Python en `<datos>/connectors/*.py`.

**Carga (`load(data_dir)`).**

1. Si la carpeta no existe o **puede escribirla otro usuario**, no se carga nada (`_writable_by_others`, SVR-16).
2. Para cada `*.py` que no empiece por `_` y que nadie más pueda escribir (ni sea un enlace a otro sitio):
   - se importa con `importlib` bajo el nombre `loro_connector_<nombre>`;
   - se instancia `module.ADAPTER()`; su `engine_id` debe cumplir `^[a-z][a-z0-9_-]{1,30}$` y no ser un integrado;
   - su `manifest` debe tener el mismo id y `permissions` no vacío; se registra con `engine_manifests.register`;
   - se guarda en `_loaded` y se le asigna `data_dir`.
3. Un fallo cualquiera **solo descarta ese conector** (se registra un aviso); el servidor sigue.

`legacy_imports.install()` permite que conectores escritos antes del cambio de nombre importen el paquete con su nombre
antiguo. `loaded()` devuelve los conectores; `reset()` los quita todos.

**Cómo añadir un agente nuevo (resumen).**

- Copia `docs/conectores/ejemplo_eco.py` (CLI) o `ejemplo_acp.py` (ACP) a `<datos>/connectors/`.
- Define `manifest = EngineManifest(id=…, name=…, default_bin=…, permissions=(…))` y `ADAPTER = MiConector`.
- Reinicia el servidor. Aparece en la lista de motores y en el selector del chat.
- Un conector **no** se prueba desde la pantalla de motores (solo desde el chat).

**Trampa.** Un conector corre con los permisos del dueño. Por eso se exigen permisos de escritura solo del usuario.

### 16. Comandos

**Archivo.** `commands.py` (239 líneas). Hay tres familias de «barras» (`/`):

1. **Comandos del motor** (`ENGINE_SLASH_COMMANDS`): los que trae cada CLI y se envían como mensaje.

| Motor | Comandos |
|---|---|
| Antigravity | `/plan`, `/compact`, `/grill-me`, `/boost`, `/learn`, `/goal`, `/teamwork`, `/browser` |
| Claude Code | `/compact`, `/context`, `/cost`, `/mcp`, `/review`, `/security-review`, `/init` |
| OpenCode | `/compact` |
| Codex | `/compact` |

2. **Comandos de Loro** (`GENERIC_SLASH_COMMANDS`), sin gastar turno:
   - `/estado` (rama y cambios de Git, en `execute_local_command`);
   - `/tests`, `/lint`, `/run` (ejecutan las acciones del proyecto: `.loro.json`, `package.json`, o las del terminal
     guardadas; las que no están confirmadas no se ejecutan);
   - `/ayuda` (lista de comandos del motor);
   - `/diffs` y `/prompts` (solo abren una pantalla: `kind: "ui"`).
3. **Prompts guardados** (`prompt_store`): `/<slug>` generado del título (`_prompt_command`, sin chocar con los anteriores).

**Rutas.** `GET /commands?engine=&project=` (lista), `POST /commands/run` (ejecuta un comando local; con `/tests`,
`/lint` o `/run` desde un dispositivo exige el terminal remoto activado en el equipo, REV-045), `POST /commands/cancel`
(mata el shell y lo que arrancó).

**Cómo llega un comando del motor al turno.** `is_engine_command(engine, prompt)` mira la primera palabra. En
`turn_knowledge.prepare`, un comando del motor **no recibe el contexto de Loro** (`ctx.system_wrapper = ""`): solo
funciona si no va nada delante. `/compact` con conversación olvida el resumen de conocimiento
(`knowledge.forget`), para que se vuelva a enviar el siguiente turno.

**Ejecución local (`execute_local_command`).** Tiempo máximo 600 s y 8000 caracteres de salida (la cola, donde
suele estar el fallo). Un comando de `.loro.json` nuevo o cambiado **no se ejecuta** la primera vez: se muestra al dueño
y se pide repetirlo (`trust`, SVR-20). Las acciones marcadas para confirmar no se ejecutan sin confirmación.
`spoken.check_summary` genera una frase para la voz (cuántas pruebas pasaron y dónde falló).

**Trampas.**

- Un comando del motor con texto delante se trata como texto normal y el motor lo lee como prosa.
- `/tests` y `/lint` ejecutan **comandos del proyecto**: un agente puede editar `.loro.json` o `package.json`; por eso
  el comando nuevo se confirma antes.

### 17. La tubería de un turno

Esta sección sigue el turno desde `POST /chat/stream` o `WS chat` hasta el `done`.

#### 17.1 Reservar y lanzar: `RunService` y `RunSlots`

1. **Reserva (`RunService.reserve_slot`).** Decide dónde corre el turno:
   - Si hay conversación, busca si ya tiene un turno (`slots.of_conversation`) o una **copia de trabajo**
     (`copies.of_conversation`).
   - Con `sandbox_turns` activo y una conversación nueva (o que no pueda cambiar de carpeta), el turno va a una **copia**
     (`turn_copies.new_copy`, un `git worktree`); si el proyecto está ocupado, también (CONV-06).
   - `slots.reserve(folder, …)`: **un turno por carpeta** (salvo carpetas compartidas, `shared_folders`). Si la carpeta
     está ocupada y el motor puede solo leer (`read_only_mode`), el turno entra en **modo plan** (C-32), como
     `read_only`.
   - Si no hay hueco, devuelve `None` y el cliente recibe `busy` (y `refusal_of` dice por qué, o que puede seguir en
     una copia).
2. **Lanzamiento (`RunService.launch`).** Crea un `LiveRun` con `_slot_events(slot, events)` como fuente de eventos.
   - `_slot_events` pone el `RunSlot` como `CURRENT_SLOT` (contextvar), publica actividad, oculta secretos del
     proyecto (`project_secrets.hide`, también cuando un secreto llega partido en dos trozos), marca las respuestas
     con riesgo de salida sensible (`output_guard`), guarda documentos nuevos (`turn_documents`), envía el webhook de
     aviso y, al final, **libera el hueco** y avisa a la cola (`prompt_queue.turn_ended`).
3. **`LiveRun`** (`live_run.py`) ejecuta el generador en **su propia tarea**. Los clientes son oyentes que se
   enganchan con `follow(after_seq)`. Si el cliente se desconecta, el turno sigue. Guarda hasta `MAX_RUN_EVENTS = 4000`
   eventos (compacta los `delta` contiguos). Un vigilante (cada 15 s) cancela turnos sin oyentes atascados en un
   permiso más de 180 s.

```mermaid
flowchart LR
    C[Cliente] -->|POST /chat/stream o WS chat| R[routes/streams.py y sockets.py]
    R --> RS[RunService.reserve_slot]
    RS -->|hueco| L[RunService.launch → LiveRun]
    L --> SE[_slot_events]
    SE --> TP[TurnPipeline.stream_turn_events]
    TP --> AD[adapter.stream_prompt]
    AD --> M[(Motor)]
    AD -->|eventos| TP -->|eventos sellados| SE -->|oyentes| C
    SE -->|fin| RL[slots.release + cola + tablero]
```

#### 17.2 `TurnPipeline.stream_turn_events` (`turn_pipeline.py`)

Por cada evento que produce el adaptador, pasa por estas etapas (`Turn` lleva el estado: `turn_id`, `sequence`,
respuesta acumulada, herramientas usadas):

1. **Preparación.**
   - Resuelve los adjuntos (`resolve_attached_files`: solo los de la carpeta de subidas) y la línea
     «Archivos adjuntos en el servidor…».
   - Lee el estado de la sesión del turno (`SessionView`). Si el turno es de solo lectura, fuerza `mode = plan`.
   - Si la carpeta de la conversación no puede cambiar y el sandbox está activo, devuelve `sandbox_fixed` (se puede
     continuar en una conversación nueva en copia).
   - `knowledge.prepare` (§17.5): abre la concesión MCP y añade el contexto de conocimiento a las instrucciones.
   - Abre el **diario del turno** (`RunJournal.start`, con `TrackedRun`).
2. **Ejecución.** `turn_changes.watched(adapter.stream_prompt(...), data_dir, workdir)` envuelve el generador
   para añadir el seguimiento de archivos (§17.3).
3. **Por cada evento** (`_observe`, `_started`, `_failed`, `_finished`):
   - `_observe`: registra el evento en el diario de actividad en memoria (`TurnActivity`), en el diario persistente
     (`tracked.observe`), acumula el texto (`delta`) y las herramientas (`status` con `state: tool`).
   - `init` → `_started`: fija el `conversation_id` en la concesión MCP y avisa a la cola (`conversation_started`).
   - `error` → `_failed`: añade `error_kind` y `had_effects` (`UsageService.describe_failure`).
   - `done` → `_finished`:
     - `usage.record_turn_usage`;
     - `_conversation_finished`: extrae el **título** que propuso el agente (`take_title`); `_settle_session` guarda en
       una sola escritura el modelo y el esfuerzo de la conversación (`conversation_choices`), las opciones de
       contexto elegidas para una conversación nueva y el título; `knowledge.collect` (propuestas de memoria o
       habilidad, lo que queda para el dueño); guarda el diario de la respuesta (`TurnHistory`); calcula el aviso de
       conversación larga (`context_hints`) y el medidor de contexto (`context_hints.measure`); y, si procede, la
       sugerencia de convertir la conversación en tarea (`task_hints`, nunca automática);
     - con copia: `turn_copies.with_draft` (lo que hay que aplicar o descartar);
     - con solo lectura: `read_only_outcome` (si el agente pide cambios, se ofrece qué hacer).
   - `_start_notices`: al recibir `init`, emite avisos de «solo lectura» o de «trabaja en una copia» (y enlaza la copia
     con la conversación recién nombrada).
4. **Fin.** Libera la copia no usada (`drop_unused`), cierra la concesión MCP (`knowledge.close`) y cierra el diario.

**Cada evento lleva** `turn_id` y `sequence` (`Turn.stamped`).

#### 17.3 Cambios de archivos del turno (`turn_changes.py`)

- **Problema.** Los motores solo informan de los archivos que tocan con sus herramientas de edición. Un comando de
  shell o un script escriben en el proyecto sin que nadie lo diga.
- **Solución.** `snapshot(root)` calcula un árbol de Git del proyecto **sin tocar el índice real** (índice temporal
  copiado del real). Se compara antes y después del turno (`changed`).
- `watched(events, data_dir, workdir, conversation_id, also)`: mientras el turno trabaja, cuando un comando o
  subagente termina (y de nuevo antes del final), emite un paso `status` que nombra los archivos cambiados sin
  herramienta de edición. Mira como mucho cada 2 s (`LIVE_LOOK_SECONDS`).
- Se guarda por conversación en `turn_changes/<conversación>.json` (máximo 60 turnos, `MAX_TURNS`). `checkpoints`,
  `restore(index)` y `review` sirven para ver qué cambió cada turno y **restaurar el proyecto** a como estaba antes de
  un turno (lo que deshace también los posteriores).
- Aprobaciones por contenido: `content_key(path)` (el contenido aprobado; si cambia de nuevo, vuelve a preguntar).

#### 17.4 Copias de trabajo (`conversation_copies.py`, `turn_copies.py`)

- Una **copia** es un `git worktree` de la carpeta del proyecto. Nace cuando el proyecto ya está ocupado o cuando el
  sandbox está activo. La conversación se queda en su copia durante todos sus turnos (Claude, Codex y OpenCode atan la
  conversación a su carpeta). Lo que cambia **no llega al proyecto hasta que el dueño lo aplica** (`copy_changes =
  "approve"`), o queda en una rama de Git para revisar (`"branch"`).
- `CopyStore` guarda `copies.json` y carpetas en `copies/`. Operaciones: `create`, `of_conversation`, `project_of`
  (la carpeta de un proyecto, aunque sea una copia), `draft` (lo que se muestra para aplicar), `refresh` (pone la
  copia al día con el proyecto), `to_branch`, `apply`, `discard`, `drop` (lo que nadie aplicó se guarda como parche,
  nunca se pierde).
- `.worktreeinclude` y `copy.shared` traen a la copia archivos ignorados que hacen falta (`included_lines`).
- Sin Git no hay copias: `new_copy` devuelve `None`.

#### 17.5 Conocimiento de Loro (`turn_knowledge.py`, `knowledge_context.py`)

`TurnKnowledge.prepare(...)`:

1. **Opciones de contexto** (`context_options.py`): cuatro capas, de la más general a la más particular: los valores
   generales (`config.context_defaults`), los del perfil, los de la conversación (`conversation_choices`) y los de la
   siguiente conversación nueva (`next_context`). Cada capa es un diccionario parcial; gana la última que lo define.
   Campos: `knowledge` (`all`, `memories`, `titles`, `none`), `tools` (`all`, `read`, `none`), `title`, `proposals`,
   `progress`.
2. **Concesión MCP** (`McpGrants.open`) solo para `claude`, `codex` y `opencode` (`MCP_ENGINES`), si el motor tiene
   `knowledge_mcp` activo y `tools != none`. Antigravity no usa MCP: recibe el contexto como texto.
   - `mode_permissions(mode, safe_mode)`: el modo plan es de solo lectura; la publicación (push, despliegue) solo en modo
     auto fuera del modo seguro; `asks_first` si el modo es `accept-edits` o es seguro.
   - Con `tools = read`, se quitan las herramientas que escriben (`WRITING_TOOLS`).
   - La concesión tiene un token aleatorio en un fichero de permisos 0600 dentro de la carpeta de datos, y caduca en 6 h
     (`GRANT_TTL_SECONDS`) como red de seguridad.
3. **Texto de contexto**: `knowledge.context_for_turn` añade las memorias y habilidades aplicables (con
   `[[LORO:…]]`), las **notas del dueño** de la conversación si pidió que se envíen (`notes_block`), la petición de
   avisos de progreso (`progress_request`) y, en una conversación nueva, la petición de **título** (`title_request`:
   un nombre de hasta 8 palabras en un bloque oculto).
4. **Comandos del motor**: no reciben nada de esto (§16).

Al terminar (`collect`): la respuesta se separa de los bloques `[[LORO:title…]]`, `[[LORO:memory…]]` y
`[[LORO:skill…]]` (`extract_title`, `strip_proposal_blocks`); las propuestas quedan pendientes para el dueño (no se
guardan solas).

#### 17.6 Otros módulos de la tubería

| Módulo | Qué hace en el turno |
|---|---|
| `subagents.py` | Un solo contrato para subagentes de todos los motores (`id`, `role`, `type_name`, `done`, `detail`, `step_count`, `activity`…). `SubagentTracker` emite eventos `subagent` como mucho cada 0,5 s (`EMIT_INTERVAL`). |
| `tool_labels.py` | Agrupa los nombres de herramienta de cada motor en etiquetas comunes (p. ej. `run_command`, `bash`, `PowerShell` → «Ejecutando»), en el idioma del servidor. `with_tool_label` añade la etiqueta a cada paso que sale del `LiveRun`. Una herramienta sin etiqueta se muestra con su propio nombre. |
| `task_hints.py` | Sugiere convertir la conversación en **tarea** con tres turnos o una edición confirmada por el adaptador (un `git status` no cuenta). Solo sugiere. |
| `spoken.py` | Frases para la voz: cuánto tardó un turno largo (más de un minuto), cómo fueron las pruebas y lint (`check_summary`), qué espera el dueño (`waiting_summary`). Se construye sin gastar tokens. |
| `handoff.py` | Paquete de relevo (`build_handoff_package`): objetivo y correcciones del usuario primero; redacta secretos (`redact_secrets`); el dueño revisa el paquete final. No pide a otro modelo que resuma. |
| `branching.py` | «Bifurcar desde aquí» (CONV-08): el historial hasta un mensaje como archivo `.md` (`branch_context`), sin secretos; si es muy largo, se quitan primero los mensajes más antiguos. |
| `context_hints.py` | Aviso de conversación larga: `RECOMMEND_PERCENT = 70` del contexto o `RECOMMEND_TOKENS = 200 000`; se repite solo cuando crece `REMIND_AFTER_PERCENT = 15` puntos. `measure(model, usage)` da el porcentaje para el medidor; si el motor no dice la ventana, `window_of(model)` estima una prudente (1 M para Gemini, 128 k para gpt-oss, 200 k por defecto). |
| `diff_limit.py` | Corta un diff a su límite (`truncate_diff`) con una nota de que se cortó (REV-032). |
| `diffstat.py` | Cuenta líneas añadidas y quitadas por archivo (`parse`, `annotate`), también para archivos nuevos sin Git (`count_untracked`). |
| `conversation_notes.py` | Notas, resumen y título de la conversación del dueño (`conversation_notes.json`, permisos del dueño). El resumen se hace **sin modelo** (`local_summary`: lo primero preguntado y dónde acabó) salvo que se pida con modelo (`summary_request`). `heuristic_title` pone un título a partir del primer mensaje. |
| `prompt_queue.py` | Cola de mensajes del servidor (CONV-02): un mensaje sale en cuanto su proyecto queda libre; tras «Detener» o un error espera al usuario; por cuota se reenvía solo. |
| `artifact_gallery`, `turn_documents.py` | Documentos que crea el turno (`md`, `html`, `txt`): en Antigravity lo dice el propio motor; en los demás, Loro compara la carpeta antes y después (acotado en tiempo y número de entradas). Solo se guarda la referencia. |
| `run_journal.py` | Diario persistente de turnos en `runs.sqlite3`: cada turno tiene `run_id`, motor, conversación, carpeta, prompt (600 caracteres), proceso y estado (`finished`, `failed`, `cancelled`, `interrupted`). Al arrancar, `recover()` marca como `interrupted` los turnos que quedaron a medias y mata sus procesos huérfanos (si el PID y la hora coinciden). Retención de 60 días. |
| `abandoned_runs.py` | Bandeja de turnos cancelados por nadie a quien responder (permiso abandonado, o cierre del servidor). |

#### 17.7 Eventos que salen hacia el cliente

Además de los eventos del motor (§3), la tubería y el servidor añaden campos o eventos propios:

- `turn_id`, `sequence`, `stream_id` (WS, para distinguir chats), `seq` (número de evento en el `LiveRun`).
- `error` con `error_kind` (`busy`, `quota`, `auth`, `sandbox_fixed`, `abandoned_permission`…), `can_copy`,
  `requeued`, `engine`.
- `done` con `conversation_title`, `task_suggestion`, `compact_hint`, `context_usage`, `spoken_took`, `sandbox`, `draft`.
- `queue_started` y `accepted` / `duplicate` (WS): cola y deduplicación por `client_message_id` (CONV-03).
- `permission_resolved`, `owner_notice` (WS), `activity` (cambios del tablero de actividad).

### 18. Rutas HTTP

Métodos y rutas de la parte de motores y turnos (según los decoradores de `routes/`). Las rutas `/api/setup/...` son
las equivalentes de configuración.

**Chat y turnos**

| Método | Ruta | Archivo | Para qué |
|---|---|---|---|
| POST | `/chat/stream` | `routes/streams.py` | Enviar un mensaje; responde con SSE (`data: {…}`). El turno sigue aunque se corte la conexión. |
| WS | `/ws/chat` | `routes/sockets.py` | Chat por WebSocket: mensajes `chat`, `cancel`, `attach` (con `after_seq`), `permission_response`, `ping`. Responde con los eventos (sellados con `stream_id`), `accepted`, `queue_started`, `permission_result`. |
| GET | `/runs/current/events` | `routes/streams.py` | Volver a seguir un turno en curso (`after_seq`, `conversation_id`); 410 si no hay. |
| POST | `/chat/cancel` | `routes/background.py` | Detener el turno de una conversación o carpeta. |
| POST | `/chat/permission` | `routes/background.py` | Responder un permiso (`approved`, `request_id`, `explanation`). |
| POST | `/upload` | `routes/chat_runs.py` | Subir archivos para el chat (tipos y tamaños limitados; 0600). |
| GET | `/files/{file_id}` | `routes/voice.py` | Descargar un archivo que el agente envió. |
| GET | `/status` | `routes/engines.py` | Estado de la sesión y del turno activo (`active_run`, `conversation_id` opcional; `pending_kind`; turnos recientes terminados, `ENDED_KEPT = 20`). |
| POST | `/session` | `routes/conversations.py` | Cambiar motor, carpeta, modelo, modo, esfuerzo, conversación o modo seguro; `new_session` empieza una conversación nueva. |
| POST | `/session/compact` | `routes/conversations.py` | Compactar una conversación fuera de un turno (409 si está en curso). Claude no lo admite aquí (500). |
| POST | `/conversations/branch` | `routes/conversations.py` | Crear el archivo de bifurcación desde un mensaje. |

**Conversaciones**

| Método | Ruta | Archivo | Para qué |
|---|---|---|---|
| GET | `/conversations` | `routes/conversation_list.py` | Listar conversaciones del motor (y de las demás), con búsqueda `query`. |
| GET | `/conversations/search` | `routes/conversations.py` | Buscar en el contenido. |
| GET | `/conversations/desktop` | `routes/conversations.py` | Conversaciones de la aplicación de escritorio de Antigravity. |
| POST | `/conversations/import` | `routes/conversations.py` | Importar una conversación de escritorio de Antigravity: toma sus últimos 8 mensajes como contexto y exige que el motor activo sea `agy` (409 si no). |
| GET | `/conversations/{id}/messages` | `routes/conversations.py` | Mensajes del historial (con adjuntos y pasos). |
| PATCH | `/conversations/{id}` | `routes/conversations.py` | Cambiar título. |
| POST | `/conversations/{id}/seen` | `routes/conversations.py` | Marcar como leída (`unread_cids`). |
| DELETE | `/conversations/{id}` | `routes/conversations.py` | Borrar (Claude y Codex solo ocultan; OpenCode borra; 409 si hay turno). |
| GET/PUT | `/conversations/{id}/notes` | `routes/conversation_notes.py` | Notas del dueño. |
| POST | `/conversations/{id}/summary` | `routes/conversation_notes.py` | Resumen (local, o con modelo si el dueño lo pide). |
| POST | `/conversations/{id}/title/regenerate` | `routes/conversation_notes.py` | Nuevo título pedido por el dueño. |
| GET | `/models` | `routes/conversation_list.py` | Modelos del motor. |

**Motores, cuotas y contexto**

| Método | Ruta | Archivo | Para qué |
|---|---|---|---|
| GET | `/engines` | `routes/engines.py` | Motores instalados y sus capacidades (`list_engines_info`). |
| GET | `/usage` | `routes/engines.py` | Cuotas de un motor. |
| GET | `/usage/all` | `routes/engines.py` | Cuotas de todos los motores (caché 60 s). |
| GET/PUT | `/projects/sharing` | `routes/engines.py` | Si las conversaciones de un proyecto pueden trabajar en la misma carpeta a la vez. |
| GET/PUT | `/context-options` | `routes/tools.py` | Opciones de contexto: general, conversación o «nueva». |
| GET/PUT | `/mcp/config` | `routes/tools.py` | Herramientas desactivadas, límite de tiempo de acciones y recetas del proyecto. |
| POST | `/mcp/call` | `routes/tools.py` | Llamadas de la propia herramienta MCP de Loro (con el token de la concesión). |
| GET/PUT | `/updates`, POST `/updates/engines/{id}` | `routes/tools.py` | Actualizaciones del motor. |
| GET | `/commands`, POST `/commands/run`, POST `/commands/cancel` | `routes/knowledge.py` | Comandos (§16). |
| GET/POST/PUT/DELETE | `/prompts`, `/knowledge/…` | `routes/knowledge.py` | Biblioteca de prompts, memorias y habilidades. |
| GET | `/orchestrator/versions/preview` | `routes/versions.py` | Vista previa de versiones de un encargo (quién y cuánta cuota). |
| POST | `/orchestrations/{id}/versions/{set}/apply` / `discard` | `routes/versions.py` | Aplicar una versión o descartarlas todas. |

**Configuración de motores** (`routes/setup.py`): `GET /api/setup/engines`, `POST /api/setup/engines/{id}/detect`,
`POST /api/setup/engines/{id}/test`, y `GET/PUT /config` (con sus alias `/api/setup/config`).

**Relevos y tareas** (`routes/relays.py`, `routes/streams.py`): `POST /tasks/handoff-preview`, `POST /tasks/relays`,
`GET /tasks/relays/{id}`, `POST /tasks/relays/{id}/stream`, `GET /tasks/relays/{id}/events`.

**Historial de turnos y tareas** (`routes/activity.py`): `GET /activity`, `GET /runs/interrupted`,
`POST /runs/{id}/acknowledge`, `GET /tasks/by-conversation`, `GET /tasks/{id}`, `GET /tasks/{id}/export.md`.

Las rutas de **orquestación** (`/orchestrations/…`, `/orchestrator/…`) están en el capítulo de orquestación, no aquí.

### 19. Cómo se guarda y se reanuda una conversación

**Dónde vive cada cosa** (en la carpeta de datos del servidor, salvo que se diga otra cosa):

| Qué | Dónde | Quién lo escribe |
|---|---|---|
| Sesión compartida: motor, modelo, modo, esfuerzo, carpeta, conversación activa, carpetas recientes, `conversation_choices`, `engine_conversations` | `state.json` | `SessionStore` / `SessionView` |
| Transcripción de Claude | `~/.claude/projects/<proyecto>/<uuid>.jsonl` (de Claude Code) | Claude Code; Loro solo lee |
| Hilos de Codex | Codex (app-server); Loro guarda copia en `codex-sessions/<uuid>.json` | Codex y Loro |
| Sesiones de OpenCode | Base de datos de OpenCode (se consulta con su CLI, `opencode db`) | OpenCode |
| Conversaciones de Antigravity | `~/.gemini/antigravity-cli/…` y escritorio | Antigravity |
| Conversaciones de conectores ACP | `acp_sessions/<motor>/` | Loro |
| Diario de actividad por conversación y tareas | `turn-activity.sqlite3` | `ActivityStore` / `TaskStore` |
| Diario de turnos (proceso, estado) | `runs.sqlite3` | `RunJournal` |
| Cambios de archivos por turno | `turn_changes/<conversación>.json` | `turn_changes` |
| Copias de trabajo | `copies.json` y `copies/` | `CopyStore` |
| Concesiones MCP de un turno | carpeta `mcp/` (0600, se borra al acabar) | `McpGrants` |
| Notas y resúmenes del dueño | `conversation_notes.json` | `ConversationNotes` |
| Cola de mensajes | `queue.sqlite3` | `PromptQueue` |
| Cuotas guardadas de Claude | `claude-rate-limits.json` | `ClaudeAdapter` |
| Ocultas en Loro (Claude) | `claude-hidden.json` | `ClaudeAdapter` |
| Subidas del chat | carpeta temporal con prefijo de subida (0600) | `/upload` |

**Cómo se reanuda.**

1. **Al elegir una conversación** (`POST /session`): el servidor guarda el `conversation_id` en `state.json`. Si el motor
   guarda la carpeta de la conversación (`keeps_workdir`), la carpeta se toma de allí (`conversation_workdir`). Si la
   conversación tiene `conversation_choices`, se restauran el modelo y el esfuerzo que se usaron con ella.
2. **Al enviar el siguiente mensaje**, el adaptador recibe `conversation_id` y:
   - Claude: `--resume <uuid>`; el transcript de Claude tiene el historial.
   - Codex: `exec resume <id>`, o `thread/resume` en el app-server.
   - OpenCode: `--session <id>`.
   - Antigravity: `--conversation <id>`; si solo existe en el escritorio, empieza una nueva con resumen (§8.2).
   - ACP: `session/resume` o `session/load`; si no, `session/new` con el historial resumido.
   - CLI genérico: no hay reanudación.
3. **Al terminar** (`done`): se guarda la conversación en el motor (Claude y Antigravity ya la guardan solos; Loro
   guarda su copia en Codex y ACP), se actualiza la sesión (`turns`, `total_tokens`, carpeta reciente) **solo si la
   conversación activa sigue siendo la misma** (`SessionView.save`: si el usuario cambió de chat, el turno no mueve la
   sesión compartida), y se guardan el diario y los cambios del turno.
4. **Al reabrir**: `GET /conversations/{id}/messages` lee el historial del motor (sin bloques internos de Loro,
   `strip_title_blocks`, `strip_wrapper`, memorias) y lo combina con el diario de actividad para mostrar los pasos.
   Un turno que quedó a medias aparece como interrumpido (`RunJournal.recover`).

**Turnos que no mueven la sesión.** Un turno `detached` (el principal de un orquestador, una prueba de capacidad, un
ejecutor) no cambia la conversación activa del usuario.

### 20. Trampas conocidas

1. **Motor desconocido = Antigravity.** `get_adapter` devuelve `agy` si el id no existe. Un conector que no cargó
   parece un fallo de Antigravity. Revisa `plugins.load()` primero.
2. **Un turno por carpeta.** Dos chats en la misma carpeta no corren a la vez; el segundo espera, entra en modo plan
   (si el motor lo permite) o va a una copia. Con `shared_folders` se permite a la vez, y el riesgo es que se pisen.
3. **Silencio, no duración.** El límite de tiempo (`timeout_seconds`) es de silencio. Un motor que escribe sin parar
   no se corta nunca; uno que se queda callado 15 minutos sí.
4. **`/compact` por dos caminos.** Como mensaje (turno normal) o por `POST /session/compact` (fuera de turno). Claude
   solo admite el primero.
5. **Borrar no siempre borra.** Claude y Codex solo ocultan en Loro; OpenCode borra la sesión del motor; Antigravity
   ejecuta `conversations clean`.
6. **Un comando del motor se rompe con texto delante.** `/compact` debe ir solo; si no, el motor lo trata como prosa.
7. **Modo de OpenCode.** Solo `auto` y `plan`; `accept-edits` es un error.
8. **Modo seguro cambia el motor de Codex.** Con seguridad, Codex usa el app-server; sin ella, `exec`. Son dos
   protocolos distintos.
9. **Tokens de Codex.** `input_tokens` incluye la caché: no sumes la caché dos veces.
10. **Horas de Claude.** Los transcripts están en UTC; `_local_minute` los pasa a local.
11. **`[[SEND_FILE:…]]` solo fuera de código.** Un ejemplo dentro de un bloque de código no envía nada.
12. **Instrucciones en dos idiomas.** `strip_wrapper` reconoce el español y el inglés; si cambias el texto de las
    instrucciones, cambia también las dos listas (`SYSTEM_WRAPPER`, `SYSTEM_WRAPPER_EN`).
13. **Un error con `willRetry` en Codex** no es un fallo; un `api_retry` de Claude no debe quedarse sin emitir.
14. **Permisos con una sola petición en pantalla.** Si un cliente no responde, el turno queda esperando; el abandono
    lo cancela a los 180 s.
15. **Copias en HEAD suelto.** En encargos del orquestador, no se puede hacer commit en la rama del sprint si esa rama
    está abierta en otra carpeta.
16. **Cuota por familia.** Un bloqueo por cuota de un modelo no implica que otros modelos del mismo motor estén bloqueados
    (Antigravity). Y el bloqueo dura 30 minutos aunque la ventana vuelva antes.
17. **Subagentes de Antigravity.** Se detectan por sondeo cada 1,4 s; un subagente que termina entre dos sondeos
    aparece como terminado con el siguiente.
18. **Conectores.** Se cargan solo si nadie más puede escribirlos; un conector con permisos mal puestos se ignora
    en silencio (con aviso en el registro).

### 21. Lo que no se ha podido confirmar

- **Fallos de cuota exactos por motor.** Las expresiones regulares de `quota_errors.py` se aprendieron de fallos reales
  citados en el código; no se ha verificado cada texto con las versiones actuales de cada CLI.
- **Ventana de 30 minutos y 15 minutos de bloqueo por cuota o sesión** (`usage_service.describe_failure`): se leyó del
  código; no se ha comprobado su efecto en la interfaz.
- **Orden exacto de los eventos de subagentes de Antigravity** frente a `done`: el código sincroniza los subagentes
  antes del `done`, pero no se ha probado con un turno real con subagentes que terminen tarde.
- **Límite de 60 turnos por conversación** en `turn_changes` (`MAX_TURNS`): es lo que dice el código; no se ha revisado qué
  pasa con las copias de esos turnos cuando se borran.
- **`copy_changes = "branch"`**: el flujo de la rama de Git no se ha recorrido de extremo a extremo en este capítulo.
- **Orquestador** (`orchestrator/`, `routes/orchestrator*.py`, `background.py`, `orchestration_live.py`): se menciona
  solo en la frontera (el motor `orchestrator` no es un adaptador; sus turnos reutilizan `RunSlot` y `TurnPipeline`).
  Su detalle corresponde a otro capítulo.
- **Relevos** (`routes/relays.py`, `handoff.py` en uso real): se describe su construcción, no su flujo completo.
- **`git_*`, `project_actions.py`, `project_secrets.py`, `output_guard.py`** se usan aquí solo por sus funciones de
  cara al turno; no se han descrito en profundidad.



---

# 3. El orquestador

> Capítulo técnico de Loro. Describe el paquete `server/loro_api/orchestrator/` y los módulos que lo rodean (`team_*`, `worktrees*`, `orchestration_*`, `aptitude`, `executor_permissions`, `task_*`, `conversation_team`) y sus rutas. Escrito leyendo el código real; donde algo no se pudo confirmar, se dice en la sección 41.

### Índice

- [1. Visión general](#1-visión-general)
- [2. Modelo de datos](#2-modelo-de-datos-orchestratormodelspy)
- [3. El ciclo de un turno](#3-el-ciclo-de-un-turno-orchestratorlooppy)
- [4. Elegir ejecutor](#4-elegir-ejecutor-orchestratorroutingpy)
- [5. Lotes paralelos (tandas)](#5-lotes-paralelos-orchestratorparallelpy)
- [6. Textos a los agentes](#6-textos-a-los-agentes-orchestratorpromptspy)
- [7. Marcadores del principal](#7-marcadores-del-principal-orchestratormarkerspy)
- [8. Informes del ejecutor](#8-informes-del-ejecutor-orchestratorreportspy)
- [9. Encargos encadenados: after](#9-encargos-encadenados-after-orchestratorchainspy-tarea-74)
- [10. Revisión final](#10-revisión-final-orq-d)
- [11. Comprobación después de fusionar](#11-comprobación-después-de-fusionar)
- [12. Almacén SQLite](#12-almacén-sqlite-orchestratorstorepy)
- [13. Perfiles en disco](#13-perfiles-en-disco-orchestratorprofilespy)
- [14. Continuidad del principal](#14-continuidad-del-principal-orchestratorcontextpy-c-48)
- [15. Plan previo](#15-plan-previo-orchestratorplanpy-tarea-73)
- [16. Archivos tocados](#16-archivos-tocados-orchestratorworkspacepy)
- [17. Uso de tokens](#17-uso-de-tokens-orchestratorusagepy)
- [18. Configuración sencilla](#18-configuración-sencilla-orchestratorrolespy-y-simple_setuppy-cap-29)
- [19. Cuota visible](#19-cuota-visible-orchestratorquota_viewpy-cap-28)
- [20. Tablón y preguntas del equipo](#20-tablón-y-preguntas-del-equipo-team_talkpy-cap-13)
- [21. Vista del equipo en vivo](#21-vista-del-equipo-en-vivo-team_boardpy-tarea-64)
- [22. Permisos del ejecutor](#22-permisos-del-ejecutor-executor_permissionspy-tarea-72)
- [23. Parada de una tarea](#23-parada-de-una-tarea-task_stopspy-c-64)
- [24. Varias versiones](#24-varias-versiones-team_versionspy-tarea-67)
- [25. Segunda opinión y comité](#25-segunda-opinión-y-comité-team_reviewspy-orq-13)
- [26. Trabajo en segundo plano y entrega de informes](#26-trabajo-en-segundo-plano-y-entrega-de-informes-routesbackgroundpy-orq-04-y-rev-066)
- [27. Cola compartida](#27-cola-compartida-prompt_queuepy-c-105)
- [28. Eventos en vivo](#28-eventos-en-vivo-y-su-seguimiento)
- [29. Relevo entre motores](#29-relevo-de-tareas-entre-motores-routesrelayspy)
- [30. Copias de trabajo](#30-copias-de-trabajo-worktreespy)
- [31. Lo que necesita una copia](#31-qué-necesita-una-copia-para-compilar-worktree_includepy-tarea-63)
- [32. Costes y cuotas](#32-costes-y-cuotas-orchestration_costpy-tarea-71-orchestration_summarypy-c-51)
- [33. Exportación](#33-exportación-orchestration_exportpy-tarea-58)
- [34. Aptitudes y sugerencias](#34-aptitudes-y-sugerencias-aptitudepy-tarea-70)
- [35. Perfiles, versiones y ajustes](#35-perfiles-versiones-y-ajustes-routesorchestrator_settingspy)
- [36. Mapa de endpoints](#36-mapa-de-endpoints-del-orquestador)
- [37. Herramientas MCP](#37-cómo-llegan-las-herramientas-mcp-al-orquestador)
- [38. Ciclo de vida de un encargo](#38-ciclo-de-vida-de-un-encargo)
- [39. Vista de usuario](#39-vista-de-usuario-de-una-orquestación)
- [40. Trampas consolidadas](#40-trampas-consolidadas)
- [41. Lo que no pude verificar del todo](#41-lo-que-no-pude-verificar-del-todo)
- [42. Glosario](#42-glosario)
- [43. Siglas citadas](#43-índice-de-tareas-y-decisiones-citadas)
- [44. Estado de este documento](#44-estado-de-este-documento)

### 1. Visión general

El orquestador es un bucle de **agentes que se pasan trabajo** dentro del servidor Loro. Hay tres papeles:

- **Principal**: el agente con el que habla el dueño. Responde, decide qué delegar y, al final, resume el resultado. Nunca escribe en el repositorio por delegación; puede hacerlo él mismo si el perfil lo permite.
- **Ejecutor**: un agente de la plantilla del equipo (`Executor`) al que el principal asigna un encargo concreto (`Delegation`). Trabaja en el repositorio o en una copia de trabajo aislada, y devuelve un **informe**.
- **Revisor final** (ORQ-D): un agente de solo lectura, preferiblemente de otro motor, que lee el cambio contra el objetivo al cerrar un turno que tocó archivos. Se ejecuta con `review_final` en `loop.py`.

El principal pide trabajo con una **decisión validada**: la herramienta MCP `loro_delegate` o, como alternativa, un bloque de texto `[[LORO:delegate …]]`. El servidor comprueba cada decisión contra el perfil y solo entonces lanza al ejecutor. Nada de lo que aparece en una transcripción se ejecuta por el mero hecho de estar ahí.

Los hijos se ejecutan «desacoplados» (`ChildTurn`): nunca cambian la sesión activa del dueño y sus conversaciones internas no salen en las listas normales.

#### 1.1 Mapa de archivos

| Archivo | Qué hace |
|---|---|
| `orchestrator/__init__.py` | Reexporta los nombres públicos del paquete. No tiene lógica. |
| `orchestrator/models.py` | Límites, áreas, capacidades, `Delegation`, `Participant`, `Executor`, `OrchestratorProfile` y sus validaciones. |
| `orchestrator/profiles.py` | `ProfileStore`: perfiles nombrados en `orchestrator.json`, versiones y detección de ediciones hechas fuera de Loro. |
| `orchestrator/markers.py` | Lee los bloques `[[LORO:delegate]]`, las calificaciones y limpia la respuesta visible del principal. |
| `orchestrator/prompts.py` | Textos que Loro da a cada agente: contexto del principal, tarea del ejecutor, encargo del revisor. |
| `orchestrator/reports.py` | Informe del ejecutor: estado, resumen para el principal, comprobación propia de Loro (`run_check`). |
| `orchestrator/store.py` | `OrchestrationStore`: almacén SQLite de mensajes, sesiones de ejecutor, calificaciones y propuestas. |
| `orchestrator/routing.py` | `choose_executor` (filtro duro y puntuación) y `next_fallback_engine` (motor de reserva). |
| `orchestrator/turns.py` | Tipos compartidos: `ChildTurn`, `MergeOutcome`, `ParallelTools` y los `Callable` que da el servidor. |
| `orchestrator/parallel.py` | Lotes paralelos: una copia de trabajo por encargo, fusión y reenvío de informes. |
| `orchestrator/chains.py` | Encargos encadenados con `after` (tarea 74). |
| `orchestrator/plan.py` | Plan previo a la delegación para aprobación del dueño (tarea 73, `plan_first`). |
| `orchestrator/context.py` | Continuidad de la conversación del principal: relevo, inicio nuevo con resumen, compactación (C-48). |
| `orchestrator/workspace.py` | Qué archivos tocó un turno en el árbol de trabajo y su resumen de Git. |
| `orchestrator/usage.py` | Recuentos de tokens unificados que se guardan junto a cada mensaje. |
| `orchestrator/roles.py` | Tablas fijas de la configuración sencilla (CAP-29): papel, aptitudes, coste y reservas. |
| `orchestrator/simple_setup.py` | Plantillas de inicio, motores de reserva automáticos y `simple_settings`. |
| `orchestrator/quota_view.py` | Cuota que muestra cada participante del perfil (CAP-28). |
| `orchestrator/loop.py` | `run_orchestration`: el bucle de turnos. Es el archivo central. |

Los módulos de fuera del paquete que el orquestador usa directamente se describen en la sección 14.

### 2. Modelo de datos (`orchestrator/models.py`)

#### 2.1 Límites y constantes

| Constante | Valor | Significado |
|---|---|---|
| `MAX_ROUNDS_LIMIT` | 6 | Rondas máximas por turno del dueño. `max_rounds` se recorta a 1–6. |
| `MAX_EXECUTORS` | 6 | Ejecutores en el equipo. |
| `MAX_PARALLEL` | 5 | Encargos a la vez en un lote. `max_parallel` se recorta a 1–5. |
| `MAX_INSTRUCTION` | 8000 | Caracteres de la instrucción de un encargo. |
| `MAX_REPORT_TO_PRINCIPAL` | 8000 | Presupuesto total de los informes que vuelven al principal. |
| `REPORT_SECTION_LIMIT` | 1900 | Parte de cada sección del informe. |
| `MAX_AFTER` | 10 | Tareas de las que puede depender una (`after`). |
| `MAX_PROFILE_VERSIONS` | 10 | Versiones guardadas de un perfil. |
| `DIFFICULTIES` | `baja`, `media`, `alta` | Dificultad del encargo. |
| `AREAS` | 9 áreas | `interfaz`, `codigo-complejo`, `codigo-sencillo`, `comandos`, `revision`, `pruebas`, `documentacion`, `investigacion`, `refactor`. |
| `CAPABILITIES` | 7 | `run_commands`, `build_and_test`, `use_local_tools`, `use_browser`, `network_access`, `install_and_deploy`, `publish_changes`. En las instrucciones al principal se usan formas cortas: `run`, `build`, `local`, `browser`, `net`, `deploy`, `publish`. |
| `DECISION_MODES` | `quality`, `balanced`, `economy` | Cómo pondera la puntuación la aptitud frente al coste. |
| `EXECUTOR_COSTS` | `low`, `normal`, `high` | Coste relativo de un ejecutor. |

`Delegation.from_dict` acepta alias en español (`dificultad`, `escribe`, `comprobacion`, `restricciones`, `espera`, `titulo`) y el identificador en `id` o `local_id`.

#### 2.2 `Delegation` (el encargo)

Campos principales:

- `instruction`: qué debe hacer el ejecutor (obligatorio, ≤ 8000 caracteres).
- `executor_id`: ejecutor pedido. Es una preferencia, no una orden; ver §4.
- `area` (por defecto `codigo-sencillo`) y `difficulty` (por defecto `media`): entran en la puntuación.
- `writes` (por defecto `true`): si el encargo puede modificar archivos. Con `false` el ejecutor corre en modo solo lectura.
- `required_capabilities`: capacidades que el ejecutor debe tener confirmadas.
- `scope`: rutas relativas de los archivos que el encargo puede tocar. Sin rutas absolutas, sin `..`, sin barras invertidas, máximo 20 entradas de 300 caracteres. Se usa para detectar solapes entre encargos paralelos y para avisar de cambios fuera de ámbito.
- `continues`: identificador de un encargo anterior que continúa. Da 4 puntos extra al ejecutor que lo hizo (en `routing.py`).
- `verification` (Comprobación) y `constraints` (Restricciones): máximo 600 caracteres cada una. El ejecutor las lee en su tarea; Loro ejecuta la comprobación por su cuenta tras el informe (§10).
- `local_id` y `after`: encadenamiento (§9).
- `title`: título corto para las vistas («C-56 · estados que no se refrescan»). Si falta, se deduce.
- Campos que pone solo Loro (`planned_id`, `after_titles`) y `late_headers` (C-102: cabeceras escritas después del primer texto, que no cuentan como cabeceras).

`full_instruction()` es lo que lee el ejecutor: la instrucción más las líneas `Comprobación:` y `Restricciones:`.

#### 2.3 `Participant`, `Executor` y `OrchestratorProfile`

- **`Participant`**: motor (`engine`), modelo, esfuerzo y `mode` (`auto` o `plan`). `plan` es solo lectura: puede mirar archivos pero no ejecutar nada que escriba.
- **`Executor`** (hereda de `Participant`): además,
  - `id` (minúsculas, guiones; único en el equipo),
  - `cost` (`low`, `normal` o `high`; por defecto `normal`),
  - `aptitudes`: un entero de 1 a 5 por área (por defecto 3 en todas),
  - `role` (`simple`, `all` o `complex`; ver `roles.py`),
  - `tags` (hasta 8 etiquetas), `notes` (300 caracteres como máximo),
  - `default` (un único ejecutor puede serlo),
  - `min_remaining_percent`: umbral de cuota propio del ejecutor (`None` = el del perfil),
  - `capabilities` (por ejecutor) y `project_capabilities` (excepciones por carpeta, con ruta absoluta normalizada).
- **`OrchestratorProfile`**: el perfil completo. Campos con su valor por defecto:

| Campo | Por defecto | Efecto |
|---|---|---|
| `principal` | obligatorio | Participante principal. |
| `executor` | `None` | Participante activo para clientes antiguos y para el relevo por cuota. Un perfil nuevo lo omite; se deduce del ejecutor por defecto. |
| `executors` | `[]` | La plantilla del equipo. Si falta, se crea uno (`<motor>-1`) desde el `executor` antiguo. |
| `max_rounds` | 3 | Rondas por turno (1–6). |
| `max_parallel` | 1 | Encargos simultáneos por lote (1–5). 1 = nunca en paralelo. |
| `quota_policy` | `offer` | `offer` avisa al dueño; `auto` continúa con otro ejecutor o motor de reserva. |
| `fallback_engines` / `fallback_auto` | `[]` / automático si no hay lista | Motores de reserva. Con `fallback_auto` son los instalados con cuota, del más barato al más caro. |
| `min_executor_remaining_percent` / `min_principal_remaining_percent` | 0 / 0 | Reserva de cuota: por debajo (con dato conocido) el agente no arranca. |
| `quota_reserve` | vacío | «none», «some» o «plenty» (configuración sencilla): fija ambas reservas y anula las de cada ejecutor. |
| `decision_mode` | `balanced` | Puntuación (§4). |
| `max_executor_mode` | `auto` | Techo de permisos del equipo: `auto` (cada uno el suyo), `principal` (nunca más que el principal) o `plan` (solo lectura). |
| `background` | `false` | Los encargos se llevan en segundo plano y el principal queda libre (ORQ-04). |
| `final_review` | `false` | Revisión final de un revisor (ORQ-D). |
| `principal_context` / `executor_context` | `{}` | Qué añade Loro al turno de cada agente (`context_options.py`). |
| `team_detail` | `true` | El principal recibe aptitudes y notas del equipo. |
| `compact_after_batch` | `false` | Al terminar un lote sin trabajo en segundo plano, el siguiente turno del principal empieza con resumen (C-48). |
| `max_task_quota_percent` | 0 | Tope de cuota por encargo, en % de la ventana del motor. 0 = apagado (71). |
| `max_orchestration_quota_percent` | 0 | Tope de cuota por orquestación y motor (71). 0 = apagado. |
| `plan_first` | `false` | Cada petición nueva pasa primero por un plan que aprueba el dueño (73). |
| `route_by_skill` | `true` | Si se apaga, el principal elige el ejecutor y Loro no filtra por aptitud ni puntúa. |
| `check_capabilities` | `true` | Si se apaga, no filtra por capacidades; solo siguen protegidos «desplegar» y «publicar». |
| `name` | vacío | Nombre del perfil (máximo 60 caracteres). |

El modo «Libre» es la plantilla `free` (§18): equivale a apagar `route_by_skill` y `check_capabilities`. Con ellos apagados, el principal elige el ejecutor y Loro solo comprueba que esté disponible y tenga cuota; aun así siguen protegidos «desplegar» y «publicar», que requieren «sí» confirmado.

Reglas de validación que aplica `from_dict`:

- El principal es obligatorio.
- Los ids de ejecutor son únicos y solo puede haber un `default`.
- Un `quota_reserve` anula los `min_remaining_percent` de cada ejecutor («una sola reserva para todos»).
- Las aptitudes van de 1 a 5 y las rutas de excepción deben ser absolutas y normalizadas.
- `validate(engines)` comprueba después que el motor del principal esté instalado. Los motores de reserva se comprueban al usarlos, porque pueden instalarse más tarde.

`strip_proposed_capabilities` se aplica a los perfiles que propone un agente: todas las capacidades pasan a «desconocido», salvo los «no». Solo el dueño puede confirmar un «sí».

`capability_status` resuelve una capacidad en este orden: excepción de la carpeta, ajuste del ejecutor, y si ambos son «desconocido», lo que deduce el modo (`deduced_capability` de `roles.py`).

### 3. El ciclo de un turno (`orchestrator/loop.py`)

`run_orchestration` es un generador asíncrono. Recibe el perfil, el almacén, y tres callables que le da el servidor (`run_child`, `files_changed`, `save`), y emite eventos (`orchestration`, `delegation`, `report`, `done`…) que el servidor reenvía a la web y a Android.

#### 3.1 Parámetros importantes

- `run_child(turn)`: ejecuta un `ChildTurn` con el adaptador del motor.
- `files_changed(tool_events)`: archivos que tocó el ejecutor según sus herramientas.
- `save(fn, *args)`: ejecuta una operación del almacén en un hilo.
- `snapshot()`: foto del árbol de trabajo antes y después. El ejecutor la usa siempre que se pase, para detectar cambios hechos fuera de sus herramientas; el principal, solo con `final_review` (C-46).
- `quota_remaining(engine, model)`: cuota restante (`None` = desconocida; nunca bloquea).
- `available()`: motores instalados ahora mismo.
- `recent_failure(engine, model)`: fallo reciente (autenticación o cuota) de ese motor.
- `parallel`: `ParallelTools` (crear, terminar, retirar copias y comprobar). Sin él no hay lotes.
- `cancel_event`: parada del dueño; `hand_off`: entrega el trabajo en segundo plano.
- `record_prompt`, `start_round`, `note`: para los informes que llegan en un turno posterior, sin contarlos como petición del dueño.
- `plan_turn`: turno de plan de solo lectura (§7.5).

#### 3.2 Diagrama del turno

```mermaid
flowchart TD
    A[Petición del dueño] --> B[Guarda el mensaje del dueño]
    B --> C{Relevo previo?<br/>fallo reciente del principal}
    C -- sí --> C2[substitute principal]
    C -- no --> D{Cuota del principal<br/>bajo la reserva?}
    D -- sí --> D2[substitute o quota_guard]
    D -- no --> E[Turno del principal]
    C2 --> E
    D2 --> E
    E -- error de cuota o sesión --> E2[substitute principal<br/>y reintenta con el relevo]
    E2 --> E
    E -- ok --> F[Lee calificaciones y bloques delegate]
    F --> G{¿Hay encargos<br/>y puede delegar?}
    G -- no --> H[Revisión final si hubo cambios]
    H --> I{¿Pide arreglo?}
    I -- sí y quedan rondas --> E
    I -- no --> Z[Respuesta final y evento done]
    G -- sí --> J{Plan previo?}
    J -- sí --> J2[Evento plan y fin]
    J -- no --> K{Segundo plano?}
    K -- sí --> K2[Lote en segundo plano<br/>y fin del turno]
    K -- no --> L{Varios encargos<br/>y paralelo?}
    L -- sí --> M[Lote paralelo + end_link]
    L -- no --> N[Un encargo: elegir ejecutor<br/>y lanzarlo]
    M --> O[Informe al principal]
    N --> O
    O --> E
```

#### 3.3 Qué hace cada paso

1. **Antes del primer turno** (`first_turn`):
   - Si el motor del principal tuvo un fallo reciente de autenticación o cuota, se relevo antes de empezar (`substitute("principal", …)`). Si no hay relevo, emite `error` con `error_kind` `auth` o `quota` y termina.
   - Si la cuota del principal está por debajo de `min_principal_remaining_percent`, intenta relevo; si no lo hay, emite `quota_guard` y `error`.
   - Si `fresh_start_pending` indica que la conversación del principal empieza de nuevo tras un resumen, el prompt se construye con `fresh_conversation_prompt`.
2. **Turno del principal**: `ChildTurn("principal", …)`. Los eventos se reenvían con `agent_role = principal`. Si llega un error de cuota o de sesión, el motor entra en `exhausted`, se hace el relevo y se repite el turno con `takeover_prompt`. Cualquier otro error termina el turno.
3. **Lectura de la respuesta**:
   - Se limpian los marcadores de archivos (`[[SEND_FILE:…]]`) y los bloques internos de Loro (`clean_principal_answer`).
   - Se leen las calificaciones (`extract_ratings`) y se guardan con `store.rate_delegation`.
   - Se leen los bloques `[[LORO:delegate]]` de texto y las decisiones MCP (`turn.mcp_delegations`).
   - Si los encargos llevan `after`, se validan (`chains.dependency_error`). Un error (id desconocido o ciclo) rechaza todos, lo explica al principal y lo deja reintentar una vez (`chain_retry_done`).
   - Un bloque `[[LORO:delegate` ilegible se señala una sola vez (`MALFORMED_DELEGATION_NOTICE`). Una cabecera tardía (C-102) se señala también una sola vez.
4. **Plan previo** (`plan_turn` con encargos): `draft_plan` calcula para cada encargo el ejecutor que elegiría Loro, guarda el mensaje con `plan` y emite `plan` y `done`. No se ejecuta nada.
5. **Sin delegación posible** (no hay encargos, se agotaron las rondas, `executor_blocked` o no hay ejecutores): se devuelve la respuesta. Si el perfil tiene `final_review` y el turno tocó archivos, se lanza la revisión final (§10). Si el revisor pide un arreglo y quedan rondas, el turno continúa. Después se mira la compactación de C-48 (`after_batch`) y se emite `done` con el uso acumulado.
6. **Delegación en segundo plano** (`profile.background` y hay `hand_off`): se planifica el lote (`plan_for`), se emiten las primeras tareas, se entrega el lote con `hand_off` y el turno termina con `done` y `background = n`. El informe llegará en un turno posterior.
7. **Varios encargos a la vez** (`len(requests) > 1`): si `max_parallel > 1` y hay `parallel`, `plan_for` reparte los encargos y `run_batch` los ejecuta. Al terminar, `end_link` decide si arranca el siguiente eslabón de una cadena. Si no puede paralelizar, solo se lanza el primero y el informe del principal explica por qué.
8. **Un encargo**:
   - `choose_executor` elige ejecutor. Si el pedido está bloqueado, se avisa y `executor_blocked` impide delegar en el turno siguiente (C-75).
   - Si no hay ejecutor: con `quota_policy = auto` y sin capacidades exigidas, `substitute("executor", …)`; si no, se informa con `executor_unavailable` o `quota_guard` y el principal debe responder con el estado real.
   - Si la cuota del ejecutor está bajo su umbral, relevo o aviso.
   - Se incrementa `round_no`, se guarda el mensaje `delegation` y se emite el evento.
   - Bucle de intentos: el ejecutor corre; con error de cuota o sesión y `quota_policy = auto`, se cambia de ejecutor (`attempt` + 1). Si el fallo tocó archivos, la nueva tarea avisa de que hay que revisar el estado real antes de repetir.
   - Con el informe: se calcula el estado (`report_status`), los archivos cambiados (herramientas y diferencia del árbol), el aviso de ámbito y la comprobación (`parallel.check`) si el encargo escribe y hubo archivos.
   - El prompt del informe (`report_prompt`) vuelve al principal y el bucle continúa.

Las rondas se controlan con `can_delegate = profile.delegates and round_no < profile.max_rounds and not executor_blocked`. Cuando `can_delegate` es falso, el principal debe responder.

#### 3.4 Estado que se guarda en disco

Cada paso que importa pasa por `save(...)` hacia `OrchestrationStore` (§12): mensajes con su rol (`user`, `principal`, `delegation`, `report`, `error`, `scope_warning`, `waiting`…), `set_conversation` para las conversaciones de principal y ejecutor, `register_worker` y `activate_worker` para los ejecutores, `rate_delegation` para las calificaciones. Por eso un turno interrumpido puede reengancharse (§13).
### 4. Elegir ejecutor (`orchestrator/routing.py`)

`choose_executor(profile, request, workdir, quota_remaining, available, excluded, history, recent_failure, probe, budget)` devuelve `(ejecutor | None, candidatos, motivo)`. Cada candidato trae su `rejection` (motivo de rechazo), su puntuación, aptitud y cuota.

**Filtro duro** (cualquiera de estos motivos deja fuera al ejecutor):

1. Excluido, o motor no instalado (`not available`).
2. Fallo reciente de su motor (`recent_failure`).
3. El encargo escribe y el ejecutor es `plan` (`read only`), o el equipo entero es de solo lectura.
4. Capacidades exigidas: se bloquea si la capacidad está en «no» (con `check_capabilities` activo), o si es de las que solo el dueño puede aprobar (`OWNER_ONLY`: desplegar y publicar) y no está en «sí».
5. Cuota por debajo del umbral del ejecutor o del perfil (con dato conocido; «0» también bloquea).
6. Tope de cuota por orquestación (`budget`, tarea 71).

**Puntuación** (solo si `route_by_skill`):

- `quality`: `3 × aptitud`.
- `economy`: `3 × aptitud − 2 × peso_coste × peso_dificultad`.
- `balanced` (por defecto): `3 × aptitud − peso_coste × peso_dificultad`.
- Pesos de coste: bajo 1, normal 2, alto 3. Pesos de dificultad: baja 3, media 1,5, alta 0,5.
- +4 si es el ejecutor que continúa el encargo (`continues`); −3 si ya falló en esa misma área en el turno actual.
- +1 si le queda al menos el 50 % de cuota; −2 si le queda menos del 25 %.

**Aptitud mínima**: la dificultad exige aptitud 2 (baja), 3 (media) o 4 (alta) en el área. Solo cuentan los candidatos que la cumplen. Si ninguno la cumple, se relaja el mínimo y se avisa en el motivo («The minimum skill was relaxed»).

**Elección**: se ordena por puntuación. Si el principal pidió un ejecutor concreto, ese gana siempre que su puntuación no quede a más de **2 puntos** de la mejor (con `route_by_skill` apagado, gana siempre el pedido). Si pidió un id que no existe, se usa el predeterminado. Sin petición, se usa el predeterminado si puede; si no, el mejor.

**Sonda de capacidades (C-55)**: si el encargo exige una capacidad aún en «desconocido», `probe` la prueba antes de dársela al ejecutor. Si la prueba falla, se marca el rechazo y se vuelve a elegir sin ese ejecutor.

`requested_blocked` (C-75): si el ejecutor pedido no puede y Loro lo cambiaría por otro, no lo cambia en silencio. Devuelve un texto para el principal: el dueño pide otro ejecutor, espera o lo hace él mismo. `executor_unavailable` avisa a la interfaz.

`next_fallback_engine` busca el primer motor de la lista de reserva (`fallback_engines`, o los instalados si `fallback_auto`) que no esté excluido, no haya fallado recientemente y tenga cuota. Solo actúa con `quota_policy = auto`. Devuelve un `Participant` sin modelo, porque el modelo se elige al lanzarlo.

`FailureReason` es un `str` con un atributo `kind` (`auth` o `quota`). La lógica compara ese `kind`, no el texto visible.

### 5. Lotes paralelos (`orchestrator/parallel.py`)

Un **lote** ejecuta uno o varios encargos, cada uno en su propia copia de trabajo (worktree). Requiere
`ParallelTools` y un repositorio Git. En segundo plano puede lanzarse un lote de un solo encargo con
`max_parallel = 1`. En primer plano se forma un lote si hay al menos dos encargos admisibles y
`max_parallel > 1`. La vía en serie de primer plano usa la carpeta del proyecto.

#### 5.1 Ciclo de un lote

1. **Crear copias**: para cada encargo se llama `tools.create("<oid>-<delegation_id>")`. Cada copia se registra como ejecutor hijo con id `<ejecutor>-p<delegation_id>`, porque las sesiones de CLI están atadas a su carpeta. Por cada encargo se guardan el mensaje `delegation` y el evento `delegation` con `parallel: true`.
2. **Ámbitos declarados**: `_RUNNING_SCOPES` (en memoria, por carpeta del proyecto) guarda el `scope` de cada encargo en marcha. Es un dato de proceso, no está en disco.
3. **Admisión**: `admit(worker)` vuelve a leer la cuota justo antes de arrancar, bajo un `asyncio.Lock`. Por debajo del umbral devuelve `error` con `error_kind = quota`. Si el tope de tarea (71) lo impide, devuelve `error_kind = budget`.
4. **Ventanas por motor** (`_QuotaWindow`): los intentos sin tope comparten la ventana de su motor. Un intento con tope de cuota (`max_task_quota_percent`) espera a estar solo, para que su gasto no cuente contra un hermano.
5. **Intentos** (`drive_attempts`): cada encargo corre un `ChildTurn` con `workdir` = su copia, `isolated = True`. Si falla por cuota o sesión y `quota_policy = auto`, `replacement_for` busca otro ejecutor del equipo y, si no hay, un motor de reserva. Se guarda un mensaje `error` con `substitution: true` y se emite el evento `substitution` (con `attempt` + 1). Si el fallo tocó archivos, la tarea nueva avisa de que hay que revisar el estado real. Cualquier otro fallo va directo al informe.
6. **Cola de eventos**: un `asyncio.Queue` lleva a la vez los eventos de todas las tareas. Las `delta` se acumulan en el informe; los `done` guardan el resultado; los `error` se convierten en `executor_error`. Los eventos del ejecutor salen con `agent_role`, `delegation_id`, `attempt` y `executor_id`.
7. **Fusión** (`tools.finish(tree, did, apply=…, scope=…, busy=…, cancel_event=…)`), en orden, una copia cada vez:
   - `apply` es falso si el encargo falló o se canceló: sus cambios se guardan como parche para revisar, sin tocar el proyecto.
   - `busy` son las rutas que otros encargos tienen declaradas o que ya se fusionaron. Un cambio fuera de ámbito que choca con otra tarea no se aplica (C-34).
   - El resultado es un `MergeOutcome` (o una tupla antigua).
8. **Parche pendiente y estado**:
   - `not_applied` son los archivos que no entraron. `patch_pending` es verdadero si quedó algo fuera y el fallo no fue la causa.
   - `conflict_only` es verdadero si todo lo que falta son conflictos de fusión (`clashes`). En ese caso, el estado es **`done_with_patch_pending`** (C-94 A): el ejecutor terminó, y solo quedan conflictos guardados en parche. Ese estado desbloquea `after` (§9).
   - El texto de la nota incluye la orden exacta para aplicar el parche (`git apply --include=… -- <parche>`, con las rutas escapadas) y los archivos que sí entraron.
9. **Comprobación**: si el encargo tiene `verification` y no hubo interrupción, `tools.check` la ejecuta tras fusionar. Si hay un parche pendiente, el resultado se marca como **provisional**.
10. **Informe por encargo**: se guarda un mensaje `report` con `status`, `files`, `applied`, `not_applied`, `patch`, `conflicts`, `conflicts_dir`, `commits`, `usage` y el modelo usado. Se emite el evento `report`.
11. **Prompt final**: con todas las secciones (presupuesto `max(8000 / n, 1500)` por encargo) se emite `_principal_prompt`. Ese prompt vuelve al bucle del turno, o a la cadena (§9) si la hay.
12. **Limpieza** (`finally`): se cancelan las tareas que sigan vivas, se quitan sus ámbitos de `_RUNNING_SCOPES` y se retiran las copias (`tools.remove`).

#### 5.2 Trampas

- Un parche pendiente no está aplicado. Hasta que alguien lo aplique, el resto del proyecto no tiene ese cambio.
- Los conflictos dejan tres versiones (`base`, `executor`, `current`) en `conflicts_dir` para resolverlos a mano o delegarlos de nuevo.
- Los ámbitos solo sirven si el encargo los declara. Un encargo sin `scope` no puede correr a la vez que otro que sí lo declara (`plan_for` lo rechaza con un aviso).

### 6. Textos a los agentes (`orchestrator/prompts.py`)

- `principal_instructions`: el bloque de contexto del principal (equipo, aptitudes si `team_detail`, reglas de delegación, formato `[[LORO:delegate turn=… executor=…]]` y del informe).
- `executor_prompt(instruction, round_no)`: la tarea del ejecutor.
- `review_prompt(...)`: el encargo del revisor final, de solo lectura.
- `owner_stopped_note(reason)`: el texto cuando el dueño detiene un encargo desde su tarjeta (C-64).
- `REVIEW_FIX`: la expresión que decide si el veredicto del revisor pide arreglar algo.
- `executor_time_note`: nota de tiempo para el ejecutor.

Los textos visibles pasan por `i18n.t`. Los identificadores (`bien`, `regular`, `mal`, `delegate`, `rate`) no se traducen.

### 7. Marcadores del principal (`orchestrator/markers.py`)

#### 7.1 Bloque de delegación de texto

Forma exacta, al final de la respuesta:

```
[[LORO:delegate turn=<id> executor=<id>]]
Motivo: …
Área: …
…
Instrucción del encargo
[[/LORO]]
```

- `turn=<id>` debe coincidir con el que Loro puso en el prompt de este turno. Un bloque de otro turno se trata como texto.
- Se aceptan los cierres `[[/LORO]]` y `[[/LORO:delegate]]`. Si hay una cerca de código (```) sin cerrar antes del bloque, el bloque no cuenta.
- Las cabeceras (`Área`, `Dificultad`, `Escribe`, `Capacidades`, `Ámbito`, `Continúa`, `Comprobación`, `Restricciones`, `Espera`, `Id`, `Título`, `Motivo`) se leen al principio del bloque, sin acentos y sin distinguir mayúsculas. Una cabecera que aparece después del primer texto no se aplica: se deja como texto y el principal recibe `LATE_HEADERS_NOTICE` (C-102).
- `Escribe` solo acepta «sí», «si» o «no»; cualquier otro valor invalida el bloque entero.

`extract_delegation_requests` recorre los bloques finales de este turno y devuelve la lista en el orden escrito. Un bloque ilegible se deja visible. Si el principal lo intentó, se le avisa una sola vez (`MALFORMED_DELEGATION_NOTICE`).

#### 7.2 Calificaciones

`extract_ratings` lee líneas completas `[[LORO:rate <id> bien|regular|mal]] motivo` fuera de cercas de código. El id tiene de 6 a 32 caracteres hexadecimales. Se guardan con `store.rate_delegation`. Una calificación del dueño (`rating_by = usuario`) no se sobrescribe con la del principal.

#### 7.3 Limpieza de la respuesta

`clean_principal_answer` quita el bloque de título (`extract_title`, `strip_title_blocks`) y los bloques de propuestas (`strip_proposal_blocks`). El texto que sale en el chat es el que queda.

### 8. Informes del ejecutor (`orchestrator/reports.py`)

#### 8.1 Formato

El ejecutor escribe un informe con `## Informe` (o `## Report`) y los campos `Cambios`, `Comandos`, `Pendiente`, `Riesgos` y `Estado`. Las etiquetas se aceptan en español e inglés y se normalizan.

`parse_report` conserva solo esos campos. Si el informe no tiene formato, se recorta por el medio (`clip_middle`) hasta 6000 caracteres y se indica cómo leerlo entero con `loro_read_report`. `Comandos` muestra como mucho 10 líneas.

#### 8.2 Estado (`report_status`)

Códigos fijos (`TASK_STATUSES`): `done`, `done_with_problems`, `not_done`. El ejecutor pone `Estado:` en su informe; Loro lo lee:

- Si la tarea falló (`failed`), el estado es `not_done`.
- Si dice «hecho» pero hay comprobación pedida y no hay una sola línea «comando → resultado» con salida real, el estado baja a `done_with_problems`. Es un control, no una acusación.

`done_with_patch_pending` (C-94 A) **no** está en `TASK_STATUSES`. Lo pone solo el lote paralelo, cuando el encargo terminó y solo quedan conflictos guardados en parche. El texto que ve el principal es `status_text` en `chains.py`.

#### 8.3 Comprobación de Loro (`run_check`, C-49)

Loro **no** ejecuta el texto de la «Comprobación» que escribe el principal. Solo admite `test`, `lint` o `build`, y resuelve el comando con la detección propia del proyecto (`resolve_action`, `autodetect_suite`), nunca con recetas de `.loro.json`. Puede nombrar suites (`test servidor`, `test android + web`, C-103). Si el texto no encaja, `not_run_note` lo dice. El comando corre con `/bin/sh -c` en la carpeta del proyecto, con un tiempo máximo (`VERIFICATION_TIMEOUT_SECONDS` = 600 s), y el resultado guarda el estado y las últimas 35 líneas de salida.

#### 8.4 Prompt del informe (`report_prompt`)

Vuelve al principal con: cabecera `[Executor report — round n of max]`, el estado en palabras, el informe, `Files it touched`, el resumen de Git (`diff_stat`), el aviso de ámbito, la comprobación (`checked_note`: «confía en esto, no en el informe»), la instrucción de cierre (si era la última ronda, lo dice) y la petición de calificar.

### 9. Encargos encadenados: `after` (`orchestrator/chains.py`, tarea 74)

El principal da a cada encargo un `id` corto y, en los que esperan, `after: [ids]`.

- **Arranque**: `Chain.split` separa los encargos sin `after` (arrancan ya) de los que esperan. Los que esperan se anuncian con `delegation_waiting` y se guardan con el rol `waiting`.
- **Validación** (`dependency_error`): rechaza todo el turno si hay ids repetidos, `after` que apunta a un id inexistente, un encargo que espera por sí mismo, o un ciclo (`_cycle`). El principal recibe el motivo (`rejection_notice`) y puede reintentar una vez.
- **Desbloqueo**: un encargo de un eslabón siguiente arranca cuando todos sus `after` terminaron en un estado de `COMPLETED` (`done` o `done_with_patch_pending`).
- **Bloqueo**: si un `after` termina con cualquier otro estado (`not_done`, `done_with_problems`, `not_started`), el dependiente **no** arranca y se avisa con `not_started` («ended as …»). Esto se propaga en cascada.
- **Eslabones**: cada eslabón consume una ronda (`round_no`). `max_rounds` acota la cadena. Si se llega al límite, `give_up` marca como no iniciadas las tareas que quedaban.
- **Entrega final**: el principal recibe los informes de todos los eslabones juntos, cuando ya nada más puede arrancar (`principal_prompt`). Si hay tareas no iniciadas, aparecen en un bloque aparte para que el principal decida.
- **Vista**: `title`, `local_id`, `after` y `after_titles` viajan en los eventos (`chain_fields`); `verification` y `constraints` solo en el evento de delegación.

Un encargo en segundo plano (`background`) sigue la cadena dentro del trabajo entregado (`background_links`): cada eslabón arranca al terminar el anterior, y el principal lo lee todo en el turno que trae los informes.

**Trampa**: `dependency_error` valida los ids del turno completo. Un encargo sin `id` no puede ser esperado por otro.

### 10. Revisión final (ORQ-D)

Si el perfil tiene `final_review = true`, al cerrar un turno con cambios de archivos (de encargos que escriben o del propio principal, C-46), `review_final`:

1. Elige un revisor de solo lectura (`mode = plan`), **preferiblemente de un motor distinto** al que escribió (`writer_engine`). Si no hay otro, usa cualquiera disponible.
2. Lo registra como ejecutor `review-<id>`.
3. Le pasa el objetivo, la respuesta final y el resumen de cambios (`review_prompt`).
4. Guarda el veredicto como mensaje `report` con `review: true` y lo emite.

Si el veredicto encaja con `REVIEW_FIX` y quedan rondas, el principal recibe el veredicto y debe arreglar o justificar. Si no, la respuesta final lleva al final el aviso «Final review (not fixed)». Un revisor que falla **no bloquea** la respuesta.

### 11. Comprobación después de fusionar

Hay dos comprobaciones distintas:

- **En lote paralelo**: `tools.check(verification)` corre tras fusionar cada encargo, en la carpeta del proyecto, si hubo cambios que entraron o un parche pendiente. Su resultado es `checked_note`, o `provisional` si hay parche pendiente.
- **En serie**: `parallel.check` corre tras el informe del ejecutor si el encargo escribe y hubo archivos cambiados.

Si el encargo pidió comprobación pero no hay salida real, el principal recibe el aviso «si el informe no muestra su salida real, no des la tarea por hecha».

### 12. Almacén SQLite (`orchestrator/store.py`)

#### 12.1 Dónde

`OrchestrationStore(path)` usa un archivo SQLite. Los parches de cada orquestación van en `<carpeta de la base>/orchestrations/<id>/parches/`. Cada escritura va en una transacción `BEGIN IMMEDIATE`. Antes de migrar, se hace copia de seguridad (`backup_before_migration`).

#### 12.2 Tablas

| Tabla | Contenido |
|---|---|
| `orchestrations` | id, título, carpeta de trabajo, `profile_json`, motor y conversación del principal y del ejecutor de referencia, `pending_report_json` (informes en segundo plano que el principal aún no recibió). |
| `orchestration_messages` | `(orchestration_id, seq)`, rol (`user`, `principal`, `delegation`, `report`, `error`, `scope_warning`, `waiting`, `team`…), texto y `meta_json`. |
| `orchestration_workers` | Cada ejecutor (o hijo paralelo) por orquestación: id, motor, modelo y conversación. |
| `aptitude_dismissals` | Sugerencias de aptitud descartadas por el dueño (por ejecutor, modelo y área). |
| `profile_proposals` | Propuestas de perfil de un agente pendientes de aceptar. Se guardan sin capacidades «sí». |

Versión del esquema: **5**. Historial: v2 añade `orchestration_workers`; v3, `aptitude_dismissals`; v4, `profile_proposals`; v5, `pending_report_json`.

#### 12.3 Operaciones clave

- `create` guarda el perfil y una fila por ejecutor. `refresh_profile` mueve una orquestación existente a un perfil nuevo. Un ejecutor que conserva su id conserva su conversación, salvo que cambie de motor.
- `replace_participant` tras un relevo. Cambia el motor, la conversación del papel y el perfil.
- `rate_delegation`, `rate_last_request`: calificaciones del principal y del dueño (pulgar arriba o abajo).
- `set_plan_status`, `set_versions`: estado del plan (tarea 73) y de las versiones (tarea 67), guardados en la meta de la respuesta del principal.
- `add_pending_report`, `update_pending_report`, `remove_pending_report`: informes en segundo plano que sobreviven a un reinicio (REV-066).
- `team_owner_entries`: mensajes de equipo con preguntas al dueño pendientes (CAP-13).
- `internal_conversations`: ids de conversación internos. Las listas normales los ocultan.
- `project_delegations`, `all_messages_since`: datos para la historia del equipo y las estadísticas de aptitud.
- `offer_sent_files` (C-47): los archivos que envió el principal se pueden volver a descargar tras reiniciar. La ruta nunca sale al cliente, y se comprueba que no sea una ruta protegida.

#### 12.4 Trampas

- Los campos `meta_json` son JSON libre. Los clientes leen ciertas claves (`status`, `delegation_id`, `executor_id`, `local_id`, `after`…). Renombrar una clave rompe las vistas.
- `rate_delegation` aplica la calificación a **todos** los informes con ese `delegation_id`.
- El rol `team` (`team_talk.TEAM_ROLE`) es el del tablón del equipo: sus mensajes van en esta misma tabla y se leen con `team_talk` (§20).
### 13. Perfiles en disco (`orchestrator/profiles.py`)

#### 13.1 Archivos

- `orchestrator.json`: documento con `active_id` y la lista de perfiles (`id`, `name`, `profile`). Si el archivo es un perfil antiguo suelto (sin `profiles`), se envuelve como perfil `default` al leerlo.
- `orchestrator-meta.json` (mismo nombre con `-meta`): sha256 y texto de la última escritura de Loro, versiones guardadas, fecha de guardado y **`model_presets`** (cada motor y modelo recuerda su coste, aptitudes, capacidades, notas y reserva, para reutilizarlos al añadir un ejecutor).

#### 13.2 Operaciones

`ProfileStore` serializa todas las operaciones con un `RLock` (decorador `_locked`, ORC-08). Cada escritura:

1. Guarda una **versión** del documento anterior (`_save_doc`), con un límite de 10 (`MAX_PROFILE_VERSIONS`).
2. Escribe `orchestrator.json` de forma atómica: primero a un archivo temporal por hilo, luego `replace`.
3. Actualiza `model_presets` y el sha256 del archivo tal y como quedó en disco.

Operaciones públicas: `load_state`, `active_profile`, `save_active_profile`, `create_profile`, `update_profile`, `activate_profile`, `delete_profile` (no puede quedar ninguno), `set_decision_mode`, `restore_version` (restaura una versión, y la restauración también crea una versión nueva) y `acknowledge_external_change`.

#### 13.3 Ediciones hechas fuera de Loro

`_detect_external_change` compara el sha256 del archivo con el último guardado por Loro. Si no coinciden, `load_state` devuelve `external_change` con un diff unificado (máximo 6000 caracteres) contra el texto guardado. Ese diff reformatea primero el JSON para que un cambio de formato no aparezca como «todo cambió». El aviso se registra una vez por hash. El dueño confirma con `acknowledge_external_change`.

**Trampa**: un perfil editado a mano y guardado con otro formato hace que el sha no coincida. Hasta que el dueño confirme el cambio, Loro lo avisa pero lo sigue usando.

### 14. Continuidad del principal (`orchestrator/context.py`, C-48)

Cuando el principal cambia de motor, o su conversación crece demasiado, Loro cuida que el relevo no pierda el hilo:

- `history_text`: los últimos 14 mensajes de la orquestación, cada uno recortado a 1500 caracteres, con su rol traducido. Se usa para el relevo.
- `takeover_prompt(previo, motivo, historial, actual)`: el prompt de un principal que sustituye a otro. Le dice que no ha visto la conversación anterior, que compruebe el estado real de la carpeta antes de afirmar nada, y le da el historial.
- `fresh_start_pending` y `fresh_conversation_prompt`: el turno siguiente a un «inicio nuevo» con resumen. `tasks_text` añade los últimos 8 encargos y si ya llegó su informe.
- `principal_context`: el medidor de memoria del principal y el aviso de «conversación larga», tomados de la última respuesta del principal. Un aviso de compactación o de conversación nueva los vacía hasta la siguiente respuesta.
- `compact_principal`: la compactación bajo demanda. Envía `/compact` a la conversación del principal con el mismo mecanismo que el chat. Solo para motores que la soportan (`context_hints.CAN_COMPACT`). Al terminar guarda un aviso `COMPACTED`.
- `context_notice`: guarda un mensaje de rol `notice` con `context = fresh | compacted`, para que el aviso también aparezca al reabrir la orquestación.

El flujo automático de C-48 lo decide `after_batch` en `loop.py`: si `compact_after_batch` está activo, el medidor pasó el umbral (`compact_hint`) y no hay trabajo en segundo plano, el siguiente turno empieza en conversación nueva (`forget_principal_conversation`).

### 15. Plan previo (`orchestrator/plan.py`, tarea 73)

Con `plan_first = true`, cada petición nueva del dueño recibe primero un **turno de solo lectura** del principal. Sus delegaciones no se ejecutan: se convierten en un plan.

#### 15.1 Estados del plan

`pending` (espera al dueño), `approved` (el dueño dijo «Adelante»), `replaced` (pidió cambios, o escribió otra cosa) y `cancelled`. El plan vive en `meta.plan` de la respuesta del principal (`store.set_plan_status`).

#### 15.2 Cómo se decide cada paso

- `steps_for`: asigna un **paso** a cada encargo. Un encargo se une al paso anterior si puede correr a la vez que todos los de ese paso (ámbitos que no se solapan, y `max_parallel` lo permite). Un encargo con `after` siempre va en un paso posterior a todos sus prerrequisitos.
- `build_plan`: para cada encargo guarda el ejecutor que elegiría Loro **ahora** (`draft_plan` en `loop.py`, sin probar capacidades ni lanzar nada), el motivo si nadie puede (`unavailable`), la instrucción (4000 caracteres como máximo) y el número de rondas estimado.
- `pending_plan`: el último plan pendiente, siempre que no haya un mensaje del dueño después.

#### 15.3 Respuestas del dueño

- **«Adelante»** (`plan_action: "approve"` en `/orchestrations/stream`): `approved_note` le dice al principal que ejecute el plan tal cual, sin añadir ni quitar encargos. Si hay `after`, lo ejecuta todo a la vez con sus ids. Si no, lanza el paso 1 y el resto tras sus informes.
- **«Cambiar»**: un mensaje normal. El principal lo recibe con `replan_note` y rehace el plan.
- **«Cancelar»** (`POST /orchestrations/{id}/plans/{plan_id}/cancel`): cambia el estado a `cancelled`.

**Trampa**: un plan aprobado dos veces se ejecuta una sola (`set_plan_status` con `only_from = pending`).

### 16. Archivos tocados (`orchestrator/workspace.py`)

- `workdir_snapshot(workdir)`: foto del árbol de Git (`git status --porcelain -z --untracked-files=all`, máximo 3000 rutas), con `(mtime_ns, tamaño)` de cada archivo. Comparando dos fotos, Loro sabe qué tocó un turno **sea cual sea la herramienta** (editor, redirección de shell, script). Fuera de Git devuelve `{}` y solo cuentan los eventos de herramienta.
- `changed_file_context(workdir, files, scope)`: `git diff --stat` acotado (1000 caracteres, 40 archivos) y la lista de archivos fuera del ámbito declarado (máximo 20). Es solo informativo; la decisión de aplicar o no es de `worktrees.py`.

En el turno del ejecutor en serie, los archivos son la unión de lo que dicen sus herramientas (`files_changed`) y la diferencia entre la foto antes y después.

### 17. Uso de tokens (`orchestrator/usage.py`)

`usage_meta(raw)` normaliza los recuentos de cada motor: `input_tokens`, `output_tokens`, `cache_read…`, `new_tokens`, `processed_tokens`, `total_tokens` y `subagents`. Se guarda junto a cada mensaje, y `_accumulate_usage` suma los totales del turno, que van en el evento `done`.

### 18. Configuración sencilla (`orchestrator/roles.py` y `simple_setup.py`, CAP-29)

El dueño elige para cada ejecutor un **papel** (`simple`, `all` o `complex`) y un nivel de **reserva de cuota** (`none`, `some`, `plenty`). Loro rellena lo demás con tablas fijas:

| Papel | Coste | Aptitudes de partida (muestra) |
|---|---|---|
| `simple` | `low` | `codigo-sencillo` 4, `comandos` 4, `documentacion` 4, `codigo-complejo` 1, `revision` 2 |
| `all` | `normal` | 3 en todas las áreas |
| `complex` | `high` | `codigo-complejo` 5, `revision` 5, `refactor` 5, `codigo-sencillo` 3 |

- Reservas de cuota: `none` = 0 %, `some` = 15 %, `plenty` = 30 %. Fijan el umbral del principal y de los ejecutores, y anulan los umbrales por ejecutor.
- Aptitudes deducidas por modo: un ejecutor en modo `plan` queda en «no» para construir, instalar o publicar (`READ_ONLY_CANNOT`). Lo demás queda en «desconocido».
- `PARALLEL_WHEN_ON = 2`: el interruptor «Trabajar en paralelo» pone `max_parallel = 2`.

Las cifras son provisionales: cada una está marcada «(decidir)» y el sprint las lista como pendientes del dueño.

`simple_setup.py` añade:

- **Plantillas** (`templates`): «Rápido y barato» (`fast_cheap`), «Solo Claude» (`only_claude`, solo si hay Claude), «Mezcla de motores» (`mixed`), «Máxima calidad» (`max_quality`, con revisión final) y «Libre» (`free`, sin aptitudes ni permisos: el principal elige). Las plantillas se construyen con los motores instalados.
- **Principal por defecto**: el primero instalado de `claude`, `codex`, `agy`, `opencode`.
- **Motores de reserva automáticos** (`auto_fallbacks`): los instalados, del más barato al más caro. Un motor cuesta lo que cuesta su ejecutor más barato en el equipo; si no está en el equipo, cuenta como «normal».
- `simple_settings`: lo que la interfaz necesita para la pantalla sencilla (papeles, aptitudes, reservas, capacidades deducidas por modo y plantillas).

### 19. Cuota visible (`orchestrator/quota_view.py`, CAP-28)

`participant_quotas(profile, counting)` devuelve la cuota de cada participante, con su ventana limitante, su reserva y `below_reserve`. Si un ejecutor está por debajo de su reserva, `falls_to` indica el primer otro ejecutor que no lo está. Un porcentaje desconocido nunca cuenta como «bajo reserva».
### 20. Tablón y preguntas del equipo (`team_talk.py`, CAP-13)

Mientras los ejecutores trabajan, la orquestación tiene un **tablón** y un canal de preguntas. Todo se guarda como mensajes de la orquestación con rol `team` (`TEAM_ROLE`), en modo solo añadir. Su estado se calcula plegando esos mensajes (`TeamState.fold`). Por eso sobrevive a un reinicio y aparece en la conversación del ejecutor, en la vista «Live» y en el informe exportado.

#### 20.1 Tipos de mensaje

- **Nota del tablón** (`note`, `loro_team_note`): un aviso que afecta a los demás («cambié esta firma», «no toques este archivo»). Nadie se detiene por ella; los demás la leen con `loro_team_inbox`.
- **Pregunta al principal** (`question`, `loro_ask_principal`): solo para una decisión que bloquea. Exige un motivo de la lista `WHY_CODES` (`scope`, `design`, `destructive`, `ambiguous`). Admite hasta 4 opciones. El ejecutor sigue con otra parte.
- **Respuesta** (`answer`), **mensaje del principal** (`message`, `loro_team_message`) y **decisión** (`decision`, `loro_team_decision`).
- **Tarjeta para el dueño** (`owner_question`): cuando el principal no puede decidir (irreversible, mucho más cuota de la prevista, decisión de producto).

#### 20.2 Flujo de una pregunta

```mermaid
sequenceDiagram
    participant E as Ejecutor
    participant T as TeamTalk
    participant P as Principal (consulta)
    participant D as Dueño
    E->>T: loro_ask_principal(motivo, opciones)
    T-->>E: «Sigue con otra parte; revisa loro_team_inbox»
    T->>P: consulta de solo lectura (rol consult, máx. 180 s)
    alt el principal responde
        P-->>T: answer
        T-->>E: «[Loro · el principal responde…]»
    else el principal no puede decidir
        P-->>T: owner (tarjeta)
        T->>D: «Esperando por ti» (máx. 600 s)
        D-->>T: owner_answer o owner_dismiss
    else sin respuesta
        T-->>E: elige la opción más prudente y regístrala con loro_team_decision
    end
```

- La **consulta** es una llamada aparte al motor del principal, con su propio consumo de cuota (rol `consult`). Su texto se analiza con `parse_consult`: `("answer", texto, [])`, `("owner", pregunta, opciones)` o `("none", "", [])`.
- Tiempos: **180 s** sin respuesta (`ANSWER_WAIT_SECONDS`) → el ejecutor decide. **600 s** sin respuesta del dueño (`OWNER_WAIT_SECONDS`) → esa parte queda sin hacer y se dice en el informe.
- Límites por tarea: **5** preguntas (`MAX_QUESTIONS_PER_TASK`), **5** escrituras del principal (respuestas y mensajes, `MAX_PRINCIPAL_WRITES_PER_TASK`), **5** notas (`MAX_NOTES_PER_TASK`) y **1** tarjeta para el dueño (`MAX_OWNER_CARDS_PER_TASK`). Texto: 500 caracteres la pregunta, 300 la respuesta y la nota.
- Límite por ronda: **20** mensajes (`MAX_MESSAGES_PER_ROUND`). Al agotarlos, el tablón se cierra para esa ronda (`board_closed_text`) y cada ejecutor decide solo.

#### 20.3 Decisiones sin respuesta

Cuando un ejecutor decide sin respuesta, lo registra con `loro_team_decision` (pregunta, elección, archivos y líneas). Al terminar la tarea, `leave()` devuelve un bloque que se pone **al principio del informe** (`report_header`): el principal revisa cada decisión contra el código y la cierra con `loro_close_decision`. Mientras no se cierre, la vista «Live» la muestra como «pendiente de revisión» (`principal_reminder` en el siguiente turno del principal).

#### 20.4 Cómo le llega al ejecutor

- `join()` al arrancar: la tarea recibe `executor_rules` (qué puede preguntar y cuándo, y las últimas 10 notas del tablón de la petición) y se marca si puede **oír** mientras trabaja (`hears_while_running`; por ahora Claude Code). Si el motor oye, el mensaje se inyecta en la sesión en marcha (`_deliver` → `injected`). Si no, espera en su buzón (`inbox`).
- Los mensajes llevan el prefijo `[Loro · …]`.
- `leave()` al terminar: deja de oír y cierra las preguntas que quedaron abiertas.

#### 20.5 Trampas

- Cada tarea tiene su propio cupo de preguntas, aunque compartan lote.
- Una pregunta sin motivo válido se rechaza con un error de herramienta (`TalkError`), para que el ejecutor la reescriba.
- `ask` devuelve enseguida: la respuesta se decide en segundo plano (`_handle`), así que el ejecutor no espera a la consulta.

### 21. Vista del equipo en vivo (`team_board.py`, tarea 64)

`TeamBoard` muestra qué hace cada ejecutor de un trabajo en segundo plano. Vive **solo en memoria**: se alimenta de los mismos eventos que va al registro de auditoría, y al terminar el trabajo lo que queda es su informe.

- `apply(oid, ev)`: procesa cada evento (delegación, paso, informe, pregunta).
- `progress(oid, did, text)`: texto de progreso de una tarea (lo usa `team_progress` en `routes/orchestrator.py`).
- `drop(oid, tasks)`: retira las tareas que terminaron sin informe (paradas o fallos).
- `children(oid)`: las tareas como hijos de su fila en la lista de conversaciones (CAP-2), las más recientes primero, máximo 20.
- `describe_action` y `action_line`: una acción del ejecutor para el cliente, por ejemplo «Editando orchestrator-live.js» o «Ejecutando: npm test». Límites: 120 acciones recientes por tarea, 200 notas, 40 acciones mostradas y 1500 caracteres por texto.
- `STALL_SECONDS = 600`: sin actividad en diez minutos, la tarea se marca como atascada.

El tablón se anuncia con el evento de socket `team`. Las vistas «Live» del trabajo en primer plano usan `orchestration_live`.

### 22. Permisos del ejecutor (`executor_permissions.py`, tarea 72)

En **modo seguro**, un ejecutor que puede actuar no decide por sí mismo: sus peticiones de permiso van **al dueño** (nunca al principal). Así lo dice `asks_owner` en `run_child`: es verdadero si el turno es de ejecutor, no es de solo lectura y el modo no es `plan`.

- Cada petición se etiqueta con el motor y la tarea (`tag`) y entra en los eventos de la orquestación: tarjeta en el chat, fila del tablón y elemento de «Esperando por ti» (`inbox_item`).
- Solo las clientes del dueño contestan, por el mismo endpoint que cualquier permiso del chat (`POST /chat/permission`).
- Si nadie contesta en **180 s** (`ABANDONED_PERMISSION_SECONDS`), `deny_when_unanswered` **deniega** la petición y el ejecutor recibe el motivo (`UNANSWERED`). Así la tarea continúa sin esa acción en lugar de quedarse colgada.
- En trabajo en segundo plano, un permiso del **principal** sin respuesta en 180 s cancela el trabajo: queda en «Esperando por ti» y libera el proyecto (`abandon_if_unanswered`).

### 23. Parada de una tarea (`task_stops.py`, C-64)

El dueño detiene **una** tarea desde su tarjeta, con un motivo opcional (500 caracteres como máximo):

- `TaskStops.track(oid, did, runtime)` asocia el proceso del ejecutor a su tarea. `requested` consulta si hay parada pedida; `untrack`, `forget`.
- Se termina el proceso del ejecutor y su turno acaba como `cancelled` con `stopped_by_owner`. `stopped_event` produce ese evento. Nunca lleva a un relevo.
- El lote trata la tarea como cancelada: si era paralela, sus cambios se guardan como **parche**, no se aplican. El principal recibe el motivo (`owner_stopped_note`) para no relanzar lo mismo.
- `IntegrationStarted` marca el punto a partir del cual la fusión ya no se puede detener.
- Vive en memoria: un reinicio termina de todas formas los trabajos.

Endpoint: `POST /orchestrations/{id}/delegations/{did}/stop` (`routes/orchestrator.py`, línea 599). El cuerpo puede llevar `reason`. Responde `{"ok": true, "stopped": bool}`; `404` si no existe la orquestación o la tarea, y `409` si la tarea ya tiene informe o ya no corre.

### 24. Varias versiones (`team_versions.py`, tarea 67)

«Varias versiones» pide la **misma tarea** a dos o tres ejecutores de **motores distintos**. Cada versión corre en su copia de trabajo con rama propia, y **nunca se fusiona por sí sola**: las versiones no se encuentran, así que no aplica la regla de ámbitos.

#### 24.1 Flujo

1. `team_reviews.prepare_versions(prompt, profile, count)`: `count` es 2 o 3. Hacen falta ejecutores de al menos dos motores que puedan escribir (`version_engines`). Si hay menos motores que versiones, se hacen tantas como motores (mínimo 2).
2. `pick_versions`: elige un ejecutor por motor como cualquier encargo (reservas de cuota, sesión y aptitud). Tras cada elección, excluye a todos los ejecutores de ese motor.
3. `run_versions`: corre las versiones a la vez, en `tools_for` (copias con rama temporal, para que el ejecutor pueda hacer commits).
4. `_compare`: un **revisor de solo lectura** (el de la revisión final, de un motor distinto al que escribió si puede) lee cada diff contra el objetivo y recomienda una (`recommended`: número 1-based, 0 = ninguna).
5. El conjunto queda **pendiente** en la meta de la respuesta del principal (`versions`), a la espera de la decisión del dueño.

#### 24.2 Estados del conjunto

- `pending`: las copias siguen ahí. El dueño puede aplicar una o descartarlas todas.
- `applied`: la elegida entró con el mismo mecanismo que un encargo (`worktrees.merge`). Las otras pasan a parches. Todas las copias se borran.
- `discarded`: nada entra; todas las versiones quedan como parches y se borran las copias.

#### 24.3 Endpoints

- `GET /orchestrator/versions/preview`: quién haría cada versión ahora y cuánta cuota le queda a cada motor, para la confirmación.
- `POST /orchestrations/{id}/versions/{set_id}/apply`: «Aplicar esta»; body con la versión elegida.
- `POST /orchestrations/{id}/versions/{set_id}/discard`: «Descartar todas».

#### 24.4 Trampas

- `resolve()` mantiene las copias hasta que el resultado queda registrado (`remove_copies=False` y luego `discard_copies`). Si el proceso falla entre medias, el conjunto sigue «pendiente» y no se pierde trabajo (SGF-01).
- Antes de borrar una orquestación, sus versiones pendientes se convierten en archivos de parche (`keep_pending_as_patches`, SGF-02).

### 25. Segunda opinión y comité (`team_reviews.py`, ORQ-13)

Son turnos **de solo lectura** del principal con otros motores:

- **Segunda opinión** (`second_opinion`): el principal delega **una vez**, con `writes = false`, a un ejecutor de **distinto motor** que el principal. Necesita al menos uno.
- **Comité** (`committee`): delega a **dos** ejecutores de motores distintos, con la misma pregunta y sin ver la opinión del otro. Necesita ejecutores de al menos dos motores.

`prepare(kind, prompt, profile)` devuelve el texto que el dueño ve («Segunda opinión: …», «Comité: …»), la instrucción para el principal y una copia del perfil con `max_executor_mode = plan`, `principal.mode = plan` y `background = false`. Nadie edita nada. Con segunda opinión sube `max_rounds` a al menos 2; con comité, a al menos 3.

Se piden con `POST /orchestrations/stream` y `kind` = `second_opinion` o `committee`. `kind` = `versions` va por el camino de la sección 24.

### 26. Trabajo en segundo plano y entrega de informes (`routes/background.py`, ORQ-04 y REV-066)

Con `profile.background = true`, al entregar el lote el turno del principal **termina** y el trabajo sigue solo:

1. `begin_orchestration_turn` reserva la carpeta y lanza el primer turno. Si el lote se puede entregar (`hand_off`), el turno responde con `done` y `background = n`.
2. `start_background` registra la ranura del turno como trabajo de fondo (`background_jobs`), anuncia las tareas al tablón y lanza `drive_background`.
3. `drive_background` consume el lote, guarda cada evento en el registro de auditoría, y al terminar recoge el informe final (`_principal_prompt`) y los archivos cambiados (`changed`, para la revisión final, C-46).
4. El informe **se guarda en disco** como pendiente (`add_pending_report`, columna `pending_report_json`) y se intenta entregar al principal con `hand_over_report`:
   - Si el proyecto está ocupado (`BUSY`), reintenta durante **30 minutos** (`REPORT_BUSY_WAIT_SECONDS`), cada **3 s** (`BACKGROUND_RETRY_SECONDS`).
   - Si el principal no arranca, lo intenta **3** veces (`REPORT_START_ATTEMPTS`).
   - Si no se puede entregar, el informe queda en **«Esperando por ti»** con su motivo, para entregarlo a mano.
5. `POST /orchestrations/{id}/reports/{report_id}/deliver` («Entregar ahora») hace un intento único y dice por qué no pudo.

El turno que trae el informe **no** cuenta como petición del dueño (`record_prompt = false`) y sigue contando rondas (`start_round`), para que los informes no encadenen delegaciones sin fin.

#### 26.1 Reenganche tras un reinicio

- Los informes pendientes sobreviven (columna `pending_report_json`).
- Las versiones pendientes sobreviven como copias, y `discard_orphans` borra las copias que nadie reclamará (`keep` protege las de versiones pendientes).
- Los trabajos en marcha **no** se reanudan: un reinicio los termina (`task_stops`, `TeamBoard` y los `RunSlot` viven en memoria). Lo que quedó en disco se ve como «Esperando por ti» o como informe no entregado.
- Un cliente que vuelve a conectar se reengancha con `GET /orchestrations/{id}/events?after_seq=N`, que reenvía los eventos desde esa secuencia. Si no hay turno en marcha, responde `410`.

### 27. Cola compartida (`prompt_queue.py`, C-105)

Desde C-105 el orquestador usa la **misma cola** que los chats (`prompt_queue.py`). Un mensaje para una orquestación lleva `conversation_id` = id de la orquestación y el tipo `ORCHESTRATOR`. Sale en cuanto su carpeta está libre, sea cual sea la pantalla desde la que se mandó: móvil o web ven la misma cola.

- Un mensaje para una orquestación que no existe **no** se encola: un mensaje nuevo arranca la orquestación con su primer turno.
- Si lo que bloquea el mensaje es una orquestación en marcha, quitar el bloqueo exige confirmación: `Enviar ahora` responde `409` con `stops_orchestration` hasta que el cliente manda `stop = true` (C-32).
- Tras «Detener» o un error, lo que espera en esa carpeta espera al dueño. Por cuota, la cola reanuda sola cuando vuelve a haber (MOT-04).

### 28. Eventos en vivo y su seguimiento

- El **flujo** de un turno es `POST /orchestrations/stream` (`routes/background.py`). Devuelve un `text/event-stream` con los eventos del turno (`orchestration`, `delegation`, `delegation_waiting`, `report`, `scope_warning`, `substitution`, `executor_unavailable`, `quota_guard`, `plan`, `done`, `error`…). Acepta `plan_action = approve` (§15) y `kind` (§25, §24).
- El **aviso de cambio** llega por el socket de la app: `orchestration_live` (algo cambió en una tarea de un turno en primer plano) o `orchestration_update` (un informe en segundo plano, un turno que empieza o acaba). El evento `team` avisa de cambios en el tablón de trabajo de fondo.
- **Web** (`orchestrator-live.js`) y **Android** (`LoroApiClient`) no reciben el estado completo por el socket: **releen** `GET /orchestrations/{id}/live` cada vez que el aviso dice que algo cambió. Los dos hacen lo mismo con el informe y la conversación del ejecutor.
- `GET /orchestrations/{id}/live` (`routes/orchestration_live.py`) arma la vista desde las tiendas existentes (`build_live`): mensajes, tareas, registro de ejecuciones (`ChildRunLog`), tiempos, tokens, cuota y el estado de cada tarea. No guarda nada nuevo. Las preguntas del equipo llegan como tarjetas.
- `GET /orchestrations/{id}/messages/{seq}`: el texto completo de una línea que la vista recortó (`truncated`).
- Las conversaciones normales (no orquestadas) muestran sus subagentes con `GET /conversations/{cid}/team` y `GET /conversations/{cid}/team/tasks/{tid}/activity`. Es solo lectura: la historia se reconstruye desde la transcripción del motor.
- Las notificaciones de permiso pendiente se envían por webhook (`notify_webhook`) cuando el trabajo de fondo las necesita.

### 29. Relevo de tareas entre motores (`routes/relays.py`)

Un encargo puede **entregarse a otro motor** (la función «Continuar con otro agente»):

- `POST /tasks/handoff-preview` prepara un paquete **redactado** con la conversación del origen. No crea tarea ni envía turno.
- `POST /tasks/relays` guarda el relevo revisado. Ejecutarlo es un paso aparte e idempotente.
- `GET /tasks/relays/{request_id}` devuelve el estado del relevo.
- Si el paquete tiene datos sensibles, `POST /orchestrations/stream` rechaza el arranque con `409`: hay que generar una vista previa nueva.
- Al entrar en el orquestador desde un relevo, la conversación se enlaza con su tarea (`task_store.link_conversation`).

### 30. Copias de trabajo (`worktrees.py`)

Cada encargo paralelo corre en una **copia de trabajo** de Git (`git worktree`), creada desde el estado actual del proyecto: HEAD más los cambios sin confirmar y los archivos sin seguimiento.

#### 30.1 Creación

- `worktrees.create(…, branch=…)`: en una **copia de ejecutor**, la copia se pone en una rama temporal nueva desde el HEAD real del proyecto. Así el ejecutor puede confirmar y sus commits quedan sobre la historia real. Los cambios sin confirmar del proyecto se copian sin confirmar, y la línea base es un árbol (no un commit).
- `_bring_included`: copia lo que `.worktreeinclude` (§31) pide para compilar (`.env`, `node_modules`…). Nunca hace fallar la creación.

#### 30.2 Recogida y fusión

- `collect(tree)`: el cambio del ejecutor como **parche binario** contra la línea base. Los restos de herramientas (`__pycache__`, `node_modules`, `.DS_Store`) se quitan del parche y no llegan al proyecto.
- `merge(tree, did, apply, scope, busy, cancel_event)`:
  1. Lo que está dentro del ámbito se aplica si el parche entra limpio (`apply`).
  2. Lo que está **fuera** del ámbito se aplica si no choca con otra tarea en marcha (`busy`) ni con cambios sin confirmar del proyecto. Si choca, queda en el parche guardado.
  3. Los commits del ejecutor llegan al branch como commits si no hay choques (`_bring_commits`). Si los hay, entran como cambios sin confirmar y `commits_note` dice por qué.
  4. Si el parche no entra limpio, se intenta una **fusión a tres bandas** por archivo (`_merge_three_way`, C-43). Lo que sigue chocando **no se fuerza**: se guarda en `conflicts_dir` con sus tres versiones (`base`, `executor`, `current`).
  5. Con `apply = False` (tarea fallida o cancelada), no se toca nada y todo el parche queda guardado.
- `discard_orphans`: borra las copias huérfanas de un reinicio, con `worktree remove` y `prune`. El branch se borra solo si no tiene trabajo sin fusionar.
- Nada se sube (`push`) nunca.

#### 30.3 Ámbitos

- `scopes_overlap(a, b)`: dos encargos solo corren a la vez si sus ámbitos están declarados y no se solapan.
- `overlapping_paths`: el aviso que ve el principal («web ↔ web/static»).
- `files_outside_scope`: archivos cambiados fuera de todo ámbito declarado (ignora los de ruido).
- `broad_scope` (C-52): ámbitos que abarcan carpetas enteras, con los archivos rastreados que contienen.

#### 30.4 Trampas

- El parche de una tarea fusionada **a medias** puede dejar a otra tarea sin sus cambios: por eso el informe dice qué archivos entraron y qué archivos dependen de los que faltan.
- Una copia de HEAD suelto no puede confirmar en la rama del sprint si esa rama está abierta en otra carpeta. El ejecutor deja los cambios sin confirmar.

### 31. Qué necesita una copia para compilar (`worktree_include.py`, tarea 63)

Una copia nueva de Git no tiene archivos ignorados (`.env`, `local.properties`, `node_modules`, `.venv`). El proyecto declara los que sus copias necesitan:

- En `.worktreeinclude` (una ruta literal por línea; las líneas vacías y los comentarios se ignoran).
- En la clave `copy` de `.loro.json` (o `.voxnode.json`, compatibilidad): `copy.shared` lista lo que se **enlaza** en vez de copiarse (por ejemplo, `node_modules` compartido); `copy.max_size_mb` y `copy.max_entries` fijan el presupuesto de copia.

`bring(...)` copia (o clona con APFS en macOS, `_clone`, si el volumen lo permite) cada entrada en la copia. Reglas:

- Solo rutas **dentro** del proyecto (`_inside`): un enlace o una ruta que sale fuera se salta con su motivo.
- Protegidas: `_measure` marca si una entrada contiene algo protegido, y esas entradas no se copian.
- `only_missing`: en una copia ya existente, no sobrescribe lo que ya está.
- Nunca hace fallar la creación de la copia.

### 32. Costes y cuotas (`orchestration_cost.py`, tarea 71; `orchestration_summary.py`, C-51)

#### 32.1 Registro de turnos

`ChildRunLog` (`orchestration_summary.py`) guarda cada turno de cada agente (principal, ejecutor y consulta) con su hora de inicio y fin, su tarea (`delegation_id`), su motor y su modelo, y la lectura de cuota antes y después (`quota_before`, `quota_after`). Su tabla se crea al primer uso, así que el esquema de la orquestación no cambia. Las filas antiguas no tienen esos datos.

#### 32.2 Coste

`build_cost(orchestration, runs, ...)` devuelve tokens y cuota **aproximada** de:

- Totales, del principal, de cada ejecutor y de cada tarea.
- `other_tokens`: turnos sin tarea (la revisión final).
- `team_tokens`: las consultas del principal al equipo, aparte.
- `budget`: los topes configurados y las ventanas que ya los alcanzaron.

La cuota se mide como la **caída** de porcentaje entre dos lecturas de la misma ventana (`drop`). Si las lecturas no son comparables (desconocidas o de otra ventana), no se cuenta.

#### 32.3 Topes (tarea 71)

- `max_task_quota_percent`: tope **por encargo**. `task_over_cap` indica cuándo un encargo en marcha ha gastado ese porcentaje de su ventana. Se revisa cada `BUDGET_CHECK_SECONDS` = 60 s. Si se alcanza, Loro cierra el proceso del motor y el encargo termina con un error `budget` marcado `stopped_by_budget`. Ese error no provoca relevo: el principal recibe el fallo.
- `max_orchestration_quota_percent`: tope **por orquestación y motor**. `orchestration_block` impide dar nuevos encargos a ese motor una vez lo alcanza. El bloqueo cuenta como bloqueo de cuota en `choose_executor`.
- 0 = apagado. Por defecto los dos están apagados.

#### 32.4 Resumen por lote (C-51)

`batches()` resume cada lote (un mensaje del dueño y todo lo que provocó): duración, cuántos agentes trabajaron a la vez (`_max_simultaneous`), tokens y cuota. `principal_note` escribe una línea para el siguiente turno del principal, de modo que pueda recomendar con datos cuándo compensa el orquestador y cuándo basta el chat directo con subagentes.

### 33. Exportación (`orchestration_export.py`, tarea 58)

`GET /orchestrations/{id}/export?format=html|svg` (`routes/orchestration_live.py`):

- `html`: un informe autocontenido e imprimible a PDF (`build_report`). Usa la misma vista «Live» con límites amplios y el texto completo de cada tarea y de cada informe. Incluye el coste, la línea de tiempo, las decisiones sin respuesta y el diagrama.
- `svg`: solo el diagrama de ejecución (`diagram_file`, `build_svg`). Una fila por evento, con una leyenda de participantes. Los encargos se numeran en orden de delegación (`#1`, `#2`…), y `after` aparece como «espera a #2».
- `_Scrubber` oculta secretos, el token de la API y la carpeta personal en todos los textos, y quita los caracteres que XML no admite.
- El archivo llega con la cabecera de descarga (`attachment`) y el nombre sale de `slug`.

### 34. Aptitudes y sugerencias (`aptitude.py`, tarea 70)

Loro **propone** subir o bajar una aptitud a partir de los resultados reales. Nunca cambia el perfil por su cuenta.

- `outcomes_from_history`: un resultado por cada encargo calificado. Prioridad de las señales: **usuario > principal > fallo > corrección**.
- Puntuación: `bien` = 1, `regular` = 0,5, `mal` = 0. Las calificaciones del dueño cuentan doble.
- Los fallos por **cuota, sesión o presupuesto** (`ENVIRONMENT_ERRORS`) no cuentan contra la aptitud del ejecutor.
- Hace falta al menos **5** calificaciones (`MIN_RATED`). Si el éxito ponderado llega a **0,85** (`RAISE_AT`), propone subir; si baja de **0,50** (`LOWER_AT`), propone bajar.
- `suggestions` ignora el historial de otro modelo del mismo motor.
- `team_history` da al principal las últimas **30** calificaciones del proyecto (`HISTORY_WINDOW`), por ejecutor, en el bloque de equipo de su turno.

Endpoints (`routes/orchestrator_settings.py`): `GET /orchestrator/suggestions`; `POST /orchestrator/suggestions/apply` y `…/dismiss` (una sugerencia de aptitud); `POST /orchestrator/suggestions/capability/apply` y `…/capability/dismiss` (una capacidad confirmada o descartada, C-55); `POST /orchestrations/{id}/rating` (calificación del dueño).

Descartar guarda la evidencia en `aptitude_dismissals`: la sugerencia no vuelve a salir hasta que haya más evidencia.

### 35. Perfiles, versiones y ajustes (`routes/orchestrator_settings.py`)

Rutas principales (todas en `routes/orchestrator_settings.py`):

| Método y ruta | Qué hace |
|---|---|
| `GET /orchestrator` | Perfiles, perfil activo, cambios externos y versiones guardadas. |
| `POST /orchestrator/profiles` | Crea un perfil con nombre. |
| `PUT /orchestrator/profiles/{id}` | Cambia nombre o contenido de un perfil. |
| `POST /orchestrator/profiles/{id}/activate` | Lo activa. |
| `DELETE /orchestrator/profiles/{id}` | Lo borra (debe quedar al menos uno). |
| `PUT /orchestrator/profile` | Guarda el perfil activo. |
| `POST /orchestrator/decision-mode` | Cambia `quality`, `balanced` o `economy`. |
| `POST /orchestrator/versions/{id}/restore` | Restaura una versión guardada. |
| `POST /orchestrator/external-change/ack` | Confirma una edición hecha fuera de Loro. |
| `POST /orchestrator/proposals/{id}/accept` y `…/dismiss` | Acepta o descarta una propuesta de perfil de un agente. Las capacidades propuestas llegan como «desconocido». |
| `GET /orchestrator/models/{engine}` | Modelos disponibles del motor. |
| `GET /orchestrations` | Lista de orquestaciones. |
| `GET /orchestrations/{id}` | Una orquestación con sus mensajes. |
| `GET /orchestrations/{id}/delegations/{did}` | Un encargo con su informe completo. |
| `POST /orchestrations/{id}/compact` | Compacta la conversación del principal (§14). |
| `POST /orchestrations/{id}/new-conversation` | Empieza una conversación nueva del principal con resumen. |
| `POST /orchestrations/{id}/plans/{plan_id}/cancel` | Cancela un plan pendiente (§15). |
| `DELETE /orchestrations/{id}` | Borra la orquestación y sus mensajes (sus versiones pendientes pasan a parche). |

Una orquestación **no congela su perfil**: un perfil cambiado en la configuración se aplica al siguiente turno (`refresh_profile`). Si cambia el motor del principal, el cliente debe confirmarlo (`409 principal_changed`).

`PUT /orchestrator/profile` y `POST /orchestrator/profiles` validan con `OrchestratorProfile.from_dict` y rechazan un perfil que no valida.

### 36. Mapa de endpoints del orquestador

Lo que devuelven los endpoints de la sección 35 y los de cada módulo:

| Método y ruta | Módulo | Qué hace |
|---|---|---|
| `POST /orchestrations/stream` | `routes/background.py` | Un turno del dueño (crea la orquestación si hace falta). Acepta `kind` y `plan_action`. |
| `GET /orchestrations/{id}/events?after_seq=N` | `routes/background.py` | Reenganche a un turno en marcha desde una secuencia. |
| `GET /orchestrations/{id}/attachments/{name}` | `routes/background.py` | Archivo que envió el dueño o el principal. |
| `POST /orchestrations/{id}/reports/{rid}/deliver` | `routes/background.py` | Entrega ahora un informe pendiente. |
| `POST /orchestrations/{id}/delegations/{did}/stop` | `routes/orchestrator.py` | Detiene una tarea (§23). |
| `GET /orchestrations/{id}/live` | `routes/orchestration_live.py` | Vista «Live» completa. |
| `GET /orchestrations/{id}/messages/{seq}` | `routes/orchestration_live.py` | Texto completo de una línea. |
| `POST /orchestrations/{id}/team/questions/{qid}/answer` | `routes/orchestration_live.py` | El dueño responde una tarjeta del equipo. |
| `GET /orchestrations/{id}/export?format=html\|svg` | `routes/orchestration_live.py` | Exportación (§33). |
| `GET /conversations/{cid}/team` | `routes/conversation_team.py` | Subagentes de un chat (solo lectura). |
| `GET /conversations/{cid}/team/tasks/{tid}/activity` | `routes/conversation_team.py` | Actividad de un subagente. |
| `GET /orchestrator/versions/preview` | `routes/versions.py` | Vista previa de «varias versiones». |
| `POST /orchestrations/{id}/versions/{set}/apply` | `routes/versions.py` | Aplica una versión. |
| `POST /orchestrations/{id}/versions/{set}/discard` | `routes/versions.py` | Descarta todas. |
| `POST /tasks/handoff-preview`, `POST /tasks/relays`, `GET /tasks/relays/{rid}` | `routes/relays.py` | Relevo entre motores (§29). |
| `POST /chat/permission`, `POST /chat/cancel` | `routes/background.py` | Permisos y parada, también para el orquestador. |
| `POST /client/log` | `routes/background.py` | Registro de cliente (líneas saneadas). |

Las rutas que se llaman desde las herramientas MCP (`loro_delegate`, `loro_ask_principal`, `loro_team_*`, `loro_rate_delegation`, `loro_read_report`, `loro_propose_orchestrator_profile`) no van por HTTP: el servidor las lee del turno en curso (`mcp_grants`, §37).
### 37. Cómo llegan las herramientas MCP al orquestador

Las herramientas `loro_*` que usan los agentes no son llamadas HTTP. Son un servidor MCP que Loro arranca para cada turno (`mcp_grants`, `mcp_server.py`). La concesión (`grant`) se prepara en `run_child` y se llena a medida que el agente llama a las herramientas:

- **Principal**: `mcp_grants.make_principal(grant)` pone en el turno `mcp_delegations` (de `loro_delegate`), `mcp_ratings` (de `loro_rate_delegation`), `mcp_questions` (de `loro_ask_user`), `mcp_attachments` (de `loro_send_file`) y los ids de ejecutor válidos. Con `plan_only`, las delegaciones son solo plan.
- **Ejecutor**: `mcp_grants.make_executor(grant, oid, did)` ata sus llamadas a su tarea. Por eso `loro_ask_principal`, `loro_team_inbox`, `loro_team_note` y `loro_team_decision` saben a qué encargo pertenecen.
- `loro_read_report` lee un informe entero por `delegation_id` cuando el texto que vio el principal estaba recortado.
- `loro_propose_orchestrator_profile` propone un perfil. Las capacidades propuestas llegan como «desconocido» (`strip_proposed_capabilities`); solo el dueño confirma un «sí».

Las herramientas que el principal puede llamar, resumidas:

| Herramienta | Quién la usa | Efecto |
|---|---|---|
| `loro_delegate` | principal | Propone un encargo (validado como un bloque de texto). |
| `loro_rate_delegation` | principal | Califica un encargo: `bien`, `regular` o `mal`. |
| `loro_team_status` | principal | Preguntas abiertas, decisiones por revisar, respuestas del dueño y notas recientes. |
| `loro_team_message` | principal | Escribe a un ejecutor en marcha (máx. 5 escrituras por tarea). |
| `loro_close_decision` | principal | Cierra una decisión tomada sin respuesta, tras revisarla. |
| `loro_ask_user` | principal | Tarjeta de pregunta al dueño, con botones. |
| `loro_read_report` | principal | Informe completo por `delegation_id`. |
| `loro_send_file` | principal | Archivo para el dueño (`[[SEND_FILE:…]]`). |
| `loro_propose_orchestrator_profile` | principal | Propuesta de perfil para aprobación. |

Las herramientas de ejecutor (`loro_ask_principal`, `loro_team_inbox`, `loro_team_note`, `loro_team_decision`) están descritas en §20.

### 38. Ciclo de vida de un encargo

```mermaid
stateDiagram-v2
    [*] --> Propuesto: loro_delegate o bloque de texto
    Propuesto --> Esperando: tiene after sin terminar
    Propuesto --> Plan: plan_first (solo muestra)
    Plan --> Propuesto: «Adelante»
    Esperando --> Propuesto: sus after terminaron bien
    Esperando --> NoIniciado: un after no terminó bien
    Propuesto --> Rechazado: ningún ejecutor puede (executor_unavailable)
    Propuesto --> Lanzado: ejecutor elegido, copia creada
    Lanzado --> Sustituido: cuota o sesión (quota_policy auto)
    Sustituido --> Lanzado: nuevo intento (attempt + 1)
    Lanzado --> Parado: el dueño lo detiene (stopped_by_owner)
    Lanzado --> Informe: el ejecutor termina
    Informe --> Hecho: estado done
    Informe --> HechoProblemas: done_with_problems
    Informe --> NoHecho: not_done
    Informe --> ParchePendiente: conflictos guardados (done_with_patch_pending)
    Lanzado --> Presupuesto: supera el tope de cuota (error budget)
    Hecho --> [*]
    ParchePendiente --> [*]: el encadenado sigue; el parche lo aplica alguien
    NoHecho --> [*]
    HechoProblemas --> [*]
    Parado --> [*]
    Presupuesto --> [*]
    Rechazado --> [*]
    NoIniciado --> [*]
```

Notas sobre el diagrama:

- `Lanzado → Informe` pasa por la fusión (lotes) o directamente (serie). En lotes, la fusión decide si el resultado es `done_with_patch_pending`.
- `Presupuesto` no lleva a relevo: se informa al principal como fallo.
- `ParchePendiente` desbloquea a los que esperan (`COMPLETED`), pero el parche sigue sin aplicar hasta que alguien lo aplique.

### 39. Vista de usuario de una orquestación

Lo que ve el dueño en la web y en Android, en orden:

1. **El turno del principal**: su respuesta y el aviso de cada encargo que lanzó.
2. **Encargos**: cada uno con su ejecutor, su motor, su modelo, su área y dificultad, si escribe, su ámbito, el motivo de elección y el estado.
3. **Informes**: el texto del ejecutor, los archivos que tocó, si entraron o están en parche, la comprobación de Loro y el aviso de ámbito.
4. **Esperando por ti**: tarjetas de preguntas del equipo, permisos de ejecutores, informes sin entregar y decisiones por revisar.
5. **Costes**: tokens y cuota por agente y por tarea (§32).
6. **Versiones**, si las hay: la comparación y la decisión (§24).
7. **Exportación**: informe HTML o diagrama SVG (§33).

### 40. Trampas consolidadas

1. **Un parche pendiente no está aplicado.** Hasta que alguien lo aplique, el proyecto no tiene ese cambio.
2. **Un bloque de delegación con `turn=` de otro turno** se trata como texto. Solo cuenta el id que Loro puso en el prompt de este turno.
3. **`Escribe` con cualquier valor que no sea «sí» o «no»** invalida el bloque entero (queda visible como texto).
4. **Una cabecera después del texto** no se aplica: se avisa una vez y el principal debe reescribir el bloque (C-102).
5. **Un encargo sin `scope` no corre a la vez que otro** que sí lo declara (`plan_for` lo rechaza con un aviso).
6. **Dos encargos con el mismo `id`** rechazan todo el turno (`dependency_error`).
7. **`after` que apunta a un id sin encargo** rechaza todo el turno.
8. **Un ciclo de `after`** rechaza todos los encargos del turno, no solo los del ciclo.
9. **La copia de un ejecutor no puede hacer commit** en la rama de un sprint abierta en otra carpeta.
10. **Un conflicto de fusión no se resuelve solo.** Se deja en `conflicts_dir` y el informe lo dice.
11. **La comprobación no se ejecuta como texto.** Solo `test`, `lint` o `build`, con el comando detectado por Loro.
12. **Un revisor que falla no bloquea** la respuesta final.
13. **Una orquestación no congela su perfil**: un cambio de configuración vale desde el siguiente turno.
14. **Un perfil editado a mano** se avisa como cambio externo hasta que el dueño lo confirma.
15. **Un reinicio termina los trabajos en marcha.** Los informes pendientes y las versiones sobreviven; las tareas no se reanudan.
16. **Las decisiones sin respuesta** no cuentan como resueltas hasta que el principal las cierra.
17. **Un fallo por cuota o sesión** cambia de ejecutor solo con `quota_policy = auto`. Con `offer`, el dueño decide.
18. **Un tope de cuota por tarea** detiene el proceso del motor y no provoca relevo: el principal recibe el fallo con su causa.

### 41. Lo que no pude verificar del todo

- **`_measure` y los archivos protegidos** (`worktree_include.py`): leí la firma y el docstring, no el cuerpo completo de la comprobación de protegidos. El texto de este documento dice «protegido» sin entrar en la lista exacta.
- **Constantes de `routes/orchestrator.py` (`stops`, `ctx.copies`, `foreground_board`)**: los nombres están, pero no leí cómo se rellenan en primer plano.
- **Módulos de comprobación de capacidades** (`capability_probe.py`, `OWNER_ONLY`): solo leí cómo los usa el orquestador (sonda antes de un encargo), no su prueba.
- **Clientes de Android en detalle**: confirmé los endpoints y el patrón «releer al avisar» en `LoroApiClient.kt`, no cada pantalla.
- **`orchestration_export.py` y `orchestration_live.py`** (tamaño grande): leí docstrings, constantes y la forma de las funciones públicas, no el cuerpo de cada sección del informe.
- **`prompts.principal_instructions`**: leí los textos de equipo y de cadenas, no la función completa (que arma el bloque de contexto según el perfil).
- **`context_options.py`, `knowledge_context.py`, `engines.py`** (de los que dependen `principal_context`, `strip_title_blocks` y los bloques internos de Loro): solo los nombres y el uso desde el orquestador.

### 42. Glosario

- **Principal**: agente con el que habla el dueño; decide y resume. Ver §3.
- **Ejecutor**: agente de la plantilla que hace un encargo. Ver §2.3.
- **Encargo / delegación**: una petición concreta del principal a un ejecutor (`Delegation`). Ver §2.2.
- **Ronda** (`round_no`): cada vuelta del bucle, incluido cada eslabón de una cadena. `max_rounds` la acota.
- **Eslabón**: lote de encargos de una cadena (`after`) que arranca cuando el anterior termina. Ver §9.
- **Lote**: encargos independientes ejecutados a la vez en copias separadas. Ver §5.
- **Copia de trabajo** (worktree): carpeta de Git aislada para un encargo. Ver §30.
- **Parche pendiente**: cambios de un encargo que no entraron en el proyecto y se guardaron para revisar. Ver §30.2.
- **Ámbito** (`scope`): rutas de archivos que un encargo declara como suyas. Ver §30.3.
- **Comprobación** (`verification`): el comando que el principal pide para verificar, que Loro ejecuta por su cuenta. Ver §8.3.
- **Revisión final** (ORQ-D): lectura de solo lectura del cambio al cerrar el turno. Ver §10.
- **Relevo**: sustituir un agente (principal o ejecutor) por otro motor cuando el primero se queda sin cuota o sesión. Ver §3.3.
- **Tablón del equipo**: notas y preguntas entre los agentes de una orquestación. Ver §20.
- **Tarjeta «Esperando por ti»**: algo que necesita al dueño (pregunta, permiso o informe sin entregar).
- **Segunda opinión / comité / varias versiones**: turnos de revisión o de comparación. Ver §24 y §25.
- **Plan** (tarea 73): lista de encargos que el dueño aprueba antes de ejecutar. Ver §15.
- **Tope de cuota** (tarea 71): límite de cuota por tarea o por orquestación. Ver §32.3.
- **Aptitud**: valor de 1 a 5 de un ejecutor en un área. Ver §2.3 y §34.

### 43. Índice de tareas y decisiones citadas

Las siglas que aparecen en el código y en este documento, con el tema que cubren. Sirven para buscar el origen de cada regla:

| Sigla | Tema | Sección |
|---|---|---|
| ORQ-01 | Techo de permisos del equipo | §2.3 |
| ORQ-04 | Trabajo en segundo plano | §26 |
| ORQ-05 | Tiempo límite del ejecutor | §3.3 |
| ORQ-13 | Segunda opinión y comité | §25 |
| ORQ-D | Revisión final | §10 |
| ORQ-VISTA, ORQ-VISTA-2 | Vista «Live» y títulos | §28 |
| C-34 | Ámbitos entre tareas en marcha | §5.1 |
| C-43 | Fusión a tres bandas | §30.2 |
| C-44 | Tarjetas de preguntas al dueño | §3.3 |
| C-46 | Cambios del principal en la revisión | §10 |
| C-47 | Archivos enviados por el principal | §12.3 |
| C-48 | Continuidad y compactación del principal | §14 |
| C-49 | Comprobación de Loro | §8.3 |
| C-51 | Resumen por lote | §32.4 |
| C-52 | Ámbitos amplios | §30.3 |
| C-53 | Principal en solo lectura | §23 y §37 |
| C-55 | Sonda de capacidades | §4 |
| tarea 58 | Exportación | §33 |
| C-64 | Parada de una tarea | §23 |
| tarea 68 | Estado de la tarea | §8.2 |
| tarea 71 | Presupuesto por cuota | §32.3 |
| C-75 | Ejecutor pedido bloqueado | §4 |
| C-76 | Red y navegador para pruebas | §3.3 |
| C-94 A | Estado de parche pendiente | §5.1, §8.2 |
| C-102 | Cabeceras tardías | §7.1 |
| C-103 | Suites en la comprobación | §8.3 |
| C-105 | Cola compartida | §27 |
| CAP-2, CAP-8, CAP-9, CAP-13, CAP-26, CAP-28, CAP-29 | Lista de conversaciones, vista, equipo, cuota y configuración sencilla | §18, §19, §20 |
| REV-043, REV-066 | Cabecera del informe y entrega pendiente | §8.4, §26 |
| SUB-1 | Subagentes de un chat | §28 |
| 70, 72, 73, 74 | Historial del equipo, permisos, plan y encadenado | §34, §22, §15, §9 |

### 44. Estado de este documento

Documento escrito leyendo el código del orquestador. La mayoría de las afirmaciones salen de los docstrings y del cuerpo de las funciones; lo que no se pudo confirmar, o se leyó solo en parte, se lista en la sección 41. No se ejecutó ninguna prueba: es un documento de lectura.



---

# 4. Conocimiento compartido, servidor MCP, proyectos y automatización

Capítulo técnico de Loro (antes VoxNode). Describe el código tal como está en `server/loro_api` a fecha de redacción (2026-12-14). Cada sección cita los archivos reales; cuando algo no se pudo comprobar en el código, se dice expresamente.

Convenciones: las rutas de archivo son relativas a `server/loro_api/` salvo que se indique otra cosa. `data_dir` es la carpeta de datos de Loro (`~/Library/Application Support/Loro` en macOS).

### Índice

1. [Alcance y mapa del capítulo](#1-alcance-y-mapa-del-capítulo)
2. [Memoria compartida](#2-memoria-compartida) — `knowledge_store.py`, `knowledge_service.py`, `knowledge_context.py`
3. [Skills: descubrimiento y lectura](#3-skills-descubrimiento-y-lectura) — `skills.py`, `skill_discovery.py`
4. [Skills integradas](#4-skills-integradas) — `builtin_skills.py`, `builtin_skills/`
5. [Prompts guardados](#5-prompts-guardados) — `prompt_store.py`
6. [Rutas de memoria, skills y prompts](#6-rutas-de-memoria-skills-y-prompts) — `routes/knowledge.py`
7. [Servidor MCP propio](#7-servidor-mcp-propio) — `mcp_server.py`
8. [Herramientas `loro_*`: catálogo completo](#8-herramientas-loro_-catálogo-completo) — `mcp_server.py`, `mcp_tools.py`
9. [Concesiones por turno, ámbitos y permisos](#9-concesiones-por-turno-ámbitos-y-permisos) — `mcp_grants.py`
10. [Configuración de herramientas y acciones de proyecto](#10-configuración-de-herramientas-y-acciones-de-proyecto) — `mcp_config.py`
11. [Rutas de herramientas y de actualizaciones](#11-rutas-de-herramientas-y-de-actualizaciones) — `routes/tools.py`
12. [Servidores MCP de terceros](#12-servidores-mcp-de-terceros) — `mcp_discovery.py`, `external_mcp.py`
13. [Proyectos y espacio de trabajo](#13-proyectos-y-espacio-de-trabajo)
14. [Git](#14-git)
15. [Automatización: tareas programadas](#15-automatización-tareas-programadas)
16. [Avisos al dueño](#16-avisos-al-dueño)
17. [Actividad](#17-actividad)
18. [Voz](#18-voz)
19. [Configuración inicial y diagnóstico](#19-configuración-inicial-y-diagnóstico)
20. [Subagentes, copias y módulos sin capítulo propio](#20-subagentes-copias-y-módulos-sin-capítulo-propio)
21. [Lo que no quedó claro](#21-lo-que-no-quedó-claro)

---

### 1. Alcance y mapa del capítulo

Este capítulo cubre cómo Loro guarda y entrega conocimiento a los agentes (memoria, skills, prompts), cómo expone sus propias herramientas por MCP, cómo gestiona proyectos y su espacio de trabajo, y cómo automatiza tareas y avisa al dueño.

```mermaid
flowchart LR
    subgraph Dueño
      W[Web / Android]
    end
    subgraph Servidor Loro
      R[routes/*.py] --> KS[KnowledgeService]
      KS --> KST[(knowledge.sqlite3)]
      KS --> SK[skills.py / skill_discovery.py]
      KS --> KC[knowledge_context.py]
      R --> MG[McpGrants]
      MG --> MT[mcp_tools.run_tool]
      MT --> KS
      MT --> OR[orquestador / team_talk]
    end
    subgraph Agente en turno
      E[Motor: Claude, Codex, OpenCode] --> MCP[mcp_server.py<br/>proceso stdio]
    end
    KC -- bloque de contexto --> E
    MCP -- POST /mcp/call + token del turno --> R
    W --> R
```

Flujo de una herramienta MCP:

```mermaid
sequenceDiagram
    participant A as Agente (motor)
    participant M as Loro MCP (mcp_server.py)
    participant S as Servidor (routes/tools.py)
    participant T as mcp_tools.run_tool
    A->>M: tools/call (JSON-RPC por stdin)
    M->>S: POST /mcp/call + X-Loro-Run (token del turno)
    S->>S: mcp_grants.get(token) → concesión del turno
    S->>S: ¿herramienta desactivada? (mcp_disabled_tools / grant.disabled_tools)
    S->>T: run_tool(grant, tool, args, ...)
    T-->>S: texto o ToolError
    S-->>M: {text, is_error}
    M-->>A: result.content (JSON-RPC)
```

---

### 2. Memoria compartida

La memoria es una colección de frases cortas («cómo se reinicia X», «el dueño prefiere Y») compartida por todos los motores. Vive en `data_dir/knowledge.sqlite3` (la ruta la fija `server.py:215`), nunca en el repositorio. Los agentes solo **proponen**; una propuesta queda pendiente hasta que el dueño la aprueba.

#### 2.1 `knowledge_store.py`

**Propósito:** almacén SQLite de memorias, propuestas de memoria, ajustes de skills, orígenes de skills y propuestas de skill.

**Constantes clave**

| Constante | Valor | Significado |
|---|---|---|
| `SCHEMA_VERSION` | 3 | versión del esquema (`PRAGMA user_version`) |
| `SCOPES` | `general`, `project` | ámbito de una memoria |
| `CATEGORIES` | `entorno`, `trampa`, `preferencia`, `decision`, `ubicacion`, `otro` | categoría obligatoria al proponer |
| `STATUSES` | `active`, `pending`, `discarded` | estado de una memoria |
| `MAX_TEXT` | 2000 | caracteres máximos de una memoria |
| `MAX_TITLE` | 120 | caracteres máximos del título |
| `MAX_SKILL_CONTENT` | 50 000 | caracteres máximos de una skill |
| `SIMILAR_THRESHOLD` | 0.6 | umbral de parecido (ver `similarity`) |
| `DISMISSED_MEMORY_DAYS` | 14 | días que una memoria rechazada queda vetada para nuevas propuestas |
| `TURN_MEMORY_LIMIT` | 12 | máximo de memorias que considera un turno, antes del presupuesto de caracteres |

**Funciones y clases clave**

- `similarity(a, b)`: máximo entre el solapamiento de palabras (Jaccard) y la razón de `difflib` sobre los primeros 1500 caracteres. Sin embeddings.
- `words(text)`: palabras de 3 o más letras sin palabras vacías.
- `default_title(text)`: primera línea recortada a 80 caracteres.
- `project_key(path)`: normaliza una carpeta a la raíz del repositorio (busca `.git` hacia arriba). Así una subcarpeta comparte memoria con su proyecto.
- `_refuse_links(path, boundary)`: rechaza escribir una skill si la carpeta o el archivo es un enlace simbólico (incluso roto) o si queda fuera de su carpeta permitida.
- `KnowledgeStore`: clase principal. Métodos:
  - `initialize()`: crea o migra el esquema (ver abajo). Antes de migrar llama a `db_backup.backup_before_migration`. Si la base tiene un esquema más nuevo que `SCHEMA_VERSION`, lanza `RuntimeError`.
  - `_validate(text, scope, project, category, title)`: rechaza vacíos, textos largos, ámbito o categoría inválidos, proyecto ausente para ámbito proyecto, y **cualquier texto que parezca un secreto** (usa `handoff.redact_secrets`).
  - `entries(status, project)`: memorias visibles para un proyecto (generales más las de ese proyecto, o todas si `project` es `None`).
  - `applicable(project, query, limit)`: memorias de un turno, ordenadas por solapamiento con la pregunta, luego las de ámbito proyecto, luego las más recientes.
  - `similar(text, project, exclude)`: memorias activas con parecido ≥ 0.6.
  - `add(text, scope, ..., pending=False)`: inserta; si `pending`, llama antes a `_check_not_repeated`.
  - `_check_not_repeated`: rechaza una propuesta parecida a una pendiente, o a una rechazada en los últimos 14 días.
  - `update(entry_id, **changes)`: edita y sube `version`. Si el título era el automático, lo recalcula con el texto nuevo.
  - `approve(entry_id, keep_both, **changes)`: activa una propuesta. Si `replaces_id` apunta a una memoria activa y no se pidió `keep_both`, **actualiza esa memoria** y descarta la propuesta (no se crean duplicados silenciosos).
  - `discard(entry_id)`: marca `discarded`.
  - `pending_counts(project)`: cuenta memorias y skills pendientes con `COUNT(*)`, sin leer filas (usado por el aviso de actividad, C-71).
  - Ajustes y orígenes de skills: `skill_enabled`, `set_skill_enabled`, `skill_sources`, `add_skill_source`, `remove_skill_source`.
  - Propuestas de skill: `propose_skill`, `get_skill_proposal`, `skill_proposals`, `discard_skill_proposal`, `approve_skill_proposal`.
  - `skill_path(name, scope, project, general_dir)`: ruta de la skill. Proyecto: `<raíz>/.agents/skills/<nombre>/SKILL.md`. General: `data_dir/skills/<nombre>/SKILL.md`.
  - `import_memories(memories, project)`: añade las que no existen (compara texto exacto con las activas).
- `KnowledgeError(ValueError)`: error de validación con mensaje seguro para mostrar (en español, vía `i18n.t`).

**Esquema SQLite** (`knowledge.sqlite3`)

| Versión | Qué añade |
|---|---|
| 0 → 1 | tablas `entries` (id, scope, project, category, title, text, status, origin, source_engine, source_conversation_id, replaces_id, version, created_at, updated_at), índice `entries_scope`, `skill_settings` (skill_id, enabled), `skill_sources` (path) |
| 1 → 2 | tabla `skill_proposals` (id, name, description, content, scope, project, origin, source_memory_id, status pending/created/discarded, path, timestamps) |
| 2 → 3 | `skill_proposals.retire_ids` (ids de memorias a retirar al crear la skill) y `overwrite` (0/1) |

Carpeta `skill_backups/` junto a la base: copia del `SKILL.md` anterior cuando una propuesta sobrescribe una skill existente.

**Flujo de una memoria propuesta por un agente**

```mermaid
flowchart TD
    A[Agente: loro_propose_memory o marca ASCII] --> V{¿Válida?<br/>texto, ámbito, categoría, sin secretos}
    V -- no --> X[Rechazada: ToolError o se ignora la marca]
    V -- sí --> D{¿Parecida a pendiente<br/>o rechazada en 14 días?}
    D -- sí --> X
    D -- no --> P[(entries, status=pending)]
    P --> U[Dueño revisa en la web o Android]
    U -- aprobar --> S{¿replaces_id activo?}
    S -- sí --> UP[Se actualiza la memoria existente]
    S -- no --> AC[status=active]
    U -- descartar --> DC[status=discarded]
```

#### 2.2 `knowledge_service.py`

**Propósito:** fachada que usan el chat y las ejecuciones relay. Decide si un turno recibe el bloque completo de contexto o solo un recordatorio, recoge las propuestas de la respuesta del agente y gestiona exportación e importación.

**Clase `KnowledgeService(store, data_dir)`** (instancia en `server.py:221`):

- `general_skill_dirs()`: `data_dir/skills` más las carpetas registradas por el dueño.
- `skills(project)`: `skill_discovery.discover(...)` con los ajustes de habilitado.
- `find_skill(skill_id, project)`: busca por id.
- `memory_budget(project)`: cuánto del presupuesto compartido ocupan las memorias de un proyecto. Devuelve `budget` (1500), `total`, `used`, `fits`, `left`.
- `context_for_turn(engine, conversation_id, workdir, query, turn_id, mcp, knowledge, proposals)`: devuelve `(bloque, clave)`.
  - Construye una plantilla con un id de turno de marcador (`"0"*16`) y calcula su hash SHA-256.
  - Si esa conversación ya recibió **exactamente la misma** plantilla (`_delivered`), devuelve solo un recordatorio de una línea con el id del turno actual. Así los turnos no repiten todo el bloque.
  - Si cambió algo, o es nueva, devuelve el bloque completo con el id del turno.
  - Cualquier excepción devuelve `("", "")` («el conocimiento nunca debe romper un turno»).
- `delivered(engine, conversation_id, key)`: confirma la entrega tras un turno correcto.
- `forget(engine, conversation_id)`: olvida la entrega (la siguiente recibe el bloque completo).
- `take_proposals(...)`: lee las marcas `[[LORO:memory …]]` de la respuesta, las guarda como pendientes y devuelve las guardadas con sus parecidos.
- `take_skill_proposals(...)`: igual para `[[LORO:skill …]]`.
- `export(project)`: memorias activas (texto, título, categoría, ámbito, sin proyecto) y skills con el cuerpo sin cabecera, con secretos ocultados (`redact_secrets`).
- `import_file(memories, skills, project)`: las memorias se añaden directamente (`import_memories`); **las skills llegan como propuestas** («los agentes siguen lo que dice una skill»). Cuenta añadidas, propuestas y omitidas.

#### 2.3 `knowledge_context.py`

**Propósito:** construir el bloque de contexto que se antepone al mensaje del usuario, y leer de vuelta las propuestas de la respuesta del agente.

**Delimitadores:** `[[LORO:contexto]]` … `[[/LORO:contexto]]`. El bloque va después del envoltorio del sistema y antes del mensaje; los historiales lo ocultan con `strip_context`.

**Presupuesto:** `DEFAULT_BUDGET = 1500` caracteres de memorias por turno. `fit_memories` toma las memorias en orden de prioridad; una que no cabe se **salta, no se corta**, y las siguientes aún pueden entrar.

**Funciones clave**

- `memory_text(entry)`: texto en una línea, sin espacios dobles (lo que cuenta el presupuesto).
- `build_context(entries, skills, turn_id, budget, mcp, knowledge, proposals)`: arma el bloque. Según el modo:
  - Con **MCP**: las memorias que no caben se listan como título e id, para leerlas con `loro_read_memory`; las skills como `nombre (id): descripción` para `loro_read_skill`; la invitación a proponer menciona `loro_propose_memory` y `loro_propose_skill`.
  - **Sin MCP** (p. ej. Antigravity, o cuando el MCP falló): memorias completas dentro del presupuesto; skills por nombre, descripción y **ruta de archivo**; la propuesta se hace con marcas de texto al final.
  - `knowledge` = `all` | `memories` (sin skills) | `titles` (solo títulos) | `none`. `proposals=False` quita la invitación.
  - Siempre incluye la invitación a proponer, «aunque no haya conocimiento», porque si no nadie empezaría a llenar la memoria.
- `extract_all_proposals(response, turn_id)`: lee las marcas finales de la respuesta. Solo acepta bloques cuyo `turn` coincide con el del turno; descarta bloques con `[[LORO` dentro o dentro de un bloque de código sin cerrar. Devuelve `(respuesta limpia, memorias, skills)`.
- `extract_proposals(...)`: envoltorio antiguo que solo devuelve memorias.
- `strip_context(text)`: quita de un mensaje guardado los bloques de contexto, la petición de nombre y los marcadores antiguos (`legacy_markers.normalize`).
- `title_request(turn_id)` y `extract_title(response, turn_id)`: en una conversación nueva se pide al agente un nombre de hasta 8 palabras al final de la respuesta; se lee y se quita de la respuesta visible. Máximo 80 caracteres.
- `progress_request()`: pide narrar en tareas largas (una línea cada pocos pasos).
- `read_only_request(turn_id)` y `extract_needs_write(response, turn_id)`: en un turno de solo lectura (C-32, proyecto ocupado por otro trabajo), el agente debe decir si necesita modificar archivos, mediante la marca `[[LORO:needs_write turn=…]]`.

**Trampas**

- Si el bloque no cambia, el agente **no lo recibe de nuevo**: solo el recordatorio con el id del turno. Por eso las marcas de propuesta deben llevar el id del turno del recordatorio, no uno inventado.
- El seguimiento de entregas vive **en memoria**. Tras reiniciar el servidor, cada conversación recibe el bloque completo una vez (es el lado seguro).
- Una marca de propuesta con un `turn` distinto al del turno se descarta en silencio.

#### 2.4 Pruebas relacionadas

Los tests de memoria y de contexto viven en `server/tests/` (no se han leído en este capítulo; la lista exacta no se ha comprobado).

---

### 3. Skills: descubrimiento y lectura

Una skill es una carpeta con un `SKILL.md` cuya cabecera YAML-like tiene `name` y `description`. Loro **no copia ni instala** skills al descubrirlas: solo las lista y las entrega.

#### 3.1 `skills.py`

**Propósito:** encontrar las skills existentes, sin copiar nada (sección 4.5 del diseño, según el docstring).

**Constantes:** `PROJECT_SKILL_DIRS = (".agents/skills", ".claude/skills")`; `MAX_SKILL_BYTES = 200 000` (más grande se ignora).

**Clases y funciones**

- `Skill` (dataclass inmutable): `id`, `name`, `description`, `path`, `scope` (`project` | `general`), `enabled`. `as_dict()` para la API.
- `skill_id(path)`: los 12 primeros caracteres del SHA-256 de la ruta **real**. Un id cambia si se mueve el archivo.
- `parse_front_matter(text)`: lee `clave: valor` de la cabecera; admite líneas continuadas con sangría. Quita comillas.
- `body(text)`: el contenido sin cabecera.
- `_scan(root, scope, seen, out)`: busca `root/SKILL.md` o `root/*/SKILL.md`. Resuelve enlaces (`resolve()`) y evita duplicados por ruta real.
- `discover(project, general_dirs, enabled)`:
  1. Busca en el proyecto (`.agents/skills`, `.claude/skills`).
  2. Busca en las carpetas generales. **Una skill de proyecto gana a una general con el mismo nombre.**
  3. Aplica el ajuste de habilitado por id.
- `read_skill(skill)`: lee el texto.

**Trampas**

- El nombre por defecto es el de la carpeta si la cabecera no tiene `name`.
- Un `SKILL.md` de más de 200 KB se ignora sin aviso.
- El id depende de la ruta: si el dueño mueve la carpeta de una skill, el ajuste de habilitado y cualquier enlace guardado dejan de coincidir.

#### 3.2 `skill_discovery.py`

**Propósito (C-99):** buscar skills hechas por otros en fuentes públicas, mostrar una ficha con un análisis local y convertir la elegida en una **propuesta** de skill. Nada se instala aquí.

**Fuentes** (comprobadas, según el docstring, el 2026-12-13):

- `claudeskills.info` (`/api/v1/search?q=…&limit=15`).
- Búsqueda de repositorios de GitHub con `topic:claude-skills`, ordenada por estrellas.
- skills.sh **se descartó**: su API oficial pide un token de Vercel y su `robots.txt` pide no usar `/api/`.

**Funciones clave**

- `default_fetch(url)`: `urllib` con tiempo de espera de 10 s y tope de 200 KB. Es la única función que hace red; los tests la sustituyen.
- `search(query, fetch, sources)`: consulta las fuentes **en paralelo** (un hilo por fuente). Una fuente que falla no oculta las demás: aparece en `failed`. Ordena por estrellas.
- `analyze(text)`: solo **lee el texto** y marca: `shell` (comandos de terminal), `deletes` (borrados), `reads_secrets` (variables de clave, `~/.ssh`, `.env`…), `injection` (frases tipo «ignora las instrucciones anteriores», en inglés y en español), `hosts` (dominios citados), `allowed_tools`, `scripts`.
- `detail(candidate, fetch)`: descarga el `SKILL.md` **solo** desde `raw.githubusercontent.com` (`_check_raw_url` rechaza otros hosts), comprueba el tamaño y añade la salud del repositorio.
- `repo_facts(owner, repo, fetch)`: consulta `api.github.com/repos/{owner}/{repo}` y avisa con `warnings`: `archived`, `no_license`, `fork`, `stale` (sin cambios en más de 365 días). Valida que owner y repo sean nombres seguros.
- `install_proposal(candidate, content)`: deduce nombre (normalizado a minúsculas y guiones), descripción y la etiqueta de origen `community:<fuente>:<ref>`.

**Flujo de una skill ajena**

```mermaid
sequenceDiagram
    participant D as Dueño (web/Android)
    participant S as routes/knowledge.py
    participant SD as skill_discovery
    participant ST as KnowledgeStore
    D->>S: GET /knowledge/discover?q=...
    S->>SD: search (fuentes en paralelo)
    D->>S: POST /knowledge/discover/detail
    S->>SD: detail → SKILL.md + analyze + repo_facts
    D->>S: POST /knowledge/discover/install
    S->>SD: detail de nuevo (no confía en lo que envió el cliente)
    S->>ST: propose_skill (pendiente, origen community:…)
    D->>S: POST /knowledge/skill-proposals/{id}/approve
```

**Trampas**

- La ficha descarga el texto de nuevo al instalar (no se fía del cliente).
- El análisis es heurístico: un `false` no garantiza que la skill sea segura.

---

### 4. Skills integradas

#### 4.1 `builtin_skills.py`

**Propósito:** escribe en la carpeta de skills generales las que vienen dentro de la app. Hoy solo existe una: `loro-para-agentes`, que explica cómo trabaja un agente dentro de Loro.

**Función `install(data_dir, source=BUILTIN_DIR)`** (llamada en `server.py:222` al arrancar):

- Para cada `builtin_skills/*/SKILL.md`:
  - Si el destino es un enlace simbólico, lo omite.
  - Si el destino existe y su hash **coincide con el que la app escribió por última vez** (estado en `data_dir/builtin_skills.json`), lo **actualiza** con el texto nuevo.
  - Si el destino existe y fue **editado por el dueño** (hash distinto al de la última escritura), lo **deja como está**.
  - Si el destino no existe pero el nombre está en el estado, el dueño **lo borró a propósito**: no se vuelve a crear.
  - Si no existe y no hay estado, lo crea.
- Nunca lanza excepciones: cada fallo se registra como aviso.

**Trampa:** si el dueño borra el archivo y luego una versión nueva de la app cambia la skill, **no** vuelve. Para recuperarla hay que borrar la entrada del estado en `builtin_skills.json`.

#### 4.2 `builtin_skills/loro-para-agentes/SKILL.md`

Un único archivo de 94 líneas (unos 16 KB). Explica a un agente cómo se usa Loro: herramientas `loro_*`, delegación, ámbitos, memorias y skills, marcas de texto sin MCP, permisos y trampas conocidas. No se ha leído su contenido completo en este capítulo: su resumen se basa en el nombre y en la descripción que se usa para listarla.

---

### 5. Prompts guardados

#### 5.1 `prompt_store.py`

**Propósito:** prompts reutilizables que comparten la web y Android. Vive en `data_dir/prompts.sqlite3` (`server.py:217`).

**Tabla `prompts`:** `id` (16 caracteres hexadecimales), `title`, `content`, `project` (cadena vacía = global), `created_at`, `updated_at`.

**Reglas**

- Contenido obligatorio, máximo 20 000 caracteres. Título opcional (si falta, se deduce de la primera línea) de máximo 120 caracteres. Proyecto de máximo 300 caracteres.
- `list(project)`: los globales más los de ese proyecto (los del proyecto primero); sin proyecto, todos.
- `update(id, title, content, project)`: si `project` es `None`, conserva el proyecto anterior.
- `delete(id)`: borrado físico.

**Trampa:** el cliente siempre envía el título y el contenido completos; no hay actualización parcial.

---

### 6. Rutas de memoria, skills y prompts

Fichero: `routes/knowledge.py` (445 líneas). Se registra con `register(app, ctx)`.

**Ayudas internas que conviene conocer**

- `_existing_or_default(project)` (C-79): si la carpeta ya no existe (copia de una tarea antigua, proyecto borrado), las **lecturas** de conocimiento usan la carpeta por defecto; las escrituras mantienen la carpeta pedida.
- `_checked_project(project)`: un proyecto enviado por el cliente debe estar **abierto por el dueño** (`ensure_registered_project`), para que una skill nunca acabe en la carpeta de otro proyecto (ORC-11).
- `_may_install(request)`: instalar un servidor MCP de terceros desde un dispositivo exige el mismo interruptor que el terminal remoto.

#### 6.1 Endpoints

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/commands` | Comandos de barra disponibles para un motor (incluye los prompts guardados). |
| POST | `/commands/cancel` | Cancela los comandos locales en marcha (mata el shell y lo que arrancó). |
| POST | `/commands/run` | Ejecuta un comando de barra local. `/tests`, `/lint` y `/run` desde un dispositivo exigen el terminal remoto (REV-045). Guarda la confianza en recetas. |
| GET | `/prompts?project=` | Lista prompts guardados de un proyecto. |
| POST | `/prompts` | Crea un prompt. |
| PUT | `/prompts/{prompt_id}` | Actualiza título, contenido y proyecto. 404 si no existe. |
| DELETE | `/prompts/{prompt_id}` | Borra un prompt. 404 si no existe. |
| GET | `/knowledge?project=` | Vista completa: memorias activas, propuestas, skills, propuestas de skill, orígenes, presupuesto. |
| GET | `/knowledge/export?project=` | Exporta memorias y skills (con secretos ocultados) como JSON `loro_knowledge: 1`. |
| POST | `/knowledge/import` | Importa memorias (se añaden) y skills (llegan como propuestas). |
| POST | `/knowledge/memories` | Crea una memoria. Sin `force`, si hay parecidas devuelve `{created: false, similar}` para que el cliente ofrezca actualizar. |
| PATCH | `/knowledge/memories/{entry_id}` | Edita texto, título, categoría, ámbito o proyecto. |
| POST | `/knowledge/memories/{entry_id}/approve` | Aprueba una propuesta. Acepta cambios y `keep_both`. Registra la métrica `memoria_aprobada`. |
| DELETE | `/knowledge/memories/{entry_id}` | Descarta. Si estaba pendiente, registra `memoria_descartada`. |
| GET | `/metrics?days=` | Recuentos de relevos, rechazos de cuota, delegaciones y propuestas (sin contenido). `days` entre 1 y 365. |
| GET | `/knowledge/discover?q=` | Busca skills de otros en las fuentes públicas. Nada se instala. |
| POST | `/knowledge/discover/detail` | Ficha de una skill: texto completo, cabecera, análisis y salud del repositorio. |
| POST | `/knowledge/discover/install` | Descarga de nuevo la skill y la deja como **propuesta** pendiente. |
| GET | `/knowledge/mcp/discover?q=` | Busca servidores MCP en el registro oficial. Solo lectura. |
| POST | `/knowledge/mcp/detail` | Ficha de un servidor MCP (lo que ejecuta, claves que pide, salud del repositorio). |
| GET | `/knowledge/mcp/installed` | Servidores de terceros instalados, con qué claves están puestas (nunca sus valores). |
| POST | `/knowledge/mcp/install` | Instala un servidor **apagado**. Exige `confirmed` y el permiso de instalación. Registra auditoría `mcp_install`. |
| POST | `/knowledge/mcp/{server_id}/enable` | Enciende o apaga un servidor para un proyecto o para todos. |
| POST | `/knowledge/mcp/{server_id}/keys` | Guarda o borra los valores de las claves. |
| DELETE | `/knowledge/mcp/{server_id}` | Desinstala un servidor y sus claves. |
| POST | `/knowledge/skill-proposals` | Propone una skill (desde una memoria o a mano). |
| POST | `/knowledge/skill-proposals/{proposal_id}/approve` | Escribe el `SKILL.md` aprobado. Registra `skill_creada`. |
| DELETE | `/knowledge/skill-proposals/{proposal_id}` | Descarta una propuesta de skill. |
| GET | `/knowledge/skills/{skill_id}?project=` | Lee una skill con su contenido. |
| PUT | `/knowledge/skills/{skill_id}` | Activa o desactiva una skill. |
| POST | `/knowledge/skill-sources` | Registra una carpeta más de skills generales (debe existir). |
| DELETE | `/knowledge/skill-sources?path=` | Quita una carpeta registrada. |

**Trampas de estas rutas**

- `/commands/run` vive en este archivo, aunque no es conocimiento: es el puente de los comandos de barra.
- `POST /knowledge/memories` puede responder **200 con `created: false`** en vez de crear. El cliente debe mirar ese campo.
- `approve` de una memoria sin `replaces_id` activo devuelve la memoria ya activa; con `replaces_id` activo, devuelve la memoria **actualizada** y la propuesta queda descartada.
- Un `PUT /knowledge/skills/{id}` solo cambia si está habilitada; no crea nada.

---

### 7. Servidor MCP propio

#### 7.1 `mcp_server.py`

**Propósito:** el servidor MCP de Loro. Un motor lo arranca **para cada turno** como proceso `stdio` con `Loro --mcp-stdio <concesión.json>` (en desarrollo, `python main.py --mcp-stdio …`; con pip, `python -m loro_api --mcp-stdio …`; ver `mcp_grants.mcp_command` y `launch.server_command`).

**Diseño:** sin dependencias, JSON-RPC 2.0 delimitado por saltos de línea por stdin/stdout. **No guarda datos ni escribe nada**: cada llamada se reenvía a `POST /mcp/call` del servidor con el token del turno. Nada debe escribir en stdout que no sea JSON-RPC.

**Constantes:** `PROTOCOL_VERSION = "2025-06-18"`. `TOOLS`: lista de 24 definiciones.

**Funciones clave**

- `load_grant(path)`: lee la concesión (URL local y token). Si falta algo, `GrantError`.
- `call_server(grant, tool, arguments)`: `POST {url}/mcp/call` con cabecera `X-Loro-Run`. Tiempo de espera: **920 s** para `loro_project_action` (las acciones tardan minutos) y **20 s** para el resto. Con HTTPS local usa un contexto sin verificar (certificado autofirmado previsto).
- `handle(message, grant)`: atiende `initialize` (devuelve `serverInfo.name = "loro"`), `ping`, `tools/list` (quita las herramientas desactivadas de la concesión e idioma) y `tools/call`. Los mensajes sin `id` son notificaciones y no tienen respuesta.
- `serve(grant_path)`: bucle de lectura de stdin. Una línea que no es JSON devuelve error `-32700`.

**Trampas**

- Un error de red devuelve texto «Loro no responde» con `isError` en vez de caerse: el agente lo ve como fallo de herramienta.
- `tools/list` depende de `grant["disabled"]`, que el servidor escribe **antes** de arrancar el motor (ver sección 9). Un cambio de rol después de arrancar no se refleja.

---

### 8. Herramientas `loro_*`: catálogo completo

Hay **24 herramientas**. Las definiciones (nombre, descripción y parámetros) están en `mcp_server.TOOLS`; su ejecución en `mcp_tools.run_tool`; su título en `mcp_config.TOOL_TITLES` (en español y en inglés en `TOOL_TITLES_EN`).

«Quién» indica quién las ve. Lo que la concesión esconde (`PRINCIPAL_ONLY_TOOLS`, `EXECUTOR_ONLY_TOOLS`, `NOT_FOR_EXECUTORS`) **no aparece** en `tools/list`, y además el servidor las rechaza si se llaman igual.

#### 8.1 Conocimiento (todos los turnos)

| Herramienta | Parámetros | Para qué sirve | Ámbito y permisos |
|---|---|---|---|
| `loro_list_knowledge` | `query` (opc.) | Busca memorias (hasta 20) y skills habilitadas del proyecto. Devuelve **ids**, no contenido. | Memorias de ese proyecto y generales. |
| `loro_read_memory` | `id` (oblig.) | Lee una memoria completa. | Solo memorias activas visibles para el proyecto. |
| `loro_read_skill` | `id` (oblig.) | Lee una skill completa (máximo 30 000 caracteres; si se corta, avisa). | Solo skills habilitadas del proyecto o generales. |
| `loro_propose_memory` | `text` (≤2000), `scope` (`project`/`general`), `category` (oblig.), `replaces_id` (opc.) | Propone una memoria. Queda **pendiente** hasta que el dueño la aprueba. Si `replaces_id` es visible, la propuesta pretende reemplazarla. | Solo propone; no modifica nada. |
| `loro_propose_skill` | `name`, `description`, `content`, `scope` (oblig.); `memory_ids` (lista), `update_existing` (bool) | Propone crear una skill. Nada se crea: el dueño revisa contenido, ámbito y ruta. `memory_ids` son memorias que se retiran si el dueño crea la skill; `update_existing` permite sobrescribir una del mismo nombre (con copia de seguridad). | Solo propone. |
| `loro_propose_orchestrator_profile` | `name` (oblig.), `summary`, `profile` (objeto) | Propone un perfil de orquestador (principal, equipo, modo de decisión, reservas). Nunca sobrescribe el perfil activo ni confirma capacidades. Genera un aviso al dueño. | **No la ven los ejecutores.** |

#### 8.2 Orquestación: solo el principal

| Herramienta | Parámetros | Para qué sirve |
|---|---|---|
| `loro_delegate` | `instruction` (oblig., ≤8000), `title` (≤80), `executor`, `reason` (≤300), `area` (enum: interfaz, codigo-complejo, codigo-sencillo, comandos, revision, pruebas, documentacion, investigacion, refactor), `difficulty` (baja/media/alta), `writes` (bool), `required_capabilities`, `scope` (lista de rutas), `continues`, `verification` (≤600), `constraints` (≤600), `id` (≤32), `after` (ids, ≤10) | Encarga trabajo a un ejecutor. Loro lo lanza al terminar la respuesta del principal. `after` hace esperar la tarea a otras del mismo turno (sin ciclos: solo se admiten ids de tareas anteriores). En modo plan se añade al plan sin ejecutar. Avisa si el `scope` abarca carpetas enteras. |
| `loro_read_report` | `delegation_id` (oblig.), `from` (entero ≥0) | Lee el informe completo de un ejecutor, en trozos de 8000 caracteres. |
| `loro_team_status` | — | Estado de cada ejecutor en segundo plano, preguntas abiertas, notas y decisiones pendientes de revisar (lectura). |
| `loro_team_message` | `delegation_id`, `text` (≤300) | Escribe a un ejecutor en marcha. El principal dispone de 5 envíos por encargo, contando tanto los mensajes como las respuestas a preguntas del ejecutor. |
| `loro_close_decision` | `decision_id` (oblig.), `note` (≤300) | Cierra una decisión tomada por un ejecutor sin respuesta. |
| `loro_rate_delegation` | `delegation_id`, `rating` (`bien`, `regular`, `mal`) (oblig.), `reason` (≤200) | Valora una tarea revisada. El dueño no lo ve. |
| `loro_ask_user` | `question` (oblig., ≤300), `options` (≤8, ≤120 c. cada una), `multi_select`, `recommended` (debe coincidir exacto con una opción), `allow_free_text` | Pregunta al dueño con una tarjeta (web, teléfono y modo en directo). Máximo **4 preguntas por turno**. El turno debe terminar después. |

#### 8.3 Orquestación: solo los ejecutores

| Herramienta | Parámetros | Para qué sirve |
|---|---|---|
| `loro_ask_principal` | `question` (oblig., ≤500), `options` (≤4, ≤120 c.), `why` (oblig.: `scope`, `design`, `destructive`, `ambiguous`) | Pregunta al principal solo ante una decisión bloqueante. No espera: el ejecutor sigue y lee la respuesta con `loro_team_inbox`. Máximo 5 por tarea (según la descripción). |
| `loro_team_note` | `text` (oblig., ≤300) | Deja una nota en el tablón del equipo (firma cambiada, archivo que no tocar). Máximo 5 por tarea. |
| `loro_team_inbox` | — | Lo que llegó desde la última lectura: respuestas, mensajes del principal, notas de otros. No espera. |
| `loro_team_decision` | `question_id`, `chosen` (oblig., ≤300), `files` (≤10) | Registra la opción elegida ante una pregunta sin respuesta, con los archivos tocados. |

Las herramientas de equipo pasan por `_team_tool`, que toma **quién habla y para qué tarea de la concesión**, nunca de los argumentos. Un ejecutor no puede escribir en otra orquestación ni como otra tarea.

#### 8.4 Git, proyecto, relevo y utilidades

| Herramienta | Parámetros | Para qué sirve | Permisos |
|---|---|---|---|
| `loro_git` | `action` (oblig.: `status`, `diff`, `commit`, `branch`, `merge`, `push`), `message` (commit, ≤500), `files` (rutas relativas), `branch`, `confirm_risky` | Git seguro en el repositorio del turno. Bloquea secretos y temporales (`.env`, claves, `__pycache__`…). `merge` y `push` exigen `confirm_risky=true`. | Escrituras no permitidas en turnos de solo lectura. `push` solo si el modo permite publicar. Con «pregunta primero», pide tarjeta al dueño. |
| `loro_project_action` | `action` (oblig.: `lint`, `test`, `build`, `deploy`), `confirm_risky` | Ejecuta la acción oficial del proyecto (receta de `.loro.json` o autodetección). Devuelve las últimas 35 líneas. | Bloqueada en solo lectura. `deploy` exige publicar y `confirm_risky`. Con «pregunta primero», pide tarjeta. |
| `loro_previous_conversation` | `cursor` (entero ≥0) | En un relevo, lee la conversación anterior en páginas de 6 mensajes, con secretos ocultados. | Solo si el turno continúa una conversación anterior. |
| `loro_send_file` | `path` (oblig.) | Adjunta un archivo del servidor al resultado del turno (teléfono o web). La ruta relativa se resuelve desde la carpeta del turno. | Pasa por las reglas de descarga (`extract_send_files`). |
| `loro_search_conversations` | `query` (oblig.), `limit` (1–10) | Busca conversaciones **del mismo proyecto** por palabra clave. | Nunca de otro proyecto. |
| `loro_server_status` | — | Motores disponibles y cuota restante de los que tienen cuota. | Lectura. |
| `loro_report_progress` | `message` (oblig., ≤180), `level` (`milestone` o `warning`) | Envía un hito en lenguaje llano para leerlo en voz alta en modo en directo. Los hitos tienen un límite de **uno cada 10 s**; los avisos no. | Solo se ve en directo; sin ruta ni código. |

#### 8.5 Notas sobre el catálogo

- Las 24 herramientas coinciden en `mcp_server.TOOLS`, `mcp_config.TOOL_TITLES` y `mcp_config.TOOL_TITLES_EN`. Si se añade una, hay que tocar las tres (los títulos son los que muestra la pantalla de herramientas).
- Las herramientas de equipo y las de orquestación cumplen su límite con textos de descripción; los límites numéricos exactos se aplican en `team_talk.py` y `orchestrator/`, que no se han leído en este capítulo.
- `loro_propose_skill` usa los nombres `memory_ids` y `update_existing` hacia el cliente; por dentro se traducen a `source_memory_ids` y `overwrite`.

---

### 9. Concesiones por turno, ámbitos y permisos

#### 9.1 `mcp_grants.py`

**Propósito:** cada turno de un motor recibe una **concesión** que liga cada llamada MCP a su motor, conversación, proyecto, tarea y rol. El token es aleatorio y vive en un archivo 0600, nunca en la línea de comandos.

**Constantes clave**

| Constante | Valor | Significado |
|---|---|---|
| `GRANT_TTL_SECONDS` | 6 h | red de seguridad si un turno nunca avisa de su fin |
| `ENGINE_TOOL_WAIT_SECONDS` | 930 s | cuánto espera el motor a una herramienta (más que la acción más larga, 900 s) |
| `TURN_MARGIN_SECONDS` | 60 s | margen para que una herramienta termine antes de cortar el turno |
| `PRINCIPAL_ONLY_TOOLS` | 7 herramientas | `loro_ask_user`, `loro_team_message`, `loro_close_decision`, `loro_delegate`, `loro_rate_delegation`, `loro_read_report`, `loro_team_status` |
| `EXECUTOR_ONLY_TOOLS` | 4 herramientas | `loro_ask_principal`, `loro_team_note`, `loro_team_inbox`, `loro_team_decision` |
| `NOT_FOR_EXECUTORS` | 1 herramienta | `loro_propose_orchestrator_profile` |

**Modos de permiso** (`mode_permissions`, `asks_first`)

- `mode == "plan"`: **solo lectura** (`read_only=True`); no publica.
- `mode == "auto"` y no modo seguro: puede **publicar** (`allow_publish=True`): `push` y `deploy`.
- `asks_first`: modo `accept-edits` o modo seguro (y no plan). Las herramientas que escriben o ejecutan piden tarjeta al dueño antes (`owner_permission`).

**Clase `McpGrant`** (dataclass): token, motor, `workdir`, `turn_id`, rutas de archivo, `task_id`, `previous` (relevo), `conversation_id`, propuestas, notas, `role` (`principal` | `executor`), `delegations`, `ratings`, `questions`, `executor_ids`, `orchestration_id`, `delegation_id`, `plan_only`, `attachments`, `read_only`, `allow_publish`, `ask_first`, `deadline`, `disabled_tools`, `api_url`, `external` (servidores de terceros encendidos para este proyecto). Propiedad `command`.

**Clase `McpGrants(directory, external)`**

- `open(...)`: crea la concesión y escribe **tres archivos 0600** en `data_dir/mcp/`: `run-<turno12>.json` (concesión), `run-<turno12>-claude.json` (configuración para Claude Code) y `run-<turno12>-opencode.json` (configuración para OpenCode). La carpeta queda en 0700. Antes expira las concesiones de más de 6 h.
  - Los servidores de terceros se añaden **solo si el turno no es de solo lectura** (`external`).
  - `deadline` = ahora + `turn_seconds` − 60 s.
- `_write_grant(grant)`: escribe la lista `disabled` = desactivadas en la configuración + las ocultas por rol + el idioma.
- `make_principal(grant)` y `make_executor(grant, orchestration_id, delegation_id)`: cambian el rol **y reescriben** la concesión. Deben llamarse **antes de arrancar el motor**, porque el proceso MCP lee el archivo al arrancar.
- `get(token)`: busca la concesión por token con comparación en tiempo constante (`secret_compare.same_secret`).
- `close(grant)`: quita la concesión de memoria y borra sus tres archivos.
- `clean_stale_files()`: borra los `run-*.json` que dejó un proceso anterior.
- `codex_arguments(grant)`: opciones `-c` para registrar los servidores de terceros en Codex. **Los valores de las claves no van aquí**: solo sus nombres (`env_vars`).
- `external_environment(grant)`: las claves de los servidores `stdio` como entorno del proceso de Codex.

**Trampas**

- Ocultar herramientas es solo una capa: `routes/tools.py` también rechaza las desactivadas al llamarlas (`/mcp/call`).
- Un turno de solo lectura **no recibe** servidores de terceros: Loro no puede saber qué herramientas escriben.
- Antigravity (`agy`) no tiene MCP en el modo que usa Loro; tampoco recibe servidores de terceros.
- Los archivos de concesión contienen un token válido durante el turno. Si el proceso muere sin llamar a `close`, quedan hasta el siguiente arranque (`clean_stale_files`) o las 6 h de expiración.
- `clean_stale_files()` se llama al arrancar el servidor (`server.py:224`).

---

### 10. Configuración de herramientas y acciones de proyecto

#### 10.1 `mcp_config.py`

**Propósito:** qué herramientas se ofrecen, el tiempo máximo de las acciones y qué comandos ejecutan `lint`, `test`, `build` y `deploy` en cada proyecto.

**Constantes:** `ACTIONS = (lint, test, build, deploy)`; `RECIPE_FILE = ".loro.json"`; `LEGACY_RECIPE_FILE = ".voxnode.json"` (se lee si no hay `.loro.json`). Tiempos: mínimo 30 s, máximo 900 s, por defecto 240 s.

**Recetas** (`.loro.json` en la raíz del repositorio)

- Formato: `{"actions": {"test": "comando"}}` o `{"actions": {"deploy": {"command": "…", "confirm": true}}}`, o una lista de objetos con `name`.
- Los nombres de acción admiten alias: `tests` → `test`, `compilar` → `build`, `desplegar` → `deploy`.
- `write_recipes(folder, changes)`: actualiza solo las acciones indicadas; un comando vacío borra la acción. Siempre escribe `.loro.json`; si solo existía el antiguo, copia su contenido y lo deja.

**Autodetección** (`autodetect`): sin receta, según los archivos presentes.

| Archivo | lint | test | build |
|---|---|---|---|
| `gradlew` | — | `./gradlew --console=plain -q testPlayDebugUnitTest` | `./gradlew --console=plain -q assemblePlayDebug` |
| `pyproject.toml` o `tests/` | `ruff check .` | `python3 -m unittest discover -s tests` | — |
| `package.json` | `npm run lint` | `npm test` | `npm run build` |
| `Makefile` | `make lint` | `make test` | `make build` |

`deploy` nunca se autodetecta.

**Suites (C-103)**: `suite_names(text)` convierte «servidor y android» en `["server", "android"]` (nombres `android`, `servidor`/`server`/`backend`, `web`/`frontend`). Si una palabra no es suite, devuelve `None` y Loro no ejecuta nada. `autodetect_suite` busca cada suite en sus carpetas (`server/`, `backend/` o la raíz; `web/`, `frontend/` o la raíz) y lanza el comando con `cd` a la carpeta.

**Resolución** (`resolve_action(workdir, action)`): primero la **receta** de la carpeta activa, luego la de la raíz del repositorio; después la **autodetección** en el mismo orden. Devuelve `(comando, carpeta, "receta" | "autodetectado")`.

**Función `project_root(workdir)`**: la raíz del repositorio que contiene la carpeta, sin subir nunca hasta la carpeta personal ni a `/`.

**`describe_project(workdir)`**: vista para la pantalla de herramientas: por acción, el comando guardado, el efectivo y su origen.

**Trampas**

- Con una receta que deja de existir, la acción pasa a la autodetección sin aviso.
- `deploy` solo corre con una receta explícita, y con `confirm_risky` y permiso de publicar (ver `mcp_tools.py`).
- Una receta en `.loro.json` es un comando de shell. Por eso solo se escribe desde el propio ordenador (REV-058).

---

### 11. Rutas de herramientas y de actualizaciones

Fichero: `routes/tools.py` (288 líneas). Registrado con `register(app, ctx)`. Reúne las preferencias de contexto por turno, la configuración de herramientas MCP, la comprobación de versiones de los motores y el endpoint **interno** que llama el proceso MCP.

#### 11.1 Endpoints

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/context-options?conversation_id=` | Opciones de contexto: valores generales, los de la conversación y los que se aplican. |
| PUT | `/context-options` | `scope` = `general` (defaults), `conversation` (exige `conversation_id` válido) o `new` (próxima conversación nueva). `options` vacío borra la elección. |
| GET | `/mcp/config` | Herramientas (con título, descripción, activada), tiempo de acciones y la vista de recetas del proyecto abierto. |
| PUT | `/mcp/config` | Activa o desactiva herramientas (`disabled_tools`), cambia el tiempo (`action_timeout`) y escribe recetas (`actions`). Las recetas solo desde el propio ordenador (403) y exigen que la raíz no haya cambiado (409). |
| GET | `/updates` | Versiones del servidor, de la app, de los motores; repositorio de actualizaciones; voz local. |
| PUT | `/updates` | Cambia el repositorio de actualizaciones (debe ser `https://` o `git@servidor:ruta`). |
| POST | `/updates/engines/{engine_id}` | Actualiza un motor. Rechaza con 409 si hay un turno en marcha, si no se puede comprobar la versión o si la versión mayor no está probada. |
| POST | `/mcp/call` | **Interno**: lo llama solo el proceso MCP de Loro. Autenticado por la cabecera `X-Loro-Run` (token de la concesión). |

#### 11.2 Flujo de `POST /mcp/call`

1. Busca la concesión por token. Si no existe o caducó: 403.
2. Si la herramienta está desactivada en la configuración o en la concesión: responde «Esta herramienta está desactivada» con `is_error`.
3. Ejecuta `mcp_tools.run_tool(...)` con servicios inyectados: búsqueda de conversaciones (solo del proyecto), estado de los motores con cuotas, avisos de progreso (a la ejecución en directo o al tablón del equipo), tiempo de acciones y el tablón.
4. Errores de `ToolError` se devuelven como texto con `is_error`. Errores de `RuntimeError`, `ValueError` u `OSError` se registran y devuelven «Loro no pudo completar la herramienta» (sin detalle al agente).
5. Si el turno pertenece a una tarea (`task_id`), registra el evento `mcp_call` con el nombre de la herramienta, el motor y si fue correcta. Se conservan los últimos 300 por tarea.

**Trampas**

- «Oculta» no es «prohibida»: la comprobación de desactivadas se repite en `/mcp/call`.
- Un error de programación dentro de una herramienta que no sea de esos tres tipos se propaga como fallo del servidor (no como texto al agente).
- `PUT /mcp/config` con `actions` vacío no hace nada: para borrar una receta hay que enviar el comando vacío dentro de un diccionario no vacío.

---

### 12. Servidores MCP de terceros

Loro puede instalar servidores MCP que no son suyos (registro oficial de MCP), **apagados por defecto**. Se ejecutan como procesos del ordenador, por eso instalar exige confirmación y el mismo permiso que el terminal remoto.

#### 12.1 `mcp_discovery.py`

**Propósito (C-100):** buscar en el registro oficial (`registry.modelcontextprotocol.io/v0/servers`) y mostrar una ficha con lo que el servidor haría en el ordenador. **No instala ni ejecuta nada.**

**Funciones clave**

- `search(query, fetch)`: pide hasta 60 resultados con `version=latest`, descarta los no activos y los repetidos, y ordena (`_rank`): primero coincidencia exacta del nombre corto, luego contiene, luego tiene un paquete ejecutable, luego tiene repositorio. Devuelve 30.
- `_item(entry)`: nombre, título, descripción, versión, web, repositorio `owner/repo`, tipos (`npm`, `pypi`, `oci`, `remote`…).
- `analyze(server)`: para cada paquete, comando que se mostraría (`npx -y …`, `uvx …`, `docker run -i --rm …`), transporte y variables de entorno (marcando como secreto las que llevan KEY, TOKEN, SECRET, PASSWORD…). Indica si ejecuta código, si es remoto y si pide secretos.
- `fetch_server(name, fetch)`: lee la entrada **por nombre** del registro (nunca confía en lo que envía el cliente) y comprueba que el nombre coincide.
- `detail(candidate, fetch)`: ficha completa con análisis y salud del repositorio (usa `skill_discovery.repo_facts`).
- `REGISTRY`, `RUNNERS`: `npm`→`npx`, `pypi`→`uvx`, `nuget`→`dnx`, `oci`→`docker`, `mcpb`→sin ejecutor.

#### 12.2 `external_mcp.py`

**Propósito (C-100):** guarda los servidores instalados. El ficho de **tarjetas** (`data_dir/external_mcp.json`) tiene el comando, los argumentos y **los nombres** de las variables. Los **valores** de las claves van a `data_dir/external_mcp_secrets.json` (0600). Ninguno de los dos archivos se muestra completo a un cliente.

**Clases y funciones**

- `ExternalMcpError(ValueError)`: mensaje para el dueño.
- `Resolved` (dataclass): servidor listo para un motor (`stdio` con comando, argumentos y entorno; o `remote` con URL y cabeceras).
- `server_id(name)`: `io.github.acme/weather-mcp` → `ext_weather_mcp`. El prefijo `ext_` evita colisiones con las herramientas de Loro.
- `plan(server, package_index, remote_index)`: lo que significaría ejecutar el servidor (comando, argumentos, nombres de variables y cabeceras, cuáles son obligatorias). Solo acepta transporte `stdio` (paquetes) o URL `https://` fija (remotos). Rechaza `mcpb`, nombres de variable raros y argumentos obligatorios sin valor.
- `ExternalMcpStore(directory)`: almacén con un cerrojo (`threading.Lock`).
  - `listing()`: servidores con qué claves están puestas (`set: true/false`), nunca sus valores.
  - `install(server, values, package_index, remote_index, confirmed)`: exige `confirmed=True`. Guarda la tarjeta **apagada** (`all: false`, sin proyectos). Si la clave ya existe con otro nombre, añade un sufijo numérico. Una reinstalación conserva dónde estaba encendido.
  - `set_keys(key, values)`: solo acepta nombres que la tarjeta declara; un valor vacío borra la clave.
  - `set_enabled(key, on, folder, everywhere)`: enciende o apaga para un proyecto (lista `projects`) o para todos (`all`).
  - `remove(key)`: borra tarjeta y claves.
  - `for_workdir(workdir)`: servidores encendidos para esa carpeta. **Un servidor al que le falta una clave obligatoria se omite** en vez de arrancar a medias.

**Trampas**

- Un servidor sin clave obligatoria no se ofrece a ningún turno, y no hay ningún aviso en la respuesta del turno.
- Un servidor `remote` con cabeceras no se puede pasar a Codex por la línea de comandos (`codex_arguments` lo omite).
- Un turno de solo lectura no recibe ninguno (ver sección 9).

---

### 13. Proyectos y espacio de trabajo

Un **proyecto** es una carpeta que el dueño ha abierto en Loro (normalmente un repositorio Git). El espacio de trabajo es el conjunto de operaciones sobre sus archivos que usan a la vez la web y Android: explorar, leer, editar, subir, descargar, buscar, mover y borrar. Los módulos de Git tienen su propia sección (14).

```mermaid
flowchart TD
    C[Cliente web / Android] --> RP[routes/projects.py]
    RP -->|workspace_call| WS[workspace.py]
    WS --> PP[protected_paths.is_protected]
    RP --> PA[project_actions.py]
    RP --> PC[project_changes.py]
    RP --> AG[artifact_gallery.py]
    WS --> GIT[(git -C carpeta)]
    PA --> MC[mcp_config.py<br/>.loro.json]
```

#### 13.1 `workspace.py`

**Propósito:** operaciones de archivos compartidas por el espacio de trabajo de Android y de la web. Son funciones síncronas; las rutas las ejecutan en un hilo con `project_access.workspace_call`, que además traduce las excepciones a HTTP (ver abajo).

**Límites**

| Constante | Valor | Uso |
|---|---|---|
| `MAX_TEXT_BYTES` | 2 MB | lectura y guardado en el editor |
| `MAX_UPLOAD_BYTES` | 100 MB | un archivo subido (la ruta puede usar `max_upload_bytes_for`) |
| `MAX_ARCHIVE_BYTES` | 1 GB | total de una descarga en zip |
| `MAX_ARCHIVE_ENTRIES` | 20 000 | entradas de una descarga en zip |
| `SEARCH_LIMIT` | 100 | resultados de búsqueda |
| `SEARCH_MAX_FILES` | 20 000 | archivos que mira la búsqueda |
| `SEARCH_MAX_FILE_BYTES` | 1 MB | tamaño máximo para buscar dentro de un archivo (solo en la búsqueda sin Git) |
| `SEARCH_SECONDS` | 15 | tiempo máximo de cada comando Git de búsqueda |

**Excepciones propias:** `WorkspaceConflict` (409: el archivo cambió en disco), `WorkspaceTooLarge` (413), `WorkspaceForbidden` (403: credenciales o datos internos de Loro).

**Funciones clave**

- `workspace_path(root, relative, write)`: resuelve una ruta relativa dentro del proyecto. Rechaza rutas absolutas, `..`, rutas que salen de la raíz (incluidos enlaces), rutas protegidas (`is_protected`) y ficheros de secretos de Git (`.git/config`, `.git/credentials`, `.git/hooks`). Con `write=True` rechaza además enlaces, cualquier cosa dentro de una carpeta `.git` y la raíz misma.
- `list_entries(root, relative, query, show_hidden, offset, limit, sort)`: lista una carpeta. Oculta enlaces, protegidos y ocultos (salvo que se pidan). Carpetas primero; orden por nombre, fecha o tamaño; paginada (`next_offset`).
- `revision_of(path)` y `save_text(path, content, revision)`: control de concurrencia optimista con SHA-256. Al guardar, el servidor compara la revisión **dos veces** (antes y justo antes de sustituir el archivo) y escribe a un temporal que luego sustituye al original con `os.replace`. Si no coincide, `WorkspaceConflict`: «El archivo cambió en el servidor. Copia tu borrador antes de recargar».
- `read_text(path)`: solo UTF-8. Un binario o más de 2 MB se rechaza; otra codificación se rechaza con un mensaje que ofrece descargarlo.
- `git_marks(root)`: marca cada archivo cambiado como `new` (sin seguimiento o añadido) o `modified`, y también las carpetas que contienen cambios. Usa `git status --porcelain -z`.
- `open_on_computer(path, how)`: muestra el archivo en el Finder o el Explorador (`reveal`), o lo abre como texto (`text`: `open -t` en macOS, `notepad` en Windows). **Nunca lo ejecuta**: abrir un script de la forma normal dejaría ejecutar código a un cliente remoto.
- `search(root, query, in_text)`: busca por nombre (lista de `git ls-files`) o por contenido (`git grep --fixed-strings --ignore-case --untracked`). Si Git no está, cae a un recorrido en Python que salta binarios y archivos de más de 1 MB.
- `create_folder(parent, name, git_init)`: crea una carpeta; con `git_init` ejecuta `git init` con los hooks desactivados (`core.hooksPath` apuntando a `/dev/null`). El nombre no puede empezar por punto ni contener barras.
- `make_archive(root, paths, output)`: zip con límites de tamaño y de entradas. Salta enlaces, `.git` y protegidos.
- `free_name(path, label)`: el primer nombre libre: «a (2).txt», o «a copia.txt», «a copia 2.txt» en la copia.
- `duplicate(path)`: copia junto al original. Los enlaces se copian como enlaces, nunca lo que apuntan.
- `delete(path)`: **a la papelera de macOS** (vía `Foundation`, `trashItemAtURL`), desde donde se puede recuperar. Si no hay papelera (otro sistema o fallo de importación), solo borra archivos y carpetas **vacías**, para siempre. Devuelve `True` si fue a la papelera; el cliente lo muestra (FSG-19).
- `upload_file(path, source, replace)`: escribe por trozos de 1 MB a un temporal. Sin `replace`, `publish_new_file` crea el destino con un enlace duro (`os.link`), que **nunca sobrescribe**; si el volumen no admite enlaces (exFAT, FAT, algunos recursos de red), copia con modo `xb`.
- `publish_new_file(temporary, path)`: el mismo principio sin sobrescribir.

**Trampas**

- Los límites de tamaño de subida dependen del tipo de archivo (`max_upload_bytes_for` en `server_shared.py`, no leído en este capítulo).
- `workspace_path` resuelve siempre la ruta (`resolve()`) y comprueba que quede dentro de la raíz, con o sin `write`. Un enlace que apunta fuera se rechaza; `list_entries` además no lo muestra.
- Borrar en sistemas sin papelera **es definitivo**, y solo para archivos o carpetas vacías. Quien llama debe leer el campo `trashed`.

#### 13.2 `project_actions.py`

**Propósito:** las acciones rápidas de un proyecto (`lint`, `test`, `build`, `deploy`, `run`) para el botón de acciones y para los comandos `/tests` y `/lint`. Combina tres fuentes: comandos guardados desde la app, la receta `.loro.json` (la misma que edita «Herramientas MCP», ver sección 10) y **sugerencias detectadas** de los archivos del repositorio.

**Confirmación:** una acción se marca `confirm` si su nombre o comando contiene `deploy`, `desplegar`, `publish`, `publicar`, `release`, `push`, `swap` o `prod`, o siempre si es `deploy` de la receta. Así la app pide confirmación antes de ejecutar algo que publica.

**Detección** (`detect_project_actions`), por archivos presentes:

| Señal | Sugerencias |
|---|---|
| `gradlew` y `app/build.gradle.kts` con `create("play")` | `Tests Android` (`testPlayDebugUnitTest`), `APK Play` (`assemblePlayDebug`) |
| `gradlew` sin flavor `play` | `Tests Gradle`, `Compilar` (`assembleDebug`) |
| `detekt.yml` | `Detekt` |
| `pyproject.toml` / `requirements.txt` (en la raíz o en `server/`) | `Tests Python` (con `.venv` si existe), `Lint` (`ruff check .`) |
| `server/scripts/build_macos.sh` | `Build Mac` (siempre con confirmación) |
| `package.json` con `scripts` | `lint`, `test`, `build`, `deploy` (con confirmación) y `run` (`dev` o `start`) |

**Fusión** (`merged_project_actions`): primero los guardados, luego la receta, luego lo detectado que no cubran los anteriores. Se descartan duplicados por nombre (sin distinguir mayúsculas) o por comando. Si la carpeta activa no tiene `.loro.json`, usa el de la raíz del repositorio.

**`actions_of_kind(root, saved, kind)`**: lo que ejecutan `/tests` y `/lint`: el comando guardado, o la receta, o todo lo detectado de esa clase.

**Trampas**

- Una sugerencia de `package.json` se ejecuta como `npm run <acción>`; el campo `body` muestra el script real.
- Los nombres de acción con alias (`tests` → `test`) solo se reconocen en la receta y en `/tests`.

#### 13.3 `project_changes.py`

**Propósito (CAP-3/CAP-4):** resumen de lo que ha cambiado un proyecto: rama, archivos, líneas añadidas y quitadas. Es barato y **se cachea 20 segundos**, porque la lista de conversaciones pide el resumen de cada proyecto en cada refresco.

**Funciones**

- `compute(workdir)`: rama (`rev-parse --abbrev-ref HEAD`), `diff HEAD --numstat` (o `diff --numstat` sin `HEAD`), archivos sin seguimiento (contados con `diffstat.count_untracked`). Devuelve `None` si no es un repositorio.
- `parse_numstat(text)`: cuenta archivos y líneas; un binario («-») cuenta como archivo sin líneas.
- `of(workdir)`: la versión cacheada.

**Trampa:** `compute` usa `-c core.fsmonitor=false` en los comandos de `git`: el monitor de archivos del repositorio podría ejecutar un comando que eligiera el repositorio (ver `git_safe.py`, sección 14).

#### 13.4 `project_secrets.py`

**Propósito:** secretos por proyecto (claves de API, contraseñas de servicio) que **no pasan por el chat**. El agente los recibe como **variables de entorno** del proceso; los clientes nunca los reciben de vuelta.

**Almacén:** `data_dir/project_secrets.json` (modo 0600; `configure` lo registra con `protect()`, así el explorador de archivos no lo muestra ni lo sirve). Forma: `{raíz_del_proyecto: {NOMBRE: valor}}`.

**Reglas**

- Nombre: mayúsculas, dígitos y guion bajo, de 2 a 64 caracteres (`^[A-Z][A-Z0-9_]{1,63}$`).
- Prefijos reservados que no se aceptan: `DYLD_`, `LD_`, `PYTHON`, `NODE_OPTIONS`, `PATH`, `HOME`, `SHELL`, `LORO_`, `VOXNODE_`. Son variables que cambian cómo se cargan programas.
- Valor de al menos **6 caracteres**: uno más corto no podría ocultarse si el agente lo imprime. Un valor vacío borra.
- Clave del proyecto: `_key(project)` normaliza la ruta. Un **worktree temporal** usa los secretos de su repositorio de origen, pero solo si el enlace de vuelta (`gitdir`) confirma que el worktree pertenece a ese repositorio (ORC-16). Así un repositorio hostil no puede reclamar los secretos de otro.
- `alias(copy_root, project_root)`: una copia de trabajo de una conversación hereda los secretos de su proyecto.
- `values_for(project)`: junta los de las carpetas que contienen la ruta, de la más externa a la más cercana (gana la más cercana).
- `environment(project, base)`: el entorno del proceso con esos valores encima.
- `hide(value, secrets)` y `SplitSecretGuard`: sustituyen cada valor por `«NOMBRE»` en cualquier texto o evento que llegue a la pantalla o a la voz. El guardián además retiene el final de un flujo que **podría** ser el comienzo de un secreto (un fragmento que se parte entre dos trozos de texto) y lo libera cuando ya no lo es.
- `names()`: solo nombres por proyecto. `every_value()` y `known_with(token)`: lo que una exportación o un relevo nunca debe llevar en claro.

**Trampas**

- Si el archivo está roto, la lectura devuelve vacío, pero `set_secret` **no escribe encima**: lanza error y pide revisar el archivo. Así un fallo de lectura no borra los secretos guardados.
- Ocultar funciona por coincidencia exacta de texto. Un secreto transformado (codificado en base64 o partido por un salto de línea) no se oculta.

#### 13.5 `artifact_gallery.py`

**Propósito (CAP-23):** galería de **artefactos**: los archivos que un agente nombró con un evento `artifact`. Solo se guarda la **referencia** (ruta, nombre, proyecto, conversación, motor, fecha), nunca el contenido; el contenido se lee por `/fs/artifact` (ver 13.7).

**Almacén:** `data_dir/artifact_gallery.json` (0600, máximo 200 por proyecto; se quedan los más recientes). Identificador: SHA-256 de proyecto y ruta, 16 caracteres.

**Métodos:** `record(project, path, name, conversation_id, engine, at)` (si la misma ruta ya existe, sube al principio con la nueva fecha), `get`, `listing(project)` (con `exists` y `size` leídos del disco en ese momento), `remove(id)` (quita de la lista; **el archivo se queda**).

#### 13.6 `legacy_imports.py` y `legacy_markers.py`

**Compatibilidad con el nombre antiguo (VoxNode → Loro, C-72).**

- `legacy_imports.py`: instala un buscador de módulos que hace que `voxnode_api.*` sea un **alias** de `loro_api.*` (el mismo módulo, no una copia). Así un conector escrito antes del cambio de nombre recibe las mismas clases que el servidor. Se instala solo cuando se cargan los conectores (`install()`).
- `legacy_markers.py`: convierte las marcas antiguas `[[VOXNODE:` y `[[/VOXNODE` en `[[LORO:` y `[[/LORO`. Los lectores las normalizan antes de buscar marcas; Loro solo escribe las nuevas.

#### 13.7 `preview.py`: vista previa de puertos locales

**Propósito:** mostrar en la web o en Android un servicio de desarrollo que escucha en `127.0.0.1` (por ejemplo, un servidor de Vite). Es de **solo lectura** y **limitada a un puerto elegido**.

**Piezas**

- `PreviewStore`: «billetes» (tickets) de 30 minutos, cada uno ligado a un puerto. `DENIED_PORTS` impide abrir puertos sensibles: depuración del navegador (9222, 9229), el servidor de los motores (4096), y bases de datos comunes (MySQL 3306, PostgreSQL 5432, Redis 6379, memcached 11211, Ollama 11434, MongoDB 27017).
- `PortHistory`: los últimos 8 puertos vistos por proyecto, en `data_dir/preview_ports.json`.
- `fetch(port, ticket, path, query)`: hace la petición a `127.0.0.1:<puerto>` con tiempo de espera de 8 s y límite de 16 MB. Reescribe las rutas absolutas de HTML, CSS y JavaScript para que pasen por `/preview/<ticket>/…`. Añade cabeceras de seguridad: `Content-Security-Policy: sandbox allow-scripts`, `X-Frame-Options: SAMEORIGIN`, `Cache-Control: no-store`. Las redirecciones solo se aceptan hacia el mismo puerto.

**Endpoints:** los sirve `routes/terminal.py` (el llamador de `preview.fetch` está en ese archivo, línea 68). Ver sección 20.

**Trampas**

- Una aplicación que redirige a otro puerto o a otro servidor se corta: si el destino es otro puerto, la vista previa responde con el error «La vista previa recibió una redirección fuera del puerto permitido»; si el esquema no es `http`, con «La redirección no pertenece a la vista previa».
- Las rutas absolutas se reescriben con una expresión regular sobre HTML, CSS y JavaScript; un script que construya la ruta a partir de texto no se reescribe.

#### 13.8 `terminal_workspace.py`: consolas

**Propósito:** consolas interactivas (una shell real en un pseudo-terminal) que sobreviven a la desconexión del cliente. Solo funcionan en sistemas POSIX.

**Límites:** 8 consolas por proyecto, 24 en total. El búfer de salida (`scrollback`) guarda 300 000 caracteres por consola. Una consola cuya shell terminó se conserva 600 s para poder leer su última salida.

**Clases**

- `TerminalSession`: abre el pseudo-terminal con `pty.openpty()` y arranca `/bin/sh -c 'cd -- "$1" && exec "$2" -i'` con `posix_spawn` y `setsid`. Un hilo lee la salida y la guarda en un búfer con cursor. Métodos: `read(cursor)` (texto desde el cursor, con `reset` si el cursor es anterior al búfer), `write(text)` (devuelve si iba al *prompt*, es decir, si era un comando), `resize`, `busy()` (si hay un comando en primer plano: compara el grupo del terminal con el de la shell), `tick(now)` (avisa una sola vez cuando un comando de **10 s o más** termina), `stop()`.
- `stop()`: envía SIGHUP al grupo; tres segundos después, SIGKILL si la shell lo ignora.
- `TerminalWorkspace`: registro de consolas con cerrojo. `start`, `list`, `get` (solo de su proyecto), `tick`, `close`, `shutdown`.

**Trampas**

- `write` lanza `ValueError` si la consola ya terminó.
- `busy()` se basa en `tcgetpgrp`; si esa llamada falla, responde «no ocupada», y entonces el aviso de fin de comando largo no sale.

#### 13.9 `routes/projects.py`: endpoints

Fichero de 411 líneas. La tabla recoge las rutas de este archivo. Entre los cinco archivos de rutas de este grupo (`projects`, `artifacts`, `terminal`, `sandbox`, `maintenance`) hay 42 decoradores `@app.*` en total; el resto de los archivos se describe en la sección 20.

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/projects` | Proyectos descubiertos (4 s de tiempo máximo) con el proyecto activo y la fecha de último uso. |
| POST | `/projects/add` | Abre un proyecto (`path`). Rechaza la raíz del disco, la carpeta personal y carpetas protegidas (403). Lo registra como reciente. |
| GET | `/workspace/files` | Lista una carpeta del proyecto (`path`, `q`, `hidden`, `offset`, `limit` 1–200, `sort` name/date/size) con la marca de Git de cada entrada. |
| GET | `/workspace/revision` | Revisión (SHA-256) de un archivo, para detectar cambios en disco. |
| POST | `/workspace/open` | Muestra o abre un archivo en el ordenador (`how`: `reveal` o `text`). Nunca lo ejecuta. |
| GET | `/workspace/search` | Busca por nombre o, con `text=true`, dentro del contenido. Mínimo 2 caracteres. |
| GET | `/workspace/text` | Lee un archivo de texto con su revisión. |
| PUT | `/workspace/text` | Guarda un archivo (`content`, `revision`). Con conflicto, 409. Bajo el cerrojo de escritura. |
| GET | `/workspace/download` | Descarga un archivo tal cual. |
| POST | `/workspace/archive` | Descarga varias rutas en un zip temporal que se borra al terminar. |
| POST | `/workspace/attach` | Copia un archivo del proyecto al almacén de subidas para adjuntarlo a un mensaje. Solo extensiones aceptadas en el chat (imágenes, PDF, texto y código). Devuelve `url` `/files/<id>`. |
| POST | `/workspace/create` | Crea un archivo vacío o una carpeta (`directory`). |
| POST | `/workspace/upload` | Sube uno o varios archivos. `conflict`: `fail`, `replace` o `rename`. `parents` crea las carpetas intermedias. |
| POST | `/workspace/move` | Mueve o renombra. Con destino existente, 409; el cambio de solo mayúsculas en discos que no distinguen mayúsculas se permite. |
| POST | `/workspace/duplicate` | Copia junto al original; devuelve el nombre nuevo. |
| POST | `/workspace/delete` | Borra (a la papelera si hay). Devuelve `trashed`. |
| GET | `/fs/browse?path=` | Explorador de carpetas para elegir proyecto. Solo dentro de la carpeta personal, las carpetas de proyectos configuradas o los proyectos abiertos; oculta carpetas con punto y protegidas. Un dispositivo de solo lectura recibe 403. |
| POST | `/fs/folder` | Crea una carpeta nueva desde el explorador, con `git init` opcional. Solo donde se puede explorar. |
| GET | `/fs/files?workdir=&q=` | Busca archivos por nombre para el autocompletado (límite 40, tiempo 3 s). Salta `node_modules`, `build`, `dist`, `.gradle`, `.venv`, `.idea` y ocultos. |
| GET | `/fs/artifact?path=` | Devuelve el texto (hasta 80 000 caracteres) de un archivo que nombró un agente. Solo desde carpetas de agentes (`~/.gemini/antigravity…/brain`), `worktrees`, `copies` y proyectos abiertos. |
| GET | `/fs/image?path=&project=` | Imagen para el visor a pantalla completa: solo de proyectos abiertos, carpetas de agentes, `worktrees`, `copies`, subidas y `/tmp` (solo imágenes). |

**Trampas de estas rutas**

- `/fs/browse` es la única ruta de este archivo que comprueba el dispositivo de solo lectura (`loro_auth.scope == "readonly"`). Las rutas `/workspace/*` dependen de `workspace_root` (en `routes/context.py`, no leído en este capítulo) para ese control.
- Un proyecto nombrado por el cliente se valida con `ensure_registered_project` en `/workspace/search`; en las demás rutas la raíz sale de `workspace_root(project)`.
- `/fs/artifact` y `/fs/image` aceptan rutas **absolutas** fuera de la carpeta del proyecto si caen dentro de un directorio permitido. Un archivo dentro de `copies/` de otro proyecto se puede leer.

### 14. Git

Loro usa varios ejecutores de Git. El `pull` de la web y de Android pasa por `POST /git/remote` y
`git_extras.pull`, que desactiva fsmonitor y conserva la configuración de hooks. El ejecutor de `loro_git`
(MCP) desactiva ambos con `NO_SCRIPTS`. Las operaciones de la ruta que mueven archivos se coordinan con el
agente y el `pull` usa `--ff-only`.

```mermaid
flowchart LR
    R[routes/git.py<br/>26 endpoints] --> RG[git_runner.run_git]
    R --> GE[git_extras<br/>remoto, alijo, trozos, copias]
    R --> GG[git_graph<br/>historial, ramas, commits]
    R --> PR[pull_requests<br/>gh de GitHub]
    R --> GW[git_workspace<br/>parseo de salida]
    R --> PA[turn_changes / diff de sesión]
    RG --> SAFE[git_safe.NO_FSMONITOR]
    GE --> SAFE
    MCP[mcp_tools._git_exec] --> NOSCRIPTS[git_safe.NO_SCRIPTS]
    GG --> GE
```

#### 14.1 `git_safe.py`: opciones de seguridad

Dos listas de opciones `-c` para los comandos de Git:

- `NO_FSMONITOR = ["-c", "core.fsmonitor=false"]`: nunca ejecutar el monitor de archivos del repositorio.
- `NO_SCRIPTS = [NO_FSMONITOR, "-c", "core.hooksPath=/dev/null"]`: además, ningún hook.

**Motivo (según el docstring):** `.git/config` y `.git/hooks` viven dentro de la carpeta que un agente puede editar. Un agente en una zona de pruebas podría plantar `core.fsmonitor = /ruta/script`, y el siguiente `git status`, que Loro ejecuta fuera de esa zona como el usuario del servidor, lo ejecutaría. Un hook de `commit` haría lo mismo.

#### 14.2 `git_runner.py`: ejecutar un comando

- `run_git(target_dir, *args, timeout=15)` devuelve `(código, stdout, stderr)`. Lanza `git` con `NO_FSMONITOR` y `-C <carpeta>`, en **su propio grupo de procesos** (`process_group_kwargs`), para que un `ssh` o un asistente de credenciales termine con él al expirar el tiempo.
- Códigos propios: `127` si Git no arranca (`GIT_NOT_STARTED`) y `124` si expira (`GIT_TIMED_OUT`). Cualquier otro código es el de Git.
- `git_toplevel(directory)`: raíz del repositorio con `rev-parse --show-toplevel`; si falla, devuelve la carpeta misma.

#### 14.3 `git_extras.py`: remoto, alijo, trozos y copias de trabajo

**Propósito (COD-09, COD-10):** lo que va más allá de estado y commit. Tiempo máximo de 60 s por comando. `GIT_TERMINAL_PROMPT=0` hace que Git **nunca pida una contraseña** en la consola del servidor.

- `readable(message)`: si el remoto pide usuario y contraseña (`could not read Username`, `Authentication failed`, `Permission denied (publickey)`…), cambia el texto de Git por una explicación: abrir Terminal en el ordenador, ir al proyecto y ejecutar `git push` una vez para guardar el token en el llavero.
- `overview(root, managed)`: commits por delante (`ahead`) y por detrás (`behind`) de la rama remota, alijos (`stash`) y copias de trabajo.
- `push_args(root)`: `git push` normal si la rama tiene remoto de seguimiento. Si no lo tiene, añade `--set-upstream <remoto> HEAD`. El remoto se elige en este orden: `branch.<rama>.pushRemote`, `remote.pushDefault`, `origin`, o el único remoto que exista. **Nunca fuerza**: `--force` no aparece en ningún sitio.
- `fetch(root)`: `git fetch --prune`.
- `pull(root)`: `git pull --ff-only`. Un `pull` desde la web o Android **nunca** crea una fusión que el usuario tendría que resolver.
- `stash(root, action, ref, commit)`: `push --include-untracked` para guardar. Cualquier otra acción exige que el alijo `stash@{n}` sea **el mismo commit** que el usuario vio (si no, `StaleDiff`), porque los números cambian al crear o borrar alijos.
- `split_hunks(diff)` y `apply_hunk(root, path, hunk, action)`: separan el diff de un archivo en bloques (`@@`). `action` es `stage` (`--cached`), `unstage` (`--cached --reverse`) o `discard` (`--reverse`). Solo aplica si el bloque sigue **exactamente** igual al que se mostró; si no, `StaleDiff`: «Ese bloque cambió desde que se mostró. Recarga los cambios».
- `worktree_list(root, managed)`: copias de trabajo (`git worktree list --porcelain -z`). Marca la principal, la actual y las que gestiona Loro (dentro de `data_dir/worktrees` o `data_dir/copies`).
- `add_worktree(root, branch)`: crea una copia en una carpeta hermana, llamada `<carpeta>-<rama>` (con `/` cambiado por `-`), con `NO_SCRIPTS`. Si la rama existe, la usa; si no, la crea.
- `remove_worktree(root, path, managed)`: **nunca forzado**. No quita la principal, la actual ni una gestionada por Loro. Git rechaza si hay cambios sin confirmar; la rama conserva sus commits.

**Trampa:** `add_worktree` deja la copia en la carpeta **hermana** del proyecto, fuera del árbol que muestra el explorador.

#### 14.4 `git_graph.py`: historial, ramas y commits

**Propósito (REPO-2):** la pestaña «Repositorio»: historial con carriles, un commit en detalle y el resumen del repositorio. Los **carriles se calculan aquí**, una sola vez: la web (SVG) y Android (Canvas) solo dibujan lo que dice cada fila.

- `MAX_COMMITS = 1000`, `COLORS = 8`: los clientes ciclan ocho colores, y cada carril conserva el suyo de arriba abajo.
- `history(root, limit, every_branch)`: `git log --date-order -n<limit+1>` con separadores `\x1f` y `\x1e`. Pide uno más para saber si hay más. Con `every_branch` usa `--all` menos `refs/stash`.
- `lanes(commits)`: asigna a cada commit (del más nuevo al más antiguo) su carril, su color, las líneas de arriba (`up`) y de abajo (`down`), y devuelve el ancho. Reutiliza carriles libres para que el grafo sea estrecho; un padre de fusión abre un carril nuevo.
- `parse_refs(decoration)`: convierte `%D` en etiquetas `head`, `branch`, `remote` o `tag`, y omite `origin/HEAD`.
- `commit_detail(root, commit)`: autor, committer, fechas, referencias, asunto, cuerpo y archivos. Compara con el **primer padre** (o con nada, si es el primer commit: `--root`) y detecta renombrados (`-M`).
- `commit_diff(root, commit, path)`: diff de un commit o de un archivo, cortado por `truncate_diff`.
- `overview(root, managed)`: ramas locales (adelante, atrás y `gone` si la remota se borró), remotos con sus ramas (adelante y atrás frente a la local del mismo nombre), etiquetas (las 100 más recientes), fecha de la última descarga (`FETCH_HEAD`), número de cambios sin confirmar y lo que añade `git_extras.overview`. **La URL del remoto sale sin credenciales** (se quita `//usuario@`).
- `create_branch(root, name, commit, switch)`: crea una rama en un commit, y cambia a ella con `switch -c` si se pide. Cambiar de rama mueve archivos: lo protege el llamador.
- `delete_branch(root, name)`: solo `git branch -d`; Git rechaza una rama con commits sin fusionar. La rama actual no se puede borrar.

**Trampa:** `history` usa `--all`, así que aparecen ramas remotas que no existen en local, y el grafo puede mostrar commits que no están en la rama de trabajo.

#### 14.5 `git_workspace.py`: lectura de salida

- `status_files(raw)`: parsea `git status --porcelain=v1 -z`. Marca `staged`, `unstaged` y `untracked`, y guarda el origen de un renombrado (`previous_path`).
- `commit_rows(raw)`: parsea `git log -z` con cuatro campos por commit.

#### 14.6 `pull_requests.py`: solicitudes de fusión (CAP-16)

**Propósito:** la solicitud de fusión (pull request) de la rama actual, sus comprobaciones de CI y los botones de crear y fusionar. **Solo GitHub**, a través de `gh`.

- `remote_host(root)`: anfitrión del remoto `origin` (o del primero).
- `_not_supported(host)`: sin remoto, o con un servidor que no es GitHub (GitLab, Gitea), responde «Las solicitudes de fusión solo funcionan con repositorios de GitHub de momento. Este proyecto usa …», **sin pedir instalar `gh`**.
- `status(root)`: `gh pr view --json number,title,state,url,headRefName,baseRefName,mergeable,isDraft,statusCheckRollup`. Si no hay solicitud abierta, `{pr: null}`.
- `summarize(raw)` y `check_state`: cada comprobación queda como `passed`, `failed` o `pending`. `SUCCESS`, `NEUTRAL` y `SKIPPED` cuentan como correctas; `FAILURE`, `ERROR`, `TIMED_OUT`, `CANCELLED`, `STARTUP_FAILURE` y `ACTION_REQUIRED` como fallidas.
- `create(root, title, body)`: `gh pr create` con título y cuerpo, o `--fill` sin título.
- `merge(root, method)`: `gh pr merge --squash`, `--merge` o `--rebase`; cualquier otro valor se rechaza.
- `GH_SECONDS = 40`: tiempo máximo de cada llamada a `gh`.

#### 14.7 `routes/git.py`: endpoints

Fichero de 666 líneas con **26 endpoints**, agrupados por función. El cliente trata `409` como «espera a que el agente termine» y `400` como error que se puede mostrar.

**Diferencias de cambios (sesión)**

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/diff` | Diferencias del proyecto o de la conversación. Parámetros: `workdir`, `path`, `conversation_id`, `source`, `git_scope` (`combined`, `index`, `worktree`), `engine`, `session_scope` (`all` o `last`). Cada archivo trae `additions` y `deletions`; indica `turn_running`. |
| POST | `/diff/accept` | Aprueba los cambios de sesión de un archivo (o de todos). No toca el disco: guarda la aprobación en el estado de la conversación. |
| POST | `/diff/reject` | Descarta los cambios de sesión de un archivo y restaura su contenido. **409 si un agente está trabajando en el proyecto**. Toma el cerrojo de mantenimiento. |

**Mensaje de commit**

| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/git/generate-commit` | Pide al motor de la conversación, sin herramientas y en modo de solo lectura, un título en formato Conventional Commits y una descripción de los cambios **en escena**. Si el motor falla o no devuelve JSON, usa un título por defecto («chore: actualiza …») con los nombres de archivo. Nunca responde con error por el motor. |

**Estado y ramas**

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/git/workspace` | Estado, rama, ramas locales, últimos 20 commits y el resumen de `git_extras.overview`. |
| POST | `/git/remote` | `action`: `pull` (solo `--ff-only`); cualquier otro valor hace `fetch`. |
| POST | `/git/stash` | Guarda (`push`) o trabaja con un alijo (`ref` e `id`, este último el commit esperado). |
| POST | `/git/hunk` | `action`: `stage`, `unstage` o `discard` de un bloque de un archivo. |
| POST | `/git/worktree` | `action`: `add` (copia nueva en una rama) o `remove`. `remove` responde 409 si la ruta está ocupada. |
| GET | `/git/commit-files?commit=` | Lista las rutas de un commit. |
| POST | `/git/stage` | Añade (`staged: true`) o quita de la escena un archivo. Rechaza `.` y `./`. |
| POST | `/git/branch` | Cambia de rama, o la crea con `create: true`. 409 si el proyecto está ocupado. |

**Pestaña «Repositorio» (REPO-2)**

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/git/history?limit=&every_branch=` | Historial con carriles (límite de 1 a 1000). |
| GET | `/git/commit?commit=` | Detalle de un commit. |
| GET | `/git/commit-diff?commit=&path=` | Diff de un commit o de un archivo. |
| GET | `/git/repository` | Resumen: ramas, remotos, etiquetas, alijos y copias. |
| POST | `/git/branch/at` | Crea una rama en un commit (con `switch` cambia a ella). |
| POST | `/git/branch/delete` | Borra una rama fusionada (`-d`). |

**Commit, publicación y solicitudes de fusión**

| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/git/commit` | Confirma lo que está en escena (`title` obligatorio, `description`). Con `push: true`, sube después. |
| POST | `/git/push` | Sube la rama actual (con `--set-upstream` si no tiene remoto de seguimiento). |
| GET | `/git/pr?workdir=` | Solicitud de fusión de la rama y sus comprobaciones (solo lectura). |
| POST | `/git/pr` | Sube la rama y crea la solicitud de fusión. |
| POST | `/git/pr/merge` | Fusiona la solicitud (`method`: `squash`, `merge` o `rebase`). |

**Cambios de turno y reversiones**

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/turns/checkpoints?conversation_id=` | Turnos de la conversación que cambiaron el proyecto; cada uno es un punto al que volver. |
| POST | `/turns/restore` | Devuelve el proyecto a como estaba **antes** de un turno. El estado actual se guarda como un turno nuevo, para poder deshacerlo. 409 si hay un conflicto. |
| POST | `/git/revert` | Descarta los cambios sin confirmar de un archivo. Si el archivo no está en Git y existe, **lo borra del disco**. |

**Lectura de `/diff`**

- Una conversación puede leer sus cambios aunque su carpeta no esté abierta en Loro (`conversation_worked_in`, SEG-04), salvo que sea la carpeta personal o una protegida.
- Una carpeta importada nunca abre un repositorio que contenga la carpeta personal o datos protegidos: se trata como si no fuera un repositorio.

**Trampas**

- `POST /git/commit` responde **200 con `ok: true`** aunque el `push` falle: entonces `pushed` es `false` y `push_error` trae el motivo. Un cliente que solo mire `ok` mostrará éxito.
- `POST /git/revert` **borra** un archivo sin seguimiento sin pasar por la papelera (`unlink`). Es la única operación de Git que lo hace; el resto de borrados del proyecto van a la papelera (sección 13.1).
- `POST /git/stash` no valida `action` contra una lista: cualquier valor distinto de `push` se pasa a `git stash <acción> <ref>`. Solo pasa si el `ref` y el commit esperado coinciden, pero conviene no ampliar esa ruta sin validar.
- `POST /git/generate-commit` envía a un motor de la conversación el texto de los cambios en escena (hasta 9000 caracteres de diff). Sale del servidor hacia ese motor.
- `GET /git/commit` y `POST /git/commit` son rutas distintas: la primera consulta un commit; la segunda crea uno.
- `POST /git/worktree` con `remove` comprueba que la ruta no esté ocupada, pero Git puede seguir rechazando la copia si tiene cambios sin confirmar; esa negativa llega como 400 con el mensaje de Git.
- `POST /git/hunk` con `discard` escribe en el disco. Sí comprueba que el proyecto esté libre, porque pasa por `git_change` con `moves_files=True`; `stage` y `unstage` no mueven archivos y no lo comprueban.

### 15. Automatización: tareas programadas

Una tarea programada es un **encargo que se repite**: una vez, cada día, cada semana o cada pocas horas. Cada ejecución trabaja en **una copia del proyecto** (salvo que la tarea siga una conversación), para que lo que cambie espere la aprobación del dueño. Solo se admiten proyectos con Git.

```mermaid
flowchart TD
    L[Bucle server.py:340<br/>cada 30 s] --> D[ScheduleStore.due]
    D --> RS[run_scheduled]
    RS --> FP{¿solo si cambió?<br/>project_fingerprint}
    FP -- no cambió --> UN[estado 'unchanged']
    FP -- cambió o no aplica --> SL[reserve_slot<br/>copia aislada]
    SL --> ST[stream_turn_events<br/>con quiet_request]
    ST --> FT[follow_task]
    FT -- respuesta normal --> RES[(schedule-results.json<br/>«Esperando a ti»)]
    FT -- «Sin novedades» --> Q[no molesta]
    FT -- error --> RES
    FT --> WH[notify_webhook<br/>solo «terminó»]
```

**Archivos de estado** (`data_dir`): `schedules.json` (tareas, 0600) y `schedule-results.json` (resultados pendientes de ver, 0600). Los crea `server.py:279-280`.

#### 15.1 `scheduler.py`

**Propósito (AUT-01):** tipos de tarea, cálculo de la próxima ejecución, validación y almacenes.

**Tipos** (`KINDS`): `once` (una fecha y hora), `daily` (hora `HH:MM`), `weekly` (hora y día de la semana 0–6), `hours` (cada N horas, de 1 a 743). **Máximo 50 tareas** (`MAX_TASKS`).

**Funciones clave**

- `next_run(task, now)`: la próxima vez después de `now`. Para una tarea `once` ya pasada, `None`.
- `validate(task, now)`: tipo válido, texto no vacío, formato de hora, día de la semana, intervalo y que haya una próxima ejecución. Mensaje común: «Revisa la fecha, la hora o el intervalo de la tarea».
- `project_fingerprint(project)`: hash corto de `HEAD`, estado de Git y `diff HEAD`. Sirve para la opción `only_if_changed`: si el proyecto está igual que en la última ejecución, la tarea se salta sin llamar al motor («sin cambios»). Devuelve cadena vacía si Git no puede responder.
- `ScheduleStore`: todas las operaciones de lectura y escritura van con un cerrojo `RLock` (`_locked`), porque cada cambio reescribe la lista entera (ORC-08).
  - `add(fields, now)`, `update(id, **cambios)`, `replace(id, fields, now)`: el reemplazo **conserva** `id`, si está activa, la última ejecución y el estado, y la conversación solo si el motor y el proyecto no cambiaron (`same_conversation`).
  - `delete(id)`, `disable_of(device)`: apaga las tareas creadas por un dispositivo emparejado (o por todos, si `None`); las del dueño (`master`) no se tocan.
  - `set_enabled(id, enabled, now)`: al reactivar, recalcula la próxima ejecución desde ahora.
  - `due(now)`: tareas activas con la hora de ejecución cumplida.
  - `ran(id, status, now)`: avanza a la próxima ejecución; una tarea `once` queda desactivada.
- `ResultStore`: resultados que esperan al dueño (máximo 30). Una tarea que sigue una conversación deja **una sola** nota, la última.
- `is_quiet(answer)`: una respuesta que solo dice «Sin novedades» (o «No news») **no** genera nota. Si la frase va seguida de algo más («Sin novedades, pero el build falla») o tiene varias líneas, sí se avisa.
- `quiet_request()`: bloque oculto que se añade a **toda** tarea: si no hay nada que contar, responder exactamente «Sin novedades».
- `first_line(text, limit)`: primera línea con texto, sin marcas Markdown.

**Trampas**

- Una tarea `once` cuya fecha ya pasó no se puede guardar (400), pero una tarea `once` que vence mientras el ordenador duerme se ejecuta **una sola vez** al despertar, no una vez por cada hora perdida (lo dice el docstring y lo cumple `ran`).
- Un cambio de motor o de proyecto **rompe** la conversación que la tarea mantenía.

#### 15.2 `routes/schedules.py`: ejecución y CRUD

Fichero de 201 líneas, con **7 endpoints**.

**Ejecución** (`run_scheduled` → `_run_scheduled`)

1. Evita lanzar dos veces la misma tarea (conjunto `starting`): «Ejecutar ahora» y el bucle no pueden arrancar la misma a la vez.
2. Si no es una reanudación (`resume`), exige un repositorio Git en el proyecto; si no lo hay, marca el estado `no_git` y no arranca.
3. Con `only_if_changed`, calcula la huella. Si no cambió desde la última ejecución, marca `unchanged` y no llama al motor. La huella se guarda **solo cuando la ejecución arrancó de verdad**.
4. Si la tarea sigue una conversación (`same_conversation`) y su copia ya no existe (se aplicó o se descartó), empieza una conversación nueva.
5. Reserva un hueco (`reserve_slot`) con `isolate` cuando no hay conversación, es decir, en una **copia aislada**. Si no hay hueco, devuelve `False` y el bucle lo reintenta en 30 s.
6. Lanza el turno con `quiet_request()` delante del encargo (o solo el encargo, en `resume`), con el modelo, modo y esfuerzo de la tarea, y con `journal_kind="scheduled"`.
7. Al terminar: `done` sin «Sin novedades» → resultado pendiente y, si hay webhook, aviso «Tarea programada terminada: …»; `error` → resultado de fallo.

**Endpoints**

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/schedules` | Lista todas las tareas. |
| POST | `/schedules` | Crea una tarea. Exige un proyecto con Git (400) y un motor conocido. Guarda el dispositivo que la creó. |
| PUT | `/schedules/{task_id}` | Edita qué pide y cuándo. Conserva el historial y si está pausada. 404 si no existe. |
| PATCH | `/schedules/{task_id}` | Pausa (`enabled: false`) o reanuda. 400 si la fecha ya pasó. |
| DELETE | `/schedules/{task_id}` | Borra la tarea. |
| POST | `/schedules/resume` | Continúa una conversación **un minuto después de que vuelva la cuota** del motor (`reset_at`). Crea una tarea `once` con `resume=true`. Solo acepta fechas entre hace 1 día y dentro de 30. |
| POST | `/schedules/{task_id}/run` | Ejecuta ahora, sin comprobar la huella. 409 si no hay hueco. |

**Trampas**

- `POST /schedules/resume` valida la fecha con `SVR-04`: una fecha pasada se ejecutaría al instante, y una muy lejana nunca.
- `PUT` se llama `replace` en el almacén y **no** `update`: el campo `enabled` se conserva pero `next_run` se recalcula, y una tarea `once` cuya fecha pasó responde 400.
- Tareas creadas desde un móvil emparejado se paran cuando el dueño revoca ese dispositivo (`disable_of`).

### 16. Avisos al dueño

Loro avisa al dueño de cosas que un agente deja esperando una decisión, por dos vías: **dentro de la app** (un aviso en el mensaje `done` de cada turno) y **fuera** (un webhook opcional, por ejemplo ntfy, Telegram o Home Assistant). Además, cuando una herramienta MCP necesita una aprobación, la pide con la tarjeta de permisos.

#### 16.1 `owner_notices.py`: avisos dentro de la app (C-54)

**Propósito:** un aviso genérico `{kind, title, id}` que viaja dentro del evento `done` (campo `owner_notices`). Los clientes escriben la frase según el tipo y abren la pantalla donde se revisa; la actividad cuenta los pendientes.

- `ORCHESTRATOR_PROFILE = "orchestrator_profile"`: un perfil de orquestador propuesto por un agente. Se revisa en Configuración → orquestador, «Propuestas pendientes».
- `owner_notice(kind, title, ref)`: título recortado a 120 caracteres.
- `merge_notices(*grupos)`: elimina duplicados (mismo tipo e id, o mismo título si no hay id) en orden, porque un turno puede repetir lo que dijo otro.

Las **memorias y skills** propuestas no pasan por aquí: llegan al chat con el `done` del turno (sección 2).

#### 16.2 `owner_permission.py`: pedir permiso al dueño desde una herramienta

**Propósito:** cuando el modo es «preguntar antes» o modo seguro, el motor pide permiso antes de ejecutar comandos, pero las herramientas MCP de Loro están **preaprobadas** en el motor (si no, el motor no podría llamarlas). Por eso la **propia herramienta** pregunta.

**Flujo de `ask_owner(grant, tool, title, detail)`**

1. Sin turno en vivo o sin ejecución (`runtime`/`live_run`), **rechaza**: «Nadie puede responder en este turno».
2. Solo muestra **una tarjeta a la vez** (`pending_permission_id`); si hay otra, espera hasta 600 s y, si sigue, rechaza.
3. Publica un evento `permission_request` con un identificador y un valor aleatorio de comprobación (`nonce`).
4. Espera la respuesta hasta **600 s**. Sin respuesta: rechaza con código `unanswered`.
5. Publica `permission_resolved` y devuelve `(aprobado, motivo)`.

La respuesta llega por `POST /chat/permission` (`routes/background.py:545`), que llama a `answer_tool_permission`; esa función despierta solo a la herramienta que espera ese identificador.

**Trampas**

- Una herramienta se queda bloqueada hasta 10 minutos esperando al dueño. El motor espera a las herramientas hasta 930 s (`ENGINE_TOOL_WAIT_SECONDS`, sección 9), así que la espera cabe.
- Solo puede haber una tarjeta de permiso en pantalla. Dos herramientas a la vez se van turnando.

#### 16.3 `notify_webhook.py`: aviso fuera de la app (AVI-12)

**Propósito:** un único webhook configurado por el dueño (`notify_webhook_url` en la configuración, `config.py:401`). Recibe **solo un texto corto**: nunca la conversación ni la respuesta del agente.

**Mensajes** (`NOTICES`, traducibles): `permission_request` («Loro necesita tu aprobación…»), `question`, `error`, `done`, `terminal` («un comando de terminal ha terminado»), `changes` («hay cambios pendientes de aprobación»). `notice_for(event)` elige uno según el evento; un `done` de una copia aislada sin rama cuenta como `changes`.

**Envío:** `send(url, message)` hace un POST de texto plano con la cabecera `X-Title: Loro`, con un tiempo máximo de 5 s, **en segundo plano** (`asyncio.to_thread`). Un receptor lento o caído no retiene el turno: si falla, solo se escribe un aviso en el registro.

**Validación:** `valid_webhook(url)` acepta `http` o `https` con host, de hasta 300 caracteres.

**Quién lo llama**

| Origen | Evento |
|---|---|
| `run_service.py:444` | eventos de cada turno (permiso, pregunta, error, fin) |
| `run_service.py:513` | error de un turno |
| `server.py:338` | comando de terminal terminado (`terminal`, vigilado cada segundo) |
| `routes/background.py:160` | eventos de ejecuciones en segundo plano |
| `audit.py:58` | alertas de seguridad: dispositivo emparejado, clave regenerada, terminal remoto activado, muchos intentos fallidos, rutas sensibles mencionadas |
| `scheduler`/`routes/schedules.py` | tarea programada terminada |

**Trampas**

- El webhook **sale de la red** del ordenador hacia la URL del dueño. `routes/setup.py:222` lo oculta en la configuración que se envía a los dispositivos (`notify_webhook_hidden`), pero el servidor lo guarda en claro.
- Las alertas de auditoría (`audit.py`) usan el mismo webhook: un dueño que lo configure recibe también las alertas de seguridad.
- Los avisos no se repiten: si el webhook está caído, la notificación se pierde; no hay cola de reintentos.

### 17. Actividad

«Actividad» responde a dos preguntas del dueño: **qué está trabajando ahora y qué espera su decisión** («Esperando a ti»), y **qué ha pasado** (historial de turnos, con alertas de seguridad). Parte de la información es en memoria (se pierde al reiniciar) y parte está en disco.

```mermaid
flowchart LR
    subgraph En memoria
      SL[RunSlots: turnos activos] --> AS[ActivityService]
      BJ[background_jobs: orquestación] --> AS
      BD[ActivityBoard: 'listo', 'falló', 'cambios']
      AS --> INB[/GET /inbox/]
      AS --> CNT[/GET /inbox/count/]
    end
    subgraph En disco
      RJ[(run_journal: turnos interrumpidos)]
      TA[(turn-activity.sqlite3<br/>pasos y tiempos)]
      SR[(schedule-results.json)]
      CP[(copias de conversación)]
      AU[(auditoría: alertas)]
    end
    AS --> RJ
    AS --> SR
    AS --> CP
    HIS[/GET /activity/] --> RJ
    HIS --> AU
```

#### 17.1 `activity.py`: pasos y tiempos de cada turno

**Propósito:** guardar lo que hizo un turno completado (sus pasos, herramientas y tiempos), para mostrarlo de nuevo al reabrir la conversación. Los **tiempos los mide el servidor**, no el motor.

**Clases**

- `TurnActivity`: durante el turno registra los eventos `status` que traen `tool_name`. Cada paso se identifica por `step_index` (o por posición) y acumula `detail`, `output`, `paths`, `command`, `exit_code` y `step_state`. `timing()` devuelve inicio, fin y duración (mínimo 0,1 s). Lo crea `routes/streams.py:69`.
- `ActivityStore(path)`: tabla `activity` (id, engine, conversation_id, reply, steps, timing) en `data_dir/turn-activity.sqlite3`.
  - `save(engine, conversation_id, reply, activity)`: guarda **la huella SHA-256 de la respuesta** (no el texto) junto con los pasos y los tiempos. Sin respuesta, no guarda nada.
  - `enrich(engine, conversation_id, messages)`: recorre los mensajes del asistente de atrás hacia delante, busca la fila con la misma huella y **añade** a cada mensaje sus pasos (antes del pensamiento), sus tiempos y `created_at`. Usa un índice creciente, así que las respuestas repetidas se emparejan en orden.

**Trampas**

- Los pasos se emparejan por **huella del texto**: si el motor cambia un solo carácter de la respuesta al reabrirla, no se muestran los pasos.
- `server.py:211-212` abre **el mismo archivo** `turn-activity.sqlite3` para `ActivityStore` y para `TaskStore`. Cada uno tiene sus propias tablas, pero comparten el archivo: cualquier cambio de esquema en uno afecta al otro. No se ha verificado en este capítulo que `TaskStore` use tablas distintas (ver `task_store.py`, fuera de la lista).

#### 17.2 `activity_board.py`: estado de cada conversación

**Propósito:** la marca al lado de cada conversación y de cada motor: «esperando», «en marcha», «cambios», «fallida» o «lista». Solo en memoria.

- `STATES = ("waiting", "running", "changes", "failed", "done")`, de más a menos urgente.
- `finished(conversation_id, engine, outcome, changes)`: un turno terminó. `changes` tiene prioridad sobre el resultado. **Parar un turno no deja marca**: lo hizo el propio dueño.
- `seen(conversation_id)`: mirar la conversación borra la novedad, salvo que queden cambios pendientes de aplicar.
- `resolved(conversation_id)`: quita la marca.
- `items(working)`: combina lo que queda sin ver con los turnos en marcha (`waiting` si esperan al dueño, `running` si no). Una conversación sin id se marca por su motor (`new:<motor>`).

#### 17.3 `activity_service.py`: lo que trabaja y lo que espera

**Propósito (REV-068):** fachada que reúne las fuentes de «Esperando a ti», el aviso de actividad en directo y los contadores de las insignias. Se construye en `server.py:448` con las piezas del servidor.

**Qué está trabajando** (`working()`): los turnos de `RunSlots` y las delegaciones en segundo plano de cada orquestación.

**Qué espera al dueño** (`inbox_items()`), por tipo:

| `kind` | Origen | Qué significa |
|---|---|---|
| `permission` / `question` | turnos en marcha con permiso o pregunta pendiente | Un agente pide permiso o contesta una pregunta. Las ejecutoras de una orquestación tienen fila propia (`executor_permissions`). |
| `background` | delegaciones en segundo plano | Una orquestación trabaja sola; cancelar la fila la detiene. |
| `changes` | copias de conversación con archivos pendientes de aprobar | Cambios esperando aprobación (C-21: Git solo se mira si los archivos pudieron cambiar desde la última revisión). |
| `scheduled` | `schedule-results.json` | Resultado de una tarea programada (sección 15). |
| `undelivered` | informes de ejecutores que no llegaron al principal | Por «el proyecto siguió ocupado», «el principal no pudo arrancar» o «el servidor se reinició». |
| (equipo) | `team_talk.owner_items` | Una pregunta del equipo que solo puede responder el dueño (CAP-13). |
| `abandoned` | `abandoned_runs` | Cancelado porque nadie contestó el permiso. |
| `interrupted` | `run_journal.interrupted` | Turno que el servidor no terminó porque se reinició. |

**Contadores** (`inbox_count()`): cuenta las filas de `inbox_items` con **caché de 5 s** y un cerrojo (SVR-15), porque `/status` se pide a menudo.

**Propuestas pendientes** (`pending_proposals(workdir)`): memorias y skills pendientes (`COUNT(*)` en SQLite, sección 2.1), más las sugerencias del orquestador. Estas últimas se calculan con los resultados de los últimos **90 días**, descartando las que el dueño rechazó (`aptitude.suggestions`), más las capacidades aún abiertas (`capability_probes`) y los equipos propuestos pendientes. Caché de 15 s (`orch_suggestions_cache = TimedValue[int](15.0)`, `server.py:278`).

**Mensaje en directo:** `message()` devuelve el evento `activity` con los items del tablero. `publish()` lo envía por la cola de avisos. Los clientes lo reciben con cada cambio.

**Trampas**

- Las filas de trabajo en marcha (permisos, preguntas, turnos) viven en memoria: al reiniciar el servidor desaparecen. Lo que el diario de turnos sí conserva reaparece como `interrupted`.
- `forget_count()` pone la caché a cero; `inbox_count()` la recalcula en la siguiente llamada.

#### 17.4 `routes/activity.py`: endpoints

Fichero de 238 líneas con **9 endpoints**.

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/inbox` | Lo que espera al dueño (todas las filas de `inbox_items`), más una fila de propuestas por revisar (memorias y skills → pantalla de conocimiento; orquestador → su configuración). Incluye una frase para la voz (`spoken.waiting_summary`). |
| GET | `/inbox/count` | Los números de las insignias: `count` y `pending_proposals`. Los clientes lo piden con cada evento `activity`. |
| POST | `/inbox/dismiss` | Quita una fila. Según el prefijo del `run_id`: `background:` **cancela** la ejecución; `undelivered:` descarta el informe; `team:` lo deja para después; `scheduled:` quita el resultado; el resto va a los turnos abandonados o al diario. |
| GET | `/activity?limit=&before=` | Historial, del más reciente al más antiguo (límite 1–100, paginado con `before`). Mezcla turnos del diario y **alertas de seguridad** (solo su texto). Añade el coste de cada orquestación (`orchestration_costs`). |
| GET | `/runs/interrupted` | Turnos interrumpidos que el usuario no ha descartado. |
| POST | `/runs/{run_id}/acknowledge` | Marca un turno interrumpido como visto. 404 si no existe. |
| GET | `/tasks/by-conversation?engine=&conversation_id=` | Tarea a la que pertenece una conversación, con sus conversaciones enlazadas. `task: null` cuando no hay, sin error 404. |
| GET | `/tasks/{task_id}` | Tarea y sus conversaciones. 404 si no existe. |
| GET | `/tasks/{task_id}/export.md` | La tarea completa en Markdown: cada conversación con sus mensajes (las orquestaciones con sus encargos), con los secretos del proyecto ocultados. |

**Trampas**

- `/inbox/dismiss` con `background:` **detiene** la ejecución: quitar una fila de trabajo en marcha no es solo ocultarla.
- `/activity` ordena por fecha **después** de combinar turnos y alertas; un `before` con «+» sin codificar llega como espacio, y el código lo corrige.
- `/inbox/count` cuenta sin las propuestas, que se cuentan aparte; un cliente que sume ambas cosas no debe contarlas dos veces.

### 18. Voz

La voz tiene tres partes: **dictado** (voz a texto con Whisper), **lectura en voz alta** (texto a voz), y **frases habladas** sobre el estado del trabajo. Las dos primeras pueden funcionar **sin internet**, con modelos que se descargan una vez. Las voces en línea de Microsoft se usan solo si el dueño lo permite.

```mermaid
flowchart TD
    subgraph Dictado
      A[Audio WAV] --> T[local_speech.transcribe]
      T --> W[Ventanas de 28 s<br/>cortadas en silencio]
      W --> WH[Whisper turbo<br/>sherpa-onnx]
    end
    subgraph Lectura
      X[Texto] --> TTS[POST /tts]
      TTS -->|voz en línea y permitida| MS[edge_tts / Microsoft]
      TTS -->|voz local o sin red| LS[local_speech.speak]
      LS --> K[Kokoro int8 v1.0<br/>espeak-ng dentro del modelo]
    end
    subgraph Frases
      SP[spoken.py] --> FR[«Esperando a ti: …»]
    end
```

**Dónde viven los modelos:** en `data_dir/models` (`server.py:206`, `LocalSpeech(cfg_mgr.data_dir / "models")`). Los modelos no se incluyen en la aplicación: se descargan **solo cuando el dueño lo pide**.

#### 18.1 `local_speech.py`: dictado y voz sin internet

**Propósito:** modelos locales con `sherpa-onnx`. Descargas desde direcciones fijas (GitHub, `k2-fsa/sherpa-onnx`), **con suma SHA-256 fija**, y el audio de un dictado **nunca se escribe en disco**.

**Modelos** (`MODELS`):

| Nombre | Carpeta del modelo | Tamaño descargado | Uso |
|---|---|---|---|
| `dictation` | `sherpa-onnx-whisper-turbo` | 563,8 MB | Whisper turbo (voz a texto), un idioma en memoria a la vez (unos 1 GB según el código). |
| `voice` | `kokoro-int8-multi-lang-v1_0` | 132,4 MB | Kokoro int8 v1.0 (texto a voz). |

**Voces** (`VOICES`): 3 en español (`ef_dora`, `em_alex` → «Álex», `em_santa`), 20 en inglés de Estados Unidos y 8 en inglés británico. Por defecto: `ef_dora` para español y `af_heart` para inglés. Si la voz pedida no es del idioma en uso, se usa la del idioma (una voz en otro acento leería con el acento equivocado).

**`espeak-ng`:** no hay un `espeak-ng` instalado aparte. Kokoro usa su propia carpeta `espeak-ng-data` y sus diccionarios, que vienen **dentro del archivo del modelo** `kokoro-int8-multi-lang-v1_0`.

**Funciones y clases clave**

- `LocalSpeech(folder, opener)`: gestiona descargas, modelos cargados y frases guardadas. Un cerrojo (`_lock`) porque los modelos no admiten dos llamadas a la vez.
- `download(name)` y `_fetch(archive, state)`: descarga por trozos de 1 MB a una carpeta temporal. Aborta si el archivo supera en **más de un 5 %** el tamaño anunciado (SVR-03) o si la suma no coincide. Solo al final se mueve a su sitio: una descarga cortada no deja nada a medias. Al terminar, borra las versiones anteriores (`replaces`).
- `start_download(name)`: en segundo plano; devuelve `False` si ya está instalado o descargándose.
- `newer_published()`: comprueba cada 6 horas si existe una versión más nueva (`v1_1`, `v2_0`) en el mismo sitio. Un fallo de red no dice nada.
- `remove(name)`: borra la carpeta del modelo y descarga los modelos cargados.
- `transcribe(wav, language)`: lee el WAV (16 bits, entre 8 kHz y 192 kHz, solo el primer canal), descarta el audio casi en silencio (pico inferior a 0,01, para que Whisper no invente palabras) y lo corta en **ventanas de 28 s** por el punto más tranquilo de los últimos 5 s (`windows`).
- `speak(text, language, speed, voice, pitch)`: genera el audio con Kokoro. El tono se cambia **remuestreando** (una voz más aguda es la misma grabación más rápida, por eso se pide más lenta para que la duración no cambie). Luego sube el volumen (`louder`: nivel medio de unos −18 dBFS, sin pasar de 0,95 de pico y con ganancia máxima ×4) y devuelve un WAV.
- Frases en caché: hasta **64**, solo textos de **120 caracteres o menos**. Las frases cortas se repiten mucho, así que se dicen una vez.
- `warm_up(language)` y `warm_up_dictation(language)`: cargan el modelo al arrancar, para que la primera respuesta no pague la carga (la primera transcripción tardó unos 2,7 s, contra 1 s después, según el código).

**Trampas**

- `read_wav` **solo acepta 16 bits**. Otro formato da «That is not a WAV recording» (400).
- Un modelo que no está instalado o cuya biblioteca falta lanza `SpeechUnavailableError`: el dictado responde 409, la voz 502.
- Cambiar de idioma en el dictado **descarga de la memoria** el otro modelo (solo uno a la vez).
- `_forget_old_voices` borra al arrancar las carpetas `vits-piper-*`, de la voz anterior a Kokoro.

#### 18.2 `spoken.py`: frases para la voz

**Propósito:** frases cortas para leer en voz alta el resultado de las comprobaciones y lo que espera al dueño. Se construyen con los datos que el servidor ya tiene: **no gastan tokens** de ningún motor.

**Funciones clave**

- `check_summary(kind, output, exit_code)`: una frase para una ejecución de pruebas o de lint. La forma es «<nombre>: todas las N pasaron», «<nombre>: F fallaron. P pasaron. Primero en <archivo> línea N.» (las frases exactas salen de `server_es.txt`). Reconoce los formatos de `unittest`, Gradle, `pytest` (`passed`/`failed`), `ruff`/`mypy` («Found N errors»), y `eslint`/`tsc` por el texto de éxito.
- `report_checks(reports)`: lee las líneas `Comandos` (o `Commands`) de los informes de los ejecutores, con flechas `→` o `->`, y resume las comprobaciones de pruebas, lint y compilación (hasta 4). La última ejecución de cada tipo cuenta.
- `took(seconds)`: «Tardó 3 minutos.» para turnos de un minuto o más; cadena vacía si es menos.
- `waiting_summary(items, proposals, unseen)`: la frase de «Esperando a ti» (en inglés, «Waiting for you: …»; en español empieza por «Te esperan: …») más los turnos terminados sin ver y los trabajos en segundo plano.

**Trampas**

- Las frases pasan por `i18n.t` con la clave **en inglés**; la versión en español está en `server_es.txt` en formato `Inglés=>Español`. Una frase nueva sin esa línea se dice en inglés (ver la sección de textos del documento de desarrollo).
- `spoken.py` usa `from loro_api import i18n`, con el nombre absoluto del paquete, a diferencia del resto de módulos (que usan `from . import i18n`). Funciona porque el paquete se llama igual, pero es un caso aparte a tener en cuenta si el paquete cambia de nombre.
- La lectura de resultados de pruebas es heurística: un formato de salida que no conozca da «sin datos» (`None`) y la frase solo dice si salió con error o no.

#### 18.3 `routes/voice.py`: endpoints

Fichero de 162 líneas con **8 endpoints**.

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/health` | Respuesta fija `{status: ok, service: loro-api}`. Sin autenticación en el código de este archivo (la comprobación de acceso la hace el middleware; no revisado aquí). |
| GET | `/tts/voices` | Voces disponibles para el idioma en uso: locales (solo si el modelo está instalado y la biblioteca existe) y en línea. |
| POST | `/tts` | Lee un texto en voz alta. Devuelve MP3 (voz en línea) o WAV (local). |
| GET | `/speech` | Estado de la voz y del dictado: instalados, descargando, bytes recibidos, error. |
| POST | `/speech/models/{name}` | Inicia la descarga de `dictation` o `voice` en segundo plano. 409 si la biblioteca no está. |
| DELETE | `/speech/models/{name}` | Borra un modelo. 409 si se está descargando. |
| POST | `/speech/transcribe` | Recibe el WAV en el cuerpo de la petición y devuelve `{text}`. Límite de tamaño `MAX_CHAT_UPLOAD_BYTES`. |
| GET | `/files/{file_id}` | Descarga un archivo registrado (el que un agente adjuntó o el que sube `/workspace/attach`). |

**Flujo de `POST /tts`**

1. Quita de la frase cualquier secreto del proyecto o la clave de acceso (`VOZ-04`): el texto puede salir a Microsoft.
2. Si la voz no es local y el dueño permite las voces en línea (`allow_cloud_voice`, REV-013), pide el primer trozo a `edge_tts`. Si ese primer trozo falla, **cae a la voz local**. Si llega, responde en streaming.
3. Voz local: velocidad a partir de `rate` (`+10%` → ×1,1, entre 0,5 y 2), tono a partir de `pitch` (`+10Hz` → ×1,2, entre 0,7 y 1,4). Un semáforo (`tts_gate`) de **una** síntesis a la vez; si el cliente ya se fue (`is_disconnected`), responde 499 sin sintetizar.
4. Texto de más de 1800 caracteres: se corta.

**Trampas**

- Con la voz en línea activada, el texto **sale del ordenador** hacia Microsoft (límite de 1800 caracteres por petición).
- `POST /tts` con una voz local sin el modelo instalado responde **502** («no hay internet y la voz local no está descargada»), aunque el usuario tenga internet pero no haya activado la voz en línea.
- `GET /files/{file_id}` busca primero en el registro de descargas y después en la carpeta temporal de subidas (con prefijo). Una ruta registrada que ahora apunta a un archivo protegido responde 404.

### 19. Configuración inicial y diagnóstico

Agrupa dos cosas: las **páginas y ajustes del propio servidor** (permisos de macOS, motores, TLS, clave, registros) y la **ayuda paso a paso** que acompaña a las pantallas de configuración (`setup_help.py`). Las dos se sirven desde el servidor para que web y Android expliquen lo mismo.

```mermaid
flowchart LR
    W[Web /setup] --> S[routes/setup.py]
    A[Android Ajustes] --> S
    S --> CFG[(config.py<br/>cfg_mgr)]
    S --> AU[audit.py]
    S --> ENG[engine_setup<br/>detectar y probar motores]
    S --> TLS[tls / tailscale]
    S --> SH[setup_help.repository_help]
    MW[middleware.py] -. decide quién puede .-> S
```

#### 19.1 Quién puede qué (`middleware.py`)

El middleware aplica las reglas de acceso generales. Algunas rutas de `routes/setup.py` añaden comprobaciones propias, como la del modo proxy en `POST /api/setup/config`.

- `/devices`, `/pair/code`, `/audit` y `/api/setup/*` rechazan a los dispositivos que no son la clave maestra cuando la petición **no viene de la red local**, y las escrituras de `/api/setup/*` los rechazan **también** desde la red local.
- `/logs/config` y `/logs/clear` rechazan a los dispositivos que no son la clave maestra **fuera de la red local**. Los móviles emparejados pueden leer `/logs`.
- `/updates` y `/mcp/config` (escritura) rechazan a los no maestros **fuera de la red local**.
- Un dispositivo de **solo lectura** no puede hacer ninguna escritura (POST, PUT, PATCH, DELETE, salvo cerrar sesión), ni abrir WebSockets, ni usar `/terminal`, `/logs` o `/maintenance/diagnostics`.
- Algunas rutas comprueban además `is_direct_local_scope`: detectar un motor, cambiar motores, la terminal remota o las copias aisladas exigen estar **delante del ordenador**.

#### 19.2 `setup_help.py`: ayuda paso a paso

**Propósito:** pasos con texto y, cuando hace falta, el **comando que se ejecuta en el ordenador del servidor**. Sirve a las pantallas de configuración del repositorio de actualizaciones (sección 11).

- `classify_git_error(stderr)`: clasifica el error de Git en `auth`, `network`, `not_found`, `certificate` u `other`.
- `repository_help(repository, kind, system)`: según el problema:
  - `""`: no hay problema y no devuelve nada.
  - `empty`: el acceso funciona pero no hay versiones; enseña a publicarlas con etiquetas (`git tag server-v…`, `app-v…`).
  - `missing` o `invalid`: enseña a escribir la dirección del repositorio (con `git remote get-url origin`).
  - `network`, `not_found`, `certificate`: explicaciones y, en el caso de red, `git ls-remote --tags`.
  - Dirección SSH (`git@…`): crear una clave `ed25519`, copiarla al servidor de Git y probar con `ssh -T`.
  - Dirección HTTPS (por defecto): activar el almacén de credenciales según el sistema (`osxkeychain` en macOS, `manager` en Windows, `store` en Linux, con aviso de que guarda la clave sin cifrar), crear un token de acceso y consultar el repositorio una vez.

**Trampa de idiomas:** algunos textos de este archivo **no pasan por `i18n.t`** y se verían en español en cualquier idioma: «Servidor», «Vale https://servidor/usuario/Loro.git o git@servidor:usuario/Loro.git.» y «Prueba desde ese equipo». Contradice la regla de textos de la sección 7 del documento de desarrollo («ningún texto visible sin sus dos versiones»). Los comandos no se traducen, lo cual es esperado.

#### 19.3 `routes/setup.py`: endpoints

Fichero de 459 líneas. Tiene unas **treinta rutas** registradas, con varios alias. Se agrupan así.

**Páginas y archivos de la web** (`web_files`, REV-006): `/`, `/app` y `/chat` (chat), `/setup` y `/ui` (ajustes), `/welcome`, `/manifest.webmanifest`, `/sw.js`, `/icon-192.png` y `/icon-512.png`. Los archivos vienen de la carpeta `web/` del paquete. Si falta el archivo, 404.

**Estado y permisos de macOS**

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/setup/permissions` | Estado del servidor: sistema, nombre del equipo, carpeta de datos, configuración, arranque automático, TLS, dirección local, acceso a disco (`disk_access_ok`), volúmenes externos y acceso a la red local (`local_network_ok`). Cada comprobación tiene 1,5 s como máximo. |
| POST | `/api/setup/open-privacy?area=` | Abre en macOS el panel de privacidad (`all_files` o `local_network`). En otros sistemas responde `ok: false`. |
| POST | `/api/setup/onboarding-complete` | Marca como terminado el asistente de primera vez. |
| GET | `/api/setup/state` | Estado de configuración. La clave del dueño solo se devuelve a quien ya la tiene (sesión maestra o cabecera `Bearer`). A los demás les oculta la dirección del webhook. |

**Motores**

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/setup/engines` | Catálogo, ajustes y estado en vivo de cada motor. |
| POST | `/api/setup/engines/{engine_id}/detect` | Busca el ejecutable del motor y lo guarda. Solo desde el propio ordenador (403). |
| POST | `/api/setup/engines/{engine_id}/test` | Prueba el motor. |

**TLS, Tailscale y clave**

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/setup/tls-cert` | Descarga el certificado de Loro (`loro.crt`) para instalarlo en el dispositivo. 404 si no hay certificado activo. |
| GET | `/api/setup/tailscale` | Nombre de la red Tailscale del equipo, si lo hay. |
| POST | `/api/setup/tailscale/certificate` | Pide a Tailscale un certificado, lo pone como TLS «personalizado» y fija la dirección pública. 409 si falla. |
| POST | `/api/setup/token/regenerate` | Genera una clave nueva. Por defecto **expulsa a todos los dispositivos** y detiene las tareas programadas creadas por ellos (`disable_of(None)`); con `expel_devices: false` no lo hace. Cierra las conexiones abiertas. |

**Ajustes**

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/config` | Ajustes que un móvil emparejado puede leer: copias aisladas, idioma, forma de tratar los cambios (`approve` o `branch`) y tipos de archivo. |
| PUT | `/config` | Cambia esos mismos ajustes. Desactivar las copias aisladas solo desde el ordenador (403, REV-011). |
| POST | `/api/setup/config` | Ajustes completos del servidor (dirección, puerto, TLS, terminal remota, voz en línea, webhook…). Exige acceso directo desde el ordenador para enviar ajustes de motores o cambiar la terminal remota, la voz en línea o el modo proxy. Con el proxy activo, la clave maestra permite apagarlo a distancia si ese es el único ajuste enviado. Si cambia la dirección, el puerto o el TLS, **reinicia el servidor** 0,25 s después. Un webhook inválido responde 400. |
| GET | `/api/setup/secrets` | Solo los **nombres** de los secretos por proyecto. |
| POST | `/api/setup/secrets` | Guarda o borra un secreto de un proyecto abierto. Registra auditoría sin el valor. |

**Auditoría y registros**

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/audit` | Eventos de seguridad recientes, sin valores. Solo dueño fuera de la red local. |
| GET | `/api/setup/logs` y `/logs` | Líneas recientes, configuración de registros, estadísticas y si quien pregunta puede gestionarlos (`can_manage`). |
| PUT o POST | `/api/setup/logs/config` y `/logs/config` | Cambia la configuración de registros (solo dueño fuera de la red local). |
| POST | `/api/setup/logs/clear` y `/logs/clear` | Vacía los registros (solo dueño). |
| GET | `/api/setup/logs/download` y `/logs/download` | Descarga los registros como `loro-logs.txt`. |

**Arranque**

| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/api/setup/autostart` | Activa o desactiva el arranque automático con el sistema. Error 500 si el sistema lo rechaza. |
| POST | `/api/setup/restart` | Pide reiniciar el servidor. En modo sin ventana responde que hay que reiniciar a mano. |

**Trampas**

- `/api/setup/config` exige acceso directo al enviar `engines` y cuando cambia el valor de
  `allow_remote_terminal`, `allow_cloud_voice` o `behind_proxy`. Para apagar un proxy activo a distancia,
  la ruta comprueba que la petición esté autenticada como `master` y que el único ajuste sea `behind_proxy: false`.
- Cambiar el host a una dirección distinta de `127.0.0.1` activa HTTPS autofirmado **por defecto** si el modo TLS estaba apagado (SEG-03).
- `POST /api/setup/token/regenerate` sin cuerpo expulsa a todos los dispositivos. Quien quiera conservar a los emparejados debe enviar `expel_devices: false`.
- Cada registro tiene dos nombres, el de la web y el de la API (`/logs…` y `/api/setup/logs…`), y ambos llevan al mismo código.

### 20. Subagentes, copias y módulos sin capítulo propio

#### 20.1 `subagents.py`: subagentes de un turno

**Propósito:** un subagente es el ayudante que lanza un agente (la herramienta `Task`/`Agent` de Claude, `invoke_subagent` de Antigravity, `task` de OpenCode). Este módulo fija **un único contrato** para todos los motores, para que la web y Android dibujen lo mismo.

**Forma pública de un subagente** (un diccionario): `id`, `role` (lo que se le pidió), `type_name` (`general-purpose`, `Explore`…), `done`, `state` (`running`, `done` o `failed`), `started_at`, `ended_at`, `last_action` (`label`, `detail`, `tool_name`), `tool_count`, `tokens` (tokens nuevos: entrada, escritura de caché y salida), `report` y `report_truncated` (solo al terminar, recortado a **4000** caracteres). Los campos antiguos `detail` y `step_count` se mantienen por compatibilidad (`refresh_compat`).

**Clase `SubagentTracker(runtime)`**: estado en vivo de los subagentes de **un turno**, guardado en `runtime["subagents"]` y su actividad en `runtime["subagent_activity"]`.

- `start`, `action` (cuenta herramientas, guarda la última y su registro de actividad, máximo 60 líneas), `action_done`, `usage` (tokens por respuesta de la API, sin contar dos veces la misma respuesta), `said` (lo último que dijo, usado de respaldo como informe), `finish`, `due`, `close`.
- **Límite de frecuencia:** como mucho un evento por subagente cada **0,5 s**; el inicio y el final siempre se envían. Lo retenido sale por `due()` o al cerrar el turno (`close`), y lo que seguía en marcha al cerrar el turno termina como `failed` si el turno se cortó.
- El informe se toma en este orden: el que entregó el subagente, lo último que dijo, o el valor por defecto.

**Trampa:** un subagente que termina sin informe y sin texto deja el campo `report` vacío; los clientes deben tolerarlo.

#### 20.2 `routes/terminal.py`: terminal remota, consolas, vista previa y ejecución

Fichero de 202 líneas con **13 endpoints**. Casi todo exige que el dueño haya activado **la terminal remota** (`allow_remote_terminal`, se cambia desde el ordenador): si no, 403.

**Vista previa de la aplicación del proyecto** (ver 13.7)

| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/preview` | Crea un billete de 30 minutos para un puerto local. Rechaza el puerto de Loro (400), los puertos prohibidos (`DENIED_PORTS`, 400) y guarda el puerto en el historial del proyecto. Devuelve `path: /preview/<billete>/`. |
| GET | `/preview-ports?project=` | Puertos vistos antes en el proyecto. |
| GET | `/preview/{ticket}/{path}` | Sirve la aplicación del puerto. **Sin clave**: el billete es el único control (el middleware deja pasar `/preview/…`, `middleware.py:470`). Solo `GET`. 404 si el billete caducó o la terminal se apagó; 502 si el servicio no responde. |

**Perfiles de comandos** (guardados en el estado, por proyecto)

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/terminal/profiles?project=` | Comandos del proyecto: guardados, receta y detectados (`merged_project_actions`, sección 13.2). |
| POST | `/terminal/profiles` | Guarda un comando con nombre y confirmación. |
| DELETE | `/terminal/profiles?project=&name=` | Borra un comando guardado. |

**Consolas interactivas** (sección 13.8)

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/terminal/sessions?project=` | Consolas del proyecto y si el sistema admite PTY. |
| POST | `/terminal/sessions` | Abre una consola. 501 si el sistema no tiene PTY (Windows); 409 si ya hay demasiadas abiertas. |
| GET | `/terminal/sessions/{session_id}?cursor=` | Lee la salida desde un cursor. `reset: true` si el cursor es anterior al búfer. |
| POST | `/terminal/sessions/{session_id}/input` | Envía texto. Devuelve `at_prompt`: si iba al *prompt* de la shell o a un programa en marcha. |
| POST | `/terminal/sessions/{session_id}/resize` | Cambia el tamaño (filas y columnas). |
| DELETE | `/terminal/sessions/{session_id}` | Cierra la consola (SIGHUP y, después de 3 s, SIGKILL). |

**Ejecución de un comando suelto**

| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/terminal/exec` | Ejecuta un comando de shell **una vez** y exige un proyecto abierto. Devuelve 403 si la terminal remota está apagada y 400 si el comando está vacío. Cierra `stdin`. Tiempo máximo de 120 s (por defecto 30). Salida máxima de 40 000 caracteres (stdout) y 20 000 (stderr). Si expira, termina el grupo de procesos. El resultado de la ejecución va en HTTP 200 con `ok`, `returncode` y la salida. Los errores del sistema usan `returncode: -1`. |

**Trampas**

- El middleware rechaza con 403 a los dispositivos de solo lectura antes de llegar a `/terminal/exec` (sección 19.1). La ejecución usa los permisos del usuario del servidor.
- `/preview/{ticket}/…` no pide clave. Quien tenga un billete ve la aplicación de ese puerto durante 30 minutos. Por eso el billete es aleatorio y `DENIED_PORTS` bloquea servicios sensibles.
- `POST /terminal/exec` no devuelve error HTTP cuando el comando falla: hay que mirar `ok`.

#### 20.3 `routes/artifacts.py`: galería de artefactos

Fichero de 36 líneas, **2 endpoints**: `GET /artifacts?workdir=` (lista de artefactos del proyecto, con si el archivo sigue existiendo y su tamaño) y `DELETE /artifacts/{artifact_id}`. El borrado solo **quita de la lista**: el archivo se queda en el disco (sección 13.5).

#### 20.4 `routes/sandbox.py`: aplicar o descartar copias

Fichero de 48 líneas, **2 endpoints**. Las «copias» (o «borradores») son las copias de trabajo donde un turno cambia archivos antes de que el dueño los apruebe. Este archivo solo las **aplica** o las **descarta**; la gestión de las copias (`CopyStore`) está en `conversation_copies.py`, que no se ha leído en este capítulo.

| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/sandbox/{sandbox_id}/apply` | Lleva a la carpeta del proyecto lo que la conversación cambió en su copia. Si hay conflicto, **no toca nada** y responde 409 con el mensaje. Al aplicar, marca la conversación como vista y publica la actividad. |
| POST | `/sandbox/{sandbox_id}/discard` | Descarta la copia. |

Ambas comprueban antes (`idle_copy`) que la copia exista (404) y que ni el proyecto ni la conversación estén ocupados (409).

#### 20.5 `routes/maintenance.py`: novedades, almacenamiento y diagnóstico

Fichero de 69 líneas, **4 endpoints**.

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/news` | Novedades de la versión actual (`release_notes.latest`). |
| GET | `/maintenance/storage` | Espacio que ocupa cada categoría de datos de Loro (`maintenance.storage`). |
| POST | `/maintenance/clean` | Libera una categoría (`category`). Responde 409 si un agente está trabajando. No borra lo que espera en la cola de mensajes (adjuntos pendientes). Devuelve lo liberado. |
| GET | `/maintenance/diagnostics` | Informe de diagnóstico en texto: versión, ajustes principales, motores, almacenamiento y registros, con la clave ocultada. Se descarga como `loro-diagnostics.txt`. |

**Trampas**

- `/maintenance/clean` con `category: "logs"` exige ser el dueño o estar delante del ordenador (403). Para las demás categorías, el middleware **no** tiene una regla de dueño para `/maintenance/…`: un dispositivo emparejado con control total (no de solo lectura) puede limpiarlas desde fuera del ordenador. Un dispositivo de solo lectura sí queda bloqueado, porque la regla de solo lectura cubre todas las escrituras.
- `/maintenance/clean` cuenta el tamaño antes y después: si otro proceso escribe en esa categoría, el número de «liberado» puede ser engañoso.
- El diagnóstico incluye los registros. Solo se pasa como valor a ocultar la clave de acceso (`config.api_token`); los secretos por proyecto **no** se ocultan en el informe, así que si un registro los contiene, salen tal cual.

#### 20.6 Copias de trabajo y copias cifradas

No hay un módulo de «copias cifradas» en el servidor: la búsqueda de `cifr` y `encrypt` en `server/loro_api` no encuentra ninguno. Las copias de trabajo sí existen (`conversation_copies.py`, `turn_copies.py`, y la carpeta `data_dir/copies` que usan `/fs/image`, `/fs/artifact` y las rutas de Git para reconocer copias gestionadas). Su lógica no se ha leído en este capítulo. Lo que sí consta en los archivos leídos: el aislamiento por copia se decide en `scheduler` (`reserve_slot` con `isolate`) y la aplicación o el descarte, en `routes/sandbox.py`.

### 21. Lo que no quedó claro

Este capítulo se ha escrito leyendo el código. Estas son las partes que **no** se han comprobado o que quedan fuera del encargo, para que quien lo revise sepa dónde mirar.

1. **Módulos fuera de la lista** que aparecen en el código del capítulo y no se han leído: `team_talk.py` y `orchestrator/` (límites exactos de mensajes del equipo, p. ej. «5 por tarea»), `conversation_copies.py` y `turn_copies.py` (copias de trabajo), `task_store.py` (tablas que comparte con `ActivityStore`, ver 17.1), `engines.py` (`discover_projects`, `process_group_kwargs`), `context.py` (`workspace_root`, `ensure_registered_project`), `project_access.py` (salvo `workspace_call`), `server_shared.py` (`max_upload_bytes_for`, `ALLOWED_UPLOAD_EXTS`), `commands.py`, `one_shot.py`, `diff_limit.py`, `diffstat.py`, `turn_changes.py`, `executor_permissions.py`, `abandoned_runs.py`, `run_journal.py` y `prompt_queue.py`.
2. **`middleware.py`** solo se ha leído en las líneas que fijan los permisos de setup, registros, terminal y vista previa. No se ha revisado la autenticación completa.
3. **`builtin_skills/loro-para-agentes/SKILL.md`** (94 líneas) no se ha leído entero; su descripción en este capítulo se basa en su nombre y en el código que la instala.
4. **Pruebas** (`server/tests/`) no se han leído ni ejecutado. Este capítulo es documentación: no se ha cambiado código.
5. **`routes/sprint`** no existe en el repositorio; no hay nada que documentar.
6. **Tiempo de espera de `POST /git/generate-commit`:** el capítulo no comprueba cuánto tarda el motor en responder; `one_shot.ask_without_tools` se trata como caja negra.
7. **Servicio de vigilancia de tareas programadas:** la frecuencia de 30 s se toma de `server.py:340`; no se ha comprobado que el bucle se detenga limpiamente al apagar el servidor más allá de la cancelación de la tarea.
8. **Textos sin traducir** detectados en `setup_help.py` (sección 19.2). No se han corregido: el encargo es documentar, no cambiar código.
9. **Frases de `spoken.py`**: la forma en español de las frases (sección 18.2) no se ha verificado frase a frase contra `server_es.txt`.

**Hallazgos a revisar por el equipo** (no se han corregido, porque el encargo era documentar):

- `POST /git/commit` devuelve 200 aunque el `push` falle (sección 14.7).
- `POST /git/revert` borra un archivo sin seguimiento sin pasar por la papelera (sección 14.7).
- `POST /git/stash` no valida `action` contra una lista fija (sección 14.7).
- `server.py:211-212` abre el mismo `turn-activity.sqlite3` para `ActivityStore` y `TaskStore` (sección 17.1).
- `POST /terminal/exec` ejecuta cualquier comando de shell cuando la terminal remota está activa (sección 20.2).
- `/maintenance/clean` aplica la comprobación de dueño solo a `logs`; las demás categorías quedan abiertas a cualquier dispositivo con control total, desde fuera del ordenador (sección 20.5).
- Textos de `setup_help.py` sin `i18n.t` (sección 19.2).

Esta lista recoge lo que apareció al leer; no es un análisis de seguridad completo, que el encargo no pedía.



---

# 5. Cliente web: páginas, scripts, estilos, estado local y pruebas

> Capítulo técnico del cliente web de Loro (`server/loro_api/web`). Está escrito leyendo el código real a fecha de
> redacción (2026-12-14). Donde no se pudo comprobar algo, se dice expresamente en «Pendiente de verificar» o en
> «Trampas». No se describe el servidor: las rutas se citan tal como las llama el cliente; su implementación está en
> los capítulos 01 a 04.

### Índice

1. [Alcance y mapa](#1-alcance-y-mapa)
2. [Páginas y arranque](#2-páginas-y-arranque)
3. [Arquitectura: scripts clásicos y globales](#3-arquitectura-scripts-clásicos-y-globales)
4. [Orden de carga](#4-orden-de-carga)
5. [Estilos: Tailwind, daisyUI, variables `--lo-*` y temas](#5-estilos-tailwind-daisyui-variables---lo--y-temas)
6. [Inventario de archivos JS](#6-inventario-de-archivos-js)
7. [Red, sesión y tiempo real](#7-red-sesión-y-tiempo-real)
8. [El chat: `chat/01` a `chat/12`](#8-el-chat-chat01-a-chat12)
9. [Orquestador en la web: `LoroOrch`, `LoroOrchLive`](#9-orquestador-en-la-web-loroorch-loroorchlive)
10. [Vista de equipo y subagentes](#10-vista-de-equipo-y-subagentes)
11. [Conocimiento, skills, prompts, MCP, relevos y avisos](#11-conocimiento-skills-prompts-mcp-relevos-y-avisos)
12. [Proyecto](#12-proyecto)
13. [Terminal](#13-terminal)
14. [Voz y modo Live](#14-voz-y-modo-live)
15. [Ajustes (`setup.html`) y bienvenida (`welcome.html`)](#15-ajustes-setuphtml-y-bienvenida-welcomehtml)
16. [Componentes compartidos](#16-componentes-compartidos)
17. [Preferencias y almacenamiento local](#17-preferencias-y-almacenamiento-local)
18. [Internacionalización](#18-internacionalización)
19. [Pruebas del cliente web](#19-pruebas-del-cliente-web)
20. [Comprobar sintaxis y ejecutar sin Node](#20-comprobar-sintaxis-y-ejecutar-sin-node)
21. [Trampas conocidas](#21-trampas-conocidas)
22. [Pendiente de verificar y riesgos](#22-pendiente-de-verificar-y-riesgos)
23. [Comprobaciones realizadas en esta revisión](#23-comprobaciones-realizadas-en-esta-revisión)

---

### 1. Alcance y mapa

El cliente web es lo que el dueño ve en el navegador: la conversación con los agentes, el orquestador, el espacio de
trabajo del proyecto (explorador, editor, Git, terminal) y los ajustes. No tiene compilador ni framework: son páginas
HTML con **scripts clásicos** (sin `import` ni `type="module"`) que comparten globales entre sí.

```mermaid
flowchart LR
    subgraph Páginas
        C[chat.html<br/>la app]
        S[setup.html<br/>Ajustes]
        B[welcome.html<br/>Bienvenida]
    end
    subgraph Scripts
        G[static/*.js<br/>módulos de función]
        K[static/chat/01..12<br/>partes del chat]
    end
    subgraph Servidor
        API[REST /conversations, /git, /workspace…]
        WS[/ws/chat y /ws/terminal]
        SSE[SSE: /orchestrations/stream,<br/>/tasks/relays/…/stream]
    end
    C --> G
    C --> K
    S --> G
    B --> G
    K --> API
    G --> API
    K --> WS
    G --> SSE
```

Ubicación del código (relativa a `server/loro_api/web/`):

| Ruta | Contenido |
|---|---|
| `chat.html` (≈110 KB) | La página principal: CSS propio en `<style>`, marcado y los scripts en orden. |
| `setup.html` (≈54 KB) | Ajustes. Carga `static/setup-*.js`. |
| `welcome.html` (≈28 KB) | Primera ejecución (bienvenida y permisos). |
| `sw.js`, `manifest.webmanifest` | Service worker de la PWA y manifiesto de instalación. |
| `icon-192.png`, `icon-512.png` | Iconos de la app (generados por `scripts/brand_icons.py`; no se editan a mano). |
| `static/*.js` | 64 scripts clásicos de funciones (§6). |
| `static/chat/01..12-*.js` | 12 partes del chat, cargadas por `chat.html` (§8). |
| `static/*.css` | `theme.css`, `fonts.css`, `presentation.css`, `dialog.css`, `material-symbols.css`. |
| `static/vendor/` | Bibliotecas de terceros (§5.4). |
| `static/fonts/` | 13 tipografías `.ttf` y el icono de Material Symbols en `.woff2`. |
| `static/*.svg` | `loro-cabeza.svg` (icono de pestaña) y `loro-silueta.svg` (icono de máscara). |

No hay ningún script servido desde CDN: `test_web12_no_google_fonts.py` (WEB-12) vigila que las páginas no carguen
estilos ni fuentes de Google, y los iconos salen de `/static`.

### 2. Páginas y arranque

- **`chat.html`** es la app. Se abre en `/`. El `<html>` lleva `class="dark"` por defecto; `themes.js` y `presentation.js` aplican la paleta y el modo guardados. Después carga las bibliotecas y los scripts de la página.
- **`setup.html`** es la página de Ajustes. Sus secciones salen de una lista en `setup-core.js`: resumen, conexión,
  seguridad, motores, proyectos, chat, voz, apariencia, límites, MCP y diagnóstico. La navegación la hace
  `setup-nav.js` y la última línea de `setup-start.js` llama a `init()`.
- **`welcome.html`** es la primera ejecución: carga `engines-ui.js` (las tarjetas de motores) y llama a
  `/api/setup/state`, `/api/setup/config`, `/api/setup/permissions`, `/api/setup/pair-code` y
  `/api/setup/onboarding-complete`. No carga los `chat/*.js`.
- **`sw.js`** guarda solo el armazón de la app (`SHELL_URLS`: la raíz, el manifiesto, los iconos, `api.js` y `ws.js`).
  Las navegaciones que no son el armazón van directas a red. La versión de la caché es `loro-shell-v6`; subirla
  cambia la caché y `activate` borra las demás.

#### Sesión de la web

`api.js` cambia el token de un solo uso del enlace por una cookie HttpOnly (`POST /auth/session`). El token puede
venir en el fragmento de la URL (`#token=…`): `consumeHashToken()` lo lee, lo borra de la barra con `replaceState`
y devuelve la cadena. Si el servidor responde 401, `apiFetch` llama a `onUnauthorized`; en el chat eso abre el
diálogo de token (`askToken`) una sola vez mientras esté abierto.

### 3. Arquitectura: scripts clásicos y globales

Todo el cliente se escribe como **scripts clásicos**. Hay tres formas de exponer algo, y conviene reconocerlas porque
los tests las buscan:

1. **Global con nombre `Loro*` en `window`**, en un IIFE: `window.LoroApi = (() => { … return {…} })();`. Es la forma
   más común (p. ej. `LoroWs`, `LoroDialog`, `LoroI18n`, `LoroSafe`, `LoroOrch`, `LoroKnowledge`, `LoroThemes`).
2. **`const LoroX = (() => …)()`** a nivel de script. Como un `const` de script clásico también queda en el ámbito
   global compartido, pero no es una propiedad de `window`. Lo usan, entre otros, `LoroGit`, `LoroDiff`,
   `LoroWorkspace`, `LoroRepo`, `LoroTerminal`, `LoroPreview`, `LoroSchedules`, `LoroPalette` y `LoroCheckpoints`.
3. **Funciones y variables sueltas de `chat.html` y de `static/chat/*.js`**: `let activeWorkdir`, `function
   executePrompt(…)`, `messages`, `ws`, `isStreaming`… Son el estado global de la página. Las partes `chat/NN-*.js`
   no son módulos: son fragmentos del mismo ámbito que `chat.html`, y dependen unas de otras por nombre.

Dependencias entre módulos: los que pintan o llaman a la API usan **`apiFetch`** (una función global de la página
con el mismo nombre; ver §7), **`LoroI18n.t()`** para los textos (§18), **`LoroSafe.esc`** para escapar (§16) y
**`LoroDialog`** para preguntar o avisar (§16). Un script que se carga antes que sus dependencias falla al arrancar
con un `ReferenceError`; por eso el orden importa (§4).

**Globales escritos desde dos sitios** (trampa): `window.voxInboxCount` se asigna en `chat/04-server-status.js` y en
`chat/05-conversations.js`; `window.activeSafeMode` en `chat/03-run-events.js` y en `chat/12-console-folders-commands.js`;
`window.__mermaidInited` en `chat/08-messages.js` y en `presentation.js`. El último que se ejecuta gana. No se ha
comprobado si esa doble escritura es intencionada.

### 4. Orden de carga

Orden real en `chat.html` (de arriba abajo). Está en el orden del código: cada script puede usar lo de los anteriores.

```mermaid
flowchart TB
    A[legacy-storage.js<br/>migra claves voxnode_ a loro_] --> B[wheel-latch.js]
    B --> C[i18n.js]
    C --> D[mermaid, defer]
    D --> E[loading.js<br/>envuelve window.fetch]
    E --> F[themes.js · fonts.css · brand.js · presentation.js]
    F --> G[safe.js · rich-blocks.js · subagents.js · api.js · client-log.js · ws.js · engine-icons.js]
    G --> H[chat/01 → chat/12]
    H --> I[dialog.js · device-alert.js · tooltip.js · code-color.js · relay.js · knowledge.js · prompts.js · context-options.js · orchestrator.js · orchestrator-live.js · metrics.js · mcp.js · live.js]
    I --> J[xterm.js y addons · preview.js · templates.js · voice-input.js · image-editor.js · context-menu.js · artifacts.js · tools-tabs.js · chat-tabs.js]
    J --> K[recency.js · actions.js · command-palette.js]
    K --> L[schedules.js · terminal-view.js · terminal-screen.js · split.js · chat-split.js]
    L --> M[workspace.js · diff-view.js · git-workspace.js · pull-request.js · checkpoints.js · chat-states.js · repository.js · terminal-workspace.js]
```

Notas sobre el orden, tal como están en `chat.html`:

- `legacy-storage.js` va **primero de todo** para que las claves de versiones anteriores estén en su nombre nuevo antes
  de que nadie las lea (§17).
- `i18n.js` va antes que casi todo, porque la mayoría de los módulos llaman a `LoroI18n.t` al cargar (p. ej.
  `live.js`, `knowledge.js`, `metrics.js`). Su mensaje de `t` depende de la preferencia guardada (§18).
- `loading.js` va pronto porque **sustituye `window.fetch`** para mostrar la barra de carga (§7.3). Todo lo posterior
  que llame a `fetch` pasa por esa sustitución.
- `split.js` va antes que `chat-split.js` (que lo usa) y `LoroSplit.attach(...)` se llama en una línea inline justo
  después de `workspace.js` para el ancho de la lista de archivos del diff.
- `chat/01` a `chat/12` van **después** de `api.js` y `ws.js` (las llaman) y **antes** de `orchestrator.js` y
  `knowledge.js`, que a su vez se invocan desde el chat. Esto es una dependencia circular suave: los módulos se
  definen primero y se llaman en tiempo de ejecución.
- Las líneas inline de `chat.html` (en torno a las líneas 1383, 1410 y 1536) conectan módulos con la página:
  `LoroChatSplit.init({ workdir: () => activeWorkdir, … })` es un ejemplo.

Hay una **trampa de orden** importante: `chat-split.js` se carga después de `chat/*`, pero `chat/*` ya llama a
`LoroChatSplit` solo en tiempo de ejecución. Si se mueve, se rompe sin error de sintaxis.

### 5. Estilos: Tailwind, daisyUI, variables `--lo-*` y temas

#### 5.1 Capas

| Capa | Archivo | Qué pone |
|---|---|---|
| Base de Tailwind y componentes de daisyUI | `static/vendor/tailwind.css` | CSS **ya generado** (≈175 KB, minificado). El navegador no compila nada. |
| Fuente del CSS de Loro | `tools/tailwind-build/input.css` | Las capas `@tailwind base/components/utilities` y las reglas propias de Loro (tipografías, contorno de botones, mínimo táctil…). |
| Configuración | `tools/tailwind-build/tailwind.config.js` | Lee `web/*.html` y `web/static/**/*.js` (sin `vendor/`) para decidir qué clases generar. Tema oscuro por clase (`darkMode: 'class'`). |
| Dependencias | `tools/tailwind-build/package.json` | `tailwindcss` 3.4.17, `daisyui` ^4.12.24, `@tailwindcss/forms` y `@tailwindcss/container-queries`. |
| Generación | `scripts/build_tailwind.sh` | Instala con `npm ci` si falta `node_modules` y ejecuta `npm run build`, que escribe `static/vendor/tailwind.css` con `--minify`. |
| Variables de Loro | `static/theme.css` | Tokens `--lo-*` y la paleta por defecto, con los colores de daisyUI precalculados. |

Tras cambiar una clase de Tailwind en `web/*.html` o en `static/**/*.js`, hay que volver a ejecutar
`scripts/build_tailwind.sh`. **Si no se regenera, la clase no existe en el CSS** y el elemento se ve sin estilo, sin
error en consola.

#### 5.2 Variables `--lo-*`

Los colores de Loro son variables `--lo-*` en formato de **tripletas RGB** («138 180 248»), que se usan como
`rgb(var(--lo-primary))`. La cadena `--lo-` aparece 73 veces en `theme.css`, 123 en `chat.html` y 46 en `themes.js` (cuentas de texto, no de declaraciones).

**Dato a corregir:** el resumen de reglas del proyecto menciona tokens
`--vn-*` y `theme.css` con `html.light`. En el código actual **no hay ninguna variable `--vn-*`**; el prefijo vigente
es `--lo-*`. El `html.light` sí existe (ver §5.3).

Las variables de daisyUI (`--p`, `--b1`, `--bc`…) son distintas: daisyUI v4 las lee como **tripletas OKLCH**
(«76.61% 0.1083 259.79»). `theme.css` trae las de la paleta por defecto, bajo el selector `html:root` (que gana al
`:root` de daisyUI), y `themes.js` las **recalcula** desde la paleta activa al cambiarla.

#### 5.3 Temas y paletas

- `themes.js` (`window.LoroThemes`) define las paletas. Cada una tiene variante oscura y clara. Los ids son:
  `loro`, `dracula`, `one`, `nord`, `tokyo`, `catppuccin`, `gruvbox`, `solarized`, `rosepine`, `monokai`, `retro`.
  Su función `apply(themeId, light)` escribe las variables `--lo-*` y las de daisyUI en `document.documentElement`.
- El modo claro es la clase `html.light`. El modo oscuro es `class="dark"` en el `<html>` (el valor por defecto de
  `presentation.js` es `theme: 'dark'`).
- `presentation.js` (`window.LoroPresentation`, `const`) guarda las preferencias de apariencia en `localStorage` con
  la clave `loro_<nombre>` (p. ej. `loro_palette`, `loro_font`, `loro_brand`, `loro_chat_size`, `loro_chat_width`) y
  da el valor por defecto si falta. Aplica el tamaño de letra y la anchura del chat como variables CSS.
- `brand.js` (`window.LoroStyle`) reúne **tipografías, estilos y el icono del asistente**, con los mismos ids que la
  app Android. Las tipografías se nombran `'lo-<nombre>'` (`@font-face` en `fonts.css`). Los trazados del loro
  (`PARROT`) deben coincidir con los de Android y de la bandeja (regla del proyecto; lo vigila
  `test_c72f_parrot_icon.py`).
- `fonts.css` declara 13 tipografías locales en `static/fonts/`: Fira Code, Geologica, IBM Plex Mono, IBM Plex Sans,
  Inter, JetBrains Mono, Literata, Plus Jakarta Sans, Roboto Mono, Source Code Pro, Space Grotesk, Ubuntu y VT323.
  El icono Material Symbols es `material-symbols-outlined.woff2`, cargado por `material-symbols.css`.

#### 5.4 Bibliotecas de terceros (`static/vendor/`)

| Archivo | Uso | Cómo se carga |
|---|---|---|
| `tailwind.css` | CSS generado (§5.1). | `<link>` en `chat.html`, `setup.html` y `welcome.html`. |
| `mermaid-11.17.2.min.js` (≈3,5 MB) | Diagramas en las respuestas. | `<script defer>` en `chat.html`. |
| `highlight.js` (≈1,2 MB) | Colores de bloques de código. | Carga diferida desde `code-color.js` solo cuando aparece un bloque con lenguaje conocido. |
| `editor/codemirror.js`, `editor.css` | Editor de código del espacio de trabajo (CodeMirror). | `editor.css` en `chat.html`; `codemirror.js` se carga al abrir el primer archivo (§12.1). |
| `editor/editor.html` | Página del editor para la **app Android**; la web no la usa. | — |
| `xterm/` (`xterm.js`, `addon-fit`, `addon-search`, `addon-unicode11`, `xterm.css`, LICENSE) | Terminal. | Scripts en `chat.html`; ver §13. |
| `README.md` | Procedencia y licencias de cada biblioteca. | — |

#### 5.5 Reglas de estilo que vigilan los tests

- **Clases de Tailwind escritas enteras.** Nunca se arman con `${}` ni con partes: Tailwind 3 busca las clases como
  texto literal en las fuentes, así que una clase armada no entra en el CSS generado.
- **Controles = componentes de daisyUI** (`btn`, `input`, `select`, `toggle`, `tab`, `modal`…) con su forma nativa.
  Loro solo pone **color** (`--lo-*`) y **tipografía**. `input.css` no escribe geometría (tamaños, radios, sombras,
  márgenes), salvo el **mínimo táctil de 44 px** en `@media (pointer: coarse)`. `test_web_daisyui.py` lo vigila.
- **Densidad:** en barras y paneles se usa `btn-sm`.
- **Animación del botón:** `input.css` pone `--animation-btn: 0s` para quitar el «pop» de daisyUI, que temblaba al
  repintar el chat.

Las capturas para revisar el aspecto salen con `scripts/capturas_anchos.py`.

### 6. Inventario de archivos JS

Hay **76 scripts** en el cliente: 64 en `static/` y 12 en `static/chat/`. Las bibliotecas de `vendor/` no cuentan.
La tabla de este apartado cubre los 64 de `static/`; los 12 de `chat/` van en §8. Cada fila dice cómo se expone y
qué hace. Las áreas de los apartados siguientes amplían las filas que tienen más peso.

| Archivo | Global que exporta | Área | Qué hace |
|---|---|---|---|
| `legacy-storage.js` | (ninguno; IIFE) | Compatibilidad | Copia las claves `voxnode_*` a `loro_*` (§17). |
| `wheel-latch.js` | (ninguno) | Interfaz | Mantiene el scroll de la rueda en el panel donde empezó el gesto (§16.6). |
| `i18n.js` | `LoroI18n` | Idiomas | Diccionario `ES` y `t()`; traduce el marcado fijo (§18). |
| `loading.js` | `LoroLoading`; sustituye `window.fetch` | Red | Barra de carga y bloques de «cargando» (§7.3). |
| `themes.js` | `LoroThemes` | Estilos | Paletas y variables `--lo-*` y daisyUI (§5.3). |
| `brand.js` | `LoroStyle` | Estilos | Tipografías, estilos y el icono del asistente. |
| `presentation.js` | `LoroPresentation` (`const`) | Estilos | Preferencias de apariencia en `loro_*` (§5.3). |
| `safe.js` | `LoroSafe`; `voxHelp` | Seguridad | Escapado de texto y de atributos (§16.1). |
| `rich-blocks.js` | `LoroRich` | Chat | Bloques `loro-chart` y `loro-actions` de las respuestas (§8.6). |
| `subagents.js` | `LoroSubagents` | Chat | Chip «Subagentes · N», tarjeta de subagentes y grupos «N en paralelo» (§10). |
| `api.js` | `LoroApi` | Red | Sesión por cookie y `apiFetch` base (§7.1). |
| `client-log.js` | `LoroReport` | Diagnóstico | Envía errores del cliente a `/client/log` (§7.4). |
| `ws.js` | `LoroWs` | Tiempo real | Socket con reconexión y retroceso exponencial (§7.2). |
| `engine-icons.js` | `LoroEngineIcons` | Motores | Marcas SVG de los motores. |
| `engines-ui.js` | `LoroEngines` | Motores | Tarjetas de motores de Ajustes y de la bienvenida (§15). |
| `dialog.js` | `LoroDialog`, `LoroToast`, `LoroOwner` | Interfaz | Preguntar, confirmar y avisar (§16.2 y §16.3). |
| `device-alert.js` | (IIFE) | Seguridad | Aviso de un dispositivo recién emparejado (§16.5). |
| `tooltip.js` | (IIFE; `#lo-tooltip`) | Interfaz | Un solo tooltip para toda la página (§16.7). |
| `code-color.js` | (IIFE) | Chat | Carga diferida de `highlight.js` y colorea bloques de código. |
| `context-menu.js` | `LoroMenu` | Interfaz | Menú flotante único (⋮ y clic derecho) (§16.4). |
| `context-options.js` | `LoroContext` | Orquestación y chat | Qué añade Loro a cada turno y cómo recortarlo (`/context-options`). |
| `actions.js` | `LoroActions` | Atajos | Lista única de acciones y atajos (`Mod+K`, `Alt+…`). |
| `command-palette.js` | `LoroPalette` (`const`) | Interfaz | Cmd+K / Ctrl+K: acciones, proyectos, conversaciones y archivos. |
| `recency.js` | `LoroRecency` | Listas | «5m», «4h», «1d» y el orden de las listas. |
| `split.js` | `LoroSplit` | Interfaz | Separadores arrastrables («VoxSplit») (§16.8). |
| `chat-split.js` | `LoroChatSplit` | Chat | Segunda conversación en una columna (§8.9). |
| `chat-tabs.js` | `LoroTabs` | Chat | Pestañas de conversaciones abiertas (§8.10). |
| `chat-states.js` | (IIFE; solo con `?states=1`) | Pruebas visuales | Muestra estados de ejemplo con el renderizador real (§19). |
| `artifacts.js` | `LoroArtifacts` | Proyecto | Artefactos del proyecto para reabrir desde cualquier conversación (§12.3). |
| `image-editor.js` | `LoroImageEditor` (`const`) | Adjuntos | Recortar y dibujar sobre una captura antes de enviarla (§12.4). |
| `preview.js` | `LoroPreview` (`const`) | Proyecto | Navegador de vista previa con pestañas y tamaños (§12.5). |
| `templates.js` | `LoroTemplates` (`const`) | Prompts | Prompts con `{{variables}}` (§11.2). |
| `prompts.js` | `LoroPrompts` | Prompts | Biblioteca de prompts guardados (§11.2). |
| `knowledge.js` | `LoroKnowledge` | Conocimiento | Memorias, propuestas de skills, skills y MCP (§11.1). |
| `mcp.js` | `LoroMcp` | Herramientas | Qué herramientas `loro_*` reciben los agentes y las acciones del proyecto (§11.4). |
| `relay.js` | `LoroRelay` | Relevos | Seguir la conversación con otro motor (§11.5). |
| `metrics.js` | `LoroMetrics` | Estadísticas | Gráficas de uso por motor (`/metrics`) (§11.6). |
| `updates.js` | `LoroUpdates` | Ajustes | Versiones de servidor, Android y CLIs (`/updates`) (§15). |
| `schedules.js` | `LoroSchedules` (`const`) | Automatización | Tareas programadas (§11.7). |
| `live.js` | `LoroLive`, `openLiveModal`, `closeLiveModal`, `toggleLiveListening` | Voz | Modo Live: manos libres (§14). |
| `voice-input.js` | `LoroVoiceInput` | Voz | Dictado con Whisper del servidor (§14.1). |
| `orchestrator.js` | `LoroOrch` | Orquestador | Orquestación como un motor más del chat (§9). |
| `orchestrator-live.js` | `LoroOrchLive` | Orquestador | Pestaña «Worktree» y vista «Live» (§9.4). |
| `workspace.js` | `LoroWorkspace` (`const`) | Proyecto | Explorador, búsqueda y edición de archivos del proyecto (§12.1). |
| `diff-view.js` | `LoroDiff` (`const`) | Git | Partes cambiadas de cada línea y saltos entre fragmentos (§12.6). |
| `git-workspace.js` | `LoroGit` (`const`) | Git | Cambios del proyecto: estado, preparar, revertir (§12.6). |
| `pull-request.js` | `LoroPullRequest` (`const`) | Git | Pull request de la rama: comprobaciones, crear y fusionar (§12.6). |
| `repository.js` | `LoroRepo` (`const`) | Git | Pestaña «Repositorio»: ramas, historial y detalle (§12.6). |
| `checkpoints.js` | `LoroCheckpoints` (`const`) | Git | Puntos de retorno «Volver a antes de este turno» (§12.7). |
| `terminal-workspace.js` | `LoroTerminal` (`const`) | Terminal | Sesiones de terminal del proyecto (§13). |
| `terminal-screen.js` | `LoroTerminalScreen` (`const`) | Terminal | xterm.js con colores, enlaces y búsqueda (§13). |
| `terminal-view.js` | `LoroTerminalText` (`const`) | Terminal | Enlaces a archivos y tipos de línea (§13). |
| `tools-tabs.js` | `LoroToolsTabs` | Panel de herramientas | Contexto de sesión, tareas programadas y uso (§8.8). |
| `setup-core.js` | (globales de la página de Ajustes; sin `window.`) | Ajustes | Secciones, constantes y ayudas (§15). |
| `setup-nav.js` | `window.apiFetch` (respaldo) | Ajustes | Búsqueda en Ajustes y navegación por secciones (§15). |
| `setup-overview.js` | (Ajustes) | Ajustes | Resumen, cuotas, proyectos y conexión (§15). |
| `setup-appearance.js` | (Ajustes) | Ajustes | Apariencia, presentación y avisos del navegador (§15). |
| `setup-permissions.js` | (Ajustes) | Ajustes | Permisos de macOS (§15). |
| `setup-diagnostics.js` | (Ajustes) | Ajustes | Diagnóstico, RAM y CPU, registros (§15). |
| `setup-voice.js` | (Ajustes) | Ajustes | Voz del navegador y modelos de voz del servidor (§15). |
| `setup-state.js` | (Ajustes) | Ajustes | Estado de la página y eventos de conexión y opciones (§15). |
| `setup-security.js` | (Ajustes) | Ajustes | Compartir, dispositivos, códigos, secretos, token y arranque (§15). |
| `setup-maintenance.js` | (Ajustes) | Ajustes | Almacenamiento, registros, reinicio y voz (§15). |
| `setup-start.js` | (Ajustes) | Ajustes | Arranque: llama a `init()` cuando todo está cargado (§15). |

Los `setup-*.js` son fragmentos de la página de Ajustes: no usan `window.` para sus funciones, que comparten el
ámbito de `setup.html`. Su cabecera dice que son «scripts clásicos que comparten globales con los demás `setup-*.js`,
cargados en orden desde `setup.html`».

Pendiente de verificar en detalle: el contenido de `setup-overview.js`, `setup-security.js` y `setup-state.js`
solo se revisó por su cabecera y sus llamadas a la API (§7.1 y §15); no se leyó cada función.

---

### 7. Red, sesión y tiempo real

#### 7.1 `api.js` (`LoroApi`) y `apiFetch`

- `exchangeSessionCookie(token)` → `POST /auth/session` con `{ token }`. Así el token de un solo uso se cambia por una
  cookie HttpOnly y no queda en `localStorage`.
- `hasActiveSession()` → `/engines` con la cookie: si responde, hay sesión.
- `consumeHashToken()` → lee `#token=…`, decodifica y borra el fragmento de la URL.
- `apiFetch(path, apiToken, opts, onUnauthorized)` añade `Authorization: Bearer` si hay token y `credentials: 'same-origin'`.
  Ante un 401 llama a `onUnauthorized` y lanza «Token no válido (401)».

Hay **dos `apiFetch`** en el chat y uno de respaldo:

| Dónde | Qué hace |
|---|---|
| `chat/02-voice-token-socket.js` (función interna) | Delega en `LoroApi.apiFetch` con el token de la página; si no existe `LoroApi`, hace `fetch` directo y en 401 llama a `sessionLost()`. |
| `setup-nav.js` | Define `window.apiFetch` **solo si no existe** (`window.apiFetch || …`): un `fetch` simple para Ajustes. |
| `api.js` | El `apiFetch` base que usan las dos anteriores. |

Casi todos los módulos llaman a `apiFetch(path, opts)` con la forma de `chat/02`, así que dependen de que esa
función esté en el ámbito global de la página. Los módulos que se usan fuera del chat (`dialog.js`, `live.js`…)
llaman a `fetch` directamente o a `LoroApi`.

#### 7.2 `ws.js` (`LoroWs`) y los sockets

`createReconnectingSocket({ getUrl, onOpen, onClose, onMessage, baseDelayMs = 1500, maxDelayMs = 15000 })` devuelve
`{ connect, forceReconnect, check, close, getSocket }`:

- **Retroceso exponencial** entre `baseDelayMs` y `maxDelayMs` tras cada cierre.
- **`check()`** envía un `{ type: 'ping' }` y espera cualquier respuesta. Se usa al volver a la pestaña
  (`visibilitychange`) para no esperar al retroceso.
- **`forceReconnect()`** se llama al evento `online` del navegador.
- `getUrl()` se evalúa en cada conexión; si devuelve cadena vacía, no conecta (así se espera a la sesión).

Sockets que usa la web:

| Socket | Quién lo abre | Qué manda / recibe |
|---|---|---|
| `wss?://<host>/ws/chat` | `chat/02` (con `LoroWs`; si no existe, `new WebSocket` y reintento a los 2,5 s) y `chat-split.js` | Envía `chat` (un turno), `cancel`, `ping`. Recibe los eventos de §8.3. |
| `/ws/terminal` | `chat/12-console-folders-commands.js` (consola del chat) | Envía `exec` con `command` y `workdir`. |

Al abrir `/ws/chat`, `chat/02` hace en orden: `resumeAfterReconnect(sock)`, `flushOutbox()` (§8.13), `renderQueue()`,
`flushQueue()` y `refreshAfterActivity()`, porque lo que cambió mientras el socket estaba caído nadie lo anunció.

#### 7.3 `loading.js` (`LoroLoading`)

Sustituye `window.fetch` por una versión que cuenta las peticiones en curso y muestra una barra fina arriba tras
250 ms (`SHOW_AFTER_MS`). **No cuentan** las que casan con esta lista (`QUIET`): `/status`, `/health`,
`/chat/stream`, `/orchestrations/stream`, `/terminal/sessions/{id}`, `/tts`, `/auth/session`, `/conversations`,
`/workspace/revision` y `/speech`, porque son sondeos de fondo que mantendrían la barra siempre encendida.

`LoroLoading.block(text)` pinta un texto de carga en áreas que aún están vacías.

Consecuencia: cualquier `fetch` que se llame con una ruta nueva pasa por esta sustitución. Si una ruta de sondeo
falta en `QUIET`, la barra no se apagará entre sondeos.

#### 7.4 `client-log.js` (`LoroReport`)

`LoroReport.report(area, message)` envía `/client/log` (sin esperar respuesta) con un máximo de **40 avisos por
carga de página**. Sirve para que las pruebas manuales dejen rastro en el registro del servidor. Nunca lanza
excepciones.

#### 7.5 Lo que se sondea y lo que llega por socket

El cliente tiene **varios temporizadores**. La regla de `REV-069` (`test_web_polling.py`) es que la página pide
datos al servidor cuando el socket anuncia un cambio, y no con temporizadores cortos. Los temporizadores que quedan:

| Temporizador | Dónde | Período |
|---|---|---|
| Sondeo del turno activo (`pollActiveRun`) | `chat/05` | 1,5 s mientras hay un turno en curso |
| Sincronización de la conversación (`syncActiveChat`) | `chat/05` | `FALLBACK_REFRESH_MS` (respaldo) |
| Contador de pendientes (`refreshInboxBadge`) | `chat/04` | 60 s (respaldo) |
| Recordar el chat abierto (`rememberMyChat`) | `chat/03` | 1,5 s |
| Cronómetros de los pasos (`data-elapsed-from`) | `chat/09` | 1 s |
| Aviso de dispositivo nuevo (`check`) | `device-alert.js` | 15 s (`POLL_MS`) |
| Comprobación del disco del editor (`checkDisk`) | `workspace.js` | 3 s, solo con archivo abierto |
| Sonda de tareas en marcha (`drawRunning`) | `orchestrator.js` | 1 s |
| Cronómetro de tareas (`tick`) | `orchestrator.js` | 1 s |
| Frases de espera del modo Live | `live.js` | cada pocos segundos mientras no hay respuesta |

Pendiente de verificar: el periodo exacto de `FALLBACK_REFRESH_MS` (no se buscó su valor).

### 8. El chat: `chat/01` a `chat/12`

Las doce partes son **un solo ámbito** de `chat.html`. Su cabecera es la misma en todas: «Classic script: it shares the
page's globals with the other parts, loaded in order (tarea 19)». Están numeradas por orden de lectura, no por
dependencias de ejecución: `chat/02` define funciones que `chat/03` llama, y al revés.

#### 8.0 Flujo de un turno

```mermaid
sequenceDiagram
    participant U as Dueño
    participant C as chat/06 · executePrompt
    participant WS as /ws/chat
    participant R as chat/03 · handleWsEvent
    participant M as chat/08 · renderMessages
    U->>C: escribe y envía
    C->>M: añade mensaje del usuario y «Pensando…»
    C->>WS: { type: 'chat', prompt, client_message_id, engine, workdir, conversation_id, image_ids }
    WS-->>R: accepted (mismo client_message_id)
    WS-->>R: init, status, activity, delta…
    R->>M: actualiza el mensaje en curso
    WS-->>R: done | error | cancelled
    R->>M: cierra el turno (turnOutcome, errorKind)
```

Detalles del envío (`chat/06`):

- `executePrompt(prompt, atts)` reinicia `runSeqShown = 0`, crea un `shownStream` (id del envío), añade dos mensajes
  (usuario y asistente en streaming) y **si el orquestador está activo** llama a `LoroOrch.execute(…)` y termina
  (§9). Si no, registra el envío en `sentTurns` (máximo 40) y manda el `chat` por el socket.
- `unackedSend` guarda el último envío hasta recibir `accepted` (o `done`, `error`, `cancelled`). Si el socket se cae
  antes, el envío se reintenta.
- `transportReady()` decide si se puede enviar; si no, `sendOrQueue` lo deja en la cola.

#### 8.1 `01-preferences.js` — preferencias de interfaz

- Preferencias **por dispositivo** (`getUiPreference(key, default)` / `setUiPreference`) y **por proyecto**
  (`getProjectPreference` / `setProjectPreference`, con la clave del proyecto). Ambas usan `localStorage` (§17).
- `toggleTheme()` cambia entre claro y oscuro (`html.light`); `activityDetail` y `activityExpandedByDefault` deciden
  cuánto se muestra de la actividad de cada respuesta.
- `syncVisualViewport()` mide el área visible en móviles, para que el teclado no tape el compositor.
- Al cargar, cierra con clic fuera los `<dialog closedby="any">` si el navegador no admite `closedby` (fallback).

#### 8.2 `02-voice-token-socket.js` — cola guardada, voz, token y socket

- **Cola:** `storedQueue()` lee `loro_queue` (`localStorage`). El servidor guarda y envía la cola (`serverQueue`);
  `queuedPrompts` solo guarda lo que el servidor no tiene (mensajes escritos sin conexión y los del orquestador). Lo
  que sobrevive a una recarga **espera** a que el dueño actúe: nunca sale solo.
- **Voz de salida:** `speakText`, `fetchSpeech` (`/tts`), `sentencesOf` (divide en frases), `stopLiveAudio`,
  `toggleAutoTts` (`loro_auto_tts`).
- **Token:** `ensureToken`, `askToken` y `submitTokenModal` gestionan el diálogo de token; `sessionLost()` marca la
  sesión como caducada (un solo diálogo a la vez).
  Tras perderla, `watchForSession()` comprueba en silencio cada 15 s, al volver a la pestaña y al cerrar el diálogo sin clave
  (`recoverSession()` → `hasActiveSession()`); si la cookie vuelve a valer, reconecta el socket, recarga el contexto y
  vacía la bandeja de salida (`flushOutbox()`), con lo que los mensajes en cola salen sin forzarlos.
- **Socket:** `connectWs()` (§7.2), `wsIsOpen()`.

#### 8.3 `03-run-events.js` — eventos de ejecución

`handleWsEvent(ev)` es el **despachador** de todo lo que llega por `/ws/chat`. Tipos que atiende, en el orden en que
aparecen en el código:

| Evento (`type`) | Qué hace |
|---|---|
| `accepted` | Confirma el envío si `client_message_id` coincide con `shownStream`; si `duplicate`, sigue el turno con `replayActiveRun()`. |
| `queue`, `queue_started` | Actualiza `serverQueue` y pinta la cola (§8.13). |
| `activity` | Pasos de la actividad; reenviado en cada `/conversations/{id}/messages`. |
| `orchestration_update`, `orchestration_live`, `team` | Cambios del orquestador y del equipo (§9, §10). |
| `owner_notice` | Aviso al dueño (p. ej. motor sin cuota), para cualquier chat abierto. |
| `init`, `status`, `retrying`, `checklist` | Arranque del turno, estado, reintentos y lista de tareas. |
| `question`, `permission_request`, `permission_resolved` | Preguntas del agente y permisos (§8.7 y §8.13). |
| `progress_voice` | Frase corta de progreso para voz. |
| `subagent` | Subagentes (§10). |
| `artifact` | Artefacto nombrado por el agente (§12.3). |
| `delta` | Texto que llega en trozos. |
| `done`, `error`, `cancelled` | Cierran el turno: `turnOutcome` (`cancelled`, `quota`, `error`), `errorKind` y, si hay cuota agotada, `LoroRelay.offerAfterQuota(ev)` (§11.5). |

Puntos finos:

- `error_kind === 'busy'` con `stream_id` se descarta si el envío fue rechazado (`refusedSend`).
- Un `done` con `sandbox` sin rama abre el ofrecimiento de revisión de cambios (`offerChangesReview`, §8.11).
- `replayActiveRun()` rehace la respuesta en curso desde el **primer** evento tras una caída (CONV-05), sin
  duplicar ni perder trozos.
- `retryStatus` muestra la espera de un reintento del servidor.

Los globales que escribe esta parte (`activeSafeMode`, `voxEngineNames`, `voxNewsChecked`, `voxResumedChat`,
`voxInboxCount`, `voxPendingProposals`) están en §3.

#### 8.4 `04-server-status.js` — conexión, motores y cuota

- **Conexión:** `setConnectionStatus(text, tone)` pinta el estado. `BRIEF_DISCONNECT_MS = 3000`: una caída breve no
  muestra nada; pasado ese tiempo el icono se vuelve ámbar y aparece un aviso con «Reintentar»
  (`watchConnection`, `retryConnection`, `showConnectionHelp`). El umbral aún está por decidir con el dueño (comentario del código).
- **Tarjeta del servidor:** `paintServerStatus`, `updateServerCard`, `openServerAppearanceDialog` (nombre e icono del
  servidor, `loro_server_name`, `loro_server_icon`).
- **Insignias:** `refreshInboxBadge` y `updatePendingProposalsBadge` (insignias de pendientes; el dato lo da el servidor).
- **Motores:** `renderEngineSwitcher`, `selectEngine(eid, …)` (cambia de motor; si el orquestador estaba abierto lo
  deja), `engineState`, `statusMark`, `enterOrchestrator` (chip del orquestador).
- **Cuota:** `loadUsageSummary` (`/usage?engine=…`), `drawQuotaRing`, `quotaTone`, `quotaResetLabel`,
  `syncComposerQuota`, `applyCountedQuota`. Las cifras vienen del servidor; el cliente solo las pinta.
- **Barra lateral:** `renderProjectsSection`, `renderEnginesSection`, `loadConversations`
  (`/conversations?limit=40`, o `/conversations/search?q=…&limit=30` al buscar), `renderSidebarLists`
  (con su versión inmediata `renderSidebarListsNow`).

#### 8.5 `05-conversations.js` — lista, apertura y seguimiento

- **Agrupación:** por proyecto (`group_by_project`) con secciones plegables (`collapsed_groups`); hijos de una conversación
  (`toggleConversationChildren`, `openConversationChild`); archivadas (`toggleArchivedList`).
- **Apertura:** `openConversation(cid)` pide `/conversations/{id}/messages?limit=60&engine=…`. Recuerda por conversación
  dónde se quedó el lector (`readConversationViews` / `saveConversationView` / `resumeConversationView`).
- **Turno en curso:** `attachToActiveRun` y `pollActiveRun` (cada 1,5 s) miran `/status?conversation_id=…`
  si hay un `active_run`; `offerToFollowRun` avisa si hay un turno que seguir. `refreshAfterActivity` decide qué repintar.
- **Orquestación desde la lista:** `openOrchestration`, `orchestrationTurnMoved`, `teamChanged`, `syncActiveChat`.
- **Acciones:** `newConversation`, `renameConversation`, `editConversationNotes`, `summariseConversation`,
  `regenerateTitle`, `resolveSandbox`, `patchConversation`. Los menús los arma `conversationItems(cid)` y
  `headerMoreItems()`.
- `openInbox` y `statusPath` llevan al buzón de pendientes.

#### 8.6 `08-messages.js` y `rich-blocks.js` — render de mensajes

- `renderMessages(autoScroll)` pinta la lista. Lleva el «Ir al final» (`jump-end`, con los mensajes que llegaron mientras
  el lector estaba arriba: UX-7).
- **Diagramas:** `renderMermaidBlocks` dibuja los bloques `mermaid` con la biblioteca cargada en `chat.html`.
- **Artefactos:** `openArtifactModal`. Las rutas de archivo del agente se abren con `/fs/artifact?path=…`.
- **Preguntas del agente:** `pendingQuestions`, `pickQuestionOption`, `sendQuestionAnswers`, `replyToQuestion`,
  `renderReplyTo`, `sendQuickReply`. Las respuestas se envían como texto normal.
- **Reintentos:** `retryPromptFrom`, `retryAssistantMsg`, `retryAssistantWithModel`, `errorCardHtml`, `copyErrorDetail`.
- **Respuestas sugeridas:** `suggestedReplies`, `useSuggestedReply` (`suggested_replies`).
- **Cambios del turno:** `loadTurnChanges`, `diffOfFile`, `toggleTurnDiff`: lista de archivos tocados en la respuesta con su diferencia.
- **Pasos:** `toggleSteps`, `stepBlock`, `stepMark`, `showFullStep`, `eventLinesHtml`, `taskStatusChip`. Un paso en curso
  lleva un círculo girando, uno terminado un check verde y uno fallido una marca roja (regla del proyecto).
- `messageParrotState` y `steadyPose` eligen la postura del loro del avatar según el turno (`test_web_parrot_states.py`, C-73).

`rich-blocks.js` (`LoroRich`) dibuja los bloques ```` ```loro-chart ```` y ```` ```loro-actions ````. Recibe el código, la
lengua y una función de traducción, y devuelve HTML o `null` si el bloque no es válido (entonces se muestra como
código normal). Nunca ejecuta nada del agente ni inserta su HTML: cada texto pasa por `LoroSafe.esc` y los números
se comprueban con `isFinite`. Lo prueba `test_web_rich_blocks.py` ejecutándolo con node.

#### 8.7 `09-message-format.js` — formato, tiempos y modelos

- `formatDuration(seconds)`, `messageTime`, `stepClock`, `withStepTime`. Un `setInterval` de 1 s actualiza los elementos con
  `data-elapsed-from`.
- `formatStepEvent(rawTitle, rawDetail, label, icon)`: el servidor manda `label` e `icon` (una sola lista para web y
  Android); la tabla local es solo respaldo.
- `formatSimpleMd`: el Markdown de las respuestas (el de `test_web_markdown.py`, que lo ejecuta con JavaScriptCore).
- `withoutInternalBlocks` quita los bloques internos de Loro antes de mostrar un texto (regla del proyecto).
- Copiar: `copyMsg`, `copyCodeBlock`, `copyPlain` (en `chat/06`). Leer en voz alta: `speakMsg`.
- **Selectores del compositor:** `openModelModal`, `selectBaseModel`, `selectEffort`, `selectEffortVariant`, `selectMode`.
- **Dictado y órdenes de voz:** `initSpeechRecognition`, `toggleDictation`, `handleVoiceCommand`, `sayWhatIsWaiting`.
- `syncToolsLayout` y `toggleToolsExpanded` ajustan el panel de herramientas a la anchura del chat.

#### 8.8 `10-tools-panel.js` y `tools-tabs.js` — panel de herramientas

- `applyProjectPanel()`: cada proyecto recuerda la anchura (`rp_width`) y la pestaña que tenía.
- Pestañas (`switchRightTab`, `openTool`, `setTabBadge`): archivos, cambios, orquestación y las que se abren desde
  el menú. `openFileInRightPanel` abre un archivo de texto (`isTextPreviewableName`).
- Cambios: `loadRightDiff`, `setDiffSource`, `setSessionScope` (sesión o todo el proyecto), `applyDiffWrap`,
  `toggleDiffSplit`, `returnToDiffFiles`, `refreshDiffSoon`.
- `showOrchestrationSettings` abre los ajustes del orquestador (§9).
- `tools-tabs.js` (`LoroToolsTabs`) pinta las pestañas que antes eran diálogos (ESC-15): contexto de la sesión,
  tareas programadas y uso. Guarda el último `gauge` de cada conversación (`noteGauge`) para mostrar la ventana de contexto.

#### 8.9 `chat-split.js` — segunda conversación

`LoroChatSplit` abre una **segunda columna** con su propia conversación, en pantallas anchas. Es un chat ligero e
independiente: **su propio socket** (`LoroWs.createReconnectingSocket`), sus propios mensajes, compositor y cola.
Los eventos se separan por `stream id` y por conversación. «Hacer principal» intercambia las dos conversaciones.
Ambas columnas usan el motor de la página (el servidor tiene un solo motor de sesión). Guarda su estado con
`loro_chat_split@<proyecto>` y `loro_chat_split_width@…`. Recibe de la página `workdir`, `api` y otros datos mediante
`LoroChatSplit.init({…})` en `chat.html`. Su lógica pura (qué evento es suyo, intercambio, estado recordado) la prueba
`test_web_chat_split.py`.

#### 8.10 `chat-tabs.js` — pestañas de conversación

`LoroTabs` muestra las conversaciones abiertas del proyecto (hasta **12**, `MAX_TABS`) como pestañas bajo la cabecera.
Una pestaña solo recuerda qué conversación es; la página muestra una a la vez. Se reordenan arrastrando
(`test_web_chat_tabs_order.py`, CAP-19). Recibe de la página `active()`, `workdir()`, `engine()`, `title(id)`,
`state(id)` y `open(id, engine)`.

#### 8.11 `11-diffs-git.js` — revisión, cambios de sesión y Git del chat

- **Comentarios de revisión (COD-01):** `onReviewLineClick`, `renderReviewBar`, `renderReviewNotes`,
  `sendReviewComments`. Los comentarios van ligados al proyecto y a la conversación (`reviewScopeNow`,
  `dropForeignReview`): no se mezclan entre proyectos.
- **Cambios de la sesión:** `acceptSessionDiff`, `rejectSessionDiff` (aprobar o descartar lo que tocó el agente).
- **Git desde el chat:** `openAiCommitBox`, `generateAiCommitMessage` (`/git/generate-commit`),
  `submitGitCommit` (`/git/commit`), `runGitPush` (`/git/push`), `runGitRevert` (`/git/revert`).
  El texto de Git se muestra en inglés (`fetch`, `pull`, `push`, `stash`).
- **Consola:** `submitConsoleInput`, `clearConsole`.
- `offerCompaction`, `runCompaction`, `hideCompaction`: ofrece compactar la conversación cuando se llena.
- `offerChangesReview` ofrece revisar los cambios al terminar un turno con sandbox.
- `orchestrationUpdated(ev)` procesa `orchestration_update`.

#### 8.12 `12-console-folders-commands.js` — consola, carpetas, comandos y arranque

Es la parte más grande (≈900 líneas). Agrupa:

- **Notificaciones del sistema** (`maybeNotifyDone`): solo si la página no está a la vista; se cierran al volver.
- **Consola de terminal del chat:** `ensureTermWs` abre `/ws/terminal` y `runConsoleCommand` manda `exec`.
- **Importar y carpetas:** `openImportModal`, `importDesktopConv` (`/conversations/desktop?limit=30`,
  `/conversations/import`), `openFolderPicker`, `browseFolder` (`/fs/browse`), `newProjectFolder`,
  `confirmFolderSelection` (`/projects/add`).
- **Comandos de barra** (`/…`): `refreshSlashCommands`, `runLocalSlashCommand`, `toggleSlashTrigger`,
  `applyComposerSuggest`, `suggestItems`, `highlightSuggest`. Los comandos que no son locales van al servidor.
- **Menú de adjuntos:** `toggleAttachMenu`, `closeAttachMenu`.
- **Plantillas en el compositor:** `insertTemplate` (§11.2).
- **Historial de envíos:** `sentPromptsNewestFirst`, `recallPrompt` (flecha arriba).
- **Borradores por conversación:** `saveDraftForConversation`, `restoreDraftForConversation`, `clearDraftForConversation`,
  clave `_draftKey`.
- **Permisos:** `respondPermission` (`/chat/permission`).
- **Modo seguro:** `toggleSafeMode`, `updateSafeModeBtn` (`activeSafeMode`).
- **Búsqueda en el chat:** `toggleChatSearch`, `runChatSearch`, `stepChatSearch`, `_highlightChatMatch`.
- **Exportar:** `exportChatMarkdown`.
- **PWA:** `installPwaApp` (el aviso de instalación de `manifest.webmanifest`).
- **Acciones plegadas en móvil:** `foldedActionItems`, `openMobileActionsSheet`.
- `editAndResendPrompt`: reenvía un mensaje editado.

#### 8.13 `06-composer.js` y `07-queue-images.js` — compositor, envío, cola e imágenes

**Compositor (06):**

- Menús del encabezado (`openHeaderMore`) y de cada conversación (`openConversationMenu`), con `LoroMenu` (§16.4).
- Ajustes de sesión (`updateSession`) y `explainTokens` (el detalle de tokens de la respuesta).
- **Adjuntos:** `pickFiles`, `uploadSelectedFiles` (`/upload`), `renderAttachments`, `editAttachment` (abre el editor
  de imágenes, §12.4), `removeAttachment`. Las imágenes van por `image_ids`.
- **Enviar o encolar:** `sendOrQueue()` envía si `transportReady()` y no hay turno; si no, encola.
- **Cola del servidor:** `/queue`, `/queue/{id}/now` (enviar ya), `/queue/resume`,
  `editQueued`, `removeQueued`, `toggleQueuedPause`, `clearQueue`, `flushQueue`, `resumeQueue`.
- **Cola en el navegador:** `flushOutbox()` (`/queue`) manda lo que el servidor aún no tiene. `queuedChat` y
  `showQueuedTurn` muestran de qué chat es cada elemento.
- `queueWhatWasRefused`, `giveBackPrompt`, `sendInCopy`, `continueQueuedInCopy`: si el envío se rechaza, el texto
  vuelve al compositor o se envía a una copia (`/conversations/branch`).
- `offerAfterReadOnly`: ofrece continuar en otra copia cuando el proyecto está en solo lectura.
- `leaveRunningChat`: avisa al cambiar de conversación con un turno en curso.

**Cola, interrupciones e imágenes (07):**

- `sendQueuedNow(item)` envía un elemento de la cola si la conversación es la activa, no hay turno y el transporte está listo.
- `interruptAndSend`: cancela (`/chat/cancel?…` o `cancel` por socket) y envía el nuevo mensaje **al confirmar el
  servidor** (`cancelled`), no con un retardo fijo (CONV-15). Si no llega confirmación, se envía con un límite corto.
- `confirmStopOrchestration`: detener un orquestador antes de mandar.
- `renderQueue`, `toggleQueueFold` (`loro_queue_folded`), `queueWaitText`.
- `updateButtons()` deja los botones según estado: enviar, detener, cola.
- **Imágenes:** `getAttUrl`, `isImagePath`, `openServerImage` (`/fs/image?…`), `openImageLightbox`. Las imágenes de
  `/tmp` también se admiten (regla del proyecto).
- **Citas:** `quoteReply`, `renderQuote`, `selectedMessageText`, `appendPromptContext`.
- **Ramas:** `branchFrom` crea una conversación nueva desde un mensaje (`/conversations/branch`).
- **Pasos y permisos:** `stepState`, `renderRunBar` (barra sobre la entrada: solo sale cuando el agente espera algo),
  `permissionButtons`, `permissionExtraHtml`, `sendPermissionNote`, `renderPlanBar`.
- `messageAction` despacha las acciones de cada burbuja.

### 9. Orquestador en la web: `LoroOrch`, `LoroOrchLive`

#### 9.1 Idea general

En la web el orquestador es **un motor más del chat**: aparece como chip en el selector de motores, usa las mismas
burbujas y pasos, y su actividad se ve como la de cualquier herramienta. `orchestrator.js` (2 281 líneas) contiene su
lógica; `chat.html` solo le llama en pocos puntos (cambio de motor, listas, abrir, nueva, borrar, enviar, cancelar).

`LoroOrch` exporta (en su `return`): `rate`, `checkSuggestions`, `onOwnerNotices`, `openSettings`, `ID`, `isActive`,
`remembered`, `enter`, `leave`, `lastConversation`, `loadProfile`, `summary`, `principalLabel`, `participants`,
`openConversation`, `execute`, `follow`, `rewind`, `resumeOnReconnect`, `review`, `showDelegation`, `stopFollowing`,
`cancel`, `compactPrincipal`, `principalCanCompact`, `freshPrincipal`, `contextMenu`, `planCard`, `versionsCard`,
`openVersions`, `approvePlan`, `changePlan`, `cancelPlan`, `answerPermission`, `teamRows`, `quotasPanel`,
`listConversations`, `teamUpdated`, `batchesPanel` (las dos últimas aparecen en el código, no en el `return`).

Quien la usa en `chat/` y en `chat.html`: `executePrompt` (`LoroOrch.execute`), `selectEngine`
(`LoroOrch.isActive`, `enter`, `leave`), `loadConversations` (`listConversations`), `openConversation`
y `teamUpdated` (`chat/05`), `cancelChat` y `confirmStopOrchestration` (`chat/07`).

#### 9.2 Enviar, seguir y reanudar

- **`execute(prompt, extra)`** manda el mensaje del dueño al servidor (la ruta concreta está en `orchestrator.js`).
  `executePrompt` ya ha pintado la burbuja del dueño y la de «Pensando…».
- **`follow(id)`** abre el flujo de eventos: `stream('/orchestrations/stream', …)` si es un turno nuevo, o
  `stream('/orchestrations/{id}/events?after_seq=N')` para seguir uno existente desde su último número de secuencia.
  El flujo es un `fetch` con `AbortController` (SSE leído a mano), no un `EventSource`.
- **`stream(path, options, confirmedPrincipal, resuming)`** guarda un solo seguidor: un flujo nuevo detiene al anterior
  (`aborter`). Si el servidor pide confirmación del principal, reenvía la petición con `confirm: true`.
- **`rewind()`** pone `lastSeq = 0`: «un turno iniciado por el servidor numera sus eventos desde el principio». Es la
  forma de reiniciar el cursor cuando empieza un turno nuevo; no tiene relación con los puntos de retorno del proyecto
  (`checkpoints.js`, §12.7).
- **Reconexión:** `reopenOnReconnect`, `reattachStep` / `reattachDelay` (reintenta con retroceso), `afterDrop`,
  `scheduleRetry`, `retryOnce`, `reloadAfterDrop`, `resumeOnReconnect`. Un flujo caído vuelve a seguir el mismo turno en
  lugar de fallar de inmediato (C-81).
- **Cancelar:** `cancel()` → `/chat/cancel?conversation_id=…&workdir=…`; `stopFollowing()` corta solo el seguimiento local.

#### 9.3 Cuotas, lotes y resumen

- **`quotasPanel()`** muestra las cuotas de cada motor y del principal (`/usage/all`, con la caché de 60 s del servidor).
- **`batchesPanel()`** lista los lotes de trabajo de la orquestación.
- **`summary`**, `participants`, `principalLabel`, `quotaLine`, `usageShort` y `costLine`: textos cortos del coste y los participantes.
- **Perfil:** `loadProfile()` (`/orchestrations/…` y el perfil guardado); `openSettings` abre los ajustes (§9.5).
- **Puntuación:** `rate` (`/orchestrations/{id}/rating`); `checkSuggestions` y `onOwnerNotices` atienden los avisos del dueño.

#### 9.4 Vista «Worktree» (`orchestrator-live.js`)

`LoroOrchLive` (`window.LoroOrchLive`, 1 361 líneas) es la pestaña **«Worktree»** del panel de herramientas, junto a
sus ajustes (ORQ-VISTA). Tiene dos subpestañas:

- **«Ejecución actual»** (siempre la primera): muestra una ejecución (la de un mensaje del dueño y lo que disparó).
  Si hay varias en marcha, chips arriba para cambiar (por defecto la más nueva); si no hay ninguna, la última con
  «Última ejecución · terminó a las HH:MM».
- **«Historial»**: todo lo anterior.

Dibuja un **grafo tipo Git** (CAP-26): una línea por participante y un punto por tarea; la línea sale del principal
cuando delega. Por cada tarea: coste, equipo, actividad (`/orchestrations/{id}/messages/{…}`,
`/team/tasks/{task}/activity`), y el equipo de conversación (`/conversations/{id}/team`). La pestaña lleva una insignia
cuando algo espera al dueño (`setBadge`, `loadBadge`, `watchSuggestions`).

Al llegar `orchestration_live` por socket, `LoroOrchLive.onSocket(ev)` actualiza solo la tarea que cambió.
Las preguntas del equipo se contestan con `/orchestrations/{id}/team/questions/{q}/answer`.

Pendiente de verificar: no se leyó cada función de `orchestrator-live.js`; los nombres de endpoints se tomaron de
las cadenas de las llamadas.

#### 9.5 Planes, versiones y permisos

- **Plan:** `planCard`, `approvePlan`, `changePlan`, `cancelPlan` (`/orchestrations/{id}/plans/{plan}/cancel`).
  El plan se muestra con sus tres botones y las tareas planeadas en «Live» (`test_web_orchestrator_plan.py`).
- **Versiones:** `versionsCard`, `openVersions`, `versionColumn`, `severalVersions` (`/versions/{v}/{…}`): comparan las
  versiones de un mismo encargo.
- **Permisos del principal:** `permissionCard`, `answerPermission` (`/chat/permission`).
- **Equipo:** `teamRow`, `setTeam`, `teamUpdated`, `stopTask` (`/orchestrations/{id}/delegations/{d}/stop`),
  `drawRunning` (tiempo en marcha).
- **Revisión:** `review`, `showDelegation`.
- **Estado:** `setStatus`, `renderStatus`, `trackStatus`.
- **Compactar:** `compactPrincipal`, `principalCanCompact` (`/orchestrations/{id}/compact`), `freshPrincipal`
  (empezar con el principal limpio: `/orchestrations/{id}/new-conversation`).
- **Exportar:** `/orchestrations/{id}/export?format=…` (en `orchestrator-live.js`).
- **Lista de orquestaciones:** `/orchestrations?limit=60`.

Los textos del orquestador salen de `/orchestrations/…`; el cliente no decide su estado: solo lo pinta.

---

### 10. Vista de equipo y subagentes

`subagents.js` (`LoroSubagents`, 362 líneas) muestra los **subagentes y las herramientas que corrieron a la vez** en una
conversación normal (SUB-WEB). Tiene tres capas:

1. **Chip «Subagentes · N»** sobre el compositor, con una lista corta que se actualiza sola (`chipHtml`, `sync`).
2. **Tarjeta plegable «N subagentes · 1 m 5 s»** en la respuesta, con el informe de cada uno (`cardHtml`,
   `reportHtml`, `toggleCard`). Queda también en el historial.
3. **Grupos «N en paralelo»** para herramientas que se solapan en el tiempo, con un mini cronograma (`parallelGroups`,
   `ganttHtml`).

La **pestaña «Equipo»** (capa 2 del diseño) es `LoroOrchLive` en modo «conversación» (§9.4). Las partes puras
(`merge`, `mergeAll`, `duration`, `seconds`, `summary`, `stateOf`) no tocan el DOM: `test_web_subagents.py` las ejecuta
solas. Los datos llegan por el evento `subagent` (§8.3) y por `team` (la fila de cada ejecutor en segundo plano).

Las filas de ejecutores en segundo plano (`teamRows`, `teamRow`, `setTeam`) las pinta `orchestrator.js`; el socket
`team` refresca solo esa parte (64; `test_web_team.py`). La frase de la tarea que espera a otra («Espera a: …») sale de
`waitsFor` / `waitingLine` (74; `test_web_chains.py`).

### 11. Conocimiento, skills, prompts, MCP, relevos y avisos

#### 11.1 `knowledge.js` (`LoroKnowledge`): memoria compartida y skills

Panel con **tres pestañas**: memorias, propuestas que los agentes dejan al final de un turno, y skills. Desde cualquier
mensaje, «Guardar como memoria» (`LoroI18n.t('Save as memory')`). Usa globales de `chat.html`: `apiFetch`,
`activeWorkdir`, `activeEngine`, `activeConversationId`, `openOrchestrationWorkdir`, y `LoroDialog`.

Endpoints (`/knowledge/…`, según las llamadas):

- Memorias: `/knowledge/memories` (con `pending`), `/knowledge/memories/{id}/approve`, edición y borrado en `/knowledge/memories/{id}`.
- Propuestas: `/knowledge/skill-proposals`, `POST …/{id}/approve`, `…/{id}` para editar o descartar.
- Skills: `/knowledge/skills/{x}`, edición y borrado; `/knowledge/skill-sources?path=…`; exportar `/knowledge/export…`; importar `/knowledge/import`.
- Descubrir skills: `/knowledge/discover`, `/knowledge/discover/detail`, `/knowledge/discover/install`.
- MCP: `/knowledge/mcp/discover`, `/knowledge/mcp/detail`, `/knowledge/mcp/install`, `/knowledge/mcp/installed`,
  `/knowledge/mcp/{x}/enable`.

Categorías de memoria: `entorno`, `trampa`, `preferencia`, `decision`, `ubicacion` (sus nombres se muestran traducidos;
el valor que se guarda es el original, ver §18). Hay un aviso de presupuesto (`budgetNotice`) cuando la memoria se
acerca al límite.

Pendiente de verificar: la lógica de cada pestaña (`healthView`, `installedView`, `skillEditor`) no se leyó línea a línea.

#### 11.2 Prompts guardados y plantillas: `prompts.js`, `templates.js`

- **`prompts.js` (`LoroPrompts`)**: biblioteca de prompts reutilizables compartida con Android. `/prompts`,
  `/prompts`, `/prompts/{id}`. Lo abre el atajo de prompts y el menú de comandos.
- **`templates.js` (`LoroTemplates`, `const`)**: prompts con `{{variable}}`. Las variables que Loro ya conoce se rellenan
  solas: `project`/`proyecto`, `branch`/`rama` (rama Git, con `/git/workspace?…`) y `clipboard`/`portapapeles`.
  El resto se pregunta al usar la plantilla. Las palabras de las variables son identificadores, no texto de interfaz.

#### 11.3 `context-options.js` (`LoroContext`)

Muestra **qué añade Loro a cada turno** y permite recortarlo: `/context-options` y `/context-options?conversation_id=…`
para la conversación actual o la próxima nueva, y `PUT`/`POST` para guardar el ajuste general. Lo usa el panel de
contexto de `tools-tabs.js` (§8.8).

#### 11.4 `mcp.js` (`LoroMcp`): herramientas y acciones del proyecto

- `/mcp/config` y `/mcp/config`: qué herramientas `loro_*` reciben los agentes, y los comandos del proyecto
  (**lint**, **test**, **build**, **deploy**). Cada uno es un texto que se escribe como en una terminal dentro de la
  carpeta del proyecto (`HELP` trae ejemplos, p. ej. `ruff check .`).
- Lo abren los ajustes («Herramientas MCP», `setup.html`) y la pestaña del proyecto.

#### 11.5 `relay.js` (`LoroRelay`): seguir la conversación con otro motor

«Continuar con otro agente» pasa la conversación a otro motor. Flujo (según la cabecera del archivo):

1. Si hace falta, se detiene el turno en curso (`/chat/cancel?…`).
2. Se previsualiza el **paquete mecánico** que se va a enviar, editable (`/tasks/handoff-preview`).
3. Se crea el relevo con un `request_id` estable (`/tasks/relays`); el `request_id` evita duplicados si se reintenta.
4. Se sigue el turno por **SSE** (`/tasks/relays/{id}/stream`, o `?copy=true` si es una copia). Si se corta, se vuelve a
   seguir con `/tasks/relays/{id}/events?after_seq=N`.
5. Al terminar se abre la conversación nueva.

El relevo pendiente se guarda en `localStorage` con la clave `loro_pending_relay`, para retomarlo tras una recarga. Las
conversaciones con tarea se buscan con `/tasks/by-conversation?engine=…&conversation_id=…`. Se puede exportar
la tarea como Markdown (`/tasks/{id}/export.md`). Tras una cuota agotada, `offerAfterQuota(ev)` ofrece el relevo.

Nombres de proveedor (`PROVIDERS`): Google (Antigravity), OpenAI (Codex), Anthropic (Claude Code), y «el proveedor
configurado en OpenCode».

#### 11.6 `metrics.js` (`LoroMetrics`): estadísticas de uso

`/metrics?days=N` (30 por defecto; la preferencia `stats_days` de Ajustes > Chat). Cuenta el uso de relevos, conocimiento y
orquestador, por motor. Cada motor tiene un color fijo (`NAMES` con los nombres comerciales). Solo cuenta; sirve para
ajustar la configuración (cuotas agotadas, quién recibe el trabajo).

#### 11.7 `schedules.js` (`LoroSchedules`): tareas programadas

Tareas (prompts) que se ejecutan solas, cada una en una copia del proyecto:

- `/schedules`, `/schedules`, `PUT`/`/schedules/{id}`, `/schedules/{id}/run` (ejecutar ya).
- Días de la semana y estados de la última ejecución: `started` («Iniciada»), `error` («No pudo arrancar»), `no_git`
  («El proyecto ya no tiene Git»), `unchanged` («Omitida: el proyecto no ha cambiado»).

#### 11.8 Avisos sobre conocimiento

Cuando un agente propone algo al final de un turno, `knowledge.js` lo anuncia con un aviso (`onProposals`) y
`chat/04` actualiza la insignia de pendientes (`updatePendingProposalsBadge`).

### 12. Proyecto

#### 12.1 `workspace.js` (`LoroWorkspace`): explorador y editor

Espacio de trabajo remoto: el chat, el explorador y el editor usan las mismas rutas del proyecto (cabecera del archivo).

- **Explorador:** `/workspace/files?…` (carpetas abiertas recordadas por proyecto, `readOpenFolders`/`saveExpanded`).
  Operaciones: `attach`, `upload` (`/workspace/upload`), `download` (`/workspace/download?…`), `fileAction`,
  `archive`, `openOnComputer`.
- **Editor:** abre archivos de texto. **CodeMirror se carga solo al abrir el primer archivo** (`vendor/editor/codemirror.js` y
  `editor.css`, añadidos al `<head>`). Las opciones salen de `loro_editor` (ajuste de línea, plegado, sugerencias,
  solo lectura, vim).
- **Guardar:** `/workspace/text` con `revision`: si el archivo cambió en disco desde que se abrió, el servidor
  responde conflicto y el cliente lo avisa (`checkDisk`, cada 3 s con un archivo abierto, `/workspace/revision`).
  Los borradores se conservan (`keepDraft`, `dropDraft`) y `markDirty` marca los cambios sin guardar.
- **Búsqueda:** `/workspace/search?project=…&q=…&text=…`; `searchProject` y `foundRows`.
- **Lectura de texto:** `/workspace/text?…`.

`LoroWorkspace` no usa el socket: todo es petición y respuesta.

#### 12.2 Búsqueda y atajos

`command-palette.js` (Cmd+K / Ctrl+K) busca **acciones, proyectos, conversaciones y archivos** en una sola lista.
Los archivos vienen de `/workspace/search?project=…&q=…`. Las acciones salen de `actions.js` (§16.9).

#### 12.3 `artifacts.js` (`LoroArtifacts`): artefactos del proyecto

Los archivos que nombraron los agentes («artefactos»), para reabrirlos desde cualquier conversación: `/artifacts?workdir=…`
y `/artifacts/{id}`. Lo llega el evento `artifact` (§8.3).

#### 12.4 `image-editor.js` (`LoroImageEditor`): recortar y dibujar

Recorta y dibuja sobre una captura antes de enviarla: lápiz, flecha, recuadro, texto y **parches opacos** para ocultar
algo (herramienta «Ocultar»). Colores fijos (`COLOURS`); la imagen se limita a 4096 px en su lado más largo (`LONGEST`).
Se abre desde `editAttachment` (`chat/06`) y el adjunto sale en `chat/07`.

#### 12.5 `preview.js` (`LoroPreview`): vista previa del proyecto

Un navegador pequeño con pestañas, barra de dirección y tamaños de pantalla (Móvil 390, Tablet 820, Escritorio).
- Las direcciones **`localhost`**, `127.0.0.1`, `0.0.0.0` y `[::1]` (o solo un puerto) son páginas del Mac: pasan por
  **tickets de vista previa** (`/preview` y `/preview-ports?…`), para que cualquier dispositivo las vea.
- Cualquier otra dirección la abre **el propio dispositivo**, nunca el servidor: Loro no hace de proxy a internet.
- Las pestañas se recuerdan por proyecto (`loro_preview_tabs@<proyecto>`).

#### 12.6 Git: `repository.js`, `git-workspace.js`, `diff-view.js`, `pull-request.js`

- **`repository.js` (`LoroRepo`, «Repositorio»):** cliente Git con tres áreas (en ancho): lista lateral de ramas,
  remotos, etiquetas, alijo (*stash*) y copias de trabajo; historial con su grafo de carriles, y el detalle del commit.
  En pantalla estrecha, una columna y las secciones como píldoras. El servidor calcula los carriles
  (`/git/history?…`); la web solo los dibuja. Otros endpoints: `/git/repository?…`, `/git/commit?…`,
  `/git/commit-diff?…`, `/git/branch`, `/git/branch/at`, `/git/branch/delete`,
  `/git/push`, `/git/remote`, `/git/stash`, `/git/worktree`, `/projects/add`.
- **`git-workspace.js` (`LoroGit`):** panel «Cambios» de la pestaña del proyecto: `/git/workspace?workdir=…`,
  `/git/stage`, `/git/hunk` (preparar un fragmento), `/git/revert`. Muestra la insignia de sincronización
  (`syncBadge`) y agrupa por carpeta (`byFolder`).
- **`diff-view.js` (`LoroDiff`):** por cada línea quitada/añadida marca **solo la parte que cambió** (`changedRanges`,
  prefijo y sufijo comunes) y permite **saltar entre fragmentos** (COD-03). Los textos se miden por puntos de código, no
  por unidades de código UTF-16.
- **`pull-request.js` (`LoroPullRequest`, CAP-16):** en las acciones Git del panel de cambios: estado de las
  comprobaciones (`/git/pr?…`), «Crear» (`/git/pr`) y «Fusionar» (`/git/pr/merge`). Usa `asked` para no
  repetir la misma pregunta.

Los textos de Git no se traducen (`fetch`, `pull`, `push`, `stash`), según la regla del proyecto.

#### 12.7 `checkpoints.js` (`LoroCheckpoints`): puntos de retorno

Cada turno que cambió el proyecto deja un **punto al que volver** («Volver a antes de este turno», 52). Llama al
servidor con `apiFetch` (`POST` con los datos). Es independiente del `rewind` del orquestador (§9.2).

### 13. Terminal

Hay tres piezas y dos protocolos:

| Pieza | Archivo | Qué hace | Protocolo |
|---|---|---|---|
| Sesiones de terminal del proyecto | `terminal-workspace.js` (`LoroTerminal`) | Lista, crea y cierra sesiones; sondea su estado; guarda el historial por proyecto (`loro_term_history:<proyecto>`). | REST: `/terminal/sessions?project=…`, `/terminal/sessions/{id}`, sondeo y envío de teclas. |
| Pantalla xterm | `terminal-screen.js` (`LoroTerminalScreen`) | xterm.js con los colores de Loro (leídos de las variables CSS), enlaces, resaltado de errores (`loro_term_highlight`), búsqueda y tamaño. | Sin red: recibe bytes y pide tamaño. |
| Texto y enlaces | `terminal-view.js` (`LoroTerminalText`) | Enlaces a URLs y archivos (`archivo.ext:línea`, `File "…", line N`), y clasifica cada línea como error, aviso u éxito. Los patrones de «nada que reportar» («0 errors») no cuentan como error. | Sin red. |
| Consola del chat | `chat/12` (`runConsoleCommand`) | Ejecuta un comando puntual en el proyecto. | WebSocket `/ws/terminal` con `{type: 'exec', command, workdir}`. |

El tamaño que pide la pantalla se limita a lo que acepta el servidor: filas de 8 a 300 y columnas de 20 a 500
(`LIMITS`). Solo se miran las últimas **400 líneas** para resaltar (`MAX_SCAN`), para que una salida larga no bloquee la página.

`test_web_terminal_screen.py` comprueba la capa de Loro alrededor de xterm (tema, tamaño, enlaces y resaltado) y cómo se sirve.

### 14. Voz y modo Live

#### 14.1 `voice-input.js` (`LoroVoiceInput`): dictado con el Whisper del servidor

Graba **en el navegador** y envía el audio al servidor (`/speech/transcribe`), donde Whisper lo transcribe. Tiene la
misma forma que el `SpeechRecognition` del navegador, así que el dictado y el modo Live pueden usar cualquiera de los dos.
Detalles de implementación: `getUserMedia` para el micrófono y `AudioContext` con `createScriptProcessor` para medir el nivel.

- `RATE = 16000`: muestreo del audio enviado.
- `MIN_LEVEL = 0.015`: por debajo de ese nivel nunca se toma como voz.
- `MAX_FLOOR = 0.06`: el ruido de la sala nunca se toma más fuerte que eso.
- `DEFAULT_PAUSE_SECONDS = 4`: una pausa de esa duración cierra la frase (configurable de 1 a 8 s en Ajustes y en Live).

#### 14.2 `chat/09` y `chat/02`: dictado del navegador y voz de salida

- **Dictado del navegador** (`initSpeechRecognition`, `toggleDictation`): usa `SpeechRecognition` o
  `webkitSpeechRecognition` si existen. Las órdenes de voz (`handleVoiceCommand`) se reconocen en los dos idiomas.
- **Voz de salida:** `speakText` y `fetchSpeech` (`/tts`) leen las respuestas en voz alta; `sentencesOf` las divide en
  frases; `toggleAutoTts` (`loro_auto_tts`) decide si se leen solas. `loro_tts_voice` y `loro_tts_rate` guardan la voz y la velocidad.
  Las voces del Mac empiezan por `local` (`setup-voice.js`).

#### 14.3 `live.js` (`LoroLive`): modo manos libres

Modo Live: hablar sin tocar nada.

- Escucha continua, **pausa de envío con cuenta atrás** (`showCountdown`, `cancelSend`, `sendAfterCountdown`): el
  mensaje se envía tras la pausa salvo que el dueño lo cancele. `showTone`/`beep` avisan.
- **Progreso hablado:** cada pocos segundos, si no hay respuesta, dice una frase de espera (`PHRASES`:
  «Sigo con ello, dame un momento», etc.). Los textos están en `LoroI18n.t`.
- **Pantalla despierta** (`keepAwake`, Wake Lock) mientras el modo está activo.
- `readAloud` lee la respuesta; `caption` muestra los subtítulos; `showFiles` lista los archivos del turno.
- Funciones globales del modo: `openLiveModal`, `closeLiveModal`, `toggleLiveListening`.

Live comparte con `chat.html` las variables `isLiveOpen`, `isLiveListening`, `recognition`, `isStreaming` y `messages`.

Pendiente de verificar: los tiempos exactos de la cuenta atrás y del progreso hablado no se han leído.

### 15. Ajustes (`setup.html`) y bienvenida (`welcome.html`)

#### 15.1 Ajustes

`setup.html` es una página propia con su propio marcado. Sus scripts se cargan en este orden (de `setup.html`):
`legacy-storage.js`, `wheel-latch.js`, `loading.js`, `themes.js`, `brand.js`, `presentation.js`, `i18n.js`, `dialog.js`,
`device-alert.js`, `safe.js`, `updates.js`, `mcp.js`, `actions.js`, `engines-ui.js`, `client-log.js` y los `setup-*.js`
en este orden: `setup-core`, `setup-nav`, `setup-overview`, `setup-appearance`, `setup-permissions`,
`setup-diagnostics`, `setup-voice`, `setup-state`, `setup-security`, `setup-maintenance` y, **el último**, `setup-start`.

Cada `setup-*.js` es un fragmento que comparte el ámbito de la página; **`setup-start.js` llama a `init()` y debe ir
el último**, porque `init` existe cuando los demás ya se han cargado.

Secciones (lista de `setup-core.js`, con su icono y su nombre): **Resumen**, **Conexión**, **Seguridad**, **Motores**,
**Proyectos y trabajo**, **Chat**, **Voz**, **Apariencia**, **Límites**, **MCP** y **Diagnóstico**. Cada sección es un
`[data-section]`; la navegación (`setup-nav.js`) muestra una a la vez, y la búsqueda (UX-14) muestra solo las tarjetas que
casan con el texto, en todas las secciones. Las teclas de atajo también están en `setup-nav.js`.

Qué hace cada fragmento:

| Fragmento | Sección o tema | Endpoints principales |
|---|---|---|
| `setup-overview.js` | Resumen: comprobaciones de estado, cuotas, proyectos y conexión. | `/api/setup/config`, `/usage/all` (`?refresh=1` para forzar), `/projects` |
| `setup-appearance.js` | Apariencia: paleta (cuadrícula de `LoroThemes`), fuente, marca, tamaños y anchura del chat, preferencias de presentación y avisos del navegador. | Sin red salvo `/engines` para la lista de motores. |
| `setup-permissions.js` | Permisos de macOS (con enlace a la preferencia del sistema). | `/api/setup/permissions`, `/api/setup/open-privacy?area=…` |
| `setup-diagnostics.js` | RAM, CPU, estado del servidor y registros. | `/status`, `/api/setup/logs/config`, `/api/setup/logs` |
| `setup-voice.js` | Voz del navegador (`loro_tts_voice`, con las voces del Mac marcadas `local…`) y modelos de voz del servidor. | `/tts/voices`, `/speech`, `/speech/models/{id}` |
| `setup-state.js` | Estado de la página y de los eventos de conexión y de opciones; el aviso de «TLS sin certificado» (SEC-04). | `/api/setup/state`, `/projects/sharing` |
| `setup-security.js` | Compartir el proyecto, dispositivos emparejados, códigos de emparejamiento, secretos, token, Tailscale y arranque automático. | `/api/setup/devices`, `…/logout-all`, `/api/setup/pair-code`, `/api/setup/secrets`, `/api/setup/token/regenerate`, `/api/setup/tailscale`, `/api/setup/tailscale/certificate`, `/api/setup/autostart`, `/projects/sharing` |
| `setup-maintenance.js` | Almacenamiento (adjuntos, registros, cambios de copias retiradas, versiones antiguas de skills), limpieza de registros, descarga y reinicio. | `/api/setup/logs/clear`, `/api/setup/logs/download`, `/api/setup/restart` |
| `updates.js` (`LoroUpdates`) | Versiones del servidor, de Android y de las CLIs (`/updates`, `/updates/engines/{id}`). | — |
| `mcp.js` | Herramientas MCP y acciones del proyecto (§11.4). | `/mcp/config` |
| `engines-ui.js` (`LoroEngines`) | Tarjetas de motores (estado, riesgo «Seguro/Equilibrado/…», detectar y probar). | `/api/setup/engines`, `/api/setup/engines/{id}/detect`, `/api/setup/engines/{id}/test`, `/api/setup/config` |

En `setup.html` hay además un enlace `/api/setup/tls-cert` (certificado de la página).

Las páginas que la web llama `/api/setup/…` y las que llama sin ese prefijo (`/status`, `/usage/all`, `/engines`) son
**rutas distintas del mismo servidor**; el cliente usa las dos. Qué ruta usa cada cosa lo decide el servidor
(capítulos 01 y 04).

#### 15.2 Bienvenida (`welcome.html`)

Primera ejecución. Pasos: motores (`engines-ui.js`), permisos de macOS, emparejar un dispositivo (`POST
/api/setup/pair-code`) y marcar la configuración como terminada (`/api/setup/onboarding-complete`). Lee y guarda
su estado con `/api/setup/state` y `/api/setup/config`. No carga los `chat/*.js`, ni `presentation.css`, ni
el CSS de daisyUI: usa `theme.css` y `vendor/tailwind.css`.

Pendiente de verificar: el orden exacto de los pasos de `welcome.html` y sus textos no se revisó por completo; el
contenido de su `<script>` inline (línea 67 en adelante) no se leyó.

### 16. Componentes compartidos

#### 16.1 `safe.js` (`LoroSafe`): escapado

Es el **único** escapado de la web. Dos funciones (según su cabecera):

- `esc(value)`: texto o valor de atributo entre comillas dobles o simples.
- `jsArg(value)`: literal de JavaScript para un manejador en línea: `onclick="open(${jsArg(path)})"`. Va en JSON y luego en HTML. **Escapar solo la comilla (`&#39;`) no basta**: el navegador decodifica el atributo y la comilla vuelve a cerrar la cadena.

`safe.js` también define `window.voxHelp` (ayuda de atajos heredada). Todo módulo que pinta datos del servidor debe usar `esc`
(lo vigila `test_web_escape.py`, que ejecuta `safe.js` con node).

#### 16.2 `dialog.js` (`LoroDialog`): preguntar, confirmar y mostrar paneles

Sustituto **obligatorio** de `prompt`, `confirm` y `alert`, que no se usan en Loro. Expone (según su `return`):

- `ask`, `form`, `confirm`, `choose`, `alert`: diálogos de respuesta (`danger: true` marca las acciones que destruyen).
- `create`, `panel({title, icon, subtitle, width})`: paneles propios sobre `<dialog>`; `ui` reúne las piezas de estilo.
- `readable`, `dock`, `dockView`: textos largos y paneles acoplados.

Los anchos (`BOX_WIDTH`) son solo de maquetación; la caja sigue la forma de daisyUI (`modal-box`). Las clases están
escritas enteras para que Tailwind no las purgue. `chat.html` vuelve transparente el fondo de todo `<dialog>`: no se le
da estilo a `<dialog>` en el CSS de cada módulo. `test_web_prompts.py` vigila que solo se usen estas piezas.

#### 16.3 `LoroToast` y `LoroOwner`

- `LoroToast` (en `dialog.js`): avisos emergentes apilados arriba a la derecha.
- `LoroOwner` (en `dialog.js`): registro de avisos al dueño (`show`, `record`, `clear`), según su `return`.

Pendiente de verificar: la relación exacta entre `LoroOwner` y los avisos del servidor (`owner_notice`, §8.3) no se
siguió hasta el final. La campana de notificaciones que citan las reglas del proyecto (`openNotificationsCenter`) **no
existe en el código web actual**; no se encontró ninguna referencia.

#### 16.4 `context-menu.js` (`LoroMenu`): menú único

Un solo menú flotante para toda la página. Los botones ⋮ y el clic derecho abren el mismo menú
(`LoroMenu.open({ anchor, items, key, label })`). Cada elemento: `{ icon, label, run, danger?, divider?, hint? }`. En
pantallas táctiles (`hover: none` y `pointer: coarse`) el menú es una **hoja inferior**.

#### 16.5 `device-alert.js`: dispositivo nuevo

Cada 15 s (`POLL_MS`) mira `/status` y `/devices/…`. Si hay un dispositivo emparejado sin decidir, muestra un
aviso fijo con «Es mío» y «Revocar» hasta que el dueño decida. Se muestra una vez por clave (`shownKey`).

#### 16.6 `wheel-latch.js`: la rueda sigue donde empezó

Mientras la rueda gira (`LATCH_MS = 400`), el desplazamiento se queda en el panel donde empezó el gesto. Los elementos
que deben recibir la rueda tal cual (`FREE_TARGETS`: editor, terminal, `textarea`, `input` y `[data-wheel-free]`) quedan
fuera. Lo prueba `test_web_wheel_latch.py`.

#### 16.7 `tooltip.js`: un solo tooltip

Un único `#lo-tooltip` para toda la página. Con ratón, aparece tras 350 ms (`SHOW_DELAY_MS`). En táctil, mantener pulsado
medio segundo dice el nombre del botón. Un `data-shortcut` añade la insignia de la tecla.

#### 16.8 `split.js` (`LoroSplit`): separadores arrastrables

`LoroSplit.attach(container, { name, label, min, minRest, edge, target })` añade un separador a una cuadrícula de dos
columnas. Por defecto dimensiona la primera; con `edge: 'end'` dimensiona la columna `target` desde el borde derecho. La
anchura se guarda como `loro_split_<name>`. Es accesible con teclado. **Regla del proyecto:** toda separación entre
columnas se puede arrastrar; `chat-split.js` la usa para la segunda conversación.

#### 16.9 Atajos, paleta y orden de listas

- **`actions.js` (`LoroActions`)**: lista única de acciones. Cada una tiene un atajo como texto (`"Alt+N"`, `"Mod+K"`:
  Cmd en Mac, Ctrl en los demás). Las letras se comparan por `event.code` (tecla física), porque Option+letra escribe
  otro carácter en Mac. Los atajos personalizados se guardan en `loro_shortcuts`. La paleta, los tooltips y la ayuda leen
  esta misma lista.
- **`command-palette.js` (`LoroPalette`)**: Cmd+K / Ctrl+K (§12.2).
- **`recency.js` (`LoroRecency`)**: «último uso» como texto corto («5m», «4h», «1d», «2me») y el orden de las listas:
  `recent`, `oldest`, `name-asc`, `name-desc` (`loro_sort_<lista>`).

#### 16.10 Estado recordado

Pliegues, anchuras y pestañas recuerdan lo que dejó el usuario, en `localStorage`, también al refrescar
(`test_web_remembered_state.py`, sprint 7). Ejemplos: `loro_queue_folded`, `loro_repo_collapsed`, `loro_updates_help_open`,
`collapsed_groups`, `rp_width` por proyecto.

### 17. Preferencias y almacenamiento local

Todo lo que guarda el navegador va en `localStorage` con prefijo `loro_` (y `getUiPreference` / `getProjectPreference` para
las de chat). Lo que sigue es el inventario de lo que encontré en el código. Donde una clave lleva un sufijo, se indica.

| Clave | Quién la escribe | Para qué |
|---|---|---|
| `loro_theme`, `loro_palette`, `loro_font`, `loro_brand`, `loro_chat_size`, `loro_chat_density`, `loro_chat_width`, `loro_activity_display`, `loro_show_tokens`, `loro_show_quota`, `loro_review_images`, `loro_compact_notice`, `loro_suggested_replies`, `loro_queue_start_folded`, `loro_stats_days` | `presentation.js` (`loro_<clave>`) | Apariencia y comportamiento (§5.3). |
| `loro_lang` | `i18n.js` | Idioma (`es`, `en` o `auto`). Se copia a una cookie `loro_lang` para el servidor. |
| `loro_lang_server` | `i18n.js` | Último idioma que tenía el servidor, visto por este navegador. Si el servidor cambia de idioma, el navegador lo adopta, salvo que el dueño haya elegido otro en este equipo. |
| `loro_queue`, `loro_queue_folded` | `chat/02`, `chat/07` | Cola de mensajes del navegador y su plegado. |
| `loro_pending_relay` | `relay.js` | Relevo en curso (§11.5). |
| `loro_tts_voice`, `loro_tts_rate`, `loro_auto_tts`, `loro_barge_in`, `loro_speech_detail`, `loro_pause_seconds`, `loro_send_countdown`, `loro_send_tone`, `loro_dictation` | `chat/02`, `live.js`, `setup-voice.js`, `voice-input.js` | Voz (§14). |
| `loro_notifs`, `loro_notif_text` | `chat/12` | Notificaciones del sistema. |
| `loro_news_seen` | `chat/03` | Novedades ya vistas. |
| `loro_inbox_badge` | `chat/04` | Insignia del buzón. |
| `loro_server_name`, `loro_server_icon` | `chat/04` | Nombre e icono del servidor en la cabecera. |
| `loro_editor` | `workspace.js` | Opciones del editor (§12.1). |
| `loro_term_history:<proyecto>`, `loro_term_highlight` | `terminal-workspace.js`, `terminal-screen.js` | Historial y resaltado de la terminal (§13). |
| `loro_preview_tabs@<proyecto>` | `preview.js` | Pestañas de la vista previa (§12.5). |
| `loro_repo_collapsed` | `repository.js` | Secciones plegadas del repositorio. |
| `loro_split_<nombre>` | `split.js` | Anchura de cada separador (§16.8). |
| `loro_chat_split@<proyecto>`, `loro_chat_split_width@<proyecto>` | `chat-split.js` | Segunda conversación (§8.9). |
| `loro_updates_help_open` | `updates.js` | Si «Cómo arreglarlo» está abierto. |
| `loro_shortcuts` | `actions.js` | Atajos personalizados (§16.9). |
| `loro_<clave>` de `OPEN_KEY` (plegados de la barra lateral) | `chat/05`, `chat/04` | Secciones plegadas de la barra lateral. |
| `loro_sort_<lista>` | `recency.js` | Orden de cada lista. |

Claves que **se borran** y no se guardan: `loro_token` (`chat/01` la elimina; el token vive en la cookie de sesión).

**Migración (`legacy-storage.js`):** la versión anterior se llamaba VoxNode y guardaba sus claves con el prefijo
`voxnode_`. Este script se carga el primero. Para cada clave antigua (`IDS`: `loro_palette`, `loro_font`, `loro_brand`, y
todas las que empiezan por `voxnode_`), copia el valor al nombre nuevo **si el nuevo no existe** y borra la antigua. No
pisa nada que el dueño ya tuviera. Lo prueba `test_web_remembered_state.py` con node.

Las claves `vox*` que quedan en el código (`voxInboxCount`, `voxEngineNames`, `voxHelp`…) son **globales de `window`**, no
claves de `localStorage`.

Las cookies son: `loro_lang` (idioma, en `i18n.js`) y la de sesión (`/auth/session`, HttpOnly, la pone el servidor).

### 18. Internacionalización

- `i18n.js` (`window.LoroI18n`, 2 582 líneas) es un **diccionario de español**: la clave es el texto en inglés (el del
  código) y el valor, la traducción (`const ES = { 'Save as memory': 'Guardar como memoria', … }`).
- **`LoroI18n.t(texto)`** decide el idioma con `loro_lang` (`es` por defecto; `en`, o `auto` para seguir el navegador):
  - Si el idioma es inglés, devuelve el texto tal cual.
  - Si es español, busca la clave exacta en `ES`; si no, prueba unas **plantillas con huecos** (`COMPILED`, para textos con valores) y, por último, unos **patrones de sustitución** (`PATTERNS`).
  - Conserva los espacios que rodean al texto.
- **Marcado fijo:** `translate(root)` recorre los nodos de texto, `title`, `aria-label` y `placeholder` al cargar, y
  un `MutationObserver` traduce lo que se añada después. **Se salta** lo que casa con `CONTENT` (texto del usuario o del
  agente) y los `script`, `style` y los iconos de Material.
- El idioma se aplica al `<html lang>`. Cambiar de idioma **necesita recargar** la página (lo dice su cabecera).
- El servidor recibe el idioma por la cookie `loro_lang`, porque el socket y las imágenes no llevan cabeceras.

Reglas que vigila `test_web_i18n.py` (T21): **cada texto fijo de las páginas traducidas tiene su versión en inglés**
(es decir, su clave en `ES`), para que una frase nueva no se quede sin traducir. Lo que escribe el agente o el usuario
nunca se traduce. Los identificadores (categorías, valoraciones, estados) tampoco.

Lo que **no** se traduce, por regla del proyecto: fetch, pull, push y stash de Git; y los nombres de los motores.

### 19. Pruebas del cliente web

Hay **27 pruebas** `server/tests/test_web*.py`. Se lanzan desde `server/` (`python -m unittest discover -s tests -p 'test_web_x.py'`,
como indican las reglas de pruebas del proyecto). Ninguna abre un navegador. Dos maneras de ejecutar JavaScript dentro de una prueba:

- **`node`**, si existe: se busca con `shutil.which("node")` y, si no, en `/opt/homebrew/bin/node` y `/usr/local/bin/node`.
  Lo usan, entre otras, `test_web_escape.py`, `test_web_rich_blocks.py` y `test_web_remembered_state.py`.
- **`osascript -l JavaScript`** (JavaScriptCore de macOS): escribe un script temporal y lee su salida JSON. Lo usan, entre
  otras, `test_web_queue.py`, `test_web_markdown.py`, `test_web_polling.py` y `test_web_team.py`. Se salta si no hay `osascript`.

Agrupadas por lo que vigilan:

**Seguridad, textos y estilos**

- `test_web_escape.py`: el escapado de datos en manejadores en línea (`jsArg`, sprint «optimización», A1).
- `test_web12_no_google_fonts.py`: WEB-12, ninguna página carga estilos ni fuentes de Google.
- `test_web_i18n.py`: T21, cada texto fijo traducido tiene su versión en inglés.
- `test_web_prompts.py`: la biblioteca de prompts solo usa piezas de diálogo y estilos que existen.
- `test_web_daisyui.py`: reglas estáticas de daisyUI (controles como componentes, clases enteras, sin geometría propia).

**Chat, cola y eventos**

- `test_web_queue.py`: reglas de la cola del navegador (restaurar y cuándo puede salir un mensaje).
- `test_web_polling.py`: REV-069, la página pide datos al servidor cuando el socket avisa de un cambio, y no con temporizadores cortos.
- `test_web_markdown.py`: el formateador de Markdown del chat, con respuestas del agente difíciles.
- `test_web_rich_blocks.py`: CAP-22, bloques `loro-chart` y `loro-actions`.
- `test_web_live_markdown.py`: C-67, el Markdown de la pestaña Worktree escapado como el chat.
- `test_web_parrot_states.py`: C-73, el avatar del chat y su postura según el turno.
- `test_web_task_status.py`: 68, cómo termina cada informe de ejecutor (código fijo del servidor).
- `test_web_chat_split.py`: lógica pura de la segunda columna (qué evento es suyo, intercambio, estado recordado).
- `test_web_chat_tabs_order.py`: CAP-19, reordenar pestañas sin perder ninguna.
- `test_web_remembered_state.py`: sprint 7, cinco controles recuerdan lo que dejó el usuario.
- `test_web_wheel_latch.py`: la rueda sigue en el elemento donde empezó.
- `test_web_terminal_screen.py`: capa de Loro alrededor de xterm.js.

**Orquestador, equipo y subagentes**

- `test_web_orchestration_live.py`: ORQ-VISTA, la pestaña «Worktree» y la vista de equipo sobre el chat.
- `test_web_worktree_runs.py`: ORQ-VISTA-2, «Ejecución actual», ejecuciones en marcha, insignia y filas de tarea.
- `test_web_orchestrator_plan.py`: tarea 73, opción de perfil, tarjeta del plan y tareas planeadas.
- `test_web_orchestrator_reattach.py`: C-81, un flujo caído vuelve a seguir el mismo turno.
- `test_web_orchestrator_sent_files.py`: C-82, un archivo que el principal envía otra vez reemplaza la tarjeta anterior.
- `test_web_team.py`: 64, la fila de cada ejecutor en segundo plano y el evento que la refresca.
- `test_web_team_talk.py`: CAP-13, líneas del equipo en la vista Live y en el chat.
- `test_web_chains.py`: 74, «Espera a: …» para las tareas que esperan a otras.
- `test_web_subagents.py`: SUB-WEB, chip, tarjeta, pestaña Equipo y herramientas en paralelo.
- `test_web_knowledge_project.py`: C-79, con el orquestador abierto, Conocimiento pide el proyecto de la orquestación.

Lo que **no** cubren estas pruebas: el aspecto real (eso va en las capturas y en las pruebas manuales de
`interno/sprints/`), la carga de páginas en Chrome (`scripts/verify_web_cdp.py`, con un servidor aislado)
y los archivos de `static/` que no tienen prueba propia (la mayoría de `setup-*.js` y de `chat/0x`).

Pendiente de verificar: no se comprobó cuántas funciones de `static/` cubren las pruebas, solo lo que dice cada cabecera.

### 20. Comprobar sintaxis y ejecutar sin Node

- **Sintaxis con Node:** `/opt/homebrew/bin/node --check ruta.js`. `node` **no está en el PATH** de este entorno (`which node`
  no devuelve nada); el binario es `/opt/homebrew/bin/node` (enlace a Cellar). Sin ese binario, los tests `node` se
  saltan o usan el respaldo de §19. `node --check` solo analiza el archivo, no lo ejecuta.
- **Sin Node:** el repositorio no tiene un comprobador de sintaxis propio. El camino que existe es **JavaScriptCore**
  con `osascript -l JavaScript archivo.js` (§19), pero ese comando **ejecuta** el archivo, así que solo sirve para
  scripts de prueba, no para comprobar un fichero de la web. No se encontró otra alternativa en el repositorio; no se
  inventa ninguna.
- **Comprobar sin mirar al código de cada archivo:** `node --check` de todos los `static/*.js` y `static/chat/*.js`
  (no `vendor/`).
- **Lo que no detecta `--check`:** errores de **orden de carga** (un global usado antes de existir), clases de
  Tailwind que no están en el CSS generado y textos sin traducir. Para esos están las pruebas de §19 y la captura de
  la página.

### 21. Trampas conocidas

1. **Caché de Chrome.** Chrome cachea los JS que no llevan `Cache-Control`. Al probar en Chrome por CDP, desactivar la
   caché con `Network.setCacheDisabled` **en cada sesión** (regla del proyecto).
2. **Service worker.** `sw.js` guarda el armazón (`api.js`, `ws.js`…). Si se cambia uno de esos archivos y no se sube
   `CACHE_NAME` (`loro-shell-v6`), la PWA instalada puede servir la versión vieja.
3. **Clases de Tailwind armadas con partes** (`'bg-' + color`) no entran en el CSS generado. Escribirlas enteras y
   **regenerar** `vendor/tailwind.css` con `scripts/build_tailwind.sh` tras cada cambio de clases.
4. **Globales escritos desde dos sitios** (§3): `voxInboxCount`, `activeSafeMode`, `__mermaidInited`. Quien lea uno debe
   saber cuál se ejecuta el último.
5. **Orden de carga.** Un script que llama a otro antes de que se cargue falla con `ReferenceError` y el resto de la
   página se queda a medias. Mover un `<script>` de `chat.html` exige revisar §4.
6. **`fetch` sustituido.** `loading.js` envuelve `window.fetch`. Una ruta de sondeo nueva que no esté en `QUIET`
   mantiene la barra de carga encendida.
7. **Stream nuevo del orquestador.** Un flujo que empieza fuera de `executePrompt` debe poner `runSeqShown = 0`, o
   `handleWsEvent` descarta sus eventos y la burbuja se queda en «Pensando…» (regla del proyecto).
8. **Evento `activity`.** Se reenvía en cada `/conversations/{id}/messages`. Refrescar con cada uno despierta en
   bucle a dos páginas abiertas: refrescar solo si cambian los elementos.
9. **Contenido del agente en HTML.** Nunca se inserta sin `LoroSafe.esc`; en manejadores en línea, `LoroSafe.jsArg`.
10. **Diálogos nativos.** Nunca `prompt`, `confirm` ni `alert`: `LoroDialog`.
11. **Cambio de idioma.** Requiere recargar la página; `LoroI18n.t` no vuelve a traducir lo ya pintado.
12. **`editor.html` no es de la web.** Está en `static/vendor/editor/` pero es la página que muestra el editor en la
    **app Android** (su cabecera lo dice). La web carga `codemirror.js` directamente (§12.1).
13. **`rewind` del orquestador** solo reinicia el cursor de eventos; no deshace nada (§9.2). Los puntos de retorno del
    proyecto son otra cosa (§12.7).
14. **Dos sockets de chat.** `chat/02` y `chat-split.js` abren cada uno su `/ws/chat`. Los eventos de uno no deben
    aplicarse en el otro: `chat-split.js` los separa por `stream id` y conversación.
15. **Caducidad de la sesión.** Un 401 en cualquier `apiFetch` dispara `sessionLost()` (chat) o `onUnauthorized` (api.js).
    No reintentar en bucle con la clave; la comprobación silenciosa de la sesión (`recoverSession`, 15 s) no la pide.
16. **Nombres de variables de tema.** La documentación de proyecto habla de `--vn-*`; el código usa `--lo-*` (§5.2).
    Si alguien busca `--vn-` no encontrará nada.

### 22. Pendiente de verificar y riesgos

**Pendiente de verificar** (no se leyó el código con el detalle necesario, o no se pudo confirmar):

- `orchestrator.js` (2 281 líneas) y `orchestrator-live.js` (1 361): se documentan por sus funciones y endpoints, no
  función a función. Los métodos HTTP de algunas llamadas no se comprobaron (se citan solo las rutas).
- `knowledge.js` (734 líneas), `repository.js` (558), `workspace.js` (863), `chat/08` (974), `chat/12` (894) y
  `i18n.js` (2 582 líneas, sobre todo el diccionario): solo por cabecera, funciones y llamadas.
- `setup-overview.js`, `setup-security.js` y `setup-state.js`: por cabecera y llamadas a la API.
- `welcome.html`: su `<script>` inline no se leyó.
- Valor de `FALLBACK_REFRESH_MS` y de los temporizadores de la cuenta atrás del modo Live.
- Si la doble escritura de los globales de §3 es intencionada.
- `presentation.js` y `chat.html` pueden aplicar clases de tema en momentos distintos; no se comprobó la secuencia exacta al arrancar.
- Si `test_c72f_parrot_icon.py` existe y cubre el dibujo del loro (se cita por la documentación del proyecto).

**Riesgos:**

- **Sin compilador ni comprobación de referencias:** un nombre global mal escrito solo falla en ejecución, en el
  navegador. Las pruebas cubren ciertas piezas, no todo el cliente.
- **Dependencia del orden de `<script>`:** mover un archivo rompe la página sin error de sintaxis.
- **Tailwind generado:** un cambio de clase sin regenerar deja un elemento sin estilo, silenciosamente.
- **`loading.js` sustituye `fetch`** para todo el cliente: un error en esa sustitución afecta a todas las peticiones.
- **Caché del navegador y del service worker:** pueden servir código viejo tras una actualización.
- **Archivos muy grandes** (`i18n.js`, `orchestrator.js`, `chat.html` con su `<style>`): difíciles de revisar en una sola pasada.
- **Ausencia de pruebas en `setup-*.js` y `chat/0x`:** la mayoría de su comportamiento solo se comprueba a mano.

### 23. Comprobaciones realizadas en esta revisión

Lectura del código y comprobaciones de solo lectura. No se modificó código.

- **Sintaxis de los 76 scripts** (`static/*.js` y `static/chat/*.js`, sin `vendor/`) con `/opt/homebrew/bin/node --check`: 76 correctos, 0 con error (Node v25.4.0).
- **Cobertura del inventario:** cada uno de los 76 archivos aparece nombrado en el capítulo (búsqueda por nombre de archivo; ninguno falta).
- **Pruebas web:** 27 archivos `server/tests/test_web*.py` (contados con `ls`). Se leyeron sus cabeceras; **no se ejecutaron** (el capítulo no cambia código).
- **Variables de tema:** `--lo-` aparece en `theme.css`, `chat.html` y `themes.js`; `--vn-` no aparece en ningún archivo de la web.
- **Endpoints:** tomados de las cadenas de las llamadas en cada script; los métodos HTTP solo se citan donde el código o la cabecera del archivo los indican.
- **Node en PATH:** `which node` no devuelve nada; el binario existe en `/opt/homebrew/bin/node`.




---

# 6. App Android: Compose, datos, red, voz y pruebas

> Capítulo técnico de la app Android de Loro (`app/`). Está escrito leyendo el código real de
> `app/src/main/java/dev/sergiomoral/loro/` (≈54 000 líneas en `main`), los recursos, el manifest, los flavors,
> `detekt.yml`, `app/build.gradle.kts`, los tests de `app/src/test` y el workflow de CI. Cuando algo no se
> entiende del todo, se dice explícitamente en «Pendiente de verificar» o en «Trampas». Las rutas HTTP se citan
> tal como las usa `LoroApiClient`; los endpoints están descritos en los capítulos 01 a 04.

### Índice

1. [Alcance, fuentes y convenciones](#1-alcance-fuentes-y-convenciones)
2. [Compilación, flavors y configuración de Gradle](#2-compilación-flavors-y-configuración-de-gradle)
3. [Calidad: detekt, CI, `checkVoxControls` y `loro-check.sh`](#3-calidad-detekt-ci-checkvoxcontrols-y-loro-checksh)
4. [Manifest, componentes de Android y permisos](#4-manifest-componentes-de-android-y-permisos)
5. [Arquitectura general](#5-arquitectura-general)
6. [`MainViewModel` y sus extensiones](#6-mainviewmodel-y-sus-extensiones)
7. [Capa de datos (`data/`)](#7-capa-de-datos-data)
8. [Red (`network/`) y conexión](#8-red-network-y-conexión)
9. [Emparejamiento y QR (`qr/`)](#9-emparejamiento-y-qr-qr)
10. [Sincronización con el servidor](#10-sincronización-con-el-servidor)
11. [Pantallas y componentes por función](#11-pantallas-y-componentes-por-función)
12. [Voz (`voice/`)](#12-voz-voice)
13. [Notificaciones, servicio en primer plano y atajos (`util/`)](#13-notificaciones-servicio-en-primer-plano-y-atajos-util)
14. [Temas, iconos y el loro animado](#14-temas-iconos-y-el-loro-animado)
15. [Internacionalización](#15-internacionalización)
16. [Pruebas unitarias](#16-pruebas-unitarias)
17. [Firma y distribución](#17-firma-y-distribución)
18. [Trampas conocidas](#18-trampas-conocidas)
19. [Pendiente de verificar y riesgos](#19-pendiente-de-verificar-y-riesgos)
20. [Comprobaciones realizadas en esta redacción](#20-comprobaciones-realizadas-en-esta-redacción)

---

### 1. Alcance, fuentes y convenciones

La app Android es un cliente nativo del servidor `server/loro_api`. No ejecuta agentes: habla con el servidor por
HTTPS (REST y SSE) y WebSocket, guarda una copia cifrada de las conversaciones recientes para leerlas sin red y
tiene una cola local de mensajes que sobreviven al cierre de la app. Comparte con la web el editor de código
(`server/loro_api/web/static/vendor/editor`, incluido como assets). El dibujo del loro se describe en §14.3.

**Convenciones de este capítulo**

- Los nombres de clases y funciones son los del código. Los números entre paréntesis en las tablas son líneas
  (`wc -l`) en el momento de la redacción.
- «ViewModel» = `MainViewModel` (`ui/MainViewModel.kt`). Sus «extensiones» son funciones
  `fun MainViewModel.algo()` en archivos `ui/MainViewModel*.kt`; comparten el estado privado mediante `internal`.
- «Controlador» = clase `internal` que recibe el ViewModel en el constructor (`ConnectionController`,
  `OrchestratorController`, etc.). Cada uno posee una parte del estado; el estado visible vive en un único
  `StateFlow<MainUiState>`.
- Lo que no se ha podido confirmar leyendo el código se marca como **Pendiente de verificar**.

**Qué no cubre**: el servidor (capítulos 01 a 04), la web (`server/loro_api/web`) y la marca en
`branding/`. Los endpoints se nombran aquí solo desde el lado del cliente.

---

### 2. Compilación, flavors y configuración de Gradle

Fuente: `app/build.gradle.kts`, `gradle/libs.versions.toml`, `gradle.properties`, `settings.gradle.kts`.

| Elemento | Valor | Comentario |
|---|---|---|
| Android Gradle Plugin | 8.7.3 | `libs.versions.toml` |
| Kotlin | 2.0.21 | con el plugin de Compose de Kotlin (`kotlin.compose`) |
| `namespace` / `applicationId` | `dev.sergiomoral.loro` | el flavor `foss` añade `.foss` |
| `compileSdk` / `targetSdk` | 35 / 35 | edge-to-edge obligatorio (ver §18) |
| `minSdk` | 26 | Android 8.0 |
| `versionCode` / `versionName` | ver `app/build.gradle.kts` | fijos en el archivo; no hay cálculo automático |
| Java / JVM target | 17 | `compileOptions` y `kotlinOptions` |
| Compose BOM | 2024.10.01 | Material 3 y `material-icons-extended` |
| OkHttp | 4.12.0 | toda la red (REST, SSE y WebSocket) |
| kotlinx.serialization | 1.7.3 | JSON; `ignoreUnknownKeys` en casi todas las instancias |
| kotlinx.coroutines | 1.9.0 | |
| DataStore Preferences | 1.1.1 | ajustes de dispositivo (`loro_settings`) |
| Lifecycle / Activity Compose | 2.8.7 / 1.9.3 | |
| CameraX | 1.4.0 | solo flavor `foss` (escáner QR) |
| ZXing core | 3.5.3 | solo flavor `foss` |
| Play Services Code Scanner | 16.1.0 | solo flavor `play` |
| Detekt | 1.23.7 | plugin `io.gitlab.arturbosch.detekt` |
| Pruebas | JUnit 4.13.2 | `testImplementation` únicamente |

**Flavors.** Hay una sola dimensión, `distribution`:

| Flavor | `applicationIdSuffix` | `versionNameSuffix` | Nombre visible | Escáner QR |
|---|---|---|---|---|
| `play` | — | — | «Loro» | Google Code Scanner (`src/play/.../QrScannerBridge.kt`) |
| `foss` | `.foss` | `-foss` | «Loro FOSS» | CameraX + ZXing (`src/foss/.../FossQrScannerActivity.kt` y `QrScannerBridge.kt`) |

La interfaz de `QrScannerBridge` es la misma en los dos flavors (`launch(...)`), y la lógica de interpretación
del código QR (`parseQrPairing`) está en `main`, así que los dos flavors comparten todo salvo el lector de cámara.
Los tests de Gradle se lanzan sobre `playDebug` (`testPlayDebugUnitTest`, `assemblePlayDebug`).

**Source sets.** `src/main` (código común), `src/play` y `src/foss` (solo el escáner QR), `src/test` (unitarios).
**No existe `src/androidTest`**: no hay pruebas instrumentadas en el repositorio.

**Assets compartidos con la web.** `build.gradle.kts` añade `server/loro_api/web/static/vendor/editor` como
carpeta de assets. El editor de código se construye una vez para la web (`tools/editor-bundle`) y la app lo
usa tal cual, sin copia manual.

**Tareas útiles**

```text
./gradlew --console=plain -q testPlayDebugUnitTest     # tests unitarios (flavor play)
./gradlew --console=plain -q detekt                    # análisis estático
./gradlew --console=plain -q assemblePlayDebug         # APK de depuración
```

El APK queda en `~/.gradle/builds/Loro/app/outputs/apk/play/debug/app-play-debug.apk` 
(el directorio de build está fuera del repositorio; no se encuentra en `app/build`).

**Comportamiento de `preBuild`.** La tarea `checkVoxControls` (§3) se añade como dependencia de `preBuild`; cualquier
compilación de Android la ejecuta primero. Si falla, la compilación se para antes de llegar a Kotlin.

**Release.** `buildTypes.release` tiene `isMinifyEnabled = false` y referencia `proguard-rules.pro`, que **no existe**
en `app/` (ver §17).

---

### 3. Calidad: detekt, CI, `checkVoxControls` y `loro-check.sh`

#### 3.1 Detekt

Fuente: `detekt.yml` (raíz), `detekt-baseline.xml` (raíz), `app/build.gradle.kts` (bloque `detekt`).

- `buildUponDefaultConfig = true`, `allRules = false` y `ignoreFailures = false`: el análisis falla el build si
  hay incidencias nuevas.
- `build.maxIssues: 0`: no se admite ninguna incidencia que no esté en la línea base.
- La línea base (`detekt-baseline.xml`) tiene **99 incidencias** registradas. Las más numerosas son
  `LongMethod` (23), `CyclomaticComplexMethod` (21), `ComplexCondition` (13), `MatchingDeclarationName` (10),
  `NestedBlockDepth` (9), `LoopWithTooManyJumpStatements` (6), `UnusedParameter` (5) y `UnusedPrivateProperty` (3).
  Son deuda aceptada: **no se añaden incidencias nuevas**, se corrigen o se justifican en la línea base con su
  contexto.

Umbrales relevantes de `detekt.yml` (las pantallas de Compose son grandes; el archivo lo dice expresamente):

| Regla | Estado | Umbral | Nota |
|---|---|---|---|
| `LongMethod` | activa | 120 líneas | |
| `CyclomaticComplexMethod` | activa | 25 | `ignoreSimpleWhenEntries: true` |
| `LongParameterList` | **inactiva** | — | |
| `TooManyFunctions` | activa | 40 por archivo, clase, interfaz y objeto; 20 por enum; `ignorePrivate: false` | ver abajo |
| `MaxLineLength` | **inactiva** | — | |
| `WildcardImport` | **inactiva** | — | |
| `FunctionNaming` | **inactiva** | — | |
| `TooGenericExceptionCaught` | **inactiva** | — | |

**`TooManyFunctions`** cuenta también las funciones privadas (`ignorePrivate: false`). Por eso los controladores y
las pantallas grandes (`MainViewModel.kt` con 1 825 líneas, `NavigationDrawerContent.kt` con 1 196,
`SettingsAndStatusScreen.kt` con 1 229) se trocean en archivos de extensión o en subcomponentes. Al crear una
función nueva en un archivo grande, mira primero si cabe en un archivo `MainViewModel*.kt` o en un componente
aparte.

#### 3.2 CI (`.github/workflows/ci.yml`)

- Se ejecuta en cada `push` y `pull_request`, en `ubuntu-latest`, con Temurin 17, Python 3.12, Node 20 y `oxlint`.
- Dos pasos: `./scripts/loro-check.sh lint` (ruff, mypy, oxlint sobre la web y detekt) y
  `./scripts/loro-check.sh test` (unittest del servidor y `testPlayDebugUnitTest`).
- El propio workflow dice que es Linux por ahora; las pruebas que dependen de macOS necesitarían otro trabajo.

`scripts/loro-check.sh` es la fuente de verdad: el workflow y el uso manual llaman al mismo script.

| Acción | Comandos reales |
|---|---|
| `lint` | `ruff check`, `mypy server/loro_api`, `oxlint`, `./gradlew -q detekt` |
| `test` | `python -m unittest discover -s server/tests`, `./gradlew -q testPlayDebugUnitTest` |
| `build` | `./gradlew -q assemblePlayDebug` |

#### 3.3 `checkVoxControls`: el guardián del diseño de controles

La tarea de `app/build.gradle.kts` lee todos los `.kt` de `src/main/java` excepto `LoroComponents.kt` y busca
llamadas a los controles de Material que Loro sustituye:

`Switch(`, `Slider(`, `RangeSlider(`, `FilterChip(`, `Checkbox(`, `RadioButton(`, `SegmentedButton(`

Si encuentra alguna, falla con la lista `archivo:línea` y el texto «Usa los controles Loro de LoroComponents.kt
en lugar de los de Material». El nombre de la tarea conserva `Vox` por compatibilidad.

Equivalente en la práctica: un control nuevo se crea o se toma de `ui/components/LoroComponents.kt` y
`LoroSheets.kt`; nunca se usa el de Material en una pantalla.

---

### 4. Manifest, componentes de Android y permisos

Fuente: `app/src/main/AndroidManifest.xml`, `app/src/foss/AndroidManifest.xml`, `res/xml/*.xml`.

#### 4.1 Permisos

| Permiso | Para qué |
|---|---|
| `INTERNET`, `ACCESS_NETWORK_STATE` | red y estado de la red (`NetworkMonitor`, `CarNetwork`) |
| `USE_BIOMETRIC` | confirmación biométrica de acciones arriesgadas (`util/StepUp.kt`, opcional y apagada por defecto) |
| `RECORD_AUDIO` | dictado y modo Live (`voice/`) |
| `CAMERA` | escáner QR del flavor `foss` (CameraX); `uses-feature camera` con `required=false` |
| `POST_NOTIFICATIONS` | avisos de tareas terminadas y de decisiones pendientes |
| `POST_PROMOTED_NOTIFICATIONS` | Android 16: el aviso en curso de una tarea puede subir a «Live Update» (chip de la barra de estado) |
| `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_DATA_SYNC` | servicio `TaskMonitorService` mientras una tarea corre con la app en segundo plano |
| `REQUEST_INSTALL_PACKAGES` | instalar una actualización descargada (relacionado con `UpdatesScreen`; el flujo exacto está pendiente de verificar) |

Las `<queries>` declaran los servicios de reconocimiento de voz (`android.speech.RecognitionService`) y de
síntesis (`TTS_SERVICE`), necesarios desde Android 11 para verlos.

#### 4.2 Actividades, servicios y receptores

| Componente | Exportado | Función |
|---|---|---|
| `MainActivity` | sí (launcher) | única actividad. `launchMode="singleTop"`, `windowSoftInputMode="adjustResize"`. Filtros `SEND` (texto, imagen, `*/*`) y `SEND_MULTIPLE` para compartir desde otras apps |
| `StartLive` (`activity-alias`) | no | atajo a `MainActivity` que abre Live; solo lo usan el mosaico y el atajo propio |
| `LiveTileService` | sí, protegido por `BIND_QUICK_SETTINGS_TILE` | mosaico de Ajustes rápidos «Hablar» (abre Live) |
| `PermissionActionReceiver` | no | botones «Permitir» y «Denegar» de la notificación de permiso |
| `TaskMonitorService` | no | servicio en primer plano de tipo `dataSync` (§13) |
| `FileProvider` (`androidx.core`) | no | compartir archivos con `res/xml/file_paths.xml` |
| `FossQrScannerActivity` | no (solo `foss`) | escáner con cámara |

`LoroApp` (la clase `Application`) arranca un hilo que lee al inicio las preferencias de la interfaz
(`loro_ui`, `loro_drafts`, `loro_my_chat`, `loro_conversation_views`, `loro_sort`, `loro_relay`, `loro_queue`,
`loro_orchestrator`). Así el primer fotograma no espera al disco.

#### 4.3 Otros atributos

- `allowBackup="false"`: los datos no salen por la copia de seguridad de Android (tokens y conversaciones).
- `enableOnBackInvokedCallback="true"`: el gesto de «atrás» de Android 14+ pasa por `MainBack.kt`.
- `networkSecurityConfig`: permite HTTP en claro (ver §8.4); el filtro de HTTP real lo hace `CleartextGuard`.
- `res/values/themes.xml` define el tema `@style/Theme.Loro` que referencia el manifest; el tema de Compose lo pone `ui/theme/Theme.kt`.

---

### 5. Arquitectura general

#### 5.1 Capas

```mermaid
flowchart TB
    subgraph UI["ui/ · Jetpack Compose"]
        MS[MainScreen / MainChatLayout / MainBottomBar]
        SH[Hojas y diálogos<br/>MainScreenOverlays, LoroSheets]
        COMP[ui/components/ · 87 archivos]
    end
    subgraph VM["ui/MainViewModel + extensiones"]
        VMC[MainViewModel<br/>_uiState: MutableStateFlow&lt;MainUiState&gt;]
        CTRL[Controladores<br/>Connection, Knowledge, Files,<br/>Orchestrator*, ConversationTeam, ...]
        EXT[Extensiones MainViewModel*.kt]
    end
    subgraph DATA["data/"]
        REPO[SettingsRepository<br/>DataStore loro_settings]
        CRYPTO[TokenCrypto · Keystore]
        QUEUE[QueueStore · loro_queue]
        OFFL[OfflineChatStore · cifrado]
        MODELS[Modelos @Serializable]
    end
    subgraph NET["network/"]
        API[LoroApiClient<br/>OkHttp REST · SSE · WS]
        MON[NetworkMonitor · CarNetwork]
    end
    subgraph VOICE["voice/"]
        VM2[VoiceManager]
        DICT[VoiceDictation]
        PLAY[SpeechPlayback]
    end
    subgraph UTIL["util/"]
        TMS[TaskMonitorService]
        NOTIF[NotificationHelper]
    end
    SRV[(Servidor Loro<br/>HTTPS · WSS)]

    MS --> VMC
    SH --> VMC
    COMP --> VMC
    VMC --> CTRL
    VMC --> EXT
    VMC --> REPO
    VMC --> QUEUE
    VMC --> OFFL
    VMC --> API
    VMC --> VM2
    VMC --> MON
    API --> SRV
    REPO --> CRYPTO
    OFFL --> CRYPTO
    TMS --> API
    TMS --> NOTIF
    VM2 --> DICT
    VM2 --> PLAY
```

**Regla de oro.** La UI lee `uiState` (un `StateFlow`) y envía intenciones al ViewModel; no llama a la red. Las
pantallas que necesitan datos concretos (un editor, un diff) los piden al ViewModel o a un controlador y guardan
su propio estado local solo si no afecta a otras pantallas.

#### 5.2 Hilos

- **Principal:** Compose, `MainViewModel` (`viewModelScope`) y el estado.
- **OkHttp:** los callbacks del WebSocket y del SSE llegan en su hilo. `MainViewModel.openLiveConnection` los
  reenvía con `eventsOnMain.post { handleWsEvent(ev) }` para que el orden de los eventos se mantenga en el hilo
  principal (ADV-03).
- **IO:** las lecturas y escrituras de archivos se hacen con `withContext(Dispatchers.IO)` (cola, copias offline).

#### 5.3 Estado: `MainUiState`

`MainUiState` (`ui/MainViewModel.kt`, líneas 87–283) es una `data class` con **unos 140 campos**. Agrupados
por función:

| Grupo | Campos representativos | Quién escribe |
|---|---|---|
| Ajustes y conexión | `settings`, `isConnected`, `connectionDrop`, `connectionError`, `readOnlyDevice` | `ConnectionController`, `reconnectAndLoadContext` |
| Chat | `messages`, `isStreaming`, `activeConversationId`, `activeWorkdir`, `inputText`, `replyTo`, `quote`, `pendingAttachments` | `MainViewModelQueue`, `MainViewModelEvents` |
| Motor, proyecto y modelo | `engines`, `activeEngine`, `projects`, `models`, `activeModel`, `activeMode`, `activeEffort`, `safeMode` | `MainViewModelSession`, `MainViewModelConversations` |
| Cola | `queuedPrompts` (local), `queuePaused`, `serverQueue` (del servidor), `serverQueuePaused` | `MainViewModelQueue`, evento `queue` |
| Orquestador | `orchestrator`, `orchestratorStatus`, `orchestratorBatches`, `orchestratorTeam`, `orchestrationLive`, `conversationTeam`, `principalGauge`, `versionsPreview` | `OrchestratorController` y controladores afines |
| Voz | `isDictating`, `isVoiceTurnActive`, `isLiveMode`, `liveTranscript`, `liveSendSeconds`, `livePaused` | `MainViewModelVoice` |
| Diffs y Git | `diffViewerOpen`, `diffData`, `turnChanges`, `gitCommitTitle`, `gitBusy`, `workspaceToolTab` | `ProjectFilesController`, `MainViewModelGit` |
| Conocimiento | `knowledge`, `memoryEditor`, `skillEditor`, `proposalHint` | `KnowledgeController`, `MainViewModelKnowledge` |
| Ajustes y utilidades | `mcpConfig`, `updates`, `metrics`, `serverLogs`, `savedPrompts`, `slashCommands`, `terminalOutput` | sus `MainViewModel*` |
| Avisos | `bannerMessage`, `taskHint`, `compactHint`, `quotaOffer`, `ownerNotices`, `interruptedRun`, `inboxCount` | varios |

Los tipos auxiliares (`RelaySheetState`, `CopyOffer`, `KnowledgeState`, `MemoryEditorState`, `SkillEditorState`,
`OrchestratorUiState`, `QuotaOffer`, `ContextEditor`) viven en el mismo archivo. `MainUiState` tiene muchos
campos porque es la única fuente de verdad: no hay estado duplicado en las pantallas salvo el que se marca como
«local» en el componente (por ejemplo, un texto que se está escribiendo sin llegar al ViewModel).

**Persistencia del estado de la interfaz.** Lo que el usuario pliega, despliega o redimensiona se guarda en
preferencias (`ui/RememberedState.kt`, `PrefsRememberedStore`; en pruebas, `MemoryRememberedStore`). Así se
recuerda entre sesiones (regla del proyecto).

#### 5.4 Controladores

Cada controlador recibe el ViewModel (o su `scope` y `state`) y no conoce las pantallas.

| Controlador | Archivo | Responsabilidad |
|---|---|---|
| `ConnectionController` | `ui/ConnectionController.kt` | reconexión con retroceso, aviso de caída breve y larga, sondeo del socket al volver |
| `KnowledgeController` | `ui/KnowledgeController.kt` | memoria, skills, propuestas y el proyecto al que pertenecen |
| `ProjectFilesController` | `ui/ProjectFilesController.kt` | diffs abiertos y su relectura mientras un turno trabaja (como mucho cada cierto tiempo) |
| `OrchestratorController` | `ui/OrchestratorController.kt` (684 líneas) | seguir una orquestación: eventos, mensajes, planes, perfiles del principal, relevos |
| `OrchestratorConfigController` | `ui/OrchestratorConfigController.kt` | ajustes del orquestador: perfiles, contexto, sugerencias de aptitud |
| `OrchestrationVersionsController` | `ui/OrchestrationVersionsController.kt` | versiones de una orquestación (comparar y aplicar una) |
| `OrchestrationLiveController` | `ui/OrchestrationLiveController.kt` | la vista «Live» de una orquestación y el equipo sobre el chat |
| `ConversationTeamController` | `ui/ConversationTeamController.kt` | el equipo de una conversación (sus subagentes y su actividad) |
| `NotesActions` | `ui/components/NotesActions.kt` | notas, resumen y título de una conversación (una función por acción) |
| `RememberedChoices` | `ui/RememberedState.kt` | recordar elecciones recientes |
| `ListIdentity` | `ui/ListIdentity.kt` | identidad de las filas de una lista (la clase no tiene documentación propia; ver el código) |
| `ConversationViews` | `ui/ConversationViews.kt` | dónde se dejó cada conversación en la lista (MOV-11) |
| `StepUp` | `util/StepUp.kt` | confirmación biométrica o de bloqueo de pantalla |

---

### 6. `MainViewModel` y sus extensiones

`ui/MainViewModel.kt` (1 825 líneas) contiene la clase, `MainUiState` y los tipos auxiliares. Las
responsabilidades se reparten en archivos `MainViewModel*.kt` que añaden funciones de extensión. Cada extensión
usa las propiedades `internal` del ViewModel.

| Archivo | Líneas | Responsabilidad | Funciones de entrada (ejemplos) |
|---|---:|---|---|
| `MainViewModel.kt` | 1 825 | clase, estado, `init`, conexión inicial, ajustes, adjuntos, permisos, Live | `reconnectAndLoadContext`, `loadContext`, `sendCurrentMessage`, `respondPermission`, `setAppForeground` |
| `MainViewModelQueue.kt` | 625 | envío de mensajes, cola local y del servidor, `executePromptNow`, vigilante de la respuesta | `sendPrompt`, `flushOutbox`, `tryFlushNextQueuedPrompt`, `executePromptNow`, `startStreamWatchdog` |
| `MainViewModelEvents.kt` | 826 | eventos de un turno en curso, continuar en una copia, fallos y avisos en segundo plano | `handleWsEvent`, `followRemoteTurn`, `offerCopy`, `offerAfterReadOnly` |
| `MainViewModelConversations.kt` | 582 | elegir motor, proyecto y conversación; abrir una; reenganchar un turno; el explorador de carpetas | `selectEngine`, `selectProject`, `selectConversation`, `openConversation`, `resumeAfterReconnect` |
| `MainViewModelGit.kt` | 420 | commits, `push`, rótulos de pasos, terminal y acciones sobre la conversación | `submitGitCommit`, `runGitPush`, `generateAiCommitMessage` |
| `MainViewModelRelay.kt` | 359 | relevos a otro agente, métricas, MCP, actualizaciones y exportar una tarea | `openRelay`, `continueRelayInCopy`, `loadRelayPreview`, `closeRelay` |
| `MainViewModelSession.kt` | 357 | modelo, modo y esfuerzo; prompts guardados; comandos de barra; registros del servidor | `selectModel`, `selectMode`, `applyMode`, `selectEffort`, `onPromptsOpened` |
| `MainViewModelVoice.kt` | 295 | dictado, modo Live y los interruptores de sandbox y compartir | `toggleDictation`, `onSystemSpeechResult`, `startLiveMode`, `startLiveWhenReady` |
| `MainViewModelKnowledge.kt` | 243 | pistas de cuota y de tarea, opciones de contexto, ejecuciones interrumpidas y parar tareas | `dismissQuotaOffer`, `resumeAfterQuota`, `offerTaskHint`, `dismissCompactHint` |
| `MainViewModelTools.kt` | 190 | contenido compartido, artefactos, reintentos e importar conversaciones del escritorio | `addSharedContent`, `openArtifact`, `retryPrompt`, `refreshQuota` |
| `MainViewModelOrchestrator.kt` | 42 | lo que el resto del chat pregunta del orquestador | `isOrchestrating`, `markSeenOnScreen`, `ownerNoticeText`, `proposalRows` |
| `MainViewModelOffline.kt` | 101 | copia cifrada de las últimas conversaciones (UX-8) | `watchOfflineCopy`, `showLastChatFromCopy`, `forgetOfflineCopy` |
| `MainViewModelDevices.kt` | 60 | aviso de un dispositivo recién emparejado: confirmar o revocar | `watchNewDevices`, `confirmNewDevice`, `revokeNewDevice` |
| `MainViewModelArtifacts.kt` | 57 | galería de artefactos de un proyecto (CAP-23) | `refreshArtifacts`, `removeArtifact` |
| `MainViewModelNotes.kt` | 31 | notas, resumen y título de la conversación (la lógica de llamada está en `NotesActions`) | — |

Cómo se lee el código de un flujo: se empieza por la intención en `MainViewModel` o en la extensión, se sigue la
llamada a `api.*` en `LoroApiClient` y se vuelve al `_uiState.update { … }` que actualiza la pantalla.

**Flujo de envío** (simplificado de `sendPrompt`, `MainViewModelQueue.kt:26`):

```mermaid
sequenceDiagram
    participant U as Pantalla (composer)
    participant VM as MainViewModel.sendPrompt
    participant Q as Cola local (QueueStore)
    participant WS as WebSocket /ws/chat
    participant S as Servidor
    U->>VM: sendCurrentMessage()
    alt comando local (/estado, /tests, /lint, /run, /ayuda, /diffs)
        VM->>VM: runLocalSlashCommand (sin turno de agente)
    else el móvil está ocupado o sin conexión
        VM->>Q: encola QueuedPrompt (sin enviar)
    else conectado y libre
        VM->>WS: sendChat(prompt, model, mode, effort, ...)
        WS-->>VM: accepted → init → status → delta → done
    end
    Note over Q,S: al reconectar, flushOutbox sube la cola a POST /queue
```

**Vigilante de la respuesta.** `startStreamWatchdog` (`MainViewModelQueue.kt:595`) mira cada 4 s; si no ha
llegado ningún evento del WebSocket en 4 s, consulta `GET /status`. Si el servidor dice que el turno sigue en
marcha, reengancha (`attachToActiveRun`) y, si el socket está caído, reconecta. Si no, quita `isStreaming`.
La constante `LONG_TURN_MS = 120 000` (`MainViewModelQueue.kt:278`) decide si interrumpir un turno largo para enviar un mensaje pide confirmación, cuando el ajuste `confirmInterrupt` está activo.

**Sondeo de ejecución en segundo plano.** `setAppForeground(false)` arranca `TaskMonitorService` si hay un turno
en curso (§13); al volver, cancela el servicio y, si la app estuvo fuera al menos `awayReloadSeconds`, recarga la
orquestación abierta.

---

### 7. Capa de datos (`data/`)

Veintitrés archivos `.kt` (≈3 900 líneas). Los modelos son `@Serializable` y sirven para leer las respuestas del
servidor; la persistencia propia usa DataStore, SharedPreferences y archivos en `filesDir`.

#### 7.1 Tabla de archivos

| Archivo (líneas) | Propósito | Clases clave |
|---|---|---|
| `ArtifactModels.kt` (27) | artefactos que un agente deja en el proyecto (planes, informes) | `ProjectArtifact`, `ProjectArtifactsResponse` |
| `ChatModels.kt` (382) | mensajes, pasos, preguntas, subagentes, adjuntos, eventos del WebSocket y la cola | `ChatMessage`, `AgentStep`, `WsEvent`, `QueuedPrompt`, `PendingAttachment`, `QuestionItem`, `ChecklistStep`, `SubagentBadge`, `UploadedImage` |
| `ClientPreferences.kt` (151) | preferencias del cliente que son de la app, no del servidor | `ClientPreferences`, `ChatStartup`, `ActivityDisplay`, `SpeechDetail`, `PillDetail`, `SpeechKind`; constante `MAX_SEND_COUNTDOWN_SECONDS = 3` |
| `ConversationModels.kt` (215) | listas de conversaciones, hijos, de escritorio e importación, transcripciones | `ConversationItem`, `ConversationChild`, `DesktopConversationItem`, `ConversationsResponse`, `TranscriptMessage` |
| `EngineModels.kt` (144) | motores, modelos, cuotas, RAM y CPU, sesiones | `EngineItem`, `EnginesResponse`, `ModelItem`, `ModelsResponse`, `SessionInfo`, `RamInfo`, `CpuInfo` |
| `EngineNames.kt` (21) | nombres cortos de los motores, en un solo sitio; los motores de conectores toman el nombre que envía el servidor | `object EngineNames` |
| `GitModels.kt` (168) | estado de Git, historial, `stash`, árboles de trabajo y commits | `GitWorkspaceStatus`, `GitWorkspaceFile`, `GitHistoryItem`, `GitStash`, `GitWorktree`, `GitActionResponse`, `GitGenerateCommitResponse` |
| `InboxModels.kt` (95) | «Te esperan» y actividad reciente | `InboxItem`, `InboxResponse`, `OwnerNotice`, `EndedRun`, `ActivityItem`, `ActivityEntry` |
| `KnowledgeModels.kt` (252) | memoria, skills, propuestas, relevos entre motores y tareas vinculadas | `KnowledgeOverview`, `MemoryEntry`, `SkillInfo`, `HandoffPreview`, `RelayState`, `TaskLinks`, `TaskInfo` |
| `OfflineChatCipher.kt` (36) | cifrado AES-GCM de bytes para la copia offline; la clave la da un proveedor (Keystore) | `OfflineChatCipher` |
| `OfflineChatCodec.kt` (85) | serializa la copia offline y la recorta (últimos mensajes y tamaño máximo de salida) | `OFFLINE_MAX_MESSAGES`, `OfflineChat`, `OfflineMessage`, `OfflineStep` |
| `OfflineChatStore.kt` (90) | archivos de la copia offline por nodo y conversación; máximo de conversaciones por nodo | `OfflineChatStore`, `OFFLINE_MAX_CONVERSATIONS = 20` |
| `OrchestrationLive.kt` (427) | estado en vivo de una orquestación: tareas, equipo, decisiones y preguntas del dueño | `OrchestrationLiveView`, `LiveRun`, `LiveTeam`, `LiveDecision`, `LiveOwnerQuestion`, `LiveLastAction` |
| `OrchestrationModels.kt` (271) | orquestaciones, mensajes, planes y el detalle | `OrchestrationItem`, `OrchestrationList`, `OrchestrationPlan`, `OrchestrationMessage`, `OrchestrationDetail` |
| `OrchestrationVersions.kt` (79) | versiones de una orquestación para compararlas | `OrchestrationVersions`, `OrchestrationVersion`, `VersionsPreview`, `VersionsResolved` |
| `OrchestratorModels.kt` (262) | perfil del orquestador, participantes, ejecutores, opciones de contexto | `OrchestratorProfile`, `OrchestratorParticipant`, `OrchestratorExecutor`, `ContextChoice`, `ContextOptionsResponse` |
| `ProjectModels.kt` (179) | proyectos, cambios, archivos, contenedores y explorador de carpetas | `ProjectItem`, `ProjectChanges`, `FsBrowseResponse`, `FsFilesResponse`, `DockerContainer` |
| `QueueStore.kt` (92) | cola local persistida (SharedPreferences y archivos de adjuntos) | `QueueStore`, `StoredPrompt`, `StoredAttachment`, `encodeQueue`, `decodeQueue` |
| `ServerModels.kt` (215) | estado del servidor, tareas programadas, almacenamiento, novedades y métricas | `ScheduledTask`, `StorageUse`, `News`, `MetricItem`, `TokenRow` |
| `SettingsRepository.kt` (222) | ajustes de la app y de cada nodo; cifrado del token | `SettingsRepository`, `AppSettings`, `ServerNode`, `DEFAULT_SPEECH_SILENCE_SECONDS` |
| `SharedLanguage.kt` (12) | el idioma del servidor es el que comparten los clientes; el móvil llama «auto» a «system» | `followSharedLanguage`, `sharedLanguageOf` |
| `TerminalModels.kt` (50) | terminales con nombre, perfiles y salida | `NamedTerminal`, `TerminalInventory`, `TerminalOutput`, `TerminalProfile` |
| `TokenCrypto.kt` (78) | cifrado del token y de las copias con una clave de Android Keystore | `TokenCrypto` |

#### 7.2 Preferencias: DataStore `loro_settings`

`SettingsRepository` (`data/SettingsRepository.kt`) guarda los ajustes con **Preferences DataStore** bajo el nombre
`loro_settings`. Hay dos grupos:

**Por nodo** (`ServerNode`, serializado como JSON en la clave `server_nodes_json`):

| Campo | Guardado | Notas |
|---|---|---|
| `id`, `name`, `primaryUrl`, `icon` | en claro | `primaryUrl` se normaliza: sin espacios y sin `/` final |
| `apiToken` | **cifrado** (`enc:` + AES-GCM, §7.3) | nunca en claro; si el Keystore falla, guardar falla (SEG-09) |
| `certSha256` | en claro, en minúsculas | huella del certificado fijado (§8.3). No es secreta |

La clave `active_node_id` dice qué nodo está activo. Hay una migración: si no existe `server_nodes_json`, se crea
un nodo `default-node` a partir de las claves antiguas `server_url` y `api_token`. Al guardar, esas claves
antiguas se borran (ADR-13), y el token antiguo nunca vuelve a escribirse en claro.

**Ajustes del dispositivo** (claves planas, `writeDeviceSettings`):

| Grupo | Claves | Valores por defecto |
|---|---|---|
| Red | `require_https` | `false` |
| Voz | `use_neural_voice`, `neural_voice_id`, `local_voice_name`, `auto_speak_on_voice`, `live_send_tone`, `auto_read_tts`, `tts_rate`, `tts_pitch`, `speech_silence_seconds`, `hands_free_live`, `keep_screen_on_live` | voz `es-ES-AlvaroNeural`; ritmo 1.05; tono 0.98; silencio 1.5 s (rango 1–8 s) |
| Tema | `theme_mode`, `theme_palette`, `theme_font`, `theme_icon` | `dark`, `loro`, `loro`, `auto` |
| Preferencias del cliente | `client_preferences` (JSON de `ClientPreferences`) | `ClientPreferences()` |

Dentro de `ClientPreferences`, si un valor no se entiende (un enum de una versión más nueva), `clientJson` usa
`coerceInputValues = true` y ese campo toma su valor por defecto; no se pierde el resto (ADR-31).

**Preferencias de SharedPreferences** (no DataStore), por su propósito:

| Archivo | Clave(s) | Contenido |
|---|---|---|
| `loro_drafts` | `draft_<conversación o __new__>` | borrador del compositor por conversación |
| `loro_my_chat` | `engine`, `conversation` | el último chat abierto («mi chat») para reabrirlo al arrancar |
| `loro_queue` | `queue` | la cola local (JSON), §7.4 |
| `loro_relay` | — | estado de relevos entre motores |
| `loro_orchestrator` | `mode_<nodo>`, `last_<nodo>` | si se estaba en el orquestador y cuál fue la última orquestación |
| `loro_conversation_views`, `loro_sort` | — | posición en las listas (MOV-11) y orden de listas (`RememberedState.kt`) |
| `loro_dns` | — | últimas direcciones buenas del servidor (§8.6) |

#### 7.3 Cifrado: Keystore, `TokenCrypto` y `OfflineChatCipher`

`TokenCrypto` (`data/TokenCrypto.kt`) es el único sitio que cifra tokens:

- **Clave:** AES de 256 bits en el **Android Keystore** (`AndroidKeyStore`), alias `loro_token_aes_key`,
  propósito cifrar y descifrar, modo GCM, sin relleno. La clave no es exportable. La creación está protegida con
  `@Synchronized` (ADR-14) para que dos hilos no creen dos claves.
- **Formato:** `enc:` + Base64 (`NO_WRAP`) de `IV (12 bytes) + texto cifrado + etiqueta`. La etiqueta GCM es de 128 bits.
- **`encrypt(plain)`**: si el valor ya empieza por `enc:` lo deja como está (no vuelve a cifrar). Si falla,
  devuelve cadena vacía, y `updateSettings` lo convierte en error visible («El teléfono no pudo cifrar la clave»).
- **`decrypt(stored)`**: si no empieza por `enc:`, devuelve el valor tal cual (migración de valores antiguos en
  claro). Si falla, devuelve cadena vacía.
- **`isUnreadable(stored)`**: distingue «no hay token» de «hay un token cifrado que ya no se puede leer» (la clave se
  perdió, p. ej. tras restaurar el teléfono o cambiar el bloqueo). Al guardar, un token ilegible no se sustituye
  por vacío salvo que el usuario escriba uno nuevo (ADR-14).

`OfflineChatCipher` (`data/OfflineChatCipher.kt`) aplica AES-GCM a bytes para la copia offline. La clave viene de
un proveedor inyectado (en producción, el Keystore). El IV lo elige el propio cifrado: una clave aleatorizada del
Keystore rechaza un IV del llamador.

#### 7.4 Cola local (outbox): `QueueStore`

`QueueStore` (`data/QueueStore.kt`) guarda los mensajes que el usuario escribió y que todavía no se han enviado.

- **Dónde:** SharedPreferences `loro_queue`, clave `queue` (JSON de `StoredPrompt`). Los adjuntos no enviados
  se **copian** a `filesDir/queue/<promptId>-<índice>`, porque el permiso para leer un archivo elegido termina con el
  proceso. Al guardar, los archivos que ya nadie referencia se borran.
- **Qué se guarda de cada mensaje:** `prompt`, `conversationId`, `engine`, `nodeId`, `workdir`, `wasVoice`, `id`
  y los adjuntos (`uri` de la copia, `filename`, `isImage`, `serverId`).
- **Cómo vuelve:** `load()` devuelve los mensajes con `held = true`: **no se envían solos**. El usuario decide
  (o la cola del servidor los recibe retenidos con `hold`, ver §10.3).
- **Dónde se escribe:** `MainViewModel.init` observa `queuedPrompts` y lo guarda en `Dispatchers.IO` cada vez que
  cambia.

`QueuedPrompt` (en `ChatModels.kt`) tiene además `paused` (pausa de un mensaje concreto) y `held` (retenido tras
reinicio). `nodeId` impide enviar un mensaje de un servidor a otro al cambiar de nodo.

#### 7.5 Copia offline de conversaciones: `OfflineChatStore`

Para leer sin red, las últimas conversaciones se guardan cifradas (UX-8):

- **Dónde:** `filesDir/offline_chat/<hash(nodeId)>/<hash(conversationId)>.bin`. Los nombres son hashes, no ids.
- **Cuántas:** `OFFLINE_MAX_CONVERSATIONS = 20` por nodo; las más antiguas se borran (`prune`).
- **Qué:** solo los últimos mensajes (`OFFLINE_MAX_MESSAGES`), y la salida de cada paso se recorta
  (`OFFLINE_MAX_OUTPUT_CHARS`).
- **Cómo:** `OfflineChatCodec` serializa; `OfflineChatCipher` cifra; la escritura va a un `.tmp` y luego se renombra
  (escritura atómica).
- **Cuándo se usa:** cuando la conexión cae, `onConnectionChanged(false)` llama a `showLastChatFromCopy()`, y la
  pantalla muestra la copia marcada como tal (`offlineCopyShown`). Al cambiar de nodo, `deleteNode` borra su
  carpeta.

`OfflineChatStore.of(context)` devuelve una instancia compartida (`synchronized`).

#### 7.6 Modelos del servidor

Los modelos `@Serializable` son la traducción de las respuestas JSON. Se leen con `ignoreUnknownKeys = true` y
`coerceInputValues = true`, de modo que un campo nuevo del servidor no rompe la app, y un `null` donde el modelo
tiene valor por defecto toma ese valor.

Dos reglas de los modelos:

1. Los campos opcionales son `String?` o tienen valor por defecto; un campo que falta no es un error.
2. Los nombres JSON se mapean con `@SerialName("snake_case")` cuando el servidor usa guiones bajos
   (`conversation_id`, `step_index`, `tool_name`).

---

### 8. Red (`network/`) y conexión

Ocho archivos (≈1 900 líneas sin contar `LoroApiClient`) y el ViewModel. `LoroApiClient` tiene **2 193 líneas** y
unas **246 funciones** `fun`/`suspend fun`: es el archivo más grande del cliente y el que más conviene leer por
secciones (`// --- Knowledge ---`, `// --- Terminal ---`, etc.).

#### 8.1 Tabla de archivos

| Archivo (líneas) | Propósito | Clases clave |
|---|---|---|
| `LoroApiClient.kt` (2 193) | toda la comunicación HTTP, SSE y WebSocket con el servidor | `LoroApiClient`, `PrincipalChangedException`, `OrchestrationWorkingException` |
| `LoroHeaders.kt` (21) | cabeceras propias: idioma de la respuesta y código de error | `LANG_HEADER = "X-Loro-Lang"`, `ERROR_HEADER = "X-Loro-Error"`, `withLoroLanguage()`, `loroErrorCode()` |
| `CarNetwork.kt` (126) | red del coche (Android Auto inalámbrico): nombres y conexiones por la red con internet | `CarNetwork`, `isPublicAddress` |
| `NetworkMonitor.kt` (107) | vigila la red por defecto y emite «red restaurada» | `NetworkMonitor`, `shouldEmitOnCapabilitiesChanged` |
| `RequestActivity.kt` (27) | cuenta las peticiones en curso para la barra de carga; excluye las de fondo | `RequestActivity`, `isQuietRequest` |
| `ServerFeatures.kt` (27) | qué funciones tiene el servidor conectado (objeto de utilidades; ver el código) | `ServerFeatures` |
| `UrlSafety.kt` (131) | validación de direcciones, de huellas de certificado y de cabeceras | `isValidCertPin`, `isWellFormedNodeUrl`, `checkNodeFields`, `previewCertificateTrusted` |
| `ContentUriBody.kt` (36) | cuerpo de petición para enviar un archivo que llega como `content://` del teléfono (por nombre y clase) | `ContentUriBody` |

#### 8.2 Cliente OkHttp

`LoroApiClient` crea un `OkHttpClient` base con estos parámetros:

| Parámetro | Valor | Por qué |
|---|---|---|
| `connectTimeout` | 15 s | |
| `readTimeout` | 120 s | las peticiones lentas y los streams lo elevan por su cuenta |
| `writeTimeout` | 30 s | |
| `pingInterval` | 20 s | un socket «medio abierto» (Wi-Fi a datos móviles, Mac dormido) falla en vez de bloquear |
| `retryOnConnectionFailure` | `true` | |
| `dispatcher.maxRequests` / `maxRequestsPerHost` | 24 / 12 | |
| DNS | `CarNetwork.dns` | §8.6 |
| `SocketFactory` | `CarNetwork.socketFactory` | rutas por la red con internet cuando hace falta |

**Interceptores, en orden:**

1. `CleartextGuard(CarNetwork::vpnActive)` como interceptor de aplicación y de red: bloquea HTTP en claro salvo en
   red local o con VPN activa (§8.4).
2. Idioma: `withLoroLanguage()` añade `X-Loro-Lang` para que el servidor conteste y dé instrucciones a los agentes
   en el idioma del teléfono.
3. Seguimiento: `activity.track(path)` alimenta la barra de carga (`RequestActivity`). Las rutas de fondo
   (`isQuietRequest`) no cuentan, para que la barra no se quede encendida.

Las llamadas usan `executeCancellable()`: cancelar la corrutina cancela también la llamada HTTP. Sin esto, un
`execute()` bloqueante seguiría recibiendo eventos de un stream ya abandonado.

**Errores.** Una respuesta no válida lanza `IOException` con `HTTP <código>: <cuerpo recortado a 600 caracteres>`
(`MAX_ERROR_BODY`, ADR-21). El servidor pone en `X-Loro-Error` un código; `loroErrorCode()` lo lee (la cabecera
antigua `X-VoxNode-Error` se acepta por compatibilidad). La lógica compara códigos, nunca el texto (regla del
proyecto).

**Límites de descarga:** `MAX_DOWNLOAD_BYTES = 256 MB` para lo que el usuario abre o exporta; `MAX_TTS_BYTES = 8 MB`
para una frase de voz (una frase de unos segundos no pesa más).

#### 8.3 TLS: certificados autofirmados y huella fijada

El servidor puede servir HTTPS con un certificado **autofirmado** (capítulo 01, §5). La app no confía en la
cadena del sistema para ese caso: fija la huella.

- **Huella:** `certSha256` del nodo = SHA-256 del certificado hoja (DER) en hexadecimal en minúsculas, 64 caracteres
  (`isValidCertPin`). Se guarda en `ServerNode.certSha256` y viene del QR de emparejamiento (§9).
- **`configureTlsPinning(sha256)`:** si la huella está vacía, usa el cliente base (confianza del sistema). Si
  tiene formato correcto, crea un cliente con un `X509TrustManager` propio que:
  1. comprueba que el certificado no ha caducado (`checkValidity`), con mensaje «El certificado del servidor ha
     caducado. Crea uno nuevo y vuelve a emparejar»;
  2. compara la huella con la fijada; si no coincide, «El certificado del servidor ha cambiado. Vuelve a emparejar
     el dispositivo».
  Además, el `HostnameVerifier` vuelve a comprobar la huella del certificado de la sesión.
- **Huella mal formada:** no se cae a «confiar en el sistema». Se crea un `TrustManager` que **rechaza siempre**
  (`configureTlsPinning` con formato inválido). Es una decisión de seguridad explícita.
- **Emparejamiento:** `pairWithCode` usa un cliente propio (`buildPinnedClient(cleanPin)`), **nunca** el del nodo
  activo (ADR-07), porque la huella del nodo activo pertenece a otro servidor.
- **Cambios de certificado:** si el servidor regenera su certificado, la app deja de conectar con el mensaje de
  «vuelve a emparejar». El código no tiene renovación automática: solo ofrece volver a emparejar.

`previewCertificateTrusted` (en `UrlSafety.kt`) decide si una vista previa de certificado es de confianza; el uso concreto está en el flujo de emparejamiento (ver el código).

#### 8.4 HTTP, HTTPS obligatorio y red local

- `network_security_config.xml` permite tráfico en claro en la configuración base. Su comentario explica el motivo:
  una configuración de dominio no puede expresar rangos de direcciones (red local, Tailscale), así que la regla vive
  en el código (`isCleartextAllowed` / `isPlainHttpBlocked` en `network/UrlSafety.kt`).
- El filtro real de OkHttp es `CleartextGuard`: HTTP se acepta solo si la dirección es de red local o hay VPN activa
  (Tailscale). Fuera de eso, HTTP se bloquea. Las WebView de código, vista previa y Mermaid cargan contenido local
  sin red.
- `isHttpsBlocked(settings)`: si `require_https` está activo, cualquier `http://` se bloquea; si no, se bloquea
  HTTP fuera de la red local o de la VPN. En ambos casos el ViewModel muestra un mensaje («HTTPS es obligatorio:
  usa https:// o desactívalo en Ajustes») y **no reintenta** en bucle.

#### 8.5 WebSocket del chat (`/ws/chat`)

`connectWebSocket(baseUrl, token, onEvent, onConnectionChanged)`:

- La URL se construye con `buildWsUrl` (`http` → `ws`, `https` → `wss`). La autenticación va en la cabecera
  `Authorization: Bearer <token>`. Una URL mal formada no lanza excepción: se notifica como «Dirección o clave no
  válidas» (una clave guardada mal no debe tumbar la app al arrancar).
- **Generación del socket** (`socketGeneration`, ADR-11): cada socket tiene un número. Los callbacks de un socket
  viejo se ignoran, así que un cierre tardío no corta el socket nuevo.
- **Mensajes:** cada texto se decodifica como `WsEvent`. Un mensaje que no se entiende se registra en
  diagnóstico y se descarta; un error en el manejador **no** se traga (solo se capturan errores de
  deserialización).
- **Envío:** `sendChat(prompt, model, mode, effort, workdir, conversationId, imageIds, engine, voiceMode,
  clientMessageId)` manda `{"type":"chat", …}`. `clientMessageId` evita que el servidor ejecute dos veces el mismo
  envío (CONV-03). `voiceMode` pide respuestas breves para voz (VOZ-06).
- **Cancelación:** `sendCancel(conversationId, workdir)` manda `{"type":"cancel", …}`.
- **Latido:** `sendPing()` manda `{"type":"ping"}`; el servidor responde `{"type":"pong"}`. `lastSocketMessageAtMs`
  sirve para decidir si el socket sigue vivo (§8.7).
- **Permisos:** la decisión de un permiso no va por el socket sino por `POST /chat/permission` (con
  `request_id`, `approved`, `explanation`). Si el servidor responde `ok: false`, nadie espera ya esa decisión y se
  avisa «La petición de permiso ya no está pendiente».

**Otros sockets:**

- `connectTerminal` abre `ws(s)://<host>/ws/terminal` para la terminal interactiva.
- Las orquestaciones y los turnos que siguen a un reenganche usan **SSE** (`text/event-stream`), no WebSocket:
  `streamOrchestration` (`/orchestrations/stream`), `streamCurrentRun` (`/runs/current/events?after_seq=0`),
  el reenganche de una orquestación (`/orchestrations/{id}/events?after_seq=N`) y `streamRelay`. El cursor
  `after_seq` es el último número de evento recibido: al reconectar, el servidor reenvía solo lo que falta.

#### 8.6 Red: DNS, `CarNetwork` y el coche

`CarNetwork` (`network/CarNetwork.kt`) existe por un caso concreto: **Android Auto inalámbrico**. El teléfono se
une a un Wi-Fi del coche que no tiene internet; la resolución del nombre del servidor puede fallar aunque los datos
móviles funcionen.

- **DNS propio (`dns`):** un nombre que solo resuelve en red local **no** se busca por datos móviles ni desde la
  memoria (ADR-09: la respuesta podría ser de cualquiera). Para el resto, si la red activa no resuelve, se prueba en
  la red que sí tiene internet y, si tampoco, se usan las últimas direcciones buenas guardadas en `loro_dns`.
- **Conexiones (`socketFactory`):** las direcciones públicas salen por la red con internet cuando la activa no lo
  tiene (`detour()`), salvo que la activa sea una VPN.
- **Seguridad:** TLS sigue comprobando el certificado, así que una dirección caducada no puede hacerse pasar por el
  servidor.
- **`isPublicAddress`:** «alcanzable desde cualquier sitio» = no es loopback, ni link-local, ni de red local, ni
  de Tailscale (100.64.0.0/10).

#### 8.7 `NetworkMonitor` y `ConnectionController`: reconexión

**`NetworkMonitor`** registra `registerDefaultNetworkCallback` (solo la red por defecto de Internet, para ignorar
enlaces sin internet). Emite un evento `networkRestored` cuando la red vuelve, cuando cambia de red o cuando aparece
una VPN. `shouldEmitOnCapabilitiesChanged` decide cuándo emitir: esta función tiene tests
(`NetworkMonitorTest`).

**`ConnectionController`** (`ui/ConnectionController.kt`) gestiona la reconexión. Sus constantes son:

| Constante | Valor | Función |
|---|---|---|
| `BRIEF_DISCONNECT_MS` | 3 s | una caída más corta no muestra nada |
| `AWAY_RELOAD_MS` | 10 s | fuera de la app tanto tiempo, la orquestación abierta se vuelve a leer |
| `SOCKET_PROBE_TIMEOUT_MS` | 2,5 s | al volver, un `ping` sin respuesta en este tiempo = socket muerto |
| Retroceso | `1 500 ms × 2^min(intento, 4)`, máximo 15 s, con ±20 % al azar | AVI-11: no todos los móviles llaman a la vez |

Estados de la caída (`ConnectionDrop`): `None` (conectado o nunca estuvo), `Brief` (cayó hace menos de 3 s, sin
aviso visible) y `Long` (aviso con botón «Reintentar»). `retry()` reconecta ya y reinicia el retroceso.

**Secuencia al volver a primer plano** (`setAppForeground(true)`):

```mermaid
flowchart TD
    A[App vuelve a primer plano] --> B{¿conectado o turno en curso?}
    B -- no --> C[reconnectAndLoadContext]
    B -- sí --> D[probeSocket: ping]
    D --> E{¿llega pong en 2,5 s?}
    E -- no --> C
    E -- sí --> F[refreshContext]
    C --> G{GET /status: deviceScope}
    G -- readonly --> H[enterReadOnly: solo lectura HTTP]
    G -- otro --> I[openLiveConnection: WebSocket]
    I --> J{onConnectionChanged}
    J -- conectado --> K[refreshContext · resumeAfterReconnect · flushOutbox · tryFlushNextQueuedPrompt]
    J -- caído --> L[showLastChatFromCopy · scheduleReconnect salvo 401]
```

**Dispositivo de solo lectura.** Si `GET /status` dice `deviceScope == "readonly"`, la app no abre socket: entra
en `enterReadOnly`, que carga el contexto por HTTP y lo refresca cada `READ_ONLY_REFRESH_MS` mientras esté en primer
plano. Un dispositivo emparejado así puede mirar, no enviar (`readOnlyDevice`).

**Error 401.** Si el socket falla con 401 no se reintenta (el token ya no vale); se muestra «Token no válido».

#### 8.8 Vigilante de respuesta sin socket

Si el socket se cae durante un turno, el vigilante de §6 pregunta por `GET /status`. Si el turno sigue en el
servidor, lo reengancha y reconecta. Así, una red que se corta a mitad de respuesta no deja la burbuja en
«Pensando…» para siempre.

---

### 9. Emparejamiento y QR (`qr/`)

Tres archivos: `qr/QrPairingParser.kt` (61 líneas), `qr/ScannedNode.kt` (36 líneas) y los escáneres de
`src/play` y `src/foss`.

**Formato del QR.** `parseQrPairing(raw)` acepta dos formas:

- JSON con los campos `name`, `url`, `token`, `code` y `cert_sha256`.
- Un enlace `loro://…` (y `voxnode://…` por compatibilidad con servidores anteriores al cambio de nombre,
  `PAIRING_SCHEMES`).

Resultado: un `ServerNode` con `primaryUrl`, `apiToken` (si el QR trae token), `certSha256` (la huella fijada) y
`name`. Si el QR trae un `code` de un solo uso en vez de token, la app lo canjea con `POST /pair` (§8.3) y guarda el
token que devuelve el servidor.

**`ScannedNode.kt`:** `mergeScannedNode` busca un nodo guardado con la misma dirección (sin distinguir mayúsculas).
Si lo hay, actualiza nombre, token y huella, pero **no borra una huella que el QR no trae** (así el QR no desactiva
la fijación en silencio; ADR-06). `confirmationFor` prepara lo que se pide confirmar: si es nuevo, si usa huella y si
la huella ha cambiado (ADR-05).

**Escáneres.** `QrScannerBridge.launch(context, onResult)` existe en los dos flavors con la misma firma. En `play`
usa `GmsBarcodeScanning` (el lector de Google, sin permiso de cámara propio); en `foss`, `FossQrScannerActivity`
usa CameraX y ZXing. Ambos llaman a `parseQrPairing`. `SettingsAndStatusScreen` tiene dos entradas de escaneo
(`QrScannerBridge.launch` en las líneas 315 y 887).

**Dispositivos nuevos y de solo lectura.** Un dispositivo nuevo que se empareja aparece en el aviso `NewDeviceAlert`,
que se confirma o se revoca desde `MainViewModelDevices`. Un dispositivo con alcance de solo lectura no abre socket
ni envía mensajes (§8.7).

**Pruebas:** `QrPairingLinkTest`, `ScannedNodeTest` (en `app/src/test/…/qr`).

---

### 10. Sincronización con el servidor

Esta sección describe cómo se mantienen de acuerdo el móvil y el servidor: eventos de un turno, cola compartida,
seguimiento de ejecuciones y la copia de lo que el usuario ve.

#### 10.1 Eventos del WebSocket

`handleWsEvent(ev: WsEvent)` (`ui/MainViewModelEvents.kt`) despacha por `ev.type`. Estos son los tipos que trata
la app (las líneas exactas están en el archivo):

| `type` | Efecto en la app |
|---|---|
| `accepted` | el servidor aceptó el envío; deja de estar pendiente de confirmación. Si llega como `duplicate`, se vuelve a seguir el turno que ya corre |
| `init` | estado inicial del turno (conversación activa, y lo que el servidor diga del modelo y del workdir) |
| `status` | paso en curso o terminado (`step_state`, `step_index`, `tool_name`, `label`, `detail`) |
| `retrying` | el motor espera para reintentar (límite de uso o sobrecarga, UX-5); muestra una pista de reintento que se borra con la respuesta |
| `checklist` | plan del agente (lista de pasos) |
| `question` | el agente pregunta; se muestra la tarjeta con respuestas |
| `permission_request` / `permission_resolved` | permiso pendiente y su resolución (también en notificaciones) |
| `progress_voice` | pista de progreso en texto corto; se muestra y, según el ajuste de voz, se habla |
| `subagent` | subagente lanzado o terminado (`SubagentBadge`) |
| `artifact` | archivo producido en el proyecto (galería) |
| `delta` | trozo de texto de la respuesta; alimenta la voz en streaming (`SpeechStreamBuffer`) |
| `done` | fin del turno. Si el turno no pudo escribir y el evento lo indica, la app ofrece continuar en una copia (`offerAfterReadOnly`) |
| `cancelled` | turno cancelado |
| `error` | fallo; se traduce con `readableError` y se muestra con qué hacer |
| `queue` | **foto completa** de la cola del servidor (`items`, `paused`) |
| `activity` | **foto completa** de la actividad reciente (`items`) |

Dos detalles de diseño:

- `queue` y `activity` reemplazan el estado completo, no lo mezclan. La cola del servidor es la fuente de verdad
  para la cola compartida (§10.3).

#### 10.2 Reconstrucción de un turno a mitad

Quien abre una conversación con un turno en marcha recibe `GET /status` con `active_run`, con los pasos
(`step_state`, `step_index` global y la salida de cada paso). Tras una caída del socket, `resumeAfterReconnect`
(`MainViewModelConversations.kt:461`) reanuda el turno en curso.

Si la app estuvo en segundo plano con un turno en curso, `TaskMonitorService` vigila el servidor (§13) y muestra el
progreso en la notificación. Al volver, el estado se toma de `/status`.

#### 10.3 Cola compartida (outbox local y cola del servidor)

Hay **dos colas** con nombres parecidos. Conviene no confundirlas:

| Cola | Dónde vive | Quién la vacía | Cuándo |
|---|---|---|---|
| **Cola local** (`queuedPrompts`, `QueueStore`) | teléfono, persistida | `flushOutbox()` la sube al servidor | cuando hay conexión |
| **Cola del servidor** (`serverQueue`, evento `queue`) | servidor | el propio servidor | cuando el motor está libre |

`flushOutbox` (`MainViewModelQueue.kt:183`) recorre la cola local: para cada mensaje, sube sus imágenes
(`uploadImages`) y llama a `POST /queue` con el mensaje y sus adjuntos. Si el envío sale bien, quita el mensaje de
la cola local. Si falla, **para** y lo intenta en la siguiente conexión. Un mensaje del orquestador espera a tener
su orquestación (`conversationId`) antes de subir (C-105).

Un mensaje con `held = true` (recuperado tras reinicio) se sube con `hold` y el servidor no lo ejecuta hasta que el
usuario lo suelte (`PATCH /queue/{id}` con `paused` en la cola del servidor, o `POST /queue/resume` para reanudar la cola pausada).

Las acciones sobre la cola del servidor (`queueAction`) usan estas rutas: `PATCH /queue/{id}` con `{"paused": …}` o
`{"prompt": …}` (pausar o editar un mensaje), `DELETE /queue/{id}` (quitar uno), `POST /queue/resume` (reanudar la
cola pausada) y `DELETE /queue` (vaciarla). `sendServerQueuedNow(itemId, stop)` manda un mensaje de la cola ahora y, si hace
falta, para el turno en curso (con confirmación si es una orquestación).

`isServerItemInActiveChat(item)` decide si un mensaje de la cola pertenece a la conversación abierta, para mostrarlo
en la barra (`QueuedPromptsBar`) o solo en la cola general.

#### 10.4 Seguir una ejecución

Cuatro casos, con su mecanismo:

1. **Turno propio en esta app:** el WebSocket de `/ws/chat` (§8.5).
2. **Turno de la app en un reinicio o en otra pantalla:** `GET /runs/current/events?after_seq=0` por SSE
   (`streamCurrentRun`) o `GET /status`.
3. **Orquestación:** `POST /orchestrations/stream` con el cuerpo del turno abre el SSE en vivo. El reenganche usa
   `GET /orchestrations/{id}/events?after_seq=N`. `OrchestratorReattach.kt` decide cuándo reenganchar (`reattachStep`,
   `reattachDelayMs`, `reopenOnReconnect`) con tests en `OrchestratorReattachTest`.
4. **Relevo a otro motor:** SSE de `streamRelay`, con su progreso en `RelaySheetState`.

El cursor `seq` (`after_seq`) es lo que hace que reconectar no duplique ni pierda eventos. `StreamSeen` guarda el
último número procesado.

#### 10.5 Eventos de la orquestación y del equipo

`OrchestratorEvents.kt` convierte los eventos del orquestador en **líneas de texto** para la burbuja
(`OrchestratorEventLines`), no en pasos. `OrchestratorEventRows.kt` los pinta como filas. `OrchestratorStatus.kt`
dice quién trabaja (`TaskTone`, `taskStatusLook`). `SubagentTeam.kt` y `SubagentsCard.kt` llevan el equipo de
subagentes.

Los estados de informe que la app ya trata son `done_with_problems` (`OrchestratorStatus.kt`, `OrchestrationLiveLayout.kt`)
y los de la orquestación en vivo (`done`, `failed`, `stopped`). **El estado `done_with_patch_pending` (C-94 A, anunciado en
el tablón del equipo) no aparece todavía en `app/`**: si el servidor lo emite, la app lo mostrará con el tratamiento
genérico. Pendiente cuando C-94 llegue a la app.

---

### 11. Pantallas y componentes por función

Este apartado agrupa los 87 archivos de `ui/components/` y los 90 de `ui/` por función. Cada tabla lista **todos los
archivos** del grupo. Los nombres de funciones que ayudan a encontrar el punto de entrada aparecen en la columna
«Entrada».

#### 11.1 Chat: mensajes, burbujas y compositor

Archivos de `ui/`:

| Archivo (líneas) | Propósito | Entrada |
|---|---|---|
| `ChatMessageList.kt` (560) | lista de mensajes, búsqueda dentro del chat, seguir al final | `ChatMessageList`, `ChatMessageSearch`, `FollowChatEnd` |
| `ChatMessageRow.kt` (318) | una fila de mensaje con sus pasos, adjuntos, permiso y acciones | `ChatMessageRow`, `TaskStatusChip`, `splitQuote` |
| `ChatMessageActions.kt` (73) | acciones de un mensaje (copiar, citar, leer en voz alta) | `ChatMessageActions` |
| `ChatPlaceholder.kt` (19) | qué ocupa el área del chat (esqueleto, bienvenida, lista) | `ChatContent`, `chatContent` |
| `ChatComposerBar.kt` (389) | tarjeta del compositor: caja de texto, «+», modelo y modo, dictado, enviar/parar/Live | `ChatComposerBar`, `ModelModePill`, `ComposerVoiceButtons` |
| `ChatComposerInput.kt` (200) | la caja de texto con su tratamiento de dictado | `ChatComposerInput`, `ChatDictationWave` |
| `UserMessageBubble.kt` (146) | burbuja del usuario con imágenes, texto y acciones | `UserMessageBubble` |
| `AssistantTextBody.kt` (45) | texto de una respuesta, con el aviso de «parado» | `AssistantTextBody` |
| `AssistantMessageParts.kt` (229) | partes de la burbuja: avatar, plan, subagentes, aviso de parada | `AssistantAvatar`, `ChecklistCard`, `StoppedNotice`, `ArtifactChips` |
| `AssistantActionsRow.kt` (153) | fila bajo una respuesta: hora, escuchar, copiar, regenerar, tokens | `AssistantActionsRow` |
| `AssistantFollowUps.kt` (44) | lo que sigue a una respuesta: archivos editados, respuestas sugeridas, plan | `AssistantFollowUps` |
| `AgentStepsBlock.kt` (428) | la «píldora» de pasos de un turno y la lista que se despliega | `AgentStepsBlock`, `AgentStepRow`, `StepDetailPanel` |
| `StepEntry.kt` (48) | una entrada de la lista de pasos: un paso o un grupo de herramientas en paralelo | `StepEntry`, `groupParallelSteps` |
| `StepsSummary.kt` (35) | qué hicieron los pasos (UX-2), en el orden de la píldora | `StepsSummary`, `stepBreakdown` |
| `ParallelStepsGroup.kt` (110) | grupo de herramientas que corrieron a la vez | `ParallelStepsGroup`, `parallelTitle` |
| `MessageExtras.kt` (468) | adjuntos e imágenes de un mensaje, tarjeta de ejecución interrumpida, miniaturas | `UriThumbnail`, `RemoteThumbnail`, `FullScreenImageDialog` |
| `MessageCards.kt` (294) | tarjetas dentro de una respuesta: propuesta de cambio de Git, permiso, archivos descargables | `SandboxDraftCard`, `PermissionCard`, `DownloadableFilesList` |
| `MessageTime.kt` (86) | la hora de los mensajes y los pasos; la «aurora» de la voz | `MessageTimeLabel`, `formatElapsed`, `AuroraFollowingVoice` |
| `ConversationMeters.kt` (159) | tokens, medidor de contexto y sus diálogos; vínculos entre conversaciones relevadas | `TokenBar`, `TokenDetailDialog`, `TaskLinksBar` |
| `EditedFilesCard.kt` (220) | qué archivos cambió un turno y la tarjeta que los lista | `EditedFilesCard`, `extractEditedPaths`, `turnStat` |
| `BatchSummaryLine.kt` (56) | la línea de resumen de un lote del orquestador (C-51) | `batchLine` |
| `ErrorText.kt` (36) | traduce un fallo técnico a qué pasó y qué hacer | `readableError` |
| `RunningTurn.kt` (25) | si un mensaje ya en pantalla es el turno en curso (para no duplicarlo) | `isSamePrompt`, `messagesBeforeRunningTurn` |
| `FoldIcon.kt` (12) | icono de plegar y desplegar | `foldIcon` |
| `ImageFiles.kt` (13) | qué rutas son imágenes que el visor puede dibujar | `isImagePath`, `imageSampleSize` |
| `ListIdentity.kt` (21) | identidad estable de una fila de lista | `ListIdentity` |
| `LiveFoldRules.kt` (34) | reglas de pliegue de la vista «Worktree» (igual que en la web) | `liveFoldDefault`, `liveNewestFirst` |
| `RememberedState.kt` (218) | estado recordado (pliegues, anchuras) con almacén de preferencias o de memoria | `RememberedStore`, `PrefsRememberedStore`, `RememberedChoices` |

**Trampa de este grupo** (ver §18): el compositor no muestra la memoria de contexto; va en el pie de la respuesta (`ConversationMeters`).

#### 11.2 Barras, avisos y colas sobre el compositor

| Archivo (líneas) | Propósito | Entrada |
|---|---|---|
| `MainBottomBar.kt` (169) | todo lo que va bajo el chat: cola, adjuntos, sugerencias, avisos, barras de estado y compositor | `MainBottomBar` |
| `ComposerNotices.kt` (190) | avisos sobre el compositor: propuestas, avisos del dueño, conversación larga, pista de tarea | `ProposalHintBar`, `OwnerNoticeBar`, `CompactHintBar`, `TaskHintBar`, `BackgroundRunBar` |
| `RunStatusBar.kt` (537) | la barra sobre la entrada cuando el agente espera algo: preguntas, permisos y visores de diffs | `QuestionCard`, `ReplyToBar`, `QuoteBar` |
| `QueuedPromptsBar.kt` (146) | mensajes en espera, con pausar, editar, enviar ya y quitar | `QueuedPromptsBar` |
| `QueuedMessageEditor.kt` (165) | editor de un mensaje en espera (texto y adjuntos) | `QueuedMessageEditor` |
| `PendingAttachmentsRow.kt` (145) | miniaturas y chips de lo que se va a adjuntar | `PendingAttachmentsRow` |
| `AttachmentSheet.kt` (258) | hoja «+» con las fuentes de adjuntos (cámara, galería, archivo, carpeta del proyecto) | `AttachmentSheet` |
| `SlashMentionMenu.kt` (165) | sugerencias de comandos de barra, prompts guardados y `@archivo` | `SlashMentionMenu` |
| `SuggestedReplies.kt` (55) | chips de respuestas sugeridas (si el ajuste lo permite) | `SuggestedReplyChips`, `suggestedReplies` |
| `PlanBar.kt` (96) | barra del plan del agente (pasos hechos y pendientes) | `PlanBar`, `planPending` |
| `QuestionAnswers.kt` (33) | cómo se combinan las respuestas a varias preguntas | `combinedAnswers`, `questionReplyText` |
| `QuotaNotice.kt` (41) | texto del aviso de cuota agotada (C-59) | `quotaNoticeText`, `endedOutOfQuota` |
| `QuotaBarEntry.kt` (145) | un participante del orquestador con su cuota | `quotaBarEntries` |
| `QuotaFormatting.kt` (83) | la cuota que cuenta para el modelo activo y su ventana | `countedQuotaOf`, `quotaColor` |
| `ConversationBucket.kt` (21) | grupos de la lista de conversaciones (CAP-1) | `conversationBucket` |
| `PermissionQueue.kt` (40) | cola de peticiones de permiso, para mostrarlas una a una (la clase no tiene documentación propia; ver el código) | `PermissionQueue` |

#### 11.3 Cabecera, menús y navegación

| Archivo (líneas) | Propósito | Entrada |
|---|---|---|
| `MainScreen.kt` (219) | pantalla principal y `MainScreenBody`; el menú de «más» de un mensaje | `MainScreen`, `MessageMoreMenu` |
| `MainChatLayout.kt` (157) | el chat con su cajón: barra superior, área de mensajes, barra inferior y avisos | `MainChatLayout` |
| `MainChatArea.kt` (184) | área de mensajes: esqueleto, bienvenida o lista con búsqueda y botón de bajar | `MainChatArea` |
| `MainTopBar.kt` (250) | barra superior del chat: menú, chip de conexión, herramientas del proyecto, audio y acciones | `MainTopBar`, `TopBarConnectionChip` |
| `MainTopStrip.kt` (110) | tira de avisos flotantes sobre el chat | `MainTopStrip` |
| `MainDrawer.kt` (93) | cajón de conversaciones | `MainDrawer` |
| `components/NavigationDrawerContent.kt` (1 196) | contenido del cajón: motores, proyectos y conversaciones agrupados por estado; la marca de cada motor | `NavigationDrawerContent`, `engineMark` |
| `MainScreenEffects.kt` (162) | efectos de Compose de la pantalla (carga inicial, avisos de conexión, lista) | `MainScreenEffects`, `rememberChatList`, `ConnectionSnackbars` |
| `MainScreenOverlays.kt` (1 005) | hojas, diálogos y capas a pantalla completa de la pantalla principal | `MainScreenOverlays`, `MainExitConfirmation` |
| `MainScreenUi.kt` (76) | estado transitorio de los controles del chat, cada propiedad con su propio ámbito de lectura | `MainScreenUi` |
| `MainBack.kt` (22) | qué cierra el gesto «atrás» si no hay una hoja o capa encima | `mainBackTarget`, `MainBackTarget` |
| `MainLiveOverlay.kt` (81) | la pantalla de voz Live sobre el chat | `MainLiveOverlay` |
| `WelcomeState.kt` (290) | conversación vacía: bienvenida, acciones rápidas y el contorno de cuota del compositor | `EmptyWelcomeState`, `QuickActionChip`, `quotaOutline` |
| `LoroSnackbar.kt` (97) | aviso propio de la app con el loro y acción opcional | `LoroSnackbar`, `loroClipboard` |
| `NewDeviceAlert.kt` (69) | aviso de un dispositivo nuevo emparejado | `NewDeviceAlert` |
| `FreshShare.kt` (11, en la raíz del paquete) | ¿es un envío «recién compartido»? | `isFreshShare` |

#### 11.4 Orquestador

| Archivo (líneas) | Propósito | Entrada |
|---|---|---|
| `OrchestratorController.kt` (684) | seguir una orquestación en el chat: eventos, mensajes, planes, relevos, principal | `OrchestratorController` |
| `OrchestratorEvents.kt` (135) | eventos del orquestador como líneas de la burbuja | `OrchestratorEventLines`, `ReportFacts` |
| `OrchestratorEventRows.kt` (215) | filas de eventos y su detalle | `OrchestratorEventRows` |
| `OrchestratorQueued.kt` (28) | seguir un mensaje del orquestador que estaba en la cola del servidor | `followQueuedOrchestration` |
| `OrchestratorReattach.kt` (254) | cuándo y cómo reenganchar una orquestación (SSE y `after_seq`) | `ReattachStep`, `reattachStep`, `StreamSeen` |
| `OrchestratorStatus.kt` (109) | quién trabaja en la orquestación (A1) | `OrchestratorStatus`, `TaskTone`, `taskStatusLook` |
| `OrchestratorSimpleSetup.kt` (74) | el asistente sencillo de configuración del orquestador | `OrchestratorSimpleSetup` |
| `OrchestrationLiveController.kt` (282) | la vista «Live» de una orquestación y la tarjeta de equipo sobre el chat (CAP-12) | `OrchestrationLiveController`, `liveBadgeCount` |
| `OrchestrationLiveGraph.kt` (98) | grafo de carriles de tareas: filas, líneas y columnas | `liveGraphRows`, `LiveGraphRow` |
| `OrchestrationLiveLayout.kt` (361) | estados de las tareas, su color y sus palabras | `liveState`, `LiveStateInfo`, `liveTaskStateWords` |
| `OrchestrationVersionsController.kt` (56) | versiones de una orquestación: vista previa y aplicación | `OrchestrationVersionsController` |
| `OrchestratorConfigController.kt` (191) | ajustes del orquestador: perfiles, contexto y sugerencias | `OrchestratorConfigController` |
| `OrchestratorBarSection.kt` (34) | la tira del orquestador sobre el compositor: equipo, contexto y versiones | `OrchestratorBarSection` |
| `ConversationTeamController.kt` (100) | el equipo de una conversación | `ConversationTeamController` |
| `components/OrchestratorBar.kt` (468) | barra del orquestador: quién trabaja, cuánto llena está el principal, lotes | `OrchestratorBar`, `BatchesButton` |
| `components/OrchestratorScreen.kt` (543) | ajustes del orquestador (pantalla sencilla, CAP-29) | `OrchestratorConfigScreen`, `ProfileChips` |
| `components/OrchestratorSimpleSections.kt` (349) | partes de los ajustes sencillos: plantillas, «Cómo funciona», «Avanzado» | `TemplateChoices`, `HowItWorksSection`, `EffortChoices` |
| `components/OrchestrationLiveScreen.kt` (959) | pantalla completa de la orquestación en vivo | `OrchestrationLiveScreen`, `LiveSelection` |
| `components/OrchestrationLiveCards.kt` (464) | tarjetas de la vista en vivo: panel, cabecera, sección y cuerpo | `LiveCardPane`, `LiveSection` |
| `components/OrchestrationPlanCard.kt` (138) | plan que espera respuesta: aprobar, cambiar o cancelar | `PlanCardHost`, `PlanAction` |
| `components/OrchestrationVersions.kt` (304) | tarjetas de versiones: quién, qué se aplica y qué se descarta | `VersionsCardHost`, `versionsStatusText` |
| `components/OrchestrationCostViews.kt` (104) | coste y cuota de una orquestación | `LiveCostBlock`, `quotaText` |
| `components/TeamTalkViews.kt` (129) | respuesta a una pregunta del equipo y decisiones | `TeamAnswerDialog`, `LiveDecisionItem` |
| `components/BatchCards.kt` (102) | la hoja «Lotes»: una tarjeta por lote | `BatchCards`, `OutcomeBar` |
| `ui/SubagentsCard.kt` (188) | tarjeta de subagentes de un turno | `SubagentsCard`, `subagentsTitle` |
| `ui/SubagentsChip.kt` (91) | chip y hoja de subagentes | `SubagentsChip`, `SubagentsSheet` |
| `ui/SubagentTeam.kt` (81) | fusión de los subagentes que llegan en eventos | `subagentFromEvent`, `mergeSubagents` |
| `components/PullRequestCard.kt` (117) | pull request de la rama con sus comprobaciones y botones para crear y fusionar (CAP-16) | `PullRequestCard` |
| `components/ModelAgentSheet.kt` (632) | elegir modelo y agente del orquestador o de un chat; agrupa variantes de un mismo modelo | `ModelAgentSheet`, `groupBaseModels` |
| `ui/MainViewModelOrchestrator.kt` (42) | lo que el resto del chat pregunta al orquestador | `isOrchestrating` |

**Estado del orquestador en el ViewModel.** `OrchestratorUiState` (en `MainViewModel.kt`) guarda la orquestación
abierta: `currentId`, `messages`, `activity`, `running`, `permission`, `advice` (sugerencias de aptitud). El
orquestador es un motor más del chip de selección; sus burbujas y pasos son los del chat. Los eventos concretos
del orquestador son líneas, no pasos (CAP-11).

#### 11.5 Diffs, archivos y Git

| Archivo (líneas) | Propósito | Entrada |
|---|---|---|
| `ProjectFilesController.kt` (224) (ui) | diffs abiertos y su relectura durante un turno | `ProjectFilesController` |
| `components/DiffViewerSheet.kt` (870) | visor de diffs: archivos cambiados, comentarios de revisión (COD-01) y su envío al agente | `DiffViewerSheet`, `ChangedFileList`, `StatText` |
| `components/UnifiedDiffView.kt` (466) | un diff unificado pintado por filas, con intraline | `UnifiedDiffView`, `gitPath` |
| `components/GitHunkDiff.kt` (84) | diff con «preparar», «quitar de preparados» o «descartar» por bloque | `GitHunkDiff`, `ConfirmGitDialog` |
| `components/GitWorkspacePanel.kt` (496) | panel de Git: estado, historial, ramas y acciones | `GitWorkspacePanel`, `GitSection` |
| `components/GitSyncSection.kt` (119) | remoto, cambios guardados aparte y copias de trabajo (COD-09, COD-10) | `GitSyncSection` |
| `components/RepositoryPanel.kt` (918) | panel de repositorio: carriles de ramas y commits, con sus colores de carril | `RepositoryPanel`, `laneColor` |
| `components/FolderGroup.kt` (17) | carpeta de archivos cambiados, con sus líneas (CAP-14) | `FolderGroup`, `folderGroups` |
| `components/CheckpointsDialog.kt` (95) | turnos que cambiaron el proyecto con «volver a antes de este turno» | `CheckpointsDialog` |
| `components/ArtifactsPanel.kt` (161) | galería de artefactos del proyecto (CAP-23) | `ArtifactsPanel` |
| `components/PreviewAddress.kt` (53) | dirección de la vista previa de una web local | `PreviewAddress`, `address`, `title` |
| `components/WebPreviewScreen.kt` (371) | vista previa de una web del proyecto en tamaños de pantalla | `WebPreviewScreen`, `initialTabs` |
| `components/PathText.kt` (59) | ruta de archivo: tramos y elipsis desde el inicio | `StartEllipsisText`, `StatusText`, `looksLikePath` |
| `components/NewProjectFolderDialog.kt` (53) | nombre de la carpeta de un proyecto nuevo, con Git iniciado salvo que se desactive | `NewProjectFolderDialog` |

#### 11.6 Editor, espacio de trabajo y terminal

| Archivo (líneas) | Propósito | Entrada |
|---|---|---|
| `components/WorkspaceScreen.kt` (1 034) | espacio de trabajo: árbol de archivos, pestañas, búsqueda y edición | `WorkspaceScreen`, `WorkspaceTab`, `WorkspaceFilesState`, `SearchScope` |
| `components/WorkspaceUploads.kt` (45) | archivos que se suben al proyecto desde el teléfono | `PendingUpload`, `uploadFolder` |
| `components/CodeEditorView.kt` (209) | editor de código (WebView con el editor compartido con la web) | `CodeEditorView`, `CodeEditorController`, `StaticPreview` |
| `components/CodeFileViewerDialog.kt` (238) | visor de un archivo de código a pantalla completa, con zoom de dos dedos | `CodeFileViewerDialog`, `pinchZoomWithoutStealingScroll` |
| `components/CodeHighlighter.kt` (476) | colorea código para el visor de chat (sin WebView) | `CodeHighlighter`, `CodeKind`, `CodeToken` |
| `components/EditorExtras.kt` (110) | interruptores del editor (`EditorOptions`) | `EditorOptionsDialog`, `keepsDraft` |
| `components/ImageEditorScreen.kt` (244) | recortar y dibujar sobre una imagen del borrador | `ImageEditorScreen`, `loadBitmap` |
| `components/ImageMarks.kt` (87) | marcas sobre una imagen (punto, área, herramienta) | `Mark`, `Point`, `Area`, `MarkTool` |
| `components/ImageReviewScreen.kt` (154) | revisar imágenes antes de adjuntarlas | `ImageReviewScreen` |
| `components/ZoomableImage.kt` (119) | imagen con zoom y arrastre sin salir del borde | `ZoomableImage`, `clampPan` |
| `components/TerminalScreen.kt` (212) | terminal a pantalla completa | `TerminalScreen` |
| `components/TerminalWorkspacePanel.kt` (656) | panel de terminales: pestañas, perfiles, comandos y «archivo:línea» que abre el editor | `TerminalWorkspacePanel`, `TerminalTab` |
| `components/TerminalControls.kt` (135) | barra de teclas (Ctrl, Esc, flechas) y búsqueda en la terminal | `TerminalToolbar`, `TerminalKeys`, `TerminalSearchBar` |
| `components/TerminalText.kt` (135) | colores de la terminal y enlaces | `TerminalTheme`, `terminalTheme`, `terminalLinks` |
| `components/MermaidDiagramCard.kt` (423) | diagrama Mermaid en un WebView con su puente | `MermaidDiagramCard`, `buildMermaidHtml`, `MermaidJsBridge` |
| `components/RichBlockHost.kt` (250) | bloques enriquecidos de una respuesta (`loro-actions`) y su host | `RichBlockHost`, `RichBlockView` |
| `components/RichBlocks.kt` (155) | bloques `loro-chart` y `loro-actions` (CAP-22): modelo y lectura del JSON | `ChartSpec`, `RichActionKind` |
| `components/MarkdownText.kt` (510) | Markdown del chat: párrafos, listas, tablas y código | `MarkdownText`, `parseTableRow` |
| `components/LiveLongText.kt` (97) | texto largo en Live con «mostrar más» | `LiveLongText` |

#### 11.7 Conocimiento, memoria y skills

| Archivo (líneas) | Propósito | Entrada |
|---|---|---|
| `KnowledgeController.kt` (335) (ui) | qué proyecto usa la memoria y cómo se guarda cada respuesta | `knowledgeProjectFor`, `knowledgeAnswerFate` |
| `components/KnowledgeScreen.kt` (579) | pantalla de conocimiento: memorias, propuestas, skills y descubrir | `KnowledgeScreen`, `MemoryBudgetNotice` |
| `components/SkillDiscovery.kt` (284) | descubrir skills y MCP en el catálogo; instalar | `SkillDiscoveryTab`, `SkillCard` |
| `components/McpInstaller.kt` (315) | instalador de servidores MCP (C-100) | `McpInstaller`, `McpDiscoveryTab` |
| `components/McpScreen.kt` (130) | herramientas MCP y los comandos del proyecto (lint, tests, build, deploy) | `McpScreen` |
| `components/PromptTemplateDialog.kt` (87) | plantillas de prompt con variables automáticas | `PromptTemplateDialog`, `fillTemplate` |
| `components/PromptsSheet.kt` (373) | prompts guardados: lista, editar y usar | `PromptsSheet`, `PromptEditorDialog` |
| `components/RelaySheet.kt` (248) | pasar la tarea a otro motor (relevo) | `RelaySheet`, `RelayForm` |
| `components/ScheduledTasksScreen.kt` (285) | tareas programadas: crear, editar, activar y ejecutar | `ScheduledTasksScreen`, `scheduleText` |
| `components/NotesActions.kt` (94) | notas, resumen y título de una conversación | `NotesActions`, `ConversationNotesDialog` |
| `ui/MainViewModelKnowledge.kt` (243) | cuotas, pistas y ejecuciones interrumpidas | `dismissQuotaOffer`, `resumeAfterQuota` |

#### 11.8 Ajustes, estado, métricas y mantenimiento

| Archivo (líneas) | Propósito | Entrada |
|---|---|---|
| `components/ClientSettingsPages.kt` (905) | ajustes del cliente: resumen en tarjetas de dos columnas (`DashboardTile`), páginas, interruptores | `ClientSettingsPage`, `SettingsSection` |
| `components/SettingsAndStatusScreen.kt` (1 229) | páginas con pantalla propia (Actualizaciones, MCP, Almacenamiento), servidores y registros | `SettingsAndStatusScreen`, `NodeEditorDialog`, `SwitchRow` |
| `components/SettingsHit.kt` (54) | búsqueda en Ajustes: a qué página lleva cada resultado (UX-14) | `searchSettings`, `SettingsHit` |
| `components/UpdatesScreen.kt` (185) | actualizaciones: la app, el servidor y los CLI de los motores | `UpdatesScreen` |
| `components/MaintenanceScreen.kt` (143) | almacenamiento del servidor y diagnóstico | `MaintenanceScreen`, `sizeText` |
| `components/MetricsScreen.kt` (260) | estadísticas: relevos, rechazos por cuota, delegaciones y propuestas (solo conteos) | `MetricsScreen` |
| `components/ServerNodeIcon.kt` (92) | iconos de los nodos (Servidor, portátil, nube…) | `ServerNodeIcon`, `serverIconVector` |
| `components/NotConnectingSheet.kt` (46) | qué mirar cuando no se llega al servidor, con un resumen para pedir ayuda | `NotConnectingSheet` |
| `components/StatusMark.kt` (80) | marca de estado (del que más pide atención al que menos) | `StatusMark`, `engineState`, `SquaresLoader` |
| `components/HelpBox.kt` (52) | ayuda plegable paso a paso; los comandos se copian para ejecutarlos en el servidor | `HelpBox` |
| `components/NotificationPrimer.kt` (46) | antes de pedir permiso de avisos, explicar qué son y enseñar uno (UX-18) | `NotificationPrimer` |
| `components/VoiceSettings.kt` (382) | ajustes de voz: voz de lectura, velocidad, tono, silencio y voces del servidor | `VoiceSettingsPage`, `VoiceCard` |
| `components/SpeechOnMac.kt` (112) | voces neuronales descargadas en el servidor, compartidas por las filas de ajustes | `SpeechModelsState`, `SpeechModelRow` |
| `components/Recency.kt` (141) | orden de las listas (reciente, nombre…) y su etiqueta de último uso | `SortMode`, `sortedBy`, `lastUseLabel`, `SortPrefs` |
| `ui/MainSettingsPage.kt` (137) | la página de Ajustes con sus páginas abiertas desde el resumen | `MainSettingsPage` |

#### 11.9 Live y voz en pantalla

| Archivo (líneas) | Propósito | Entrada |
|---|---|---|
| `components/LiveVoiceOverlay.kt` (606) | pantalla de Live: fase, transcripción, pausa y envío con cuenta atrás | `LiveVoiceOverlay`, `LivePhase`, `PauseStepper` |
| `components/LiveFolds.kt` (153) | pliegues de Live (recordados) | `LiveFolds`, `rememberLiveFolds`, `LiveFoldHeader` |
| `components/LiveTaskTools.kt` (202) | reloj de tarea en Live y el botón de parar | `LiveTaskTools`, `rememberLiveClock`, `LiveStopIcon` |
| `components/TeamTalkViews.kt` (129) | respuesta a una pregunta del equipo | `TeamAnswerDialog` |
| `ui/LiveFoldRules.kt` (34) | reglas de pliegue (igual que la web) | `liveFoldDefault` |
| `ui/MainViewModelVoice.kt` (295) | dictado, modo Live, pausas y envío desde la voz | `toggleDictation`, `startLiveMode` |
| `ui/ParrotState.kt` (112) | estados del loro (posturas) según el turno | `ParrotState`, `parrotLoops`, `parrotMoves` |

#### 11.10 Iconos, marca y utilidades visuales

| Archivo (líneas) | Propósito | Entrada |
|---|---|---|
| `components/ColorParrot.kt` (572) | el loro a color: capas y marcas (`ParrotShape`, `ParrotPart`) | `ParrotLayer`, `MarkPart` |
| `components/ParrotPaths.kt` (47) | trazados del loro en SVG convertidos a `Path` | `ParrotPaths` |
| `components/LoroLoadingBar.kt` (59) | barra de carga de la app; no aparece si la espera es corta | `LoroLoadingBar` |
| `components/Skeletons.kt` (93) | esqueletos de carga | `ListSkeleton`, `ChatSkeleton` |
| `components/GeminiAuroraBackground.kt` (171) | fondo de aurora | `GeminiAuroraBackground` |
| `components/SwipeAway.kt` (46) | aviso que se aparta arrastrando | `Modifier.swipeAway` |
| `components/FullScreenLayer.kt` (87) | capa a pantalla completa propia de la actividad (no `Dialog`) | `FullScreenHost`, `FullScreenLayer` |
| `components/LoroSheets.kt` (713) | hojas de Loro: `LoroBottomSheet` y la hoja de acciones del chat | `LoroBottomSheet`, `ChatActionsSheet` |
| `components/LoroComponents.kt` (659) | controles propios: botones, campos, interruptores, deslizadores, segmentados, casillas | `LoroTextButton`, `LoroTextField`, `LoroSwitch`, `LoroSlider`, `LoroSegmented`, `LoroCheckbox` |
| `components/LoroIcons.kt` (45) | iconos de Loro (los que no son de Material) | — |

**Controles propios.** Los controles de Loro están en `LoroComponents.kt` (§3.3 y §14). `LoroSegmented` no parte la
píldora en dos líneas: si las opciones no caben, cada una pasa a píldora suelta (regla del proyecto).

#### 11.11 Notificaciones y avisos en pantalla

Ver §13 para el servicio, los canales y las acciones de permiso. En pantalla:
`ComposerNotices.kt`, `NotificationPrimer.kt`, `LoroSnackbar.kt` y `MainTopStrip.kt` (chips de aviso).

---

### 12. Voz (`voice/`)

Catorce archivos (≈2 200 líneas). La voz tiene tres piezas: **dictado** (el audio del usuario se convierte en
texto), **lectura** (el texto del agente se habla) e **interrupción** (el usuario habla mientras el agente habla y
se para). El **modo Live** las combina en una conversación.

#### 12.1 Tabla de archivos

| Archivo (líneas) | Propósito | Clases clave |
|---|---|---|
| `VoiceManager.kt` (178) | fachada única para la UI: dictado, lectura, interrupción y ajustes de voz | `VoiceManager` |
| `VoiceDictation.kt` (415) | dictado: reconocedor del sistema o grabación WAV enviada al servidor; detiene al terminar la frase | `VoiceDictation`, `TRANSCRIBE_TIMEOUT_MS` |
| `DictationSession.kt` (82) | una sesión de dictado: tiempo de gracia para empezar, silencio que cierra la frase y frases sin terminar | `DictationSession`, `START_GRACE_MS`, `unfinishedExtraMs` |
| `MacRecording.kt` (129) | grabación del micrófono en bloques para detectar el fin de la frase (`SpeechEndDetector`); conserva un poco de silencio | `SpeechEndDetector` |
| `SpeechPlayback.kt` (391) | lectura en voz alta: `TextToSpeech` del sistema o `MediaPlayer` con audio del servidor; cola de frases | `SpeechPlayback`, `LocalVoiceOption` |
| `SpeechStreamBuffer.kt` (136) | troceado de la respuesta en streaming en frases para leerlas mientras llegan | `SpeechStreamBuffer` |
| `SpeechText.kt` (79) | limpia lo que no se debe leer (bloques internos de Loro, propuestas, marcas de archivo) | `withoutInternalBlocks`, `proposalStart` |
| `SpeechAudioFocus.kt` (65) | pide y suelta el foco de audio (otras apps callan mientras Loro habla) | `SpeechAudioFocus` |
| `BargeInDetector.kt` (37) | detecta voz del usuario sobre el audio que suena (interrupción) | `BargeInDetector` |
| `VoiceBargeInMonitor.kt` (182) | vigila el micrófono durante la lectura para interrumpir; desactivado con salidas que devuelven el eco | `VoiceBargeInMonitor`, `isEchoingOutput`, `interruptionNeedsCare` |
| `VoiceCommand.kt` (94) | órdenes dichas en voz alta que la app resuelve sin turno del agente (repetir, saltar, ir a un sitio) | `VoiceCommand`, `parseVoiceCommand`, `spokenLocalSummary` |
| `PermissionVoice.kt` (50) | qué significa una respuesta hablada para un permiso pendiente | `VoiceDecision`, `voicePermissionDecision` |
| `VoiceDictionary.kt` (26) | correcciones de palabras que el reconocedor suele fallar | `VoiceDictionary` |
| `VoiceTimeline.kt` (34) | marcas de tiempo del recorrido de la voz (diagnóstico de latencia) | `VoiceTimeline` |

#### 12.2 Flujos

**Dictado.** El usuario pulsa el micrófono → `VoiceManager.startDictation` → `VoiceDictation` abre
`SpeechRecognizer` (si el sistema lo ofrece) o graba WAV y lo envía a `POST /speech/transcribe`
(`api.transcribe`, `audio/wav`, con `TRANSCRIBE_TIMEOUT_MS`). El resultado llega a `applyDictationResult`. Si el
ajuste de envío automático está activo, el texto se envía tras la cuenta atrás (`MAX_SEND_COUNTDOWN_SECONDS = 3`).

**Lectura.** `speakNext` y `speakOneShot` encolan frases en `SpeechPlayback`. Hay dos motores:

- `TextToSpeech` del sistema (la voz local elegida en Ajustes, `localVoiceName`; si falta el idioma, se prefiere
  una voz en español de España).
- Voz neuronal del servidor (`useNeuralVoice`): `api.fetchTtsAudioBytes` descarga el audio (máximo 8 MB por frase)
  y `MediaPlayer` lo reproduce; la siguiente frase se precarga.

Cada parada sube un contador: lo que se empezó antes de la parada se descarta, no se reproduce tarde (ADR-04).

**Interrupción.** Mientras suena la lectura, `startBargeInMonitor` escucha el micrófono. Si detecta voz, para la
lectura. Pero si la salida de audio devuelve el sonido al micrófono (Bluetooth, coche, altavoz externo), la app no
interrumpe, porque se oiría a sí misma (`isEchoingOutput`).

**Live.** `startLiveMode` activa la conversación continua: dictado con silencio configurable (`speech_silence_seconds`,
1 s por defecto con el valor de `DEFAULT_SPEECH_SILENCE_SECONDS = 1.5 f`, rango 1–8 s), envío con cuenta atrás,
lectura de la respuesta y reanudación del micrófono (`resumeLiveListeningIfIdle`). `handsFreeLive` mantiene el
micrófono al volver a la app; `keepScreenOnLive` mantiene la pantalla encendida.

**Permiso por voz.** `voicePermissionDecision` acepta solo palabras explícitas para aprobar o denegar; un «sí»
suelto no aprueba (ver `TranslationTest`). `answerExecutorPermission` y `respondPermission` envían la decisión por
`POST /chat/permission`.

#### 12.3 Trampas de voz

- El silencio de Ajustes se guarda como `Float` en DataStore, limitado a 1–8 s (`coerceIn`). `VoiceDictation` arranca con
  4 s (`speechSilenceSeconds = 4.0f`), pero el valor de Ajustes lo sustituye al aplicarse; el valor por defecto de
  Ajustes es 1,5 s.
- Las respuestas de Live son breves: el cliente pide `voice_mode` en el envío (VOZ-06); no se debe quitar.
- El texto con bloques internos (`[[LORO:…]]`, propuestas de memoria, marcas `[[SEND_FILE:…]]`) no se lee: `SpeechText` lo filtra.

---

### 13. Notificaciones, servicio en primer plano y atajos (`util/`)

Diez archivos (≈900 líneas).

#### 13.1 Tabla de archivos

| Archivo (líneas) | Propósito | Clases clave |
|---|---|---|
| `TaskMonitorService.kt` (304) | servicio en primer plano que sigue una tarea con la app en segundo plano y avisa de su final, de permisos y de cuotas | `TaskMonitorService` |
| `NotificationHelper.kt` (161) | canales y avisos de tareas terminadas y decisiones pendientes; descarta avisos vistos | `NotificationHelper`, `isSeen` |
| `PermissionActionReceiver.kt` (68) | botones «Permitir» y «Denegar» de la notificación de permiso | `PermissionActionReceiver` |
| `LiveTileService.kt` (39) | mosaico de Ajustes rápidos «Hablar» | `LiveTileService` |
| `LiveShortcuts.kt` (34) | atajos de la app hacia Live (ver el código) | `LiveShortcuts` |
| `StepUp.kt` (47) | confirmación biométrica o de bloqueo para acciones arriesgadas (opcional) | `StepUp` |
| `LocalDiagnostics.kt` (27) | registro local de diagnóstico de la app | `LocalDiagnostics` |
| `CatchingNonCancellation.kt` (20) | `runCatching` que no se traga la cancelación de corrutinas | `catchingNonCancellation` |
| `SharedUriGuard.kt` (13) | solo se aceptan URIs compartidas de tipos permitidos | `isSharedUriAllowed`, `allowedShared` |
| `ThumbnailCache.kt` (27) | caché de miniaturas con tamaño de muestra | `ThumbnailCache`, `sampleSizeFor` |

#### 13.2 Servicio de seguimiento (`TaskMonitorService`)

- **Cuándo arranca:** `setAppForeground(false)` llama a `TaskMonitorService.start(...)` si `isStreaming` es
  verdadero. Se pasan la URL, el token, la huella, el nodo, el turno y las opciones de aviso.
- **Qué hace:** cada 3 s pide `GET /status` (`api.fetchStatus`) y actualiza una notificación en curso
  (`ONGOING_ID = 2001`). Con `POST_PROMOTED_NOTIFICATIONS` puede subir a «Live Update» en Android 16
  (`android.requestPromotedOngoing`); el dueño puede desactivar la pastilla.
- **Cuándo se para:** al volver a primer plano (`stop`), al terminar el turno, o por límites:
  `MAX_WATCH_MS = 2 h`, y `MAX_FAILED_CHECKS = 40` (unos dos minutos sin llegar al servidor).
- **Tipo de servicio:** `dataSync`, declarado en el manifest (`foregroundServiceType="dataSync"`). Android 14+
  exige el tipo; sin él, `startForeground` falla.
- **Avisos según estado:** `pendingNotice(pendingKind, status)` decide qué aviso sale: permiso pendiente, pregunta
  o terminado. `isPermissionWait` distingue la espera de permiso.

**Trampa:** `TaskMonitorService.start` se llama cuando la app pasa a segundo plano (`setAppForeground(false)`), y
Android 12 y posteriores limitan arrancar un servicio en primer plano desde segundo plano. Si el sistema lo rechaza,
la tarea no se sigue con la app fuera. **Pendiente de verificar en dispositivo** (no hay prueba instrumentada que lo cubra).

#### 13.3 Canales y avisos (`NotificationHelper`)

| Canal | Identificador | Para qué |
|---|---|---|
| Tareas | `loro_tasks` («Loro tasks») | aviso de tarea terminada (`TASK_NOTICE_ID = 3002`) y estado en curso |
| Decisiones | `loro_decisions` («Decision requests») | permisos y preguntas pendientes (`DECISION_NOTICE_ID = 3001`) |

El canal de tareas conserva su identificador antiguo para no perder la configuración de avisos de quien ya lo
tenía. `ensureChannel` crea los canales.

`notifyTaskFinished` avisa al terminar una tarea, salvo que la conversación esté en pantalla (`isSeen`). Al abrir
una conversación, `dismissSeen` quita sus avisos.

**Acciones de permiso.** Un aviso de permiso tiene dos botones: `ACTION_ALLOW` y `ACTION_DENY`
(`dev.sergiomoral.loro.PERMISSION_ALLOW` / `…_DENY`). `PermissionActionReceiver` lee `request_id` y `node_id` del
intent, busca el nodo y llama a `postPermissionDecision`. Si el nodo ya no existe, no hace nada.

#### 13.4 Mosaico y atajos

- `LiveTileService` (`TileService`): mosaico de Ajustes rápidos. Al tocarlo abre Live en el último proyecto, después de
  desbloquear el teléfono (IDEA-09).
- `LiveShortcuts`: atajos de la app hacia Live; el alias `StartLive` del manifest abre `MainActivity` con Live.

#### 13.5 Paso de seguridad (`StepUp`)

`StepUp.attach(activity)` se llama en `MainActivity.onCreate`. `StepUp.ask(reason, onConfirmed)` abre un
`BiometricPrompt` con `BIOMETRIC_WEAK` o `DEVICE_CREDENTIAL` (huella, cara o bloqueo de pantalla). Lo usa
`MainViewModel` antes de las acciones arriesgadas si `confirmRisky` está activo en los ajustes del cliente. **Está
apagado por defecto** (S3, ver `ClientSettingsPages.kt:573`).

---

### 14. Temas, iconos y el loro animado

#### 14.1 Temas (`ui/theme/Theme.kt`, 829 líneas)

Un solo archivo con:

- **Tokens** `Gemini*` (colores de superficie, texto, contorno, azul de acento, error). `LoroPalette` agrupa
  los tokens de una paleta; `DarkLoroPalette` y `LightLoroPalette` son la paleta por defecto.
- **Paletas** (`LoroColorThemes`, 10 paletas claro/oscuro): Loro, Dracula, One Dark, Nord, Tokyo Night, Catppuccin,
  Gruvbox, Solarized, Terminal Retro y Monokai Pro. `paletteId` elige una; si no existe, usa la primera.
- **Tipografías** (`LoroFontThemes`, 10 familias empaquetadas en `res/font/`, 15 archivos): `LoroSans` y `LoroMono`.
  **Nunca** `FontFamily.Monospace` ni `SansSerif`: la app usa sus fuentes.
- **Estilos** (`LoroStylePresets`, 6): combinan paleta, fuente y forma.
- **Iconos de la app** (`LoroBrandIcons`, 10 opciones; `"auto"` sigue la paleta).
- **Otros colores:** `LiveOrbIdleColors` (el orbe de Live en reposo) y `BranchLaneColors` (carriles de ramas).
- **`LoroParrotGlyph`**, `LoroParrotBrandIcon` y `LoroLiveParrotIcon`: el loro como `ImageVector` (§14.3).

Las pruebas `PaletteContrastTest` (contraste mínimo de texto sobre superficies) y `ThemeCatalogTest` (el catálogo
es coherente) vigilan la paleta. 

#### 14.2 Preferencias de tema

`theme_mode` (`dark` | `light`, por defecto `dark`), `theme_palette` (`loro` por defecto), `theme_font`
(`loro` por defecto), `theme_icon` (`auto`). `MainViewModel.setThemeMode` y `toggleLightDarkTheme` cambian el modo.
Los ajustes son del dispositivo (DataStore).

#### 14.3 El loro

El avatar del chat usa el loro a color de `branding/loro-cabeza.svg`. Lo dibujan `ColorParrot.kt` en Android
y `COLOR_PARROT` de `brand.js` en la web. `ParrotPaths.kt` usa la silueta de una tinta de `LoroParrotGlyph`
(`Theme.kt`), cuyos trazados se comparten con el icono monocromo web y el de la barra de menús del Mac.
`ParrotState.kt` define las posturas según el estado del turno (`ParrotState`, `parrotLoops`, `parrotMoves`),
con el mismo esquema `data-state` de la web (C-73).

`ServerNodeIcon.kt` tiene los iconos de los nodos. `LoroIcons.kt` tiene los iconos propios.
Los iconos de Material se usan como `Icons.Rounded.*` y `Icons.AutoMirrored.Rounded.*`, de 16 a 22 dp.

#### 14.4 Animación

`LoroLoadingBar` muestra la barra de carga solo si la espera supera un umbral (una espera corta no parpadea).
`GeminiAuroraBackground` es el fondo de aurora (`components/GeminiAuroraBackground.kt`). `MessageTime.kt` tiene la
«aurora» que sigue a la voz (`AuroraFollowingVoice`).

---

### 15. Internacionalización

#### 15.1 Cómo funciona

- **Idioma del código:** inglés. **Idioma de la interfaz:** español por defecto, inglés si el usuario lo elige. Los
  dos idiomas están en el mismo commit (regla del proyecto).
- **Catálogo:** `app/src/main/resources/loro_es.txt`, 2 201 líneas, con **2 186 entradas** `Inglés=>Español`.
  Las entradas con `~` son patrones con datos (`{}` se rellena). Se lee una sola vez al arrancar
  (`ui/i18n/Dictionary.kt`, `getResourceAsStream("/loro_es.txt")`).
- **`AppLanguage`** (`ui/i18n/AppLanguage.kt`): `choose(valor)` con `system`, que usa español si el idioma del móvil es
  `es` y inglés en otro caso. `SharedLanguage.kt` lo relaciona con el idioma que comparten los clientes del servidor.
  Dónde se guarda exactamente la elección: **pendiente de verificar**.
- **`tr(text)`** (`AppLanguage.kt:33`): devuelve la traducción si el idioma es español; el texto tal cual si es
  inglés o si no hay entrada. Usa un caché LRU de 2 000 entradas para los patrones.
- **`Text`** (`ui/i18n/Text.kt`): el `Text` de Material que traduce. Las pantallas lo importan; fuera de Compose se
  usa `tr()`.
- **Excepción:** los nombres del usuario (nombres de proyectos, de archivos) se pintan con el `Text` de Material,
  para que no se traduzcan.

#### 15.2 Pruebas de idioma

| Prueba | Qué verifica |
|---|---|
| `CoverageTest.fixedScreenTextsAreTranslated` | que cada texto fijo de pantalla tiene su traducción (falla si falta una) |
| `CoverageTest.screensWriteNoSpanishLiterals` | que las pantallas no escriben literales en español (deben pasar por `tr`) |
| `TranslationTest` | el español es el idioma por defecto; `tr("Cancel")` devuelve «Cancelar»; hay más de 800 entradas; las órdenes de voz funcionan en los dos idiomas; un «sí» suelto no aprueba un permiso |

#### 15.3 Lo que se queda en español a propósito

Como en el servidor y la web: textos de marcas y órdenes de voz (`VoiceCommand`, `PermissionVoice`), tablas de
traducción de `voice/` y los identificadores guardados. La lógica **nunca** compara frases visibles: compara
códigos (`X-Loro-Error`, `pendingKind`, `error_kind`).

---

### 16. Pruebas unitarias

Solo hay pruebas unitarias, en `app/src/test/java/dev/sergiomoral/loro/`. **115 archivos** `.kt`, JUnit 4 y
recursos en `app/src/test/resources/` (`conversation_team.json`, `orchestration_live.json`,
`orchestration_live_runs.json`). No hay `src/androidTest`.

| Paquete de prueba | Archivos | Qué cubren |
|---|---:|---|
| `data/` | 9 | preferencias del cliente, motores, cola, copia offline, ajustes del orquestador, PR, idioma compartido, preguntas del agente, archivos enviados por el principal |
| `network/` | 10 | cabeceras, cliente cancelable, comprobación de HTTP en claro (`CleartextGuard`), red del coche, reconexión WebSocket con carrera, descarga a disco, `ServerFeatures`, `NetworkMonitor`, `RequestActivity`, direcciones seguras (`UrlSafety`) |
| `qr/` | 2 | enlaces de emparejamiento y nodos escaneados |
| `ui/` | 54 | estado del chat, cola y pausa, reconexión, órdenes del orquestador (chains, eventos, reenganche, configuración sencilla, costes, versiones), diffs, traducción, voz, permisos, pasos, barras, cuotas, avisos |
| `ui/components/` | 21 | rutas de archivo y Git, bloques de código y su contraste, zoom del visor, colores del loro, grupos de conversaciones y carpetas, diagramas Mermaid, planes y versiones del orquestador, cuotas, preguntas, orden de listas y índice de ajustes |
| `ui/i18n/` | 2 | cobertura y traducciones |
| `ui/theme/` | 2 | contraste de paletas, catálogo de temas |
| `util/` | 5 | `catchingNonCancellation`, diagnóstico local, `SharedUriGuard`, notas de tarea, caché de miniaturas |
| `voice/` | 10 | barge-in, dictado, eco de la salida, bloques internos, grabación, permisos por voz, detalle de voz, texto de voz, órdenes, diccionario |

**Dónde están las pruebas que más protegen:** `ui/MainScreenUiSavedTest` (estado de la pantalla), `ui/QueuePauseTest` y
`ui/PermissionQueueTest` (cola y permisos), `ui/OrchestratorReattachTest` (reenganche de orquestaciones),
`network/CleartextGuardTest` (HTTP en claro), `network/UrlSafetyTest` (huellas y direcciones) y
`network/WebSocketRaceTest` (carrera entre sockets).

#### 16.1 Inventario de archivos de prueba

Todos los archivos `.kt` de `app/src/test` por paquete (el nombre sin extensión; la función de cada prueba está en su archivo):

| Paquete (bajo `dev.sergiomoral.loro`) | Archivos (n.º) | Nombres |
|---|---:|---|
| `data` | 9 | `AskUserQuestionTest`, `ClientPreferencesTest`, `EngineNamesTest`, `OfflineChatStoreTest`, `OrchestratorSettingsTest`, `PrincipalSentFilesTest`, `PullRequestMergeTest`, `QueueStoreTest`, `SharedLanguageTest` |
| `network` | 10 | `CancellableCallTest`, `CarNetworkTest`, `CleartextGuardTest`, `DownloadToDiskTest`, `LoroHeadersTest`, `NetworkMonitorTest`, `RequestActivityTest`, `ServerFeaturesTest`, `UrlSafetyTest`, `WebSocketRaceTest` |
| `qr` | 2 | `QrPairingLinkTest`, `ScannedNodeTest` |
| `ui` | 54 | `BatchSummaryLineTest`, `ChatPlaceholderTest`, `ChatScrollEndCountTest`, `ConnectionControllerTest`, `DraftStoreTest`, `EditedFilesExtractionTest`, `ErrorTextTest`, `FreshShareTest`, `ImageFilesTest`, `ImageMarksTest`, `IntralineDiffTest`, `KnowledgeProjectTest`, `ListIdentityTest`, `LoroSenderTest`, `MainBackTest`, `MainScreenUiSavedTest`, `OrchestrationCostTest`, `OrchestrationLiveTest`, `OrchestrationRunsTest`, `OrchestratorChainsTest`, `OrchestratorEventsTest`, `OrchestratorReattachTest`, `OrchestratorSimpleSetupTest`, `OrchestratorStatusTest`, `OwnerNoticeTest`, `ParrotStateTest`, `PathTextTest`, `PermissionQueueTest`, `PermissionReplayTest`, `PlanBarTest`, `PreviewAddressTest`, `PromptTemplateTest`, `QueuePauseTest`, `QuotaNoticeTest`, `RememberedStateTest`, `RetryStatusTest`, `ReviewFixesTest`, `RunningTurnTest`, `SendNowOrchestrationTest`, `SentFilesTest`, `SplitQuoteTest`, `StepEntryTest`, `StepTimeTest`, `StepsSummaryTest`, `SubagentTeamTest`, `SuggestedRepliesTest`, `TeamTalkTest`, `TerminalTextTest`, `ToolbarAudioStateTest`, `TrPatternTest`, `TranslatedTextImportTest`, `TurnChangesStatTest`, `UploadFolderTest`, `ZoomableImageTest` |
| `ui.components` | 21 | `CodeBlockContrastTest`, `CodeHighlighterTest`, `CodeViewerZoomTest`, `ColorParrotTest`, `ConversationBucketsTest`, `FileLinkTest`, `FolderGroupsTest`, `GitPathTest`, `MermaidDiagramTest`, `MisleadingLinkTest`, `ModelAgentSheetGroupTest`, `OrchestrationPlanCardTest`, `OrchestrationVersionsTest`, `OrchestratorQuotaBarsTest`, `PreviewNavigationTest`, `QuestionAnswersTest`, `QuotaScopeTest`, `RecencyTest`, `ReviewMessageTest`, `RichBlocksTest`, `SettingsIndexTest` |
| `ui.i18n` | 2 | `CoverageTest`, `TranslationTest` |
| `ui.theme` | 2 | `PaletteContrastTest`, `ThemeCatalogTest` |
| `util` | 5 | `CatchingNonCancellationTest`, `LocalDiagnosticsTest`, `SharedUriGuardTest`, `TaskNoticeTest`, `ThumbnailCacheTest` |
| `voice` | 10 | `BargeInDetectorTest`, `DictationSessionTest`, `EchoingOutputTest`, `InternalBlocksTest`, `MacRecordingTest`, `PermissionVoiceTest`, `SpeechDetailTest`, `SpeechTextTest`, `VoiceCommandsTest`, `VoiceDictionaryTest` |

Total: 115 archivos `.kt` de prueba.


**Cómo se lanzan:** `./gradlew --console=plain -q testPlayDebugUnitTest` (lo que hace `loro-check.sh test`). Son
pruebas de JVM (JUnit 4); el repositorio no tiene pruebas instrumentadas. La interfaz visual se revisa a mano con
el emulador o el móvil .

---

### 17. Firma y distribución

- **Firma de release:** el repositorio **no define** `signingConfigs` ni contiene un keystore ni `keystore.properties`
  (comprobado con `grep` sobre `app/build.gradle.kts`, `build.gradle.kts` y `settings.gradle.kts`). El flujo de
  firma del APK de entrega se hace fuera del repositorio. **Pendiente de verificar** dónde está el almacén de claves
  y quién lo gestiona.
- **Build de depuración:** `assemblePlayDebug` se firma con la clave de depuración por defecto de Android.
- **`release`:** `isMinifyEnabled = false` y `proguardFiles(getDefaultProguardFile(…), "proguard-rules.pro")`.
  **`app/proguard-rules.pro` no existe.** Mientras no se active la minificación, el archivo no se usa, pero
  cualquier intento de activarla fallará o quedará sin reglas. Riesgo registrado en §19.
- **Versión:** `versionCode` y `versionName` fijos en `app/build.gradle.kts`. El flavor `foss` añade `-foss` al nombre.
- **Actualizaciones:** `UpdatesScreen` muestra la versión de la app, del servidor y de los CLI de los motores; el permiso `REQUEST_INSTALL_PACKAGES` está declarado. Pendiente de verificar el flujo completo de descarga e instalación (no se han leído
  `UpdatesScreen` ni el servidor de actualizaciones en detalle).
- **Distribución del dueño:** el APK de `playDebug` se entrega a mano a su móvil.

---

### 18. Trampas conocidas
Cada trampa aparece con su síntoma y su solución. Las que vienen del código tienen referencia.
1. **Dos scroll anidados.** Un `LazyColumn` dentro de `verticalScroll` no tiene altura y rompe el layout. Un
   `verticalScroll` dentro de `LoroBottomSheet` (que ya hace scroll) cierra la app al abrir la hoja. Acota la altura
   (`heightIn(max = …)`) o quita el scroll extra.
2. **Diálogos a pantalla completa.** `Dialog` dibuja bajo la barra de navegación en Android 15. Usa
   `FullScreenLayer` / `FullScreenHost` (una capa en la actividad).
3. **`detectTransformGestures` sobre un scroll.** Se queda con todos los arrastres de un dedo. Usa un
   `awaitEachGesture` que consuma solo con dos dedos (`pinchZoomWithoutStealingScroll`).
4. **Controles de Material.** Compilación fallida por `checkVoxControls`. Usa `LoroComponents.kt`.
5. **Cierre al rotar.** Una rotación para y arranca la actividad; no debe reconectar ni repetir el último evento (ADV-13).
   La orientación se aplica en tiempo real desde `MainActivity` (`allowRotation`).
6. **Procesos atados a la conexión.** Un turno no debe morir porque el móvil se bloquee: el servidor sigue el turno y
   `TaskMonitorService` lo vigila; el reenganche lo recupera (`/status`).
7. **Mensaje del orquestador antes de tiempo.** Un mensaje del orquestador espera a tener su orquestación
   (`conversationId`) antes de subirse a la cola del servidor (C-105).
8. **Token cifrado ilegible.** Si el Keystore pierde la clave, `isUnreadable` distingue «sin token» de «token
    perdido». Al guardar Ajustes, un token ilegible no se borra en silencio (ADR-14).
9. **Huella fijada que cambia.** Si el servidor regenera el certificado, la app no conecta hasta volver a emparejar.
    No es un error de la app: es la protección.
10. **HTTP fuera de la red local.** `CleartextGuard` bloquea HTTP fuera de la red local y de la VPN, aunque la
    configuración de red lo permita.
11. **Socket que parece vivo.** Tras dormir, un socket puede estar muerto sin avisarlo. `probeSocket` envía un ping y
    reconecta si no llega respuesta en 2,5 s.
12. **Carrera entre sockets.** Un `onClosing` tardío de un socket viejo no debe cortar el nuevo (ADR-11): cada socket
    tiene su número de generación.
13. **Permiso ya no pendiente.** Si el servidor contesta `ok: false` a `POST /chat/permission`, la decisión llega
    tarde: se avisa, no se reintenta.
14. **Notificación de permiso con nodo borrado.** `PermissionActionReceiver` no hace nada si el nodo ya no existe.
15. **Cámara opcional.** `CAMERA` va con `uses-feature required=false`: la app se instala en dispositivos sin cámara. El escáner del flavor `foss` necesita el permiso; el de `play` usa el lector de Google.
16. **Compartir desde otra app.** Las URIs que llegan con `ACTION_SEND` pasan por `SharedUriGuard` (`isSharedUriAllowed`) antes de adjuntarse. El manifest acepta `*/*`, así que el filtro es el que decide.
17. **Copia offline de conversaciones de otro nodo.** La carpeta depende del hash del `nodeId`; al borrar un nodo,
    `deleteNode` borra su carpeta.
18. **Cola del servidor vs. cola local.** Son dos colas con el mismo nombre en la UI. Un mensaje puede estar en la
    local (sin subir) o en la del servidor (retenido o en espera). Mirar `queuePaused` y `serverQueuePaused` antes
    de decir «no se envió».
19. **Idioma.** Un texto nuevo sin entrada en `loro_es.txt` falla `CoverageTest`. Un literal en español en una pantalla
    falla `screensWriteNoSpanishLiterals`.
20. **Sin `FontFamily.Monospace`.** Usa `LoroMono` (regla de diseño).

---

### 19. Pendiente de verificar y riesgos

**Pendiente de verificar**

- **Firma de release:** dónde está el almacén de claves y cómo se firma el APK de entrega (§17). El repositorio no lo
  contiene.
- **`proguard-rules.pro` ausente:** `release` lo referencia y no existe. Mientras `isMinifyEnabled` sea `false` no
  afecta al build; si alguien lo activa, fallará o se quedará sin reglas. Riesgo bajo, deuda real.
- **`done_with_patch_pending` (C-94):** el estado de informe anunciado en el tablón no aparece en `app/`. Cuando el
  servidor lo emita, habrá que tratarlo como «pendiente» y no como fallo.
- **`UpdatesScreen` y el flujo de actualización:** no se han leído en detalle la descarga, la verificación del
  paquete ni la instalación.
- **`StepUp` y ajustes:** no se ha comprobado qué acciones piden confirmación biométrica además de las de
  `MainViewModel.kt:1571`.
- **`MacRecording.kt`:** el nombre sugiere grabación «para el Mac», pero el archivo graba en el móvil con
  `AudioRecord` y detecta el fin de frase. Se describe por lo que hace, no por el nombre.
- **Proporción de `TooManyFunctions`:** `MainViewModel.kt` y otras clases grandes están en la línea base; no se ha
  medido cuántas funciones privadas nuevas se añadieron desde la última línea base.
- **`MainUiState`:** tiene unos 140 campos. No se ha revisado si alguno es redundante con los estados de los
  controladores (riesgo de dos fuentes de verdad).

**Riesgos**

| Riesgo | Impacto | Mitigación actual |
|---|---|---|
| Un único archivo de 2 193 líneas (`LoroApiClient`) con 246 funciones | cambios difíciles de revisar y de probar | `detekt` y los tests de red; se recomienda trocearlo por dominio |
| `MainViewModel` con más de 1 800 líneas y unos 140 campos de estado | regresiones en flujos cruzados (cola, reconexión, voz) | extensiones por tema, tests de estado y de cola |
| Pruebas solo unitarias, sin instrumentadas | un fallo de render o de permisos del sistema no se detecta en CI | pruebas a mano con el emulador  |
| CI en Linux; pruebas que dependen de Android real no corren allí | un fallo específico de macOS o de un dispositivo llega tarde | `testPlayDebugUnitTest` en CI con JVM |
| Ajustes de voz con dos valores por defecto distintos (silencio 1,5 s en Ajustes; 4 s en `VoiceDictation`) | comportamiento sutil si el valor de Ajustes no se aplica | se usa el valor de Ajustes; revisar al tocar voz |

---

### 20. Comprobaciones realizadas en esta redacción

Esta sección describe lo que se hizo para escribir el capítulo. Los resultados de cada comprobación se resumen aquí.

- **Inventario de archivos:** `find app/src -name "*.kt"` y conteo por carpeta (115 archivos de test; 54 000 líneas de
  `main`; 5 742 de `test`).
- **Declaraciones de nivel superior:** se extrajeron con `grep` las clases, objetos y funciones de cada archivo para
  describir su propósito. La descripción de cada archivo se basa en su cabecera, sus declaraciones y el código leído
  en los puntos clave (ViewModel, cliente de red, cifrado, cola, reconexión, servicio, voz, i18n).
- **Archivos leídos en detalle:** `network/LoroApiClient.kt` (configuración, TLS, emparejamiento, WebSocket y terminal),
  `network/CarNetwork.kt`, `network/NetworkMonitor.kt`, `ui/ConnectionController.kt`, `ui/MainViewModel.kt` (estado,
  `init`, `setAppForeground`, `reconnectAndLoadContext`), `ui/MainViewModelQueue.kt` (`sendPrompt`, `flushOutbox`,
  `startStreamWatchdog`), `ui/MainViewModelEvents.kt` (tipos de evento), `data/SettingsRepository.kt`,
  `data/TokenCrypto.kt`, `data/QueueStore.kt`, `data/ChatModels.kt` (`QueuedPrompt`, `WsEvent`), `util/TaskMonitorService.kt`,
  `util/NotificationHelper.kt`, `util/PermissionActionReceiver.kt`, `util/StepUp.kt`, `voice/VoiceManager.kt`,
  `voice/SpeechPlayback.kt`, `voice/VoiceDictation.kt`, `qr/QrPairingParser.kt`, `ui/i18n/AppLanguage.kt`,
  `ui/i18n/Dictionary.kt`, `LoroApp.kt`, `MainActivity.kt` (intents, `onCreate`, orientación),
  `app/build.gradle.kts`, `gradle/libs.versions.toml`, `detekt.yml`, `detekt-baseline.xml`, `app/src/main/AndroidManifest.xml`,
  `app/src/foss/AndroidManifest.xml`, `.github/workflows/ci.yml`, `scripts/loro-check.sh`.
- **Verificaciones concretas:** `grep` de `signingConfig` y `keystore` (sin resultados en los gradle); existencia de
  `app/proguard-rules.pro` (no existe) y de `app/src/androidTest` (no existe); conteo de entradas de `loro_es.txt`
  (2 201 líneas, 2 186 con `=>`); conteo de entradas de la línea base de detekt (99 `<ID>`).
- **Otras comprobaciones:** `grep` de `done_with_patch` en `app/` (sin resultados: solo aparecen `done_with_problems`);
  recuento de campos de `MainUiState` (142 líneas `val` entre las líneas 87 y 283); rutas de la cola en `queueAction`
  (`PATCH`/`DELETE /queue/{id}`, `POST /queue/resume`, `DELETE /queue`); `network_security_config.xml` (configuración
  base en claro y comentario que remite a `UrlSafety.kt`); `qr/ScannedNode.kt` (`mergeScannedNode`, `confirmationFor`).
- **No se ha compilado ni ejecutado nada.** Este capítulo no cambia código ni lanza Gradle.


