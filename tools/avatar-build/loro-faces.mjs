// The twelve faces of «Bots», drawn for Loro: the same family as the brand's head (branding/loro-cabeza.svg) —
// white head, dark visor, cyan eyes — with one colour and one thing of its trade each. No outside artwork.
const INK = '#18202A', EYE = '#3DD9F5', WHITE = '#FFFFFF', BAND = '#C3CED9';

const head = (accent) => `
  <path d="M132 222 L113 230 L113 306 L132 314 Z" fill="${accent}"/><ellipse cx="112" cy="268" rx="12" ry="40" fill="${WHITE}"/>
  <path d="M380 222 L399 230 L399 306 L380 314 Z" fill="${accent}"/><ellipse cx="400" cy="268" rx="12" ry="40" fill="${WHITE}"/>
  <path fill="${WHITE}" d="M129 252 C129 182 185 138 256 138 C327 138 383 182 383 252 L383 296 C383 352 330 383 256 383 C182 383 129 352 129 296 Z"/>
  <path fill="${INK}" d="M155 238 C155 222 166 213 183 211 C232 207 280 207 329 211 C346 213 356 222 356 238 L356 290 C356 306 344 318 326 318 L186 318 C168 318 155 306 155 290 Z"/>
  <path d="M129 330 C160 370 352 370 383 330 L383 300 C383 352 330 383 256 383 C182 383 129 352 129 300 Z" fill="${accent}" opacity=".9"/>`;

const EYES = {
  tall: `<rect x="196" y="236" width="22" height="48" rx="11" fill="${EYE}"/><rect x="294" y="236" width="22" height="48" rx="11" fill="${EYE}"/>`,
  round: `<circle cx="207" cy="262" r="17" fill="${EYE}"/><circle cx="305" cy="262" r="17" fill="${EYE}"/>`,
  happy: `<path d="M188 270 Q207 244 226 270" stroke="${EYE}" stroke-width="13" fill="none" stroke-linecap="round"/><path d="M286 270 Q305 244 324 270" stroke="${EYE}" stroke-width="13" fill="none" stroke-linecap="round"/>`,
  wide: `<rect x="186" y="250" width="44" height="22" rx="11" fill="${EYE}"/><rect x="282" y="250" width="44" height="22" rx="11" fill="${EYE}"/>`,
  wink: `<rect x="196" y="236" width="22" height="48" rx="11" fill="${EYE}"/><path d="M286 266 Q305 250 324 266" stroke="${EYE}" stroke-width="13" fill="none" stroke-linecap="round"/>`,
  bars: `<rect x="186" y="262" width="12" height="24" rx="4" fill="${EYE}"/><rect x="203" y="246" width="12" height="40" rx="4" fill="${EYE}"/><rect x="220" y="254" width="12" height="32" rx="4" fill="${EYE}"/>
         <rect x="282" y="250" width="12" height="36" rx="4" fill="${EYE}"/><rect x="299" y="240" width="12" height="46" rx="4" fill="${EYE}"/><rect x="316" y="258" width="12" height="28" rx="4" fill="${EYE}"/>`,
};
const MOUTH = {
  smile: `<path d="M232 296 Q256 310 280 296" stroke="${EYE}" stroke-width="7" fill="none" stroke-linecap="round" opacity=".85"/>`,
  line: `<path d="M238 300 H274" stroke="${EYE}" stroke-width="7" stroke-linecap="round" opacity=".85"/>`,
  open: `<ellipse cx="256" cy="299" rx="13" ry="9" fill="${EYE}" opacity=".85"/>`,
  pulse: `<path d="M222 300 H240 L248 286 L258 312 L266 296 H290" stroke="${EYE}" stroke-width="6" fill="none" stroke-linejoin="round" stroke-linecap="round"/>`,
};

// The thing of its trade, drawn over the head.
const PROPS = {
  scribe: (c) => `<g transform="rotate(-35 400 170)"><rect x="380" y="90" width="22" height="120" rx="4" fill="#FBBF24"/><path d="M380 210 L391 238 L402 210 Z" fill="#F5D6A8"/><path d="M387 226 L391 238 L395 226 Z" fill="${INK}"/><rect x="380" y="82" width="22" height="16" rx="4" fill="#F87171"/></g>
    <circle cx="207" cy="262" r="30" fill="none" stroke="${c}" stroke-width="7"/><circle cx="305" cy="262" r="30" fill="none" stroke="${c}" stroke-width="7"/><path d="M237 258 H275" stroke="${c}" stroke-width="7"/>`,
  guard: (c) => `<path d="M256 96 L306 114 V150 C306 178 284 196 256 206 C228 196 206 178 206 150 V114 Z" fill="${c}" stroke="${WHITE}" stroke-width="8"/><path d="M234 150 L250 166 L280 134" stroke="${WHITE}" stroke-width="10" fill="none" stroke-linecap="round" stroke-linejoin="round"/>`,
  linguist: (c) => `<path d="M150 70 h110 a18 18 0 0 1 18 18 v44 a18 18 0 0 1 -18 18 h-60 l-26 22 v-22 h-24 a18 18 0 0 1 -18 -18 v-44 a18 18 0 0 1 18 -18 z" fill="${c}"/><text x="205" y="128" font-family="Arial, sans-serif" font-weight="700" font-size="44" fill="${WHITE}" text-anchor="middle">Aa</text>
    <path d="M300 98 h72 a16 16 0 0 1 16 16 v34 a16 16 0 0 1 -16 16 h-14 v20 l-22 -20 h-36 a16 16 0 0 1 -16 -16 v-34 a16 16 0 0 1 16 -16 z" fill="${WHITE}" stroke="${c}" stroke-width="7"/><circle cx="314" cy="131" r="6" fill="${c}"/><circle cx="336" cy="131" r="6" fill="${c}"/><circle cx="358" cy="131" r="6" fill="${c}"/>`,
  lock: (c) => `<path d="M228 132 V112 a28 28 0 0 1 56 0 V132" stroke="${c}" stroke-width="14" fill="none"/><rect x="214" y="128" width="84" height="64" rx="14" fill="${c}"/><circle cx="256" cy="154" r="9" fill="${WHITE}"/><rect x="251" y="156" width="10" height="20" rx="4" fill="${WHITE}"/>`,
  rocket: (c) => `<g transform="rotate(20 256 110)"><path d="M256 38 C280 60 288 96 284 140 H228 C224 96 232 60 256 38 Z" fill="${WHITE}" stroke="${c}" stroke-width="7"/><circle cx="256" cy="94" r="12" fill="${EYE}" stroke="${c}" stroke-width="5"/><path d="M228 116 L208 146 L230 140 Z M284 116 L304 146 L282 140 Z" fill="${c}"/><path d="M238 142 Q256 190 274 142 Z" fill="#FBBF24"/><path d="M246 142 Q256 170 266 142 Z" fill="#EF3B36"/></g>`,
  detective: (c) => `<path d="M150 186 C150 120 200 92 256 92 C312 92 362 120 362 186 Z" fill="${c}"/><path d="M128 190 C190 170 322 170 384 190 C384 202 128 202 128 190 Z" fill="${c}" opacity=".85"/><rect x="150" y="166" width="212" height="16" fill="${INK}" opacity=".35"/>
    <circle cx="318" cy="268" r="44" fill="${EYE}" fill-opacity=".18" stroke="#E5E7EB" stroke-width="12"/><path d="M350 300 L392 344" stroke="#9CA3AF" stroke-width="18" stroke-linecap="round"/>`,
  builder: (c) => `<path d="M146 196 C146 124 196 88 256 88 C316 88 366 124 366 196 Z" fill="${c}"/><rect x="128" y="186" width="256" height="22" rx="11" fill="${c}"/><rect x="240" y="88" width="32" height="104" rx="10" fill="${WHITE}" opacity=".45"/>`,
  gardener: (c) => `<path d="M256 140 V96" stroke="#15803D" stroke-width="10" stroke-linecap="round"/><path d="M256 104 C220 104 196 84 190 52 C226 52 252 72 256 104 Z" fill="${c}"/><path d="M256 96 C284 92 306 70 310 40 C280 42 258 62 256 96 Z" fill="#22B45F"/>`,
  doctor: (c) => `<circle cx="256" cy="150" r="40" fill="${WHITE}" stroke="${c}" stroke-width="8"/><rect x="246" y="124" width="20" height="52" rx="5" fill="#EF3B36"/><rect x="230" y="140" width="52" height="20" rx="5" fill="#EF3B36"/>
    <path d="M134 330 C150 410 210 420 222 380" stroke="${c}" stroke-width="9" fill="none" stroke-linecap="round"/><circle cx="222" cy="378" r="14" fill="${c}"/>`,
  artist: (c) => `<path d="M140 176 C130 120 200 96 262 100 C330 104 380 134 368 176 C320 160 196 160 140 176 Z" fill="${c}"/><circle cx="266" cy="96" r="12" fill="${c}"/>
    <path d="M384 300 C384 300 404 330 404 344 a20 20 0 0 1 -40 0 C364 330 384 300 384 300 Z" fill="#3DD9F5"/><circle cx="420" cy="232" r="11" fill="#FBBF24"/><circle cx="96" cy="214" r="10" fill="#22B45F"/>`,
  analyst: (c) => `<rect x="186" y="58" width="140" height="96" rx="14" fill="${WHITE}" stroke="${c}" stroke-width="8"/><rect x="206" y="114" width="18" height="26" rx="3" fill="${c}"/><rect x="234" y="96" width="18" height="44" rx="3" fill="${c}"/><rect x="262" y="104" width="18" height="36" rx="3" fill="${c}"/><rect x="290" y="78" width="18" height="62" rx="3" fill="#22B45F"/><path d="M256 154 V140" stroke="${c}" stroke-width="8"/>`,
  messenger: (c) => `<path d="M256 140 V112" stroke="${c}" stroke-width="8"/><rect x="196" y="54" width="120" height="78" rx="12" fill="${WHITE}" stroke="${c}" stroke-width="8"/><path d="M200 62 L256 104 L312 62" stroke="${c}" stroke-width="8" fill="none" stroke-linejoin="round"/>
    <path d="M196 82 C170 70 152 74 140 86 C160 88 170 96 196 104 Z M316 82 C342 70 360 74 372 86 C352 88 342 96 316 104 Z" fill="${c}"/>`,
};

export const FACES = {
  scribe:    { color: '#3B82F6', bg: '#DBEAFE', eyes: 'tall',  mouth: 'smile' },
  guard:     { color: '#16A34A', bg: '#DCFCE7', eyes: 'wide',  mouth: 'line' },
  linguist:  { color: '#8B5CF6', bg: '#EDE9FE', eyes: 'happy', mouth: 'open' },
  lock:      { color: '#DC2626', bg: '#FEE2E2', eyes: 'wide',  mouth: 'line' },
  rocket:    { color: '#F97316', bg: '#FFEDD5', eyes: 'happy', mouth: 'smile' },
  detective: { color: '#92400E', bg: '#FEF3C7', eyes: 'wink',  mouth: 'line' },
  builder:   { color: '#EAB308', bg: '#FEF9C3', eyes: 'tall',  mouth: 'smile' },
  gardener:  { color: '#65A30D', bg: '#ECFCCB', eyes: 'round', mouth: 'smile' },
  doctor:    { color: '#0891B2', bg: '#CFFAFE', eyes: 'round', mouth: 'pulse' },
  artist:    { color: '#DB2777', bg: '#FCE7F3', eyes: 'happy', mouth: 'open' },
  analyst:   { color: '#4F46E5', bg: '#E0E7FF', eyes: 'bars',  mouth: 'line' },
  messenger: { color: '#0284C7', bg: '#E0F2FE', eyes: 'tall',  mouth: 'smile' },
};

/** The SVG of a face, square, its background filling it (the avatar crops it round). */
export function svg(id) {
  const f = FACES[id];
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512"><rect width="512" height="512" fill="${f.bg}"/>
<g transform="translate(256 268) scale(1.02) translate(-256 -232)">${head(f.color)}${EYES[f.eyes]}${MOUTH[f.mouth]}${PROPS[id](f.color)}</g></svg>`;
}
