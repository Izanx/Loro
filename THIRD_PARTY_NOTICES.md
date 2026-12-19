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

The full texts of the font licenses (SIL OFL 1.1, Apache-2.0 and Ubuntu Font Licence 1.0) are in the `licenses/` folder.

## Web and editor (`server/loro_api/web/static/vendor/`)

Versions, origin and SHA-256 of every file are in `server/loro_api/web/static/vendor/README.md`.

- **Mermaid** (MIT), **CodeMirror 6** and Replit's Vim mode (MIT), **@lezer/highlight** (MIT, the chat's syntax coloring), **xterm.js** and its add-ons (MIT; license in `vendor/xterm/LICENSE`).
- Mermaid and the CodeMirror packages bundle other libraries inside the file (for example DOMPurify or d3 in Mermaid), with their own license notices.
- **Tailwind CSS**, `@tailwindcss/forms`, `@tailwindcss/container-queries` and **daisyUI** (MIT): only in the CSS build (`tools/tailwind-build/`); what is served is the generated CSS.

## Server (Python)

They are installed with `pip` from PyPI and are not copied into the repository.

- **FastAPI** (MIT), **Uvicorn** (BSD-3-Clause), **python-dotenv** (BSD-3-Clause), **python-multipart** (Apache-2.0), **psutil** (BSD-3-Clause), **packaging** (Apache-2.0 or BSD-2-Clause), **qrcode** (BSD), **cryptography** (Apache-2.0 or BSD-3-Clause), **Pillow** (MIT-CMU).
- **edge-tts** and **pystray** (LGPL-3.0): used as unmodified libraries. Whoever receives the packaged desktop application can replace them by installing the server from the source code.

## Android app

- **Kotlin, kotlinx.coroutines, kotlinx.serialization, AndroidX (Jetpack Compose, Lifecycle, DataStore) and OkHttp** (Apache-2.0), in both variants.
- **CameraX and ZXing** (Apache-2.0): the QR code scanner of the `foss` variant.
- **Google Play services, QR code scanner** (Google Play services terms): the scanner of the `play` variant.

## Local voice and dictation

Loro's installer leaves out the local voice library and models. When the user asks to download a model to turn on local voice or dictation, Loro downloads the components that are missing.

- **sherpa-onnx and sherpa-onnx-core 1.13.8 (Apache-2.0).** Loro downloads both packages from PyPI for the server's platform and Python version. [Code and license](https://github.com/k2-fsa/sherpa-onnx/tree/v1.13.8), [sherpa-onnx on PyPI](https://pypi.org/project/sherpa-onnx/1.13.8/), [sherpa-onnx-core on PyPI](https://pypi.org/project/sherpa-onnx-core/1.13.8/).
- **eSpeak NG (GPL-3).** The phonemizer that sherpa-onnx includes. It is obtained separately with the local voice download, outside Loro's installer. [Source code of the revision pinned by sherpa-onnx 1.13.8](https://github.com/csukuangfj/espeak-ng/tree/ed530aa113046142eb5115cf2fc9157854d0ffe1), [license](https://github.com/csukuangfj/espeak-ng/blob/ed530aa113046142eb5115cf2fc9157854d0ffe1/COPYING).
- **Whisper (MIT).** Loro downloads the Turbo variant converted to ONNX for local dictation. [Code and license](https://github.com/openai/whisper), [sherpa-onnx ASR models](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models).
- **Kokoro 82M (Apache-2.0).** Loro downloads the multilingual variant quantized to INT8 for the local voice. [Model and license](https://huggingface.co/hexgrad/Kokoro-82M), [sherpa-onnx TTS models](https://github.com/k2-fsa/sherpa-onnx/releases/tag/tts-models).
- **Piper voice «davefx», Spanish from Spain (CC0).** Downloaded together with Kokoro as an additional Spanish voice, in its INT8 variant converted for sherpa-onnx. The data it was trained on is in the public domain (CC0). [Voice page](https://huggingface.co/rhasspy/piper-voices/tree/main/es/es_ES/davefx/medium), [training data](https://github.com/OHF-Voice/voice-datasets).

## Trademarks

Claude, Claude Code, Codex, OpenAI, Antigravity, Gemini and OpenCode are names and logos of their owners. Loro shows them only to identify the agent in use; it is not affiliated with them and they do not endorse it.
