"""What is new, shown once after an update. Add an entry at the top with each delivery to the user."""

from __future__ import annotations

from typing import Any

from . import i18n

NOTES: list[dict[str, Any]] = [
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
