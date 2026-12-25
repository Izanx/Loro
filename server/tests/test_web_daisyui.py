"""Reglas estáticas de la web con daisyUI: todo control es un componente de la librería.

Solo el color (--lo-*) y la tipografía son de Loro. Estas pruebas vigilan que no vuelvan los controles
con estilos a mano, ni clases de Tailwind armadas con partes (Tailwind las purgaría).
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WEB = REPO / "server/loro_api/web"
INPUT_CSS = REPO / "tools/tailwind-build/input.css"

SOURCES = sorted(
    [*WEB.glob("*.html"), *(WEB / "static").glob("*.js"), *(WEB / "static/chat").glob("*.js")],
    key=str,
)

# Botones de contenido (no controles de formulario): filas de lista propias, miniaturas y navegadores internos.
BUTTON_CONTENT_HOOKS = (
    "repo-branch", "repo-changes__button", "repo-item__main", "repo-group__head", "repo-link", "repo-file__row",
    "orch-live-person", "orch-live-chip", "image-thumb", "act-fold__head", "act-more", "lo-bot-tile",
)
FIELD_EXEMPT_IDS = ("prompt-input", "rp-console-input", "file-input", "live-cam-input")
FORBIDDEN = ("lo-modal__button", "lo-modal__actions", "lo-icon-action", "class=\"rp-tab\"", "conv-menu__item")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _flat(text: str) -> str:
    """Sustituye cada ${…} (también anidados) por ${}: así un `>` dentro de una plantilla no corta la etiqueta."""
    previous = None
    while previous != text:
        previous = text
        text = re.sub(r"\$\{[^${}]*\}", "\u0001", text)
    return text.replace("\u0001", "${}")


def _tags(text: str, name: str):
    text = _flat(text)
    for match in re.finditer(rf"<{name}\b([^<>]*)>", text):
        attrs = match.group(1)
        found = re.search(r'class="([^"]*)"', attrs)
        yield attrs, found.group(1) if found else ""


class WebDaisyUiTests(unittest.TestCase):
    def test_buttons_are_daisyui_components(self) -> None:
        bad = []
        for path in SOURCES:
            for attrs, cls in _tags(_read(path), "button"):
                if not attrs.strip() or "data-open" in attrs:
                    continue  # «<button>» en un comentario; o el título de una pestaña, que es el contenido de un .tab
                if (cls.startswith("${}") or "${}" in cls) and not re.search(r"rounded|bg-|border|px-|py-", cls) or "w-16 h-16" in cls:
                    continue  # la clase sale de LoroDialog.ui o de una variable local con «btn …»; miniaturas son contenido
                if re.search(r"\b(btn|tab|collapse-title)\b", cls) or any(h in cls for h in BUTTON_CONTENT_HOOKS):
                    continue
                bad.append(f"{path.relative_to(WEB)}: <button class=\"{cls[:70]}\">")
        self.assertEqual(bad, [], "Botones sin .btn ni .tab:\n" + "\n".join(bad))

    def test_fields_are_daisyui_components(self) -> None:
        bad = []
        kinds = {"input": r"\b(input|checkbox|radio|toggle|range|file-input)\b", "select": r"\bselect\b", "textarea": r"\btextarea\b"}
        for path in SOURCES:
            text = _read(path)
            for name, need in kinds.items():
                for attrs, cls in _tags(text, name):
                    if re.search(r'type="(hidden|submit|button|file)"', attrs) or "hidden" in cls.split() or "sr-only" in cls:
                        continue
                    if any(f'id="{i}"' in attrs for i in FIELD_EXEMPT_IDS):
                        continue
                    if re.search(need, cls) or cls.startswith("${}"):
                        continue
                    if "data-input" in attrs or "data-terminal" in attrs:
                        continue
                    if re.search(r"\b(grow|flex-1)\b", cls) and "border-0" in cls:
                        continue  # campo dentro de un contenedor .input de daisyUI
                    bad.append(f"{path.relative_to(WEB)}: <{name} class=\"{cls[:60]}\" {attrs.strip()[:50]}>")
        self.assertEqual(bad, [], "Campos sin su clase de daisyUI:\n" + "\n".join(bad))

    def test_dialog_ui_map_is_daisyui(self) -> None:
        text = _read(WEB / "static/dialog.js")
        block = text[text.index("const ui = {"): text.index("// A page area")]
        for key, needle in {
            "primary": "btn-primary", "secondary": "btn ", "danger": "btn-error", "input": "input-bordered",
            "select": "select-bordered", "area": "textarea-bordered", "close": "btn-square",
        }.items():
            line = next(row for row in block.splitlines() if row.strip().startswith(f"{key}:"))
            self.assertIn(needle, line, f"ui.{key} debe ser un componente de daisyUI")

    def test_legacy_control_classes_are_gone(self) -> None:
        bad = []
        for path in SOURCES:
            text = _read(path)
            for word in FORBIDDEN:
                if word in text:
                    bad.append(f"{path.relative_to(WEB)}: {word}")
        self.assertEqual(bad, [])

    def test_no_dynamic_daisyui_class_names(self) -> None:
        """`btn-${tipo}` se purga: la clase tiene que estar escrita entera (WEB-13)."""
        bad = []
        pattern = re.compile(r"(class(Name)?\s*[=:]\s*[\"'`][^\"'`]*|classList\.\w+\([^)]*)\b(btn|badge|alert|tab|toggle|input|select|textarea|join|menu|modal|card|loading)-\$\{")
        for path in SOURCES:
            for number, line in enumerate(_read(path).splitlines(), 1):
                if pattern.search(line):
                    bad.append(f"{path.relative_to(WEB)}:{number}")
        self.assertEqual(bad, [])

    def test_input_css_only_adds_colour_and_fonts(self) -> None:
        """input.css no escribe geometría: solo color, tipografía y el mínimo táctil de 44 px."""
        css = re.sub(r"/\*.*?\*/", "", _read(INPUT_CSS), flags=re.S)
        coarse = re.search(r"@media \(pointer: coarse\) \{.*\n\}", css, flags=re.S)
        outside = css.replace(coarse.group(0), "") if coarse else css
        geometry = re.compile(
            r"^\s*(?:padding|margin|border-radius|box-shadow|width|height|min-width|min-height|gap|border-width|display)\b[\w-]*\s*:",
            re.M,
        )
        allowed_lines = {"flex-wrap: nowrap;", "font-size: 1.125rem;"}
        offenders = [
            line.strip() for line in outside.splitlines()
            if geometry.match(line) and not any(a in line for a in allowed_lines)
        ]
        self.assertEqual(offenders, [], "input.css solo puede definir color y tipografía")
        self.assertIsNotNone(coarse, "falta la excepción táctil de 44 px")
        self.assertIn("2.75rem", coarse.group(0))


if __name__ == "__main__":
    unittest.main()
