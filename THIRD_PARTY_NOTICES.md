**English** | [Español](THIRD_PARTY_NOTICES.es.md)

# Loro third-party notices

Loro is open source (see `LICENSE`) and uses software and typefaces made by other people, each with its own license. Here are the ones that ship with Loro or that Loro downloads. The licenses are the ones each project declares; if you see a mistake, tell us (see `SECURITY.md` for the contact).

## Typefaces

They are served from Loro's own web page and ship inside the Android app; they are not requested from any external server.

| Typeface | License | Source |
|---|---|---|
| Alata, Fira Code, Geologica, IBM Plex Mono, IBM Plex Sans, Inter, Instrument Sans, JetBrains Mono, Literata, Plus Jakarta Sans, Source Code Pro, Space Grotesk, VT323 | SIL Open Font License 1.1 | [Google Fonts](https://fonts.google.com) and each family's repository. License text: <https://openfontlicense.org>; Geologica's is in `branding/fonts/OFL-geologica.txt` |
| Roboto Mono | Apache-2.0 | [Google Fonts](https://fonts.google.com/specimen/Roboto+Mono) |
| Ubuntu | Ubuntu Font Licence 1.0 | <https://ubuntu.com/legal/font-licence> |
| Material Symbols Outlined (icons) | Apache-2.0 | [Google Fonts](https://fonts.google.com/icons) |
| «brain-circuit» (the orchestrator's icon) | ISC | [Lucide](https://lucide.dev). License text: `licenses/ISC-lucide.txt` |

The full texts of these licenses (SIL OFL 1.1, Apache-2.0, Ubuntu Font Licence 1.0 and ISC) are in the `licenses/` folder, which also ships inside the packaged application and the Android app.

## Web and editor (`server/loro_api/web/static/vendor/`)

Versions, origin and SHA-256 of every file are in `server/loro_api/web/static/vendor/README.md`.

- **Mermaid** (MIT), **CodeMirror 6** and Replit's Vim mode (MIT), **@lezer/highlight** (MIT, the chat's syntax coloring; the text of all three is in `vendor/editor/LICENSE.txt`), **xterm.js** and its add-ons (MIT; license in `vendor/xterm/LICENSE`).
- Mermaid and the CodeMirror packages bundle other libraries inside the file (for example DOMPurify or d3 in Mermaid), with their own license notices.
- **Tailwind CSS**, `@tailwindcss/forms`, `@tailwindcss/container-queries` and **daisyUI** (MIT): only in the CSS build (`tools/tailwind-build/`); what is served is the generated CSS.

## Server (Python)

They are installed with `pip` from PyPI and are not copied into the repository.

- **FastAPI** (MIT), **Uvicorn** (BSD-3-Clause), **python-dotenv** (BSD-3-Clause), **python-multipart** (Apache-2.0), **psutil** (BSD-3-Clause), **packaging** (Apache-2.0 or BSD-2-Clause), **qrcode** (BSD), **cryptography** (Apache-2.0 or BSD-3-Clause), **Pillow** (MIT-CMU).
- Only on Windows: **pywinpty** (MIT), for the consoles, and **tzdata** (Apache-2.0), the time-zone database.
- **edge-tts** and **pystray** (LGPL-3.0): used as unmodified libraries. Whoever receives the packaged desktop application can replace them by installing the server from the source code.

## Android app

- **Kotlin, kotlinx.coroutines, kotlinx.serialization, AndroidX (Jetpack Compose, Lifecycle, DataStore) and OkHttp** (Apache-2.0), in both variants.
- **CameraX and ZXing** (Apache-2.0): the QR code scanner of the `foss` variant.
- **Google Play services, QR code scanner** (Google Play services terms): the scanner of the `play` variant.

## Local voice and dictation

It depends on how Loro was installed. The one-line installer (`pip`) brings the local voice library, sherpa-onnx, and with it eSpeak NG, from PyPI. The packaged application (macOS, Windows, Linux) leaves both out and downloads them only when the user asks for local voice or dictation. The models are always downloaded on request.

- **sherpa-onnx and sherpa-onnx-core 1.13.8 (Apache-2.0).** Both packages come from PyPI, for the server's platform and Python version. [Code and license](https://github.com/k2-fsa/sherpa-onnx/tree/v1.13.8), [sherpa-onnx on PyPI](https://pypi.org/project/sherpa-onnx/1.13.8/), [sherpa-onnx-core on PyPI](https://pypi.org/project/sherpa-onnx-core/1.13.8/).
- **eSpeak NG (GPL-3).** The phonemizer that sherpa-onnx includes. It is inside the sherpa-onnx packages, which are never part of a file Loro publishes: they come from PyPI, either when `pip` installs Loro or with the local voice download of the packaged application. [Source code of the revision pinned by sherpa-onnx 1.13.8](https://github.com/csukuangfj/espeak-ng/tree/ed530aa113046142eb5115cf2fc9157854d0ffe1), [license](https://github.com/csukuangfj/espeak-ng/blob/ed530aa113046142eb5115cf2fc9157854d0ffe1/COPYING).
- **Whisper (MIT).** Loro downloads the Turbo variant converted to ONNX for local dictation. [Code and license](https://github.com/openai/whisper), [sherpa-onnx ASR models](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models).
- **Kokoro 82M (Apache-2.0).** Loro downloads the multilingual variant quantized to INT8 for the local voice. [Model and license](https://huggingface.co/hexgrad/Kokoro-82M), [sherpa-onnx TTS models](https://github.com/k2-fsa/sherpa-onnx/releases/tag/tts-models).
- **Piper voice «davefx», Spanish from Spain (CC0).** Downloaded together with Kokoro as an additional Spanish voice, in its INT8 variant converted for sherpa-onnx. The data it was trained on is in the public domain (CC0). [Voice page](https://huggingface.co/rhasspy/piper-voices/tree/main/es/es_ES/davefx/medium), [training data](https://github.com/OHF-Voice/voice-datasets).

## Trademarks

Claude, Claude Code, Codex, OpenAI, Antigravity, Gemini and OpenCode are names and logos of their owners. Loro shows them only to identify the agent in use; it is not affiliated with them and they do not endorse it.
