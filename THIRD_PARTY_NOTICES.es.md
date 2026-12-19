[English](THIRD_PARTY_NOTICES.md) | **Español**

# Avisos de terceros de Loro

Loro es de código abierto (ver `LICENSE`) y usa software y tipografías de otras personas, cada uno con su propia licencia. Aquí están los que se distribuyen con Loro o que Loro descarga. Las licencias son las que declara cada proyecto; si ves un error, avisa (ver `SECURITY.md` para el contacto).

## Tipografías

Se sirven desde la propia web de Loro y van dentro de la app Android; no se piden a ningún servidor externo.

| Tipografía | Licencia | Origen |
|---|---|---|
| Alata, Fira Code, Geologica, IBM Plex Mono, IBM Plex Sans, Inter, Instrument Sans, JetBrains Mono, Literata, Plus Jakarta Sans, Source Code Pro, Space Grotesk, VT323 | SIL Open Font License 1.1 | [Google Fonts](https://fonts.google.com) y el repositorio de cada familia. Texto de la licencia: <https://openfontlicense.org>; la de Geologica está en `branding/fonts/OFL-geologica.txt` |
| Roboto Mono | Apache-2.0 | [Google Fonts](https://fonts.google.com/specimen/Roboto+Mono) |
| Ubuntu | Ubuntu Font Licence 1.0 | <https://ubuntu.com/legal/font-licence> |
| Material Symbols Outlined (iconos) | Apache-2.0 | [Google Fonts](https://fonts.google.com/icons) |

Los textos completos de las licencias de las fuentes (SIL OFL 1.1, Apache-2.0 y Ubuntu Font Licence 1.0) están en la carpeta `licenses/`.

## Web y editor (`server/loro_api/web/static/vendor/`)

Versiones, origen y SHA-256 de cada archivo en `server/loro_api/web/static/vendor/README.md`.

- **Mermaid** (MIT), **CodeMirror 6** y el modo Vim de Replit (MIT), **@lezer/highlight** (MIT, el coloreado del chat), **xterm.js** y sus complementos (MIT; licencia en `vendor/xterm/LICENSE`).
- Mermaid y los paquetes de CodeMirror incluyen dentro del archivo otras bibliotecas empaquetadas (por ejemplo DOMPurify o d3 en Mermaid), con sus propios avisos de licencia.
- **Tailwind CSS**, `@tailwindcss/forms`, `@tailwindcss/container-queries` y **daisyUI** (MIT): solo en la compilación del CSS (`tools/tailwind-build/`); lo que se sirve es el CSS generado.

## Servidor (Python)

Se instalan con `pip` desde PyPI, no van copiados en el repositorio.

- **FastAPI** (MIT), **Uvicorn** (BSD-3-Clause), **python-dotenv** (BSD-3-Clause), **python-multipart** (Apache-2.0), **psutil** (BSD-3-Clause), **packaging** (Apache-2.0 o BSD-2-Clause), **qrcode** (BSD), **cryptography** (Apache-2.0 o BSD-3-Clause), **Pillow** (MIT-CMU).
- **edge-tts** y **pystray** (LGPL-3.0): se usan como bibliotecas sin modificar. Quien reciba la aplicación de escritorio empaquetada puede sustituirlas instalando el servidor desde el código fuente.

## App Android

- **Kotlin, kotlinx.coroutines, kotlinx.serialization, AndroidX (Jetpack Compose, Lifecycle, DataStore) y OkHttp** (Apache-2.0), en las dos variantes.
- **CameraX y ZXing** (Apache-2.0): lector de códigos QR de la variante `foss`.
- **Google Play Services, lector de códigos QR** (términos de los servicios de Google Play): lector de la variante `play`.

## Voz y dictado locales

El instalador de Loro excluye la librería y los modelos de voz local. Cuando el usuario solicita descargar un modelo para activar la voz o el dictado local, Loro descarga los componentes que faltan.

- **sherpa-onnx y sherpa-onnx-core 1.13.8 (Apache-2.0).** Loro descarga ambos paquetes de PyPI para la plataforma y la versión de Python del servidor. [Código y licencia](https://github.com/k2-fsa/sherpa-onnx/tree/v1.13.8), [sherpa-onnx en PyPI](https://pypi.org/project/sherpa-onnx/1.13.8/), [sherpa-onnx-core en PyPI](https://pypi.org/project/sherpa-onnx-core/1.13.8/).
- **eSpeak NG (GPL-3).** Es el fonetizador que incluye sherpa-onnx. Se obtiene aparte con la descarga de la voz local, fuera del instalador de Loro. [Código fuente de la revisión fijada por sherpa-onnx 1.13.8](https://github.com/csukuangfj/espeak-ng/tree/ed530aa113046142eb5115cf2fc9157854d0ffe1), [licencia](https://github.com/csukuangfj/espeak-ng/blob/ed530aa113046142eb5115cf2fc9157854d0ffe1/COPYING).
- **Whisper (MIT).** Loro descarga la variante Turbo convertida a ONNX para el dictado local. [Código y licencia](https://github.com/openai/whisper), [modelos ASR de sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models).
- **Kokoro 82M (Apache-2.0).** Loro descarga la variante multilingüe cuantizada a INT8 para la voz local. [Modelo y licencia](https://huggingface.co/hexgrad/Kokoro-82M), [modelos TTS de sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx/releases/tag/tts-models).
- **Voz Piper «davefx», español de España (CC0).** Se descarga junto a Kokoro como voz española adicional, en su variante INT8 convertida para sherpa-onnx. Los datos con los que se entrenó son de dominio público (CC0). [Ficha de la voz](https://huggingface.co/rhasspy/piper-voices/tree/main/es/es_ES/davefx/medium), [datos de entrenamiento](https://github.com/OHF-Voice/voice-datasets).

## Marcas

Claude, Claude Code, Codex, OpenAI, Antigravity, Gemini y OpenCode son nombres y logotipos de sus propietarios. Loro los muestra solo para identificar el agente que se usa; no está afiliado a ellos ni lo respaldan.
