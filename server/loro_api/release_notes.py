"""What is new, shown once after an update. Add an entry at the top with each delivery to the user."""

from __future__ import annotations

from typing import Any

from . import i18n

NOTES: list[dict[str, Any]] = [
    {
        "id": "0.9.0",
        "es": [
            "Autómatas: puestos que trabajan solos en una copia (secretario con parte diario, guardián de calidad, traducciones, seguridad), con límites que hace cumplir Loro.",
            "Libro de pruebas: cuando el agente dice «las pruebas pasan», ves el comando que lo demuestra, o por qué no puedes fiarte.",
            "Contrato de la tarea («+» → «Con contrato») y detective de bucles, que avisa si el agente repite el mismo fallo.",
            "Límites del sistema (Ajustes → Seguridad): el propio sistema sujeta a los motores en macOS y Linux.",
            "Trece motores más por ACP (Ajustes → Motores → «Más motores») y modelos locales con OpenCode.",
            "Las tareas largas guardan su estado y siguen tras un corte; Loro propone reglas a partir de tus correcciones.",
            "Más ajustes en Automatización, cada uno con su explicación, y Android gana los tipos de artefacto, las copias y la actualización automática.",
        ],
        "en": [
            "Bots: posts that work on their own in a copy (a secretary with a daily report, a quality guardian, translations, security), with limits Loro enforces.",
            "Proof book: when the agent says «the tests pass», you see the command that proves it, or why you cannot trust it.",
            "Task contract («+» → «With contract») and the loop detective, which warns you if the agent repeats the same failure.",
            "System limits (Settings → Security): the system itself holds the engines on macOS and Linux.",
            "Thirteen more engines through ACP (Settings → Engines → «More engines») and local models through OpenCode.",
            "Long tasks save their state and go on after a cut; Loro suggests rules from your corrections.",
            "More settings in Automation, each with its explanation, and Android gains the artifact kinds, the backups and the automatic update.",
        ],
    },
    {
        "id": "2026-12-18",
        "es": [
            "Windows: Loro arranca solo al iniciar sesión, y `loro` escrito en una consola sigue funcionando al cerrarla.",
            "Windows: las herramientas de Loro dejan de cortarse («Connection closed») con caracteres como → o ≤, y el reinicio desde la bandeja ya no se queda a medias.",
            "Windows: las copias de trabajo pueden compartir `node_modules` con el proyecto sin permisos de administrador.",
            "Una conversación hecha en una copia que ya no existe sigue en el proyecto en vez de dar error.",
            "Las órdenes para instalar Claude, Codex, OpenCode y Antigravity en Windows salen en los manuales.",
            "Voz española natural y sin internet (DaveFX, de Piper) como extra de la voz local; si falta un extra, Loro lo avisa y ofrece actualizar.",
            "La web en el móvil se ve mejor: herramientas en tema claro, adjuntos largos, preguntas del orquestador y bienvenida.",
        ],
        "en": [
            "Windows: Loro starts by itself when you log in, and `loro` typed in a console keeps running when you close it.",
            "Windows: Loro's tools no longer drop («Connection closed») on characters like → or ≤, and restarting from the tray no longer stops halfway.",
            "Windows: working copies can share `node_modules` with the project without administrator rights.",
            "A conversation made in a copy that no longer exists goes on in the project instead of failing.",
            "The commands to install Claude, Codex, OpenCode and Antigravity on Windows are in the manuals.",
            "A natural Spanish voice that works without internet (DaveFX, from Piper) as an extra of the local voice; if an extra is missing, Loro says so and offers to update.",
            "The web on a phone looks better: tools in the light theme, long attachments, the orchestrator's questions and the welcome screen.",
        ],
    },
    {
        "id": "2026-12-09c",
        "es": [
            "Live espera unos segundos antes de enviar, para cancelar o corregir lo que ha entendido.",
            "Elige qué se lee en voz alta: todo, el resultado o solo avisos.",
            "Di «qué me espera» y te lo cuenta sin gastar un turno.",
            "Dictado con Whisper en el Mac y una voz natural sin internet (Kokoro): se descargan en Ajustes, en Voz.",
            "Los ajustes de voz se reorganizan: cómo te escucho, cómo te hablo, modo Live y palabras.",
            "Botón de Ajustes Rápidos en el móvil e interrupción por voz en la web con auriculares.",
        ],
        "en": [
            "Live waits a few seconds before sending, so you can cancel or correct what it heard.",
            "Choose what is read aloud: everything, the result or only alerts.",
            "Say “what is waiting for me” and hear it without spending a turn.",
            "Dictation with Whisper on the Mac and a natural voice without internet (Kokoro): download them in Settings, under Voice.",
            "The voice settings are reorganised: how I hear you, how I speak to you, Live mode and words.",
            "A Quick Settings button on the phone and interrupting by voice on the web with headphones.",
        ],
    },
    {
        "id": "2026-12-09b",
        "es": [
            "Si una conversación no puede seguir porque el proyecto está ocupado o por el sandbox, ahora te explica el motivo y puedes continuar en una copia.",
            "Nueva opción: aprobar los cambios de las copias en Loro o dejarlos en una rama de Git.",
        ],
        "en": [
            "When a conversation cannot go on because its project is busy or because of the sandbox, it now says why and you can continue in a copy.",
            "New option: approve the changes of copies in Loro or leave them in a Git branch.",
        ],
    },
    {
        "id": "2026-12-09",
        "es": [
            "Editor de código completo en el móvil y la web, y un explorador de archivos mejorado.",
            "Terminal con color, búsqueda, enlaces, más teclas y aviso al terminar.",
            "Git: bajar cambios, apartarlos, acciones por bloque y copias de trabajo.",
            "Vista previa de tu web, edición de capturas y plantillas con variables.",
            "Ramificar una conversación, Comando K, lista de pasos y tareas programadas.",
        ],
        "en": [
            "A full code editor on phone and web, and a better file explorer.",
            "Terminal with colour, search, links, more keys and a notice when something ends.",
            "Git: pull, stash, single blocks and working copies.",
            "Preview of your web page, screenshot editing and templates with variables.",
            "Branch a conversation, Cmd+K, the list of steps and scheduled tasks.",
        ],
    },
]


def latest() -> dict[str, Any]:
    entry = NOTES[0]
    return {"id": entry["id"], "items": entry["en" if i18n.language() == "en" else "es"]}
