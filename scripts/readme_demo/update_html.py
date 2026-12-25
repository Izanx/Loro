#!/usr/bin/env python3
"""Puts the README screenshots (docs/screenshots) into the gallery of the self-contained HTML pages of docs/.

    update_html.py docs/loro-readme.html

The images go in as base64 JPEG (smaller than the PNGs), so each page stays a single file.
"""

from __future__ import annotations

import base64
import io
import re
import sys
from pathlib import Path

from PIL import Image

SHOTS = Path(__file__).resolve().parent.parent.parent / "docs" / "screenshots"
# file, width in the page, title, description (the pages are in Spanish; the captures show the English interface)
GALLERY = [
    ("01-hero.png", 1400, "El mismo chat en el ordenador y en el móvil", "La web y la app Android muestran la misma conversación, con los pasos del agente y los archivos que ha cambiado"),
    ("02-live.png", 540, "Modo Live manos libres", "Hablas, el agente trabaja y te responde, con pausa configurable y la opción de interrumpirlo con la voz"),
    ("03-working.png", 540, "Una tarea en curso, paso a paso", "Los pasos en directo (leer, editar, ejecutar), los archivos cambiados y el botón de detener"),
    ("04-diff.png", 540, "Diffs de Git en el móvil", "Revisión línea a línea de los cambios de una conversación y aprobación en un toque"),
    ("05-terminal.png", 540, "Terminal del proyecto con acciones rápidas", "Una consola en la carpeta del proyecto desde el teléfono, con botones para las pruebas y para arrancar"),
    ("06-handoff.png", 540, "Relevo a otro agente", "El resumen para el nuevo agente se puede leer y editar antes de enviarlo, con los secretos ocultos"),
    ("07-usage.png", 540, "Límites de uso de los cuatro motores", "Las ventanas de 5 horas y semanales de todos tus motores, lado a lado"),
    ("08-orchestrator.png", 1400, "El orquestador reparte el trabajo", "Un director divide el encargo entre ejecutores de distintos modelos, que trabajan a la vez; el diagrama muestra quién hizo qué"),
    ("09-knowledge.png", 1400, "Conocimiento compartido", "Memorias por proyecto y generales, y una propuesta de un agente esperando tu aprobación"),
    ("10-themes.png", 1400, "Tu aspecto", "La misma pantalla en tres temas de color distintos, con tipografías y estilos a elegir"),
    ("13-team.png", 1000, "Autómatas: un equipo de bots", "Cada puesto es un robot con su cara y su estado (en espera, te necesita, desactivado), su último parte, sus últimas actuaciones y lo que gastó hoy; arriba, las cifras del equipo"),
    ("15-bot.png", 1000, "La ficha de un bot", "Su último parte entero, su consumo con los tokens de la semana, su historial y su contrato, sin abrir la conversación"),
    ("14-proof.png", 1400, "El libro de pruebas", "Cuando el agente dice «pasan las 24 pruebas», la tarjeta enseña el comando de ese mismo turno que lo demuestra"),
    ("11-pairing.png", 1000, "Emparejar el móvil con un QR", "El código lleva la dirección del ordenador y un código de un solo uso: no hay que escribir nada"),
]
GRID = re.compile(r'      <div class="shots-grid">.*?\n      </div>\n\n(?=      <h2>Orquestador multi-motor)', re.S)
KNOWLEDGE_GRID = re.compile(r'      <div class="shots-grid" style="grid-template-columns:repeat\(auto-fit,minmax\(260px,1fr\)\);margin-top:0\.8rem">.*?\n      </div>\n\n(?=      <h2>)', re.S)
HEADING = re.compile(r'<h2>Capturas de (?:la app Android|Loro)</h2>\s*<p class="muted">.*?</p>', re.S)


def data_uri(name: str, width: int) -> str:
    image = Image.open(SHOTS / name).convert("RGB")
    if image.width > width:
        image = image.resize((width, round(image.height * width / image.width)), Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=82, optimize=True, progressive=True)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()


def card(name: str, width: int, title: str, description: str) -> str:
    return (
        f'        <div class="shot-card">\n          <div class="shot-frame">\n'
        f'            <img src="{data_uri(name, width)}" alt="{title}" />\n          </div>\n'
        f'          <div class="shot-meta">\n            <strong>{title}</strong>\n            <span>{description}</span>\n'
        f"          </div>\n        </div>\n"
    )


def update(path: Path) -> None:
    html = path.read_text(encoding="utf-8")
    grid = '      <div class="shots-grid">\n' + "".join(card(*item) for item in GALLERY) + "      </div>\n\n"
    html, count = GRID.subn(lambda _: grid, html, count=1)
    assert count == 1, f"{path}: gallery not found"
    html, count = HEADING.subn(
        '<h2>Capturas de Loro</h2>\n      <p class="muted">Un recorrido por Loro en Android y en la web, con un proyecto de demostración. '
        'Las capturas muestran la interfaz en inglés; Loro también está en español.</p>', html, count=1)
    assert count == 1, f"{path}: heading not found"
    html, _ = KNOWLEDGE_GRID.subn("", html, count=1)  # its pictures were the old ones; «Conocimiento compartido» above replaces them
    path.write_text(html, encoding="utf-8")
    print(f"{path}: {len(html) / 1024:.0f} KB")


if __name__ == "__main__":
    for target in sys.argv[1:] or sys.exit(__doc__):
        update(Path(target))
