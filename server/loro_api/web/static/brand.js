/* Typography, style presets and the assistant's icon, with the same ids as the Android app. */
window.LoroStyle = (() => {
  const face = (name, kind = 'sans-serif') => `'lo-${name}', ${kind}`;
  const sourceCode = face('source_code_pro', 'monospace');
  const font = (id, label, hint, sans, mono = sourceCode, display = sans) => ({ id, label, hint, sans, mono, display });
  const jetbrains = face('jetbrains_mono', 'monospace');
  const fira = face('fira_code', 'monospace');
  const plexMono = face('ibm_plex_mono', 'monospace');
  const vt = face('vt323_regular', 'monospace');
  const fonts = [
    { id: 'loro', label: 'Loro', hint: 'Alata + Instrument' },
    font('inter', 'Inter', 'Clean and modern', face('inter')),
    font('jetbrains', 'JetBrains Mono', 'Monospaced IDE', jetbrains, jetbrains),
    font('fira', 'Fira Code', 'Code ligatures', fira, fira),
    font('ibm_plex', 'IBM Plex', 'Technical engineering', face('ibm_plex_sans'), plexMono),
    font('space', 'Space Grotesk', 'Modern geometric', face('space_grotesk'), jetbrains),
    font('retro_crt', 'Retro CRT', 'Terminal 1984', plexMono, vt, vt),
    font('ubuntu', 'Ubuntu', 'Linux classic', face('ubuntu_regular'), plexMono),
    font('jakarta', 'Plus Jakarta', 'Soft and readable', face('plus_jakarta_sans'), face('roboto_mono', 'monospace')),
    font('literata', 'Literata', 'Editorial style', face('literata', 'serif')),
  ];
  const preset = (id, label, hint, palette, fontId, theme) => ({ id, label, hint, values: { palette, font: fontId, theme } });
  const presets = [
    preset('loro', 'Loro', 'Original · Dark', 'loro', 'loro', 'dark'),
    preset('retro_crt', 'Terminal 1984', 'Green CRT phosphor', 'retro', 'retro_crt', 'dark'),
    preset('tokyo_ide', 'Tokyo IDE', 'Neon + JetBrains', 'tokyo', 'jetbrains', 'dark'),
    preset('dracula_fira', 'Drácula Dev', 'Purple + Fira Code', 'dracula', 'fira', 'dark'),
    preset('gruvbox_plex', 'Gruvbox Lab', 'Amber + IBM Plex', 'gruvbox', 'ibm_plex', 'dark'),
    preset('paper_docs', 'Paper Docs', 'Light + Literata', 'catppuccin', 'literata', 'light'),
  ];
  const icons = [
    ['loro', 'Loro', ''], ['terminal', 'Terminal', 'terminal'], ['code', 'Code', 'code'],
    ['braces', 'Braces', 'data_object'], ['bolt', 'Neon', 'bolt'], ['moon', 'Moon', 'nights_stay'],
    ['snow', 'Arctic', 'ac_unit'], ['coffee', 'Coffee', 'local_cafe'], ['flame', 'Fire', 'local_fire_department'],
    ['sun', 'Sun', 'wb_sunny'],
  ].map(([id, label, symbol]) => ({ id, label, symbol }));

  /* Loro's head from the «B» silhouette (branding/loro-silueta.svg), simplified on the 24 grid so it reads at 16–24 px.
     The same paths are in Android (LoroParrotGlyph) and the macOS menu bar (tray.py): keep them in step. */
  const PARROT = `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d="M12 10.6C11.2 7.4 12.8 4.2 16 1C17.3 2.8 17.3 4.6 16.5 5.6C15 7.3 13 8.6 12 10.6ZM12.6 10.6C10.4 9.6 9.2 7 10.3 4.6C10.9 6.2 11.7 7.2 12.7 8ZM12.2 10.5C13.3 7.6 15.8 5.2 19.6 3.6C19.8 5.4 19 6.6 18 7.1C16 7.8 13.8 8.7 12.2 10.5ZM14.6 8.6C16.4 7.2 18.3 6.9 20.6 7.2C20 8.4 18.9 8.9 18.3 9C17 9.2 15.8 9.1 14.6 8.6ZM4.5 12.9H3.2C2 12.9 1.3 14 1.3 15.8C1.3 17.6 2 18.7 3.2 18.7H4.5ZM19.5 12.9H20.8C22 12.9 22.7 14 22.7 15.8C22.7 17.6 22 18.7 20.8 18.7H19.5Z"/>
    <path fill-rule="evenodd" d="M4 14.6C4 10.3 7.6 7.5 12 7.5C16.4 7.5 20 10.3 20 14.6V17.5C20 20.9 16.5 23 12 23C7.5 23 4 20.9 4 17.5ZM7.6 11.6H16.4C17.39 11.6 18.2 12.41 18.2 13.4V15.6C18.2 16.59 17.39 17.4 16.4 17.4H15.22C15.44 18.47 15.21 19.59 14.58 20.44C13.95 21.3 13 21.8 12 21.8C11 21.8 10.05 21.3 9.42 20.44C8.79 19.59 8.56 18.47 8.78 17.4H7.6C6.61 17.4 5.8 16.59 5.8 15.6V13.4C5.8 12.41 6.61 11.6 7.6 11.6Z"/>
    <path d="M9.7 17.4C9.7 16.13 10.73 15.1 12 15.1C13.27 15.1 14.3 16.13 14.3 17.4C14.3 18.8 13.3 19.9 12 21C10.7 19.9 9.7 18.8 9.7 17.4Z"/>
    <g class="lo-eyes"><rect class="lo-eye" x="7.7" y="13" width="1.7" height="3.2" rx=".85"/><rect class="lo-eye" x="14.6" y="13" width="1.7" height="3.2" rx=".85"/></g></svg>`;

  const currentIcon = () => {
    try { return localStorage.getItem('loro_brand') || 'loro'; } catch (_) { return 'loro'; }
  };
  const iconMarkup = (id, size) => {
    const icon = icons.find((i) => i.id === id) || icons[0];
    return icon.symbol
      ? `<span class="material-symbols-outlined" style="font-size:${size}px;font-variation-settings:'FILL' 1" aria-hidden="true">${icon.symbol}</span>`
      : PARROT;
  };
  const selectedIcon = () => icons.find(icon => icon.id === currentIcon()) || icons[0];
  const chatAvatars = new WeakMap();

  /* C-73: the chat's avatar is the colour logo (branding/loro-cabeza.svg), not the one-ink PARROT: the same layers
     and classes as branding/loro-estados.html, so fonts.css moves them per pose. No ids, as every message has one.
     Android draws the same shapes and colours (ColorParrot.kt); test_web_parrot_states.py keeps them in step. */
  const COLOR_PARROT = `<g class="all">
    <g class="ears">
      <path class="ear-l-band" d="M132 222 L113 230 L113 306 L132 314 Z" fill="#C3CED9"/>
      <ellipse class="ear-l" cx="112" cy="268" rx="12" ry="40" fill="#FFFFFF"/>
      <path class="ear-r-band" d="M380 222 L399 230 L399 306 L380 314 Z" fill="#C3CED9"/>
      <ellipse class="ear-r" cx="400" cy="268" rx="12" ry="40" fill="#FFFFFF"/>
    </g>
    <path class="head" fill="#FFFFFF" d="M129 252 C129 182 185 138 256 138 C327 138 383 182 383 252 L383 296 C383 352 330 383 256 383 C182 383 129 352 129 296 Z"/>
    <path class="visor" fill="#18202A" d="M155 238 C155 222 166 213 183 211 C232 207 280 207 329 211 C346 213 356 222 356 238 L356 286 C356 302 344 314 326 314 L305 314 L284 302 L228 302 L207 314 L186 314 C168 314 155 302 155 286 Z"/>
    <g class="eyes" fill="#3DD9F5">
      <rect class="eye-l" x="187" y="240" width="20" height="46" rx="10"/>
      <rect class="eye-r" x="305" y="240" width="20" height="46" rx="10"/>
    </g>
    <g class="beak">
      <ellipse class="beak-lower" cx="256" cy="308" rx="39" ry="50" fill="#F29E1B"/>
      <g class="beak-top">
        <path class="beak-upper" fill="#FBBF24" d="M217 304 C217 274 234 258 256 258 C278 258 295 274 295 304 C291 318 282 320 275 323 C267 327 263 342 256 348 C249 342 245 327 237 323 C230 320 221 318 217 304 Z"/>
        <ellipse cx="256" cy="287" rx="8" ry="28" fill="#FCD34D"/>
        <ellipse cx="239" cy="279" rx="3" ry="4.5" fill="#D98207" transform="rotate(25 239 279)"/>
        <ellipse cx="273" cy="279" rx="3" ry="4.5" fill="#D98207" transform="rotate(-25 273 279)"/>
      </g>
    </g>
    <g class="crest">
      <path class="feather-yellow" fill="#FBBF24" d="M300 150 C326 132 352 130 386 133 C378 146 368 151 362 152 L351 145 L356 154 C338 158 318 156 300 150 Z"/>
      <path class="feather-blue" fill="#1FB0D2" d="M258 183 C276 140 316 108 372 79 C373 99 367 111 357 118 L339 118 L350 123 C318 136 282 152 258 183 Z"/>
      <path class="feather-red" fill="#EF3B36" d="M256 184 C250 140 280 100 319 34 C333 56 334 74 329 84 L310 96 L325 95 C300 125 268 150 256 184 Z"/>
      <path class="feather-green" fill="#22B45F" d="M256 184 C228 166 214 126 236 94 C238 106 242 114 244 117 C252 98 264 86 279 76 L282 95 C292 70 306 54 319 34 C302 78 264 122 256 184 Z"/>
    </g>
  </g>`;

  /* Outline of the silhouette (head, ears, crest), so the white head does not vanish on a light page. It is the same
     shapes stroked and drawn first, under the fills, so only the outer half of the line shows; the group's opacity is
     applied once, so overlaps do not darken. The feathers sit in a .crest group: they turn with the crest (fonts.css).
     Android draws the same (ColorParrot.kt: PARROT_OUTLINE_*). 28 units are ~1 px visible at 24-26 px, more in the welcome. */
  const OUTLINE = { colour: '#18202A', width: 28, opacity: 0.5 };
  const outlineShapes = (names) => COLOR_PARROT
    .match(new RegExp(`<(?:path|ellipse) class="(?:${names})"[^>]*/>`, 'g'))
    .map((shape) => shape.replace(/ (?:class|fill)="[^"]*"/g, '')).join('');
  const PARROT_OUTLINE = `<g class="silhouette" fill="none" stroke="${OUTLINE.colour}" stroke-width="${OUTLINE.width}" stroke-linejoin="round" opacity="${OUTLINE.opacity}">`
    + `${outlineShapes('ear-[lr](?:-band)?|head')}<g class="crest">${outlineShapes('feather-\\w+')}</g></g>`;
  const COLOR_PARROT_OUTLINED = COLOR_PARROT.replace('<g class="all">', `<g class="all">${PARROT_OUTLINE}`);

  /* The adornment of each pose (loro-estados.html), drawn larger and simpler so it reads at 24–26 px: thinking dots,
     a gear, an hourglass, «?», sound waves, stars, «z» and «!». [part, colour, stroke width (0 = filled), path]. */
  const PARROT_MARKS = {
    thinking: [
      ['dot', '#9AA7B6', 0, 'M46 170A16 16 0 1 0 78 170A16 16 0 1 0 46 170Z'],
      ['dot', '#9AA7B6', 0, 'M89 136A19 19 0 1 0 127 136A19 19 0 1 0 89 136Z'],
      ['dot', '#9AA7B6', 0, 'M134 100A22 22 0 1 0 178 100A22 22 0 1 0 134 100Z'],
    ],
    working: [
      ['gear', '#9AA7B6', 0, 'M90.4 64L109.6 64L112.8 78.4A35.2 35.2 0 0 1 124 84.8L138.4 80L148 96L136.8 105.6A35.2 35.2 0 0 1 136.8 118.4'
        + 'L148 128L138.4 144L124 139.2A35.2 35.2 0 0 1 112.8 145.6L109.6 160L90.4 160L87.2 145.6A35.2 35.2 0 0 1 76 139.2L61.6 144'
        + 'L52 128L63.2 118.4A35.2 35.2 0 0 1 63.2 105.6L52 96L61.6 80L76 84.8A35.2 35.2 0 0 1 87.2 78.4Z'
        + 'M116 112A16 16 0 1 0 84 112A16 16 0 1 0 116 112Z'],
    ],
    waiting: [
      ['glass', '#C3CED9', 0, 'M68 48C68 88 94 100 94 112C94 124 68 136 68 176H140C140 136 114 124 114 112C114 100 140 88 140 48Z'],
      ['sand-top', '#FBBF24', 0, 'M76 52H132C132 80 112 94 104 106C96 94 76 80 76 52Z'],
      ['sand-bottom', '#FBBF24', 0, 'M74 172C78 152 94 142 104 140C114 142 130 152 134 172Z'],
      ['cap', '#9AA7B6', 0, 'M61 30H147A9 9 0 0 1 147 48H61A9 9 0 0 1 61 30Z'],
      ['cap', '#9AA7B6', 0, 'M61 176H147A9 9 0 0 1 147 194H61A9 9 0 0 1 61 176Z'],
    ],
    doubt: [
      ['ask', '#FBBF24', 22, 'M76 80C76 56 92 44 110 44C130 44 142 58 142 74C142 98 110 102 110 128'],
      ['ask', '#FBBF24', 0, 'M97 164A13 13 0 1 0 123 164A13 13 0 1 0 97 164Z'],
    ],
    listening: [
      ['wave', '#3DD9F5', 12, 'M82 248A24 24 0 0 0 82 288'],
      ['wave', '#3DD9F5', 12, 'M64 232A44 44 0 0 0 64 304'],
      ['wave', '#3DD9F5', 12, 'M46 216A64 64 0 0 0 46 320'],
    ],
    done: [
      ['spark', '#FBBF24', 0, 'M104 48L118 90L160 104L118 118L104 160L90 118L48 104L90 90Z'],
      ['spark', '#FBBF24', 0, 'M440 154L447 173L466 180L447 187L440 206L433 187L414 180L433 173Z'],
      ['spark', '#FBBF24', 0, 'M60 178L66 194L82 200L66 206L60 222L54 206L38 200L54 194Z'],
    ],
    quota: [
      ['z', '#9AA7B6', 9, 'M410 196H434L410 220H434'],
      ['z', '#9AA7B6', 11, 'M420 148H452L420 180H452'],
      ['z', '#9AA7B6', 13, 'M444 82H484L444 122H484'],
    ],
    error: [
      ['bang', '#F87171', 26, 'M108 52V120'],
      ['bang', '#F87171', 0, 'M93 160A15 15 0 1 0 123 160A15 15 0 1 0 93 160Z'],
    ],
  };
  const markPart = ([part, color, stroke, d], index) => stroke
    ? `<path class="mk mk-${part} mk-${index + 1}" d="${d}" fill="none" stroke="${color}" stroke-width="${stroke}" stroke-linecap="round" stroke-linejoin="round"/>`
    : `<path class="mk mk-${part} mk-${index + 1}" d="${d}" fill="${color}" fill-rule="evenodd"/>`;
  const MARKS = Object.entries(PARROT_MARKS)
    .map(([state, parts]) => `<g class="lo-mark" data-mark="${state}">${parts.map(markPart).join('')}</g>`).join('');
  const PARROT_SVG = `<svg class="lo-parrot" viewBox="20 20 472 400" aria-hidden="true">${COLOR_PARROT_OUTLINED}${MARKS}</svg>`;

  /** The chat's avatar. The parrot is the colour logo, takes a pose (`state`) and moves only when `animated`;
   *  another icon chosen in Options is drawn as it is, without poses. */
  function brand(size, state = 'idle', animated = true, icon = selectedIcon()) {
    if (icon.symbol) return `<span class="lo-brand" style="width:${size}px;height:${size}px">${iconMarkup(icon.id, size)}</span>`;
    return `<span class="lo-brand" data-state="${state}"${animated ? ' data-animated' : ''} style="width:${size}px;height:${size}px">${PARROT_SVG}</span>`;
  }

  function updateChatAvatar(node, state = 'idle', animated = true) {
    chatAvatars.set(node, { state, animated });
    const icon = selectedIcon();
    const parrot = !icon.symbol;
    if (node.dataset.icon !== icon.id) {
      node.dataset.icon = icon.id;
      node.classList.toggle('lo-avatar-bubble', !parrot);
      const welcome = node.dataset.chatAvatar === 'welcome';
      const live = node.dataset.chatAvatar === 'live';  // the big one of Loro Live
      const size = parrot ? (welcome ? 56 : live ? 88 : 26) : (welcome ? 34 : live ? 56 : 20);
      node.innerHTML = brand(size, state, animated, icon);
    } else if (parrot) {
      const glyph = node.firstElementChild;
      if (glyph.dataset.state !== state) glyph.dataset.state = state;
      glyph.toggleAttribute('data-animated', animated);
    }
  }

  function applyFont(id) {
    const root = document.documentElement;
    const chosen = fonts.find((f) => f.id === id);
    if (!chosen || !chosen.sans) { delete root.dataset.font; return; }
    root.dataset.font = chosen.id;
    root.style.setProperty('--lo-font-sans', chosen.sans);
    root.style.setProperty('--lo-font-display', chosen.display);
    root.style.setProperty('--lo-font-mono', chosen.mono);
  }

  function refreshIcons() {
    for (const node of document.querySelectorAll('[data-chat-avatar]')) {
      const { state, animated } = chatAvatars.get(node) || {};
      updateChatAvatar(node, state, animated);
    }
    for (const node of document.querySelectorAll('[data-brand]')) {
      node.style.width = node.style.height = `${node.dataset.brand}px`;
      node.classList.add('lo-brand');
      node.innerHTML = iconMarkup(currentIcon(), Number(node.dataset.brand));
    }
  }

  document.addEventListener('DOMContentLoaded', refreshIcons);
  return { fonts, presets, icons, brand, iconMarkup, applyFont, refreshIcons, updateChatAvatar };
})();
