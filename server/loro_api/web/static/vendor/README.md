# Bibliotecas de terceros incluidas

Se sirven desde aquí (no desde un CDN) para que una página pública comprometida no pueda inyectar código en la web de Loro, y para que funcione sin conexión.

| Archivo | Qué es | Origen | Versión | Licencia | SHA-256 |
|---|---|---|---|---|---|
| `mermaid-11.17.2.min.js` | Mermaid (diagramas) | `https://cdn.jsdelivr.net/npm/mermaid@11.17.2/dist/mermaid.min.js` | 11.17.2 | MIT | `581ed7d74bd9048d0e3a91363927d72ef22942d7722546b27f7cc29e35390eb8` |
| `editor/codemirror.js` | CodeMirror (editor de código) y el modo Vim de Replit, empaquetados | Paquetes de npm con versiones fijadas en `tools/editor-bundle/package-lock.json` | `@codemirror/view` 6.44.2 | MIT | `b730ffd4a1705eb1d8b1c6f0a461c9df3db5e02b429f749c089202562304a8a9` |
| `highlight.js` | Coloreado de solo lectura de los bloques de código del chat (mismas definiciones de lenguaje que el editor, sin el editor) | Paquetes de npm con versiones fijadas en `tools/editor-bundle/package-lock.json` | `@lezer/highlight` 1.2.5 | MIT | `b786dc73a7a10fe25574c6269f49f88c77ade0ae98451c23afa0223e304caa42` |
| `xterm/xterm.js`, `xterm/xterm.css` | xterm.js, emulador de terminal del panel Terminal (colores 256 y truecolor, pantalla alternada, ratón, Unicode ancho) | `npm pack @xterm/xterm@6.0.0` (registro de npm), solo `lib/xterm.js`, `css/xterm.css` y `LICENSE` | `@xterm/xterm` 6.0.0 | MIT | `xterm.js` `14903579ff54664cd72f8e8699e6961a6272c21863ec1c3b118cdc8af5d4a972`, `xterm.css` `854a7c0fb70e8b1a083c16797ab827299fb18744f5ad34f227b48337e33293c6` |
| `xterm/addon-fit.js` | Ajusta el terminal al tamaño del panel | `npm pack @xterm/addon-fit@0.11.0` | 0.11.0 | MIT | `ba3ea256ce0620a0992a197d6c9baea64823fc93d8da07a9e366ca9943c18527` |
| `xterm/addon-search.js` | Búsqueda en la salida del terminal | `npm pack @xterm/addon-search@0.16.0` | 0.16.0 | MIT | `7bc1b8c7b3549411f6f6f779524c4ded6ca621fd80d64b40a70ae7c78aefbf55` |
| `xterm/addon-unicode11.js` | Ancho de caracteres Unicode 11 (CJK y emoji ocupan dos celdas) | `npm pack @xterm/addon-unicode11@0.9.0` | 0.9.0 | MIT | `72353b5178e1a7382716df1cfedf8ab070eea655d38995bb9f4f284fe56e2f2b` |

El editor se reconstruye con `cd tools/editor-bundle && npm ci --ignore-scripts && npm run build`, y el coloreado del chat con `npm run build:highlight`. La app Android usa esta misma carpeta `editor/` como recurso. Los archivos de `xterm/` son los de distribución de los paquetes, sin modificar (bajados con `npm pack`, sin ejecutar nada); el emulador propio `vt.js` se retiró al adoptarlo.

Para actualizar: descargar la versión nueva, cambiar el nombre del archivo en `chat.html` (y `setup.html`/`welcome.html` para Tailwind), recalcular el SHA-256 y anotarlo aquí. El archivo `loro.spec` incluye esta carpeta en el empaquetado.

## CSS de Tailwind generado (`tailwind.css`)

No es una biblioteca de terceros: lo genera el proyecto y está versionado. Las tres páginas (`chat.html`, `setup.html`, `welcome.html`) lo enlazan en lugar del compilador de desarrollo de Tailwind, que generaba el CSS en cada carga del navegador.

- **Versión:** Tailwind CSS 3.4.17 con `@tailwindcss/forms` 0.5.11 y `@tailwindcss/container-queries` 0.1.1 (el compilador anterior era de la serie 3.x, sin versión exacta anotada). Fijadas en `tools/tailwind-build/package.json` y `package-lock.json`.
- **Configuración:** `tools/tailwind-build/tailwind.config.js` (colores, radios y tipografías de Loro, igual que tenía `chat.html`).
- **Qué escanea:** `web/*.html` y `web/static/**/*.js`, sin `vendor/`. Por eso una clase de Tailwind debe aparecer escrita entera en el código (no armada con partes, como `'bg-' + color`).
- **Regenerar** tras cambiar una clase o la configuración:
  `scripts/build_tailwind.sh` (instala las dependencias la primera vez con `npm ci` y escribe `static/vendor/tailwind.css`).
  Confírmalo con `git status`: el archivo debe quedar actualizado y versionado.

